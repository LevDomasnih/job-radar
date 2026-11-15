import hashlib
import json
import os
import re
import secrets
import time
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.datastructures import QueryParams

from job_radar.platform.bot import controller
from job_radar.platform.models import RETIRED_CRITERION_IDS, Criterion, Settings, fingerprint
from job_radar.platform.profile import PROFILE_FIELDS, update_profile
from job_radar.platform.providers import OPENROUTER_MODELS, OPENROUTER_JEV_MODELS, UNAVAILABLE_TEXT_MODELS
from job_radar.platform.provider_protocol import CODES as PROVIDER_CODES, SCOPES as PROVIDER_SCOPES
from job_radar.platform.security import DUMMY_HASH, SECRET_KINDS, Vault, digest, password_hash, password_matches
from job_radar.platform.service import estimate_work, inbox, safe_url
from job_radar.platform.queue import QUEUE_REASONS
from job_radar.platform.job_states import JOB_STATES, AUTOMATICALLY_DEFERRED_STATES, LEGACY_VIEWS, QUEUE_LANES
from job_radar.platform import companies
from job_radar.platform.store import Store
from job_radar.platform import sessions
from job_radar.platform import accounts, applications, google_auth, email_digests, mail, scheduling, unsubscribe
from job_radar.platform import connections as connection_api
from job_radar.web.navigation import destination, inbox_url, opportunities_url, list_destination, job_url, detail_destination
from job_radar.web.opportunities import INBOX_VIEWS, MATCH_VIEWS, RESULT_LABELS, processing_result, legacy_shortlist
from job_radar.storage.repository import now

ROOT = Path(__file__).parent
# Only these content-addressed, public files may outlive a deployment in cache.
FONT_PATHS = frozenset({
    "/static/fonts/JetBrainsMono-Regular.f1a7a03672cd.woff2",
    "/static/fonts/JetBrainsMono-SemiBold.8f20245500c3.woff2",
})


def login_destination(value):
    return destination(value)


