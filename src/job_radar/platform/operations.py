"""Administrator operational aggregates and bounded controls, never workspace content."""
import time
from datetime import UTC, datetime, timedelta

from job_radar.storage.repository import now
from job_radar.platform import telemetry
from job_radar.platform.scheduling import interval_seconds, interval_label


def event(store,actor,user_id,action,run_id=None):
    store.db.execute('INSERT INTO admin_operation_events (actor_id,user_id,action,run_id,created_at) VALUES (?,?,?,?,?)',(actor,user_id,action,run_id,now()))


def pause(store,actor,user_id,paused,expected=None):
    """Caller owns transaction. User schedule saves cannot clear this hold."""
    row=store.db.execute('SELECT * FROM pipeline_schedules WHERE user_id=?',(user_id,)).fetchone()
    current=row['admin_paused'] if row else 0
    if expected is not None and current!=expected:raise ValueError('Schedule changed. Refresh the operations page.')
    owner=store.db.execute('SELECT active,approval_status FROM users WHERE id=?',(user_id,)).fetchone()
    if not owner:raise LookupError('Account not found')
    if not paused and (not owner['active'] or owner['approval_status']!='approved'):
        raise ValueError('Enable account access before resuming its schedule.')
    if row:
        due=time.time()+interval_seconds(row['interval_value'],row['interval_unit']) if not paused and row['enabled'] else None
        store.db.execute('UPDATE pipeline_schedules SET admin_paused=?,next_run_at=?,retry_after=0,blocked_reason=NULL,updated_at=? WHERE user_id=?',(int(paused),due,now(),user_id))
        if paused and row['last_run_id']:
            store.db.execute("UPDATE app_runs SET status='cancelled',ended_at=? WHERE id=? AND user_id=? AND status='queued'",(now(),row['last_run_id'],user_id))
    else:
        store.db.execute('INSERT INTO pipeline_schedules (user_id,admin_paused,updated_at) VALUES (?,?,?)',(user_id,int(paused),now()))
    event(store,actor,user_id,'pause_schedule' if paused else 'resume_schedule')


def cancel(store,actor,user_id,run_id,expected):
    """Caller owns transaction; expected state prevents cancelling a stale target."""
    row=store.db.execute('SELECT status FROM app_runs WHERE id=? AND user_id=?',(run_id,user_id)).fetchone()
    if not row:raise LookupError('Run not found')
    if expected not in {'queued','running'} or row['status']!=expected:
        raise ValueError('Run changed. Refresh the operations page.')
    store.db.execute("UPDATE app_runs SET status=?,ended_at=CASE WHEN status='queued' THEN ? ELSE ended_at END WHERE id=? AND user_id=?",('cancelled' if expected=='queued' else 'cancel_requested',now(),run_id,user_id))
    event(store,actor,user_id,'cancel_run',run_id)


def stop_user(store,actor,user_id):
    """Inside access-revocation transaction: no active work can escape the hold."""
    pause(store,actor,user_id,True)
    store.db.execute("""UPDATE app_runs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancel_requested' END,
        ended_at=CASE WHEN status='queued' THEN ? ELSE ended_at END
        WHERE user_id=? AND status IN ('queued','running')""",(now(),user_id))


