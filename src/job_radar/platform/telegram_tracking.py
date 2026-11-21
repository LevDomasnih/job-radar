"""Bounded private /track drafts. Called inside the listener's update transaction."""
import json
import re
import uuid
from html import escape

from . import applications

DRAFT_TTL = 15 * 60
CLOCK_SKEW = 5


def cleanup(store, clock):
    store.db.execute('''DELETE FROM telegram_track_drafts WHERE expires_at<=? OR NOT EXISTS (
        SELECT 1 FROM telegram_command_accounts a WHERE a.user_id=telegram_track_drafts.user_id
        AND a.bot_key=telegram_track_drafts.bot_key AND a.controller_id=telegram_track_drafts.controller_id
        AND a.activated_at=telegram_track_drafts.binding_at AND a.error IS NULL)''', (clock,))


def _start(store, owner, clock, data=None):
    data = data or {}
    nonce = uuid.uuid4().hex
    step = 'confirm' if data else 'title'
    store.db.execute('''INSERT INTO telegram_track_drafts
        (user_id,bot_key,controller_id,binding_at,nonce,step,data_json,started_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET bot_key=excluded.bot_key,controller_id=excluded.controller_id,
        binding_at=excluded.binding_at,nonce=excluded.nonce,step=excluded.step,data_json=excluded.data_json,
        started_at=excluded.started_at,expires_at=excluded.expires_at''',
        (owner['user_id'], owner['bot_key'], owner['controller_id'], owner['activated_at'], nonce, step, json.dumps(data), clock, clock+DRAFT_TTL))
    return preview(data, nonce) if data else ('<b>Add an application</b>\nWhat position did you apply for?\n\nSend /cancel to discard. This draft expires in 15 minutes.', [], None)


def preview(data, nonce):
    text = (f'<b>{escape(data["title"])}</b> · {escape(data["company"])}\n'
            f'Stage: Applied\nApplied on: {data["applied_on"]}\n'
            + ('Link: '+escape(data['url'][:100])+('…' if len(data['url']) > 100 else '')+'\n' if data['url'] else 'No job link\n')
            + '\nSave to Tracking? You can edit dates and stage in Job Radar.')
    buttons = [[{'text': label, 'callback_data': f'track:{action}:{nonce}'} for action, label in [('save', 'Save application'), ('change', 'Change details')]],
               [{'text': 'Cancel', 'callback_data': f'track:cancel:{nonce}'}]]
    return text, buttons, None


def _draft(store, owner, clock):
    return store.db.execute('''SELECT * FROM telegram_track_drafts WHERE user_id=? AND bot_key=?
        AND controller_id=? AND binding_at=? AND expires_at>?''',
        (owner['user_id'], owner['bot_key'], owner['controller_id'], owner['activated_at'], clock)).fetchone()


def message(store, owner, command, argument, text, sent_at, clock):
    """Return an ordinary durable reply, or None for unrelated messages."""
    draft = _draft(store, owner, clock)
    if command == 'cancel':
        store.db.execute('DELETE FROM telegram_track_drafts WHERE user_id=?', (owner['user_id'],))
        return ('Application draft discarded.' if draft else 'No application draft is open.', [], None)
    if command == 'track':
        if argument:
            parts = [part.strip() for part in argument.split('|', 2)]
            if len(parts) not in {2, 3}:
                return 'Use /track Position | Company | https://example.com/job, or send /track for guided entry.', [], None
            try:
                title, company, url = applications.position_fields(dict(zip(('title', 'company', 'url'), parts)))
            except applications.TrackerError as exc:
                return escape(str(exc)), [], None
            return _start(store, owner, clock, {'title': title, 'company': company, 'url': url, 'applied_on': applications.today(store.settings(owner['user_id']).timezone)})
        return _start(store, owner, clock)
    if not draft or sent_at < int(draft['started_at']) - CLOCK_SKEW:
        if command == 'skip':
            return 'No application draft is open. Send /track to start.', [], None
        return None
    if command and command != 'skip':
        return None
    step = draft['step']
    data = json.loads(draft['data_json'])
    if step == 'confirm':
        return preview(data, draft['nonce'])
    if command == 'skip' and step != 'url':
        return 'The position and company are required. '+('What position?' if step == 'title' else 'Which company?'), [], None
    value = text.strip()
    try:
        if step in {'title', 'company'}:
            applications.position_fields({'title': value if step == 'title' else data['title'], 'company': value if step == 'company' else 'Pending'})
        else:
            value = '' if command == 'skip' else value
            applications.position_fields(data | {'url': value})
    except applications.TrackerError as exc:
        return escape(str(exc))+'\nTry again, or send /cancel.', [], None
    data[step] = value
    next_step = {'title': 'company', 'company': 'url', 'url': 'confirm'}[step]
    if next_step == 'confirm':
        data['applied_on'] = applications.today(store.settings(owner['user_id']).timezone)
    store.db.execute('UPDATE telegram_track_drafts SET step=?,data_json=? WHERE user_id=?', (next_step, json.dumps(data), owner['user_id']))
    if next_step == 'confirm':
        return preview(data, draft['nonce'])
    return ('Which company?' if next_step == 'company' else 'Job link? Send /skip if unavailable.', [], None)


def callback(store, owner, value, origin, clock):
    match = re.fullmatch(r'track:(save|change|cancel):([a-f0-9]{32})', value)
    if not match:
        return None
    draft = _draft(store, owner, clock)
    if not draft or draft['nonce'] != match[2] or draft['step'] != 'confirm':
        return 'This application preview has expired or was already handled. Check Tracking or send /track to start again.', [[{'text': 'Open Tracking →', 'url': origin+'/tracking'}]], None
    if match[1] == 'change':
        return _start(store, owner, clock)
    if match[1] == 'cancel':
        store.db.execute('DELETE FROM telegram_track_drafts WHERE user_id=?', (owner['user_id'],))
        return 'Application draft discarded.', [], None
    try:
        record, created = applications.create_manual(store, owner['user_id'], json.loads(draft['data_json']), creation_key=draft['nonce'])
    except applications.SourcePositionExists as exc:
        return escape(str(exc)), [[{'text': 'Open existing position →', 'url': origin+'/jobs/'+str(exc.job_id)}]], None
    except applications.TrackerError as exc:
        return escape(str(exc)), [], None
    store.db.execute('DELETE FROM telegram_track_drafts WHERE user_id=?', (owner['user_id'],))
    return ('<b>Application added.</b>' if created else '<b>This application is already recorded.</b>')+'\n'+escape(record['title'])+' · '+escape(record['company']), [[{'text': 'Open application →', 'url': origin+'/tracking/'+str(record['id'])}]], None