def create_app(db_path=None, key_path=None, secure_cookies=None):
    db_path = str(db_path or os.getenv("JOB_RADAR_DB", "data/job-radar.sqlite3"))
    key_path = key_path or os.getenv("JOB_RADAR_MASTER_KEY_FILE", "data/master.key")
    secure_cookies = secure_cookies if secure_cookies is not None else os.getenv("JOB_RADAR_SECURE_COOKIES", "false").lower() == "true"
    public_origin = os.getenv("JOB_RADAR_PUBLIC_ORIGIN", "").rstrip("/")
    with Store(db_path) as initial:
        if not Path(key_path).exists() and (initial.db.execute("SELECT 1 FROM user_secrets LIMIT 1").fetchone()
                or initial.db.execute('SELECT 1 FROM email_verifications WHERE token_ciphertext IS NOT NULL LIMIT 1').fetchone()
                or initial.db.execute('SELECT 1 FROM password_resets WHERE token_ciphertext IS NOT NULL LIMIT 1').fetchone()):
            raise ValueError("Master key is missing for existing credentials; restore it from backup")
        vault = Vault(key_path)
    app = FastAPI(title="Job Radar", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db_path, app.state.vault = db_path, vault
    from job_radar.platform.workspace import Baselines
    app.state.baselines = Baselines()

    def read_page(path):
        """Run SQLite/render work in a thread with request-owned connections."""
        def decorate(function):
            @wraps(function)
            async def page(*args, **kwargs):
                return await run_in_threadpool(function, *args, **kwargs)
            app.get(path)(page)
            return page
        return decorate

    def workspace_inbox(store, user_id, settings=None, *, full=False, target_job_id=None):
        return inbox(store, user_id, settings, baselines=app.state.baselines, full=full, target_job_id=target_job_id)

    def lookup_session(token):
        with Store(db_path) as store:
            return store.session(token)

    def renew_session(token, force):
        with Store(db_path) as store:
            return sessions.renew(store, token, force=force)
    app.state.secure_cookies=secure_cookies
    app.state.connection_transport=None
    google_config=google_auth.Config.environment(public_origin)
    if google_config and google_config.origin.startswith('https:') and not secure_cookies:
        raise ValueError('Google sign-in on HTTPS requires Secure cookies')
    app.state.google=google_auth.GoogleClient(google_config) if google_config else None
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.getenv("JOB_RADAR_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(","))
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    templates = Jinja2Templates(directory=ROOT / "templates")
    templates.env.globals['ui_version'] = hashlib.sha256(b''.join(
        (ROOT / name).read_bytes() for name in ('static/app.js', 'static/app.css', 'static/theme.css', 'templates/base.html')
    )).hexdigest()[:16]
    templates.env.filters['datetime']=lambda stamp:datetime.fromtimestamp(stamp,UTC).strftime('%d %b %Y %H:%M UTC')
    templates.env.globals["queue_reasons"] = QUEUE_REASONS
    templates.env.globals.update(job_states=JOB_STATES, queue_lanes=QUEUE_LANES, job_url=job_url, result_labels=RESULT_LABELS)
    templates.env.globals.update(application_stages=applications.STAGES, application_outcomes=applications.OUTCOMES, application_events=applications.EVENTS)

    @app.middleware("http")
    async def security(request, call_next):
        request.state.user = None
        request.state.force_rotation = False
        token = request.cookies.get("jr_session", "")
        if token:
            request.state.user = await run_in_threadpool(lookup_session, token)
        length=request.headers.get('content-length','0')
        if request.method == "POST" and (not length.isdigit() or int(length) > 128000):
            return HTMLResponse("Request too large", status_code=413)
        response = await call_next(request)
        cookie_written=any(k.lower()==b'set-cookie' and v.startswith(b'jr_session=') for k,v in response.raw_headers)
        if request.state.user and not cookie_written and not request.url.path.startswith('/static/') and request.url.path!='/healthz' and not request.headers.get('x-job-radar-refresh') and not request.headers.get('x-job-radar-prefetch'):
            renewed=await run_in_threadpool(renew_session,token,request.state.force_rotation)
            if renewed and renewed['token']!=token:
                response.set_cookie('jr_session',renewed['token'],httponly=True,secure=secure_cookies,samesite='lax',max_age=renewed['max_age'])
        response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            "Cache-Control": "no-store", "Permissions-Policy": "camera=(), microphone=(), geolocation=()"})
        if (request.method in {"GET", "HEAD"} and request.url.path in FONT_PATHS
                and response.status_code in {200, 206, 304} and "set-cookie" not in response.headers):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            if response.status_code != 304:
                response.headers["Content-Type"] = "font/woff2"
        if secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path in {google_auth.CALLBACK,'/verify-email','/reset-password'} or request.url.path=='/email/unsubscribe' and 'token' in request.query_params:
            response.headers['Referrer-Policy']='no-referrer'
        if google_config:
            response.headers['Content-Security-Policy']=response.headers['Content-Security-Policy'].replace("form-action 'self'","form-action 'self' https://accounts.google.com")
        return response

    def render(request, name, **context):
        user=request.state.user
        workspace,active_run={},None
        if user:
            with Store(db_path) as store:
                workspace=dict(store.db.execute('SELECT * FROM workspace_state WHERE user_id=?',(user['id'],)).fetchone() or {})
                row=store.db.execute("SELECT id FROM app_runs WHERE user_id=? AND status IN ('queued','running','cancel_requested') ORDER BY created_at DESC LIMIT 1",(user['id'],)).fetchone()
                active_run=row[0] if row else None
        path=request.url.path
        confirm_return='/connections?section='+('telegram' if '/telegram' in path else 'schedule' if path.endswith('/schedule') else 'ai' if path.endswith('/ai') else 'keys') if path.startswith('/connections') else '/account' if path.startswith('/account') else '/companies/'+path.split('/')[2] if re.match(r'/companies/[0-9]+',path) else destination(path)
        if path.startswith('/admin'):
            confirm_return='/admin?view='+request.query_params.get('view','pending')
            confirm_return=destination(confirm_return,'/admin')
        active='runs' if name=='run_detail.html' else 'detail' if name=='assessment.html' else name.split('.')[0]
        origin=list_destination(context.get('back_to'), '')
        if name=='detail.html' and origin.startswith(('/matches','/tracking','/applications')):
            active='matches' if origin.startswith('/matches') else 'tracking'
        notice={}
        query=request.query_params
        if query.get('notice')=='status' and query.get('job','').isdigit() and query.get('before_state') in JOB_STATES and query.get('after_state') in JOB_STATES:
            notice={'job':int(query['job']),'before':query['before_state'],'after':query['after_state'],'return_to':destination(request.url.path) if request.url.path!='/' else inbox_url(request.url.query),
                    'application_revision':query.get('application_revision') if query.get('application_revision','').isdigit() else None}
        return templates.TemplateResponse(request=request, name=name, context={"user": user, "csrf": user["csrf"] if user else request.cookies.get("jr_login_csrf", ""), "active": active, "public_origin": public_origin or str(request.base_url).rstrip("/"),
            'recent_auth_needed':bool(user and time.time()-(user.get('authenticated_at') or 0)>sessions.RECENT_AUTH),'workspace_state':workspace,'active_run':active_run,
            'google_enabled':bool(google_config),'google_reauth':bool(user and not user.get('password_enabled',1)),'confirm_return':confirm_return,
            'notice':notice,'errors':getattr(request.state,'errors',{}),'draft':getattr(request.state,'safe_form',{}),**context})

    def session_response(request,store,user_id,trusted=False,next_url='/'):
        token=sessions.issue(store,user_id,trusted,request.headers.get('user-agent','Browser'))
        response=RedirectResponse(destination(next_url),303)
        response.set_cookie('jr_session',token,httponly=True,secure=secure_cookies,samesite='lax',max_age=sessions.TRUSTED_IDLE if trusted else None)
        response.delete_cookie('jr_login_csrf')
        return response

    def auth(request, admin=False):
        user = request.state.user
        if not user:
            raise HTTPException(401, "Sign in to continue")
        if admin and not user["is_admin"]:
            raise HTTPException(403, "Administrator access required")
        return user

    async def form(request, authenticated=True):
        data = await request.form(max_fields=300, max_files=0)
        if authenticated:
            expected = auth(request)["csrf"]
        else:
            expected = request.cookies.get("jr_login_csrf", "")
        origin = request.headers.get("origin")
        if origin and origin != (public_origin or str(request.base_url).rstrip("/")):
            raise HTTPException(403, "Origin check failed")
        if not expected or not secrets.compare_digest(str(data.get("csrf", "")), expected):
            raise HTTPException(403, "Form expired. Reload the page and try again.")
        request.state.safe_form={k:str(v) for k,v in data.items() if k not in {'csrf','token','password','password_confirmation','current','current_password','invite_token'}}
        return data

    def recent_auth(request,data):
        user=auth(request)
        if time.time()-(user.get('authenticated_at') or 0)<=sessions.RECENT_AUTH:
            return
        if not user.get('password_enabled',1):
            raise HTTPException(428,'Confirm with Google before saving this security change. Return here and submit it again after confirmation.')
        if not data.get('current_password'):
            raise HTTPException(428,'Confirm your current password to save this security change.')
        with Store(db_path) as store:
            key=digest('confirm:'+user['id'])
            attempt=store.db.execute('SELECT * FROM login_attempts WHERE key=?',(key,)).fetchone()
            stamp=time.time()
            if attempt and attempt['reset_at']>stamp and attempt['failures']>=5:
                raise HTTPException(429,'Too many confirmation attempts. Try again in 15 minutes.')
            row=store.db.execute('SELECT password_hash,active FROM users WHERE id=?',(user['id'],)).fetchone()
            if not row or not row['active'] or not password_matches(row['password_hash'],str(data.get('current_password',''))):
                with store.db:
                    store.db.execute('INSERT INTO login_attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET failures=CASE WHEN reset_at<? THEN 1 ELSE failures+1 END,reset_at=CASE WHEN reset_at<? THEN excluded.reset_at ELSE reset_at END',(key,stamp+900,stamp,stamp))
                raise HTTPException(400,'Current password was not accepted')
            with store.db:
                store.db.execute('UPDATE session_devices SET authenticated_at=? WHERE id=? AND user_id=?',(stamp,user['session_id'],user['id']))
                store.db.execute('DELETE FROM login_attempts WHERE key=?',(key,))
        request.state.user['authenticated_at']=stamp
        request.state.force_rotation=True

    async def redisplay(request,errors,status=400):
        request.state.errors=errors
        path=request.url.path
        if request.method=='POST' and request.state.user:
            if path.startswith('/connections'):
                response=await connections(request)
            elif path=='/preferences':
                response=await preferences(request)
            elif path=='/setup':
                response=await setup_page(request)
            elif path.startswith('/criteria/'):
                response=await criteria_page(request)
            elif path.startswith('/admin/'):
                response=await admin_page(request)
            elif path.startswith('/account/') or path=='/auth/google/start':
                response=await account(request)
            elif re.fullmatch(r'/companies/[0-9]+/(?:marks|observations|products)',path):
                response=await company_detail(request,int(path.split('/')[2]))
            else:
                response=render(request,'error.html',error=' '.join(errors.values()),code=status)
            response.status_code=status
            return response
        response=render(request,'error.html',error=' '.join(errors.values()),code=status)
        response.status_code=status
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        if exc.status_code == 401:
            next_url = login_destination(request.url.path + ("?" + request.url.query if request.url.query else ""))
            if request.method == "GET" and next_url != "/":
                return RedirectResponse("/login?" + urlencode({"next": next_url}), status_code=303)
            return RedirectResponse("/login", status_code=303)
        if exc.status_code in {400,428,429} and request.url.path=='/login':
            response=render(request,'login.html',email=getattr(request.state,'safe_form',{}).get('email',''),destination=destination(getattr(request.state,'safe_form',{}).get('next')),errors={'form':exc.detail})
            response.status_code=exc.status_code
            return response
        if exc.status_code in {400,428,429}:
            return await redisplay(request,{'form':str(exc.detail)},exc.status_code)
        if exc.status_code==409 and request.url.path.startswith('/admin/operations/'):
            return await redisplay(request,{'form':str(exc.detail)},409)
        response=render(request,'error.html',error=exc.detail,code=exc.status_code)
        response.status_code=exc.status_code
        return response

    @app.exception_handler(ValidationError)
    async def invalid(request, exc):
        errors={}
        safe_messages={'Maximum salary must be at least the minimum','Fresh window must not exceed the automatic age limit','Choose a supported OpenRouter model','Labels need distinct options','Invalid label option'}
        for error in exc.errors(include_input=False,include_url=False):
            field='.'.join(str(part) for part in error['loc']) or 'form'
            reason=error.get('msg','Check this value.')
            if error['type']=='value_error':
                reason=str(error.get('ctx',{}).get('error',''))
                if reason not in safe_messages:
                    reason='Check this value and its allowed range.'
            errors[field]=reason
        return await redisplay(request,errors)

    @app.exception_handler(ValueError)
    async def value_error(request, exc):
        allowed = {"An active run is already queued for your account", "Invalid credential", "Credential could not be unlocked", "Enter a valid email", "Enter a valid email address", "Use a password of 12–256 characters", "An account already exists for this email", "Describe your experience and skills.", "Describe the roles or work you want next."}
        message = str(exc) if str(exc) in allowed else "Check the submitted values and allowed ranges, then try again."
        return await redisplay(request,{'form':message})

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):
        return HTMLResponse("Invalid request", status_code=400)

    @app.post('/navigation/context')
    async def navigation_context(request: Request):
        data = await form(request)
        user = auth(request)
        target = destination(str(data.get('destination', '')), '')
        if not target:
            raise HTTPException(400, 'Invalid destination')
        if target == '/' or target.startswith('/?'):
            query = inbox_url(target.partition('?')[2].partition('#')[0]).partition('?')[2]
            with Store(db_path) as store, store.db:
                store.db.execute('INSERT INTO workspace_state (user_id,inbox_query) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET inbox_query=excluded.inbox_query', (user['id'], query))
        return JSONResponse({'owner': user['id'], 'ui': templates.env.globals['ui_version']})

    @app.get("/healthz")
    async def health():
        with Store(db_path) as store:
            store.db.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.get("/login")
    async def login_page(request: Request):
        destination = login_destination(request.query_params.get("next"))
        if request.state.user:
            return RedirectResponse(destination, 303)
        existing=request.cookies.get('jr_login_csrf','')
        token=existing if re.fullmatch(r'[A-Za-z0-9_-]{43}',existing) else secrets.token_urlsafe(32)
        with Store(db_path) as store:
            empty = not accounts.has_admin(store)
        response = render(request, "login.html", csrf=token, empty=empty, destination=destination)
        response.set_cookie("jr_login_csrf", token, httponly=True, secure=secure_cookies, samesite="strict", max_age=3600)
        return response

    @app.get('/email/unsubscribe')
    async def unsubscribe_page(request:Request):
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
    async def unsubscribe_confirm(request:Request):
        await form(request,False)
        with Store(db_path) as store:
            try:unsubscribe.confirm(store,vault,request.cookies.get('jr_unsubscribe',''))
            except ValueError:raise HTTPException(400,'This unsubscribe link is invalid.')
        response=render(request,'unsubscribe.html',user=None,done=True)
        response.delete_cookie('jr_unsubscribe',path='/email/unsubscribe')
        response.delete_cookie('jr_login_csrf')
        return response

    @app.post("/login")
    async def login(request: Request):
        data = await form(request, False)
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
                with store.db:
                    for attempt_key in [key, ip_key]:
                        store.db.execute("INSERT INTO login_attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET failures=CASE WHEN reset_at<? THEN 1 ELSE failures+1 END,reset_at=CASE WHEN reset_at<? THEN excluded.reset_at ELSE reset_at END", (attempt_key, time.time()+900, time.time(), time.time()))
                raise HTTPException(400, "Email or password was not accepted.")
            with store.db:
                store.db.execute("DELETE FROM login_attempts WHERE key=?", (key,))
                store.db.execute("DELETE FROM sessions WHERE expires_at<?", (time.time(),))
            state=store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?',(row['id'],)).fetchone()
            next_url=destination(data.get('next'))
            if state and not state[0] and next_url=='/':
                next_url='/setup'
            return session_response(request,store,row['id'],data.get('remember')=='on',next_url)

    @app.post("/logout")
    async def logout(request: Request):
        await form(request)
        with Store(db_path) as store:
            user=auth(request)
            if user.get('session_id'):
                sessions.revoke(store,user['id'],user['session_id'])
            else:
                with store.db:
                    store.db.execute("DELETE FROM sessions WHERE token_hash=?",(digest(request.cookies.get('jr_session','')),))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    @app.get("/join/{token}")
    async def join_page(request: Request, token: str):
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
    async def join(request: Request, token: str):
        data = await form(request, False)
        with Store(db_path) as store:
            exists=accounts.invitation(store,token_hash=digest(token))
        if not exists:
            raise HTTPException(404,'Invitation is invalid or expired')
        password = str(data.get("password", ""))
        encoded = password_hash(password)
        with Store(db_path) as store:
            uid,_=accounts.local_signup(store,exists['email'],encoded,digest(token))
        with Store(db_path) as store:
            return session_response(request,store,uid,data.get('remember')=='on','/setup')

    def opportunity_page(request: Request, shortlist=False):
        user = auth(request)
        path='/matches' if shortlist else '/'
        views=MATCH_VIEWS if shortlist else INBOX_VIEWS
        if not shortlist and legacy_shortlist(request.url.query):
            return RedirectResponse(legacy_shortlist(request.url.query),303)
        params, query_string, canonical = request.query_params, request.url.query, None
        with Store(db_path) as store:
            remembered=store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?',(user['id'],)).fetchone()
            if not shortlist and params.get('reset')=='1':
                with store.db:
                    store.db.execute("INSERT INTO workspace_state (user_id,inbox_query) VALUES (?,'') ON CONFLICT(user_id) DO UPDATE SET inbox_query=''",(user['id'],))
                return RedirectResponse('/',303)
            if not shortlist and not query_string and remembered and remembered[0]:
                canonical = inbox_url(remembered[0], view='all') if legacy_shortlist(remembered[0]) else inbox_url(remembered[0])
                if not request.headers.get('x-job-radar-navigation'):
                    return RedirectResponse(canonical,303)
                query_string = canonical.partition('?')[2]
                params = QueryParams(query_string)
            current_query=inbox_url(query_string).partition('?')[2]
            if not shortlist and not request.headers.get('x-job-radar-refresh') and not request.headers.get('x-job-radar-prefetch'):
                with store.db:
                    store.db.execute('INSERT INTO workspace_state (user_id,inbox_query) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET inbox_query=excluded.inbox_query',(user['id'],current_query))
            settings = store.settings(user["id"])
            items = workspace_inbox(store, user["id"], settings)
            spending = store.spending(user["id"])
        counts = {"total": len(items), "matches": sum(processing_result(j) == "match" for j in items), "review": sum(processing_result(j) == "review" for j in items), "pending": sum((j["pending"] or j["stale"]) and not j['queue']['deferred'] for j in items)}
        q = params.get("q", "").lower()[:200]
        view = params.get("view", "want_to_apply" if shortlist else "all")
        view = LEGACY_VIEWS.get(view, view)
        if view not in views and view not in {"new","pending","hybrid","excluded"}:
            view="want_to_apply" if shortlist else "all"
        if not shortlist and view in {"new","hybrid"}:
            view="all"
        order = params.get("sort", "match")
        label = params.get("label", "").lower()[:100]
        segment = params.get("segment", "")[:80]
        with Store(db_path) as store:
            segments=[dict(r) for r in store.db.execute('SELECT id,name FROM searches WHERE owner_id=? OR owner_id IS NULL ORDER BY updated_at DESC,id',(user['id'],))]
            if segment:
                ids = {r[0] for r in store.db.execute('SELECT m.job_id FROM job_search_matches m JOIN searches s ON s.id=m.search_id WHERE m.search_id=? AND (s.owner_id=? OR s.owner_id IS NULL)', (segment,user['id']))}
        if segment:
            items = [j for j in items if j["id"] in ids]
        after = params.get("after", "")[:10]
        items = [j for j in items if (not q or q in (j["title"] + " " + j["company"] + " " + j["notes"]).lower()) and (not label or label in str(j["labels"] + j['company_marks']['labels'] + list(j["criterion_values"].values())).lower()) and (not after or j["first_seen_at"][:10] >= after)]
        if shortlist:
            view=view if view in MATCH_VIEWS else 'want_to_apply'
            items=[j for j in items if j['state']==view]
        elif view=='processed':
            items=[j for j in items if processing_result(j) is not None]
        elif view=='pending':
            items=[j for j in items if (j['pending'] or j['stale']) and not j['queue']['deferred']]
        elif view in {'match','review','excluded'}:
            items=[j for j in items if processing_result(j)==view]
        items=[dict(j, processing=processing_result(j)) for j in items]
        def sort_key(job):
            if order == "newest":
                return -(job["queue"]["age_days"] if job["queue"]["age_days"] is not None else 100000)
            value = job["ranking"]["match"] if order == "match" else job["effective_overrides"].get(order, job["criterion_values"].get(order))
            return value if isinstance(value, (int, float)) else -1
        items.sort(key=sort_key, reverse=True)
        page = max(1, min(int(params.get("page", "1")) if params.get("page", "1").isdigit() else 1, 10000))
        total = len(items)
        page=min(page,max(1,(total+23)//24))
        response = render(request, "inbox.html", jobs=items[(page-1)*24:page*24], counts=counts, settings=settings, spending=spending, q=q, view=view, sort=order, label=label, segment=segment, after=after, page=page, pages=max(1, (total+23)//24), filtered=total,
                      segments=segments,return_to=opportunities_url(path,query_string,view=view if shortlist else None),view_links={v:opportunities_url(path,query_string,view=v,page='') for v in views},views=views,shortlist=shortlist,active='matches' if shortlist else 'inbox')
        if canonical:
            response.headers['X-Job-Radar-URL'] = canonical
        return response

    @read_page('/')
    def home(request: Request):
        return opportunity_page(request)

    @read_page('/matches')
    def matches(request: Request):
        return opportunity_page(request, shortlist=True)

    @app.post('/jobs/{job_id}/state')
    async def quick_status(request: Request,job_id:int):
        user=auth(request)
        data=await form(request)
        state=str(data.get('state',''))
        expected=str(data.get('expected',''))
        if state not in JOB_STATES or expected not in JOB_STATES:
            raise HTTPException(400,'Choose a valid application status.')
        with Store(db_path) as store,store.db:
            store.db.execute('BEGIN IMMEDIATE')
            if not store.db.execute('SELECT 1 FROM jobs WHERE id=?',(job_id,)).fetchone():
                raise HTTPException(404,'Vacancy not found')
            previous=store.db.execute('SELECT state FROM user_jobs WHERE user_id=? AND job_id=?',(user['id'],job_id)).fetchone()
            before=previous[0] if previous else 'new'
            if before!=expected:
                raise HTTPException(409,'This status changed in another tab. Reload the vacancy before changing it again.')
            current_application=applications.get(store,user['id'],job_id)
            if 'application_revision' in data and str(data['application_revision'])!=str(current_application['revision'] if current_application else 0):
                raise HTTPException(409,'This application changed in another tab. Reload it before changing its status.')
            store.db.execute('INSERT INTO user_jobs (user_id,job_id,state,updated_at) VALUES (?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at',(user['id'],job_id,state,now()))
            applications.sync_state(store,user['id'],job_id,state)
            current_application=applications.get(store,user['id'],job_id)
            application_revision=current_application['revision'] if current_application else 0
        target,marker,fragment=destination(data.get('return_to')).partition('#')
        separator='&' if '?' in target else '?'
        return RedirectResponse(target+separator+urlencode({'notice':'status','job':job_id,'before_state':before,'application_revision':application_revision,'after_state':state})+('#'+fragment if marker else ''),303)

    @read_page("/jobs/{job_id}")
    def detail(request: Request, job_id: int):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            job = next(iter(workspace_inbox(store, user["id"], settings, full=True, target_job_id=job_id)), None)
            if not job:
                raise HTTPException(404, "Vacancy not found")
            sources = store.company_sources(user["id"], job["company"], job_id)
            company_choices = [dict(r) for r in store.db.execute("SELECT id,source_name FROM companies ORDER BY source_name")]
            products = [p for p in companies.visible_products(store, user["id"], job["company_record"]["id"]) if not p['public']] if job["company_record"] else []
            history = [dict(r) for r in store.db.execute("SELECT id,created_at,evaluation_key FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC", (user["id"], job_id))]
            all_products=[dict(r) for r in store.db.execute('SELECT p.id,p.name,p.company_id,c.source_name FROM company_products p JOIN companies c ON c.id=p.company_id WHERE p.owner_id=? AND p.active=1 ORDER BY c.source_name,p.name',(user['id'],))]
            state=store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?',(user['id'],)).fetchone()
            back_to=list_destination(request.query_params.get('from'), inbox_url(state[0]) if state else '/')
            application=applications.get(store,user['id'],job_id,history=True)
        return render(request, "detail.html", job=job, application=application, today=applications.today(), settings=settings, sources=[s for s in sources if type(s["id"]) is int], history=history, company_choices=company_choices, products=products,all_products=all_products,back_to=back_to,back_label='Matches' if back_to.startswith('/matches') else 'Tracking' if back_to.startswith(('/tracking','/applications')) else 'Inbox',return_to=job_url(job_id,back_to),criteria={c.id: c for c in settings.criteria})

    @app.post("/jobs/{job_id}/company")
    async def link_company(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            if data.get("action") == "reset":
                with store.db:
                    store.db.execute("DELETE FROM company_job_links WHERE user_id=? AND job_id=?", (user["id"], job_id))
            else:
                companies.link_job(store, user["id"], job_id, int(data.get("company_id", "0")), int(data["product_id"]) if data.get("product_id") else None)
        return RedirectResponse(f"/jobs/{job_id}?saved=1", 303)

    @read_page("/companies")
    def company_library(request: Request):
        user = auth(request)
        query = request.query_params.get("q", "")[:200]
        page_value = request.query_params.get("page", "1")
        page = max(1, min(int(page_value) if page_value.isdigit() and len(page_value) < 6 else 1, 10000))
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            items = companies.listing(store, user["id"], settings, query)
            priorities = {}
            for job in workspace_inbox(store, user["id"], settings):
                company = job["company_record"]
                if company and job["state"] not in AUTOMATICALLY_DEFERRED_STATES:
                    priorities[company["id"]] = max(priorities.get(company["id"], 0), 20 if job["state"] == "want_to_apply" else job["ranking"]["match"] or 0)
            items.sort(key=lambda c: priorities.get(c["id"], 0), reverse=True)
        return render(request, "companies.html", companies=items[(page-1)*24:page*24], query=query, total=len(items), page=page, pages=max(1, (len(items)+23)//24))

    @read_page("/companies/{company_id}")
    def company_detail(request: Request, company_id: int):
        user = auth(request)
        with Store(db_path) as store:
            row = store.db.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Company not found")
            settings = store.settings(user["id"])
            observations = companies.visible_observations(store, user["id"], company_id)
            marks = companies.marks(store, user['id'], company_id)
            history = [o for o in companies.visible_observations(store, user["id"], company_id, active_only=False) if not o["active"]]
            products = companies.visible_products(store, user["id"], company_id)
            aliases = [r[0] for r in store.db.execute("SELECT source_name FROM company_aliases WHERE company_id=? ORDER BY source_name", (company_id,))]
            identities = [dict(r) for r in store.db.execute("SELECT id,source_name FROM companies ORDER BY source_name")]
            parent = store.db.execute("SELECT id,source_name FROM companies WHERE id=?", (row["parent_id"],)).fetchone()
            attempts = [dict(r) for r in store.db.execute("SELECT * FROM company_research_attempts WHERE user_id=? AND company_id=? ORDER BY id DESC LIMIT 10", (user["id"], company_id))]
            jobs = [j for j in workspace_inbox(store, user["id"], settings) if j["company_record"] and j["company_record"]["id"] == company_id]
            editing = next((o for o in observations if str(o["id"]) == request.query_params.get("edit") and o["owner_id"] == user["id"]), None)
            editing_product=next((p for p in products if str(p['id'])==request.query_params.get('edit_product') and p['owner_id']==user['id']),None)
            form_section=request.url.path.rsplit('/',1)[-1] if request.method=='POST' else ''
            draft=getattr(request.state,'safe_form',{})
            if form_section=='marks' and draft:
                marks=dict(marks)
                marks.update(labels=[v.strip() for v in draft.get('labels','').split(',') if v.strip()],notes=draft.get('notes',''),ratings={k:draft.get('rating_'+k,'') for k in companies.RATING_NAMES})
            if form_section=='observations' and draft:
                editing=dict(draft)
            if form_section=='products' and draft:
                editing_product=dict(draft)|{'labels':[v.strip() for v in draft.get('labels','').split(',') if v.strip()],'id':draft.get('product_id')}
            for attempt in attempts:
                attempt['sources'] = json.loads(attempt['sources_json'])
        return render(request, "company.html", company=dict(row), observations=observations, products=products, attempts=attempts, jobs=jobs,
                      fields=companies.FIELDS, marks=marks, rating_names=companies.RATING_NAMES, settings=settings, editing=editing,editing_product=editing_product,form_section=form_section,
                      history=history, aliases=aliases, identities=identities, parent=dict(parent) if parent else None)

    @app.post('/companies/{company_id}/marks')
    async def company_marks(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        ratings = {}
        for key in companies.RATING_NAMES:
            value = str(data.get('rating_' + key, '')).strip()
            if value:
                ratings[key] = 'unknown' if value == 'unknown' else float(value)
        item = companies.CompanyMarks(labels=[label.strip() for label in str(data.get('labels', '')).split(',') if label.strip()],
                                      notes=str(data.get('notes', '')), ratings=ratings)
        with Store(db_path) as store:
            if not store.db.execute('SELECT 1 FROM companies WHERE id=?', (company_id,)).fetchone():
                raise HTTPException(404, 'Company not found')
            companies.save_marks(store, user['id'], company_id, item)
        return RedirectResponse(f'/companies/{company_id}?saved=1#marks', 303)

    @app.post("/companies/{company_id}/identity")
    async def company_identity(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        if not user["is_admin"]:
            raise HTTPException(403, "Only administrators can confirm shared company identity")
        recent_auth(request,data)
        website = companies.official_website(str(data.get("website", "")))
        if companies.restricted(website):
            raise HTTPException(400, "Use the company's official website")
        with Store(db_path) as store, store.db:
            old = store.db.execute("SELECT website FROM companies WHERE id=?", (company_id,)).fetchone()
            if not old:
                raise HTTPException(404, "Company not found")
            if old[0] != website:
                store.db.execute("UPDATE company_observations SET active=0 WHERE company_id=? AND owner_id IS NULL", (company_id,))
                store.db.execute("UPDATE company_products SET active=0 WHERE company_id=? AND owner_id IS NULL", (company_id,))
                store.db.execute("UPDATE companies SET researched_at=NULL WHERE id=?", (company_id,))
            store.db.execute("UPDATE companies SET website=?,identity_status='confirmed',updated_at=? WHERE id=?", (website, now(), company_id))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/relationships")
    async def company_relationships(request: Request, company_id: int):
        user = auth(request, admin=True)
        data = await form(request)
        recent_auth(request,data)
        parent_id = int(data["parent_id"]) if data.get("parent_id") else None
        alias_id = int(data["alias_id"]) if data.get("alias_id") else None
        with Store(db_path) as store, store.db:
            if not store.db.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            seen = {company_id}
            cursor = parent_id
            while cursor:
                if cursor in seen:
                    raise HTTPException(400, "Company relationships must not contain cycles")
                seen.add(cursor)
                row = store.db.execute("SELECT parent_id FROM companies WHERE id=?", (cursor,)).fetchone()
                if not row:
                    raise HTTPException(400, "Parent company not found")
                cursor = row[0]
            if alias_id:
                alias = store.db.execute("SELECT source_name FROM companies WHERE id=?", (alias_id,)).fetchone()
                target = store.db.execute("SELECT 1 FROM company_aliases a JOIN companies c ON c.source_name=a.source_name WHERE c.id=? AND a.company_id<>?", (company_id, company_id)).fetchone()
                if not alias or alias_id == company_id or target:
                    raise HTTPException(400, "Choose a source name and a canonical company")
                store.db.execute("UPDATE company_aliases SET company_id=? WHERE company_id=?", (company_id, alias_id))
                store.db.execute("INSERT INTO company_aliases VALUES (?,?) ON CONFLICT(source_name) DO UPDATE SET company_id=excluded.company_id", (alias[0], company_id))
            store.db.execute("UPDATE companies SET parent_id=?,updated_at=? WHERE id=?", (parent_id, now(), company_id))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/aliases/{alias_id}/reset")
    async def reset_company_alias(request: Request, company_id: int, alias_id: int):
        auth(request, admin=True)
        data=await form(request)
        recent_auth(request,data)
        with Store(db_path) as store, store.db:
            row = store.db.execute("SELECT source_name FROM companies WHERE id=?", (alias_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Source company not found")
            store.db.execute("UPDATE company_aliases SET company_id=? WHERE source_name=? AND company_id=?", (alias_id, row[0], company_id))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/observations")
    async def company_observation(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        values = {k: str(data.get(k, "")) for k in ("field", "text", "source_url", "source_kind", "scope", "unit")}
        values["source_kind"] = str(data.get("source_kind", "user_observation"))
        for key in ("value", "scale", "review_count", "as_of"):
            values[key] = data.get(key) or None
        ttl = int(data.get("ttl", "90"))
        if not 7 <= ttl <= 365:
            raise HTTPException(400, "Use a refresh interval of 7–365 days")
        item = companies.Observation.model_validate(values)
        with Store(db_path) as store:
            if not store.db.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            companies.save_observation(store, company_id, user["id"], item, ttl)
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/products")
    async def company_product(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        item = companies.Product(name=str(data.get("name", "")), description=str(data.get("description", "")), source_url=str(data.get("source_url", "")),
                                 labels=[x.strip() for x in str(data.get("labels", "")).split(",") if x.strip()])
        with Store(db_path) as store:
            if not store.db.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            if data.get('product_id'):
                old=store.db.execute('SELECT * FROM company_products WHERE id=? AND company_id=? AND owner_id=?',(int(data['product_id']),company_id,user['id'])).fetchone()
                if not old:
                    raise HTTPException(404,'Product not found')
                if old['name']!=item.name:
                    raise HTTPException(400,'Keep the product name when editing; add a new product for a different name.')
                item.source_context=old['source_context']
            companies.save_product(store, company_id, user["id"], item)
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/{kind}/{record_id}/archive")
    async def archive_company_record(request: Request, company_id: int, kind: str, record_id: int):
        user = auth(request)
        await form(request)
        table = {"observations": "company_observations", "products": "company_products"}.get(kind)
        if not table:
            raise HTTPException(404, "Evidence not found")
        with Store(db_path) as store, store.db:
            store.db.execute(f"UPDATE {table} SET active=0 WHERE id=? AND company_id=? AND owner_id=?", (record_id, company_id, user["id"]))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.get("/jobs/{job_id}/evaluations/{evaluation_id}")
    async def evaluation_history(request: Request, job_id: int, evaluation_id: int):
        user = auth(request)
        with Store(db_path) as store:
            row = store.db.execute("SELECT result_json,config_json,created_at,run_id,input_hash FROM evaluations WHERE id=? AND job_id=? AND user_id=?", (evaluation_id, job_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Assessment not found")
        return JSONResponse({"assessment": json.loads(row["result_json"]), "configuration": json.loads(row["config_json"]), "created_at": row["created_at"], "run_id": row["run_id"], "input_hash": row["input_hash"]})

    @app.get('/jobs/{job_id}/evaluations/{evaluation_id}/view')
    async def assessment_page(request:Request,job_id:int,evaluation_id:int):
        user=auth(request)
        with Store(db_path) as store:
            row=store.db.execute('SELECT e.*,j.title,j.company FROM evaluations e JOIN jobs j ON j.id=e.job_id WHERE e.id=? AND e.job_id=? AND e.user_id=?',(evaluation_id,job_id,user['id'])).fetchone()
        if not row:
            raise HTTPException(404,'Assessment not found')
        config=json.loads(row['config_json'])
        return render(request,'assessment.html',record=dict(row),assessment=json.loads(row['result_json']),criteria={c['id']:c for c in config.get('criteria',[])},job_id=job_id)

    @app.post("/jobs/{job_id}")
    async def feedback(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        state = str(data.get("state", "new"))
        if state not in JOB_STATES:
            raise HTTPException(400, "Invalid state")
        notes = str(data.get("notes", ""))[:6000]
        labels = [x.strip()[:80] for x in str(data.get("labels", "")).split(",") if x.strip()][:20]
        with Store(db_path) as store:
            if not store.db.execute("SELECT 1 FROM jobs WHERE id=?", (job_id,)).fetchone():
                raise HTTPException(404, "Vacancy not found")
            overrides = {}
            for c in store.settings(user["id"]).criteria:
                value = str(data.get("override_"+c.id, "")).strip()
                if value:
                    if c.kind == "rating" and value != "unknown":
                        value = float(value)
                        if not 0 <= value <= 10:
                            raise HTTPException(400, "Rating must be 0–10")
                    elif c.kind != "rating" and value not in ({"met", "unmet", "unknown"} if c.kind == "requirement" else set(c.options) | {"unknown"}):
                        raise HTTPException(400, "Invalid override")
                    overrides[c.id] = value
            with store.db:
                store.db.execute('BEGIN IMMEDIATE')
                previous=store.db.execute('SELECT state FROM user_jobs WHERE user_id=? AND job_id=?',(user['id'],job_id)).fetchone()
                if 'expected' in data and data['expected']!=(previous[0] if previous else 'new'):
                    raise HTTPException(409,'This status changed in another tab. Reload the vacancy before saving again.')
                current_application=applications.get(store,user['id'],job_id)
                if state!=(previous[0] if previous else 'new') and 'application_revision' in data and str(data['application_revision'])!=str(current_application['revision'] if current_application else 0):
                    raise HTTPException(409,'This application changed in another tab. Reload it before changing its status.')
                store.db.execute("INSERT INTO user_jobs (user_id,job_id,state,notes,labels_json,overrides_json,updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state,notes=excluded.notes,labels_json=excluded.labels_json,overrides_json=excluded.overrides_json,updated_at=excluded.updated_at", (user["id"], job_id, state, notes, json.dumps(labels), json.dumps(overrides), now()))
                applications.sync_state(store,user['id'],job_id,state)
        target=detail_destination(data.get('return_to'),job_id)
        return RedirectResponse(target+('&' if '?' in target else '?')+'saved=1',303)

    @app.post("/jobs/{job_id}/sources")
    async def add_source(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        url, text = safe_url(str(data.get("url", ""))[:2000]), str(data.get("text", "")).strip()
        if not url or not 10 <= len(text) <= 6000:
            raise HTTPException(400, "Add an HTTP(S) source link and 10–6000 characters of evidence.")
        with Store(db_path) as store, store.db:
            row = store.db.execute("SELECT id,company FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Vacancy not found")
            entity = companies.for_job(store, user["id"], dict(row))
            name = entity["source_name"] if entity else row["company"]
            store.db.execute("INSERT INTO company_evidence (user_id,company,text,source_url,observed_at) VALUES (?,?,?,?,?) ON CONFLICT(user_id,company,source_url) DO UPDATE SET text=excluded.text,observed_at=excluded.observed_at", (user["id"], name, text, url, now()))
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.post("/jobs/{job_id}/sources/{source_id}/delete")
    async def delete_source(request: Request, job_id: int, source_id: int):
        user = auth(request)
        await form(request)
        with Store(db_path) as store, store.db:
            store.db.execute("DELETE FROM company_evidence WHERE id=? AND user_id=?", (source_id, user["id"]))
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.get("/preferences")
    async def preferences(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"]).model_dump()
        draft=getattr(request.state,'safe_form',{})
        for key in (*PROFILE_FIELDS, 'minimum_coverage'):
            if key in draft:
                settings[key]=draft[key]
        for criterion in settings['criteria']:
            if 'weight_'+criterion['id'] in draft:
                criterion['weight']=draft['weight_'+criterion['id']]
        return render(request, "preferences.html", settings=settings)

    @app.post("/preferences")
    async def save_preferences(request: Request):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            values = store.settings(user["id"]).model_dump()
            values["minimum_coverage"] = data.get("minimum_coverage", .5)
            for c in values["criteria"]:
                c["weight"] = data.get("weight_"+c["id"], c["weight"])
            store.save_settings(user["id"], update_profile(values, data))
        return RedirectResponse("/preferences?saved=1", 303)

    @app.get('/setup')
    async def setup_page(request:Request):
        user=auth(request)
        with Store(db_path) as store:
            settings=store.settings(user['id']).model_dump()
            credentials=store.secret_status(user['id'])
        settings.update({k:v for k,v in getattr(request.state,'safe_form',{}).items() if k in PROFILE_FIELDS})
        return render(request,'setup.html',settings=settings,credentials=credentials)

    @app.post('/setup')
    async def finish_setup(request:Request):
        user=auth(request)
        data=await form(request)
        with Store(db_path) as store:
            values=store.settings(user['id']).model_dump()
            settings=update_profile(values,data,setup=True)
            store.save_settings(user['id'],settings)
            with store.db:
                store.db.execute('INSERT INTO workspace_state (user_id,setup_complete) VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET setup_complete=1',(user['id'],))
        return RedirectResponse('/connections?section=keys&saved=1',303)

    def criteria_catalog(settings):
        # Defaults are templates, never shared mutable user settings. Missing
        # defaults stay disabled until this owner explicitly enables them.
        return {c.id:c for c in Settings(profile_version=settings.profile_version).criteria}

    @app.get("/criteria")
    async def criteria_page(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
        editing_id=request.url.path.rsplit('/',1)[-1] if request.method=='POST' else None
        draft=getattr(request.state,'safe_form',{})
        criterion_draft=dict(draft)
        if draft:
            criterion_draft['options']=[x.strip() for x in draft.get('options','').split(',') if x.strip()]
            criterion_draft['enabled']=draft.get('enabled')=='on'
        catalog=criteria_catalog(settings)
        current={c.id:c for c in settings.criteria}
        defaults=[current.get(cid,template.model_copy(update={'enabled':False})) for cid,template in catalog.items()]
        custom=[c for c in settings.criteria if c.id not in catalog]
        return render(request, "criteria.html", settings=settings,default_criteria=defaults,custom_criteria=custom,
                      editing_id=editing_id,criterion_draft=criterion_draft)

    @app.post('/criteria/{criterion_id}/toggle')
    async def toggle_criterion(request:Request,criterion_id:str):
        user=auth(request);data=await form(request)
        if data.get('enabled') not in {'on','off'}:
            raise HTTPException(400,'Choose whether to enable or disable this criterion.')
        with Store(db_path) as store:
            store.db.execute('BEGIN IMMEDIATE')
            settings=store.settings(user['id'])
            existing=next((c for c in settings.criteria if c.id==criterion_id),None)
            template=criteria_catalog(settings).get(criterion_id)
            if existing is None and template is None:
                raise HTTPException(404,'Criterion not found')
            if existing is not None:
                existing.enabled=data['enabled']=='on'
            elif data['enabled']=='on':
                settings.criteria.append(template.model_copy(update={'enabled':True}))
            store.save_settings(user['id'],Settings.model_validate(settings.model_dump()))
        return RedirectResponse('/criteria?saved=1#criterion-'+criterion_id,303)

    @app.post("/criteria/{criterion_id}")
    async def save_criterion(request: Request, criterion_id: str):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            store.db.execute('BEGIN IMMEDIATE')
            settings = store.settings(user["id"])
            catalog=criteria_catalog(settings)
            if criterion_id == "new":
                if str(data.get('id','')).strip():
                    raise HTTPException(400,'Identifiers are assigned automatically.')
                criterion_id='custom_'+secrets.token_hex(16)
                while any(c.id==criterion_id for c in settings.criteria):
                    criterion_id='custom_'+secrets.token_hex(16)
            elif criterion_id not in catalog and not any(c.id==criterion_id for c in settings.criteria):
                raise HTTPException(404,'Criterion not found')
            if criterion_id in RETIRED_CRITERION_IDS:
                raise HTTPException(400, "This automatic criterion is retired. Use company notes or interview questions instead.")
            if data.get("action") == "delete":
                if criterion_id in catalog:
                    raise HTTPException(400,'Default criteria can be disabled instead.')
                settings.criteria = [c for c in settings.criteria if c.id != criterion_id]
            else:
                values = {k: str(data.get(k, "")) for k in ["name", "kind", "instructions", "low", "middle", "high"]}
                existing=next((c for c in settings.criteria if c.id==criterion_id),None)
                values.update(id=criterion_id, enabled=data.get("enabled") == "on", weight=data.get("weight",existing.weight if existing else 1), options=[x.strip() for x in str(data.get("options", "")).split(",") if x.strip()])
                criterion = Criterion.model_validate(values)
                settings.criteria=[criterion if c.id==criterion_id else c for c in settings.criteria] if existing else settings.criteria+[criterion]
            settings = Settings.model_validate(settings.model_dump())
            store.save_settings(user["id"], settings)
        return RedirectResponse("/criteria?saved=1", 303)

    @app.get("/connections")
    async def connections(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings, credentials = store.settings(user["id"]), store.secret_status(user["id"])
            checks={r['kind']:r['status'] for r in store.db.execute('SELECT * FROM connection_checks WHERE user_id=?',(user['id'],)) if credentials.get(r['kind'])==r['secret_updated_at']}
            pending_link=bool(store.db.execute('SELECT 1 FROM telegram_links WHERE user_id=? AND expires_at>?',(user['id'],time.time())).fetchone())
            binding = store.db.execute("SELECT a.error AS account_error,b.error,b.last_poll FROM telegram_command_accounts a JOIN telegram_bot_state b ON b.bot_key=a.bot_key WHERE a.user_id=?", (user["id"],)).fetchone()
            if pending_link and not binding:
                binding=store.db.execute('SELECT NULL AS account_error,b.error,b.last_poll FROM telegram_links l JOIN telegram_bot_state b ON b.bot_key=l.bot_key WHERE l.user_id=? AND l.expires_at>?',(user['id'],time.time())).fetchone()
            command_status = "Disabled"
            if settings.telegram_commands_enabled or pending_link:
                if "telegram" not in credentials or not pending_link and not controller(settings):
                    command_status = "Needs a saved bot token and a positive private controller ID"
                elif binding and binding["account_error"]:
                    command_status = "This bot and controller belong to multiple accounts; use distinct private controller IDs"
                elif binding and binding["error"]:
                    command_status = {"webhook_active": "An existing webhook prevents polling; it was left unchanged", "polling_conflict": "Another listener is using this bot; keep only one active deployment"}.get(binding["error"], "Telegram unavailable; the listener will reconnect")
                elif pending_link:
                    command_status='Waiting for Start in your private chat'
                elif binding and binding["last_poll"] and time.time()-binding["last_poll"] < 90:
                    command_status = "Listening · /run /links /history /help"
                else:
                    command_status = "Waiting for the web listener"
            owner=store.db.execute('SELECT email_verified_at FROM users WHERE id=?',(user['id'],)).fetchone()
            email_verified=bool(owner and owner['email_verified_at'])
            state=store.db.execute('SELECT status,heartbeat FROM mail_state WHERE id=1').fetchone()
            email_available=bool(state and state['status']=='ready' and time.time()-state['heartbeat']<180)
            schedule=scheduling.get(store,user['id'])
        section=request.query_params.get('section','keys')
        if request.method=='POST':
            section=str(request.url.path.rsplit('/',1)[-1])
            if '/telegram/link' in request.url.path:
                section='telegram'
            if section not in {'ai','queue','telegram','notifications','schedule'}:
                section='keys'
        if section not in {'keys','ai','queue','telegram','notifications','schedule'}:
            section='keys'
        values=settings.model_dump()
        draft=getattr(request.state,'safe_form',{})
        allowed={'openrouter_model','openrouter_jev_model','screening','summaries','auto_reject','run_budget','monthly_budget','max_jobs','collection_limit','reject_threshold','queue_fresh_days','queue_max_age_days','queue_backlog_percent','telegram_chat','telegram_command_user','telegram_enabled','telegram_commands_enabled','notification_min','notification_limit','notify_review','notify_quiet','email_enabled'}
        for key in allowed:
            if key in draft:
                values[key]=draft[key]=='on' if isinstance(values[key],bool) else draft[key]
            elif draft and isinstance(values[key],bool) and (key in {'summaries','auto_reject'} and section=='ai' or key=='telegram_commands_enabled' and section=='telegram' or key in {'email_enabled','telegram_enabled','notify_review','notify_quiet'} and section=='notifications'):
                values[key]=False
        if draft and section=='schedule':schedule.update(enabled=draft.get('enabled')=='on',interval_days=draft.get('interval_days',schedule['interval_days']))
        return render(request, "connections.html", settings=values,schedule=schedule,schedule_reasons=scheduling.REASONS, credentials=credentials,checks=checks,pending_link=pending_link,section=section,command_status=command_status,email_verified=email_verified,email_available=email_available, openrouter_models=OPENROUTER_MODELS, openrouter_jev_models=OPENROUTER_JEV_MODELS, unavailable_text_models=UNAVAILABLE_TEXT_MODELS)

    @app.post("/connections/credentials/{kind}")
    async def credential(request: Request, kind: str):
        user = auth(request)
        data = await form(request)
        if kind not in SECRET_KINDS:
            raise HTTPException(404, "Connection not found")
        recent_auth(request,data)
        with Store(db_path) as store:
            if data.get("action") == "delete":
                with store.db:
                    store.db.execute("DELETE FROM user_secrets WHERE user_id=? AND kind=?", (user["id"], kind))
            elif str(data.get("token", "")).strip():
                store.save_secret(user["id"], kind, str(data["token"]).strip(), vault)
            if data.get('action')=='delete' or str(data.get('token','')).strip():
                with store.db:
                    store.db.execute('DELETE FROM connection_checks WHERE user_id=? AND kind=?',(user['id'],kind))
                    if kind=='telegram':
                        store.db.execute('DELETE FROM telegram_links WHERE user_id=?',(user['id'],))
        return RedirectResponse("/connections?section=keys&saved=1", 303)

    @app.post('/connections/check/{kind}')
    async def check_connection(request:Request,kind:str):
        user=auth(request)
        data=await form(request)
        if kind not in {'openrouter','telegram'}:
            raise HTTPException(404,'Connection not found')
        recent_auth(request,data)
        with Store(db_path) as store:
            token=store.secret(user['id'],kind,vault)
            updated=store.secret_status(user['id']).get(kind)
        if not token:
            raise HTTPException(400,'Save your credential before checking it.')
        result=await connection_api.check(kind,token,app.state.connection_transport)
        with Store(db_path) as store,store.db:
            if store.secret_status(user['id']).get(kind)==updated:
                store.db.execute('INSERT INTO connection_checks VALUES (?,?,?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET secret_updated_at=excluded.secret_updated_at,status=excluded.status,checked_at=excluded.checked_at',(user['id'],kind,updated,result['status'],now()))
        return RedirectResponse('/connections?section=keys&checked=1',303)

    @app.post('/connections/telegram/link')
    async def link_telegram(request:Request):
        user=auth(request)
        data=await form(request)
        recent_auth(request,data)
        with Store(db_path) as store:
            token=store.secret(user['id'],'telegram',vault)
        if not token:
            raise HTTPException(400,'Save your Telegram bot token first.')
        result=await connection_api.check('telegram',token,app.state.connection_transport)
        if result['status']!='valid':
            raise HTTPException(400,'Telegram could not verify this bot. Check its saved token and try again.')
        code=secrets.token_urlsafe(32)
        stamp=time.time()
        with Store(db_path) as store,store.db:
            if store.secret(user['id'],'telegram',vault)!=token:
                raise HTTPException(409,'The bot token changed. Start linking again.')
            store.db.execute('INSERT INTO telegram_links VALUES (?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET bot_key=excluded.bot_key,code_hash=excluded.code_hash,created_at=excluded.created_at,expires_at=excluded.expires_at',(user['id'],digest(token),digest(code),stamp,stamp+600))
        return render(request,'telegram_link.html',telegram_url='https://t.me/'+result['username']+'?start='+code)

    @app.post('/connections/telegram/link/cancel')
    async def cancel_telegram_link(request:Request):
        user=auth(request)
        await form(request)
        with Store(db_path) as store,store.db:
            store.db.execute('DELETE FROM telegram_links WHERE user_id=?',(user['id'],))
        return RedirectResponse('/connections?section=telegram&saved=1',303)

    @app.post('/connections/schedule')
    async def save_schedule(request:Request):
        user=auth(request)
        data=await form(request)
        enabled=data.get('enabled')=='on'
        try:days=int(str(data.get('interval_days','')))
        except ValueError:raise HTTPException(400,'Choose an interval from 1 to 365 days.')
        if not 1<=days<=365:raise HTTPException(400,'Choose an interval from 1 to 365 days.')
        with Store(db_path) as store:
            previous=scheduling.get(store,user['id'])
            if enabled and (not previous['enabled'] or days<previous['interval_days']):recent_auth(request,data)
            scheduling.save(store,user['id'],enabled,days)
        return RedirectResponse('/connections?section=schedule&saved=1',303)

    @app.post("/connections")
    @app.post('/connections/{section}')
    async def save_connections(request: Request,section:str='all'):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            values = store.settings(user["id"]).model_dump()
            before=dict(values)
            groups={'ai':{'screening','openrouter_model','openrouter_jev_model','summaries','auto_reject','run_budget','monthly_budget','max_jobs','collection_limit','reject_threshold'},'queue':{'queue_fresh_days','queue_max_age_days','queue_backlog_percent'},'telegram':{'telegram_chat','telegram_command_user','telegram_commands_enabled'},'notifications':{'email_enabled','telegram_enabled','notification_min','notification_limit','notify_review','notify_quiet'}}
            if section not in {*groups,'all'}:
                raise HTTPException(404,'Settings section not found')
            allowed=set().union(*groups.values()) if section=='all' else groups[section]
            # Older Telegram pages submitted shared digest preferences here.
            legacy_notifications=section=='telegram' and 'notification_min' in data
            if legacy_notifications:allowed|=groups['notifications']-{'email_enabled'}
            elif section=='telegram':allowed|=(groups['notifications']-{'email_enabled'})&set(data)
            for key in allowed:
                if key=='email_enabled' and section!='notifications' and key not in data:continue
                if section=='telegram' and key in {'telegram_chat','telegram_command_user'} and data.get('update_destination')!='on':
                    continue
                values[key]=data.get(key)=='on' if isinstance(before[key],bool) else data.get(key,values[key])
            settings=Settings.model_validate(values)
            if settings.run_budget>before['run_budget'] or settings.monthly_budget>before['monthly_budget'] or any(settings.model_dump()[k]!=before[k] for k in ['telegram_chat','telegram_command_user','telegram_commands_enabled']):
                recent_auth(request,data)
            if settings.email_enabled:
                owner=store.db.execute('SELECT email,email_verified_at FROM users WHERE id=?',(user['id'],)).fetchone()
                if not owner or not owner['email_verified_at']:
                    raise HTTPException(400,'Verify your sign-in email before enabling email notifications.')
                mail.mailbox(owner['email'])
            store.save_settings(user["id"], settings)
            if settings.email_enabled and section in {'all','notifications'} and data.get('email_enabled')=='on':
                with store.db:store.db.execute('DELETE FROM email_opt_outs WHERE user_id=?',(user['id'],))
            if not settings.email_enabled:
                with store.db:
                    store.db.execute("UPDATE email_deliveries SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),user['id']))
        target_section=('notifications' if any(key in data for key in groups['notifications']) else 'telegram' if any(key in data for key in groups['telegram']) else 'ai') if section=='all' else section
        return RedirectResponse('/connections?section='+target_section+'&saved=1',303)

    @read_page("/runs")
    def runs_page(request: Request):
        user = auth(request)
        from job_radar.platform import history
        try:selection=history.filters(request.query_params)
        except ValueError as error:raise HTTPException(400,str(error)) from None
        page_value=request.query_params.get('page','1')
        page=int(page_value) if page_value.isascii() and page_value.isdigit() and len(page_value)<10 else 1
        with Store(db_path) as store:
            histories={kind:history.browse(store,user['id'],kind,selection,page) for kind in ('runs','email','telegram','usage') if selection['view'] in {'all',kind}}
            heartbeat=store.db.execute('SELECT heartbeat FROM worker_state WHERE id=1').fetchone()
            estimate=estimate_work(store,user['id'],store.settings(user['id']),baselines=app.state.baselines)
        return render(request,'runs.html',runs=histories.get('runs',{}).get('rows',[]),
            deliveries=histories.get('telegram',{}).get('rows',[]),email_deliveries=histories.get('email',{}).get('rows',[]),
            usage=histories.get('usage',{}).get('rows',[]),histories=histories,selection=selection,
            history_views=history.VIEWS,history_statuses=history.STATUSES.get(selection['view'],()),
            email_errors=email_digests.ERRORS,emailing=any(d['status'] in {'queued','sending'} for d in histories.get('email',{}).get('rows',[])),
            delivering=any(d['status'] in {'queued','sending'} for d in histories.get('telegram',{}).get('rows',[])),
            estimate=estimate,worker_online=bool(heartbeat and time.time()-heartbeat[0]<180),
            running=any(r['status'] in {'queued','running','cancel_requested'} for r in histories.get('runs',{}).get('rows',[])))

    @app.post("/runs")
    async def start_run(request: Request):
        user = auth(request)
        data = await form(request)
        target_text=str(data.get('job_id',''))
        if target_text and (not target_text.isascii() or not target_text.isdigit() or len(target_text)>10):
            raise HTTPException(400,'Invalid vacancy')
        target=int(target_text) if target_text else None
        if data.get('retry_ai')=='on' and (not target or data.get('mode')!='evaluate'):
            raise HTTPException(400,'Confirm retries for a single vacancy')
        with Store(db_path) as store:
            setup=store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?',(user['id'],)).fetchone()
            if setup and not setup[0]:
                return RedirectResponse('/setup',303)
            if target and not store.db.execute("SELECT 1 FROM jobs WHERE id=?", (target,)).fetchone():
                raise HTTPException(404, "Vacancy not found")
            try:
                run_id=store.enqueue(user["id"], str(data.get("mode", "evaluate")), target, retry_ai=data.get("retry_ai")=="on")
            except ValueError as exc:
                if str(exc)!='An active run is already queued for your account':
                    raise
                active=store.db.execute("SELECT id FROM app_runs WHERE user_id=? AND status IN ('queued','running','cancel_requested') ORDER BY created_at DESC LIMIT 1",(user['id'],)).fetchone()
                if not active:
                    raise
                run_id=active[0]
        return RedirectResponse('/runs/'+run_id,303)

    @app.get("/runs/{run_id}")
    async def run_detail(request: Request, run_id: str):
        user = auth(request)
        with Store(db_path) as store:
            raw = store.db.execute("SELECT * FROM app_runs WHERE id=? AND user_id=?", (run_id, user["id"])).fetchone()
            if not raw:
                raise HTTPException(404, "Run not found")
            run = dict(raw)
            run["progress"] = json.loads(run["progress_json"])
            results = store.run_results(user["id"], run_id)
            provider_requests = store.provider_diagnostics(user['id'], run_id)
            research = [dict(r) for r in store.db.execute("SELECT a.*,c.source_name FROM company_research_attempts a JOIN companies c ON c.id=a.company_id WHERE a.user_id=? AND a.run_id=? ORDER BY a.id", (user["id"], run_id))]
            for attempt in research:
                attempt['sources'] = json.loads(attempt['sources_json'])
            results.sort(key=lambda j: (not j["pending"], j["match"] if j["match"] is not None else -1), reverse=True)
            deliveries = []
            for raw in store.db.execute("SELECT id,status,payload_json FROM deliveries WHERE run_id=? AND user_id=? ORDER BY id", (run_id, user["id"])):
                payload = json.loads(raw["payload_json"])
                deliveries.append({"id": raw["id"], "status": raw["status"], "sent": payload.get("sent_count", 1 if raw["status"] == "sent" else 0), "total": len(payload.get("messages") or [None])})
            email_deliveries=[dict(r) for r in store.db.execute('SELECT d.*,r.status AS run_status FROM email_deliveries d JOIN app_runs r ON r.id=d.run_id AND r.user_id=d.user_id WHERE d.user_id=? AND d.run_id=? ORDER BY d.created_at',(user['id'],run_id))]
            collection=[dict(r) for r in store.db.execute("SELECT json_extract(i.config_json,'$.search.name') AS name,i.status,i.new_records,i.updated_records,i.duplicate_records,i.records_retrieved,i.coverage_json,i.errors FROM ingestion_runs i JOIN searches s ON s.id=i.search_id JOIN app_runs a ON a.id=i.app_run_id WHERE a.id=? AND a.user_id=? ORDER BY i.started_at,i.id",(run_id,user['id']))]
            for segment in collection:segment['coverage']=json.loads(segment['coverage_json'])
            original_run = None
            if run["retry_delivery_id"]:
                row = store.db.execute("SELECT run_id FROM deliveries WHERE id=? AND user_id=?", (run["retry_delivery_id"], user["id"])).fetchone()
                original_run = row[0] if row else None
        page_param = request.query_params.get("page", "1")
        page = max(1, min(int(page_param) if page_param.isdigit() and len(page_param) < 6 else 1, max(1, (len(results)+23)//24)))
        target = request.query_params.get("job", "")
        if target.isdigit() and len(target) <= 10:
            position = next((i for i, j in enumerate(results) if j["id"] == int(target)), None)
            if position is not None:
                page = position // 24 + 1
        historical = json.loads(run["settings_json"])
        return render(request, "run_detail.html", run=run, results=results[(page-1)*24:page*24], total=len(results), page=page,
                      pages=max(1, (len(results)+23)//24), deliveries=deliveries,email_deliveries=email_deliveries,email_errors=email_digests.ERRORS,emailing=any(d["status"] in {"queued","sending"} for d in email_deliveries), original_run=original_run,
                      collection=collection, research=research, provider_requests=provider_requests, provider_codes=PROVIDER_CODES, provider_scopes=PROVIDER_SCOPES,
                      criteria={c["id"]: c for c in historical.get("criteria", []) if isinstance(c, dict) and isinstance(c.get("id"), str)})

    @app.post("/runs/{run_id}/cancel")
    async def cancel_run(request: Request, run_id: str):
        user = auth(request)
        await form(request)
        with Store(db_path) as store, store.db:
            store.db.execute("UPDATE app_runs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancel_requested' END,ended_at=CASE WHEN status='queued' THEN ? ELSE ended_at END WHERE id=? AND user_id=? AND status IN ('queued','running')", (now(),run_id,user["id"]))
        return RedirectResponse("/runs", 303)

    @app.post("/deliveries/{delivery_id}/retry")
    async def retry_delivery(request: Request, delivery_id: int):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            allowed = ["failed", "queued", "uncertain"] if data.get("accept_duplicate") == "on" else ["failed", "queued"]
            row = store.db.execute("SELECT d.status,r.status AS run_status FROM deliveries d JOIN app_runs r ON r.id=d.run_id WHERE d.id=? AND d.user_id=?", (delivery_id, user["id"])).fetchone()
            if not row or row["status"] not in allowed or row["run_status"] in {"queued", "running", "cancel_requested"}:
                raise HTTPException(400, "For an uncertain delivery, acknowledge that retrying may send a duplicate.")
            store.enqueue(user["id"], "notify", retry_delivery_id=delivery_id, accept_duplicate=data.get("accept_duplicate") == "on")
        return RedirectResponse("/runs", 303)

    @app.post('/email-deliveries/{identity}/retry')
    async def retry_digest_email(request:Request,identity:str):
        user=auth(request)
        data=await form(request)
        with Store(db_path) as store:
            row=store.db.execute('SELECT run_id FROM email_deliveries WHERE id=? AND user_id=?',(identity,user['id'])).fetchone()
            if not row:raise HTTPException(404,'Email delivery not found')
            accounts.throttle(store,[(f'digest-retry:{user["id"]}',5)])
            email_digests.retry(store,user['id'],identity,data.get('expected'),data.get('accept_duplicate')=='on')
        return RedirectResponse('/runs/'+row['run_id'],303)

    @read_page("/export")
    def export(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            jobs = workspace_inbox(store, user["id"], full=True)
            for job in jobs:
                if job['application']:
                    job['application']=applications.get(store,user['id'],job['id'],history=True,history_limit=None)
        return JSONResponse([{k: j[k] for k in ["id", "public_slug", "title", "company", "url", "state", "notes", "labels", "overrides", "company_marks", "effective_overrides", "assessment", "ranking", "stale", "application"]} for j in jobs], headers={"Content-Disposition": 'attachment; filename="job-radar.json"'})

    @app.get("/account")
    async def account(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            devices=sessions.devices(store,user['id'])
        return render(request, "account.html",devices=devices)

    @app.post('/account/sessions/revoke')
    async def revoke_session(request: Request):
        user=auth(request)
        data=await form(request)
        recent_auth(request,data)
        with Store(db_path) as store:
            if data.get('device_id'):
                sessions.revoke(store,user['id'],str(data['device_id']))
            else:
                sessions.revoke(store,user['id'],except_device=user.get('session_id'))
        return RedirectResponse('/account?saved=1',303)

    @app.post("/account/password")
    async def change_password(request: Request):
        user = auth(request)
        data = await form(request)
        if not user['password_enabled']:
            recent_auth(request,data)
        with Store(db_path) as store:
            row = store.db.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
            if user['password_enabled'] and not password_matches(row[0], str(data.get("current", ""))):
                raise HTTPException(400, "Current password was not accepted")
            encoded = password_hash(str(data.get("password", "")))
            with store.db:
                from job_radar.platform.password_recovery import cancel
                cancel(store,user["id"])
                store.db.execute("UPDATE users SET password_hash=?,password_enabled=1 WHERE id=?", (encoded, user["id"]))
                store.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
                store.db.execute('DELETE FROM session_devices WHERE user_id=?',(user['id'],))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    from job_radar.web.workspace_routes import install as install_workspace
    install_workspace(app,db_path,vault,render,form,auth,recent_auth,read_page)
    from job_radar.web.application_routes import install as install_applications
    install_applications(app,db_path,render,form,auth,detail,read_page)
    from job_radar.web.auth_routes import install
    admin_page=install(app,db_path,vault,google_config,render,form,auth,recent_auth,session_response)
    return app
