"""Shared location policy, real source parameters and owner/snapshot boundaries."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData

from job_radar.platform import discovery, locations, search_preferences, search_presets, search_suggestions
from job_radar.platform.evaluation import context, evaluation_key, screening_key, rule_assessment
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_search_suggestions import enqueue, plan, response, source_factory


def form(csrf='',**updates):
    return {'csrf':csrf,'location_setup_present':'1','country':'Germany',
        'remote_enabled':'on','remote_places':'Worldwide','hybrid_enabled':'on',
        'hybrid_places':'Berlin · Germany; Netherlands','onsite_enabled':'on',
        'onsite_places':'Paris · France','shared_in_person':'on','relocation':'possible',
        'visa_sponsorship':'not_required'}|updates


def setup(**updates):return locations.from_form(FormData(form(**updates)))


def test_modes_are_alternatives_and_mixed_places_are_one_or_group():
    settings=Settings(location_setup=setup(),searches=[discovery.DiscoverySearch(name='Backend',query='backend',geography='country',country='US',work_mode=['onsite'])])
    actual=discovery.effective_searches(settings)
    assert len(actual)==2
    first,second=[discovery.params(s,type('Config',(),{'open_within_days':60})()) for s in actual]
    assert first['work_mode']=='remote' and not {'countries','cities','regions'}&first.keys()
    assert second['work_mode']=='hybrid,onsite' and second['cities']=='Berlin' and second['countries']=='NL'
    assert 'DE' not in second['countries'] # Berlin's qualifier is not all Germany.
    separate=Settings.model_validate(settings.model_dump()|{'location_setup':setup(shared_in_person='')})
    assert len(discovery.effective_searches(separate))==3
    assert discovery.effective_searches(separate)[2].cities==['Paris']
    disabled=Settings.model_validate(settings.model_dump()|{'location_setup':setup(remote_enabled='')})
    assert all('remote' not in s.work_mode for s in discovery.effective_searches(disabled))
    assert settings.searches[0].country=='US' # Compilation never rewrites the base.


@pytest.mark.parametrize('updates',[
    {'country':'NOT A COUNTRY'}, {'remote_enabled':'','hybrid_enabled':'','onsite_enabled':''},
    {'hybrid_places':''}, {'remote_places':'Worldwide; Germany'},
    {'hybrid_places':'Berlin, Germany'}, {'hybrid_places':'x'*10001},
    {'hybrid_places':'Germany; Germany'}, {'hybrid_places':'Berlin · NOT A COUNTRY'},
])
def test_invalid_setup_is_atomic_private_and_keeps_safe_draft(platform,updates):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        with Store(db) as store:before=store.settings(alice).model_dump_json();other=store.settings(bob).model_dump_json()
        result=client.post('/preferences/location',data=form(csrf,**updates))
        assert result.status_code==400
        assert 'name="remote_places"' in result.text
        with Store(db) as store:
            assert store.settings(alice).model_dump_json()==before
            assert store.settings(bob).model_dump_json()==other
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_location_save_changes_next_collection_and_review_not_queued_run_or_roles(platform):
    db,key,alice,bob=platform
    original=Settings(searches=[discovery.DiscoverySearch(name='Backend',query='backend',country='US',work_mode=['onsite'])])
    with Store(db) as store:
        store.save_settings(alice,original)
        ident=store.enqueue(alice,'collect');frozen=store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(ident,)).fetchone()[0]
        other=store.settings(bob).model_dump_json()
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.post('/preferences/location',data=form('wrong')).status_code==403
        assert client.post('/preferences/location',data=form(csrf),headers={'Origin':'https://evil.test'}).status_code==403
        result=client.post('/preferences/location',data=form(csrf,user_id=bob,run_budget='99',search_notes='INJECTED'))
        assert result.status_code==200
        page=client.get('/searches')
        assert 'Location filter' not in page.text and 'Work mode · none selected' not in page.text
        with Store(db) as store:
            current=store.settings(alice)
            assert current.searches==original.searches and current.location_setup.onsite.places==current.location_setup.hybrid.places
            assert current.run_budget==original.run_budget and current.search_notes==original.search_notes
            assert store.settings(bob).model_dump_json()==other
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(ident,)).fetchone()[0]==frozen
            old=Settings.model_validate_json(frozen)
            assert discovery.effective_searches(old)[0].country=='US'
            job=dict(store.db.execute('SELECT * FROM jobs').fetchone())
            assert evaluation_key(job,current,[])!=evaluation_key(job,old,[])
            assert screening_key(job,current,[])!=screening_key(job,old,[])
            state=context(job,current,[])
            assert state['candidate']['work_preferences_structured']['arrangements']['remote']['anywhere']
            assert 'ANY enabled arrangement' in state['instructions'] and 'human review' in state['instructions']
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1


def test_new_location_changes_keep_role_draft_fresh_and_paid_cache_changes_only_for_review(row):
    current=Settings(location_setup=setup(),background='Built distributed systems.',target_roles='Backend ownership')
    changed=current.model_copy(deep=True)
    changed.location_setup=setup(hybrid_places='Hamburg · Germany; France')
    changed.country='NL';changed.work_preferences='Amsterdam base.'
    assert search_suggestions.profile_hash(current)==search_suggestions.profile_hash(changed)
    assert evaluation_key(row,current,[])!=evaluation_key(row,changed,[])
    compiled=search_suggestions.compile_plan(plan(),current)
    assert compiled.version==3 and len(compiled.searches)==2
    assert all(not s.work_mode and s.geography=='anywhere' for s in compiled.searches)
    payload=search_suggestions.payload(current)
    sent=json.loads(payload['messages'][1]['content'])
    assert 'locations' not in sent['collection_preferences'] and 'country' not in sent['profile']
    assert 'Never encode locations' in payload['messages'][0]['content']
    inactive=current.model_copy(deep=True)
    inactive.location_setup.remote.enabled=False
    again=inactive.model_copy(deep=True);again.location_setup.remote.anywhere=False
    assert evaluation_key(row,inactive,[])==evaluation_key(row,again,[])
    assert next(f.value for f in rule_assessment(row,current).findings if f.criterion_id=='location')=='unknown'


def test_legacy_setup_is_preserved_until_save_and_blank_new_field_preserves_old_keys(row):
    old=Settings(searches=[discovery.DiscoverySearch(name='Old',query='backend',geography='region',region='eu',work_mode=['remote'])])
    restored=Settings.model_validate(old.model_dump(exclude={'location_setup'}))
    assert restored.location_setup is None and restored.searches==discovery.effective_searches(restored)
    assert (evaluation_key(row,old,[]),screening_key(row,old,[]))==(evaluation_key(row,restored,[]),screening_key(row,restored,[]))
    for mode in locations.MODES:assert locations.effective(old).model_dump()[mode]['enabled']
    rules=[search_preferences.LocationRule(area='region',region='eu',work_mode=['remote']),search_preferences.LocationRule(area='cities',cities=['Berlin'],work_mode=['hybrid'])]
    migrated=locations.effective(old,rules)
    assert migrated.remote.places[0].value=='eu' and migrated.hybrid.places[0].value=='Berlin'
    assert not migrated.onsite.enabled


def test_collection_uses_frozen_shared_policy_and_records_owner_segments(platform,payload):
    from job_radar.api.client import FreehireClient
    db,key,alice,bob=platform
    settings=Settings(location_setup=setup(),searches=[discovery.DiscoverySearch(name='Backend',query='backend',country='US')],collection_limit=1)
    calls=[]
    def source(request):
        calls.append(dict(request.url.params))
        return httpx.Response(200,json={'data':[payload], 'meta':{'total':1,'limit':int(request.url.params['limit']),'offset':int(request.url.params['offset'])}})
    with Store(db) as store,FreehireClient(interval=0,retries=0,transport=httpx.MockTransport(source)) as client:
        discovery.collect(store,client,settings,alice,lambda:False)
        assert len(calls)==2 and calls[0]['work_mode']=='remote' and 'countries' not in calls[0]
        assert calls[1]['cities']=='Berlin' and calls[1]['countries']=='NL'
        assert store.db.execute('SELECT count(*) FROM user_discoveries WHERE user_id=?',(alice,)).fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM user_discoveries WHERE user_id=?',(bob,)).fetchone()


def test_new_suggestion_samples_one_arrangement_and_applies_after_free_location_edit(platform,payload):
    db,key,alice,_=platform
    with Store(db) as store:
        settings=Settings(location_setup=setup(),background='Built backend systems.',target_roles='Backend ownership')
        store.save_settings(alice,settings);store.save_secret(alice,'openrouter','synthetic',Vault(key))
        ident=enqueue(store,alice);calls=[]
        with httpx.Client(transport=httpx.MockTransport(lambda _:response())) as client:
            assert search_suggestions.execute(store,Vault(key),store.claim(),client=client,source_factory=source_factory(payload,calls))=='complete'
        assert len(calls)==2 and all(r.url.params['work_mode']=='remote' for r in calls)
        changed=store.settings(alice);changed.location_setup=setup(hybrid_places='Paris · France')
        store.save_settings(alice,changed)
        row=search_suggestions.get(store,alice,ident)
        assert not search_suggestions.stale(row,changed)
        search_suggestions.apply(store,alice,ident)
        current=store.settings(alice)
        assert current.location_setup==changed.location_setup and len(current.searches)==2
        assert len(discovery.effective_searches(current))==4
        assert search_suggestions.present(row,current)['shared_locations']
        assert search_suggestions.present(row,current)['applied']
        current.searches=discovery.role_searches(current.searches)
        store.save_settings(alice,current)
        assert search_suggestions.present(row,current)['applied']


@pytest.mark.parametrize('value',[
    {'data':[{'value':'Berlin','country':'de'}]}, {'data':[]},
    {'data':[{'value':'<script>bad</script>','country':'xx'}]}, {'error':'upstream private diagnostic'},
])
def test_autocomplete_is_authenticated_bounded_safe_and_optional(platform,monkeypatch,value):
    db,key,*_=platform
    import job_radar.web.location_routes as routes
    original=httpx.AsyncClient
    async def handler(request):
        assert str(request.url).startswith('https://freehire.me/api/v1/geo/cities?')
        assert 'authorization' not in request.headers
        return httpx.Response(200,json=value)
    monkeypatch.setattr(routes.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with TestClient(create_app(db,key)) as client:
        assert client.get('/locations/suggest?q=Ber',follow_redirects=False).status_code==303
        sign_in(client)
        assert client.get('/locations/suggest?q=x').status_code==400
        result=client.get('/locations/suggest?q=Ber')
        assert result.status_code==200 and result.headers['cache-control']=='no-store'
        assert 'upstream private' not in result.text and '<script>' not in result.text
        expected=['Berlin · Germany'] if value.get('data')==[{'value':'Berlin','country':'de'}] else []
        assert result.json()['cities']==expected


@pytest.mark.parametrize('mode',['transport','redirect','oversized','invalid_json'])
def test_autocomplete_does_not_retry_follow_redirects_or_return_untrusted_bodies(platform,monkeypatch,mode):
    import job_radar.web.location_routes as routes
    db,key,*_=platform;original=httpx.AsyncClient;calls=[]
    async def handler(request):
        calls.append(request)
        if mode=='transport':raise httpx.ReadTimeout('private provider diagnostic')
        if mode=='redirect':return httpx.Response(302,headers={'location':'https://untrusted.example/'})
        return httpx.Response(200,content=b'x'*65537 if mode=='oversized' else b'<html>private provider diagnostic</html>')
    monkeypatch.setattr(routes.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        value=client.get('/locations/suggest?q=Berlin')
        assert value.json()=={'cities':[],'available':False} and len(calls)==1
        assert client.get('/preferences/location').status_code==200


def test_legacy_invalid_country_can_be_repaired_without_a_render_failure(platform):
    db,key,alice,_=platform
    with Store(db) as store:store.save_settings(alice,Settings(country='ZZ'))
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.get('/preferences/location').status_code==200
        assert client.post('/preferences/location',data=form(csrf,hybrid_places='ZZ')).status_code==400
        assert client.post('/preferences/location',data=form(csrf)).status_code==200


def test_grouping_all_modes_keeps_untagged_positions_and_disabled_duplicates_do_not_hide_enabled_roles():
    choices=setup(remote_places='Germany',hybrid_places='Germany')
    one=discovery.DiscoverySearch(name='Disabled copy',query='backend',enabled=False)
    two=one.model_copy(update={'name':'Enabled copy','enabled':True,'geography':'region','region':'eu'})
    settings=Settings(location_setup=choices,searches=[one,two])
    effective=discovery.effective_searches(settings)
    assert len(effective)==1 and effective[0].enabled and not effective[0].work_mode
    assert 'work_mode' not in discovery.params(effective[0],type('Config',(),{'open_within_days':60})())
