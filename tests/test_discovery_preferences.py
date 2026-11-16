"""Explicit geography, note isolation, adaptive plans and measured overlap."""
import json
import secrets

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from job_radar.api.client import FreehireClient
from job_radar.platform import discovery, search_preferences as prefs, search_presets, search_suggestions as suggestions
from job_radar.platform.evaluation import context, evaluation_key, rule_assessment, screening_key
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_search_suggestions import enqueue, plan, prepare, response
from test_workspace_completion import search_form


def preferences():
    return prefs.SearchPreferences(locations=[prefs.LocationRule(area='cities', cities=['Berlin'], work_mode=['hybrid']),
        prefs.LocationRule(area='region', region='eu', work_mode=['remote'])],
        employment_types=['full_time'], posting_languages=['en','de'], working_languages='English fluent, German B2',
        relocation='no', visa_sponsorship='required', breadth='balanced')


def configured():
    return Settings(profile_version=2, background='Built backend systems in Python.', target_roles='Backend and platform ownership',
        filtering_notes='ONLY_FILTER: avoid customer-facing consulting.', search_notes='ONLY_SEARCH: include infrastructure titles.',
        search_preferences=preferences())


def location_form(csrf, **updates):
    return {'csrf':csrf,'country':'DE','locations_count':'2',
        'loc_0_area':'cities','loc_0_cities':'Berlin','loc_0_countries':'DE','loc_0_region':'eu','loc_0_work_mode':['hybrid'],
        'loc_1_area':'region','loc_1_countries':'DE','loc_1_cities':'','loc_1_region':'eu','loc_1_work_mode':['remote'],
        'relocation':'no','visa_sponsorship':'required','work_preferences':'No relocation.'} | updates


def options_form(csrf, **updates):
    return {'csrf':csrf,'search_options_present':'1','employment_types':['full_time','part_time'],
        'posting_languages':['en','de'],'working_languages':'English fluent; German B2',
        'breadth':'exploratory','search_notes':'Include infrastructure and platform titles.'} | updates


def test_generator_and_both_paid_stages_keep_notes_separate_and_hash_only_relevant_inputs(row):
    settings = configured()
    generated = suggestions.payload(settings)
    assert 'ONLY_SEARCH' in json.dumps(generated) and 'ONLY_FILTER' not in json.dumps(generated)
    candidate = context(row, settings, [])['candidate']
    assert candidate['filtering_notes'] == settings.filtering_notes
    assert 'search_notes' not in candidate and 'profile_notes' not in candidate
    assert 'breadth' not in json.dumps(candidate) and 'posting_languages' not in json.dumps(candidate)
    assert candidate['work_preferences_structured']['working_languages'] == settings.search_preferences.working_languages
    for changes in [{'search_notes':'Other query guidance.'},
            {'search_preferences':settings.search_preferences.model_copy(update={'breadth':'focused','posting_languages':['fr']})}]:
        changed = settings.model_copy(update=changes)
        assert evaluation_key(row,changed,[]) == evaluation_key(row,settings,[])
        assert screening_key(row,changed,[]) == screening_key(row,settings,[])
        assert suggestions.profile_hash(changed) != suggestions.profile_hash(settings)
    changed = settings.model_copy(update={'filtering_notes':'Other filtering guidance.'})
    assert evaluation_key(row,changed,[]) != evaluation_key(row,settings,[])
    assert screening_key(row,changed,[]) != screening_key(row,settings,[])
    assert suggestions.profile_hash(changed) == suggestions.profile_hash(settings)
    changed = settings.model_copy(update={'search_preferences':settings.search_preferences.model_copy(update={'working_languages':'English only'})})
    assert evaluation_key(row,changed,[]) != evaluation_key(row,settings,[])


