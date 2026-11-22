"""Application workspace; all private mutations share the normal CSRF boundary."""
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.concurrency import run_in_threadpool

from job_radar.platform import applications
from job_radar.platform.store import Store
from job_radar.web.navigation import application_url, detail_destination, destination, job_url, list_destination


def install(app, db_path, render, form, auth, detail, read_page):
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

    def manual_detail(request: Request, application_id: int):
        user = auth(request)
        with Store(db_path) as store:
            record = applications.get_by_id(store, user['id'], application_id, history=True)
            tz = store.settings(user['id']).timezone
        if not record or not record['tracked']:
            raise HTTPException(404, 'Application not found.')
        back_to = list_destination(request.query_params.get('from') or getattr(request.state, 'tracking_back_to', None), '/tracking')
        if record['job_id'] is not None:
            return RedirectResponse(job_url(record['job_id'], back_to)+'#application', 303)
        return render(request, 'application_detail.html', active='tracking', application=record,
                      today=applications.today(tz), back_to=back_to,
                      return_to=application_url(record, back_to),
                      application_action_url='/tracking/'+str(application_id),
                      existing=request.query_params.get('existing') == '1')

    read_page('/tracking/{application_id}')(manual_detail)

    @app.post('/tracking/{application_id}/delete')
    async def delete_application(request: Request, application_id: int):
        user = auth(request)
        data = await form(request)
        target_state = str(data.get('target_state', '')).strip() or None
        def remove():
            with Store(db_path) as store, store.transaction():
                return applications.delete_record(store, user['id'], application_id, data.get('revision'), target_state=target_state)
        try:
            result = await run_in_threadpool(remove)
        except applications.TrackerError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        target = destination(data.get('return_to'), '/tracking')
        if result['job_id'] is None and urlsplit(target).path == '/tracking/' + str(application_id):
            target = '/tracking'
        return RedirectResponse(target.partition('#')[0], 303)

    @app.post('/tracking/{application_id}')
    async def manual_action(request: Request, application_id: int):
        user = auth(request)
        data = await form(request)
        target = destination(data.get('return_to'), '/tracking/'+str(application_id))
        if urlsplit(target).path != '/tracking/'+str(application_id):
            target = '/tracking/'+str(application_id)
        request.state.tracking_back_to = parse_qs(urlsplit(target).query).get('from', [None])[0]
        def update_manual():
            with Store(db_path) as store, store.transaction():
                record = applications.get_by_id(store, user['id'], application_id)
                if not record or record['job_id'] is not None:
                    raise applications.TrackerError('Manual application not found.', 404)
                applications.update_by_id(store, user['id'], application_id, data.get('revision'), str(data.get('action', '')), data)
        try:
            await run_in_threadpool(update_manual)
        except applications.TrackerError as exc:
            if exc.status not in {400, 409}:
                raise HTTPException(exc.status, str(exc)) from None
            request.state.errors = {'form': str(exc)}
            response = await run_in_threadpool(manual_detail, request, application_id)
            response.status_code = exc.status
            return response
        return RedirectResponse(target.partition('#')[0]+'#application', 303)

    @app.post('/jobs/{job_id}/application')
    async def application_action(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        def update():
            with Store(db_path) as store, store.transaction():

                applications.update(store, user['id'], job_id, data.get('revision'), str(data.get('action', '')), data)
        try:
            await run_in_threadpool(update)
        except applications.TrackerError as exc:
            if exc.status not in {400, 409}:
                raise HTTPException(exc.status, str(exc)) from None
            request.state.errors = {'form': str(exc)}
            response = await detail(request, job_id)
            response.status_code = exc.status
            return response
        target=detail_destination(data.get('return_to'),job_id).partition('#')[0]
        return RedirectResponse(target+('&' if '?' in target else '?')+'saved=1#application',303)
