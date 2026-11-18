"""Private export menu and explicit download routes, separate from account settings."""
from fastapi import Request
from fastapi.responses import JSONResponse

from job_radar.platform import exports
from job_radar.platform.store import Store


def install(auth, db_path, read_page, render, workspace_inbox):
    @read_page('/exports')
    def export_page(request: Request):
        auth(request)
        return render(request, 'exports.html')

    def download(request, kind, filename):
        owner = auth(request)['id']
        with Store(db_path) as store:
            # One read snapshot keeps jobs, application histories and totals
            # coherent without acquiring a writer lock.
            store.db.execute('BEGIN')
            if kind in {'jobs', 'legacy'}:
                data = exports.jobs(store, owner, workspace_inbox, legacy=kind == 'legacy')
            elif kind == 'notes':
                data = exports.note_records(store, owner)
            else:
                data = exports.executions(store, owner)
        return JSONResponse(data, headers={'Content-Disposition': f'attachment; filename="{filename}"'})

    @read_page('/exports/jobs')
    def jobs(request: Request):
        return download(request, 'jobs', 'job-radar-jobs.json')

    @read_page('/exports/notes')
    def notes(request: Request):
        return download(request, 'notes', 'job-radar-notes.json')

    @read_page('/exports/executions')
    def executions(request: Request):
        return download(request, 'executions', 'job-radar-executions.json')

    @read_page('/export')
    def legacy_export(request: Request):
        return download(request, 'legacy', 'job-radar.json')
