"""Guided /track messages/buttons are private, durable and free of paid work."""
import asyncio
import json
import sqlite3

import httpx
import pytest

from job_radar.platform import applications, bot, telegram_tracking
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from test_bot import CLOCK, KEY, ORIGIN, TOKEN, commands, enable, sync, update
from test_dashboard import platform, empty_platform


def message(i, text, sender=123, clock=CLOCK):
    incoming = update(i, 'track', sender, clock)
    incoming['message']['text'] = text
    if text.startswith('/'):
        incoming['message']['entities'][0]['length'] = len(text.split(None, 1)[0])
    else:
        incoming['message'].pop('entities')
    return incoming


def callback(i, nonce, action='save', sender=123, clock=CLOCK):
    return {'update_id': i, 'callback_query': {'id': f'callback-{i}', 'from': {'id': sender, 'is_bot': False},
            'message': {'message_id': 99, 'date': clock, 'chat': {'id': sender, 'type': 'private'}},
            'data': f'track:{action}:{nonce}'}}


def prepare(store, vault, alice, text='/track Role | Private company | https://careers.example.test/123'):
    enable(store, vault, alice)
    sync(store, vault)
    bot.accept_update(store, vault, KEY, message(1, text), ORIGIN, CLOCK)
    return store.db.execute('SELECT nonce FROM telegram_track_drafts WHERE user_id=?', (alice,)).fetchone()[0]


def test_guided_tracking_survives_restart_and_saves_only_after_confirmation(empty_platform):
    path, key, alice, _ = empty_platform
    vault = Vault(key)
    with Store(path) as store:
        enable(store, vault, alice)
        sync(store, vault)
        for i, text in enumerate(['/track', 'Engineer 🛠 <private>', 'Private & company', 'https://careers.example.test/7'], 1):
            bot.accept_update(store, vault, KEY, message(i, text), ORIGIN, CLOCK)
        assert not applications.records(store, alice)
        preview = json.loads(commands(store)[-1]['reply_json'])
        assert '&lt;private&gt;' in preview['text'] and 'Private &amp; company' in preview['text']
        assert 'Applied on: '+applications.today() in preview['text']
        data = preview['reply_markup']['inline_keyboard'][0][0]['callback_data']
        nonce = data.rsplit(':', 1)[1]
    with Store(path) as store:
        incoming = callback(5, nonce)
        assert bot.accept_update(store, vault, KEY, incoming, ORIGIN, CLOCK) == 'callback-5'
        record = applications.records(store, alice)[0]
        assert record['title'] == 'Engineer 🛠 <private>' and record['stage'] == 'applied'
        assert record['applied_on'] == applications.today()
        assert not store.db.execute('SELECT 1 FROM telegram_track_drafts').fetchone()
        bot.accept_update(store, vault, KEY, incoming, ORIGIN, CLOCK)
        bot.accept_update(store, vault, KEY, callback(6, nonce), ORIGIN, CLOCK)
        assert len(applications.records(store, alice)) == 1
        assert len(commands(store)) == 6
        for table in ('app_runs', 'usage_ledger', 'deliveries', 'email_deliveries', 'evaluations'):
            assert not store.db.execute('SELECT 1 FROM '+table).fetchone()
        assert store.db.execute('SELECT count(*) FROM jobs').fetchone()[0] == 1


def test_shortcut_preview_skip_change_cancel_and_invalid_fields(platform):
    path, key, alice, _ = platform
    with Store(path) as store:
        vault = Vault(key)
        old_nonce = prepare(store, vault, alice)
        bot.accept_update(store, vault, KEY, callback(2, old_nonce, 'change'), ORIGIN, CLOCK)
        new_nonce = store.db.execute('SELECT nonce FROM telegram_track_drafts').fetchone()[0]
        assert new_nonce != old_nonce
        bot.accept_update(store, vault, KEY, callback(3, old_nonce), ORIGIN, CLOCK)
        assert not applications.records(store, alice)
        for i, text in enumerate(['/skip', 'Role', '', 'Company', 'javascript:bad', '/skip'], 4):
            bot.accept_update(store, vault, KEY, message(i, text), ORIGIN, CLOCK)
        draft = store.db.execute('SELECT * FROM telegram_track_drafts').fetchone()
        assert draft['step'] == 'confirm' and json.loads(draft['data_json'])['url'] == ''
        bot.accept_update(store, vault, KEY, callback(10, new_nonce, 'cancel'), ORIGIN, CLOCK)
        assert not store.db.execute('SELECT 1 FROM telegram_track_drafts').fetchone()
        bot.accept_update(store, vault, KEY, message(11, '/track Role | Company'), ORIGIN, CLOCK)
        bot.accept_update(store, vault, KEY, message(12, '/cancel'), ORIGIN, CLOCK)
        assert not applications.records(store, alice)
        assert not store.db.execute('SELECT 1 FROM telegram_track_drafts').fetchone()


