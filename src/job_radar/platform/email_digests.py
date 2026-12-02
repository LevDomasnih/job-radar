"""Opt-in, owner-scoped digest outbox and pure multipart email presentation."""
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from html import escape

from job_radar.platform import mail
from job_radar.platform.assessment_components import component_notice
from job_radar.platform.locations import clean_location
from job_radar.platform.telegram import http_url, run_url
from job_radar.storage.repository import now

ERRORS = {
    'connection_failed': 'Email service could not be reached.',
    'smtp_rejected': 'Mail provider rejected the message.',
    'configuration_or_address': 'Check the service email configuration.',
    'acceptance_unknown': 'Provider acceptance is unknown.',
    'worker_restarted': 'Worker restarted during sending.',
    'payload_unavailable': 'The saved digest could not be read.',
    'daily_limit': 'Daily email limit reached; queued for later.',
}
DAILY_LIMIT = 24
FAILURE_INTERVAL = 7 * 24 * 3600


def content(payload, origin, unsubscribe_url=None):
    """Complete summaries, local assessment links, inline styles, no remote assets."""
    run_url(origin, str(uuid.UUID(payload['run_id'])))
    root = origin.rstrip('/')
    overview_url = root + '/overview'
    from job_radar.platform.run_alerts import MESSAGES, action, message
    failure = payload.get('failure_code')
    if failure is not None and failure not in MESSAGES:
        raise ValueError('Invalid failure alert')
    jobs = payload['jobs']
    if not isinstance(jobs,list) or len(jobs)>10:
        raise ValueError('Invalid digest')
    stamp = datetime.fromisoformat(payload['created_at']).astimezone(UTC).strftime('%d %b %Y · %H:%M UTC')
    matches = sum(not job.get('review') for job in jobs)
    reviews = len(jobs)-matches
    heading = ' · '.join(x for x in [f'{matches} match'+('es' if matches!=1 else '') if matches else '',f'{reviews} for review' if reviews else ''] if x) or 'No new matches'
    from .run_alerts import status_label
    status = status_label(payload['status'], payload.get('progress',{}))
    color = '#97c77b' if payload['status']=='complete' else '#ff4d5a' if payload['status']=='failed' else '#e79c70'
    plain = [f'JOB RADAR — {heading}',f'{status} · {stamp}',f'Overview: {overview_url}']
    cards = []
    if failure:
        heading = 'Your run needs attention'
        cta = action(failure) or {'href': '/connections?section=keys', 'label': 'Connectors'}
        cta_url = root + cta['href']
        plain = [f'JOB RADAR — {heading}', f'{status} · {stamp}', message(failure),
                 f'Overview: {overview_url}', f"{cta['label']}: {cta_url}"]
        cards.append('<tr><td style="padding:20px 0;border-top:1px solid #262626">'
                     f'<p style="margin:0 0 12px;color:#b8b8b8;font:400 14px/1.65 {mail.EMAIL_SANS}">'+escape(message(failure))+'</p>'
                     f'<p style="margin:0;font:500 13px/1.5 {mail.EMAIL_MONO}"><a href="'+escape(cta_url,quote=True)+'" style="color:#f5f5f5;text-decoration:underline;text-underline-offset:3px">Review '+escape(cta['label'])+' →</a></p></td></tr>')
    for job in jobs:
        identity = int(job['id'])
        if identity<=0:raise ValueError('Invalid vacancy')
        detail = f'{root}/jobs/{identity}'
        match = float(job['match'])
        if not 0<=match<=10:raise ValueError('Invalid score')
        label = 'Needs human review' if job.get('review') else 'AI match'
        if job.get('review'):
            score_color, score_bg = '#e79c70', '#2c1f19'
        elif match>=8:
            score_color, score_bg = '#97c77b', '#1d291c'
        elif match>=5:
            score_color, score_bg = '#e0bc70', '#2a2417'
        else:
            score_color, score_bg = '#ff4d5a', '#2e1719'
        location=clean_location(job.get('location')) or ''
        mode=str(job.get('work_mode') or '')
        assessment = job.get('assessment') or {}
        scope_parts = [job['company'], location, mode.capitalize() if mode and mode.casefold() not in location.casefold() else '']
        for key, name in [('bonus', 'Bonuses'), ('equity', 'Equity')]:
            if isinstance(assessment.get(key), dict) and assessment[key].get('value') == 'yes':
                scope_parts.append(name)
        scope = ' · '.join(str(v) for v in scope_parts if v)
        summary = str(job['summary'] or 'No summary available.')
        fit_summary = str(job.get('fit_summary') or '')
        component_warning = component_notice(assessment)
        issues = job['ranking'].get('unmet',[])+job['ranking'].get('unknown',[])+job['ranking'].get('cautions',[]) if job.get('review') else []
        checks = 'Check: '+', '.join(issues) if issues else ''
        original = http_url(job.get('url'))
        plain += ['',f'{match:.1f}/10 · {label}',str(job['title']),scope,summary]
        if fit_summary:plain.append('Posting fit: '+fit_summary)
        if component_warning:plain.append(component_warning)
        plain += [f'Assessment: {detail}']
        if checks:plain.append(checks)
        if original:plain.append('Original posting: '+original)
        links = f'<a href="{escape(detail,quote=True)}" style="color:#f5f5f5;text-decoration:underline;text-underline-offset:3px">View assessment →</a>'
        if original:links += f' <span style="color:#666666">&nbsp;·&nbsp;</span> <a href="{escape(original,quote=True)}" style="color:#8a8a8a;text-decoration:underline;text-underline-offset:3px">Original posting ↗</a>'
        cards.append('<tr><td style="padding:20px 0;border-top:1px solid #262626">'
            f'<p style="margin:0 0 10px"><span style="display:inline-block;padding:3px 9px;border-radius:4px;background:{score_bg};color:{score_color};font:600 12px/1.4 {mail.EMAIL_MONO}">{match:.1f}/10 · {escape(label)}</span></p>'
            f'<h2 style="margin:0 0 6px;font:600 18px/1.35 {mail.EMAIL_SANS};overflow-wrap:anywhere"><a href="{escape(detail,quote=True)}" style="color:#f5f5f5;text-decoration:none">{escape(str(job["title"]))}</a></h2>'
            f'<p style="margin:0 0 12px;color:#8a8a8a;font:400 13px/1.5 {mail.EMAIL_MONO};overflow-wrap:anywhere">{escape(scope)}</p>'
            f'<p style="margin:0 0 12px;color:#b8b8b8;font:400 14px/1.65 {mail.EMAIL_SANS};overflow-wrap:anywhere">{escape(summary).replace(chr(10),"<br>")}</p>'
            +(f'<p style="margin:0 0 14px;color:#b8b8b8;font:400 14px/1.6 {mail.EMAIL_SANS};overflow-wrap:anywhere"><strong style="color:#f5f5f5">Posting fit:</strong> {escape(fit_summary).replace(chr(10),"<br>")}</p>' if fit_summary else '')
            +(f'<p style="margin:0 0 12px;color:#e0bc70;font:400 13px/1.5 {mail.EMAIL_MONO}">{escape(component_warning)}</p>' if component_warning else '')
            +(f'<p style="margin:0 0 14px;color:#e79c70;font:400 13px/1.5 {mail.EMAIL_MONO}">{escape(checks)}</p>' if checks else '')
            +f'<p style="margin:0;font:500 13px/1.5 {mail.EMAIL_MONO}">{links}</p></td></tr>')
    if not jobs and not failure:
        plain.append('\nNo new matches.')
        cards.append('<tr><td style="padding:20px 0;border-top:1px solid #262626;color:#8a8a8a">No new matches.</td></tr>')
    settings_url = origin.rstrip('/')+'/connections?section=notifications'
    plain += ['',f'Notification preferences: {settings_url}']
    from job_radar.platform.unsubscribe import footer
    optout_plain,optout_html=footer(unsubscribe_url or origin.rstrip('/')+'/email/unsubscribe')
    body_html = (
        f'<p style="margin:0 0 8px;font:500 12px/1.4 {mail.EMAIL_MONO};color:{color}">{escape(status)} · {escape(stamp)}</p>'
        f'<h1 style="margin:0 0 18px;font:600 26px/1.25 {mail.EMAIL_SANS};letter-spacing:-0.025em;color:#f5f5f5">{escape(heading)}</h1>'
        + mail.cta_button(overview_url, 'Open Overview →')
        + '<table role="presentation" width="100%" cellspacing="0" cellpadding="0">' + ''.join(cards) + '</table>'
    )
    footer_html = f'<a href="{escape(settings_url,quote=True)}" style="color:#b8b8b8;text-decoration:underline;text-underline-offset:3px">Notification preferences</a> &nbsp;·&nbsp; {optout_html}'
    html = mail.email_shell(body_html, footer_html, origin)
    return 'Job Radar · '+('Run needs attention' if failure else 'Run failed' if payload['status']=='failed' else heading),'\n'.join(x for x in plain if x is not None)+optout_plain,html


