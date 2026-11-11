"""Removal must preserve data while making research requests unreachable."""
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from job_radar.platform.companies import Observation, Product, save_observation, save_product
from job_radar.platform.evaluation import Evaluator
from job_radar.platform.models import Assessment, COMPANY_RATING_IDS, Finding, RETIRED_RESEARCH_SETTINGS, Settings, score
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run, inbox
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_openrouter import reply


def old_settings():
    return Settings().model_dump() | {k: 'obsolete-value' for k in RETIRED_RESEARCH_SETTINGS} | {'company_research_enabled': True}


def test_old_snapshots_are_readable_without_restoring_retired_controls():
    original = old_settings()
    parsed = Settings.model_validate(original)
    assert not RETIRED_RESEARCH_SETTINGS.intersection(parsed.model_dump())
    assert original['company_research_enabled'] is True
    with pytest.raises(ValidationError):
        Settings.model_validate(original | {'unrecognised_setting': True})


def test_no_research_entrypoint_can_queue_work_or_reserve_money(platform):
    db, key, user, _ = platform
    with Store(db) as store:
        with pytest.raises(ValueError): store.enqueue(user, 'company_research', target_company_id=1)
        with pytest.raises(ValueError): store.enqueue(user, 'evaluate', target_company_id=1)
        run_id=store.enqueue(user,'evaluate')
        assert store.reserve(user,run_id,'company:openrouter:test',.01,store.settings(user)) is None
        with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail('No request may be made'))) as client:
            evaluator=Evaluator(store,Vault(key),user,run_id,store.settings(user),client=client)
            with pytest.raises(ValueError): evaluator.request('company',{'model':'openai/gpt-6-luna'})
            for field in ('tools','plugins','web_search_options'):
                with pytest.raises(ValueError): evaluator.request('text',{'model':'openai/gpt-6-luna',field:[]})
        assert store.spending(user)==0
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.post('/companies/1/research',data={'csrf':csrf}).status_code==404
        assert 'name="company_research' not in client.get('/connections').text
        page=client.get('/companies/1').text
        assert 'Research / refresh' not in page and 'Research sources' not in page


