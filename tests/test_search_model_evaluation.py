"""The live evaluation helper must reserve costs, avoid retries and default offline."""
import importlib.util
import json
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def pilot():
    spec = importlib.util.spec_from_file_location('search_model_pilot', ROOT/'scripts/evaluate_search_models.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_case():
    return json.loads((ROOT/'tests/fixtures/search-model-profiles.json').read_text())[0]


def test_pilot_defaults_to_offline_without_reading_credentials_or_network(pilot, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        raise AssertionError('Offline preflight accessed a credential or network')
    monkeypatch.setattr(pilot, 'dotenv_values', forbidden)
    monkeypatch.setattr(pilot, 'execute_pilot', forbidden)
    monkeypatch.setattr('sys.argv', ['evaluate_search_models.py'])
    pilot.main()
    assert 'offline_preflight' in capsys.readouterr().out


def test_pilot_uses_both_configs_and_retains_accounted_cost_without_changing_app_default(pilot, tmp_path):
    calls = []
    answer = {'summary': 'Backend and platform roles.', 'roles': [
        {'name': 'Backend', 'purpose': 'Backend titles.', 'terms': ['backend engineer', 'backend developer'], 'categories': []},
        {'name': 'Platform', 'purpose': 'Platform titles.', 'terms': ['platform engineer', 'site reliability engineer'], 'categories': []}]}
    def provider(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={'id':'gen-1-synthetic', 'choices':[{'finish_reason':'stop','message':{'content':json.dumps(answer)}}],
            'usage':{'cost':.001,'prompt_tokens':100,'completion_tokens':100}})
    output = tmp_path/'report.json'
    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        report = pilot.execute_pilot([fixture_case()], output, .5, 'synthetic-private-key', client=client, directory=tmp_path/'data')
    assert len(calls) == 2
    assert calls[0]['reasoning'] == {'enabled':False}
    assert calls[1]['reasoning'] == {'effort':'medium','exclude':True}
    assert calls[0]['messages'] == calls[1]['messages']
    assert calls[0]['response_format'] == calls[1]['response_format']
    assert all(row['status']=='accepted' and row['ledger_status']=='complete' for row in report['records'])
    assert sum(row['charged_usd'] for row in report['records']) == .002
    assert all(summary['accepted']==1 for summary in report['summary'].values())
    assert 'synthetic-private-key' not in output.read_text()
    assert pilot.search_suggestions.MODEL == 'openai/gpt-6.2-sol'


def test_systemic_failure_stops_pilot_without_retry_and_retains_known_charge(pilot, tmp_path):
    calls = []
    def provider(request):
        calls.append(request)
        return httpx.Response(503, json={'error':{'message':'Untrusted body'},'usage':{'cost':.003}})
    output = tmp_path/'report.json'
    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        report = pilot.execute_pilot([fixture_case()], output, .5, 'synthetic-key', client=client, directory=tmp_path/'data')
    assert len(calls) == 1 and report['stop_reason'] == 'systemic_failure_no_retry'
    assert report['records'][0]['charged_usd'] == .003
    assert 'Untrusted body' not in output.read_text()


def test_budget_prevents_any_provider_call(pilot, tmp_path):
    def forbidden(request):
        raise AssertionError('Budget exhausted before the first request')
    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        report = pilot.execute_pilot([fixture_case()], tmp_path/'report.json', .001, 'synthetic-key',
            client=client, directory=tmp_path/'data')
    assert report['stop_reason'] == 'budget_reservation_limit' and report['records'] == []


def test_invalid_role_terms_keep_cost_and_provider_reference_for_diagnosis(pilot, tmp_path):
    answer = {'summary':'Design roles.', 'roles':[{'name':'Design','purpose':'Design titles.',
        'terms':['UX/UI Designer'],'categories':[]}]}
    def provider(request):
        return httpx.Response(200, json={'id':'gen-2-synthetic', 'choices':[{'finish_reason':'stop','message':{'content':json.dumps(answer)}}],
            'usage':{'cost':.001,'prompt_tokens':100,'completion_tokens':100}})
    output = tmp_path/'report.json'
    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        report = pilot.execute_pilot([fixture_case()], output, .5, 'synthetic-key', client=client, directory=tmp_path/'data')
    assert all(row['status']=='invalid_plan' for row in report['records'])
    assert all(row['response_id']=='gen-2-synthetic' and row['charged_usd']==.001 for row in report['records'])
    assert all(row['cost_source']=='provider_reported' and row['validation_errors'] for row in report['records'])
    assert json.loads(output.read_text())['in_flight'] is None
