"""Read-only, owner-scoped MCP stdio server over the dashboard's domain readers."""
import io
import json
import sqlite3

import pytest

from job_radar.agent_mcp import server, tools
from job_radar.cli import main
from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.platform import applications, notes
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from test_dashboard import platform  # noqa: F401  (fixture)

ALICE, BOB = 'alice@example.test', 'bob@example.test'


def exchange(db, email, *messages, raw=b''):
    reader = io.BytesIO(b''.join(json.dumps(m).encode() + b'\n' for m in messages) + raw)
    writer = io.BytesIO()
    server.run(db, email, reader, writer)
    return [json.loads(line) for line in writer.getvalue().splitlines()]


def call(db, email, name, arguments=None):
    message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name}}
    if arguments is not None:
        message['params']['arguments'] = arguments
    [response] = exchange(db, email, message)
    return response['result']


@pytest.fixture
def workspace(platform, payload):  # noqa: F811
    db, key, alice, bob = platform
    other = dict(payload, public_slug='bob-only-role', title='Bob Only Role', company='Hidden Co',
                 url='https://example.com/jobs/bob-only')
    with Store(db) as store:
        hidden_id, _ = store.upsert(normalize(WireJob.model_validate(other), other), 'S01')
        store.db.execute("INSERT OR IGNORE INTO user_discoveries VALUES (?,?,'fixture')", (bob, hidden_id))
        store.db.execute("INSERT INTO user_jobs(user_id,job_id,state,notes,updated_at) VALUES (?,1,'want_to_apply','Alice position note','today')", (alice,))
        store.db.execute("INSERT INTO user_jobs(user_id,job_id,notes,updated_at) VALUES (?,1,'Bob position note','today')", (bob,))
        store.db.commit()
        notes.save(store, alice, 1, 'Alice company note')
        notes.save(store, bob, 1, 'Bob company note')
        record, _ = applications.create_manual(store, alice, {'title': 'External Staff Role', 'company': 'Orbit', 'stage': 'screening', 'note': 'Referral'})
        bob_record, _ = applications.create_manual(store, bob, {'title': 'Bob External', 'company': 'Elsewhere'})
        store.save_secret(alice, 'openrouter', 'synthetic-secret-not-for-mcp', Vault(key))
    return db, alice, bob, hidden_id, record['id'], bob_record['id']


def test_initialize_negotiates_version_and_lists_read_only_tools(workspace):
    db = workspace[0]
    init, listed, pong = exchange(
        db, ALICE,
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        {'jsonrpc': '2.0', 'id': 'p', 'method': 'ping'},
    )
    assert init['result']['protocolVersion'] == '2025-06-18'
    assert init['result']['capabilities'] == {'tools': {'listChanged': False}}
    assert 'third-party' in init['result']['instructions']
    names = [tool['name'] for tool in listed['result']['tools']]
    assert names == ['list_positions', 'get_position', 'list_applications', 'get_application', 'list_notes', 'get_usage',
                     'set_decision', 'save_note', 'record_application', 'update_application', 'start_run']
    hints = {tool['name']: tool['annotations'] for tool in listed['result']['tools']}
    assert {name for name, hint in hints.items() if hint['readOnlyHint']} == set(names[:6])
    assert {name for name, hint in hints.items() if hint['openWorldHint']} == {'start_run'}
    assert {name for name, hint in hints.items() if hint['destructiveHint']} == {'save_note'}
    assert pong == {'jsonrpc': '2.0', 'id': 'p', 'result': {}}
    [unknown] = exchange(db, ALICE, {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '1999-01-01'}})
    assert unknown['result']['protocolVersion'] == server.PROTOCOL_VERSIONS[0]


def test_protocol_errors_are_bounded_and_never_crash(workspace):
    db = workspace[0]
    oversized = b'{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":"' + b'a' * server.MAX_MESSAGE_BYTES + b'"}}\n'
    responses = exchange(
        db, ALICE,
        {'jsonrpc': '2.0', 'id': 1, 'method': 'resources/list'},
        [{'jsonrpc': '2.0', 'id': 2, 'method': 'ping'}],
        {'jsonrpc': '2.0', 'id': None, 'method': 'ping'},
        {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'drop_everything'}},
        {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': ['list_positions']},
        raw=b'not json\n' + oversized + json.dumps({'jsonrpc': '2.0', 'id': 5, 'method': 'ping'}).encode() + b'\n',
    )
    assert [r.get('error', {}).get('code') for r in responses] == [-32601, -32600, -32600, -32602, -32602, -32700, -32600, None]
    assert responses[-1] == {'jsonrpc': '2.0', 'id': 5, 'result': {}}


