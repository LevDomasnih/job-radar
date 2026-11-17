"""Known-only Match, exact stock upgrades and isolated optional requirements."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from job_radar.platform.evaluation import (Evaluator, context, evaluation_key, screening_key,
    screening_config, key_builder, validated, EVALUATOR_VERSION, SCREENING_VERSION)
from job_radar.platform.models import Assessment, Criterion, Finding, Settings, fingerprint, score
from job_radar.platform.store import Store
from job_radar.platform.security import Vault
from job_radar.filtering.classifier import VERSION
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def rating(cid, weight):
    return Criterion(id=cid, name=cid, kind='rating', weight=weight, instructions='Compare explicitly supplied evidence.')


@pytest.mark.parametrize('unknown',[None, 'unknown', '', True, -1, 11, float('nan'), float('inf')])
def test_unknown_rating_never_changes_known_score_or_blocks_match(unknown):
    settings=Settings(criteria=[rating('known',4), rating('missing',96)],minimum_coverage=1)
    result={'findings':[{'criterion_id':'known','value':8}, {'criterion_id':'missing','value':unknown}]}
    rank=score(result,settings)
    assert rank['match']==8 and rank['status']=='match' and rank['coverage']==.04
    assert [c['id'] for c in rank['components']]==['known']
    settings.matching_policy=1
    assert score(result,settings)['match'] is None


def test_zero_is_real_evidence_zero_weights_are_dormant_and_requirements_still_review():
    settings=Settings(criteria=[rating('known',4),rating('missing',2),rating('disabled',0)],equity_expected=True,equity_weight=0)
    result={'findings':[{'criterion_id':'known','value':0},{'criterion_id':'disabled','value':10}]}
    rank=score(result,settings)
    assert rank['match']==0 and rank['status']=='match' and len(rank['components'])==1
    assert score({'findings':[]},settings)['match'] is None
    settings.criteria.append(Criterion(id='requirement',name='Must have',kind='requirement',instructions='Check a stated mandatory requirement.'))
    rank=score(result,settings)
    assert rank['match']==0 and rank['status']=='review' and rank['unknown']==['Must have']
    assert score(result,settings,{'missing':10})['match']==3.3


def test_new_defaults_and_known_only_formula():
    settings=Settings(product_interests='Tools',equity_expected=True)
    criteria={c.id:c for c in settings.criteria}
    assert {c.id:c.weight for c in settings.criteria if c.kind=='rating'}=={'technical_fit':4,'compensation_fit':2,'product_interest':1}
    assert criteria['compensation_fit'].name=='Salary target fit'
    assert not criteria['education_fit'].enabled and criteria['language_fit'].enabled
    assert criteria['specialization'].name=='Type of work' and 'frontend' in criteria['specialization'].options
    assert 'healthcare' in criteria['product_category'].options
    values={'findings':[{'criterion_id':'technical_fit','value':8},{'criterion_id':'compensation_fit','value':10},{'criterion_id':'product_interest','value':2}]}
    assert score(values,settings)['match']==7.7  # (4*8+2*10+1*2)/7; equity unknown.
    assert [c['id'] for c in score(values,settings)['components']]==['technical_fit','product_interest','compensation_fit']


def test_legacy_json_policy_keys_and_coverage_are_preserved(row):
    raw={'criteria':json.loads(Path('tests/fixtures/ranking-v1-criteria.json').read_text()), 'minimum_coverage':1}
    original=json.dumps(raw)
    old=Settings.model_validate_json(original)
    assert old.matching_policy==1 and original==json.dumps(raw)
    assert 'requirement_policy' not in old.evaluation_config()
    assert evaluation_key(row,old,[])==fingerprint({'version':EVALUATOR_VERSION,'rules':VERSION,'content':row['content_hash'],'settings':old.evaluation_config(),'sources':[]})
    assert screening_key(row,old,[])==fingerprint({'stage':'screening','version':SCREENING_VERSION,'rules':VERSION,'content':row['content_hash'],'settings':screening_config(old),'sources':[]})
    assert score({'findings':[{'criterion_id':'technical_fit','value':8}]},old)['match'] is None
    current=Settings()
    final=evaluation_key(row,current,[]);screen=screening_key(row,current,[])
    current.criteria[2].weight=10;current.minimum_coverage=1;current.equity_weight=4;current.equity_expected=True
    assert evaluation_key(row,current,[])==final and screening_key(row,current,[])==screen
    for settings in (old,current):
        assert key_builder(settings)(row,[])==evaluation_key(row,settings,[])
        assert key_builder(settings,screening=True)(row,[])==screening_key(row,settings,[])


def test_migration_preserves_customizations_and_every_other_table_and_frozen_snapshot(platform):
    db,key,alice,bob=platform
    old=json.loads(Path('tests/fixtures/ranking-v1-criteria.json').read_text())
    with Store(db) as store:
        current=store.settings(alice).model_dump();current.pop('matching_policy')
        current['criteria']=old
        current['criteria'][0]['enabled']=False
        current['criteria'][2]['weight']=9  # Explicit custom weight retained.
        current['criteria'][4]['enabled']=False
        current['criteria'][5]['instructions']='My own specialization categories, preserved.'
        current['criteria'][8]['enabled']=True
        raw=json.dumps(current)
        other=store.settings(bob).model_dump();other.pop('matching_policy')
        other['criteria']=json.loads(json.dumps(old))
        other['criteria'][2]['weight']=1
        other['criteria'][4]['name']='My salary check'
        other['criteria'].append(dict(id='language_fit',name='Private language rubric',kind='requirement',instructions='My private language requirements.',enabled=False,weight=7))
        store.save_secret(alice,'openrouter','synthetic-preserved',Vault(key))
        with store.db:
            store.db.execute('UPDATE user_settings SET settings_json=?,updated_at=? WHERE user_id=?',(raw,'unchanged',alice))
            store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(json.dumps(other),bob))
            for rid,status in [('finished','complete'),('pending','queued')]:
                store.db.execute("INSERT INTO app_runs(id,user_id,mode,status,settings_json,created_at) VALUES (?,?,'evaluate',?,?,'original')",(rid,alice,status,raw))
            store.db.execute("INSERT INTO run_results VALUES ('finished',1,?)",(json.dumps({'ranking':{'match':7.3},'assessment':{'findings':[]}}),))
            store.db.execute("DELETE FROM schema_migrations WHERE version='032_known_evidence_ranking.sql'")
        tables=[r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        before={t:[tuple(r) for r in store.db.execute('SELECT * FROM '+t)] for t in tables}
        key_bytes=Path(key).read_bytes()
    for _ in range(2):
        with Store(db) as store:
            after=store.settings(alice);by_id={c.id:c for c in after.criteria}
            assert after.matching_policy==2 and by_id['technical_fit'].weight==9
            assert by_id['compensation_fit'].weight==2 and by_id['compensation_fit'].name=='Salary target fit' and not by_id['compensation_fit'].enabled
            assert not by_id['location'].enabled and by_id['education_fit'].enabled
            assert by_id['specialization'].instructions=='My own specialization categories, preserved.'
            assert by_id['language_fit'].enabled
            theirs={c.id:c for c in store.settings(bob).criteria}
            assert theirs['technical_fit'].weight==4
            assert theirs['compensation_fit'].name=='My salary check' and theirs['compensation_fit'].weight==1
            assert theirs['language_fit'].name=='Private language rubric' and not theirs['language_fit'].enabled
            original=json.loads(raw);actual=json.loads(store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?',(alice,)).fetchone()[0])
            assert {k:v for k,v in actual.items() if k not in {'criteria','matching_policy'}}=={k:v for k,v in original.items() if k!='criteria'}
            for t,rows in before.items():
                now=[tuple(r) for r in store.db.execute('SELECT * FROM '+t)]
                if t=='schema_migrations':assert len(now)==len(rows)+1
                elif t=='user_settings':assert [(r[0],r[2:]) for r in now]==[(r[0],r[2:]) for r in rows]
                else:assert now==rows,t
            assert Path(key).read_bytes()==key_bytes
            assert store.secret(alice,'openrouter',Vault(key))=='synthetic-preserved'
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()
            frozen=Settings.model_validate_json(store.db.execute("SELECT settings_json FROM app_runs WHERE id='pending'").fetchone()[0])
            assert frozen.matching_policy==1 and frozen.criteria[2].weight==9


@pytest.mark.parametrize('cid',['education_fit','language_fit'])
def test_optional_checks_have_neutral_absence_but_unknown_stated_qualifications(row,cid):
    settings=Settings(auto_reject=True)
    criterion=next(c for c in settings.criteria if c.id==cid);criterion.enabled=True
    settings.criteria=[rating('known',4),criterion]
    passages=context(row,settings,[])['passages']
    def finding(value,refs=['p1']):
        return validated(Assessment(findings=[Finding(criterion_id=cid,value=value,confidence=.99,evidence=refs),Finding(criterion_id='known',value=8,confidence=.9,evidence=['p1'])]),settings,passages)
    neutral=finding('not_applicable');rank=score(neutral.model_dump(),settings)
    assert rank['status']=='match' and rank['match']==8 and not rank['unknown']
    assert score(finding('unknown').model_dump(),settings)['status']=='review'
    assert score(finding('not_applicable',['p0']).model_dump(),settings)['status']=='review'
    if cid=='language_fit':
        rank=score(finding('unmet').model_dump(),settings)
        assert rank['status']=='review' and not rank['unmet']
    settings.matching_policy=1
    assert score(finding('not_applicable').model_dump(),settings)['status']=='review'
    settings.matching_policy=2;criterion.instructions='My own must-have rubric, never neutral.'
    assert score(finding('not_applicable').model_dump(),settings)['status']=='review'


@pytest.mark.parametrize('stage',['jev','text'])
def test_both_provider_contracts_support_optional_checks_without_live_calls(platform,row,stage):
    db,key,alice,_=platform
    settings=Settings();settings.criteria=[c for c in settings.criteria if c.id=='language_fit']
    captured={}
    with Store(db) as store:
        evaluator=Evaluator(store,Vault(key),alice,'mock-only',settings)
        def request(kind,payload):
            captured.update(payload)
            if kind=='jev':return {'answers':{'language_fit':{'choice':'not_applicable','confidence':.9},'language_fit__evidence':{'choice':'p1','confidence':.9}}}
            return {'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'findings':[{'criterion_id':'language_fit','value':'not_applicable','confidence':.9,'evidence':['p1']} ]})}}]}
        evaluator.request=request
        state=context(row,settings,[])
        try:result=getattr(evaluator,stage)(state)
        finally:evaluator.close()
        assert result.findings[0].value=='not_applicable'
        assert 'only to an enabled Language requirements' in state['instructions']
        assert 'mark the enabled Hiring eligibility (location) requirement unknown' not in state['instructions']
        if stage=='jev':assert 'not_applicable' in captured['questions']['language_fit']['criteria']
        else:assert 'not_applicable is also allowed' in captured['messages'][0]['content']
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_weights_page_has_no_coverage_gate_and_ignores_stale_threshold_posts(platform):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get('/weights')
        assert 'name="minimum_coverage"' not in page.text and 'Unknown details are excluded' in page.text
        with Store(db) as store:
            before=store.settings(alice);other=store.settings(bob).model_dump_json()
        assert web.post('/weights',data={'csrf':csrf,'weight_technical_fit':'5','minimum_coverage':'1','user_id':bob}).status_code==200
        with Store(db) as store:
            current=store.settings(alice)
            assert current.minimum_coverage==before.minimum_coverage
            assert next(c for c in current.criteria if c.id=='technical_fit').weight==5
            assert store.settings(bob).model_dump_json()==other
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_migration_does_not_restore_removed_defaults_or_overflow_criterion_limit(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        for user,count in [(alice,1),(bob,30)]:
            values=store.settings(user).model_dump()
            values['criteria']=[rating('custom_'+str(i),i).model_dump() for i in range(count)]
            with store.db:store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(json.dumps(values),user))
        with store.db:store.db.execute("DELETE FROM schema_migrations WHERE version='032_known_evidence_ranking.sql'")
    with Store(db) as store:
        assert [c.id for c in store.settings(alice).criteria]==['custom_0','language_fit']
        assert len(store.settings(bob).criteria)==30
        assert all(c.id.startswith('custom_') for c in store.settings(bob).criteria)


def test_evaluator_truncation_cannot_establish_absence_of_a_requirement(row):
    settings=Settings();settings.criteria=[c for c in settings.criteria if c.id=='language_fit']
    passages=context(row|{'description':'A'*50000},settings,[])['passages']
    result=validated(Assessment(findings=[Finding(criterion_id='language_fit',value='not_applicable',confidence=.99,evidence=['p1'])]),settings,passages)
    assert result.findings[0].value=='unknown'
