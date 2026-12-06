"""Read-only owner exports with explicit fields; never export frozen settings or secrets."""
import json
from collections import defaultdict

from job_radar.platform import applications, notes
from job_radar.platform.results import posting_url


JOB_FIELDS = ('id', 'public_slug', 'title', 'company', 'url', 'state', 'labels',
              'overrides', 'effective_overrides', 'assessment', 'ranking', 'stale', 'application')
POSTING_FIELDS = ('description', 'location', 'countries', 'regions', 'work_mode', 'seniority',
                  'category', 'employment_type', 'salary_min', 'salary_max', 'salary_currency',
                  'salary_period', 'salary_kind', 'posted_at', 'first_seen_at', 'last_seen_at',
                  'last_updated_at', 'closed_at')


def jobs(store, owner, workspace_inbox, *, legacy=False):
    records = workspace_inbox(store, owner, full=True)
    by_company = defaultdict(list)
    if legacy:
        for note in notes.company_notes(store, owner):
            by_company[note['company_id']].append(note)
    result = []
    for job in records:
        row = {key: job[key] for key in JOB_FIELDS}
        if row['application']:
            row['application'] = applications.get(store, owner, job['id'], history=True, history_limit=None)
        if legacy:
            row['notes'] = job['notes']
            row['company_notes'] = by_company.get(job['company_record']['id'], []) if job['company_record'] else []
        else:
            row.update({key: json.loads(job[key]) if key in {'countries', 'regions'} else job[key]
                        for key in POSTING_FIELDS})
        result.append(row)
    # Manual applications never enter Inbox/public source storage. Export their
    # complete private history explicitly, including records outside date views.
    for record in applications.records(store, owner, include_untracked=True):
        if record['job_id'] is not None:
            continue
        row = {key: None for key in JOB_FIELDS}
        row.update(id=None, application_id=record['id'], source='manual',
                   title=record['title'], company=record['company'], url=record['url'] or None,
                   state='applied', labels=[], overrides={}, effective_overrides={}, stale=False,
                   application=applications.get_by_id(store, owner, record['id'], history=True, history_limit=None))
        if legacy:
            manual=notes.manual_notes(store,owner,record['id'])
            row.update(notes=manual['position_text'] if manual else '',company_notes=[{'company':manual['company_name'],'text':manual['company_text']}] if manual else [])
        else:
            row.update({key: None for key in POSTING_FIELDS})
            row.update(description='', countries=[], regions=[])
        result.append(row)
    return result


def note_records(store, owner):
    company = [dict(row) for row in store.db.execute('''
        SELECT n.id,n.company_id,c.source_name AS company,n.text,n.revision,n.created_at,n.updated_at
        FROM company_notes n JOIN companies c ON c.id=n.company_id
        WHERE n.user_id=? ORDER BY n.updated_at DESC,n.id DESC''', (owner,))]
    position = [
        {
            'job_id': row['job_id'], 'public_slug': row['public_slug'], 'title': row['title'],
            'company': row['company'], 'url': posting_url(dict(row)),
            'text': row['text'], 'updated_at': row['updated_at'],
        }
        for row in store.db.execute('''
        SELECT u.job_id,j.source,j.public_slug,j.title,j.company,j.original_url,u.notes AS text,u.updated_at
        FROM user_jobs u JOIN jobs j ON j.id=u.job_id
        WHERE u.user_id=? AND trim(u.notes)!='' ORDER BY u.updated_at DESC,u.job_id DESC''', (owner,))]
    manual_positions=[dict(row) for row in store.db.execute('''SELECT n.application_id,a.manual_title AS title,a.manual_company AS company,n.text,n.updated_at
        FROM manual_position_notes n JOIN applications a ON a.user_id=n.user_id AND a.id=n.application_id
        WHERE n.user_id=? AND trim(n.text)!='' ORDER BY n.updated_at DESC,n.application_id DESC''',(owner,))]
    manual_companies=[dict(row) for row in store.db.execute('SELECT id,name AS company,text,updated_at FROM manual_company_notes WHERE user_id=? ORDER BY updated_at DESC,id DESC',(owner,))]
    application_notes=[dict(row) for row in store.db.execute('''SELECT n.application_id,a.job_id,
        COALESCE(j.title,a.manual_title) AS title,COALESCE(j.company,a.manual_company) AS company,n.text,n.updated_at
        FROM application_notes n JOIN applications a ON a.user_id=n.user_id AND a.id=n.application_id
        LEFT JOIN jobs j ON j.id=a.job_id
        WHERE n.user_id=? AND trim(n.text)!='' ORDER BY n.updated_at DESC,n.application_id DESC''',(owner,))]
    return {'company_notes': company, 'position_notes': position, 'application_notes': application_notes,
            'manual_position_notes':manual_positions,'manual_company_notes':manual_companies}