def test_adaptive_compilation_applies_locations_and_filters_deterministically():
    settings = configured()
    result = suggestions.compile_plan(plan(), settings)
    assert result.version == 2 and len(result.searches) == 4
    entries = [q.search(settings.country) for q in result.searches]
    for index, search in enumerate(entries):
        params = discovery.params(search, type('Config', (), {'open_within_days':60})())
        assert params['employment_type'] == 'full_time' and params['posting_language'] == 'en,de'
        assert not {'visa_sponsorship','relocation','seniority','salary_min','equity'} & params.keys()
        if index % 2 == 0:
            assert params['cities']=='Berlin' and params['work_mode']=='hybrid'
            assert not {'countries','regions'} & params.keys()
        else:
            assert params['regions']=='eu' and params['work_mode']=='remote'
            assert not {'countries','cities'} & params.keys()
    hostile = plan(); hostile['roles'][0]['countries']=['US']
    with pytest.raises(ValidationError): suggestions.compile_plan(hostile, settings)
    too_many = plan(); too_many['roles']=[too_many['roles'][0] | {'terms':[f'role {i}']} for i in range(6)]
    with pytest.raises(ValueError): suggestions.compile_plan(too_many, settings)
    # Old searches never secretly provide attendance/location preferences.
    legacy = Settings(searches=[discovery.DiscoverySearch(name='Old setup',query='backend',geography='anywhere',work_mode=['remote'])])
    compiled = suggestions.compile_plan(plan(),legacy)
    assert all(q.geography=='countries' and q.countries==['DE'] and q.work_mode==[] for q in compiled.searches)
    assert 'existing_collection_locations' not in suggestions.payload(legacy)['messages'][1]['content']


def test_structured_locations_do_not_inherit_the_legacy_home_country_gate(row):
    settings=Settings(search_preferences=prefs.SearchPreferences(locations=[prefs.LocationRule(countries=['NL'])],relocation='possible'))
    state=context(row,settings,[])
    assert 'permitting employment from the candidate country' not in state['instructions']
    assert 'does not prove legal work authorization' in state['instructions']
    findings=rule_assessment(row,settings).findings
    assert next(f for f in findings if f.criterion_id=='location').value=='unknown'


def test_legacy_suggestion_remains_readable_and_editable_but_requires_new_apply(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        settings=prepare(store,key,alice)
        ident=enqueue(store,alice)
        old={'summary':'Old draft.', 'searches':[plan()['roles'][0] | {'geography':'country','region':'eu','work_mode':[]}]}
        with store.db:
            store.db.execute('UPDATE search_suggestions SET result_json=?,profile_hash=? WHERE run_id=?',(json.dumps(old),'pre-v2-generator',ident))
            store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?",(ident,))
        stored=suggestions.get(store,alice,ident)
        view=suggestions.present(stored,settings)
        assert view['stale'] and view['draft'].version==1 and view['sample_unique_total'] is None
        assert suggestions.entries(stored)[0].geography=='country'
        with pytest.raises(ValueError,match='changed'): suggestions.apply(store,alice,ident)
        assert store.settings(alice)==settings
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.post('/searches/suggestions/'+ident,data={'csrf':csrf,'action':'edit'})
        assert page.status_code==200 and 'Preview — save setup to use these queries.' in page.text


def test_nine_queries_one_paid_request_and_bounded_distinct_samples(platform,payload):
    db,key,alice,_ = platform
    ai_calls,source_calls=[],[]
    settings = configured()
    settings.search_preferences.locations.append(prefs.LocationRule(countries=['NL'],work_mode=['onsite']))
    value=plan(); value['roles'].append({'name':'Data platforms','purpose':'Adjacent data platform work.','terms':['data engineer'],'categories':[]})
    def ai(request):
        ai_calls.append(1)
        schema=json.loads(request.content)['response_format']['json_schema']['schema']
        assert schema['properties']['roles']['maxItems']==3
        return response(value)
    def source(request):
        source_calls.append(request)
        return httpx.Response(200,json={'data':[payload, payload | {'public_slug':'unique-'+str(len(source_calls))}],
            'meta':{'total':42,'limit':3,'offset':0}})
    def factory(**kwargs):
        kwargs.update(interval=0,retries=0)
        return FreehireClient(transport=httpx.MockTransport(source),**kwargs)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(ai)) as client:
        prepare(store,key,alice);store.save_settings(alice,settings)
        before=store.settings(alice).model_dump_json()
        ident=enqueue(store,alice)
        assert suggestions.execute(store,Vault(key),store.claim(),client=client,source_factory=factory)=='complete'
        view=suggestions.present(suggestions.get(store,alice,ident),settings)
        assert len(ai_calls)==1 and len(source_calls)==9 and len(view['queries'])==9
        assert view['sample_unique_total']==10
        assert view['previews'][0]['additional_sample_count']==2
        assert all(p['additional_sample_count']==1 and p['overlapping_sample_count']==1 for p in view['previews'][1:])
        assert store.settings(alice).model_dump_json()==before
        assert not store.db.execute('SELECT 1 FROM user_discoveries').fetchone()
        assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
        suggestions.apply(store,alice,ident)
        applied=store.settings(alice)
        assert len(applied.searches)==9 and applied.searches[0].cities==['Berlin']
        assert applied.filtering_notes==settings.filtering_notes
        assert len(store.run_results(alice,ident))==0


