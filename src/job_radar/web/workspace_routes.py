"""Personal searches, daily overview, password recovery and account erasure."""
import re
import secrets
import time

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from job_radar.platform import accounts, applications, account_deletion, discovery, password_recovery, scheduling, search_presets, search_suggestions
from job_radar.platform.models import Settings
from job_radar.platform import search_preferences
from job_radar.platform.security import password_hash
from job_radar.platform.service import inbox
from job_radar.platform.store import Store
from job_radar.web.search_setup import current_search


def install(app,db_path,vault,render,form,auth,recent_auth,read_page):
    def search_page(request,store,user_id,**context):
        settings=store.settings(user_id)
        if settings.location_setup and 'entries' in context and all(isinstance(e,discovery.DiscoverySearch) for e in context['entries']):
            context['entries']=discovery.role_searches(context['entries'])
        ident=request.query_params.get('suggestion')
        suggestion=search_suggestions.get(store,user_id,ident)
        if ident and not suggestion:raise HTTPException(404,'Suggestions not found')
        return render(request,'searches.html',library=search_presets.listing(store,user_id),
            current_search=current_search(settings),advanced_open=request.query_params.get('advanced')=='1' or request.method=='POST' and (request.url.path=='/searches' or request.url.path.startswith('/searches/presets/')),
            plan_version=search_presets.plan_version(settings),legacy=settings.searches is None,
            suggestion=search_suggestions.present(suggestion,settings),suggestion_token=secrets.token_urlsafe(24),
            suggestion_profile=search_suggestions.profile_hash(settings),suggestion_ready=search_suggestions.ready(settings),
            suggestion_key='openrouter' in store.secret_status(user_id),
            employment_types=search_preferences.EMPLOYMENT,posting_languages=search_preferences.LANGUAGES,
            shared_locations=settings.location_setup is not None,
            shared_languages=search_preferences.shared_languages(settings),
            presets=discovery.PRESETS,levels=discovery.LEVELS,regions=discovery.REGIONS,**context)

    @read_page('/searches')
    def searches(request:Request):
        user=auth(request)
        with Store(db_path) as store, store.db:
            store.db.execute('BEGIN')
            settings=store.settings(user['id'])
            entries=settings.searches or discovery.preset('backend',settings.country)
            return search_page(request,store,user['id'],entries=entries)

    from job_radar.web.search_suggestion_routes import install as install_suggestions
    install_suggestions(app,db_path,form,auth,search_page)

    @app.post('/searches/presets/{ident}')
    async def change_preset(request:Request,ident:str):
        user=auth(request)
        data=await form(request)
        with Store(db_path) as store:
            try:
                with store.db:
                    store.db.execute('BEGIN IMMEDIATE')
                    search_presets.mutate(store,user['id'],ident,str(data.get('revision','')),str(data.get('action','')),
                        name=str(data.get('name','')),version=str(data.get('plan_version','')))
            except LookupError:
                raise HTTPException(404,'Preset not found')
            except ValueError as exc:
                response=search_page(request,store,user['id'],entries=store.settings(user['id']).searches or discovery.preset('backend'),errors={'form':str(exc)})
                response.status_code=409
                return response
        return RedirectResponse('/searches?saved=1&advanced=1#search-advanced',303)

    @app.post('/searches')
    async def save_searches(request:Request):
        user=auth(request)
        data=await form(request)
        action=data.get('action','save')
        with Store(db_path) as store:
            settings=store.settings(user['id'])
            entries=settings.searches or discovery.preset('backend',settings.country)
            count=0
            try:
                if action=='preset':
                    entries=discovery.preset(str(data.get('preset','')),settings.country)
                    # Preview only: the explicit Save searches commits the replacement.
                else:
                    count_text=str(data.get('count','0'))
                    count=int(count_text) if count_text.isascii() and count_text.isdigit() and len(count_text)<=2 else 0
                    if not 1<=count<=10:raise ValueError('Keep between 1 and 10 searches.')
                    entries=[]
                    for i in range(count):
                        def val(key,default=''):return str(data.get(f'{i}_{key}',default)).strip()
                        entries.append(discovery.DiscoverySearch(name=val('name'),enabled=val('enabled')=='on' if val('enabled_present') else True,query=val('query'),fields=val('fields','title'),
                            geography=val('geography','country'),country=val('country','DE').upper(),region=val('region','eu'),
                            seniority=data.getlist(f'{i}_seniority'),include_unspecified=val('include_unspecified')=='on',
                            work_mode=data.getlist(f'{i}_work_mode'),categories=search_preferences.split_values(val('categories')),
                            countries=search_preferences.split_values(val('countries')),cities=search_preferences.split_values(val('cities')),
                            employment_types=data.getlist(f'{i}_employment_types'),posting_languages=(settings.search_preferences.languages if search_preferences.shared_languages(settings) else
                                data.getlist(f'{i}_posting_languages') if data.get(f'{i}_languages_present')=='1' else search_preferences.split_values(data.get(f'{i}_posting_languages','')))))
                        if not set(entries[-1].employment_types)<=search_preferences.EMPLOYMENT.keys():raise ValueError('Choose available employment types.')
                    if settings.location_setup:entries=discovery.role_searches(entries)
                    if action=='add':
                        if count>=10:raise ValueError('Keep between 1 and 10 searches.')
                        entries.append(discovery.preset('custom',settings.country)[0])
                    elif action.startswith('remove:'):
                        index=int(action.split(':')[1])
                        if not 0<=index<count or count<=1:raise ValueError('Keep at least one search.')
                        entries.pop(index)
                    elif action in {'save','save_preset','update_preset'}:
                        updated=Settings.model_validate(settings.model_dump()|{'searches':[e.model_dump() for e in entries]})
                        with store.db:
                            store.db.execute('BEGIN IMMEDIATE')
                            if action=='save_preset':
                                search_presets.insert(store,user['id'],str(data.get('preset_name','')),entries)
                            elif action=='update_preset':
                                search_presets.replace(store,user['id'],str(data.get('preset_target','')),entries)
                            else:
                                current=store.settings(user['id'])
                                version=str(data.get('plan_version',''))
                                if version and version!=search_presets.plan_version(current):
                                    raise ValueError('Active searches changed. Reload before saving.')
                                updated=Settings.model_validate(current.model_dump()|{'searches':[e.model_dump() for e in entries]})
                                discovery.retain_legacy_pool(store,user['id'])
                                store.save_settings(user['id'],updated)
                        if action=='save':return RedirectResponse('/searches?saved=1&advanced=1#search-advanced',303)
                        return search_page(request,store,user['id'],entries=entries,preview=True,preset_saved=True)
                    else:raise ValueError('Choose a valid action.')
            except (ValueError,ValidationError) as exc:
                # Re-render raw drafts so one invalid field cannot discard other edits.
                drafts=[]
                for i in range(min(10,max(1,count))):
                    raw={k:str(data.get(f'{i}_{k}','')) for k in ('name','query','fields','geography','country','region')}
                    raw.update(enabled=data.get(f'{i}_enabled')=='on' if data.get(f'{i}_enabled_present') else True,categories=[c.strip() for c in str(data.get(f'{i}_categories','')).split(',') if c.strip()],
                               seniority=data.getlist(f'{i}_seniority'),work_mode=data.getlist(f'{i}_work_mode'),include_unspecified=data.get(f'{i}_include_unspecified')=='on')
                    raw.update(countries=search_preferences.split_values(data.get(f'{i}_countries','')),
                        cities=search_preferences.split_values(data.get(f'{i}_cities','')),
                        employment_types=data.getlist(f'{i}_employment_types'),posting_languages=(settings.search_preferences.languages if search_preferences.shared_languages(settings) else
                            data.getlist(f'{i}_posting_languages') if data.get(f'{i}_languages_present')=='1' else search_preferences.split_values(data.get(f'{i}_posting_languages',''))))
                    drafts.append(raw)
                response=search_page(request,store,user['id'],entries=drafts,
                    preset_name=str(data.get('preset_name','')),
                    errors={'form':str(exc) if isinstance(exc,ValueError) and not isinstance(exc,ValidationError) else 'Check your search fields: names, queries, valid filters and at most five OR alternatives.'})
                response.status_code=400
                return response
            return search_page(request,store,user['id'],entries=entries,preview=True)

    @read_page('/overview')
    def overview(request:Request):
        user=auth(request)
        today=time.strftime('%Y-%m-%d',time.gmtime())
        application_day=applications.today()
        with Store(db_path) as store:
            settings=store.settings(user['id'])
            jobs=inbox(store,user['id'],settings,baselines=app.state.baselines,full=False)
            matches=[j for j in jobs if j['state']=='new' and not j['pending'] and j['ranking']['status']=='match' and not j['queue']['deferred']]
            matches.sort(key=lambda j:(j['ranking']['match'] or 0,j['first_seen_at']),reverse=True)
            active=[a for a in applications.records(store,user['id']) if not a['outcome']]
            followups=sorted([a for a in active if a['follow_up_on'] and a['follow_up_on']<=application_day],key=lambda a:(a['follow_up_on'],a['job_id']))
            runs=[dict(r) for r in store.db.execute('SELECT id,mode,status,created_at,progress_json,error FROM app_runs WHERE user_id=? ORDER BY created_at DESC,id DESC LIMIT 5',(user['id'],))]
            costs=dict(store.db.execute('''SELECT COALESCE(SUM(charged_usd),0) AS charged,
                COALESCE(SUM(CASE WHEN charged_usd IS NULL THEN reserved_usd ELSE 0 END),0) AS held
                FROM usage_ledger WHERE user_id=? AND substr(created_at,1,7)=?''',(user['id'],today[:7])).fetchone())
            day=store.db.execute('SELECT count(*) FROM app_runs WHERE user_id=? AND substr(created_at,1,10)=?',(user['id'],today)).fetchone()[0]
            schedule=scheduling.get(store,user['id'])
            heartbeat=store.db.execute('SELECT heartbeat FROM worker_state WHERE id=1').fetchone()
        return render(request,'overview.html',today=today,matches=matches[:5],match_count=len(matches),
            active_count=len(active),followups=followups[:5],followup_count=len(followups),
            shortlist_count=sum(j['state']=='want_to_apply' for j in jobs),runs=runs,costs=costs,settings=settings,
            today_runs=day,schedule=schedule,schedule_reasons=scheduling.REASONS,
            worker_online=bool(heartbeat and time.time()-heartbeat[0]<180))

    def recovery_page(request,**context):
        token=request.cookies.get('jr_login_csrf','')
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):token=secrets.token_urlsafe(32)
        response=render(request,'password_recovery.html',user=None,csrf=token,**context)
        response.set_cookie('jr_login_csrf',token,httponly=True,secure=app.state.secure_cookies,samesite='strict',max_age=3600)
        return response

    def limit(request,store):
        ip=request.client.host if request.client else 'unknown'
        try:accounts.throttle(store,[('password-recovery:'+ip,10),('password-recovery:global',100)])
        except ValueError:raise HTTPException(429,'Too many attempts. Try again in 15 minutes.') from None

    @app.get('/forgot-password')
    async def forgot_password(request:Request):
        return recovery_page(request)

    @app.post('/forgot-password')
    async def request_reset(request:Request):
        data=await form(request,False)
        with Store(db_path) as store:
            limit(request,store)
            try:email=accounts.email_address(data.get('email',''))
            except ValueError:email=''
            if email:password_recovery.request(store,vault,email)
        return recovery_page(request,sent=True)

    def invalid_reset(request):
        response=recovery_page(request,invalid=True)
        response.status_code=400
        response.delete_cookie('jr_password_reset',path='/password/complete')
        return response

    @app.get('/reset-password')
    async def reset_link(request:Request):
        if len(request.url.query)>128 or set(request.query_params)!={'token'} or len(request.query_params.getlist('token'))!=1:return invalid_reset(request)
        token=request.query_params['token']
        try:
            with Store(db_path) as store:password_recovery.proof(store,token)
        except ValueError:return invalid_reset(request)
        response=RedirectResponse('/password/complete',303)
        response.set_cookie('jr_password_reset',token,httponly=True,secure=app.state.secure_cookies,samesite='lax',max_age=1800,path='/password/complete')
        return response

    @app.get('/password/complete')
    async def reset_form(request:Request):
        try:
            with Store(db_path) as store:password_recovery.proof(store,request.cookies.get('jr_password_reset',''))
        except ValueError:return invalid_reset(request)
        return recovery_page(request,complete=True)

    @app.post('/password/complete')
    async def complete_reset(request:Request):
        data=await form(request,False)
        try:
            with Store(db_path) as store:
                limit(request,store)
                password_recovery.proof(store,request.cookies.get('jr_password_reset',''))
        except ValueError:return invalid_reset(request)
        try:
            if data.get('password')!=data.get('password_confirmation'):raise ValueError('Passwords do not match.')
            encoded=password_hash(str(data.get('password','')))
        except ValueError as error:
            response=recovery_page(request,complete=True,errors={'form':str(error)})
            response.status_code=400
            return response
        try:
            with Store(db_path) as store:password_recovery.complete(store,request.cookies.get('jr_password_reset',''),encoded)
        except ValueError:return invalid_reset(request)
        response=recovery_page(request,done=True)
        response.delete_cookie('jr_password_reset',path='/password/complete')
        response.delete_cookie('jr_session')
        return response

    @app.post('/account/delete')
    async def delete_account(request:Request):
        user=auth(request)
        data=await form(request)
        recent_auth(request,data)
        if str(data.get('confirmation','')).strip().lower()!=user['email'].lower():
            raise HTTPException(400,'Type your account email to confirm deletion.')
        try:
            with Store(db_path) as store:account_deletion.request(store,user['id'])
        except ValueError as error:raise HTTPException(400,str(error)) from None
        app.state.baselines.clear_owner(user['id'])
        response=render(request,'auth_result.html',user=None,heading='Account deletion requested',
            message='Your access and scheduled runs are stopped. Private data and saved keys will be erased after in-flight work finishes.')
        response.delete_cookie('jr_session')
        return response
