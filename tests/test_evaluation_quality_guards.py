"""Deterministic facts, final verification and independent optional components."""
import json
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import deadlines, discovery
from job_radar.platform.assessment_components import component_notice
from job_radar.platform.compensation import target_with_evidence
from job_radar.platform.evaluation import Evaluator, JobAssessmentError, context, validated
from job_radar.platform.models import Assessment, Finding, Settings, brief_required, score
from job_radar.platform.run_execution import execute_run
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_failure_isolation import prepare, perform
from test_openrouter import reply


def test_preliminary_false_rejection_is_verified_and_manual_failure_can_skip(platform,payload):
    db,key,owner,_ = platform
    calls = []
    def respond(request):
        calls.append(request.url.path)
        data = reply(request).json()
        if request.url.path.endswith('systemone'):
            data['answers']['location'] = {'choice':'unmet','confidence':.99}
            data['answers']['location__evidence'] = {'choice':'p1','confidence':.99}
        return httpx.Response(200,json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(respond)) as client:
        settings = prepare(store,Vault(key),owner,payload,count=1,screening='jev')
        _,_,_,results = perform(store,Vault(key),owner,client)
        assert calls == ['/api/v1/systemone','/api/v1/chat/completions']
        assert results[0]['assessment']['provider']=='jev+openrouter'
        assert results[0]['ranking']['status']!='excluded'
        preliminary = Assessment(provider='jev',stage='screened',findings=[Finding(criterion_id='location',value='unmet',confidence=.99,evidence=['p1'])]).model_dump()
        assert brief_required(preliminary,settings) and score(preliminary,settings)['status']=='review'
        assert not brief_required(preliminary,settings,{'location':'unmet'})


@pytest.mark.parametrize('metadata, expected', [({},None),({'salary_currency':'CAD'},0),({'salary_currency':'USD'},10)])
def test_dollars_require_explicit_currency_corroboration(metadata,expected):
    result,_ = target_with_evidence(metadata,{'p1':'Annual base salary $100,000.'},130000,'CAD')
    assert result['value']==expected


def test_salary_is_not_requested_from_either_model_and_is_still_persisted(platform,payload):
    db,key,owner,_=platform
    seen=[]
    def respond(request):
        data=json.loads(request.content);seen.append(data)
        state=data.get('state') or json.loads(data['messages'][-1]['content'])['state']
        assert state['computed_findings'][0]['criterion_id']=='compensation_fit'
        if 'questions' in data:
            assert 'compensation_fit' not in data['questions'] and 'compensation_fit__evidence' not in data['questions']
        else:
            assert 'compensation_fit' not in data['response_format']['json_schema']['schema']['properties']['findings']['properties']
        return reply(request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(respond)) as client:
        prepare(store,Vault(key),owner,payload,count=1,screening='jev')
        _,_,_,results=perform(store,Vault(key),owner,client)
        assert len(seen)==2
        assert any(f['criterion_id']=='compensation_fit' for f in results[0]['assessment']['findings'])


def test_zero_confidence_values_are_unknown_but_manual_corrections_remain_authoritative(row):
    settings=Settings()
    raw=Assessment(findings=[Finding(criterion_id=c.id,value='met' if c.kind=='requirement' else 8 if c.kind=='rating' else None,confidence=0,evidence=['p1']) for c in settings.active_criteria()])
    result=validated(raw,settings,context(row,settings)['passages']).model_dump()
    rank=score(result,settings)
    assert rank['match'] is None and rank['status']=='review' and rank['coverage']==0
    assert score(result,settings,{'technical_fit':8})['match']==8


@pytest.mark.parametrize('field, value', [('bonus',{'value':'maybe','reason':'PRIVATE-INVALID'}),('position_summary',None),('fit_summary',7),('questions','bad'),('concerns',{}),('equity',None),('product_caution',None)])
def test_optional_failure_retains_core_and_exposes_fixed_notice_without_paid_recovery(platform,payload,field,value):
    db,key,owner,_=platform
    calls=[]
    def respond(request):
        calls.append(request)
        data=reply(request).json()
        body=json.loads(data['choices'][0]['message']['content'])
        body[field]=value
        data['choices'][0]['message']['content']=json.dumps(body)
        return httpx.Response(200,json=data)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(respond)) as client:
        settings = prepare(store,Vault(key),owner,payload,count=1)
        if field == 'product_caution':
            store.save_settings(owner,settings.model_copy(update={'product_anti_interests':'Gambling'}))
        status,run,progress,results=perform(store,Vault(key),owner,client)
        result=results[0]['assessment']
        assert status=='complete' and len(calls)==1 and progress['recovery_attempts']==0
        assert not results[0]['pending'] and field in result['issues']
        assert progress['incomplete_details']==1 and result['stage']=='complete'
        if field == 'product_caution':assert results[0]['ranking']['status']=='review'
        assert 'technical_fit' in {f['criterion_id'] for f in result['findings']}
        assert 'PRIVATE-INVALID' not in json.dumps(results)
        assert component_notice(result)
    with TestClient(create_app(db,key)) as web:
        sign_in(web)
        assert 'Unavailable details:' in web.get('/jobs/1').text
        assert 'Unavailable details:' in web.get('/runs/'+run['id']).text


def test_invalid_core_findings_still_fail_closed(row):
    settings=Settings()
    with httpx.Client(transport=httpx.MockTransport(lambda _:pytest.fail('No network'))) as client:
        evaluator=Evaluator(None,None,'owner','run',settings,client=client)
        evaluator.request=lambda *_:{'choices':[{'finish_reason':'stop','message':{'content':'{"findings":{}}'}}]}
        with pytest.raises(JobAssessmentError):evaluator.text(context(row,settings))


def test_pipeline_discovery_deadline_reserves_evaluation_time(platform,payload,monkeypatch):
    db,key,owner,_=platform
    clock=[100.0]
    def collect(store,source,settings,user_id,cancelled,**kwargs):
        assert source.deadline==100+deadlines.COLLECTION_SECONDS
        clock[0]=source.deadline
        return [{'retrieved':0,'new':0,'updated':0,'status':'failed','errors':['deadline: collection wall-clock limit reached']}]
    monkeypatch.setattr(discovery,'collect',collect)
    calls=[]
    def respond(request):calls.append(request);return reply(request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(respond)) as client:
        prepare(store,Vault(key),owner,payload,count=1)
        identity=store.enqueue(owner,'pipeline')
        with patch('job_radar.platform.run_execution.time.monotonic',lambda:clock[0]):
            status=execute_run(store,Vault(key),store.claim(),client=client)
        progress=json.loads(store.db.execute('SELECT progress_json FROM app_runs WHERE id=?',(identity,)).fetchone()[0])
        assert status=='partial' and progress['evaluated']==1 and len(calls)==1
        assert progress['execution_outcome']=='completed' and progress['failure_code']=='collection_error'
