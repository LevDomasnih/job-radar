"""Mocked, budgeted output recovery with durable admission and private diagnostics."""
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import attempts
from job_radar.platform.evaluation import Evaluator, JobAssessmentError, context, evaluation_key
from job_radar.platform.inbox import inbox
from job_radar.platform.provider_protocol import Diagnostic, metadata, object_json, ObjectJSONError
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.platform.workspace import Baselines
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_failure_isolation import prepare, perform, malformed
from test_openrouter import reply


def keyed_reply(request):
    envelope = reply(request).json()
    if request.url.path.endswith('completions'):
        body = json.loads(envelope['choices'][0]['message']['content'])
        body['findings'] = {f.pop('criterion_id'): f for f in body['findings']}
        envelope['choices'][0]['message']['content'] = json.dumps(body)
        envelope.update(model='openai/gpt-6-luna', provider='OpenAI', id='gen-123-test')
    return httpx.Response(200,json=envelope)


@pytest.mark.parametrize('failure', ['trailing', 'length', 'schema', 'empty'])
def test_text_recovery_runs_after_unaffected_jobs_and_reuses_jev(platform,payload,failure):
    db,key,owner,other = platform
    calls = []
    def provider(request):
        assert not store.db.in_transaction
        data = json.loads(request.content)
        if request.url.path.endswith('systemone'):
            calls.append(('jev',json.loads(data['state']['passages']['p0'])['title']))
            return keyed_reply(request)
        prompt = json.loads(data['messages'][-1]['content'])
        title = json.loads(prompt['state']['passages']['p0'])['title']
        calls.append(('text',title))
        assert data['messages'][0]['role'] == 'system'
        schema = data['response_format']['json_schema']['schema']
        assert schema['properties']['findings']['type'] == 'object'
        assert not {'provider','model','stage'} & schema['properties'].keys()
        if len(calls) == 2:
            envelope = keyed_reply(request).json()
            if failure == 'trailing':envelope['choices'][0]['message']['content'] += '\n{"private":"CV must never be stored"}'
            if failure == 'length':envelope['choices'][0]['finish_reason'] = 'length'
            if failure == 'schema':envelope['choices'][0]['message']['content'] = '{"findings":{}}'
            if failure == 'empty':envelope['choices'][0]['message']['content'] = ''
            return httpx.Response(200,json=envelope)
        return keyed_reply(request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        vault = Vault(key)
        prepare(store,vault,owner,payload,count=3,screening='jev')
        status,run,progress,results = perform(store,vault,owner,client)
        assert status == 'complete' and run['error'] is None
        assert progress['evaluated'] == 3 and progress['failed'] == progress['pending'] == 0
        assert progress['recovered'] == progress['recovery_attempts'] == 1
        assert progress['execution_outcome'] == 'completed' and 'failure_code' not in progress
        assert [stage for stage,_ in calls] == ['jev','text','jev','text','jev','text','text']
        assert calls[1] == calls[-1] and all(not r['pending'] and not r.get('error') for r in results)
        recovered_job = next(r for r in results if r['title']==calls[-1][1])
        assert recovered_job['queue']['recovery_status'] == 'succeeded'
        diagnostics = store.provider_diagnostics(owner,run['id'])
        failed,recovered = diagnostics[1],diagnostics[-1]
        assert recovered['diagnostic']['recovery_of'] == failed['id']
        for row in [failed,recovered]:
            d = row['diagnostic']
            assert d['job_id'] == next(r['id'] for r in results if r['title']==calls[-1][1]) and len(d['schema_hash']) == len(d['prompt_hash']) == 64
            assert d['max_output_tokens'] == 6000 and d['response_format'] == 'json_schema'
            assert d['actual_provider'] == 'OpenAI' and d['actual_model'] == 'openai/gpt-6-luna'
            assert d['application_version'] and d['evaluator_version']
        assert store.spending(owner) == pytest.approx(3*.000042 + 4*.0002)
        assert 'CV must never be stored' not in json.dumps(diagnostics)
        assert store.provider_diagnostics(other,run['id']) == []
        assert store.run_results(other,run['id']) == []


@pytest.mark.parametrize('limit', ['count','cost','share'])
def test_run_recovery_allowance_is_enforced_before_another_call(platform,payload,monkeypatch,limit):
    db,key,owner,_ = platform
    calls=[]
    if limit == 'count':monkeypatch.setattr(attempts,'MAX_RUN_RECOVERIES',0)
    if limit == 'cost':monkeypatch.setattr(attempts,'MAX_RECOVERY_USD',.00001)
    if limit == 'share':monkeypatch.setattr(attempts,'RECOVERY_BUDGET_SHARE',.00001)
    def provider(request):
        calls.append(request)
        return malformed(request,'schema')
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        prepare(store,Vault(key),owner,payload,count=1)
        status,run,progress,results = perform(store,Vault(key),owner,client)
        assert status == 'partial' and len(calls) == 1 and progress['recovery_attempts'] == 0
        assert progress['execution_outcome'] == 'completed'
        assert results[0]['queue']['recovery']['label'] == 'Cooling down'
        assert store.spending(owner) == .0002


@pytest.mark.parametrize('change', ['cancel','decision','budget','monthly','uncertain'])
def test_live_guards_block_recovery_after_other_jobs(platform,payload,change):
    db,key,owner,_ = platform
    calls=[]
    def provider(request):
        calls.append(request)
        if len(calls)==1:
            if change == 'uncertain':
                envelope = malformed(request,'schema').json()
                envelope['usage'] = {}
                return httpx.Response(200,json=envelope)
            return malformed(request,'schema')
        if len(calls)==2:
            with store.transaction():
                if change=='cancel':store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE id=?",(run_id,))
                elif change=='decision':store.db.execute("INSERT INTO user_jobs(user_id,job_id,state,updated_at) VALUES (?,?,'ignore','now')",(owner,failed_id))
                elif change in {'budget','monthly'}:
                    live=store.settings(owner)
                    if change=='budget':live.run_budget=0
                    else:live.monthly_budget=0
                    store.save_settings(owner,live)
        return keyed_reply(request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        settings=prepare(store,Vault(key),owner,payload,count=2)
        # Queue order is deterministic; use its first job for the concurrent decision.
        from job_radar.platform.queue import plan_queue
        failed_id=plan_queue(store,owner,settings).selected[0].job['id']
        run_id=store.enqueue(owner,'evaluate')
        from job_radar.platform.run_execution import execute_run
        status=execute_run(store,Vault(key),store.claim(),client=client)
        assert len(calls)==2
        assert status == ('cancelled' if change=='cancel' else 'complete' if change=='decision' else 'partial')
        assert store.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0]==2
        if change=='uncertain':
            assert store.db.execute('SELECT charged_usd FROM usage_ledger ORDER BY id LIMIT 1').fetchone()[0] is None


def test_recovery_reservation_is_durable_and_cannot_be_replayed_or_cross_tenant(platform,payload):
    db,key,owner,other=platform
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(lambda r:malformed(r,'schema'))) as client:
        settings=prepare(store,Vault(key),owner,payload,count=1)
        run_id=store.enqueue(owner,'evaluate');store.claim()
        job=dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        semantic=evaluation_key(job,settings)
        evaluator=Evaluator(store,Vault(key),owner,run_id,settings,client)
        evaluator.job_attempt=(job['id'],{'text':semantic})
        with pytest.raises(JobAssessmentError):evaluator.text(context(job,settings))
        parent=evaluator.last_ledger
    # Another connection (or worker restart) must see the same durable barriers.
    with Store(db) as first,Store(db) as second:
        assert first.reserve(other,run_id,'openrouter:openai/gpt-6-luna',.001,settings,attempt=(1,'text',semantic),recovery_of=parent) is None
        for bad in [(2,'text',semantic),(1,'jev',semantic),(1,'text','wrong-key')]:
            with pytest.raises(attempts.RetryBlocked):first.reserve(owner,run_id,'openrouter:openai/gpt-6-luna',.001,settings,attempt=bad,recovery_of=parent)
        child=first.reserve(owner,run_id,'openrouter:openai/gpt-6-luna',.001,settings,attempt=(1,'text',semantic),recovery_of=parent)
        assert child and json.loads(first.db.execute('SELECT diagnostics_json FROM usage_ledger WHERE id=?',(child,)).fetchone()[0])['recovery_of']==parent
        with pytest.raises(attempts.RetryBlocked):second.reserve(owner,run_id,'openrouter:openai/gpt-6-luna',.001,settings,attempt=(1,'text',semantic),recovery_of=parent)
        assert first.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0]==2


