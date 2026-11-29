import re
import secrets
import time
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from job_radar.platform.security import DUMMY_HASH, digest, password_hash, password_matches
from job_radar.platform.store import Store
from job_radar.platform import sessions
from job_radar.platform import accounts, unsubscribe
from job_radar.web.navigation import destination


def install(app, auth, db_path, forms, read_page, render, secure_cookies, session_response, vault):
    @read_page("/login")
    def login_page(request: Request):
        next_url = destination(request.query_params.get("next"), "/overview")
        if request.state.user:
            return RedirectResponse(next_url, 303)
        existing=request.cookies.get('jr_login_csrf','')
        token=existing if re.fullmatch(r'[A-Za-z0-9_-]{43}',existing) else secrets.token_urlsafe(32)
        with Store(db_path) as store:
            empty = not accounts.has_admin(store)
        response = render(request, "login.html", csrf=token, empty=empty, destination=next_url)
        response.set_cookie("jr_login_csrf", token, httponly=True, secure=secure_cookies, samesite="strict", max_age=3600)
        return response

    @read_page('/email/unsubscribe')
    def unsubscribe_page(request:Request):
        token=request.query_params.get('token')
        if token is not None:
            with Store(db_path) as store:
                try:unsubscribe.owner(store,vault,token)
                except ValueError:return render(request,'unsubscribe.html',user=None,invalid=True)
            response=RedirectResponse('/email/unsubscribe',303)
            response.set_cookie('jr_unsubscribe',token,httponly=True,secure=secure_cookies,samesite='lax',path='/email/unsubscribe',max_age=1800)
            return response
        proof=request.cookies.get('jr_unsubscribe','')
        with Store(db_path) as store:
            try:unsubscribe.owner(store,vault,proof)
            except ValueError:return render(request,'unsubscribe.html',user=None,invalid=True)
        csrf=secrets.token_urlsafe(32)
        response=render(request,'unsubscribe.html',user=None,csrf=csrf)
        response.set_cookie('jr_login_csrf',csrf,httponly=True,secure=secure_cookies,samesite='strict',max_age=1800)
        return response

    @app.post('/email/unsubscribe')
    def unsubscribe_confirm(request:Request, data=Depends(forms.anonymous)):
        with Store(db_path) as store:
            try:unsubscribe.confirm(store,vault,request.cookies.get('jr_unsubscribe',''))
            except ValueError:raise HTTPException(400,'This unsubscribe link is invalid.')
        response=render(request,'unsubscribe.html',user=None,done=True)
        response.delete_cookie('jr_unsubscribe',path='/email/unsubscribe')
        response.delete_cookie('jr_login_csrf')
        return response

    @app.post("/login")
    def login(request: Request, data=Depends(forms.anonymous_password)):
        email, password = str(data.get("email", "")).lower().strip()[:254], str(data.get("password", ""))
        key = digest((request.client.host if request.client else "unknown") + ":" + email)
        ip_key = digest("ip:" + (request.client.host if request.client else "unknown"))
        with Store(db_path) as store:
            for attempt_key, limit in [(key, 10), (ip_key, 50)]:
                attempt = store.db.execute("SELECT * FROM login_attempts WHERE key=?", (attempt_key,)).fetchone()
                if attempt and attempt["reset_at"] > time.time() and attempt["failures"] >= limit:
                    raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
            row = store.db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            valid = password_matches(row["password_hash"] if row and row['password_enabled'] else DUMMY_HASH, password)
            if row and valid and row['password_enabled'] and row['approval_status']=='pending':
                return render(request,'auth_result.html',heading='Waiting for approval',message='Your account is waiting for administrator approval. We’ll email you when it is ready. You can then sign in and set up your own keys.')
            if not row or not valid or not row["active"]:
                with store.transaction():
                    for attempt_key in [key, ip_key]:
                        store.db.execute("INSERT INTO login_attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET failures=CASE WHEN reset_at<? THEN 1 ELSE failures+1 END,reset_at=CASE WHEN reset_at<? THEN excluded.reset_at ELSE reset_at END", (attempt_key, time.time()+900, time.time(), time.time()))
                raise HTTPException(400, "Email or password was not accepted.")
            with store.transaction():
                store.db.execute("DELETE FROM login_attempts WHERE key=?", (key,))
                store.db.execute("DELETE FROM sessions WHERE expires_at<?", (time.time(),))
            next_url=destination(data.get('next'), '/overview')
            return session_response(request,store,row['id'],data.get('remember')=='on',next_url)

    @app.post("/logout")
    def logout(request: Request, data=Depends(forms.authenticated)):
        with Store(db_path) as store:
            user=auth(request)
            if user.get('session_id'):
                sessions.revoke(store,user['id'],user['session_id'])
            else:
                with store.transaction():
                    store.db.execute("DELETE FROM sessions WHERE token_hash=?",(digest(request.cookies.get('jr_session','')),))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    @read_page("/join/{token}")
    def join_page(request: Request, token: str):
        with Store(db_path) as store:
            invite = accounts.invitation(store,token_hash=digest(token))
        if not invite:
            raise HTTPException(404, "Invitation is invalid or expired")
        existing=request.cookies.get('jr_login_csrf','')
        csrf=existing if re.fullmatch(r'[A-Za-z0-9_-]{43}',existing) else secrets.token_urlsafe(32)
        response = render(request, "login.html", joining=True, email=invite['email'], token=token, csrf=csrf)
        response.set_cookie("jr_login_csrf", csrf, httponly=True, secure=secure_cookies, samesite="strict", max_age=3600)
        return response

    @app.post("/join/{token}")
    def join(request: Request, token: str, data=Depends(forms.anonymous_password)):
        client_ip = request.client.host if request.client else "local"
        with Store(db_path) as store:
            try:
                accounts.throttle(store, [("join:" + client_ip, 10)], 900)
            except ValueError as exc:
                raise HTTPException(429, str(exc)) from None
            exists=accounts.invitation(store,token_hash=digest(token))
        if not exists:
            raise HTTPException(404,'Invitation is invalid or expired')
        password = str(data.get("password", ""))
        encoded = password_hash(password)
        with Store(db_path) as store:
            uid,_=accounts.local_signup(store,exists['email'],encoded,digest(token),timezone=data.get('timezone'))
        with Store(db_path) as store:
            return session_response(request,store,uid,data.get('remember')=='on','/how-it-works')