def eligible(store,user_id,recipient=None):
    owner = store.db.execute('SELECT email,email_verified_at,active,approval_status FROM users WHERE id=?',(user_id,)).fetchone()
    if not owner or not owner['active'] or owner['approval_status']!='approved' or not owner['email_verified_at']:
        return None
    if recipient is not None and recipient!=owner['email']:
        return None
    if not store.settings(user_id).email_enabled:
        return None
    if store.db.execute('SELECT 1 FROM email_opt_outs WHERE user_id=? AND recipient=?',(user_id,owner['email'])).fetchone():return None
    try:mail.mailbox(owner['email'])
    except ValueError:return None
    return owner['email']


def enqueue(store,user_id,run_id,settings,progress,status,*,selected=None):
    """Caller owns the run-completion transaction; no nested commits or sending."""
    if not settings.email_enabled or not (recipient:=eligible(store,user_id)):
        return
    existing = store.db.execute('SELECT id FROM email_deliveries WHERE user_id=? AND run_id=?',(user_id,run_id)).fetchone()
    if existing:return existing[0]
    from job_radar.platform.run_alerts import MESSAGES, should_email, failure_code
    failure = failure_code(progress)
    if failure is not None and failure not in MESSAGES:
        raise ValueError('Invalid failure code')
    if failure and not should_email(failure):
        failure = None
    if failure and failure_reserved(store, user_id):
        # Suppress duplicate failure alerts within the rolling 7-day window
        # without dropping qualifying match digests from partial runs.
        failure = None
    if selected is None:
        from job_radar.platform.notifications import select_notifications
        selected = select_notifications(store,user_id,settings,channel='email')
    # Failure alerts do not depend on new matches or digest thresholds.
    if not selected and not failure:return
    run = store.db.execute('SELECT mode,created_at FROM app_runs WHERE id=? AND user_id=?',(run_id,user_id)).fetchone()
    if not run:raise ValueError('Run not found')
    briefs = []
    for job in selected:
        store.db.execute('INSERT INTO run_results VALUES (?,?,?) ON CONFLICT(run_id,job_id) DO NOTHING',(run_id,job['id'],json.dumps(job)))
        brief = {k:job.get(k) for k in ['id','signature','title','company','location','work_mode','summary','fit_summary','url','ranking','match','review']}
        brief['assessment'] = {k:{'value':job.get('assessment',{}).get(k,{}).get('value','unknown')} for k in ['bonus','equity']}
        brief['assessment']['issues'] = job.get('assessment',{}).get('issues',[])
        briefs.append(brief)
    payload = {'version':1,'run_id':run_id,'created_at':run['created_at'],'mode':run['mode'],'status':status,'progress':progress,'jobs':briefs}
    if failure:
        payload['failure_code'] = failure
    identity = str(uuid.uuid4())
    store.db.execute('INSERT INTO email_deliveries (id,user_id,run_id,recipient,payload_json,created_at,updated_at,failure_code) VALUES (?,?,?,?,?,?,?,?)',
                     (identity,user_id,run_id,recipient,json.dumps(payload),now(),now(),failure))
    return identity