def test_private_sections_merge_and_preserve_drafts_without_starting_work(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        store.save_settings(alice,configured())
        other=store.settings(bob).model_dump_json()
    with TestClient(create_app(db,key)) as web:
        assert web.get('/preferences/search',follow_redirects=False).status_code==303
        csrf=sign_in(web)
        assert web.post('/preferences/search',data=options_form('wrong')).status_code==403
        assert web.post('/preferences/search',data=options_form(csrf),headers={'Origin':'https://other.test'}).status_code==403
        page=web.post('/preferences/search',data=options_form(csrf,user_id=bob,filtering_notes='Injected',country='US'))
        assert page.status_code==200 and 'Changes saved.' in page.text
        with Store(db) as store:
            saved=store.settings(alice)
            assert saved.search_preferences.employment_types==['full_time','part_time']
            assert saved.search_preferences.posting_languages==['en','de']
            assert saved.filtering_notes.startswith('ONLY_FILTER') and saved.country=='DE'
            assert saved.search_preferences.locations==configured().search_preferences.locations
            before=saved.model_dump_json()
        page=web.post('/preferences/location',data=location_form(csrf,action='add_location'))
        assert page.status_code==200 and 'Where would you attend an office?' in page.text
        with Store(db) as store:assert store.settings(alice).model_dump_json()==before
        bad=web.post('/preferences/location',data=location_form(csrf,loc_0_cities='',work_preferences='<script>keep this draft</script>'))
        assert bad.status_code==400 and '&lt;script&gt;keep this draft&lt;/script&gt;' in bad.text
        assert 'name="remote_enabled"' in bad.text
        with Store(db) as store:assert store.settings(alice).model_dump_json()==before
        assert web.post('/preferences/location',data=location_form(csrf,search_notes='Injected')).status_code==200
        with Store(db) as store:
            current=store.settings(alice)
            assert current.search_notes==saved.search_notes
            assert current.search_preferences.employment_types==saved.search_preferences.employment_types
            assert current.search_preferences.relocation=='no' and current.search_preferences.visa_sponsorship=='required'
            assert store.settings(bob).model_dump_json()==other
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        page=web.post('/preferences/search',data=options_form(csrf,employment_types=[],posting_languages=[]))
        assert page.status_code==200
        with Store(db) as store:
            assert store.settings(alice).search_preferences.employment_types==[]
            assert store.settings(alice).search_preferences.posting_languages==[]


def test_manual_query_edit_and_private_presets_retain_new_filters(platform):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        form=search_form(csrf,**{'0_geography':'cities','0_cities':'Berlin, Hamburg',
            '0_countries':'DE','0_employment_types':['full_time'],'0_posting_languages':'en, de'})
        assert web.post('/searches',data=form).status_code==200
        with Store(db) as store:
            current=store.settings(alice)
            assert current.searches[0].cities==['Berlin','Hamburg'] and current.searches[0].posting_languages==['en','de']
            with store.db:
                ident=search_presets.insert(store,alice,'Private cities',current.searches)
                copy=search_presets.mutate(store,alice,ident,'1','duplicate')
                search_presets.mutate(store,alice,copy,'1','apply',version=search_presets.plan_version(current))
            assert store.settings(alice).searches==current.searches
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_collection_measures_additional_unique_positions_across_queries_and_repeated_pages(platform,payload):
    db,key,alice,_=platform
    settings=Settings(searches=[discovery.DiscoverySearch(name='Backend',query='backend'),discovery.DiscoverySearch(name='Platform',query='platform')],collection_limit=2)
    def source(request):
        extra=request.url.params['q']=='platform' and request.url.params['offset']=='1'
        return httpx.Response(200,json={'data':[payload | {'public_slug':'extra' if extra else 'shared'}],
            'meta':{'total':3,'limit':int(request.url.params['limit']),'offset':int(request.url.params['offset'])}})
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(source),interval=0,use_environment_token=False) as client:
        store.save_settings(alice,settings)
        result=discovery.collect(store,client,settings,alice,lambda:False)
        first,second=[r['coverage'][0] for r in result]
        assert first['retrieved']==2 and first['distinct_retrieved']==1
        assert first['additional_in_run']==1 and first['overlap_in_run']==0
        assert second['retrieved']==2 and second['distinct_retrieved']==2
        assert second['additional_in_run']==1 and second['overlap_in_run']==1
        persisted=[json.loads(r[0])[0] for r in store.db.execute('SELECT coverage_json FROM ingestion_runs ORDER BY started_at')]
        assert persisted==[first,second]
        assert not store.db.execute('PRAGMA foreign_key_check').fetchone()


