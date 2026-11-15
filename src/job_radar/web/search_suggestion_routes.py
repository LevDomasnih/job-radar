"""Owner-bound, CSRF-protected suggestion intents and explicit draft application."""
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from job_radar.platform import discovery, search_suggestions
from job_radar.platform.store import Store


def install(app, db_path, form, auth, search_page):
    @app.post('/searches/suggestions')
    async def generate(request: Request):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            try:
                ident = search_suggestions.enqueue(store, user['id'], str(data.get('intent', '')),
                    str(data.get('profile_hash', '')), str(data.get('plan_version', '')))
            except ValueError as exc:
                settings = store.settings(user['id'])
                response = search_page(request, store, user['id'],
                    entries=settings.searches or discovery.preset('backend', settings.country), errors={'form': str(exc)})
                response.status_code = 409
                return response
        return RedirectResponse('/searches?suggestion='+ident+'#search-suggestions', 303)

    @app.post('/searches/suggestions/{ident}')
    async def change_suggestion(request: Request, ident: str):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            row = search_suggestions.get(store, user['id'], ident)
            if not row:
                raise HTTPException(404, 'Suggestions not found')
            if data.get('action') == 'edit' and row['result_json'] and row['status'] not in {'queued', 'running', 'cancel_requested'}:
                return search_page(request, store, user['id'], entries=search_suggestions.entries(row), preview=True)
            if data.get('action') != 'apply':
                raise HTTPException(400, 'Choose a valid suggestion action')
            try:
                search_suggestions.apply(store, user['id'], ident)
            except (ValueError, LookupError) as exc:
                settings = store.settings(user['id'])
                response = search_page(request, store, user['id'],
                    entries=settings.searches or discovery.preset('backend', settings.country), errors={'form': str(exc)})
                response.status_code = 409
                return response
        return RedirectResponse('/searches?saved=1', 303)