def failure_reserved(store, user_id, *, exclude=None):
    """Caller holds the write lock: reserve pending alerts and a rolling send window."""
    return bool(store.db.execute("""SELECT 1 FROM email_deliveries WHERE user_id=? AND failure_code IS NOT NULL
        AND (? IS NULL OR id!=?) AND (status IN ('queued','sending') OR alert_attempted_at>?) LIMIT 1""",
        (user_id, exclude, exclude, time.time()-FAILURE_INTERVAL)).fetchone())


def recover(store):
    with store.transaction():
        store.db.execute("UPDATE email_deliveries SET status='uncertain',error_code='worker_restarted',updated_at=? WHERE status='sending'",(now(),))


def process_one(store,config,send_mail=None):
    if not config:return False
    send_mail = send_mail or mail.send
    if not store.db.execute("SELECT 1 FROM email_deliveries WHERE status='queued' AND next_attempt_at<=? LIMIT 1",(time.time(),)).fetchone():
        return False
    with store.transaction():

        row = store.db.execute("""SELECT d.* FROM email_deliveries d JOIN app_runs r ON r.id=d.run_id AND r.user_id=d.user_id
            WHERE d.status='queued' AND d.next_attempt_at<=? AND r.status NOT IN ('queued','running','cancel_requested')
            ORDER BY d.created_at,d.id LIMIT 1""",(time.time(),)).fetchone()
        if not row:return False
        if not eligible(store,row['user_id'],row['recipient']):
            store.db.execute("UPDATE email_deliveries SET status='cancelled',updated_at=? WHERE id=?",(now(),row['id']))
            return True
        if row['failure_code'] and failure_reserved(store, row['user_id'], exclude=row['id']):
            try:
                queued_payload = json.loads(row['payload_json'])
            except ValueError:
                queued_payload = {}
            if not queued_payload.get('jobs'):
                store.db.execute("UPDATE email_deliveries SET status='cancelled',updated_at=? WHERE id=?", (now(),row['id']))
                return True
            # Strip the suppressed failure banner so qualifying matches still deliver.
            queued_payload.pop('failure_code', None)
            new_json = json.dumps(queued_payload)
            store.db.execute("UPDATE email_deliveries SET failure_code=NULL,payload_json=?,updated_at=? WHERE id=?", (new_json, now(), row['id']))
            row = dict(row) | {'failure_code': None, 'payload_json': new_json}
        since = (datetime.now(UTC)-timedelta(days=1)).isoformat()
        recent = store.db.execute('SELECT count(*) FROM email_deliveries WHERE user_id=? AND attempts>0 AND updated_at>?',(row['user_id'],since)).fetchone()[0]
        if row['attempts']==0 and recent>=DAILY_LIMIT:
            store.db.execute("UPDATE email_deliveries SET next_attempt_at=?,error_code='daily_limit' WHERE id=?",(time.time()+3600,row['id']))
            return True
        try:
            if len(row['payload_json'].encode())>1_000_000:raise ValueError('Invalid digest size')
            payload = json.loads(row['payload_json'])
            content(payload,config.origin)
            if payload['run_id']!=row['run_id']:raise ValueError('Wrong run')
            if payload.get('failure_code') != row['failure_code']:raise ValueError('Wrong failure')
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            store.db.execute("UPDATE email_deliveries SET status='failed',error_code='payload_unavailable',updated_at=? WHERE id=?",(now(),row['id']))
            return True
        store.db.execute("UPDATE email_deliveries SET status='sending',attempts=attempts+1,error_code=NULL,updated_at=?,alert_attempted_at=CASE WHEN failure_code IS NOT NULL THEN ? ELSE NULL END WHERE id=? AND status='queued'",(now(),time.time(),row['id']))
    try:
        outcome,code = send_mail(config,dict(row)|{'purpose':'digest','payload':payload})
        if outcome not in {'sent','retry','failed','uncertain'}:raise ValueError('Invalid send outcome')
    except Exception:
        outcome,code = 'uncertain','acceptance_unknown'
    if outcome=='retry':outcome='queued' if row['attempts']+1<3 else 'failed'
    with store.transaction():
        store.db.execute("UPDATE email_deliveries SET status=?,error_code=?,next_attempt_at=?,updated_at=? WHERE id=? AND status='sending'",
                         (outcome,code if isinstance(code,str) and code in ERRORS else None,time.time()+60*(2**min(row['attempts'],2)),now(),row['id']))
        if outcome=='sent':
            for job in payload['jobs']:
                store.db.execute('INSERT INTO email_notified_jobs VALUES (?,?,?,?,?) ON CONFLICT(user_id,job_id,signature) DO UPDATE SET match=MAX(email_notified_jobs.match,excluded.match),updated_at=excluded.updated_at',
                                 (row['user_id'],job['id'],job['signature'],job['match'],now()))
    return True


