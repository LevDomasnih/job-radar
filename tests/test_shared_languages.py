"""One private language choice across collection and both AI stages."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData

from job_radar.api.client import FreehireClient
from job_radar.platform import discovery, search_preferences as prefs, search_suggestions as suggestions
from job_radar.platform.evaluation import context, evaluation_key, screening_key
from job_radar.platform.models import Settings, fingerprint
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_discovery_preferences import configured, options_form
from test_search_suggestions import plan
from test_workspace_completion import search_form


def selected(languages=('en','de')):
    settings=configured()
    values=settings.search_preferences.model_dump() | {'languages':list(languages)}
    settings.search_preferences=prefs.SearchPreferences.model_validate(values)
    settings.searches=[discovery.DiscoverySearch(name='Backend',query='backend',posting_languages=['fr'])]
    return settings


@pytest.mark.parametrize('languages',[['en','en'],['EN'],['xx'],['en<script>'],list(prefs.LANGUAGES)[:21]])
def test_language_selection_is_distinct_known_and_bounded(languages):
    with pytest.raises(ValueError):selected(languages)


def test_old_snapshots_keep_generation_and_paid_keys_until_explicit_save(row):
    settings=configured()
    before=settings.model_dump()
    before['search_preferences'].pop('languages')
    legacy=Settings.model_validate(before)
    assert legacy.search_preferences.languages is None
    assert prefs.filtering_context(legacy)['working_languages']=='English fluent, German B2'
    assert evaluation_key(row,legacy,[])==evaluation_key(row,settings,[])
    assert screening_key(row,legacy,[])==screening_key(row,settings,[])
    old_preferences=legacy.search_preferences.model_dump(exclude={'languages'})
    old_hash=fingerprint(suggestions.candidate_profile(legacy)|{'age_days':legacy.queue_max_age_days,
        'preferences':old_preferences,'cv':None,'generator_version':3})
    assert suggestions.profile_hash(legacy)==old_hash
    current=selected()
    assert evaluation_key(row,current,[])!=evaluation_key(row,legacy,[])
    assert screening_key(row,current,[])!=screening_key(row,legacy,[])
    # Ordering and obsolete fields never alter the new meaning/paid key.
    reordered=selected(('de','en'))
    reordered.search_preferences.working_languages='Old conflicting prose'
    reordered.search_preferences.posting_languages=['ru']
    assert evaluation_key(row,current,[])==evaluation_key(row,reordered,[])
    assert suggestions.profile_hash(current)==suggestions.profile_hash(reordered)


def test_languages_reach_generation_source_and_cv_aware_review_without_levels(row):
    settings=selected()
    draft=suggestions.compile_plan(plan(),settings)
    assert all(s.posting_languages==['de','en'] for s in draft.searches)
    prompt=json.loads(suggestions.payload(settings)['messages'][1]['content'])
    assert prompt['collection_preferences']['working_languages']==['German','English']
    assert prompt['collection_preferences']['posting_languages']==['de','en']
    state=context(row,settings,[],cv_text='Languages: English, German. Python development.')
    assert state['candidate']['work_preferences_structured']['working_languages']==['German','English']
    assert 'Languages: English, German.' in state['candidate']['cv_experience']
    assert 'only to an enabled Language requirements (language_fit) check' in state['instructions']
    assert 'mark the enabled Hiring eligibility (location) requirement unknown' not in state['instructions']
    assert 'human languages from programming languages' in state['instructions']
    assert 'no proficiency grade is required' in state['instructions']
    source=discovery.effective_searches(settings)[0]
    assert discovery.params(source,type('Config',(),{'open_within_days':60})())['posting_language']=='de,en'
    assert settings.searches[0].posting_languages==['fr']  # Frozen/legacy plan is not rewritten.
    settings.search_preferences.languages=[]
    assert 'posting_language' not in discovery.params(discovery.effective_searches(settings)[0],type('Config',(),{'open_within_days':60})())


def test_collection_sends_both_selected_languages_in_one_or_filter(platform,payload):
    db,key,alice,_=platform
    settings=selected();settings.collection_limit=1
    calls=[]
    def source(request):
        calls.append(dict(request.url.params))
        return httpx.Response(200,json={'data':[payload],'meta':{'total':1,'limit':1,'offset':0}})
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(source),interval=0,use_environment_token=False) as client:
        discovery.collect(store,client,settings,alice,lambda:False)
    assert len(calls)==1 and calls[0]['posting_language']=='de,en'


def test_shared_selector_is_private_atomic_and_freezes_queued_runs(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        old=store.settings(alice).model_dump_json();other=store.settings(bob).model_dump_json()
        run_id=store.enqueue(alice,'collect')
        queued=store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run_id,)).fetchone()[0]
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get('/preferences/search')
        assert 'data-language-picker' in page.text and '<select name="posting_languages"' not in page.text
        assert 'Working languages (optional)' not in page.text and 'Fellowship' not in page.text
        with Store(db) as store:assert store.settings(alice).model_dump_json()==old
        form=options_form(csrf,language_selector_present='1',languages=['en','de'],user_id=bob)
        assert web.post('/preferences/search',data=form|{'csrf':'bad'}).status_code==403
        assert web.post('/preferences/search',data=form|{'languages':['en','xx']}).status_code==400
        with Store(db) as store:assert store.settings(alice).model_dump_json()==old
        assert web.post('/preferences/search',data=form).status_code==200
        with Store(db) as store:
            current=store.settings(alice)
            assert current.search_preferences.languages==['de','en'] and current.searches is not None
            assert store.settings(bob).model_dump_json()==other
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?',(run_id,)).fetchone()[0]==queued
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
            before=current.model_dump_json()
        assert web.post('/preferences/search',data=options_form(csrf)).status_code==400
        with Store(db) as store:assert store.settings(alice).model_dump_json()==before
        assert web.post('/preferences/search',data=form|{'employment_types':['fellowship']}).status_code==400
        assert web.post('/preferences/search',data=form|{'languages':[]}).status_code==200
        with Store(db) as store:assert store.settings(alice).search_preferences.languages==[]


def test_query_editor_uses_shared_languages_and_keeps_native_legacy_multichoice(platform):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get('/searches')
        assert 'data-language-picker' in page.text and 'Posting language codes' not in page.text
        form=search_form(csrf,**{'0_languages_present':'1','0_posting_languages':['en','de']})
        assert web.post('/searches',data=form).status_code==200
        with Store(db) as store:
            assert store.settings(alice).searches[0].posting_languages==['en','de']
            store.save_settings(alice,selected())
        assert web.post('/searches',data=form|{'0_posting_languages':['zh']}).status_code==200
        with Store(db) as store:
            assert store.settings(alice).searches[0].posting_languages==['de','en']
        assert web.post('/searches',data=form|{'0_employment_types':['fellowship']}).status_code==400


def test_other_section_saves_do_not_adopt_or_clear_languages():
    current=selected()
    merged=prefs.merge(current,FormData([('relocation','no')]),'location')
    assert merged.languages==['de','en']
