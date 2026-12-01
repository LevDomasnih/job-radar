import secrets
from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse
from job_radar.platform.models import Criterion, Settings
from job_radar.platform.profile import (
    FACT_SECTIONS, MAX_FACT_ITEMS, PREFERENCE_FIELDS, PREFERENCE_PATHS, PROFILE_SECTIONS,
    edit_facts, facts_from_form, parse_facts, update_profile)
from job_radar.platform import cv
from job_radar.platform.store import Store


def install(app, auth, db_path, form, forms, public_origin, read_page, render, templates, vault):
    def preference_section(request):
        section = PREFERENCE_PATHS.get(request.url.path)
        if section is None:
            raise HTTPException(404, 'Preferences section not found')
        return section

    def outdated_count(store, user_id, settings):
        from job_radar.platform.inbox import inbox
        jobs = inbox(store, user_id, settings, baselines=app.state.baselines, full=False)
        return sum(j['old_settings'] and not j['review_stopped'] and not j['queue']['deferred'] for j in jobs)

    def preference_page(request, *, force_section=None):
        user = auth(request)
        section = force_section or preference_section(request)
        with Store(db_path) as store:
            stored = store.settings(user["id"])
            settings = stored.model_dump()
            old_settings_count = outdated_count(store, user["id"], stored) if request.query_params.get('saved') else 0
        from job_radar.platform import search_preferences
        preference_data=getattr(request.state,'preference_form',{})
        collection=getattr(request.state,'collection_draft',None) or search_preferences.form_draft(stored,preference_data,section)
        draft=getattr(request.state,'safe_form',{})
        for key in PREFERENCE_FIELDS[section]:
            if key in draft:
                settings[key]=draft[key] == 'on' if key == 'equity_expected' else draft[key]
        if section == 'compensation' and 'equity_expected_present' in draft:
            settings['equity_expected'] = draft.get('equity_expected') == 'on'
        if section == 'weights':
            for criterion in settings['criteria']:
                if criterion['kind'] == 'rating' and 'weight_'+criterion['id'] in draft:
                    criterion['weight']=draft['weight_'+criterion['id']]
        from job_radar.platform import cv
        document, document_text, document_error = None, '', ''
        if section in {'cv', 'profile'}:
            with Store(db_path) as store: document = cv.metadata(store, user['id'])
            try: document_text = cv.text(stored, vault, user['id'])
            except cv.CVError as exc: document_error = str(exc)
        shown_section = 'cv' if section == 'profile' else section
        fact_config = FACT_SECTIONS.get(shown_section)
        fact_entries = None
        if fact_config:
            fact_draft = getattr(request.state, 'fact_draft', None)
            if fact_draft is not None:
                fact_entries = fact_draft
            elif preference_data and (fact_config['field'] in preference_data or 'fact_title' in preference_data):
                fact_entries = facts_from_form(preference_data, fact_config['field'])
            else:
                fact_entries = parse_facts(settings.get(fact_config['field'], ''))
        from job_radar.platform import locations, destination_locations
        return render(request, "preferences.html", settings=settings, section=shown_section,
            profile_sections=PROFILE_SECTIONS,document=document,document_text=document_text,document_error=document_error,
            fact_config=fact_config, fact_entries=fact_entries, max_fact_items=MAX_FACT_ITEMS,
            country_names=locations.COUNTRIES,
            location_editor=destination_locations.draft(stored,preference_data) if section=='location' else None,
            collection=collection,employment_types=search_preferences.EMPLOYMENT,
            contract_durations=search_preferences.CONTRACT_DURATIONS,
            posting_languages=search_preferences.LANGUAGES | {v:v for v in collection['languages'] if v not in search_preferences.LANGUAGES},
            old_settings_count=old_settings_count,
            active='preferences' if section=='profile' or section in PROFILE_SECTIONS else 'preferences_'+section)

    @app.get('/weights')
    @app.get('/preferences/{section}')
    @app.get('/preferences')
    async def preferences(request: Request):
        return await run_in_threadpool(preference_page, request)

    @app.post('/weights')
    @app.post('/preferences/{section}')
    @app.post("/preferences")
    def save_preferences(request: Request, data=Depends(forms.authenticated)):
        user = auth(request)
        section = preference_section(request)
        from job_radar.platform import search_preferences
        request.state.preference_form=data
        action=str(data.get('action','save'))
        if section == 'location' and action != 'save':
            from job_radar.platform.destination_locations import edit
            try:
                request.state.preference_form = edit(data, action)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            return preference_page(request)
        if section in FACT_SECTIONS and action != 'save':
            try:
                request.state.fact_draft = edit_facts(data, FACT_SECTIONS[section]['field'], action)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            return preference_page(request)
        with Store(db_path) as store, store.transaction():
            # Merge only this section under a short lock, so separate pages do
            # not overwrite each other's settings or concurrent criterion edits.

            current=store.settings(user['id'])
            values = current.model_dump()
            if section == 'location':
                from job_radar.platform import locations, destination_locations
                values['country'] = locations.country(data.get('country', ''))
                values['location_setup'] = destination_locations.from_form(data)
            if section == 'cv': raise HTTPException(400,'Use the CV upload or remove action.')
            if section == 'profile' or section in PROFILE_SECTIONS:
                settings = update_profile(values, data, fields=PREFERENCE_FIELDS[section])
            else:
                for key in PREFERENCE_FIELDS[section]:
                    if key in data:
                        if key == 'equity_expected':
                            if data[key] not in {'on', 'off'}:
                                raise HTTPException(400, 'Choose whether equity is expected.')
                            values[key] = data[key] == 'on'
                        else:
                            if key != 'country' or section != 'location':
                                values[key] = str(data[key]).strip()
                if section == 'compensation' and 'equity_expected_present' in data and 'equity_expected' not in data:
                    values['equity_expected'] = False
                if section == 'weights':
                    for c in values['criteria']:
                        if c['kind'] == 'rating' and 'weight_'+c['id'] in data:
                            c['weight'] = data['weight_'+c['id']]
                if section in {'location','search'}:
                    values['search_preferences']=search_preferences.merge(current,data,section)
                settings = Settings.model_validate(values)
            from job_radar.platform.profile import ready
            store.db.execute('INSERT INTO workspace_state(user_id,setup_complete) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET setup_complete=excluded.setup_complete',(user['id'],int(ready(settings))))
            store.save_settings(user["id"], settings)
        return RedirectResponse(request.url.path+"?saved=1", 303)

    from job_radar.web.cv_routes import install as install_cv
    install_cv(app,db_path,vault,form,auth,preference_page,public_origin)
    from job_radar.web.location_routes import install as install_locations
    install_locations(app,auth)

    @read_page('/setup')
    def legacy_setup_page(request:Request):
        auth(request)
        return RedirectResponse('/how-it-works',303)

    @read_page('/how-it-works')
    def setup_page(request:Request):
        user = auth(request)
        from job_radar.web.setup import configuration_checklist
        with Store(db_path) as store:
            setup_ready = configuration_checklist(store, user['id'], store.settings(user['id']))['ready']
        return render(request,'setup.html', setup_ready=setup_ready)

    def criteria_catalog(settings):
        # Defaults are templates, never shared mutable user settings. Missing
        # defaults stay disabled until this owner explicitly enables them.
        return {c.id:c for c in Settings().criteria}

    @read_page("/criteria")
    def criteria_page(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            old_settings_count = outdated_count(store, user["id"], settings) if request.query_params.get('saved') else 0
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
                      editing_id=editing_id,criterion_draft=criterion_draft,old_settings_count=old_settings_count)

    @app.post('/criteria/{criterion_id}/toggle')
    def toggle_criterion(request:Request,criterion_id:str, data=Depends(forms.authenticated)):
        user=auth(request)
        if data.get('enabled') not in {'on','off'}:
            raise HTTPException(400,'Choose whether to enable or disable this criterion.')
        with Store(db_path) as store,store.transaction():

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
        if request.headers.get('accept') == 'application/json':
            return JSONResponse({'owner':user['id'],'ui':templates.env.globals['ui_version'],
                                 'criterion':criterion_id,'enabled':data['enabled']=='on'})
        return RedirectResponse('/criteria?saved=1#criterion-'+criterion_id,303)

    @app.post("/criteria/{criterion_id}")
    def save_criterion(request: Request, criterion_id: str, data=Depends(forms.authenticated)):
        user = auth(request)
        with Store(db_path) as store,store.transaction():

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
            if data.get("action") == "delete":
                if criterion_id in catalog:
                    raise HTTPException(400,'Default criteria can be disabled instead.')
                settings.criteria = [c for c in settings.criteria if c.id != criterion_id]
            else:
                values = {k: str(data.get(k, "")) for k in ["name", "kind", "instructions", "low", "middle", "high"]}
                existing=next((c for c in settings.criteria if c.id==criterion_id),None)
                enabled=(existing.enabled if existing else False) if data.get('criterion_state_from_switch')=='1' else data.get('enabled')=='on'
                values.update(id=criterion_id, enabled=enabled, weight=data.get("weight",existing.weight if existing else 1), options=[x.strip() for x in str(data.get("options", "")).split(",") if x.strip()])
                criterion = Criterion.model_validate(values)
                settings.criteria=[criterion if c.id==criterion_id else c for c in settings.criteria] if existing else settings.criteria+[criterion]
            settings = Settings.model_validate(settings.model_dump())
            store.save_settings(user["id"], settings)
        return RedirectResponse("/criteria?saved=1", 303)

    return preferences, setup_page, criteria_page
