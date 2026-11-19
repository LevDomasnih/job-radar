"""A saved application decision stops review without erasing prior evidence or costs."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import notifications
from job_radar.platform.evaluation import evaluation_key, rule_assessment
from job_radar.platform.results import save_evaluation
from job_radar.platform.run_execution import execute_run
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_openrouter import reply


@pytest.mark.parametrize('retry',[False,True])
def test_decided_job_hides_actions_and_rejects_old_target_forms_for_its_owner(platform,retry):
    db,key,alice,bob=platform
    with Store(db) as store:
        settings=store.settings(alice)
        job=dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        cache_key=evaluation_key(job,settings)
        save_evaluation(store,alice,job,cache_key,rule_assessment(job,settings),settings)
        original=store.db.execute('SELECT result_json FROM evaluations WHERE user_id=?',(alice,)).fetchone()[0]
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        assert 'Evaluate this job' in web.get('/jobs/1').text
        assert web.post('/jobs/1/state',data={'csrf':csrf,'state':'want_to_apply','expected':'new','return_to':'/matches'}).status_code==200
        page=web.get('/jobs/1').text
        assert 'Evaluate this job' not in page and 'Retry evaluation' not in page and 'Evaluation pending' not in page
        assert 'Original posting' in page and 'Position notes' in page
        assert 'Pending AI' not in web.get('/matches').text
        data={'csrf':csrf,'mode':'evaluate','job_id':'1'}
        if retry:data['retry_ai']='on'
        rejected=web.post('/runs',data=data)
        assert rejected.status_code==400 and 'Jobs in Want to Apply do not need further evaluation.' in rejected.text
        csrf=sign_in(web,'bob@example.test')
        assert 'Evaluate this job' in web.get('/jobs/1').text
        assert web.post('/runs',data={'csrf':csrf,'mode':'evaluate','job_id':'1'}).status_code==200
    with Store(db) as store:
        assert not store.db.execute('SELECT 1 FROM app_runs WHERE user_id=?',(alice,)).fetchone()
        assert store.db.execute('SELECT result_json FROM evaluations WHERE user_id=?',(alice,)).fetchone()[0]==original
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not notifications.select_notifications(store,alice,settings,'email')


@pytest.mark.parametrize('targeted',[False,True])
def test_decision_after_enqueue_skips_all_provider_work(platform,targeted):
    db,key,alice,_=platform
    with Store(db) as store:
        options=store.settings(alice)
        options.screening='llm'
        store.save_settings(alice,options)
        vault=Vault(key)
        store.save_secret(alice,'openrouter','fake-openrouter-only',vault)
        run_id=store.enqueue(alice,'evaluate',1 if targeted else None)
        with store.transaction():
            store.db.execute("INSERT INTO user_jobs(user_id,job_id,state,updated_at) VALUES (?,1,'want_to_apply','now')",(alice,))
        calls=[]
        with httpx.Client(transport=httpx.MockTransport(lambda request:calls.append(request) or reply(request))) as client:
            assert execute_run(store,vault,store.claim(),client=client)=='complete'
        assert not calls and not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not store.db.execute('SELECT 1 FROM evaluations').fetchone()
        assert store.run_results(alice,run_id)[0]['queue']['deferred']=='want_to_apply'


def test_decision_during_screening_stops_paid_brief_and_retains_screening_charge(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        options=store.settings(alice)
        options.screening='jev'
        options.summaries=True
        store.save_settings(alice,options)
        vault=Vault(key)
        store.save_secret(alice,'openrouter','fake-openrouter-only',vault)
        run_id=store.enqueue(alice,'evaluate')
        calls=[]
        def respond(request):
            calls.append(request.url.path)
            with store.transaction():
                store.db.execute("INSERT INTO user_jobs(user_id,job_id,state,updated_at) VALUES (?,1,'want_to_apply','now')",(alice,))
            return reply(request)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            assert execute_run(store,vault,store.claim(),client=client)=='complete'
        assert calls==['/api/v1/systemone']
        assert store.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0]==1
        assert store.db.execute('SELECT charged_usd FROM usage_ledger').fetchone()[0]>0
        result=store.run_results(alice,run_id)[0]
        assert result['assessment']['stage']=='screened' and result['queue']['deferred']=='want_to_apply'
        progress=json.loads(store.db.execute('SELECT progress_json FROM app_runs WHERE id=?',(run_id,)).fetchone()[0])
        assert progress['pending']==progress['evaluated']==0 and progress['deferred']==1


def test_new_job_with_manual_feedback_still_evaluates(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        options=store.settings(alice)
        options.screening='llm'
        store.save_settings(alice,options)
        vault=Vault(key)
        store.save_secret(alice,'openrouter','fake-openrouter-only',vault)
        with store.transaction():
            store.db.execute("INSERT INTO user_jobs(user_id,job_id,state,overrides_json,updated_at) VALUES (?,1,'new',?,'now')",(alice,json.dumps({'technical_fit':7})))
        run_id=store.enqueue(alice,'evaluate')
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            assert execute_run(store,vault,store.claim(),client=client)=='complete'
        assert store.run_results(alice,run_id)[0]['pending'] is False
        assert json.loads(store.db.execute('SELECT overrides_json FROM user_jobs WHERE user_id=?',(alice,)).fetchone()[0])=={'technical_fit':7}
