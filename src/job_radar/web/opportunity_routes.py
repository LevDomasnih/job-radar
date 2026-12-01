import json
from urllib.parse import urlencode
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.datastructures import QueryParams
from job_radar.platform.security import digest
from job_radar.platform.job_states import JOB_STATES, LEGACY_VIEWS
from job_radar.platform.models import neutral_requirement
from job_radar.platform import discovery, notes
from job_radar.platform.store import Store
from job_radar.platform import applications
from job_radar.web.navigation import destination, inbox_url, opportunities_url, list_destination, job_url, detail_destination
from job_radar.web.opportunities import INBOX_VIEWS, MATCH_VIEWS, processing_result, legacy_shortlist, activity_ids, position_state, effective_state, awaiting_decision, triage_reasons, card_tags, label_catalog
from job_radar.storage.repository import now


def install(app, auth, db_path, forms, read_page, render, workspace_inbox):
    def opportunity_page(request: Request, shortlist=False):
        user = auth(request)
        old_view=LEGACY_VIEWS.get(request.query_params.get('view'),request.query_params.get('view'))
        if shortlist and old_view in {'applied','ignore'}:
            return RedirectResponse(legacy_shortlist(request.url.query) if old_view=='applied' else inbox_url(request.url.query,view='ignore'),303)
        path='/matches' if shortlist else '/'
        views=MATCH_VIEWS if shortlist else INBOX_VIEWS
        if not shortlist and legacy_shortlist(request.url.query):
            return RedirectResponse(legacy_shortlist(request.url.query),303)
        params, query_string, canonical = request.query_params, request.url.query, None
        with Store(db_path) as store:
            remembered=store.db.execute('SELECT inbox_query,inbox_sort FROM workspace_state WHERE user_id=?',(user['id'],)).fetchone()
            remembered_sort = ''
            if not shortlist and params.get('reset')=='1':
                query_string = ''
                params = QueryParams('')
            elif not shortlist and not query_string and remembered and remembered[0]:
                canonical = inbox_url(remembered[0], view='all') if legacy_shortlist(remembered[0]) else inbox_url(remembered[0])
                if not request.headers.get('x-job-radar-navigation'):
                    return RedirectResponse(canonical,303)
                query_string = canonical.partition('?')[2]
                params = QueryParams(query_string)
                remembered_sort = remembered[1] or ''
            elif not shortlist and remembered:
                remembered_sort = remembered[1] or ''
            if params.get('decision', '') not in {'', 'waiting', 'all'}:
                raise HTTPException(400, 'Choose a valid decision filter.')
            settings = store.settings(user["id"])
            items = workspace_inbox(store, user["id"], settings)
            activities = activity_ids(store,user['id']) if params.get('view')=='processed' else set()
            from job_radar.web.setup import configuration_checklist
            configuration_ready = configuration_checklist(store, user['id'], settings)['ready'] if not shortlist else True
            segment = params.get("segment", "")[:80]
            segments = [dict(r) for r in store.db.execute('SELECT id,name FROM searches WHERE owner_id=? ORDER BY updated_at DESC,id', (user['id'],))]
            ids = {r[0] for r in store.db.execute('SELECT m.job_id FROM job_search_matches m JOIN searches s ON s.id=m.search_id WHERE m.search_id=? AND s.owner_id=?', (segment, user['id']))} if segment else set()
        counts = {
            "total": len(items),
            "matches": sum(processing_result(j) == "match" and awaiting_decision(j) for j in items),
            "review": sum(processing_result(j) == "review" and awaiting_decision(j) for j in items),
            "pending": sum(j["pending"] and not j['queue']['deferred'] for j in items),
            "old_settings": sum(j["old_settings"] and not j["review_stopped"] and not j['queue']['deferred'] for j in items),
            "posting_updated": sum(j["posting_updated"] and not j["review_stopped"] and not j['queue']['deferred'] for j in items),
        }
        q = params.get("q", "").lower()[:200]
        view = params.get("view", "want_to_apply" if shortlist else "all")
        view = LEGACY_VIEWS.get(view, view)
        if view not in views and view not in {"new","pending","hybrid","excluded"}:
            view="want_to_apply" if shortlist else "all"
        if not shortlist and view in {"new","hybrid"}:
            view="all"
        raw_order = params.get("sort") or (remembered_sort if not shortlist else "") or "match"
        valid_sorts = {"match", "newest", "newest_evaluations"} | {c.id for c in settings.criteria if c.kind == "rating" and c.enabled}
        order = raw_order if raw_order in valid_sorts else "match"
        decision_param = '' if shortlist else params.get('decision', '')
        ai_triage_view = not shortlist and view in {'match', 'review', 'excluded'}
        show_all_decisions = ai_triage_view and decision_param == 'all'
        decision = (ai_triage_view and not show_all_decisions) or (not ai_triage_view and not shortlist and decision_param == 'waiting')
        label_raw = params.get("label", "").strip()[:100]
        label = label_raw.casefold()
        if segment:
            items = [j for j in items if j["id"] in ids]
        after = params.get("after", "")[:10]
        items = [j for j in items if (not q or q in (j["title"] + " " + j["company"] + " " + j["notes"]).lower()) and (not after or j["first_seen_at"][:10] >= after)]
        if shortlist:
            view=view if view in MATCH_VIEWS else 'want_to_apply'
            items=[j for j in items if j['state']==view]
        elif view=='processed':
            items=[j for j in items if j['id'] in activities]
        elif view=='ignore':
            items=[j for j in items if j['state']=='ignore']
        elif view=='pending':
            items=[j for j in items if j['pending'] and not j['queue']['deferred']]
        elif view in {'match','review','excluded'}:
            items=[j for j in items if processing_result(j)==view]
        if decision:
            items=[j for j in items if awaiting_decision(j)]
        catalog = label_catalog(items, settings)
        if label:
            items = [j for j in items if any(label in tag.casefold() for tag in card_tags(j, settings))]
        items=[dict(j, processing=processing_result(j), position_state=position_state(j), effective_state=effective_state(j), triage_reasons=triage_reasons(j, settings)) for j in items]
        def sort_key(job):
            if order == "newest":
                age = job["queue"]["age_days"] if job["queue"]["age_days"] is not None else 100000
                stamp = (job.get("posted_at") if job["queue"].get("age_basis") == "posted_at" else job.get("first_seen_at")) or ""
                return (-age, stamp, job["id"])
            if order == "newest_evaluations":
                evaluated_at = job.get("evaluated_at") or ""
                return (1 if evaluated_at else 0, evaluated_at, job["id"])
            value = job["ranking"]["match"] if order == "match" else job["effective_overrides"].get(order, job["criterion_values"].get(order))
            return (value if isinstance(value, (int, float)) else -1, job["id"])
        items.sort(key=sort_key, reverse=True)
        page = max(1, min(int(params.get("page", "1")) if params.get("page", "1").isdigit() else 1, 10000))
        total = len(items)
        page=min(page,max(1,(total+23)//24))
        has_filters = bool(q or label or segment or after or decision_param or (not shortlist and view != 'all'))
        response = render(request, "inbox.html", jobs=items[(page-1)*24:page*24], counts=counts, settings=settings, q=q, view=view, sort=order, label=label_raw, label_catalog=catalog, segment=segment, after=after, page=page, pages=max(1, (total+23)//24), filtered=total,
                      decision=decision,ai_triage_view=ai_triage_view,show_all_decisions=show_all_decisions,clear_decision=opportunities_url(path,query_string,decision='',page=''),segments=segments,return_to=opportunities_url(path,query_string,view=view if shortlist else None),view_links={v:opportunities_url(path,query_string,view=v,decision='',page='') for v in views},views=views,shortlist=shortlist,configuration_ready=configuration_ready,has_filters=has_filters,active='matches' if shortlist else 'inbox')
        if canonical:
            response.headers['X-Job-Radar-URL'] = canonical
        return response

    @read_page('/')
    def home(request: Request):
        return opportunity_page(request)

    @read_page('/matches')
    def matches(request: Request):
        return opportunity_page(request, shortlist=True)

    @app.post('/inbox/reset')
    def reset_inbox_filters(request: Request, data=Depends(forms.authenticated)):
        user = auth(request)
        with Store(db_path) as store, store.transaction():
            store.db.execute("INSERT INTO workspace_state (user_id,inbox_query) VALUES (?,'') ON CONFLICT(user_id) DO UPDATE SET inbox_query=''", (user['id'],))
        return RedirectResponse('/', 303)

    @app.post('/jobs/{job_id}/state')
    def quick_status(request: Request,job_id:int, data=Depends(forms.authenticated)):
        user=auth(request)
        state=str(data.get('state',''))
        expected=str(data.get('expected',''))
        if state not in JOB_STATES or expected not in JOB_STATES:
            raise HTTPException(400,'Choose a valid application status.')
        with Store(db_path) as store,store.transaction():

            if not discovery.in_scope(store, user['id'], job_id):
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
            job = dict(job, processing=processing_result(job), position_state=position_state(job), effective_state=effective_state(job), triage_reasons=triage_reasons(job, settings, brief=False))
            company_id=job['company_record']['id'] if job['company_record'] else None
            company_notes=notes.company_notes(store,user['id'],company_id) if company_id else []
            company_note=notes.company_note_text(store,user['id'],company_id) if company_id else {'text':'','note_id':None,'revision':0,'updated_at':None}
            company_note_versions=notes.versions(store,user['id'],'company',company_id) if company_id else []
            position_note_versions=notes.versions(store,user['id'],'position',job_id)
            history = [dict(r) for r in store.db.execute("SELECT id,created_at,evaluation_key FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC", (user["id"], job_id))]
            state=store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?',(user['id'],)).fetchone()
            back_to=list_destination(request.query_params.get('from'), inbox_url(state[0]) if state else '/')
            application=applications.get(store,user['id'],job_id)
        label='Want to Apply' if back_to.startswith('/matches') else 'Tracking' if back_to.startswith(('/tracking','/applications')) else 'Position notes' if back_to.startswith('/position-notes') else 'Company notes' if back_to.startswith('/companies') else 'Inbox'
        from job_radar.platform.models import dormant_criterion
        findings_by_id = {f['criterion_id']: f for f in job['assessment'].get('findings') or ()}
        enabled_by_id = {
            c.id: c for c in settings.criteria
            if c.enabled and (not dormant_criterion(c, settings) or c.id in findings_by_id or c.id in job['overrides'])
        }
        detail_criteria = [enabled_by_id[fid] for fid in findings_by_id if fid in enabled_by_id] + [
            c for c in settings.criteria if c.id in enabled_by_id and c.id not in findings_by_id
        ]
        manual_override_ids = {c.id for c in detail_criteria if c.id in job['overrides']}
        position_labels, seen_labels = [], set()
        def add_position_label(text, tone=''):
            clean = str(text or '').strip()
            key = clean.casefold()
            if clean and key not in seen_labels:
                seen_labels.add(key)
                position_labels.append((clean, tone))
        assessment_data = job.get('assessment') or {}
        if isinstance(assessment_data.get('bonus'), dict) and assessment_data['bonus'].get('value') == 'yes':
            add_position_label('Bonuses', 'tone-positive')
        if isinstance(assessment_data.get('equity'), dict) and assessment_data['equity'].get('value') == 'yes':
            add_position_label('Equity', 'tone-positive')
        if (job.get('ranking') or {}).get('cautions'):
            add_position_label('Product review', 'tone-review')
        for c in detail_criteria:
            if c.kind == 'label':
                f = findings_by_id.get(c.id)
                val = job['effective_overrides'].get(c.id, f.get('value') if f else None)
                if isinstance(val, str) and val != 'unknown':
                    add_position_label(val)
        system_labels = list(position_labels)
        for personal in job.get('labels') or ():
            add_position_label(personal)
        return render(request, "detail.html", job=job, application=application, today=applications.today(settings.timezone), settings=settings, history=history, company_notes=company_notes,
                      company_note=company_note, company_note_hash=digest(company_note['text']), company_note_versions=company_note_versions, position_note_versions=position_note_versions,
                      company_id=company_id, notes_hash=digest(job['notes']), back_to=back_to,back_label=label,return_to=job_url(job_id,back_to),criteria={c.id: c for c in settings.criteria},
                      findings_by_id=findings_by_id, detail_criteria=detail_criteria, manual_override_ids=manual_override_ids, position_labels=position_labels, system_labels=system_labels,
                      neutral_criteria={c.id for c in settings.criteria if neutral_requirement(c, settings)})

    @read_page('/position-notes')
    def position_notes(request: Request):
        user=auth(request)
        query=request.query_params.get('q','')[:200].strip()
        with Store(db_path) as store:
            items=[dict(j, effective_state=effective_state(j)) for j in workspace_inbox(store,user['id'],store.settings(user['id'])) if j['notes'].strip()]
        items=[j for j in items if not query or query.casefold() in (j['title']+' '+j['company']+' '+j['notes']).casefold()]
        raw=request.query_params.get('page','1')
        pages=max(1,(len(items)+23)//24)
        page=min(pages,max(1,int(raw) if raw.isdigit() and len(raw)<6 else 1))
        return render(request,'position_notes.html',jobs=items[(page-1)*24:page*24],query=query,total=len(items),page=page,pages=pages,
                      return_to=destination('/position-notes'+('?' + request.url.query if request.url.query else '')))

    @read_page('/companies')
    def company_library(request: Request):
        user=auth(request)
        query=request.query_params.get('q','')[:200].strip()
        with Store(db_path) as store:
            entries=notes.company_notes(store,user['id'])
            groups={}
            for note in entries:
                company=groups.setdefault(note['company_id'],{'id':note['company_id'],'source_name':note['source_name'],'notes':[],'jobs':0,'updated_at':note['updated_at']})
                company['notes'].append(note)
            for company in groups.values():
                company['text']='\n\n'.join(n['text'] for n in company['notes'] if n['text'].strip())
            for job in workspace_inbox(store,user['id'],store.settings(user['id'])):
                company=job['company_record']
                if company and company['id'] in groups: groups[company['id']]['jobs']+=1
        items=[c for c in groups.values() if not query or query.casefold() in (c['source_name']+' '+c['text']).casefold()]
        raw=request.query_params.get('page','1');pages=max(1,(len(items)+23)//24)
        page=min(pages,max(1,int(raw) if raw.isdigit() and len(raw)<6 else 1))
        return render(request,'companies.html',companies=items[(page-1)*24:page*24],query=query,total=len(items),page=page,pages=pages)

    def company_access(store, owner, company_id):
        row=store.db.execute('SELECT * FROM companies WHERE id=?',(company_id,)).fetchone()
        jobs=[j for j in workspace_inbox(store,owner,store.settings(owner)) if j['company_record'] and j['company_record']['id']==company_id]
        has_note=store.db.execute('SELECT 1 FROM company_notes WHERE user_id=? AND company_id=?',(owner,company_id)).fetchone()
        has_history=store.db.execute("SELECT 1 FROM note_versions WHERE user_id=? AND scope='company' AND target_id=? LIMIT 1",(owner,company_id)).fetchone()
        if not row or not (jobs or has_note or has_history):
            raise HTTPException(404,'Company not found')
        return dict(row),jobs

    @read_page('/companies/{company_id}')
    def company_detail(request: Request, company_id: int):
        user=auth(request)
        with Store(db_path) as store:
            company,jobs=company_access(store,user['id'],company_id)
            entries=notes.company_notes(store,user['id'],company_id)
            company_note=notes.company_note_text(store,user['id'],company_id)
            company_note_versions=notes.versions(store,user['id'],'company',company_id)
        return render(request,'company.html',company=company,company_notes=entries,company_note=company_note,
                      company_note_hash=digest(company_note['text']),company_note_versions=company_note_versions,
                      jobs=jobs,company_id=company_id,return_to=f'/companies/{company_id}')

    @app.post('/companies/{company_id}/note')
    def save_company_note_single(request: Request, company_id: int, data=Depends(forms.authenticated)):
        user=auth(request)
        with Store(db_path) as store:
            _,jobs=company_access(store,user['id'],company_id)
            try:
                result=notes.save_company_note_text(store,user['id'],company_id,data.get('text',''),data.get('notes_hash'))
            except notes.NoteError as exc:
                raise HTTPException(exc.status,str(exc)) from None
        if request.headers.get('accept')=='application/json':
            return JSONResponse(result)
        target=destination(str(data.get('return_to','')),'')
        company_path=f'/companies/{company_id}'
        if target.partition('?')[0].partition('#')[0]!=company_path:
            target=next((target for j in jobs if target and target.partition('?')[0].partition('#')[0]==f"/jobs/{j['id']}"),company_path)
        target=target.partition('#')[0]
        return RedirectResponse(target+('&' if '?' in target else '?')+'saved=1#company-notes',303)

    @app.post('/jobs/{job_id}/note')
    def save_position_note_single(request: Request, job_id: int, data=Depends(forms.authenticated)):
        user=auth(request)
        with Store(db_path) as store:
            if not discovery.in_scope(store,user['id'],job_id):
                raise HTTPException(404,'Vacancy not found')
            try:
                result=notes.save_position_note_text(store,user['id'],job_id,data.get('text',''),data.get('notes_hash'))
            except notes.NoteError as exc:
                raise HTTPException(exc.status,str(exc)) from None
        if request.headers.get('accept')=='application/json':
            return JSONResponse(result)
        target=detail_destination(data.get('return_to'),job_id)
        return RedirectResponse(target+('&' if '?' in target else '?')+'saved=1#position-notes',303)

    @app.post('/companies/{company_id}/notes')
    @app.post('/companies/{company_id}/notes/{note_id}')
    def save_company_note(request: Request, company_id: int, note_id: int | None = None, data=Depends(forms.authenticated)):
        user=auth(request)
        note_id=request.path_params.get('note_id')
        if data.get('action','save') not in {'save','delete'}:
            raise HTTPException(400,'Choose a note action.')
        with Store(db_path) as store:
            _,jobs=company_access(store,user['id'],company_id)
            try:
                notes.save(store,user['id'],company_id,data.get('text',''),note_id,data.get('revision'),delete=data.get('action')=='delete')
            except notes.NoteError as exc:
                raise HTTPException(exc.status,str(exc)) from None
            if not jobs and not store.db.execute('SELECT 1 FROM company_notes WHERE user_id=? AND company_id=?',(user['id'],company_id)).fetchone():
                return RedirectResponse('/companies?saved=1',303)
        target=destination(str(data.get('return_to','')),'')
        company_path=f'/companies/{company_id}'
        if target.partition('?')[0].partition('#')[0]!=company_path:
            # Return only to a position in this owner's company list, never an external URL.
            target=next((target for j in jobs if target and target.partition('?')[0].partition('#')[0]==f"/jobs/{j['id']}"),company_path)
        target=target.partition('#')[0]
        return RedirectResponse(target+('&' if '?' in target else '?')+'saved=1#company-notes',303)

    @read_page("/jobs/{job_id}/evaluations/{evaluation_id}")
    def evaluation_history(request: Request, job_id: int, evaluation_id: int):
        user = auth(request)
        with Store(db_path) as store:
            row = store.db.execute("SELECT result_json,config_json,created_at,run_id,input_hash FROM evaluations WHERE id=? AND job_id=? AND user_id=?", (evaluation_id, job_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Assessment not found")
        return JSONResponse({"assessment": json.loads(row["result_json"]), "configuration": json.loads(row["config_json"]), "created_at": row["created_at"], "run_id": row["run_id"], "input_hash": row["input_hash"]})

    @read_page('/jobs/{job_id}/evaluations/{evaluation_id}/view')
    def assessment_page(request:Request,job_id:int,evaluation_id:int):
        user=auth(request)
        with Store(db_path) as store:
            row=store.db.execute('SELECT e.*,j.title,j.company FROM evaluations e JOIN jobs j ON j.id=e.job_id WHERE e.id=? AND e.job_id=? AND e.user_id=?',(evaluation_id,job_id,user['id'])).fetchone()
        if not row:
            raise HTTPException(404,'Assessment not found')
        config=json.loads(row['config_json'])
        return render(request,'assessment.html',record=dict(row),assessment=json.loads(row['result_json']),criteria={c['id']:c for c in config.get('criteria',[])},job_id=job_id)

    @app.post("/jobs/{job_id}")
    def feedback(request: Request, job_id: int, data=Depends(forms.authenticated)):
        user = auth(request)
        has_state = "state" in data
        state = str(data.get("state", "new")) if has_state else None
        if has_state and state not in JOB_STATES:
            raise HTTPException(400, "Invalid state")
        has_notes = 'notes' in data
        position_note = str(data.get("notes", "")) if has_notes else None
        if position_note is not None and len(position_note)>6000:
            raise HTTPException(400,'Keep position notes within 6,000 characters.')
        has_labels = 'labels' in data
        labels = [x.strip()[:80] for x in str(data.get("labels", "")).split(",") if x.strip()][:20] if has_labels else None
        override_criterion = str(data.get("override_criterion", "")).strip()
        clear_override = bool(str(data.get("clear_override", "")).strip())
        has_bulk_overrides = any(str(k).startswith("override_") and k != "override_criterion" for k in data.keys())
        with Store(db_path) as store:
            if not discovery.in_scope(store, user["id"], job_id):
                raise HTTPException(404, "Vacancy not found")
            current_settings = store.settings(user["id"])
            criteria_by_id = {c.id: c for c in current_settings.criteria}
            def parse_override_value(c, raw_value):
                value = str(raw_value or "").strip()
                if not value:
                    return None
                if c.kind == "rating" and value != "unknown":
                    try:
                        parsed = float(value)
                    except ValueError:
                        raise HTTPException(400, "Rating must be 0–10") from None
                    if not 0 <= parsed <= 10:
                        raise HTTPException(400, "Rating must be 0–10")
                    return parsed
                if c.kind != "rating":
                    allowed = ({"met", "unmet", "unknown"} | ({"not_applicable"} if neutral_requirement(c, current_settings) else set())) if c.kind == "requirement" else set(c.options) | {"unknown"}
                    if value not in allowed:
                        raise HTTPException(400, "Invalid override")
                return value
            parsed_single = None
            if override_criterion:
                if override_criterion not in criteria_by_id:
                    raise HTTPException(400, "Invalid override")
                parsed_single = None if clear_override else parse_override_value(criteria_by_id[override_criterion], data.get("override_" + override_criterion, ""))
            elif has_bulk_overrides:
                parsed_bulk = {}
                for c in current_settings.criteria:
                    val = parse_override_value(c, data.get("override_" + c.id, ""))
                    if val is not None:
                        parsed_bulk[c.id] = val
            with store.transaction():
                previous = store.db.execute('SELECT state,notes,labels_json,overrides_json FROM user_jobs WHERE user_id=? AND job_id=?', (user['id'], job_id)).fetchone()
                old_state = previous['state'] if previous else 'new'
                old_notes = previous['notes'] if previous else ''
                old_labels = json.loads(previous['labels_json']) if previous and previous['labels_json'] else []
                old_overrides = json.loads(previous['overrides_json']) if previous and previous['overrides_json'] else {}
                if has_notes and 'notes_hash' in data and data['notes_hash'] != digest(old_notes):
                    raise HTTPException(409, 'These position notes changed in another tab. Reload before editing them again.')
                if has_state and 'expected' in data and data['expected'] != old_state:
                    raise HTTPException(409, 'This status changed in another tab. Reload the vacancy before saving again.')
                final_state = state if has_state else old_state
                current_application = applications.get(store, user['id'], job_id)
                if has_state and final_state != old_state and 'application_revision' in data and str(data['application_revision']) != str(current_application['revision'] if current_application else 0):
                    raise HTTPException(409, 'This application changed in another tab. Reload it before changing its status.')
                final_notes = position_note if has_notes else old_notes
                final_labels = labels if has_labels else old_labels
                if override_criterion:
                    final_overrides = dict(old_overrides)
                    if parsed_single is None:
                        final_overrides.pop(override_criterion, None)
                    else:
                        final_overrides[override_criterion] = parsed_single
                elif has_bulk_overrides:
                    final_overrides = parsed_bulk
                else:
                    final_overrides = old_overrides
                if has_notes:
                    notes.record_version(store, user['id'], 'position', job_id, final_notes, old_notes)
                store.db.execute("INSERT INTO user_jobs (user_id,job_id,state,notes,labels_json,overrides_json,updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state,notes=excluded.notes,labels_json=excluded.labels_json,overrides_json=excluded.overrides_json,updated_at=excluded.updated_at", (user["id"], job_id, final_state, final_notes, json.dumps(final_labels), json.dumps(final_overrides), now()))
                if has_state:
                    applications.sync_state(store, user['id'], job_id, final_state)
        if request.headers.get('accept') == 'application/json' and has_labels and not has_state and not override_criterion and not has_bulk_overrides and not has_notes:
            return JSONResponse({'labels': final_labels})
        target = detail_destination(data.get('return_to'), job_id)
        fragment = f'#finding-{override_criterion}' if override_criterion else ('#position-details' if has_labels and not has_state else '')
        return RedirectResponse(target + ('&' if '?' in target else '?') + 'saved=1' + fragment, 303)

    return detail, company_detail
