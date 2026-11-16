"""Saved search summaries stay distinct from drafts and all GETs stay read-only."""
import re

from fastapi.testclient import TestClient

from job_radar.platform import discovery
from job_radar.platform.locations import WorkLocations
from job_radar.platform.models import Settings
from job_radar.platform.search_preferences import SearchPreferences
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import destination
from job_radar.web.search_setup import current_search
from test_dashboard import platform,sign_in


def summary(html):
    return re.search(r'<section[^>]*id="current-search".*?</section>',html,re.S)[0]


def advanced(html):
    return re.search(r'<details[^>]*id="search-advanced"[^>]*>',html)[0]


def test_summary_describes_saved_searches_and_current_shared_places_and_languages():
    settings=Settings(searches=[discovery.DiscoverySearch(name='Backend roles',query='backend',
        employment_types=['contract'],posting_languages=['fr']),
        discovery.DiscoverySearch(name='Paused role',query='paused',enabled=False)],
        search_preferences=SearchPreferences(locations=[{'area':'countries','countries':['DE']}],languages=['de','en']),
        location_setup=WorkLocations(destinations=[{'country':'DE','city':'Leipzig','modes':['remote']},
            {'country':'GB','city':'London','modes':['hybrid','onsite']}],simple_destinations=True,remote_excluded_countries=['US']))
    before=settings.model_dump_json()
    result=current_search(settings)
    assert result['roles'][0]['name']=='Backend roles'
    assert result['roles'][0]['details']=='Job titles · Contract · German, English'
    assert result['paused'][0]['name']=='Paused role'
    assert result['locations']==[{'name':'Remote','value':'From Leipzig · Germany'},
        {'name':'Hybrid or office','value':'London · United Kingdom'},
        {'name':'Remote exclusions','value':'United States'}]
    assert settings.model_dump_json()==before


def test_legacy_and_paused_summaries_never_invent_an_active_personal_plan():
    assert current_search(Settings())=={'legacy':True,'roles':[],'paused':[],'locations':[]}
    settings=Settings(searches=[discovery.DiscoverySearch(name='Paused only',query='backend',enabled=False,
        geography='countries',countries=['DE','NL'],work_mode=['remote'],posting_languages=['en'])])
    result=current_search(settings)
    assert not result['roles'] and result['paused'][0]['details']=='Job titles · Germany; Netherlands · Remote · English'


def test_advanced_navigation_is_a_bounded_local_destination():
    assert destination('/searches?advanced=1#search-advanced')=='/searches?advanced=1#search-advanced'
    for url in ['/searches?advanced=2','/searches?advanced=https://other.test','/searches?advanced=1&advanced=1',
                '/searches?advanced=1#other','https://other.test/searches?advanced=1']:
        assert destination(url)=='/'


def test_current_summary_is_private_read_only_and_manual_errors_keep_the_draft_open(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        settings=store.settings(alice)
        settings.searches=[discovery.DiscoverySearch(name='<script>Private role</script>',query='backend',geography='anywhere')]
        store.save_settings(alice,settings)
        before=store.settings(alice).model_dump_json();other=store.settings(bob).model_dump_json()
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        page=client.get('/searches')
        assert '<script>Private role' not in page.text and '&lt;script&gt;Private role&lt;/script&gt;' in summary(page.text)
        assert 'open' not in advanced(page.text)
        assert page.text.index('id="current-search"')<page.text.index('id="search-suggestions"')<page.text.index('id="search-advanced"')
        draft=client.post('/searches',data={'csrf':csrf,'count':'1','0_name':'Draft replacement',
            '0_query':' OR '.join(['backend']*6),'0_country':'DE','action':'save'})
        assert draft.status_code==400 and 'open' in advanced(draft.text)
        assert 'Draft replacement' not in summary(draft.text) and 'value="Draft replacement"' in draft.text
        assert 'open' in advanced(client.get('/searches?advanced=1').text)
        sign_in(client,'bob@example.test')
        assert 'Private role' not in client.get('/searches').text
    with Store(db) as store:
        assert store.settings(alice).model_dump_json()==before and store.settings(bob).model_dump_json()==other
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_an_active_generated_plan_stays_active_after_profile_edits(platform,payload,monkeypatch):
    import httpx
    from job_radar.platform import search_suggestions as suggestions
    from job_radar.platform.security import Vault
    from job_radar.platform.service import execute_run
    from test_search_suggestions import prepare,enqueue,response,source_factory
    db,key,alice,_=platform
    monkeypatch.setattr(suggestions,'FreehireClient',source_factory(payload,[]))
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(lambda _:response())) as client:
        prepare(store,key,alice);ident=enqueue(store,alice)
        assert execute_run(store,Vault(key),store.claim(),client=client)=='complete'
        suggestions.apply(store,alice,ident)
        settings=store.settings(alice);settings.target_roles='Platform ownership and infrastructure'
        store.save_settings(alice,settings)
        presented=suggestions.present(suggestions.get(store,alice,ident),settings)
        assert presented['current'] and presented['profile_changed'] and not presented['applied']
        before=settings.model_dump_json()
    with TestClient(create_app(db,key)) as client:
        sign_in(client);page=client.get('/searches')
        assert 'Your search is active.' in page.text and 'Your profile changed. Regenerate' in page.text
        assert 'Use this search</button>' not in page.text
        assert 'Backend roles' in summary(page.text) and 'open' not in advanced(page.text)
    with Store(db) as store:assert store.settings(alice).model_dump_json()==before
