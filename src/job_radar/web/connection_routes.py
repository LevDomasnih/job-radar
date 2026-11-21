import secrets
import time
from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from job_radar.platform.bot import controller
from job_radar.platform.models import Settings
from job_radar.platform.providers import OPENROUTER_MODELS, OPENROUTER_JEV_MODELS, UNAVAILABLE_TEXT_MODELS
from job_radar.platform.security import SECRET_KINDS, digest
from job_radar.platform.store import Store
from job_radar.platform import sessions
from job_radar.platform import mail, scheduling
from job_radar.platform import connections as connection_api
from job_radar.storage.repository import now


def install(app, auth, db_path, forms, read_page, recent_auth, render, vault):
    @read_page("/connections")
    def connections(request: Request):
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
                    command_status = "Listening · /run /track /links /history /help"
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
        allowed={'openrouter_model','openrouter_jev_model','screening','summaries','auto_reject','run_budget','monthly_budget','max_jobs','reject_threshold','queue_fresh_days','queue_max_age_days','queue_backlog_percent','telegram_chat','telegram_command_user','telegram_enabled','telegram_commands_enabled','notification_min','notification_limit','notify_review','email_enabled'}
        for key in allowed:
            if key in draft:
                values[key]=draft[key]=='on' if isinstance(values[key],bool) else draft[key]
            elif draft and isinstance(values[key],bool) and (key in {'summaries','auto_reject'} and section=='ai' or key=='telegram_commands_enabled' and section=='telegram' or key in {'email_enabled','telegram_enabled','notify_review'} and section=='notifications'):
                values[key]=False
        if draft and section=='schedule':
            schedule['draft_mode']=draft.get('mode', 'automatic' if draft.get('enabled')=='on' else 'manual')
            schedule['interval_value']=draft.get('interval_value',draft.get('interval_days',schedule['interval_value']))
            schedule['interval_unit']=draft.get('interval_unit','days')
        return render(request, "connections.html", settings=values,schedule=schedule,schedule_reasons=scheduling.REASONS, credentials=credentials,checks=checks,pending_link=pending_link,telegram_linked=bool(settings.telegram_command_user or settings.telegram_chat),section=section,command_status=command_status,email_verified=email_verified,email_available=email_available, openrouter_models=OPENROUTER_MODELS, openrouter_jev_models=OPENROUTER_JEV_MODELS, unavailable_text_models=UNAVAILABLE_TEXT_MODELS)

    @app.post("/connections/credentials/{kind}")
    async def credential(request: Request, kind: str, data=Depends(forms.authenticated_password)):
        user = auth(request)
        if kind not in SECRET_KINDS:
            raise HTTPException(404, "Connection not found")
        token = str(data.get("token", "")).strip()
        deleting = data.get("action") == "delete"
        def save_credential():
            recent_auth(request, data)
            with Store(db_path) as store:
                if deleting:
                    with store.transaction():
                        store.db.execute("DELETE FROM user_secrets WHERE user_id=? AND kind=?", (user["id"], kind))
                elif token:
                    store.save_secret(user["id"], kind, token, vault)
                if deleting or token:
                    with store.transaction():
                        store.db.execute('DELETE FROM connection_checks WHERE user_id=? AND kind=?', (user['id'], kind))
                        if kind == 'telegram':
                            store.db.execute('DELETE FROM telegram_links WHERE user_id=?', (user['id'],))
                return store.secret_status(user['id']).get(kind)
        updated = await run_in_threadpool(save_credential)
        if kind == 'telegram' and not deleting and token:
            result = await connection_api.check('telegram', token, app.state.connection_transport)
            code = secrets.token_urlsafe(32) if result['status'] == 'valid' else None
            stamp = time.time()
            def finish_telegram():
                with Store(db_path) as store, store.transaction():
                    if store.secret_status(user['id']).get('telegram') != updated:
                        return False
                    store.db.execute(
                        'INSERT INTO connection_checks VALUES (?,?,?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET secret_updated_at=excluded.secret_updated_at,status=excluded.status,checked_at=excluded.checked_at',
                        (user['id'], 'telegram', updated, result['status'], now()),
                    )
                    if code:
                        store.db.execute(
                            'INSERT INTO telegram_links VALUES (?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET bot_key=excluded.bot_key,code_hash=excluded.code_hash,created_at=excluded.created_at,expires_at=excluded.expires_at',
                            (user['id'], digest(token), digest(code), stamp, stamp + 600),
                        )
                        return True
                    return False
            if await run_in_threadpool(finish_telegram):
                return await run_in_threadpool(
                    render,
                    request,
                    'telegram_link.html',
                    telegram_url='https://t.me/' + result['username'] + '?start=' + code,
                    bot_username=result['username'],
                )
        return RedirectResponse("/connections?section=keys&saved=1", 303)

    @app.post('/connections/check/{kind}')
    async def check_connection(request:Request,kind:str, data=Depends(forms.authenticated_password)):
        user=auth(request)
        if kind not in {'openrouter','telegram'}:
            raise HTTPException(404,'Connection not found')
        def load():
            recent_auth(request,data)
            with Store(db_path) as store:
                token=store.secret(user['id'],kind,vault)
                updated=store.secret_status(user['id']).get(kind)
            return token,updated
        token,updated=await run_in_threadpool(load)
        if not token:
            raise HTTPException(400,'Save your credential before checking it.')
        result=await connection_api.check(kind,token,app.state.connection_transport)
        def save():
            with Store(db_path) as store,store.transaction():
                if store.secret_status(user['id']).get(kind)==updated:
                    store.db.execute('INSERT INTO connection_checks VALUES (?,?,?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET secret_updated_at=excluded.secret_updated_at,status=excluded.status,checked_at=excluded.checked_at',(user['id'],kind,updated,result['status'],now()))
        await run_in_threadpool(save)
        return RedirectResponse('/connections?section=keys&checked=1',303)

    @app.post('/connections/telegram/link')
    async def link_telegram(request:Request, data=Depends(forms.authenticated_password)):
        user=auth(request)
        def load():
            recent_auth(request,data)
            with Store(db_path) as store:
                token=store.secret(user['id'],'telegram',vault)
            return token
        token=await run_in_threadpool(load)
        if not token:
            raise HTTPException(400,'Save your Telegram bot token first.')
        result=await connection_api.check('telegram',token,app.state.connection_transport)
        if result['status']!='valid':
            raise HTTPException(400,'Telegram could not verify this bot. Check its saved token and try again.')
        code=secrets.token_urlsafe(32)
        stamp=time.time()
        def save():
            with Store(db_path) as store,store.transaction():
                if store.secret(user['id'],'telegram',vault)!=token:
                    raise HTTPException(409,'The bot token changed. Start linking again.')
                updated=store.secret_status(user['id']).get('telegram')
                if updated:
                    store.db.execute('INSERT INTO connection_checks VALUES (?,?,?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET secret_updated_at=excluded.secret_updated_at,status=excluded.status,checked_at=excluded.checked_at',(user['id'],'telegram',updated,'valid',now()))
                store.db.execute('INSERT INTO telegram_links VALUES (?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET bot_key=excluded.bot_key,code_hash=excluded.code_hash,created_at=excluded.created_at,expires_at=excluded.expires_at',(user['id'],digest(token),digest(code),stamp,stamp+600))
        await run_in_threadpool(save)
        return await run_in_threadpool(render,request,'telegram_link.html',telegram_url='https://t.me/'+result['username']+'?start='+code,bot_username=result['username'])

    @app.post('/connections/telegram/link/cancel')
    def cancel_telegram_link(request:Request, data=Depends(forms.authenticated)):
        user=auth(request)
        with Store(db_path) as store,store.transaction():
            store.db.execute('DELETE FROM telegram_links WHERE user_id=?',(user['id'],))
        return RedirectResponse('/connections?section=telegram&saved=1',303)

    @app.post('/connections/schedule')
    def save_schedule(request:Request, data=Depends(forms.authenticated_password)):
        user=auth(request)
        legacy='mode' not in data and 'schedule_editor' not in data and 'interval_days' in data
        mode=('automatic' if data.get('enabled')=='on' else 'manual') if legacy else data.get('mode')
        if mode not in {'automatic','manual'}:
            raise HTTPException(400,'Choose manual or automatic execution.')
        enabled=mode=='automatic'
        with Store(db_path) as store:
            previous=scheduling.get(store,user['id'])
            unit='days' if legacy else str(data.get('interval_unit',previous['interval_unit']))
            raw=str(data.get('interval_days' if legacy else 'interval_value',previous['interval_value']))
            if not enabled and not legacy:
                value,unit=previous['interval_value'],previous['interval_unit']
            else:
                if not raw.isascii() or not raw.isdigit() or len(raw)>4:
                    raise HTTPException(400,'Choose a whole number of hours or days.')
                value=int(raw)
            scheduling.interval_seconds(value,unit)
            if scheduling.accelerates(previous,enabled,value,unit):
                recent_auth(request,data)
            with store.transaction():
                current=scheduling.get(store,user['id'])
                if scheduling.accelerates(current,enabled,value,unit) and time.time()-(user.get('authenticated_at') or 0)>sessions.RECENT_AUTH:
                    raise HTTPException(428,'Schedule changed. Confirm your password and submit again.')
                scheduling.save(store,user['id'],enabled,value,unit=unit,start_when_ready=not legacy)
        return RedirectResponse('/connections?section=schedule&saved=1',303)

    @app.post("/connections")
    @app.post('/connections/{section}')
    def save_connections(request: Request,section:str='all', data=Depends(forms.authenticated_password)):
        user = auth(request)
        groups={'ai':{'screening','openrouter_model','openrouter_jev_model','summaries','auto_reject','run_budget','monthly_budget','max_jobs','reject_threshold'},'queue':{'queue_backlog_percent'},'telegram':{'telegram_chat','telegram_command_user','telegram_commands_enabled'},'notifications':{'email_enabled','telegram_enabled','notification_min','notification_limit','notify_review'}}
        if section not in {*groups,'all'}:
            raise HTTPException(404,'Settings section not found')
        allowed=set().union(*groups.values()) if section=='all' else groups[section].copy()
        if section=='telegram':
            allowed |= (groups['notifications']-{'email_enabled'}) if 'notification_min' in data else (groups['notifications']-{'email_enabled'}) & set(data)

        def merge(current):
            before=current.model_dump()
            values=dict(before)
            for key in allowed:
                if key=='email_enabled' and section!='notifications' and key not in data:continue
                if section=='telegram' and key in {'telegram_chat','telegram_command_user'} and data.get('update_destination')!='on':continue
                values[key]=data.get(key)=='on' if isinstance(before[key],bool) else data.get(key,values[key])
            settings=Settings.model_validate(values)
            sensitive=settings.run_budget>current.run_budget or settings.monthly_budget>current.monthly_budget or any(settings.model_dump()[k]!=before[k] for k in ['telegram_chat','telegram_command_user','telegram_commands_enabled'])
            return settings,sensitive

        # Verify passwords before taking a write lock, then merge again from
        # live settings under that lock (a CV upload may have completed meanwhile).
        with Store(db_path) as store:
            _,sensitive=merge(store.settings(user['id']))
        if sensitive:recent_auth(request,data)
        with Store(db_path) as store,store.transaction():

            settings,sensitive=merge(store.settings(user['id']))
            if sensitive and time.time()-(user.get('authenticated_at') or 0)>sessions.RECENT_AUTH:
                raise HTTPException(428,'Settings changed. Confirm your password and submit again.')
            if settings.email_enabled:
                owner=store.db.execute('SELECT email,email_verified_at FROM users WHERE id=?',(user['id'],)).fetchone()
                if not owner or not owner['email_verified_at']:
                    raise HTTPException(400,'Verify your sign-in email before enabling email notifications.')
                mail.mailbox(owner['email'])
            store.save_settings(user['id'],settings)
            if settings.email_enabled and section in {'all','notifications'} and data.get('email_enabled')=='on':
                store.db.execute('DELETE FROM email_opt_outs WHERE user_id=?',(user['id'],))
            if not settings.email_enabled:
                store.db.execute("UPDATE email_deliveries SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),user['id']))
        target_section=('notifications' if any(key in data for key in groups['notifications']) else 'telegram' if any(key in data for key in groups['telegram']) else 'ai') if section=='all' else section
        return RedirectResponse('/connections?section='+target_section+'&saved=1',303)

    return connections
