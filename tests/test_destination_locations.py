"""Destination alternatives, country-scoped visa needs and safe editor adoption."""
import pytest
from starlette.datastructures import FormData
from fastapi.testclient import TestClient
from job_radar.platform import destination_locations as editor, locations, discovery, search_suggestions
from job_radar.platform.evaluation import context, evaluation_key, screening_key
from job_radar.platform.models import Settings
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_location_arrangements import setup, editor_form


def form(csrf='',**updates):
    return {'csrf':csrf,'location_setup_present':'1','location_editor_version':'3','country':'Germany','base_city':'Leipzig',
        'destination_count':'3','dest_0_country':'Germany','dest_0_city':'Leipzig','dest_0_remote':'on','dest_0_relocation':'no',
        'dest_1_country':'Netherlands','dest_1_city':'Amsterdam','dest_1_hybrid':'on','dest_1_onsite':'on','dest_1_relocation':'possible',
        'dest_2_country':'Netherlands','dest_2_city':'Rotterdam','dest_2_hybrid':'on','dest_2_relocation':'possible',
        'sponsor_DE':'not_required','sponsor_NL':'required','remote_excluded_country':['US','FR']}|updates


def posted(**updates):
    values=[]
    for key,value in form(**updates).items():values.extend((key,item) for item in value) if isinstance(value,list) else values.append((key,value))
    return FormData(values)


def configured(**updates):
    return Settings(location_setup=locations.from_form(posted(**updates)),searches=[discovery.DiscoverySearch(name='Role',query='backend')])


def test_remote_b_and_relocation_a_keep_work_modes_and_country_sponsorship_together(row):
    current=configured()
    policy=current.location_setup
    assert policy.destinations[0].relocation=='no' and policy.destinations[0].modes==['remote']
    assert policy.sponsorship=={'DE':'not_required','NL':'required'}
    queries=discovery.effective_searches(current)
    assert len(queries)==3 and queries[0].geography=='anywhere' and queries[0].work_mode==['remote']
    assert all(not q.countries for q in queries) # Qualified cities never widen to whole NL.
    assert queries[1].cities==['Amsterdam','Rotterdam'] and queries[2].cities==['Amsterdam']
    state=context(row,current,[])
    prefs=state['candidate']['work_preferences_structured']
    assert len(prefs['destinations'])==3 and prefs['sponsorship_by_country']==policy.sponsorship
    assert 'visa_sponsorship' not in prefs and 'relocation' not in prefs
    assert 'ANY ONE complete destination' in state['instructions'] and 'Never mix remote permission' in state['instructions']
    assert 'Remote eligibility requires explicit permission to work from that base country' not in state['instructions']
    changed=configured(sponsor_NL='not_required')
    assert evaluation_key(row,current,[])!=evaluation_key(row,changed,[])
    assert screening_key(row,current,[])!=screening_key(row,changed,[])
    assert search_suggestions.profile_hash(current)==search_suggestions.profile_hash(changed)
    changed=configured(dest_1_relocation='no')
    assert evaluation_key(row,current,[])!=evaluation_key(row,changed,[])
    assert search_suggestions.profile_hash(current)==search_suggestions.profile_hash(changed)


@pytest.mark.parametrize('changes',[
    {'dest_0_country':'Atlantis'}, {'dest_1_country':''}, {'dest_1_city':'Amsterdam · Germany'},
    {'dest_0_remote':''}, {'dest_0_relocation':'maybe'}, {'sponsor_NL':'maybe'},
    {'destination_count':'0'}, {'destination_count':'102'}, {'destination_count':'-1'},
    {'dest_2_city':'Amsterdam'}, {'base_city':'<script>bad</script>'},
    {'remote_excluded_country':['US','United States']}, {'excluded_country_add':'Atlantis'},
])
def test_invalid_destinations_are_bounded_and_unambiguous(changes):
    with pytest.raises(ValueError):locations.from_form(posted(**changes))


def test_country_sponsorship_rejects_alias_conflicts_and_sorts_unchanged_keys(row):
    with pytest.raises(ValueError):locations.WorkLocations(destinations=[locations.Destination(country='DE',modes=['remote'])],sponsorship={'DE':'required','Germany':'not_required'})
    current=configured();changed=configured()
    changed.location_setup.sponsorship={'NL':'required','DE':'not_required','US':'required'}
    assert evaluation_key(row,current,[])==evaluation_key(row,changed,[])
    changed.location_setup.destinations.reverse()
    assert evaluation_key(row,current,[])==evaluation_key(row,changed,[])
    old=Settings(location_setup=setup());raw=old.model_dump()
    raw['location_setup'].pop('destinations');raw['location_setup'].pop('sponsorship')
    assert evaluation_key(row,old,[])==evaluation_key(row,Settings.model_validate(raw),[])


