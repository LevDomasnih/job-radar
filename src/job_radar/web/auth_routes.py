"""Registration, optional Google identity and administrator admission controls."""
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from job_radar.platform import accounts, google_auth, sessions, mail
from job_radar.platform.security import digest, password_hash
from job_radar.platform.store import Store
from job_radar.storage.repository import now
from job_radar.web.navigation import destination


def install(app,db_path,vault,config,render,form,auth,recent_auth,session_response):
    def anonymous_csrf(request,response,token):
        response.set_cookie('jr_login_csrf',token,httponly=True,secure=app.state.secure_cookies,samesite='strict',max_age=3600)
        return response

    def admission_limit(request,store,kind):
        ip=request.client.host if request.client else 'unknown'
        try:
            accounts.throttle(store,[(kind+':'+ip,10 if kind=='registration' else 30),(kind+':global',100 if kind=='registration' else 300)])
        except ValueError:
            raise HTTPException(429,'Too many attempts. Try again in 15 minutes.') from None

    def registration_received(request):
        return render(request,'auth_result.html',heading='Registration received',message='Thanks for signing up. New accounts are waiting for administrator approval. We’ll email you when your account is ready. Already registered? Sign in with your existing credentials.')

    @app.get('/register')
    async def register_page(request:Request):
        if request.state.user:return RedirectResponse('/',303)
        existing=request.cookies.get('jr_login_csrf','')
        csrf=existing if re.fullmatch(r'[A-Za-z0-9_-]{43}',existing) else secrets.token_urlsafe(32)
        return anonymous_csrf(request,render(request,'login.html',registering=True,csrf=csrf,email=''),csrf)

    @app.post('/register')
    async def register(request:Request):
        if request.state.user:return RedirectResponse('/',303)
        data=await form(request,False)
        with Store(db_path) as store:admission_limit(request,store,'registration')
        try:
            email=accounts.email_address(data.get('email',''))
            encoded=password_hash(str(data.get('password','')))
            with Store(db_path) as store:
                accounts.local_signup(store,email,encoded)
        except ValueError as error:
            if str(error)=='An account already exists for this email':
                return registration_received(request)
            messages={'Enter a valid email address','Use a password of 12–256 characters'}
            message=str(error) if str(error) in messages else 'If you already registered, sign in with your existing credentials. Otherwise contact an administrator.'
            response=render(request,'login.html',registering=True,email=str(data.get('email',''))[:254],errors={'form':message})
            response.status_code=400
            return response
        return registration_received(request)

    @app.post('/auth/google/start')
    async def google_start(request:Request):
        if not config:raise HTTPException(404,'Google sign-in is not configured')
        data=await form(request,bool(request.state.user))
        action=str(data.get('action','signin'))
        if action not in {'signin','link','confirm'}:raise HTTPException(400,'Choose a valid Google sign-in action')
        user=request.state.user
        if action!='signin':
            user=auth(request)
            if action=='link':recent_auth(request,data)
        elif user:
            raise HTTPException(400,'Sign out before signing into another account')
        next_url=destination(data.get('next'),'/account' if action!='signin' else '/')
        invite_hash=digest(str(data['invite_token'])) if data.get('invite_token') else None
        with Store(db_path) as store:
            admission_limit(request,store,'google')
            if invite_hash and not accounts.invitation(store,token_hash=invite_hash):raise HTTPException(400,'Invitation is invalid or expired')
            url,name,browser=google_auth.start(store,vault,config,action,next_url,data.get('remember')=='on',user,invite_hash)
        response=RedirectResponse(url,303)
        response.set_cookie(name,browser,httponly=True,secure=app.state.secure_cookies,samesite='lax',max_age=600,path=google_auth.CALLBACK)
        return response

    @app.get(google_auth.CALLBACK)
    async def google_callback(request:Request):
        if not config:raise HTTPException(404,'Google sign-in is not configured')
        state=request.query_params.get('state','')
        name=google_auth.cookie_name(state)
        try:
            if len(request.url.query)>10000 or any(len(request.query_params.getlist(k))!=1 for k in request.query_params):
                raise google_auth.GoogleError('Invalid Google sign-in response. Start again.')
            with Store(db_path) as store:
                transaction=google_auth.claim(store,vault,config,state,request.cookies.get(name,''),request.state.user)
            if request.query_params.get('error'):
                raise google_auth.GoogleError('Google sign-in was cancelled or denied. You can try again or use your password.')
            identity=await app.state.google.identity(request.query_params.get('code'),transaction)
            action=transaction['action']
            with Store(db_path) as store:
                if action in {'link','confirm'}:
                    with store.db:
                        store.db.execute('BEGIN IMMEDIATE')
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
                    uid,active=accounts.google_signin(store,identity,transaction['invite_hash'])
                    if not active:
                        response=render(request,'auth_result.html',heading='Waiting for approval',message='Your Google account is registered and waiting for administrator approval. We’ll email you when it is ready. You can then sign in and set up your own keys.')
                    else:
                        setup=store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?',(uid,)).fetchone()
                        target='/setup' if setup and not setup[0] else transaction['next_url']
                        response=session_response(request,store,uid,transaction['trusted'],target)
        except (google_auth.GoogleError,ValueError,sqlite3.IntegrityError) as error:
            safe={'Use the Google account matching the invited email','Invitation is invalid or expired','This account is disabled. Contact an administrator.','An account already uses this email. Sign in with its password and connect Google in Account, or contact an administrator.','Enter a valid email address'}
            message=str(error) if isinstance(error,google_auth.GoogleError) or str(error) in safe else 'This account could not be linked. Return to sign-in and try again.'
            response=render(request,'auth_result.html',heading='Sign-in could not be completed',message=message)
            response.status_code=400
        response.delete_cookie(name,path=google_auth.CALLBACK)
        return response

    @app.get('/account/confirm')
    async def confirm_page(request:Request):
        user=auth(request)
        if not config or not user['google_linked']:raise HTTPException(400,'Google confirmation is unavailable. Use your password or contact the server operator.')
        return render(request,'confirm_google.html',next_url=destination(request.query_params.get('next'),'/account'))

    @app.post('/account/google/unlink')
    async def unlink_google(request:Request):
        user=auth(request)
        data=await form(request)
        recent_auth(request,data)
        if not user['password_enabled']:raise HTTPException(400,'Add a password before disconnecting Google')
        with Store(db_path) as store,store.db:
            store.db.execute('DELETE FROM google_identities WHERE user_id=?',(user['id'],))
            sessions.revoke(store,user['id'])
        response=RedirectResponse('/login',303)
        response.delete_cookie('jr_session')
        return response

    @app.get('/admin')
    async def admin_page(request:Request):
        auth(request,True)
        selected=request.query_params.get('view','pending')
        if selected not in {'pending','approved','disabled'}:selected='pending'
        query=request.query_params.get('q','')[:200].strip()
        value=request.query_params.get('page','1')
        page=max(1,min(10000,int(value))) if value.isdigit() and len(value)<6 else 1
        with Store(db_path) as store:
            if request.method=='POST' and request.url.path.startswith('/admin/users/'):
                target=store.db.execute('SELECT approval_status FROM users WHERE id=?',(request.url.path.split('/')[3],)).fetchone()
                if target:selected=target[0]
            counts={r[0]:r[1] for r in store.db.execute('SELECT approval_status,count(*) FROM users GROUP BY approval_status')}
            # Only account access metadata. No other user's private workspace data.
            count=store.db.execute('SELECT count(*) FROM users WHERE approval_status=? AND instr(lower(email),?)>0',(selected,query.lower())).fetchone()[0]
            pages=max(1,(count+49)//50);page=min(page,pages)
            users=[dict(r) for r in store.db.execute('SELECT id,email,is_admin,active,approval_status,password_enabled,email_verified_at,created_at,EXISTS(SELECT 1 FROM google_identities g WHERE g.user_id=users.id) AS google_linked FROM users WHERE approval_status=? AND instr(lower(email),?)>0 ORDER BY created_at DESC LIMIT 50 OFFSET ?',(selected,query.lower(),(page-1)*50))]
            ids=[account['id'] for account in users]
            notices={r['user_id']:dict(r) for r in store.db.execute('SELECT user_id,id,status,attempts,error_code,updated_at FROM approval_emails WHERE user_id IN ('+','.join('?' for _ in ids)+')',ids)} if ids else {}
            state=store.db.execute('SELECT status,heartbeat FROM mail_state WHERE id=1').fetchone()
            mail_status=state['status'] if state and time.time()-state['heartbeat']<180 else 'offline'
            for account in users:account['notice']=notices.get(account['id'])
        return render(request,'admin.html',users=users,counts=counts,mail_status=mail_status,selected=selected,q=query,page=page,pages=pages)

    @app.post('/admin/users/{user_id}')
    async def user_access(request:Request,user_id:str):
        actor=auth(request,True)
        data=await form(request)
        recent_auth(request,data)
        if user_id==actor['id']:raise HTTPException(400,'You cannot change your own account access')
        action=str(data.get('action',''))
        mapping={'approve':('pending','approved',1),'disable':(None,'disabled',0),'enable':('disabled','approved',1)}
        if action not in mapping:raise HTTPException(400,'Choose a valid account action')
        expected,status,active=mapping[action]
        with Store(db_path) as store,store.db:
            store.db.execute('BEGIN IMMEDIATE')
            row=store.db.execute('SELECT approval_status,email FROM users WHERE id=?',(user_id,)).fetchone()
            if not row:raise HTTPException(404,'Account not found')
            if data.get('expected')!=row[0] or expected and expected!=row[0]:raise HTTPException(409,'This account changed. Refresh the administrator dashboard.')
            store.db.execute('UPDATE users SET active=?,approval_status=? WHERE id=?',(active,status,user_id))
            store.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
            store.db.execute('DELETE FROM session_devices WHERE user_id=?',(user_id,))
            if action in {'approve','enable'}:mail.enqueue(store,user_id,row['email'])
            if not active:
                store.db.execute("UPDATE app_runs SET status='cancelled' WHERE user_id=? AND status='queued'",(user_id,))
                store.db.execute("UPDATE approval_emails SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),user_id))
        return RedirectResponse('/admin?'+urlencode({'view':row[0],'saved':'1'}),303)

    @app.post('/admin/users/{user_id}/email')
    async def retry_email(request:Request,user_id:str):
        auth(request,True)
        data=await form(request)
        recent_auth(request,data)
        with Store(db_path) as store,store.db:
            store.db.execute('BEGIN IMMEDIATE')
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
