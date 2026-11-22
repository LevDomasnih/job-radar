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
    ('products','product_anti_interests','Gambling and adtech'),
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


def test_profile_fact_cards_save_roundtrip_and_support_no_js_add_remove(platform):
    from job_radar.platform.profile import parse_facts, serialize_facts
    assert parse_facts('') == [{'title': '', 'body': ''}]
    assert parse_facts('Legacy plain text\nwith two lines.') == [{'title': '', 'body': 'Legacy plain text\nwith two lines.'}]
    combined = serialize_facts([
        {'title': 'JVM & Kotlin', 'body': '6 years building low-latency backend services.'},
        {'title': 'Kubernetes', 'body': 'Operated multi-region clusters and Helm charts.'},
    ])
    assert combined == '## JVM & Kotlin\n6 years building low-latency backend services.\n\n## Kubernetes\nOperated multi-region clusters and Helm charts.'
    assert parse_facts(combined) == [
        {'title': 'JVM & Kotlin', 'body': '6 years building low-latency backend services.'},
        {'title': 'Kubernetes', 'body': 'Operated multi-region clusters and Helm charts.'},
    ]

    db, key, alice, _ = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        # No-JS add_fact re-renders with an extra blank card without saving.
        added = client.post('/preferences/skills', data={
            'csrf': csrf, 'action': 'add_fact',
            'fact_title': ['JVM & Kotlin'], 'additional_skills': ['Low-latency services'],
        })
        assert added.status_code == 200 and added.text.count('data-fact-card') == 2
        with Store(db) as store:
            assert store.settings(alice).additional_skills == ''
        # Saving two named cards persists clean ## blocks and renders back as 2 cards.
        saved = client.post('/preferences/skills', data={
            'csrf': csrf,
            'fact_title': ['JVM & Kotlin', 'Kubernetes'],
            'additional_skills': ['Low-latency services', 'Multi-region clusters'],
        })
        assert saved.status_code == 200 and saved.text.count('data-fact-card') == 2
        assert 'value="JVM &amp; Kotlin"' in saved.text and 'value="Kubernetes"' in saved.text
        with Store(db) as store:
            assert store.settings(alice).additional_skills == '## JVM & Kotlin\nLow-latency services\n\n## Kubernetes\nMulti-region clusters'
        # No-JS remove_fact drops the selected card cleanly.
        removed = client.post('/preferences/skills', data={
            'csrf': csrf, 'action': 'remove_fact:0',
            'fact_title': ['JVM & Kotlin', 'Kubernetes'],
            'additional_skills': ['Low-latency services', 'Multi-region clusters'],
        })
        assert removed.status_code == 200 and removed.text.count('data-fact-card') == 1
        assert 'value="Kubernetes"' in removed.text and 'JVM &amp; Kotlin' not in removed.text