def test_note_upgrade_preserves_old_filter_context_and_historical_snapshots(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        prepare(store,key,alice)
        original=store.settings(alice).model_dump()
        original.pop('filtering_notes');original.pop('search_notes')
        original['profile_notes']='Legacy private review guidance.'
        frozen=json.dumps(original)
        already_current=json.dumps(store.settings(bob).model_dump(),indent=2)
        run=store.enqueue(alice,'evaluate')
        with store.db:
            store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(frozen,alice))
            store.db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?',(already_current,bob))
            store.db.execute("UPDATE app_runs SET status='complete',settings_json=? WHERE id=?",(frozen,run))
            store.db.execute("DELETE FROM schema_migrations WHERE version='030_search_and_filtering_notes.sql'")
        ciphertext=store.db.execute('SELECT ciphertext FROM user_secrets WHERE user_id=?',(alice,)).fetchone()[0]
        old_model=Settings.model_validate_json(frozen)
        assert old_model.filtering_notes==original['profile_notes'] and not old_model.search_notes
    for _ in range(2):
        with Store(db) as store:
            raw=json.loads(store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?',(alice,)).fetchone()[0])
            assert 'profile_notes' not in raw and raw['filtering_notes']==original['profile_notes'] and raw['search_notes']==''
            assert {k:v for k,v in raw.items() if k not in {'filtering_notes','search_notes'}}=={k:v for k,v in original.items() if k!='profile_notes'}
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run,)).fetchone()[0]==frozen
            assert store.db.execute('SELECT ciphertext FROM user_secrets WHERE user_id=?',(alice,)).fetchone()[0]==ciphertext
            assert store.db.execute('SELECT settings_json FROM user_settings WHERE user_id=?',(bob,)).fetchone()[0]==already_current
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_empty_new_discovery_fields_preserve_source_identity():
    search=discovery.DiscoverySearch(name='Existing',query='backend',work_mode=['remote'])
    old=search.model_dump(exclude={'name','enabled','countries','cities','regions','employment_types','posting_languages'})
    assert discovery.identity(search)==old
    assert 'countries' not in discovery.identity(search)
    with pytest.raises(ValidationError): prefs.SearchPreferences(locations=[prefs.LocationRule(countries=['DE'])]*2)