def report(store,query='',period='30',page=1,vault=None):
    """Fixed aggregate projections; no credentials, prompts, job details or raw errors."""
    cutoff='' if period=='all' else (datetime.now(UTC)-timedelta(days=int(period))).isoformat()
    cte='''WITH r AS (
        SELECT user_id,count(*) AS runs,SUM(mode='pipeline') AS pipelines,
        SUM(mode='pipeline' AND status='complete') AS completed,
        SUM(mode='pipeline' AND status='partial') AS partial,
        SUM(mode='pipeline' AND status='failed') AS failed,
        SUM(mode='pipeline' AND status='interrupted') AS interrupted,
        SUM(mode='pipeline' AND status='cancelled') AS cancelled,
        SUM(CASE WHEN mode IN ('pipeline','evaluate') AND json_valid(progress_json)
            THEN MAX(0,CAST(COALESCE(json_extract(progress_json,'$.evaluated'),0) AS INTEGER)) ELSE 0 END) AS evaluated,
        MAX(created_at) AS last_run_at FROM app_runs WHERE created_at>=? GROUP BY user_id
    ), l AS (
        SELECT user_id,COALESCE(SUM(charged_usd),0) AS reported_cost,
        COALESCE(SUM(CASE WHEN charged_usd IS NULL THEN reserved_usd ELSE 0 END),0) AS unconfirmed,
        COALESCE(SUM(input_tokens),0) AS input_tokens,COALESCE(SUM(output_tokens),0) AS output_tokens
        FROM usage_ledger WHERE created_at>=? GROUP BY user_id
    ) '''
    fields=['runs','pipelines','completed','partial','failed','interrupted','cancelled','evaluated','reported_cost','unconfirmed','input_tokens','output_tokens']
    columns=','.join('COALESCE('+('l' if name in {'reported_cost','unconfirmed','input_tokens','output_tokens'} else 'r')+'.'+name+',0) AS '+name for name in fields)
    selection='''SELECT u.id,u.email,u.active,u.approval_status,u.is_admin,r.last_run_at,
        COALESCE(s.enabled,0) AS schedule_enabled,COALESCE(s.admin_paused,0) AS admin_paused,
        s.interval_days,s.interval_value,s.interval_unit,s.mode_selected,s.next_run_at,s.blocked_reason,'''+columns+'''
        FROM users u LEFT JOIN r ON r.user_id=u.id LEFT JOIN l ON l.user_id=u.id
        LEFT JOIN pipeline_schedules s ON s.user_id=u.id WHERE instr(lower(u.email),?)>0'''
    count=store.db.execute('SELECT count(*) FROM users WHERE instr(lower(email),?)>0',(query.lower(),)).fetchone()[0]
    pages=max(1,(count+24)//25);page=min(max(1,page),pages)
    params=(cutoff,cutoff,query.lower())
    totals=dict(store.db.execute(cte+'SELECT '+','.join('COALESCE(SUM('+name+'),0) AS '+name for name in fields)+' FROM ('+selection+')',params).fetchone())
    users=[dict(row) for row in store.db.execute(cte+selection+' ORDER BY u.email LIMIT 25 OFFSET ?',(*params,(page-1)*25))]
    ids=[row['id'] for row in users]
    active={uid:[] for uid in ids}
    blocked_counts={uid:(0,0) for uid in ids}
    if ids:
        for row in store.db.execute("SELECT id,user_id,mode,status,created_at FROM app_runs WHERE user_id IN ("+','.join('?' for _ in ids)+") AND status IN ('queued','running','cancel_requested') ORDER BY created_at",ids):
            active[row['user_id']].append(dict(row))
        has_events = store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='system_events'").fetchone()
        if has_events:
            hash_to_uid = {telemetry.user_hash(uid, vault=vault): uid for uid in ids}
            hashes = [h for h in hash_to_uid if h]
            if hashes:
                since_24h = time.time() - 86400
                sql = (
                    "SELECT user_hash, "
                    "SUM(CASE WHEN event='http.rate_limit' OR status_code=429 THEN 1 ELSE 0 END) AS rl, "
                    "count(*) AS total "
                    "FROM system_events "
                    "WHERE ts >= ? AND user_hash IN (" + ",".join("?" for _ in hashes) + ") "
                    "AND (event='http.rate_limit' OR (event='http.4xx' AND status_code IN (403, 413, 429))) "
                    "GROUP BY user_hash"
                )
                for row in store.db.execute(sql, (since_24h, *hashes)):
                    uid = hash_to_uid.get(row['user_hash'])
                    if uid:
                        blocked_counts[uid] = (int(row['rl'] or 0), int(row['total'] or 0))
    for row in users:
        row['active_runs']=active[row['id']]
        row['interval_label']=interval_label(row) if row['interval_value'] else ''
        row['rate_limited_24h'], row['blocked_24h'] = blocked_counts[row['id']]
    heartbeat = store.db.execute('SELECT heartbeat FROM worker_state WHERE id=1').fetchone()
    return {'users':users,'totals':totals,'count':count,'page':page,'pages':pages,'q':query,'period':period,'running':any(row['active_runs'] for row in users),
        'worker_online': bool(heartbeat and time.time() - heartbeat[0] < 180)}
