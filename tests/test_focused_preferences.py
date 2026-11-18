"""Section edits merge live owner settings without starting work."""
import pytest
from fastapi.testclient import TestClient
from job_radar.platform.models import Criterion
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


@pytest.mark.parametrize('route,field,value', [
    ('target-role','target_roles','Infrastructure ownership'),
    ('experience','background','Distributed systems ownership'),
    ('skills','additional_skills','Rust and Python'),
    ('education','education','Additional systems training'),
    ('filtering','filtering_notes','Ask about on-call'),
    ('products','product_interests','Developer tools'),
    ('compensation','salary_min','120000'),
    ('search','queue_max_age_days','90'),
    ('search','queue_fresh_days','7'),
])
def test_section_edit_merges_live_settings_and_preserves_queued_snapshot(platform,route,field,value):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.get('/preferences/'+route).status_code==200
        with Store(db) as store:
            settings=store.settings(alice)
            settings.criteria.append(Criterion(id='private_rule',name='Private rule',kind='rating',instructions='Check on-call.'))
            store.save_settings(alice,settings)
            before=settings.model_dump()
            other=store.settings(bob).model_dump_json()
            run=store.enqueue(alice,'evaluate')
            frozen=store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run,)).fetchone()[0]
        data={'csrf':csrf,field:value,'user_id':bob,'run_budget':'99','cv_context':'injected'}
        assert client.post('/preferences/'+route,data=data,headers={'Origin':'https://elsewhere.test'}).status_code==403
        response=client.post('/preferences/'+route,data=data)
        assert response.status_code==200
        with Store(db) as store:
            actual=store.settings(alice).model_dump()
            assert actual[field]==type(before[field])(value)
            assert {k:v for k,v in actual.items() if k!=field}=={k:v for k,v in before.items() if k!=field}
            assert store.settings(bob).model_dump_json()==other
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run,)).fetchone()[0]==frozen
            assert store.db.execute('SELECT COUNT(*) FROM app_runs').fetchone()[0]==1
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_invalid_education_preserves_draft_and_settings(platform):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        with Store(db) as store: before=store.settings(alice).model_dump_json()
        response=client.post('/preferences/education',data={'csrf':csrf,'education':'x'*6001})
        assert response.status_code==400 and 'x'*100 in response.text
        with Store(db) as store: assert store.settings(alice).model_dump_json()==before


@pytest.mark.parametrize('age,fresh', [('0', '7'), ('366', '7'), ('60', '0'), ('60', '366'), ('7', '14')])
def test_invalid_posting_age_preserves_draft_and_saved_settings(platform, age, fresh):
    db, key, alice, _ = platform
    with Store(db) as store: before = store.settings(alice).model_dump_json()
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        response = client.post('/preferences/search', data={'csrf': csrf,
            'queue_max_age_days': age, 'queue_fresh_days': fresh, 'search_notes': 'Keep this draft'})
        assert response.status_code == 400
        assert f'name="queue_max_age_days" min="1" max="365" required value="{age}"' in response.text
        assert f'name="queue_fresh_days" min="1" max="365" required value="{fresh}"' in response.text
        assert 'Keep this draft' in response.text
    with Store(db) as store:
        assert store.settings(alice).model_dump_json() == before
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_posting_age_has_one_editor_and_queue_saves_cannot_overwrite_it(platform):
    from job_radar.web.navigation import destination
    db, key, alice, bob = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        target = '/preferences/search#posting-age'
        assert destination(target) == target
        assert f'href="{target}"' in client.get('/searches/from-profile').text
        page = client.get('/preferences/search').text
        assert 'name="queue_max_age_days"' in page and 'name="queue_fresh_days"' in page
        queue = client.get('/connections?section=queue').text
        assert f'href="{target}"' in queue
        assert 'name="queue_max_age_days"' not in queue and 'name="queue_fresh_days"' not in queue
        assert client.post('/preferences/search', data={'csrf': csrf, 'queue_max_age_days': '90', 'queue_fresh_days': '7'}).status_code == 200
        assert client.post('/connections/queue', data={'csrf': csrf, 'queue_max_age_days': '30',
            'queue_fresh_days': '1', 'queue_backlog_percent': '40'}).status_code == 200
    with Store(db) as store:
        current = store.settings(alice)
        assert (current.queue_max_age_days, current.queue_fresh_days, current.queue_backlog_percent) == (90, 7, 40)
        assert (store.settings(bob).queue_max_age_days, store.settings(bob).queue_fresh_days) == (60, 14)
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
