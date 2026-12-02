"""Application workspace; all private mutations share the normal CSRF boundary."""
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.concurrency import run_in_threadpool

from job_radar.platform import applications, notes
from job_radar.platform.telegram import http_url
from job_radar.platform.store import Store
from job_radar.web.navigation import application_url, application_destination, destination, list_destination


def install(app, db_path, render, form, auth, read_page):
    def link(view='applied', **values):
        return '/tracking?' + urlencode({k: v for k, v in {'view': view, **values}.items() if v})

    def application_page(request: Request):
        user = auth(request)
        query = request.query_params
        view = query.get('view', 'applied')
        if view not in {'applied', 'active', 'rejected', 'ghosted', 'offer', 'closed', 'insights', 'open', 'followups'}:
            view = 'applied'
        stage = query.get('stage', '')
        if stage and stage not in applications.STAGES:
            raise HTTPException(400, 'Choose a valid application stage.')
        q = query.get('q', '')[:200].strip()
        try:
            with Store(db_path) as store:
                tz = store.settings(user['id']).timezone
                application_day = applications.today(tz)
                after = applications.calendar_date(query.get('after'), future=True, tz=tz)
                before = applications.calendar_date(query.get('before'), future=True, tz=tz)
                all_records = applications.records(store, user['id'], tz=tz)
            all_records = [r for r in all_records if not q or q.casefold() in (r['title'] + ' ' + r['company']).casefold()]
            cohort = applications.cohort(all_records, after, before)
        except applications.TrackerError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        stats = applications.insights(cohort)
        active = [r for r in cohort if not r['outcome']]
        # Bring due/near follow-ups forward. No date means no inferred deadline.
        active.sort(key=lambda r: (r['follow_up_on'] or '9999-12-31', r['updated_at'], r['id']))
        in_progress=[r for r in active if r['stage']!='offer']
        offers=[r for r in cohort if r['stage']=='offer' and r['outcome'] in {None,'offer_accepted','offer_declined'}]
        selected=(active if view=='open' else applications.followups_due(active, application_day) if view=='followups' else
                  cohort if view=='applied' else [r for r in cohort if r['outcome']] if view=='closed' else
                  [r for r in cohort if r['outcome']==view] if view in {'rejected','ghosted'} else
                  offers if view=='offer' else in_progress)
        if stage:
            selected = [r for r in selected if r['stage'] == stage]
        raw_page = query.get('page', '1')
        pages = max(1, (len(selected) + 23)//24)
        page = min(pages, max(1, int(raw_page) if raw_page.isdigit() and len(raw_page) < 6 else 1))
        filters = {'after': after, 'before': before, 'q': q}
        board = [{'stage': key, 'label': label, 'count': sum(r['stage'] == key for r in in_progress),
                  'items': [r for r in in_progress if r['stage'] == key][:12], 'url': link('active', stage=key, **filters)}
                 for key, label in applications.STAGES.items() if key!='offer']
        return render(request, 'applications.html', view=view, stage=stage, q=q, after=after or '', before=before or '',
                      active='tracking',progress_count=len(in_progress),offer_count=len(offers),return_to=destination(str(request.url.path)+('?' + request.url.query if request.url.query else '')),tracking_views={'applied':'Applied','active':'In progress','rejected':'Rejected','ghosted':'Ghosted','offer':'Offer','insights':'Insights'},stats=stats, board=board, items=selected[(page-1)*24:page*24], filtered=len(selected), page=page, pages=pages,
                      unknown_dates=sum(not r['applied_on'] for r in all_records), today=application_day,
                      view_links={key: link(key, **filters) for key in ['applied', 'active', 'rejected', 'ghosted', 'offer', 'closed', 'insights']},
                      stage_links={key: link('applied', stage=key, **filters) for key in applications.STAGES},
                      selection_label={'open':'Open applications', 'followups':'Follow-ups due'}.get(view),
                      clear_stage=link(view, **filters), previous=link(view, stage=stage, page=page-1, **filters),
                      following=link(view, stage=stage, page=page+1, **filters))

    read_page('/tracking')(application_page)
    read_page('/applications')(application_page)  # Existing bookmarks keep their history.

    def new_page(request: Request):
        user = auth(request)
        draft = getattr(request.state, 'safe_form', {})
        with Store(db_path) as store:
            tz = store.settings(user['id']).timezone
        return render(request, 'application_new.html', active='tracking', today=applications.today(tz),
                      creation_key=draft.get('creation_key') or uuid.uuid4().hex,
                      source_job=getattr(request.state, 'source_job', None))

    read_page('/tracking/new')(new_page)

    @app.post('/tracking/new')
    async def create_application(request: Request):
        user = auth(request)
        data = await form(request)
        def create():
            with Store(db_path) as store:
                return applications.create_manual(store, user['id'], data, creation_key=str(data.get('creation_key', '')))
        try:
            record, created = await run_in_threadpool(create)
        except applications.TrackerError as exc:
            request.state.errors = {'form': str(exc)}
            if isinstance(exc, applications.SourcePositionExists):
                request.state.source_job = exc.job_id
            response = await run_in_threadpool(new_page, request)
            response.status_code = exc.status
            return response
        return RedirectResponse('/tracking/'+str(record['id'])+('' if created else '?existing=1'), 303)

    def application_detail(request: Request, application_id: int):
        user = auth(request)
        with Store(db_path) as store, store.transaction(write=False):
            record = applications.get_by_id(store, user['id'], application_id, history=True)
            if not record or not record['tracked']:
                raise HTTPException(404, 'Application not found.')
            tz = store.settings(user['id']).timezone
            cards = notes.application_note_cards(store,user['id'],record)
            companies = notes.manual_companies(store,user['id']) if record['job_id'] is None else []
            current_company = notes.manual_notes(store,user['id'],application_id) if record['job_id'] is None else None
            evaluation = store.db.execute('SELECT id FROM evaluations WHERE id=? AND user_id=? AND job_id=?',
                                         (record['evaluation_id'],user['id'],record['job_id'])).fetchone()
        back_to = list_destination(request.query_params.get('from') or getattr(request.state, 'tracking_back_to', None), '/tracking')
        record['url']=http_url(record['url'])
        return render(request, 'application_detail.html', active='tracking', application=record,
                      today=applications.today(tz), next_stage=applications.next_stage(record['stage']), back_to=back_to,
                      back_label='Tracking' if back_to.startswith(('/tracking','/applications')) else 'Want to Apply' if back_to.startswith('/matches') else 'Company notes' if back_to.startswith('/companies') else 'Position notes' if back_to.startswith('/position-notes') else 'Inbox',
                      note_cards=cards,manual_companies=companies,manual_company=current_company,
                      evaluation_url='/tracking/'+str(application_id)+'/evaluation?'+urlencode({'from':back_to}) if evaluation else None,
                      return_to=application_url(record, back_to),
                      application_action_url='/tracking/'+str(application_id),
                      existing=request.query_params.get('existing') == '1')

    read_page('/tracking/{application_id}')(application_detail)

    @read_page('/tracking/{application_id}/evaluation')
    def application_evaluation(request: Request, application_id: int):
        import json
        user=auth(request)
        with Store(db_path) as store,store.transaction(write=False):
            record=applications.get_by_id(store,user['id'],application_id)
            if not record or not record['tracked']:raise HTTPException(404,'Application not found.')
            row=store.db.execute('SELECT e.* FROM evaluations e WHERE e.user_id=? AND e.id=? AND e.job_id=?',
                                 (user['id'],record['evaluation_id'],record['job_id'])).fetchone()
            if not row:raise HTTPException(404,'No evaluation was captured for this application.')
        config=json.loads(row['config_json'])
        return render(request,'assessment.html',active='tracking',record=dict(row)|{'title':record['title'],'company':record['company']},
                      assessment=json.loads(row['result_json']),criteria={c['id']:c for c in config.get('criteria',[])},
                      job_id=record['job_id'],back_to=application_url(record,list_destination(request.query_params.get('from'),'/tracking')),back_label='Application',
                      match_at_apply=record['match_at_apply'],application_assessment=True)

    @app.post('/tracking/{application_id}/notes/{scope}')
    async def save_tracking_note(request: Request, application_id: int, scope: str):
        user=auth(request)
        data=await form(request)
        def save():
            with Store(db_path) as store,store.transaction():
                record=applications.get_by_id(store,user['id'],application_id)
                if not record or not record['tracked']:raise HTTPException(404,'Application not found.')
                return notes.save_application_note(store,user['id'],record,scope,data.get('text',''),
                                                   data.get('notes_hash'),data.get('note_target'))
        try:
            result=await run_in_threadpool(save)
        except notes.NoteError as exc:
            raise HTTPException(exc.status,str(exc)) from None
        if request.headers.get('accept')=='application/json':return JSONResponse(result)
        target=application_destination(data.get('return_to'),application_id).partition('#')[0]
        return RedirectResponse(target+'#'+scope+'-notes',303)

    @app.post('/tracking/{application_id}/delete')
    async def delete_application(request: Request, application_id: int):
        user = auth(request)
        data = await form(request)
        target_state = str(data.get('target_state', '')).strip() or None
        def remove():
            with Store(db_path) as store, store.transaction():
                return applications.delete_record(store, user['id'], application_id, data.get('revision'), target_state=target_state,expected_key=data.get('application_key'))
        try:
            result = await run_in_threadpool(remove)
        except applications.TrackerError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        target = destination(data.get('return_to'), '/tracking')
        if urlsplit(target).path == '/tracking/' + str(application_id):
            target=list_destination(parse_qs(urlsplit(target).query).get('from',[None])[0],'/tracking')
        if urlsplit(target).path == '/tracking/'+str(application_id)+'/evaluation':
            target = '/tracking'
        return RedirectResponse(target.partition('#')[0], 303)

    @app.post('/tracking/{application_id}')
    async def application_action_by_id(request: Request, application_id: int):
        user = auth(request)
        data = await form(request)
        target = destination(data.get('return_to'), '/tracking/'+str(application_id))
        if urlsplit(target).path != '/tracking/'+str(application_id):
            target = '/tracking/'+str(application_id)
        request.state.tracking_back_to = parse_qs(urlsplit(target).query).get('from', [None])[0]
        def update_manual():
            with Store(db_path) as store, store.transaction():
                record = applications.get_by_id(store, user['id'], application_id)
                if not record:
                    raise applications.TrackerError('Application not found.', 404)
                applications.update_by_id(store, user['id'], application_id, data.get('revision'), str(data.get('action', '')), data)
        try:
            await run_in_threadpool(update_manual)
        except applications.TrackerError as exc:
            if exc.status not in {400, 409}:
                raise HTTPException(exc.status, str(exc)) from None
            request.state.errors = {'form': str(exc)}
            response = await run_in_threadpool(application_detail, request, application_id)
            response.status_code = exc.status
            return response
        return RedirectResponse(target.partition('#')[0]+'#application', 303)

    @app.post('/jobs/{job_id}/application')
    async def application_action(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        request.state.tracking_back_to=parse_qs(urlsplit(destination(data.get('return_to'))).query).get('from',[None])[0]
        def update():
            with Store(db_path) as store, store.transaction():
                record=applications.get(store,user['id'],job_id)
                if not record:
                    raise applications.TrackerError('Application not found.', 404)
                applications.update(store, user['id'], job_id, data.get('revision'), str(data.get('action', '')), data)
                return record
        try:
            record = await run_in_threadpool(update)
        except applications.TrackerError as exc:
            if exc.status not in {400, 409}:
                raise HTTPException(exc.status, str(exc)) from None
            request.state.errors = {'form': str(exc)}
            def lookup():
                with Store(db_path) as store:
                    return applications.get(store, user['id'], job_id)
            record = await run_in_threadpool(lookup)
            if not record:
                raise HTTPException(404, 'Application not found.')
            response = await run_in_threadpool(application_detail, request, record['id'])
            response.status_code = exc.status
            return response
        return RedirectResponse(application_url(record,request.state.tracking_back_to or '/tracking'),303)