def retry(store,user_id,identity,expected,accept_duplicate=False):
    with store.transaction():

        row = store.db.execute('SELECT d.*,r.status AS run_status FROM email_deliveries d JOIN app_runs r ON r.id=d.run_id WHERE d.id=? AND d.user_id=?',(identity,user_id)).fetchone()
        if not row:raise ValueError('Email delivery not found')
        if row['status']!=expected or expected not in {'failed','uncertain','cancelled'} or row['run_status'] in {'queued','running','cancel_requested'}:
            raise ValueError('Delivery changed. Refresh this page.')
        if expected=='uncertain' and not accept_duplicate:
            raise ValueError('Acknowledge the possible duplicate before retrying.')
        if not eligible(store,user_id,row['recipient']):
            raise ValueError('Enable email notifications for your verified sign-in address first.')
        if row['failure_code'] and (failure_reserved(store, user_id, exclude=identity)
                or row['alert_attempted_at'] is not None and row['alert_attempted_at'] > time.time()-FAILURE_INTERVAL):
            raise ValueError('Failure emails are limited to once every seven days. Review the run on the website.')
        store.db.execute("UPDATE email_deliveries SET status='queued',attempts=0,next_attempt_at=0,error_code=NULL,updated_at=? WHERE id=? AND user_id=?",(now(),identity,user_id))