def executions(store, owner, *, limit=None):
    # Aggregate by this owner before joining, and keep reported cost separate
    # from unresolved holds. Never select settings_json or delivery payloads.
    if limit is not None:
        rows = store.db.execute('''
            WITH recent AS (
                SELECT id,mode,refresh_scope,status,target_job_id,created_at,started_at,ended_at,error,progress_json
                FROM app_runs WHERE user_id=? ORDER BY created_at DESC,id DESC LIMIT ?
            )
            SELECT r.id,r.mode,r.refresh_scope,r.status,r.target_job_id,r.created_at,r.started_at,r.ended_at,r.error,r.progress_json,
                COALESCE(l.reported_usd,0) AS reported_usd,COALESCE(l.held_usd,0) AS held_usd
            FROM recent r LEFT JOIN (
                SELECT run_id,SUM(COALESCE(charged_usd,0)) AS reported_usd,
                    SUM(CASE WHEN charged_usd IS NULL THEN reserved_usd ELSE 0 END) AS held_usd
                FROM usage_ledger WHERE user_id=? AND run_id IN (SELECT id FROM recent) GROUP BY run_id
            ) l ON l.run_id=r.id
            ORDER BY r.created_at DESC,r.id DESC''', (owner, int(limit), owner))
    else:
        rows = store.db.execute('''
            SELECT r.id,r.mode,r.refresh_scope,r.status,r.target_job_id,r.created_at,r.started_at,r.ended_at,r.error,r.progress_json,
                COALESCE(l.reported_usd,0) AS reported_usd,COALESCE(l.held_usd,0) AS held_usd
            FROM app_runs r LEFT JOIN (
                SELECT run_id,SUM(COALESCE(charged_usd,0)) AS reported_usd,
                    SUM(CASE WHEN charged_usd IS NULL THEN reserved_usd ELSE 0 END) AS held_usd
                FROM usage_ledger WHERE user_id=? GROUP BY run_id
            ) l ON l.run_id=r.id
            WHERE r.user_id=? ORDER BY r.created_at DESC,r.id DESC''', (owner, owner))
    result = []
    for raw in rows:
        row = dict(raw)
        row['progress'] = json.loads(row.pop('progress_json'))
        result.append(row)
    return result


def run_debug(store, owner, run_id):
    """Owner-scoped debug export for one run; never includes frozen settings, prompts or secrets."""
    raw = store.db.execute('''
        SELECT r.id,r.mode,r.refresh_scope,r.status,r.target_job_id,r.created_at,r.started_at,r.ended_at,r.error,r.progress_json,
            COALESCE(l.reported_usd,0) AS reported_usd,COALESCE(l.held_usd,0) AS held_usd
        FROM app_runs r LEFT JOIN (
            SELECT run_id,SUM(COALESCE(charged_usd,0)) AS reported_usd,
                SUM(CASE WHEN charged_usd IS NULL THEN reserved_usd ELSE 0 END) AS held_usd
            FROM usage_ledger WHERE user_id=? GROUP BY run_id
        ) l ON l.run_id=r.id
        WHERE r.id=? AND r.user_id=?''', (owner, run_id, owner)).fetchone()
    if not raw:
        return None
    run = dict(raw)
    run['progress'] = json.loads(run.pop('progress_json'))
    collection = []
    for seg in store.db.execute('''
        SELECT json_extract(i.config_json,'$.search.name') AS name,i.status,i.new_records,i.updated_records,
            i.duplicate_records,i.records_retrieved,i.coverage_json,i.errors
        FROM ingestion_runs i JOIN searches s ON s.id=i.search_id JOIN app_runs a ON a.id=i.app_run_id
        WHERE a.id=? AND a.user_id=? ORDER BY i.started_at,i.id''', (run_id, owner)):
        entry = dict(seg)
        entry['coverage'] = json.loads(entry.pop('coverage_json'))
        collection.append(entry)
    usage = [dict(r) for r in store.db.execute('''
        SELECT id,provider,status,input_tokens,output_tokens,reserved_usd,charged_usd,created_at
        FROM usage_ledger WHERE user_id=? AND run_id=? ORDER BY id''', (owner, run_id))]
    email = [dict(r) for r in store.db.execute('''
        SELECT id,status,attempts,error_code,created_at,updated_at
        FROM email_deliveries WHERE user_id=? AND run_id=? ORDER BY created_at,id''', (owner, run_id))]
    telegram = []
    for d in store.db.execute('SELECT id,status,payload_json,created_at FROM deliveries WHERE user_id=? AND run_id=? ORDER BY id', (owner, run_id)):
        payload = json.loads(d['payload_json'])
        telegram.append({
            'id': d['id'], 'status': d['status'], 'created_at': d['created_at'],
            'sent': payload.get('sent_count', 1 if d['status'] == 'sent' else 0),
            'total': len(payload.get('messages') or [None]),
        })
    return {
        'run': run,
        'collection': collection,
        'provider_diagnostics': store.provider_diagnostics(owner, run_id),
        'usage': usage,
        'results': store.run_results(owner, run_id),
        'deliveries': {'email': email, 'telegram': telegram},
    }