def test_native_actions_preserve_chips_and_do_not_save_or_change_queued_work(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        previous=Settings(location_setup=setup(),searches=[discovery.DiscoverySearch(name='Old',query='backend')])
        store.save_settings(alice,previous);ident=store.enqueue(alice,'collect')
        frozen=store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(ident,)).fetchone()[0]
        before=store.settings(alice).model_dump_json();other=store.settings(bob).model_dump_json()
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.get('/preferences/location').status_code==200
        page=client.post('/preferences/location',data=form(csrf,action='add_destination'))
        assert page.status_code==200 and 'name="destination_count" value="4"' in page.text
        assert 'name="sponsor_NL"' not in page.text and 'Relocate here' not in page.text
        assert 'name="remote_excluded_country" value="US" checked' in page.text
        page=client.post('/preferences/location',data=form(csrf,action='remove_destination:1'))
        assert page.status_code==200 and 'name="destination_count" value="2"' in page.text
        assert 'value="Amsterdam"' not in page.text and 'value="Rotterdam"' in page.text
        page=client.post('/preferences/location',data=form(csrf,action='add_exclusion',excluded_country_add='Canada'))
        assert page.status_code==200 and 'name="remote_excluded_country" value="CA" checked' in page.text
        with Store(db) as store:assert store.settings(alice).model_dump_json()==before
        assert client.post('/preferences/location',data=form('wrong')).status_code==403
        assert client.post('/preferences/location',data=form(csrf),headers={'Origin':'https://evil.test'}).status_code==403
        assert client.post('/preferences/location',data=form(csrf,dest_1_city='Amsterdam · Germany')).status_code==400
        assert client.post('/preferences/location',data=form(csrf,user_id=bob,run_budget='99')).status_code==200
        assert client.post('/preferences/location',data=editor_form(csrf)).status_code==409
    with Store(db) as store:
        current=store.settings(alice)
        assert current.location_setup.destinations is not None and current.location_setup.sponsorship['NL']=='required'
        assert current.run_budget==previous.run_budget and current.searches==previous.searches
        assert store.settings(bob).model_dump_json()==other
        assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(ident,)).fetchone()[0]==frozen
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_adoption_inherits_legacy_globals_without_get_writes_or_guessing_city_countries():
    from job_radar.platform.search_preferences import SearchPreferences, LocationRule
    previous=Settings(location_setup=setup(hybrid_places='Berlin; France',onsite_places='Paris',shared_in_person=''),
        search_preferences=SearchPreferences(locations=[LocationRule(countries=['DE'])],visa_sponsorship='required',relocation='possible'))
    before=previous.model_dump_json()
    draft=editor.draft(previous)
    assert previous.model_dump_json()==before
    assert all(r['relocation']=='possible' for r in draft['destinations'])
    assert draft['sponsorship']['DE']=='required' and draft['sponsorship']['FR']=='required'
    berlin=next(r for r in draft['destinations'] if r['city']=='Berlin')
    assert berlin['country']=='' # Never assume Berlin's or Paris's country from the base.
    assert len(editor.draft(Settings(location_setup=locations.WorkLocations(
        remote=locations.Arrangement(enabled=True,anywhere=True),
        hybrid=locations.Arrangement(enabled=True,places=[locations.Place(kind='city',value='H'+str(i)) for i in range(50)]),
        onsite=locations.Arrangement(enabled=True,places=[locations.Place(kind='city',value='O'+str(i)) for i in range(50)]),shared_in_person=False)))['destinations'])==101


def test_each_physical_mode_remains_bounded_to_fifty_places():
    items=[locations.Destination(country='DE',city='City '+str(i),modes=['hybrid']) for i in range(51)]
    with pytest.raises(ValueError):locations.WorkLocations(destinations=items)


def test_adoption_updates_only_untouched_location_criterion():
    from job_radar.platform.models import default_criteria, DESTINATION_LOCATION_INSTRUCTIONS
    criterion=next(c for c in default_criteria() if c.id=='location')
    current=Settings(location_setup=configured().location_setup,criteria=[criterion.model_copy(update={'enabled':False})])
    assert current.criteria[0].instructions==DESTINATION_LOCATION_INSTRUCTIONS and not current.criteria[0].enabled
    custom=criterion.model_copy(update={'instructions':'My custom eligibility rule','name':'Private rule'})
    current=Settings(location_setup=configured().location_setup,criteria=[custom])
    assert current.criteria==[custom]


def test_queued_destination_choices_survive_later_visa_and_relocation_edits(platform):
    db,_,alice,_=platform
    with Store(db) as store:
        store.save_settings(alice,configured());ident=store.enqueue(alice,'collect')
        raw=store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(ident,)).fetchone()[0]
        store.save_settings(alice,configured(sponsor_NL='not_required',dest_1_relocation='no'))
        frozen=Settings.model_validate_json(raw)
        assert frozen.location_setup.sponsorship['NL']=='required'
        assert frozen.location_setup.destinations[1].relocation=='possible'
        assert len(discovery.effective_searches(frozen))==3
        assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(ident,)).fetchone()[0]==raw


def test_duplicate_sponsorship_form_choices_and_incomplete_relocation_are_rejected():
    with pytest.raises(ValueError,match='once per country'):
        locations.from_form(FormData([*posted().multi_items(),('sponsor_DE','required')]))
    data=posted(destination_count='1',dest_0_country='',dest_0_city='',dest_0_remote='',dest_0_relocation='possible')
    with pytest.raises(ValueError,match='Choose a country'):locations.from_form(data)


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
        with Store(db) as store:
            assert store.settings(alice).model_dump_json()==before
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
