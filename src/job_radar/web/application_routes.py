"""Application workspace; all private mutations share the normal CSRF boundary."""
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.concurrency import run_in_threadpool

from job_radar.platform import applications
from job_radar.platform.store import Store
from job_radar.web.navigation import detail_destination, destination


def install(app, db_path, render, form, auth, detail, read_page):
    def link(view='applied', **values):
        return '/tracking?' + urlencode({k: v for k, v in {'view': view, **values}.items() if v})

    def application_page(request: Request):
        user = auth(request)
        query = request.query_params
        application_day = applications.today()
        view = query.get('view', 'applied')
        if view not in {'applied', 'active', 'rejected', 'ghosted', 'offer', 'closed', 'insights', 'open', 'followups'}:
            view = 'applied'
        stage = query.get('stage', '')
        if stage and stage not in applications.STAGES:
            raise HTTPException(400, 'Choose a valid application stage.')
        q = query.get('q', '')[:200].strip()
        try:
            after = applications.calendar_date(query.get('after'), future=True)
            before = applications.calendar_date(query.get('before'), future=True)
            with Store(db_path) as store:
                all_records = applications.records(store, user['id'])
            all_records = [r for r in all_records if not q or q.casefold() in (r['title'] + ' ' + r['company']).casefold()]
            cohort = applications.cohort(all_records, after, before)
        except applications.TrackerError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        stats = applications.insights(cohort)
        active = [r for r in cohort if not r['outcome']]
        # Bring due/near follow-ups forward. No date means no inferred deadline.
        active.sort(key=lambda r: (r['follow_up_on'] or '9999-12-31', r['updated_at'], r['job_id']))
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
