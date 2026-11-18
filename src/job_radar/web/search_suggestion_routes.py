"""Owner-bound, CSRF-protected suggestion intents and explicit draft application."""
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from job_radar.platform import search_suggestions
from job_radar.platform.store import Store


def install(app, forms, db_path, auth, search_page):
    @app.post('/searches/suggestions')
    def generate(request: Request, data=Depends(forms.authenticated)):
        user = auth(request)
        with Store(db_path) as store:
            try:
                ident = search_suggestions.enqueue(store, user['id'], str(data.get('intent', '')),
                    str(data.get('profile_hash', '')), str(data.get('plan_version', '')))
            except ValueError as exc:
                settings = store.settings(user['id'])
                response = search_page(request, store, user['id'],
                    entries=settings.searches, errors={'form': str(exc)})
                response.status_code = 409
                return response
        return RedirectResponse('/searches/from-profile?suggestion='+ident+'#search-suggestions', 303)

    @app.post('/searches/suggestions/{ident}')
    def change_suggestion(request: Request, ident: str, data=Depends(forms.authenticated)):
        user = auth(request)
        with Store(db_path) as store:
            row = search_suggestions.get(store, user['id'], ident)
            if not row:
                raise HTTPException(404, 'Suggestions not found')
            if data.get('action') == 'edit' and row['result_json'] and row['status'] not in {'queued', 'running', 'cancel_requested'}:
                return search_page(request, store, user['id'], entries=search_suggestions.entries(row), preview=True,
                    search_view='advanced')
            if data.get('action') != 'apply':
                raise HTTPException(400, 'Choose a valid suggestion action')
            try:
                search_suggestions.apply(store, user['id'], ident)
            except (ValueError, LookupError) as exc:
                settings = store.settings(user['id'])
                response = search_page(request, store, user['id'],
                    entries=settings.searches, errors={'form': str(exc)})
                response.status_code = 409
                return response
        return RedirectResponse('/searches?saved=1', 303)
