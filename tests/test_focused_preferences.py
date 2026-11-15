"""Private section saves, optional education and unchanged paid-stage identities."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform.evaluation import Evaluator, context, evaluation_key, screening_key
from job_radar.platform.models import Assessment, Criterion, Settings
from job_radar.platform.profile import EDUCATION_FIELDS
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import destination
from test_dashboard import platform, sign_in

PAGES = ['/preferences', '/preferences/location', '/preferences/compensation', '/preferences/products', '/weights']


def test_pages_are_private_read_only_and_scoped_to_one_topic(platform):
    db, key, alice, _ = platform
    app = create_app(db, key)
    with Store(db) as store:
        raw = store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?', (alice,)).fetchone()[0]
    with TestClient(app) as client:
        for path in PAGES:
            assert destination(path) == path
            assert client.get(path, follow_redirects=False).status_code == 303
        sign_in(client)
        for path, title, fields in zip(PAGES, ['Your profile', 'Location preferences', 'Compensation', 'Product preferences', 'Ranking weights'],
                [{'background', 'target_roles', 'education'}, {'country', 'work_preferences'}, {'currency', 'salary_min'}, {'product_interests'}, {'weight_technical_fit', 'minimum_coverage'}]):
            page = client.get(path)
            assert page.status_code == 200 and '<h1>'+title+'.</h1>' in page.text
            assert 'Cache-Control' in page.headers and page.headers['cache-control'] == 'no-store'
            for field in fields:
                assert 'name="'+field+'"' in page.text
            for field in {'background', 'work_preferences', 'salary_min', 'product_interests', 'weight_technical_fit'} - fields:
                assert 'name="'+field+'"' not in page.text
            assert 'Discovery searches →' not in page.text and 'Evaluation criteria →' not in page.text
            assert 'Remote, hybrid or office' not in page.text
        assert '/preferences#weights' not in client.get('/criteria').text
        assert client.get('/preferences/unknown').status_code == 404
        assert client.post('/preferences/unknown', data={}).status_code == 404
        with Store(db) as store:
            assert store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?', (alice,)).fetchone()[0] == raw
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


@pytest.mark.parametrize('path,data,changed', [
    ('/preferences', {'profile_version':'2', 'background':'Built resilient services.', 'target_roles':'Platform ownership', 'education':'MSc Computer Science', 'education_focus':'Distributed systems', 'education_interests':'Programming languages', 'education_institutions':'Example university'}, {'profile_version', 'background', 'target_roles', *EDUCATION_FIELDS, 'criteria'}),
    ('/preferences/location', {'country':'IE', 'work_preferences':'Dublin; no relocation.'}, {'country', 'work_preferences'}),
    ('/preferences/compensation', {'currency':'USD', 'salary_min':'150000'}, {'currency', 'salary_min'}),
    ('/preferences/products', {'product_interests':'Infrastructure and energy'}, {'product_interests'}),
    ('/weights', {'weight_technical_fit':'3.5', 'minimum_coverage':'.75'}, {'criteria', 'minimum_coverage'}),
])
def test_section_save_merges_latest_settings_and_ignores_other_sections(platform, path, data, changed):
    db, key, alice, bob = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        client.get(path)  # Open before a separate criterion/configuration change.
        with Store(db) as store:
            settings = store.settings(alice)
            settings.criteria.append(Criterion(id='private_oncall', name='My on-call', kind='rating', instructions='Rate explicit on-call expectations.', weight=7))
            settings.minimum_coverage = .65
            store.save_settings(alice, settings)
            before = settings.model_dump()
            other = store.settings(bob).model_dump_json()
            run = store.enqueue(alice, 'evaluate')
            frozen = store.db.execute('SELECT settings_json FROM app_runs WHERE id=?', (run,)).fetchone()[0]
            store.save_secret(alice, 'openrouter', 'synthetic-only', Vault(key))
            ciphertext = store.db.execute('SELECT ciphertext FROM user_secrets WHERE user_id=?', (alice,)).fetchone()[0]
        injection = {'user_id':bob, 'run_budget':'99', 'screening':'llm', 'minimum_coverage':'.01',
                     'weight_private_oncall':'99', 'weight_location':'99', 'salary_min':'-1', 'education':'discard me'}
        # Only authorized fields from the current section can take effect.
        injection = {k:v for k,v in injection.items() if k not in data and k not in ({'minimum_coverage', 'weight_private_oncall'} if path=='/weights' else set()) and k not in ({'salary_min'} if path.endswith('compensation') else set())}
        assert client.post(path, data={'csrf':'invalid', **data}).status_code == 403
        assert client.post(path, data={'csrf':csrf, **data}, headers={'Origin':'https://elsewhere.test'}).status_code == 403
        response = client.post(path, data={'csrf':csrf, **injection, **data})
        assert response.status_code == 200 and response.url.path == path and 'Changes saved.' in response.text
        with Store(db) as store:
            actual = store.settings(alice).model_dump()
            for field, value in data.items():
                if field.startswith('weight_'):
                    assert next(c['weight'] for c in actual['criteria'] if c['id']==field.removeprefix('weight_')) == float(value)
                else:
                    assert actual[field] == type(actual[field])(value)
            assert {k:v for k,v in actual.items() if k not in changed} == {k:v for k,v in before.items() if k not in changed}
            assert actual['criteria'][-1] == before['criteria'][-1]
            assert store.settings(bob).model_dump_json() == other
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?', (run,)).fetchone()[0] == frozen
            assert store.db.execute('SELECT ciphertext FROM user_secrets WHERE user_id=?', (alice,)).fetchone()[0] == ciphertext
            assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0] == 1
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()


@pytest.mark.parametrize('path,data,retained', [
    ('/preferences/location', {'country':'NOT A COUNTRY', 'work_preferences':'Private commute context'}, 'Private commute context'),
    ('/preferences/location', {'country':'DE', 'work_preferences':'x'*2001}, 'x'*100),
    ('/preferences/compensation', {'currency':'USD', 'salary_min':'-1'}, 'value="USD"'),
    ('/preferences/products', {'product_interests':'<script>private</script>'+'x'*3001}, '&lt;script&gt;private&lt;/script&gt;'),
    ('/weights', {'weight_technical_fit':'101', 'minimum_coverage':'.75'}, 'value="101"'),
    ('/weights', {'minimum_coverage':'2'}, 'value="2"'),
])
def test_invalid_section_preserves_safe_draft_and_rolls_back(platform, path, data, retained):
    db, key, alice, _ = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        with Store(db) as store: before = store.settings(alice).model_dump_json()
        response = client.post(path, data={'csrf':csrf, **data})
        assert response.status_code == 400 and retained in response.text
        with Store(db) as store: assert store.settings(alice).model_dump_json() == before


@pytest.mark.parametrize('field,limit', [('education',2000), ('education_institutions',1000), ('education_focus',1000), ('education_interests',1000)])
def test_optional_education_is_bounded_private_and_can_be_cleared(platform, field, limit):
    db, key, alice, bob = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        data = {'csrf':csrf, 'profile_version':'2', 'background':'Backend engineering experience', 'target_roles':'Build platforms', field:'x'*(limit+1)}
        assert client.post('/preferences', data=data).status_code == 400
        assert client.post('/preferences', data=data|{field:'<script>private education</script>'}).status_code == 200
        assert '&lt;script&gt;private education&lt;/script&gt;' in client.get('/preferences').text
        with Store(db) as store:
            assert getattr(store.settings(alice), field) == '<script>private education</script>'
            assert getattr(store.settings(bob), field) == ''
        assert client.post('/preferences', data=data|{field:''}).status_code == 200
        with Store(db) as store: assert getattr(store.settings(alice), field) == ''


def test_blank_education_preserves_keys_and_populated_fields_reach_both_ai_stages(platform):
    db, key, alice, _ = platform
    settings = Settings()
    # A historically saved criteria list gets no silent new requirement.
    old = settings.model_dump(exclude=set(EDUCATION_FIELDS))
    old['criteria'] = [c for c in old['criteria'] if c['id'] != 'education_fit']
    settings = Settings.model_validate(old)
    with Store(db) as store:
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        baseline = (screening_key(job,settings,[]), evaluation_key(job,settings,[]))
        assert not any(field in settings.evaluation_config() for field in EDUCATION_FIELDS)
        assert 'education_fit' not in {c.id for c in settings.criteria}
        for field in EDUCATION_FIELDS:
            changed = settings.model_copy(update={field:'Personal education context'})
            assert screening_key(job,changed,[]) != baseline[0]
            assert evaluation_key(job,changed,[]) != baseline[1]
        assert (screening_key(job,Settings.model_validate_json(json.dumps(old)),[]),evaluation_key(job,Settings.model_validate_json(json.dumps(old)),[])) == baseline
        for field in EDUCATION_FIELDS: setattr(settings,field,'Candidate '+field)
        criterion = next(c for c in Settings().criteria if c.id=='education_fit')
        assert not criterion.enabled and criterion.kind=='requirement'
        criterion.enabled=True;settings.criteria.append(criterion)
        captured = {}
        def request(stage,payload):
            captured[stage]=payload
            if stage=='jev':
                return {'answers':{cid: {'score':1, 'confidence':.7} if question['type']=='score' else {'choice':'p1' if cid.endswith('__evidence') else 'unknown','confidence':.7} for cid,question in payload['questions'].items()}}
            return {'choices':[{'finish_reason':'stop','message':{'content':Assessment().model_dump_json()}}]}
        run=store.enqueue(alice,'evaluate')
        with httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail('No external requests'))) as client:
            evaluator=Evaluator(store,Vault(key),alice,run,settings,client)
            evaluator.request=request
            evaluator.jev(context(job,settings,[])); evaluator.text(context(job,settings,[]))
        text=json.loads(captured['text']['messages'][0]['content'])
        for state in [captured['jev']['state'], text['state']]:
            for field in EDUCATION_FIELDS: assert state['candidate'][field]==getattr(settings,field)
            assert 'not formal credentials' in state['instructions']
        assert 'equivalent professional experience' in captured['jev']['questions']['education_fit']['instructions']
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_location_notes_apply_without_requiring_a_legacy_profile_conversion(platform):
    from job_radar.platform.evaluation import rule_assessment
    db, key, alice, _ = platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        with Store(db) as store:
            original=store.settings(alice)
            job=dict(store.db.execute('SELECT * FROM jobs').fetchone())
            before=screening_key(job,original,[])
        assert original.profile_version==1
        assert client.post('/preferences/location',data={'csrf':csrf,'work_preferences':'Berlin only; no relocation.'}).status_code==200
        with Store(db) as store:
            settings=store.settings(alice)
            assert settings.profile_version==1 and settings.background==original.background
            assert screening_key(job,settings,[])!=before
            assert context(job,settings,[])['candidate']['work_preferences']=='Berlin only; no relocation.'
            assert next(f.value for f in rule_assessment(job,settings).findings if f.criterion_id=='location')=='unknown'
        assert client.post('/preferences/location',data={'csrf':csrf,'work_preferences':''}).status_code==200
        with Store(db) as store: assert screening_key(job,store.settings(alice),[])==before


def test_education_default_can_be_enabled_privately_without_rewriting_existing_criteria(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        settings=store.settings(alice)
        settings.criteria=[c for c in settings.criteria if c.id!='education_fit']
        store.save_settings(alice,settings)
        original=store.settings(alice).model_dump_json()
        other=store.settings(bob).model_dump_json()
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert 'Enable Education requirements' in client.get('/criteria').text
        with Store(db) as store: assert store.settings(alice).model_dump_json()==original
        assert client.post('/criteria/education_fit/toggle',data={'csrf':csrf,'enabled':'on'}).status_code==200
        with Store(db) as store:
            enabled=store.settings(alice)
            assert next(c for c in enabled.criteria if c.id=='education_fit').enabled
            assert [c.model_dump() for c in enabled.criteria[:-1]]==json.loads(original)['criteria']
            assert store.settings(bob).model_dump_json()==other
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