def test_tracking_save_and_draft_cursor_roll_back_if_reply_intent_fails(platform):
    path, key, alice, _ = platform
    with Store(path) as store:
        vault = Vault(key)
        nonce = prepare(store, vault, alice)
        with store.transaction():
            store.db.execute("CREATE TRIGGER fail_intent BEFORE INSERT ON telegram_command_updates BEGIN SELECT RAISE(ABORT,'simulated disk failure'); END")
        with pytest.raises(sqlite3.IntegrityError):
            bot.accept_update(store, vault, KEY, callback(2, nonce), ORIGIN, CLOCK)
        assert not applications.records(store, alice)
        assert store.db.execute('SELECT nonce FROM telegram_track_drafts').fetchone()[0] == nonce
        assert store.db.execute('SELECT next_update FROM telegram_bot_state').fetchone()[0] == 2
        with store.transaction():
            store.db.execute('DROP TRIGGER fail_intent')
        bot.accept_update(store, vault, KEY, callback(2, nonce), ORIGIN, CLOCK)
        assert len(applications.records(store, alice)) == 1


@pytest.mark.parametrize('kind', ['group', 'forwarded', 'foreign_sender', 'bot_sender', 'missing_message', 'old_binding', 'wrong_nonce', 'disabled', 'expired', 'ambiguous'])
def test_callback_rejects_invalid_or_revoked_ownership_and_expired_previews(platform, kind):
    path, key, alice, bob = platform
    with Store(path) as store:
        vault = Vault(key)
        nonce = prepare(store, vault, alice)
        incoming = callback(2, nonce)
        now = CLOCK
        if kind == 'group': incoming['callback_query']['message']['chat']['type'] = 'group'
        elif kind == 'forwarded': incoming['callback_query']['message']['forward_origin'] = {}
        elif kind == 'foreign_sender': incoming['callback_query']['from']['id'] = 456
        elif kind == 'bot_sender': incoming['callback_query']['from']['is_bot'] = True
        elif kind == 'missing_message': incoming['callback_query'].pop('message')
        elif kind == 'old_binding': incoming['callback_query']['message']['date'] = CLOCK-1
        elif kind == 'wrong_nonce': incoming['callback_query']['data'] = 'track:save:'+'0'*32
        elif kind == 'disabled':
            settings = store.settings(alice)
            settings.telegram_commands_enabled = False
            store.save_settings(alice, settings)
        elif kind == 'expired': now += telegram_tracking.DRAFT_TTL+1
        elif kind == 'ambiguous':
            enable(store, vault, bob)
            sync(store, vault)
        bot.accept_update(store, vault, KEY, incoming, ORIGIN, now)
        assert not applications.records(store, alice)
        assert not applications.records(store, bob)


def test_revoked_drafts_are_erased_and_other_owners_cannot_consume_them(platform):
    path, key, alice, bob = platform
    with Store(path) as store:
        vault = Vault(key)
        nonce = prepare(store, vault, alice)
        enable(store, vault, bob, '456')
        sync(store, vault)
        bot.accept_update(store, vault, KEY, callback(2, nonce, sender=456), ORIGIN, CLOCK)
        assert not applications.records(store, bob)
        assert store.db.execute('SELECT user_id FROM telegram_track_drafts').fetchone()[0] == alice
        settings = store.settings(alice)
        settings.telegram_command_user = '789'
        store.save_settings(alice, settings)
        sync(store, vault, CLOCK+1)
        assert not store.db.execute('SELECT 1 FROM telegram_track_drafts').fetchone()


def test_poll_acknowledges_buttons_after_durable_save_and_preserves_uncertain_reply(platform):
    path, key, alice, _ = platform
    with Store(path) as store:
        vault = Vault(key)
        nonce = prepare(store, vault, alice)
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET initialized=1")
            store.db.execute("UPDATE telegram_command_updates SET status='sent'")
        calls = []
        def transport(request):
            method = request.url.path.rsplit('/', 1)[1]
            calls.append(method)
            if method == 'getUpdates':
                assert json.loads(request.content)['allowed_updates'] == ['message', 'callback_query']
                return httpx.Response(200, json={'ok': True, 'result': [callback(2, nonce)]})
            assert applications.records(store, alice)  # The transaction precedes HTTP.
            if method == 'answerCallbackQuery':
                return httpx.Response(200, json={'ok': True, 'result': True})
            raise httpx.ReadTimeout('uncertain send')
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
                await bot.poll_bot(store, vault, KEY, TOKEN, client, ORIGIN, CLOCK)
                await bot.send_replies(store, vault, KEY, TOKEN, client)
        asyncio.run(run())
        assert calls == ['getUpdates', 'answerCallbackQuery', 'sendMessage']
        assert commands(store)[-1]['status'] == 'uncertain'
        assert len(applications.records(store, alice)) == 1
