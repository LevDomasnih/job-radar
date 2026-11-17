"""Location-only destination preferences without relocation/visa gates."""
import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData

from job_radar.platform import locations, discovery, search_preferences, search_suggestions
from job_radar.platform.evaluation import context, evaluation_key, screening_key, key_builder
from job_radar.platform.models import Settings, SIMPLE_LOCATION_INSTRUCTIONS
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_destination_locations import form as legacy_form, posted as legacy_posted


def form(csrf='',**changes):
    return {'csrf':csrf,'location_setup_present':'1','location_editor_version':'4','country':'Germany','base_city':'Leipzig',
        'destination_count':'2','dest_0_country':'Germany','dest_0_city':'Leipzig','dest_0_remote':'on',
        'dest_1_country':'United Kingdom','dest_1_city':'London','dest_1_hybrid':'on','remote_excluded_country':['US']}|changes


def posted(**changes):
    return FormData([(key,item) for key,value in form(**changes).items() for item in (value if isinstance(value,list) else [value])])


def configured():
    return Settings(location_setup=locations.from_form(posted()),searches=[discovery.DiscoverySearch(name='Backend',query='backend')])


def test_home_remote_and_london_hybrid_need_no_move_or_visa_information(row):
    settings=configured()
    assert settings.location_setup.simple_destinations
    assert settings.location_setup.sponsorship=={}
    structured=settings.evaluation_config()['work_preferences_structured']
    assert structured['location_policy_version']==2
    assert structured['destinations']==[{'country':'DE','city':'Leipzig','modes':['remote']},{'country':'GB','city':'London','modes':['hybrid']}]
    assert not {'sponsorship_by_country','visa_sponsorship','relocation'} & structured.keys()
    criterion=next(c for c in settings.criteria if c.id=='location')
    assert criterion.name=='Location fit' and criterion.instructions==SIMPLE_LOCATION_INSTRUCTIONS
    state=context(row,settings,[])
    assert 'Do not assess immigration, legal work authorization' in state['instructions']
    assert 'never mark a requirement unmet or unknown merely because these facts are absent' in state['instructions']
    assert 'Missing sponsorship, attendance or language evidence stays unknown' not in state['instructions']
    assert 'sponsorship_by_country' not in state['instructions']
    searches=discovery.effective_searches(settings)
    assert len(searches)==2 and searches[0].geography=='anywhere'
    assert searches[1].cities==['London'] and searches[1].work_mode==['hybrid']
    assert all(not {'relocation','visa_sponsorship'} & discovery.params(q,type('C',(),{'open_within_days':60})()).keys() for q in searches)


def test_deprecated_values_cannot_change_adopted_prompts_or_keys(row):
    original=configured();changed=configured()
    changed.location_setup.destinations[0].relocation='no'
    changed.location_setup.destinations[1].relocation='possible'
    changed.location_setup.sponsorship={'DE':'required','GB':'not_required'}
    changed.search_preferences=search_preferences.SearchPreferences(locations=[search_preferences.LocationRule(countries=['DE'])],relocation='no',visa_sponsorship='required')
    assert context(row,original,[])==context(row,changed,[])
    assert evaluation_key(row,original,[])==evaluation_key(row,changed,[])
    assert screening_key(row,original,[])==screening_key(row,changed,[])
    assert key_builder(original)(row,[])==evaluation_key(row,original,[])
    assert key_builder(original,screening=True)(row,[])==screening_key(row,original,[])


def test_old_snapshots_stay_legacy_and_new_policy_changes_only_review_keys(row):
    old=Settings(location_setup=locations.from_form(legacy_posted()),searches=[discovery.DiscoverySearch(name='Backend',query='backend')])
    raw=old.model_dump();raw['location_setup'].pop('simple_destinations')
    snapshot=Settings.model_validate(raw)
    assert snapshot.location_setup.simple_destinations is False
    assert evaluation_key(row,snapshot,[])==evaluation_key(row,old,[])
    assert screening_key(row,snapshot,[])==screening_key(row,old,[])
    assert 'sponsorship_by_country' in snapshot.evaluation_config()['work_preferences_structured']
    simple=Settings.model_validate(raw|{'location_setup':old.location_setup.model_dump()|{'simple_destinations':True}})
    assert evaluation_key(row,simple,[])!=evaluation_key(row,snapshot,[])
    assert screening_key(row,simple,[])!=screening_key(row,snapshot,[])
    assert search_suggestions.profile_hash(simple)==search_suggestions.profile_hash(snapshot)
    assert discovery.effective_searches(simple)==discovery.effective_searches(snapshot)


