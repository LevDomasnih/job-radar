"""Read-only owner exports with explicit fields; never export frozen settings or secrets."""
import json
from collections import defaultdict

from job_radar.platform import applications, notes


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
            row.update(notes='', company_notes=[])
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
    position = [dict(row) for row in store.db.execute('''
        SELECT u.job_id,j.public_slug,j.title,j.company,j.original_url AS url,u.notes AS text,u.updated_at
        FROM user_jobs u JOIN jobs j ON j.id=u.job_id
        WHERE u.user_id=? AND trim(u.notes)!='' ORDER BY u.updated_at DESC,u.job_id DESC''', (owner,))]
    return {'company_notes': company, 'position_notes': position}


def executions(store, owner):
    # Aggregate by this owner before joining, and keep reported cost separate
    # from unresolved holds. Never select settings_json or delivery payloads.
    rows = store.db.execute('''
        SELECT r.id,r.mode,r.status,r.target_job_id,r.created_at,r.started_at,r.ended_at,r.error,r.progress_json,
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
