"""Ranking uses advertised fit; employer promises and personal company opinions cannot score."""
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import companies
from job_radar.platform.evaluation import Evaluator, context, evaluation_key, screening_key, validated
from job_radar.platform.models import Assessment, Criterion, Finding, RETIRED_CRITERION_IDS, Settings, score
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def legacy_criteria():
    return [dict(id=cid,name='Historical '+cid,kind='rating',weight=17,instructions='An old company or career prediction.') for cid in sorted(RETIRED_CRITERION_IDS)]


def test_default_and_old_settings_cannot_restore_retired_ratings_or_change_custom_rubrics():
    current=Settings().model_dump()
    custom=dict(id='on_call',name='On-call fit',kind='rating',weight=3.25,instructions='Compare the advertised on-call requirements.')
    original=current | {'criteria':current['criteria'][:2]+legacy_criteria()+[custom]+current['criteria'][2:]}
    settings=Settings.model_validate(original)
    assert not RETIRED_CRITERION_IDS.intersection(c.id for c in settings.criteria)
    assert [c.id for c in settings.criteria]==[c['id'] for c in current['criteria'][:2]+[custom]+current['criteria'][2:]]
    assert next(c for c in settings.criteria if c.id=='on_call').weight==3.25
    assert any(c['id']=='career_growth' for c in original['criteria'])  # Reader never mutates a historical snapshot.
    assert {c.id for c in settings.criteria if c.kind=='rating'}=={'technical_fit','compensation_fit','product_interest','on_call'}


@pytest.mark.parametrize('kind',['rating','requirement','label'])
def test_old_values_and_manual_overrides_cannot_influence_score_even_after_in_memory_edits(kind):
    settings=Settings(criteria=[Criterion(id='technical_fit',name='Technical fit',kind='rating',instructions='Compare advertised responsibilities.')])
    settings.criteria += [Criterion(**(c | {'kind':kind,'options':['good','bad'] if kind=='label' else []})) for c in legacy_criteria()]
    findings=[Finding(criterion_id='technical_fit',value=7)]
    findings += [Finding(criterion_id=cid,value='unmet' if kind=='requirement' else 0) for cid in RETIRED_CRITERION_IDS]
    result=score(Assessment(findings=findings).model_dump(),settings,{cid:10 for cid in RETIRED_CRITERION_IDS})
    assert result['match']==7 and result['coverage']==1 and result['status']=='match'
    assert [c['id'] for c in result['components']]==['technical_fit']
    assert not RETIRED_CRITERION_IDS.intersection(c['id'] for c in settings.evaluation_config()['criteria'])


