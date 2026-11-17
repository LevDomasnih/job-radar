from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from job_radar.platform.security import password_hash, password_matches
from job_radar.platform import notes
from job_radar.platform.store import Store
from job_radar.platform import sessions
from job_radar.platform import applications


def install(app, auth, db_path, forms, read_page, recent_auth, render, workspace_inbox):
    @read_page("/export")
    def export(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            jobs = workspace_inbox(store, user["id"], full=True)
            for job in jobs:
                if job['application']:
                    job['application']=applications.get(store,user['id'],job['id'],history=True,history_limit=None)
        with Store(db_path) as store:
            entries=notes.company_notes(store,user['id'])
        return JSONResponse([{k: j[k] for k in ["id", "public_slug", "title", "company", "url", "state", "notes", "labels", "overrides", "effective_overrides", "assessment", "ranking", "stale", "application"]} |
            {'company_notes':[n for n in entries if j['company_record'] and n['company_id']==j['company_record']['id']]} for j in jobs], headers={"Content-Disposition": 'attachment; filename="job-radar.json"'})

    @read_page("/account")
    def account(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            devices=sessions.devices(store,user['id'])
        return render(request, "account.html",devices=devices)

    @app.post('/account/sessions/revoke')
    def revoke_session(request: Request, data=Depends(forms.authenticated_password)):
        user=auth(request)
        recent_auth(request,data)
        with Store(db_path) as store:
            if data.get('device_id'):
                sessions.revoke(store,user['id'],str(data['device_id']))
            else:
                sessions.revoke(store,user['id'],except_device=user.get('session_id'))
        return RedirectResponse('/account?saved=1',303)

    @app.post("/account/password")
    def change_password(request: Request, data=Depends(forms.authenticated_password)):
        user = auth(request)
        if not user['password_enabled']:
            recent_auth(request,data)
        with Store(db_path) as store:
            row = store.db.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
            if user['password_enabled'] and not password_matches(row[0], str(data.get("current", ""))):
                raise HTTPException(400, "Current password was not accepted")
            encoded = password_hash(str(data.get("password", "")))
            with store.transaction():
                from job_radar.platform.password_recovery import cancel
                cancel(store,user["id"])
                store.db.execute("UPDATE users SET password_hash=?,password_enabled=1 WHERE id=?", (encoded, user["id"]))
                store.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
                store.db.execute('DELETE FROM session_devices WHERE user_id=?',(user['id'],))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    return account
