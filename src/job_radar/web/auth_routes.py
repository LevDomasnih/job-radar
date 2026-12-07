"""Registration, optional Google identity and administrator admission controls."""
import os
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.concurrency import run_in_threadpool

from job_radar.platform import accounts, diagnostics, google_auth, sessions, mail, maintenance, operations, shared_telegram, email_verification as verification
from job_radar.platform.models import normalize_timezone
from job_radar.platform.security import digest, password_hash
from job_radar.platform.store import Store
from job_radar.storage.repository import now
from job_radar.web.navigation import destination


def install(app, forms,db_path,vault,config,render,auth,recent_auth,session_response,read_page):
    def operations_destination(data):
        period=data.get('ops_period','30')
        if period not in {'7','30','90','all'}:period='30'
        return '/admin?'+urlencode({'view':'operations','period':period,'q':str(data.get('ops_q',''))[:200],'saved':'1'})
    def anonymous_csrf(request,response,token):
        response.set_cookie('jr_login_csrf',token,httponly=True,secure=app.state.secure_cookies,samesite='strict',max_age=3600)
        return response

    def admission_limit(request,store,kind):
        ip=request.client.host if request.client else 'unknown'
        try:
            accounts.throttle(store,[(kind+':'+ip,10 if kind=='registration' else 30),(kind+':global',100 if kind=='registration' else 300)])
        except ValueError:
            raise HTTPException(429,'Too many attempts. Try again in 15 minutes.') from None

    def csrf_value(request):
        existing=request.cookies.get('jr_login_csrf','')
        return existing if re.fullmatch(r'[A-Za-z0-9_-]{43}',existing) else secrets.token_urlsafe(32)

    def registration_received(request,email):
        csrf=csrf_value(request)
        return anonymous_csrf(request,render(request,'registration_pending.html',email=email,csrf=csrf),csrf)

    def invalid_verification(request):
        response=render(request,'verification_expired.html')
        response.status_code=400
        response.delete_cookie('jr_email_setup',path='/register/complete')
        return response

    def password_page(request,error=None):
        try:
            with Store(db_path) as store:
                row=verification.proof(store,request.cookies.get('jr_email_setup',''))
                email=row['email']
                approval_required=accounts.require_admin_approval(store)
        except ValueError:
            return invalid_verification(request)
        csrf=csrf_value(request)
        response=render(request,'registration_password.html',email=email,approval_required=approval_required,csrf=csrf,errors={'form':error} if error else {})
        response.status_code=400 if error else 200
        return anonymous_csrf(request,response,csrf)

    @read_page('/register')
    def register_page(request:Request):
        if request.state.user:return RedirectResponse('/',303)
        csrf=csrf_value(request)
        with Store(db_path) as store:
            approval_required=accounts.require_admin_approval(store)
        return anonymous_csrf(request,render(request,'login.html',registering=True,approval_required=approval_required,csrf=csrf,email=''),csrf)

    @app.post('/register')
    def register(request:Request, data=Depends(forms.anonymous)):
        if request.state.user:return RedirectResponse('/',303)
        with Store(db_path) as store:
            admission_limit(request,store,'registration')
            approval_required=accounts.require_admin_approval(store)
        try:
            email=accounts.email_address(data.get('email',''))
            with Store(db_path) as store:
                verification.request(store,vault,email,timezone=data.get('timezone'))
        except ValueError as error:
            messages={'Enter a valid email address'}
            message=str(error) if str(error) in messages else 'If you already registered, sign in with your existing credentials. Otherwise contact an administrator.'
            response=render(request,'login.html',registering=True,approval_required=approval_required,email=str(data.get('email',''))[:254],errors={'form':message})
            response.status_code=400
            return response
        return registration_received(request,email)

    @read_page('/verify-email')
    def verification_link(request:Request):
        if request.state.user:raise HTTPException(400,'Sign out before completing another registration.')
        if len(request.url.query)>128 or set(request.query_params)!={'token'} or len(request.query_params.getlist('token'))!=1:
            return invalid_verification(request)
        token=request.query_params.get('token','')
        try:
            with Store(db_path) as store:verification.proof(store,token)
        except ValueError:
            return invalid_verification(request)
        # GET is deliberately read-only: mail scanners cannot consume the proof.
        # Clear the bearer URL before rendering a form or any navigation links.
        # Only this redirect uses no-referrer; the clean form keeps same-origin
        # so browsers send a verifiable Origin on its POST.
        response=RedirectResponse('/register/complete',303)
        # Lax admits the top-level GET redirect from webmail. Strict would
        # withhold a newly set proof cookie across that cross-site chain.
        # The consuming POST still requires origin and anonymous CSRF proof.
        response.set_cookie('jr_email_setup',token,httponly=True,secure=app.state.secure_cookies,
                            samesite='lax',max_age=1800,path='/register/complete')
        return response

    @read_page('/register/complete')
    def complete_page(request:Request):
        if request.state.user:raise HTTPException(400,'Sign out before completing another registration.')
        return password_page(request)

    @app.post('/register/complete')
    def complete_registration(request:Request, data=Depends(forms.anonymous_password)):
        if request.state.user:raise HTTPException(400,'Sign out before completing another registration.')
        with Store(db_path) as store:
            admission_limit(request,store,'verification')
            try:verification.proof(store,request.cookies.get('jr_email_setup',''))
            except ValueError:return invalid_verification(request)
        password=str(data.get('password',''))
        if password!=str(data.get('password_confirmation','')):
            return password_page(request,'Passwords do not match.')
        try:
            encoded=password_hash(password)
        except ValueError:
            return password_page(request,'Use a password of 12–256 characters')
        try:
            with Store(db_path) as store:
                uid=verification.complete(store,request.cookies.get('jr_email_setup',''),encoded,timezone=data.get('timezone'))
                approved=bool(store.db.execute("SELECT 1 FROM users WHERE id=? AND active=1 AND approval_status='approved'",(uid,)).fetchone())
                response=session_response(request,store,uid,False,'/overview') if approved else RedirectResponse('/register/done',303)
        except ValueError:
            return invalid_verification(request)
        response.delete_cookie('jr_email_setup',path='/register/complete')
        return response

    @read_page('/register/done')
    def registration_done(request:Request):
        return render(request,'auth_result.html',heading='Waiting for approval',message='We’ll email you when your account is approved.')

    async def google_start_form(request:Request):
        if not config:raise HTTPException(404,'Google sign-in is not configured')
        async with forms.password(request, bool(request.state.user)) as data:
            yield data

    @app.post('/auth/google/start')
    def google_start(request:Request, data=Depends(google_start_form)):
        if not config:raise HTTPException(404,'Google sign-in is not configured')
        action=str(data.get('action','signin'))
        if action not in {'signin','link','confirm'}:raise HTTPException(400,'Choose a valid Google sign-in action')
        user=request.state.user
        if action!='signin':
            user=auth(request)
            if action=='link':recent_auth(request,data)
        elif user:
            raise HTTPException(400,'Sign out before signing into another account')
        next_url=destination(data.get('next'),'/account' if action!='signin' else '/overview')
        invite_hash=digest(str(data['invite_token'])) if data.get('invite_token') else None
        with Store(db_path) as store:
            admission_limit(request,store,'google')
            if invite_hash and not accounts.invitation(store,token_hash=invite_hash):raise HTTPException(400,'Invitation is invalid or expired')
            url,name,browser=google_auth.start(store,vault,config,action,next_url,data.get('remember')=='on',user,invite_hash)
        response=RedirectResponse(url,303)
        response.set_cookie(name,browser,httponly=True,secure=app.state.secure_cookies,samesite='lax',max_age=600,path=google_auth.CALLBACK)
        reg_tz = normalize_timezone(data.get('timezone'), default='') if action == 'signin' else ''
        if reg_tz:
            response.set_cookie('jr_reg_tz', reg_tz, httponly=True, secure=app.state.secure_cookies, samesite='lax', max_age=600, path=google_auth.CALLBACK)
        return response

    @app.get(google_auth.CALLBACK)
    async def google_callback(request:Request):
        if not config:raise HTTPException(404,'Google sign-in is not configured')
        state=request.query_params.get('state','')
        name=google_auth.cookie_name(state)
        try:
            if len(request.url.query)>10000 or any(len(request.query_params.getlist(k))!=1 for k in request.query_params):
                raise google_auth.GoogleError('Invalid Google sign-in response. Start again.')
            def claim():
                with Store(db_path) as store:
                    transaction=google_auth.claim(store,vault,config,state,request.cookies.get(name,''),request.state.user)
                return transaction
            transaction=await run_in_threadpool(claim)
            if request.query_params.get('error'):
                raise google_auth.GoogleError('Google sign-in was cancelled or denied. You can try again or use your password.')
            identity=await app.state.google.identity(request.query_params.get('code'),transaction)
            def finish():
                action=transaction['action']
                with Store(db_path) as store:
                    if action in {'link','confirm'}:
                        with store.transaction():

                            user=store.session(request.cookies.get('jr_session',''))
                            if not user or user['id']!=transaction['user_id'] or user['session_id']!=transaction['device_id']:
                                raise google_auth.GoogleError('Your session ended. Sign in again before connecting Google.')
                            if action=='link':
                                if time.time()-user['authenticated_at']>sessions.RECENT_AUTH:
                                    raise google_auth.GoogleError('Password confirmation expired. Return to Account and try again.')
                                if identity['email']!=user['email'].lower():
                                    raise google_auth.GoogleError('Choose the Google account matching your Job Radar email.')
                                other=store.db.execute('SELECT user_id,subject FROM google_identities WHERE subject=? OR user_id=?',(identity['sub'],user['id'])).fetchall()
                                if any(r['user_id']!=user['id'] or r['subject']!=identity['sub'] for r in other):
                                    raise google_auth.GoogleError('This Google identity is already linked. Disconnect the previous link or contact an administrator.')
                                store.db.execute('INSERT OR IGNORE INTO google_identities VALUES (?,?,?,?)',(identity['sub'],user['id'],identity['email'],now()))
                                if identity['authoritative']:
                                    store.db.execute('UPDATE users SET email_verified_at=? WHERE id=?',(now(),user['id']))
                            elif not store.db.execute('SELECT 1 FROM google_identities WHERE subject=? AND user_id=?',(identity['sub'],user['id'])).fetchone():
                                raise google_auth.GoogleError('Confirm with the Google account connected to this workspace.')
                            store.db.execute('UPDATE session_devices SET authenticated_at=? WHERE id=? AND user_id=?',(time.time(),user['session_id'],user['id']))
                        request.state.force_rotation=True
                        response=RedirectResponse(transaction['next_url'],303)
                    else:
                        if request.state.user:raise google_auth.GoogleError('You are already signed in. Sign out before switching accounts.')
                        linked=store.db.execute('SELECT user_id FROM google_identities WHERE subject=?',(identity['sub'],)).fetchone()
                        if not identity['authoritative'] and not linked and not transaction['invite_hash']:
                            # A third-party Google email claim is not current mailbox
                            # proof. Do not bind it to a new account implicitly.
                            existing=store.db.execute('SELECT 1 FROM users WHERE email=? AND password_enabled=1 AND email_verified_at IS NOT NULL',(identity['email'],)).fetchone()
                            if existing:
                                raise google_auth.GoogleError('Sign in with your password once, then connect Google in Account to use this Google account.')
                            verification.request(store,vault,identity['email'],timezone=request.cookies.get('jr_reg_tz'))
                            response=registration_received(request,identity['email'])
                        else:
                            uid,active=accounts.google_signin(store,identity,transaction['invite_hash'],timezone=request.cookies.get('jr_reg_tz'))
                            owner=store.db.execute('SELECT email_verified_at FROM users WHERE id=?',(uid,)).fetchone()
                            if not active and not owner['email_verified_at']:
                                verification.request(store,vault,identity['email'],timezone=request.cookies.get('jr_reg_tz'))
                                response=registration_received(request,identity['email'])
                            elif not active:
                                response=render(request,'auth_result.html',heading='Waiting for approval',message='We’ll email you when your account is approved.')
                            else:
                                response=session_response(request,store,uid,transaction['trusted'],transaction['next_url'])
                return response
            response=await run_in_threadpool(finish)
        except (google_auth.GoogleError,ValueError,sqlite3.IntegrityError) as error:
            safe={'Use the Google account matching the invited email','Invitation is invalid or expired','This account is disabled. Contact an administrator.','An account already uses this email. Sign in with its password and connect Google in Account, or contact an administrator.','This account has a different Google connection. Sign in with your password and manage Google in Account.','Enter a valid email address'}
            message=str(error) if isinstance(error,google_auth.GoogleError) or str(error) in safe else 'This account could not be linked. Return to sign-in and try again.'
            response=await run_in_threadpool(render,request,'auth_result.html',heading='Sign-in could not be completed',message=message)
            response.status_code=400
        response.delete_cookie(name,path=google_auth.CALLBACK)
        response.delete_cookie('jr_reg_tz',path=google_auth.CALLBACK)
        return response

    @read_page('/account/confirm')
    def confirm_page(request:Request):
        user=auth(request)
        if not config or not user['google_linked']:raise HTTPException(400,'Google confirmation is unavailable. Use your password or contact the server operator.')
        return render(request,'confirm_google.html',next_url=destination(request.query_params.get('next'),'/account'))

    @app.post('/account/google/unlink')
    def unlink_google(request:Request, data=Depends(forms.authenticated_password)):
        user=auth(request)
        recent_auth(request,data)
        if not user['password_enabled']:raise HTTPException(400,'Add a password before disconnecting Google')
        with Store(db_path) as store,store.transaction():
            store.db.execute('DELETE FROM google_identities WHERE user_id=?',(user['id'],))
            sessions.revoke(store,user['id'])
            store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?',(user['id'],))
        response=RedirectResponse('/login',303)
        response.delete_cookie('jr_session')
        return response

    @read_page('/admin')
    def admin_page(request:Request):
        auth(request,True)
        selected=request.query_params.get('view','pending')
        if request.url.path.startswith('/admin/operations/') or getattr(request.state,'safe_form',{}).get('return_operations')=='on':selected='operations'
        if request.url.path.startswith('/admin/telegram-bot'):selected='telegram'
        if request.url.path.startswith('/admin/mcp'):selected='mcp'
        if request.url.path.startswith('/admin/maintenance/'):selected='health'
        if selected=='mcp':
            from job_radar.platform import mcp_oauth
            if not mcp_oauth.enabled():
                raise HTTPException(404,'Remote MCP is disabled on this server')
            with Store(db_path) as store:
                mcp_config=mcp_oauth.load_config(store)
                mcp_defaults=mcp_oauth.env_defaults()
                mcp_summary=mcp_oauth.admin_summary(store,queue=getattr(app.state,'mcp_queue',None))
            return render(request,'admin_mcp.html',active='admin',selected='mcp',mcp_config=mcp_config,mcp_defaults=mcp_defaults,mcp_summary=mcp_summary,mcp_url=(os.getenv('JOB_RADAR_PUBLIC_ORIGIN','').rstrip('/')+'/mcp'),suppress_saved_banner=True)
        if selected=='telegram':
            with Store(db_path) as store:
                bot_summary=shared_telegram.summary(store,vault)
            defaults={
                'name':shared_telegram.DEFAULT_BOT_NAME,
                'short_description':shared_telegram.DEFAULT_SHORT_DESCRIPTION,
                'description':shared_telegram.DEFAULT_DESCRIPTION,
            }
            return render(request,'admin_telegram.html',active='admin',selected='telegram',bot=bot_summary,defaults=defaults,suppress_saved_banner=True)
        if selected=='health':
            window=request.query_params.get('window','24h')
            if window not in {'1h','24h','7d','30d'}:window='24h'
            with Store(db_path) as store:
                health=diagnostics.snapshot(store,db_path=db_path,since_seconds=diagnostics.parse_since(window),limit=40,vault=vault)
            return render(request,'admin_health.html',active='admin',selected='health',window=window,health=health)
        if selected=='operations':
            draft=getattr(request.state,'safe_form',{}) if request.method=='POST' else {}
            query=draft.get('ops_q',request.query_params.get('q',''))[:200].strip()
            period=draft.get('ops_period',request.query_params.get('period','30'))
            if period not in {'7','30','90','all'}:period='30'
            raw=request.query_params.get('page','1')
            page=int(raw) if raw.isdigit() and len(raw)<6 else 1
            with Store(db_path) as store:report=operations.report(store,query,period,page,vault=vault)
            return render(request,'admin_operations.html',active='admin',selected='operations',**report)
        if selected not in {'unverified','pending','approved','disabled'}:selected='pending'
        query=request.query_params.get('q','')[:200].strip()
        value=request.query_params.get('page','1')
        page=max(1,min(10000,int(value))) if value.isdigit() and len(value)<6 else 1
        with Store(db_path) as store:
            if request.method=='POST' and request.url.path.startswith('/admin/users/'):
                target=store.db.execute('SELECT approval_status,email_verified_at FROM users WHERE id=?',(request.url.path.split('/')[3],)).fetchone()
                if target:selected='unverified' if target[0]=='pending' and not target[1] else target[0]
            counts={r[0]:r[1] for r in store.db.execute("SELECT CASE WHEN approval_status='pending' AND email_verified_at IS NULL THEN 'unverified' ELSE approval_status END,count(*) FROM users GROUP BY 1")}
            where="approval_status='pending' AND email_verified_at IS NULL" if selected=='unverified' else "approval_status='pending' AND email_verified_at IS NOT NULL" if selected=='pending' else 'approval_status=?'
            params=() if selected in {'unverified','pending'} else (selected,)
            # Only account access metadata. No other user's private workspace data.
            count=store.db.execute('SELECT count(*) FROM users WHERE '+where+' AND instr(lower(email),?)>0',(*params,query.lower())).fetchone()[0]
            pages=max(1,(count+49)//50);page=min(page,pages)
            users=[dict(r) for r in store.db.execute('SELECT id,email,is_admin,active,approval_status,password_enabled,email_verified_at,created_at,EXISTS(SELECT 1 FROM google_identities g WHERE g.user_id=users.id) AS google_linked FROM users WHERE '+where+' AND instr(lower(email),?)>0 ORDER BY created_at DESC LIMIT 50 OFFSET ?',(*params,query.lower(),(page-1)*50))]
            ids=[account['id'] for account in users]
            notices={r['user_id']:dict(r) for r in store.db.execute('SELECT user_id,id,status,attempts,error_code,updated_at FROM approval_emails WHERE user_id IN ('+','.join('?' for _ in ids)+')',ids)} if ids else {}
            state=store.db.execute('SELECT status,heartbeat FROM mail_state WHERE id=1').fetchone()
            mail_status=state['status'] if state and time.time()-state['heartbeat']<180 else 'offline'
            for account in users:
                account['notice']=notices.get(account['id'])
                item=store.db.execute('SELECT status,error_code,expires_at,attempts FROM email_verifications WHERE user_id=? ORDER BY requested_at DESC LIMIT 1',(account['id'],)).fetchone()
                account['verification']=dict(item) if item else None
            policy=accounts.registration_policy(store)
            admin_settings=store.settings(request.state.user['id'])
            admin_telegram_ready=bool(shared_telegram.is_usable(store,request.state.user['id'],admin_settings) and (admin_settings.telegram_chat or admin_settings.telegram_command_user))
        return render(request,'admin.html',users=users,counts=counts,mail_status=mail_status,selected=selected,q=query,page=page,pages=pages,policy=policy,admin_notify_telegram=admin_settings.admin_pending_approval_telegram,admin_telegram_ready=admin_telegram_ready)

    @app.post('/admin/notifications')
    def update_admin_notifications(request:Request, data=Depends(forms.authenticated)):
        actor=auth(request,True)
        enabled=data.get('admin_pending_approval_telegram')=='on'
        with Store(db_path) as store,store.transaction():
            settings=store.settings(actor['id'])
            settings.admin_pending_approval_telegram=enabled
            store.save_settings(actor['id'],settings)
            if not enabled:
                store.db.execute("UPDATE admin_pending_notifications SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),actor['id']))
        return RedirectResponse('/admin?view=pending&saved=1',303)

    @app.post('/admin/registration-policy')
    def update_registration_policy(request:Request, data=Depends(forms.authenticated_password)):
        auth(request,True)
        recent_auth(request,data)
        raw=str(data.get('require_admin_approval',''))
        if raw not in {'true','false'}:
            raise HTTPException(400,'Choose a valid registration approval policy')
        with Store(db_path) as store,store.transaction():
            accounts.set_require_admin_approval(store, raw=='true')
        return RedirectResponse('/admin?view=pending&saved=1',303)

    @app.post('/admin/maintenance/drain')
    def update_maintenance_drain(request: Request, data=Depends(forms.authenticated_password)):
        actor = auth(request, True)
        recent_auth(request, data)
        action = str(data.get('action', '')).strip()
        if action not in {'start', 'cancel'}:
            raise HTTPException(400, 'Choose a valid maintenance drain action.')
        with Store(db_path) as store:
            if action == 'start':
                maintenance.begin_drain(store, reason='manual_maintenance', actor_id=actor['id'])
            else:
                maintenance.end_drain(store, actor_id=actor['id'])
        return RedirectResponse('/admin?view=health&saved=1', 303)

    @app.post('/admin/approve-all-pending')
    def approve_all_pending(request:Request, data=Depends(forms.authenticated_password)):
        actor=auth(request,True)
        recent_auth(request,data)
        with Store(db_path) as store,store.transaction():
            rows=store.db.execute("""SELECT u.id,u.email FROM users u
                WHERE u.approval_status='pending' AND u.email_verified_at IS NOT NULL
                  AND u.id!=?
                  AND (u.password_enabled=1 OR EXISTS(SELECT 1 FROM google_identities g WHERE g.user_id=u.id))
                  AND NOT EXISTS(SELECT 1 FROM account_deletions d WHERE d.user_id=u.id)""",(actor['id'],)).fetchall()
            for row in rows:
                store.db.execute("UPDATE users SET active=1,approval_status='approved' WHERE id=?",(row['id'],))
                store.db.execute('DELETE FROM sessions WHERE user_id=?',(row['id'],))
                store.db.execute('DELETE FROM session_devices WHERE user_id=?',(row['id'],))
                mail.enqueue(store,row['id'],row['email'])
        return RedirectResponse('/admin?view=pending&saved=1',303)

    @app.post('/admin/users/{user_id}')
    def user_access(request:Request,user_id:str, data=Depends(forms.authenticated_password)):
        actor=auth(request,True)
        recent_auth(request,data)
        if user_id==actor['id']:raise HTTPException(400,'You cannot change your own account access')
        action=str(data.get('action',''))
        mapping={'approve':('pending','approved',1),'disable':(None,'disabled',0),'enable':('disabled','approved',1),'reopen':('disabled','pending',0)}
        if action not in mapping:raise HTTPException(400,'Choose a valid account action')
        expected,status,active=mapping[action]
        with Store(db_path) as store,store.transaction():

            if store.db.execute('SELECT 1 FROM account_deletions WHERE user_id=?',(user_id,)).fetchone():
                raise HTTPException(409,'This account is being deleted and cannot be re-enabled.')
            row=store.db.execute('SELECT approval_status,email,email_verified_at,password_enabled,EXISTS(SELECT 1 FROM google_identities WHERE user_id=users.id) AS google_linked FROM users WHERE id=?',(user_id,)).fetchone()
            if not row:raise HTTPException(404,'Account not found')
            if data.get('expected')!=row[0] or expected and expected!=row[0]:raise HTTPException(409,'This account changed. Refresh the administrator dashboard.')
            if active and (not row['email_verified_at'] or not (row['password_enabled'] or row['google_linked'])):
                raise HTTPException(409,'Email verification and sign-in setup are required before approving or enabling access.')
            if action=='reopen' and row['email_verified_at']:
                raise HTTPException(409,'Use Enable account for a verified registration.')
            store.db.execute('UPDATE users SET active=?,approval_status=? WHERE id=?',(active,status,user_id))
            store.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
            store.db.execute('DELETE FROM session_devices WHERE user_id=?',(user_id,))
            store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?',(user_id,))
            if action in {'approve','enable'}:mail.enqueue(store,user_id,row['email'])
            if not active:
                from job_radar.platform.password_recovery import cancel as cancel_recovery
                cancel_recovery(store,user_id)
                operations.stop_user(store,actor['id'],user_id)
                store.db.execute("UPDATE approval_emails SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),user_id))
                store.db.execute("UPDATE email_deliveries SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),user_id))
                verification.cancel(store,user_id)
        selected='unverified' if row[0]=='pending' and not row['email_verified_at'] else row[0]
        if data.get('return_operations')=='on':return RedirectResponse(operations_destination(data),303)
        return RedirectResponse('/admin?'+urlencode({'view':selected,'saved':'1'}),303)

    @app.post('/admin/operations/users/{user_id}/schedule')
    def admin_schedule(request:Request,user_id:str, data=Depends(forms.authenticated_password)):
        actor=auth(request,True)
        recent_auth(request,data)
        if data.get('action') not in {'pause','resume'} or data.get('expected') not in {'0','1'}:raise HTTPException(400,'Choose a valid schedule action')
        with Store(db_path) as store,store.transaction():

            try:operations.pause(store,actor['id'],user_id,data['action']=='pause',int(data['expected']))
            except LookupError:raise HTTPException(404,'Account not found')
            except ValueError as error:raise HTTPException(409,str(error))
        return RedirectResponse(operations_destination(data),303)

    @app.post('/admin/operations/users/{user_id}/runs/{run_id}/cancel')
    def admin_cancel(request:Request,user_id:str,run_id:str, data=Depends(forms.authenticated_password)):
        actor=auth(request,True)
        recent_auth(request,data)
        with Store(db_path) as store,store.transaction():

            try:operations.cancel(store,actor['id'],user_id,run_id,data.get('expected'))
            except LookupError:raise HTTPException(404,'Run not found')
            except ValueError as error:raise HTTPException(409,str(error))
        return RedirectResponse(operations_destination(data),303)

    @app.post('/admin/users/{user_id}/verification-email')
    def new_verification_email(request:Request,user_id:str, data=Depends(forms.authenticated_password)):
        auth(request,True)
        recent_auth(request,data)
        with Store(db_path) as store:
            admission_limit(request,store,'verification')
            row=store.db.execute('SELECT email,approval_status,email_verified_at FROM users WHERE id=?',(user_id,)).fetchone()
            if not row:raise HTTPException(404,'Account not found')
            if row['approval_status']!='pending' or row['email_verified_at']:
                raise HTTPException(409,'This registration changed. Refresh the administrator dashboard.')
            verification.request(store,vault,row['email'])
        return RedirectResponse('/admin?view=unverified&saved=1',303)

    @app.post('/admin/users/{user_id}/email')
    def retry_email(request:Request,user_id:str, data=Depends(forms.authenticated_password)):
        auth(request,True)
        recent_auth(request,data)
        with Store(db_path) as store,store.transaction():

            row=store.db.execute('SELECT e.status,u.active,u.approval_status FROM approval_emails e JOIN users u ON u.id=e.user_id WHERE e.user_id=?',(user_id,)).fetchone()
            if not row:raise HTTPException(404,'Approval email not found')
            if not row['active'] or row['approval_status']!='approved':raise HTTPException(409,'This account is not active')
            if row['status'] not in {'failed','uncertain','cancelled'} or data.get('expected')!=row['status']:
                raise HTTPException(409,'This email changed. Refresh the administrator dashboard.')
            if row['status']=='uncertain' and data.get('accept_duplicate')!='on':
                raise HTTPException(400,'A previous send may have succeeded. Acknowledge the possible duplicate before retrying.')
            store.db.execute("UPDATE approval_emails SET status='queued',attempts=0,next_attempt_at=0,error_code=NULL,updated_at=? WHERE user_id=?",(now(),user_id))
        return RedirectResponse('/admin?view=approved&saved=1',303)

    return admin_page