def test_custom_and_disabled_criteria_are_preserved_and_languages_still_need_review(row):
    settings=configured()
    for custom in (True,False):
        values=settings.model_dump()
        criterion=next(c for c in values['criteria'] if c['id']=='location')
        criterion.update(name='My locations' if custom else 'Location fit',enabled=False,
            instructions='My explicit custom relocation policy' if custom else SIMPLE_LOCATION_INSTRUCTIONS)
        saved=Settings.model_validate(values)
        assert next(c for c in saved.criteria if c.id=='location').model_dump()==criterion
    settings.search_preferences=search_preferences.SearchPreferences(locations=[search_preferences.LocationRule(countries=['DE'])],languages=['en','de'])
    assert 'only to an enabled Language requirements (language_fit) check' in context(row,settings,[])['instructions']
    assert 'mark the enabled Location fit (location) requirement unknown' not in context(row,settings,[])['instructions']


def test_new_form_ignores_retired_fields_but_validates_actual_places():
    setup=locations.from_form(posted(dest_0_relocation='invalid',sponsor_DE='invalid',relocation='no',visa_sponsorship='required'))
    assert setup.simple_destinations and not setup.sponsorship
    assert all(d.relocation=='unspecified' for d in setup.destinations)
    with pytest.raises(ValueError):locations.WorkLocations(simple_destinations=True)
    with pytest.raises(ValueError):locations.from_form(posted(dest_1_city='London · Canada'))


def test_missing_default_location_criterion_stays_disabled_with_the_new_policy(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        settings=configured();settings.criteria=[c for c in settings.criteria if c.id!='location']
        store.save_settings(alice,settings)
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get('/criteria')
        assert 'Enable Location fit' in page.text and SIMPLE_LOCATION_INSTRUCTIONS in page.text
        assert web.post('/criteria/location/toggle',data={'csrf':csrf,'enabled':'on'}).status_code==200
    with Store(db) as store:
        criterion=next(c for c in store.settings(alice).criteria if c.id=='location')
        assert criterion.name=='Location fit' and criterion.instructions==SIMPLE_LOCATION_INSTRUCTIONS


def test_native_drafts_atomic_save_and_old_queue_preservation(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        old=Settings(location_setup=locations.from_form(legacy_posted()))
        store.save_settings(alice,old)
        raw=store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?',(alice,)).fetchone()[0]
        other=store.settings(bob).model_dump_json()
        run_id=store.enqueue(alice,'collect')
        queued=store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run_id,)).fetchone()[0]
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get('/preferences/location')
        assert 'name="location_editor_version" value="4"' in page.text
        assert 'Relocate here' not in page.text and '<h2>Visa sponsorship' not in page.text
        assert 'name="dest_0_relocation"' not in page.text and 'name="sponsor_DE"' not in page.text
        assert 'Save to remove your previous relocation and visa constraints' in page.text
        page=web.post('/preferences/location',data=form(csrf,action='add_destination'))
        assert page.status_code==200 and 'value="London"' in page.text
        with Store(db) as store:
            assert store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?',(alice,)).fetchone()[0]==raw
        assert web.post('/preferences/location',data=form('wrong')).status_code==403
        assert web.post('/preferences/location',data=form(csrf),headers={'Origin':'https://other.test'}).status_code==403
        assert web.post('/preferences/location',data=form(csrf,dest_1_country='Unknown')).status_code==400
        page=web.post('/preferences/location',data=form(csrf,user_id=bob,sponsor_GB='required',relocation='invalid',visa_sponsorship='invalid'))
        assert page.status_code==200 and 'Changes saved.' in page.text
        assert 'Save to remove your previous relocation and visa constraints' not in page.text
        assert web.post('/preferences/location',data=legacy_form(csrf)).status_code==409
        with Store(db) as store:
            current=store.settings(alice)
            assert current.location_setup.simple_destinations and not current.location_setup.sponsorship
            assert store.settings(bob).model_dump_json()==other
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run_id,)).fetchone()[0]==queued
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