def test_positions_are_owner_scoped_and_explain_triage(workspace):
    db, alice, bob, hidden_id, *_ = workspace
    listed = call(db, ALICE, 'list_positions', {'view': 'all'})
    assert 'isError' not in listed
    data = listed['structuredContent']
    assert json.loads(listed['content'][0]['text']) == data
    assert data['total'] == 1 and data['items'][0]['job_id'] == 1
    assert data['items'][0]['state'] == {'code': 'want_to_apply', 'label': 'Want to apply'}
    assert 'third-party' in data['note']
    assert call(db, ALICE, 'list_positions', {'view': 'want_to_apply'})['structuredContent']['total'] == 1
    assert call(db, ALICE, 'list_positions', {'view': 'ignore'})['structuredContent']['total'] == 0
    assert call(db, ALICE, 'list_positions', {'view': 'all', 'query': 'acme'})['structuredContent']['total'] == 1
    assert call(db, ALICE, 'list_positions', {'view': 'all', 'query': 'nothing-like-this'})['structuredContent']['total'] == 0
    bob_view = call(db, BOB, 'list_positions', {'view': 'all'})['structuredContent']
    assert {item['job_id'] for item in bob_view['items']} == {1, hidden_id}

    detail = call(db, ALICE, 'get_position', {'job_id': 1})['structuredContent']
    assert detail['title'] == 'Senior Backend Engineer' and detail['description']
    assert detail['position_note'] == 'Alice position note'
    assert detail['company_note'] == 'Alice company note'
    assert detail['decision'] == 'want_to_apply'
    assert {c['id'] for c in detail['criteria']} and all({'value', 'evidence', 'overridden'} <= set(c) for c in detail['criteria'])
    hidden = call(db, ALICE, 'get_position', {'job_id': hidden_id})
    assert hidden == {'content': [{'type': 'text', 'text': 'Position not found.'}], 'isError': True}
    assert call(db, ALICE, 'get_position', {'job_id': 10**6})['isError'] is True


def test_tracking_notes_and_usage_stay_private(workspace):
    db, alice, bob, hidden_id, own_application, bob_application = workspace
    tracked = call(db, ALICE, 'list_applications')['structuredContent']
    assert [item['title'] for item in tracked['items']] == ['External Staff Role']
    assert tracked['items'][0]['stage'] == 'screening'
    assert call(db, ALICE, 'list_applications', {'status': 'closed'})['structuredContent']['total'] == 0
    application = call(db, ALICE, 'get_application', {'application_id': own_application})['structuredContent']
    assert application['company'] == 'Orbit' and application['events'][0]['note'] == 'Referral'
    assert call(db, ALICE, 'get_application', {'application_id': bob_application})['isError'] is True

    own_notes = call(db, ALICE, 'list_notes')['structuredContent']
    assert [n['text'] for n in own_notes['company_notes']] == ['Alice company note']
    assert [n['text'] for n in own_notes['position_notes']] == ['Alice position note']
    assert call(db, ALICE, 'list_notes', {'query': 'zzz'})['structuredContent']['company_notes'] == []

    usage = call(db, ALICE, 'get_usage')['structuredContent']
    assert usage['spent_this_month_usd'] == 0 and usage['recent_runs'] == []
    everything = json.dumps([call(db, ALICE, name)['structuredContent'] for name in ('list_positions', 'list_applications', 'list_notes', 'get_usage')]
                            + [call(db, ALICE, 'get_position', {'job_id': 1})['structuredContent']])
    for private in ('synthetic-secret-not-for-mcp', 'Built Python services', 'Bob company note', 'Bob position note', 'Bob External', 'Hidden Co'):
        assert private not in everything


@pytest.mark.parametrize(('arguments', 'message'), [
    ({'view': 'everything'}, 'Argument view must be one of'),
    ({'limit': 0}, 'Argument limit is out of range.'),
    ({'limit': True}, 'Argument limit must be a integer.'),
    ({'min_match': float('nan')}, 'Argument min_match must be a number.'),
    ({'query': 'x' * 201}, 'Argument query is too long.'),
    ({'user_id': 'bob'}, 'Unknown argument: user_id'),
    ('list', 'Arguments must be an object.'),
])
def test_tool_arguments_are_validated(workspace, arguments, message):
    result = call(workspace[0], ALICE, 'list_positions', arguments)
    assert result['isError'] is True and result['content'][0]['text'].startswith(message)
    assert call(workspace[0], ALICE, 'get_position', {})['content'][0]['text'] == 'Missing argument: job_id'


