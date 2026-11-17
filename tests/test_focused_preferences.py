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
            assert actual[field]==(float(value) if field=='salary_min' else value)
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