def test_migration_only_changes_current_criteria_and_preserves_history_keys_annotations_and_queue(platform):
    db,key,user,*_=platform
    with Store(db) as store:
        vault=Vault(key);store.save_secret(user,'openrouter','synthetic-preserved-token',vault)
        original=store.settings(user).model_dump()
        original['criteria'][0]['weight']=3.25
        original['criteria']+=legacy_criteria()
        raw=json.dumps(original)
        companies.save_marks(store,user,1,companies.CompanyMarks(labels=['ask-about-team'],notes='Verify ownership in the interview.',ratings={'company_engineering':8}))
        with store.db:
            store.db.execute("DELETE FROM schema_migrations WHERE version='021_posting_based_ranking.sql'")
            store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(raw,user))
            store.db.execute("INSERT INTO user_jobs VALUES (?,1,'applied','Keep this','[\"important\"]','{\"career_growth\":10}',NULL,'original')",(user,))
            for rid,status in [('historical','complete'),('waiting','queued')]:
                store.db.execute('INSERT INTO app_runs(id,user_id,mode,status,settings_json,created_at) VALUES (?,?,\'evaluate\',?,?,\'original\')',(rid,user,status,raw))
            store.db.execute('INSERT INTO run_results VALUES (\'historical\',1,?)',(json.dumps({'assessment':legacy_criteria(),'match':9}),))
        tables=[r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        before={t:[tuple(r) for r in store.db.execute('SELECT * FROM '+t)] for t in tables}
        key_bytes=Path(key).read_bytes()
    for _ in range(2):
        with Store(db) as store:
            for t,rows in before.items():
                actual=[tuple(r) for r in store.db.execute('SELECT * FROM '+t)]
                if t=='schema_migrations':assert len(actual)==len(rows)+1
                elif t=='user_settings':
                    for old,new in zip(rows,actual):
                        assert old[0]==new[0] and old[2:]==new[2:]
                        expected=json.loads(old[1]);expected['criteria']=[c for c in expected['criteria'] if c['id'] not in RETIRED_CRITERION_IDS]
                        assert json.loads(new[1])==expected
                else:assert actual==rows,t
            assert Path(key).read_bytes()==key_bytes
            assert store.secret(user,'openrouter',Vault(key))=='synthetic-preserved-token'
            assert store.db.execute("SELECT status,settings_json FROM app_runs WHERE id='waiting'").fetchone()[:]==('queued',raw)
            assert not RETIRED_CRITERION_IDS.intersection(c.id for c in Settings.model_validate_json(raw).criteria)
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()


def test_marketing_promises_never_produce_growth_or_company_scores_or_prove_technical_scope(row):
    settings=Settings()
    job=row | {'description':'We promise incredible career growth, continuous learning, a supportive team and fast promotion.'}
    passages=context(job,settings,[])['passages']
    assessment=Assessment(findings=[Finding(criterion_id=cid,value=10,confidence=.99,evidence=['p1']) for cid in RETIRED_CRITERION_IDS]+[Finding(criterion_id='technical_fit',value=10,confidence=.99,evidence=['p0'])])
    result=validated(assessment,settings,passages)
    assert not RETIRED_CRITERION_IDS.intersection(f.criterion_id for f in result.findings)
    assert next(f for f in result.findings if f.criterion_id=='technical_fit').value is None
    instructions=context(job,settings,[])['instructions']
    assert 'potentially misleading' in instructions and 'not that it is true' in instructions
    assert 'Do not reward promises' in instructions and 'interview questions' in instructions


def test_both_ai_stages_exclude_retired_questions_and_share_source_claim_policy(platform):
    db,key,user,*_=platform
    with Store(db) as store:
        settings=store.settings(user);settings.salary_min=0
        settings.criteria += [Criterion(**c) for c in legacy_criteria()]
        run=store.enqueue(user,'evaluate')
        row=dict(store.db.execute('SELECT * FROM jobs').fetchone())
        state=context(row,settings,[])
        captured=[]
        def request(stage,payload):
            captured.append((stage,payload))
            if stage=='jev':
                answers={}
                for cid,q in payload['questions'].items():
                    if q['type']=='score':answers[cid]={'score':1.4,'confidence':.8}
                    else:answers[cid]={'choice':'p1' if cid.endswith('__evidence') else 'unknown','confidence':.8}
                return {'answers':answers}
            prompt=json.loads(payload['messages'][0]['content'])
            return {'choices':[{'finish_reason':'stop','message':{'content':Assessment(summary='The posting describes backend services.').model_dump_json()}}]}
        with httpx.Client(transport=httpx.MockTransport(lambda _:pytest.fail('No external provider'))) as client:
            evaluator=Evaluator(store,Vault(key),user,run,settings,client=client)
            evaluator.request=request
            evaluator.jev(state);evaluator.text(state)
        questions=captured[0][1]['questions']
        assert not RETIRED_CRITERION_IDS.intersection(questions)
        prompt=json.loads(captured[1][1]['messages'][0]['content'])
        assert not RETIRED_CRITERION_IDS.intersection(c['id'] for c in prompt['criteria'])
        for question in questions.values():
            if not question['instructions'].startswith('Select'):
                assert 'potentially misleading' in question['instructions']
        assert 'whether the employer tells the truth' in prompt['task']
        assert 'Do not reward promises' in prompt['state']['instructions']
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_live_ui_explains_claims_and_rejects_restoring_retired_ids(platform):
    db,key,*_=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        preferences=client.get('/preferences').text
        criteria=client.get('/criteria').text
        assert 'Company tier combines' not in preferences and 'Career growth means' not in preferences
        for cid in RETIRED_CRITERION_IDS:
            assert 'weight_'+cid not in preferences and '/criteria/'+cid not in criteria
            data={'csrf':csrf,'id':cid,'name':'Retired','kind':'rating','instructions':'Restore an obsolete score','enabled':'on'}
            assert client.post('/criteria/new',data=data).status_code==400
        for path in ['/','/jobs/1']:
            page=client.get(path)
            assert page.status_code==200 and 'unverified posting claims' in page.text
        company=client.get('/companies/1').text
        assert 'Optional private notes' in company and 'excluded from match scores, processing order and AI' in company
        assert 'What the posting says' in client.get('/jobs/1').text
        assert 'Company tier' not in client.get('/jobs/1').text
