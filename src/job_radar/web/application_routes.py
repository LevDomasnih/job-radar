"""Application workspace; all private mutations share the normal CSRF boundary."""
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from job_radar.platform import applications
from job_radar.platform.store import Store


def install(app, db_path, render, form, auth, detail, read_page):
    def link(view='active', **values):
        return '/applications?' + urlencode({k: v for k, v in {'view': view, **values}.items() if v})

    @read_page('/applications')
    def application_page(request: Request):
        user = auth(request)
        query = request.query_params
        view = query.get('view', 'active')
        if view not in {'active', 'closed', 'insights'}:
            view = 'active'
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
        selected = [r for r in cohort if r['outcome']] if view == 'closed' else active
        if stage:
            selected = [r for r in selected if r['stage'] == stage]
        raw_page = query.get('page', '1')
        pages = max(1, (len(selected) + 23)//24)
        page = min(pages, max(1, int(raw_page) if raw_page.isdigit() and len(raw_page) < 6 else 1))
        filters = {'after': after, 'before': before, 'q': q}
        board = [{'stage': key, 'label': label, 'count': sum(r['stage'] == key for r in active),
                  'items': [r for r in active if r['stage'] == key][:12], 'url': link('active', stage=key, **filters)}
                 for key, label in applications.STAGES.items()]
        return render(request, 'applications.html', view=view, stage=stage, q=q, after=after or '', before=before or '',
                      stats=stats, board=board, items=selected[(page-1)*24:page*24], filtered=len(selected), page=page, pages=pages,
                      unknown_dates=sum(not r['applied_on'] for r in all_records), today=applications.today(),
                      view_links={key: link(key, **filters) for key in ['active', 'closed', 'insights']},
                      clear_stage=link(view, **filters), previous=link(view, stage=stage, page=page-1, **filters),
                      following=link(view, stage=stage, page=page+1, **filters))

    @app.post('/jobs/{job_id}/application')
    async def application_action(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        try:
            with Store(db_path) as store, store.db:
                store.db.execute('BEGIN IMMEDIATE')
                applications.update(store, user['id'], job_id, data.get('revision'), str(data.get('action', '')), data)
        except applications.TrackerError as exc:
            if exc.status not in {400, 409}:
                raise HTTPException(exc.status, str(exc)) from None
            request.state.errors = {'form': str(exc)}
            response = await detail(request, job_id)
            response.status_code = exc.status
            return response
        return RedirectResponse(f'/jobs/{job_id}?saved=1#application', 303)