def test_snapshot_is_query_only_and_inactive_accounts_are_refused(workspace):
    db, alice, *_ = workspace
    with tools.read_snapshot(db, ALICE) as (store, owner):
        assert owner == alice
        with pytest.raises(sqlite3.OperationalError):
            store.db.execute("UPDATE user_jobs SET notes='changed' WHERE user_id=?", (alice,))
    with Store(db) as store:
        store.db.execute("UPDATE users SET approval_status='disabled' WHERE id=?", (alice,))
        store.db.commit()
    with pytest.raises(tools.ToolError):
        exchange(db, ALICE)
    with pytest.raises(tools.ToolError):
        exchange(db, 'nobody@example.test')


def test_cli_serves_stdio_and_reports_unknown_accounts(workspace, monkeypatch, capsys):
    db = str(workspace[0])
    request = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}).encode() + b'\n'
    monkeypatch.setattr('sys.stdin', io.TextIOWrapper(io.BytesIO(request)))
    out = io.BytesIO()
    monkeypatch.setattr('sys.stdout', io.TextIOWrapper(out))
    assert main(['--db', db, 'mcp', '--user', ALICE]) == 0
    assert json.loads(out.getvalue())['result']['tools'][0]['name'] == 'list_positions'
    monkeypatch.undo()
    assert main(['--db', db, 'mcp', '--user', 'nobody@example.test']) == 1
    assert 'Account not found or not active.' in capsys.readouterr().err


def test_completed_assessments_drive_triage_views_brief_and_evidence(workspace):
    from job_radar.platform.evaluation import evaluation_key
    from job_radar.platform.models import Assessment, Finding
    from job_radar.platform.results import save_evaluation
    db, alice, bob, *_ = workspace
    with Store(db) as store:
        settings = store.settings(bob)
        settings.criteria = [c for c in settings.criteria if c.id in {'technical_fit', 'location'}]
        store.save_settings(bob, settings)
        job = dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        assessment = Assessment(
            findings=[Finding(criterion_id='technical_fit', value=8.0, confidence=.9, evidence=['Design and build distributed systems'], reason='Strong backend overlap.'),
                      Finding(criterion_id='location', value='unknown', confidence=.4, reason='Remote country not stated.')],
            position_summary='Backend role on distributed systems.', fit_summary='Matches your platform work.',
            questions=['Which countries can you hire from?'], provider='openrouter', model='test')
        save_evaluation(store, bob, job, evaluation_key(job, settings), assessment, settings)
    review = call(db, BOB, 'list_positions', {'view': 'review'})['structuredContent']
    assert [item['job_id'] for item in review['items']] == [1]
    card = review['items'][0]
    assert card['ai_result'] == 'Needs human review' and card['match'] == 8.0
    assert card['position_summary'] == 'Backend role on distributed systems.'
    assert card['triage_reasons'] == [{'label': 'Location fit', 'detail': 'Remote country not stated.'}]
    assert call(db, BOB, 'list_positions', {'view': 'match'})['structuredContent']['total'] == 0
    assert call(db, BOB, 'list_positions', {'view': 'review', 'min_match': 9})['structuredContent']['total'] == 0
    detail = call(db, BOB, 'get_position', {'job_id': 1})['structuredContent']
    assert detail['brief']['fit_summary'] == 'Matches your platform work.'
    assert detail['brief']['questions'] == ['Which countries can you hire from?']
    assert 'product_caution' not in detail['brief']
    technical = next(c for c in detail['criteria'] if c['id'] == 'technical_fit')
    assert technical == {'id': 'technical_fit', 'name': 'Technical fit', 'kind': 'rating', 'value': 8.0, 'model_value': 8.0,
                         'overridden': False, 'confidence': .9, 'reason': 'Strong backend overlap.',
                         'evidence': ['Design and build distributed systems']}
    assert detail['ranking']['status'] == 'review' and detail['ranking']['unknown'] == ['Location fit']
    with Store(db) as store:
        store.db.execute("INSERT INTO user_jobs(user_id,job_id,overrides_json,updated_at) VALUES (?,1,?,'today') ON CONFLICT(user_id,job_id) DO UPDATE SET overrides_json=excluded.overrides_json",
                         (bob, json.dumps({'location': 'met'})))
        store.db.commit()
    matched = call(db, BOB, 'list_positions', {'view': 'match'})['structuredContent']
    assert matched['total'] == 1 and matched['items'][0]['ai_result'] == 'AI match' and matched['items'][0]['triage_reasons'] == []
    location = next(c for c in call(db, BOB, 'get_position', {'job_id': 1})['structuredContent']['criteria'] if c['id'] == 'location')
    assert location['value'] == 'met' and location['model_value'] == 'unknown' and location['overridden'] is True
