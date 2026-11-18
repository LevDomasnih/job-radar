"""Current destination policy, native drafts and owner/snapshot guards."""
import pytest
from starlette.datastructures import FormData
from fastapi.testclient import TestClient
from job_radar.platform import destination_locations as editor, discovery
from job_radar.platform.models import Settings
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def form(csrf='',**updates):
    return {'csrf':csrf,'location_setup_present':'1','country':'Germany','base_city':'Leipzig',
        'destination_count':'3','dest_0_country':'Germany','dest_0_city':'Leipzig','dest_0_remote':'on',
        'dest_1_country':'Netherlands','dest_1_city':'Amsterdam','dest_1_hybrid':'on','dest_1_onsite':'on',
        'dest_2_country':'Netherlands','dest_2_city':'Rotterdam','dest_2_hybrid':'on',
        'remote_excluded_country':['US','FR']}|updates


def posted(**updates):
    values=[]
    for key,value in form(**updates).items():
        values.extend((key,item) for item in value) if isinstance(value,list) else values.append((key,value))
    return FormData(values)


@pytest.mark.parametrize('changes',[
    {'dest_0_country':'Atlantis'},{'dest_1_country':''},{'dest_1_city':'Amsterdam · Germany'},
    {'dest_0_remote':''},{'destination_count':'0'},{'destination_count':'102'},
    {'destination_count':'-1'},{'dest_2_city':'Amsterdam'},{'base_city':'<script>bad</script>'},
    {'remote_excluded_country':['US','United States']},{'excluded_country_add':'Atlantis'},
])
def test_invalid_destinations_are_bounded_and_unambiguous(changes):
    with pytest.raises(ValueError):editor.from_form(posted(**changes))


def test_collection_compiles_destinations_without_widening_qualified_cities():
    settings=Settings(searches=discovery.preset('backend'), location_setup=editor.from_form(posted()))
    searches=discovery.effective_searches(settings)
    assert len(searches)==3 and searches[0].geography=='anywhere'
    assert searches[0].work_mode==['remote']
    assert searches[1].cities==['Amsterdam','Rotterdam'] and searches[2].cities==['Amsterdam']
    assert all(not search.countries for search in searches)


def test_native_drafts_and_save_are_private_and_leave_queued_settings_frozen(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        run=store.enqueue(alice,'collect')
        before=store.settings(alice).model_dump_json();other=store.settings(bob).model_dump_json()
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        draft=client.post('/preferences/location',data=form(csrf,action='add_destination'))
        assert draft.status_code==200 and 'name="dest_3_country"' in draft.text
        with Store(db) as store:assert store.settings(alice).model_dump_json()==before
        data=form(csrf,user_id=bob,background='INJECTED')
        assert client.post('/preferences/location',data=data|{'csrf':'bad'}).status_code==403
        assert client.post('/preferences/location',data=data).status_code==200
    with Store(db) as store:
        settings=store.settings(alice)
        assert len(settings.location_setup.destinations)==3 and 'INJECTED' not in settings.background
        assert store.settings(bob).model_dump_json()==other
        assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run,)).fetchone()[0]==before
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


@pytest.mark.parametrize('length',[None,'1'])
def test_location_body_bound_counts_actual_bytes_before_parsing(platform,length):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        headers={'Content-Type':'application/x-www-form-urlencoded'}
        if length is not None:headers['Content-Length']=length
        with Store(db) as store:before=store.settings(alice).model_dump_json()
        result=client.post('/preferences/location',headers=headers,content=iter([b'notes=',b'x'*128001]))
        assert result.status_code==413
        with Store(db) as store:assert store.settings(alice).model_dump_json()==before