def test_retirement_migration_preserves_history_secrets_and_regular_queued_work(platform):
    db,key,user,_=platform
    vault=Vault(key)
    captured=json.dumps(old_settings())
    with Store(db) as store:
        store.save_secret(user,'openrouter','synthetic-existing-key',vault)
        with store.db:
            # Migration 013 only changes rows; removing its marker produces
            # exactly the schema at version 012 for this upgrade scenario.
            store.db.execute("DELETE FROM schema_migrations WHERE version='013_retire_company_research.sql'")
            store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(captured,user))
            for rid,mode,status in [('past','company_research','partial'),('retired','company_research','queued'),('vacancies','pipeline','queued')]:
                store.db.execute('INSERT INTO app_runs(id,user_id,mode,status,settings_json,created_at) VALUES (?,?,?,?,?,?)',(rid,user,mode,status,captured,'2026-11-01'))
            store.db.execute("INSERT INTO usage_ledger(user_id,run_id,provider,reserved_usd,status,created_at) VALUES (?,'past','company:openrouter:synthetic',.04,'uncertain','2026-11-01')",(user,))
            store.db.execute("INSERT INTO company_research_attempts(company_id,user_id,run_id,status,started_at) VALUES (1,?,'past','partial','2026-11-01')",(user,))
        save_observation(store,1,None,Observation(field='engineering',text='Historical automatic engineering claim.',source_url='https://acme.example.com/about',source_context='Historical source context'))
        save_observation(store,1,user,Observation(field='engineering',text='Account-owned engineering note retained.',source_url='https://acme.example.com/notes'))
        save_product(store,1,None,Product(name='Historical product',description='Historical product description.',source_url='https://acme.example.com/product'))
        tables=('users','user_secrets','company_observations','company_products','company_research_attempts','usage_ledger')
        before={t:[tuple(r) for r in store.db.execute('SELECT * FROM '+t)] for t in tables}
        key_bytes=Path(key).read_bytes()
    for _ in range(2):
        with Store(db) as store:
            for table,rows in before.items(): assert [tuple(r) for r in store.db.execute('SELECT * FROM '+table)]==rows
            assert store.secret(user,'openrouter',vault)=='synthetic-existing-key'
            assert Path(key).read_bytes()==key_bytes
            assert not RETIRED_RESEARCH_SETTINGS.intersection(json.loads(store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?',(user,)).fetchone()[0]))
            runs={r['id']:dict(r) for r in store.db.execute('SELECT * FROM app_runs')}
            assert runs['past']['status']=='partial' and runs['retired']['status']=='cancelled'
            assert runs['vacancies']['status']=='queued'
            assert all(r['settings_json']==captured for r in runs.values())
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert store.db.execute('PRAGMA foreign_key_check').fetchall()==[]


def test_late_retired_action_cancels_without_network_or_notifications(platform):
    db,key,user,_=platform
    with Store(db) as store:
        with store.db:
            store.db.execute("INSERT INTO app_runs(id,user_id,mode,settings_json,created_at) VALUES ('legacy',?,'company_research',?,'2026-11-01')",(user,json.dumps(old_settings())))
        with httpx.Client(transport=httpx.MockTransport(lambda r:pytest.fail('Retired work cannot make calls'))) as client:
            assert execute_run(store,Vault(key),store.claim(),client=client,telegram_client=client)=='cancelled'
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()


@pytest.mark.parametrize('screening',['jev','llm'])
def test_vacancy_processing_ignores_old_research_controls_and_public_evidence(platform,screening):
    db,key,user,other=platform
    vault=Vault(key)
    calls=[]
    def transport(request):
        calls.append(request)
        body=json.loads(request.content)
        assert not any(k in body for k in ('tools','plugins','web_search_options'))
        assert 'AUTOMATIC-CLAIM' not in request.content.decode()
        return reply(request)
    with Store(db) as store:
        store.save_secret(user,'openrouter','fake-openrouter-only',vault)
        with store.db:
            store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(json.dumps(old_settings()|{'screening':screening}),user))
        save_observation(store,1,None,Observation(field='engineering',text='AUTOMATIC-CLAIM historical observation.',source_url='https://acme.example.com/about',source_context='AUTOMATIC-CLAIM full source.'))
        save_product(store,1,None,Product(name='AUTOMATIC-CLAIM',description='Historical automatic product.',source_url='https://acme.example.com/product',source_context='AUTOMATIC-CLAIM context.'))
        save_observation(store,1,user,Observation(field='engineering',text='PRIVATE-NOTE explicitly checked by this user.',source_url='https://acme.example.com/notes'))
        assert store.company_sources(other,'Acme',1)==[]
        sources=store.company_sources(user,'Acme',1)
        assert len(sources)==1 and 'PRIVATE-NOTE' in sources[0]['text']
        store.enqueue(user,'evaluate')
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store,vault,store.claim(),client=client)=='complete'
        assert len(calls)==(2 if screening=='jev' else 1)
        assert not store.db.execute('SELECT 1 FROM company_research_attempts').fetchone()
        assert all(not r[0].startswith('company:') for r in store.db.execute('SELECT provider FROM usage_ledger'))


def test_unknown_company_dimensions_do_not_block_match_but_manual_values_count():
    settings=Settings(minimum_coverage=1)
    for c in settings.criteria: c.enabled=c.id in {'technical_fit','company_engineering'}
    assessment=Assessment(findings=[Finding(criterion_id='technical_fit',value=8),Finding(criterion_id='company_engineering')]).model_dump()
    assert score(assessment,settings)['match']==8
    assert score(assessment,settings)['coverage']==1
    manual=score(assessment,settings,{'company_engineering':0})
    assert manual['match']==6.4 and len(manual['components'])==2


@pytest.mark.parametrize('criterion',sorted(COMPANY_RATING_IDS))
def test_manual_unknown_company_correction_is_dormant_even_with_a_model_rating(criterion):
    settings=Settings(minimum_coverage=1)
    for c in settings.criteria: c.enabled=c.id in {'technical_fit',criterion}
    assessment=Assessment(findings=[Finding(criterion_id='technical_fit',value=8),Finding(criterion_id=criterion,value=9)]).model_dump()
    result=score(assessment,settings,{criterion:'unknown'})
    assert result['match']==8 and result['coverage']==1
    assert [c['id'] for c in result['components']]==['technical_fit']


def test_stale_research_backed_assessment_is_history_not_current_ranking(platform):
    db,_,user,_=platform
    result=Assessment(findings=[Finding(criterion_id='company_engineering',value=10,evidence=['[ce1_engineering] Historical automatic claim'])],summary='Old automatic company summary')
    with Store(db) as store:
        with store.db:
            store.db.execute("INSERT INTO evaluations(user_id,job_id,evaluation_key,input_hash,result_json,created_at) VALUES (?,1,'old-research-key','old-hash',?,'2026-11-01')",(user,result.model_dump_json()))
        job=inbox(store,user)[0]
        assert job['stale'] and job['pending'] and job['company_tier'] is None
        assert job['assessment']['summary']!='Old automatic company summary'
        assert json.loads(store.db.execute('SELECT result_json FROM evaluations').fetchone()[0])['summary']=='Old automatic company summary'
