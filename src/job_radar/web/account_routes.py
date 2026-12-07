import os
import time
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from job_radar.platform.models import TIMEZONES, valid_timezone
from job_radar.platform.security import digest, password_hash, password_matches
from job_radar.platform.store import Store
from job_radar.platform import sessions


def install(app, auth, db_path, forms, read_page, recent_auth, render):
    @read_page("/account")
    def account(request: Request):
        user = auth(request)
        from job_radar.platform import mcp_oauth
        remote_mcp = mcp_oauth.enabled()
        with Store(db_path) as store:
            devices=sessions.devices(store,user['id'])
            settings=store.settings(user['id'])
            connected_apps = mcp_oauth.grants(store, user['id']) if remote_mcp else []
        return render(request, "account.html", devices=devices, timezone=settings.timezone, timezones=TIMEZONES,
                      remote_mcp=remote_mcp, connected_apps=connected_apps, mcp_url=os.getenv('JOB_RADAR_PUBLIC_ORIGIN', '').rstrip('/') + '/mcp')

    @app.post("/account/timezone")
    def change_timezone(request: Request, data=Depends(forms.authenticated)):
        user = auth(request)
        try:
            tz = valid_timezone(data.get("timezone"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        with Store(db_path) as store, store.transaction():
            settings = store.settings(user["id"])
            settings.timezone = tz
            store.save_settings(user["id"], settings)
        return RedirectResponse("/account?saved=1", 303)

    @app.post('/account/sessions/revoke')
    def revoke_session(request: Request, data=Depends(forms.authenticated)):
        user=auth(request)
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
            attempt_key = digest("password-change:" + user["id"])
            if user['password_enabled']:
                stamp = time.time()
                attempt = store.db.execute("SELECT failures,reset_at FROM login_attempts WHERE key=?", (attempt_key,)).fetchone()
                if attempt and attempt["reset_at"] > stamp and attempt["failures"] >= 5:
                    raise HTTPException(429, "Too many password attempts. Try again in 15 minutes.")
                if not password_matches(row[0], str(data.get("current", ""))):
                    with store.transaction():
                        store.db.execute(
                            "INSERT INTO login_attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET "
                            "failures=CASE WHEN reset_at<? THEN 1 ELSE failures+1 END, "
                            "reset_at=CASE WHEN reset_at<? THEN excluded.reset_at ELSE reset_at END",
                            (attempt_key, stamp + 900, stamp, stamp),
                        )
                    raise HTTPException(400, "Current password was not accepted")
            encoded = password_hash(str(data.get("password", "")))
            with store.transaction():
                from job_radar.platform.password_recovery import cancel
                cancel(store,user["id"])
                store.db.execute("UPDATE users SET password_hash=?,password_enabled=1 WHERE id=?", (encoded, user["id"]))
                store.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
                store.db.execute('DELETE FROM session_devices WHERE user_id=?',(user['id'],))
                store.db.execute('DELETE FROM oauth_transactions WHERE user_id=?',(user['id'],))
                store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?',(user['id'],))
                store.db.execute('DELETE FROM login_attempts WHERE key=?',(attempt_key,))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    return account