def test_uncertain_recovery_keeps_its_hold_and_blocks_future_automatic_calls(platform,payload):
    db,key,owner,_=platform
    calls=[]
    def provider(request):
        calls.append(request)
        if len(calls)==1:return malformed(request,'schema')
        raise httpx.ReadTimeout('private transport error',request=request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        prepare(store,Vault(key),owner,payload,count=1)
        status,run,progress,_=perform(store,Vault(key),owner,client)
        assert status=='partial' and len(calls)==2 and progress['recovery_attempts']==1
        assert progress['execution_outcome']=='stopped'
        ledgers=store.db.execute('SELECT id,charged_usd,reserved_usd,diagnostics_json FROM usage_ledger ORDER BY id').fetchall()
        assert ledgers[0]['charged_usd']==.0002 and ledgers[1]['charged_usd'] is None
        assert json.loads(ledgers[1]['diagnostics_json'])['recovery_of']==ledgers[0]['id']
        assert store.spending(owner)==pytest.approx(.0002+ledgers[1]['reserved_usd'])
        assert inbox(store,owner)[0]['retry_state']['label']=='Billing unconfirmed'
        perform(store,Vault(key),owner,client)
        assert len(calls)==2


def test_live_manual_requirement_correction_can_skip_the_recovery_call(platform,payload):
    db,key,owner,_=platform
    calls=[]
    def provider(request):
        calls.append(request)
        if len(calls)==2:return malformed(request,'schema')
        if len(calls)==4:
            with store.transaction():
                store.db.execute("""INSERT INTO user_jobs(user_id,job_id,state,overrides_json,updated_at)
                    VALUES (?,?,'new',?,'now') ON CONFLICT(user_id,job_id) DO UPDATE SET overrides_json=excluded.overrides_json""",
                    (owner,failed_id,json.dumps({'engineering_role':'unmet'})))
        return keyed_reply(request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        settings=prepare(store,Vault(key),owner,payload,count=2,screening='jev')
        from job_radar.platform.queue import plan_queue
        failed_id=plan_queue(store,owner,settings).selected[0].job['id']
        status,run,progress,results=perform(store,Vault(key),owner,client)
        assert status=='complete' and len(calls)==4 and progress['recovery_attempts']==0
        corrected=next(r for r in results if r['id']==failed_id)
        assert not corrected['pending'] and corrected['assessment']['stage']=='brief_skipped'
        assert corrected['queue']['recovery_status']=='no_longer_required'


def test_run_wide_count_cap_spans_multiple_postings(platform,payload):
    db,key,owner,_=platform
    sequence=[]
    seen=set()
    def provider(request):
        prompt=json.loads(json.loads(request.content)['messages'][-1]['content'])
        title=json.loads(prompt['state']['passages']['p0'])['title']
        sequence.append(title)
        if title not in seen:
            seen.add(title)
            # Alternate bad/good originals so the route circuit remains closed.
            if len(seen)%2:return malformed(request,'schema')
        return keyed_reply(request)
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        settings=prepare(store,Vault(key),owner,payload,count=8)
        # Isolate the count cap from the separate cost and share caps.
        from unittest.mock import patch
        with patch.object(attempts,'MAX_RECOVERY_USD',1),patch.object(attempts,'RECOVERY_BUDGET_SHARE',1):
            status,run,progress,_=perform(store,Vault(key),owner,client)
        assert status=='partial' and progress['recovery_attempts']==3 and progress['recovered']==3
        assert progress['failed']==1 and len(sequence)==11
        assert len(set(sequence[:8]))==8


def test_persistent_failures_exhaust_three_attempts_and_refresh_backlog_on_cached_reads(platform,payload,monkeypatch):
    db,key,owner,other=platform
    calls=[]
    def provider(request):calls.append(request);return malformed(request,'schema')
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(provider)) as client:
        prepare(store,Vault(key),owner,payload,count=1)
        status,run,progress,results=perform(store,Vault(key),owner,client)
        assert len(calls)==2 and progress['failed']==1 and progress['recovery_attempts']==1
        baseline=Baselines()
        assert inbox(store,owner,baselines=baseline,full=False)[0]['retry_state']['label']=='Cooling down'
        future=time.time()+attempts.OUTPUT_COOLDOWN_SECONDS+1
        monkeypatch.setattr(attempts.time,'time',lambda:future)
        assert inbox(store,owner,baselines=baseline,full=False)[0]['retry_state']['label']=='Awaiting retry'
        from datetime import UTC,datetime,timedelta
        with store.transaction():store.db.execute('UPDATE ai_attempts SET created_at=?',((datetime.now(UTC)-timedelta(hours=2)).isoformat(),))
        perform(store,Vault(key),owner,client)
        assert len(calls)==3 and inbox(store,owner,baselines=baseline,full=False)[0]['retry_state']['label']=='Needs attention'
        perform(store,Vault(key),owner,client)
        assert len(calls)==3
    with TestClient(create_app(db,key)) as web:
        sign_in(web)
        page=web.get('/overview')
        assert page.context['assessment_backlog']['Needs attention']==1
        assert 'Assessment backlog' in page.text
        detail=web.get('/runs/'+run['id'])
        assert 'Completed with assessment issues' in detail.text
        assert 'Recovery of ledger' in detail.text and 'Output limit: 6000' in detail.text
        assert web.get('/runs/'+run['id']+'/export').json()['provider_diagnostics'][1]['diagnostic']['recovery_of']


@pytest.mark.parametrize('suffix,kind',[('\n{"candidate":"private"}','json_value'),('private CV text','text')])
def test_trailing_diagnostics_keep_counts_without_accepting_or_exposing_content(suffix,kind):
    with pytest.raises(ObjectJSONError) as error:object_json('{}'+suffix)
    assert error.value.reason=='trailing_data'
    assert error.value.counts=={'parse_offset':2+len(suffix)-len(suffix.lstrip()),'trailing_chars':len(suffix.lstrip()),'trailing_kind':kind}
    assert 'private' not in str(error.value)
    assert metadata({'model':'private CV','provider':'private CV','choices':[{'native_finish_reason':'private CV'}]})['actual_provider']=='other'
    with pytest.raises(ValueError):Diagnostic(scope='text',code='schema',actual_model='private CV')
