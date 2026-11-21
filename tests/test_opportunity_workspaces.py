"""AI decisions, private shortlists and submitted applications remain independent."""
import html
import re
from urllib.parse import urlencode, urlsplit

from fastapi.testclient import TestClient
import pytest

from job_radar.platform import applications as tracker
from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.results import save_evaluation
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import destination, job_url
from test_application_tracker import state, change
from test_dashboard import platform, sign_in


def add_job(store, row, name):
    store.upsert(row | {'public_slug': name, 'title': name, 'content_hash': name}, 'S01')
    store.db.commit()
    return store.db.execute('SELECT id FROM jobs WHERE public_slug=?', (name,)).fetchone()[0]


def evaluate(store, owner, job_id, requirement='met', stage='complete'):
    settings=store.settings(owner)
    job=dict(store.db.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone())
    findings=[Finding(criterion_id=c.id,value=(requirement if c.id=='location' else 'met') if c.kind=='requirement' else 8 if c.kind=='rating' else c.options[0],confidence=.99,reason='Synthetic posting fixture.') for c in settings.active_criteria()]
    assessment=Assessment(provider='fixture',model='fixture',stage=stage,summary='The posting describes a synthetic engineering role.',findings=findings)
    save_evaluation(store,owner,job,evaluation_key(job,settings),assessment,settings)


def cards(response):
    return re.findall(r'class="job-title"[^>]*>([^<]+)</a>',response.text)


@pytest.fixture
def evaluated_pool(platform,row):
    db,_,alice,_=platform
    with Store(db) as store:
        settings=store.settings(alice);settings.auto_reject=True;store.save_settings(alice,settings)
        ids={name:add_job(store,row,name) for name in ['approved-role','review-role','mismatch-role','manual-role','stale-role','screened-role']}
        for name,requirement in [('approved-role','met'),('review-role','unknown'),('mismatch-role','unmet'),('stale-role','met')]:
            evaluate(store,alice,ids[name],requirement)
        evaluate(store,alice,ids['screened-role'],stage='screened')
        with store.db:store.db.execute('UPDATE jobs SET content_hash=? WHERE id=?',('changed-posting',ids['stale-role']))
        state(store,alice,ids['manual-role'],'want_to_apply')
        state(store,alice,ids['mismatch-role'],'ignore')
    return ids


def test_ai_tabs_use_current_results_and_processed_includes_all_position_activity(platform,evaluated_pool):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        assert cards(client.get('/?view=match'))==['approved-role']
        assert cards(client.get('/?view=review'))==['review-role']
        processed=client.get('/?view=processed')
        assert set(cards(processed))=={'approved-role','review-role','mismatch-role','manual-role','stale-role','screened-role'}
        assert all(label in processed.text for label in ['>Approved<','>Needs human review<','>Mismatch<'])
        assert 'stale-role' in cards(processed) and 'screened-role' in cards(processed)
        assert len(cards(client.get('/?view=all')))==7  # Includes ignored and unprocessed postings.
        shortlist_page = client.get('/matches')
        assert cards(shortlist_page)==['manual-role']
        assert 'Back to inbox' not in shortlist_page.text
        assert 'name="state" value="want_to_apply"' not in shortlist_page.text
        assert '>Mark applied</button>' in shortlist_page.text and '>Ignore</button>' in shortlist_page.text
        assert 'Back to inbox' not in processed.text
        assert 'Back to inbox' in client.get(f'/jobs/{evaluated_pool["manual-role"]}').text
        nav=re.search(r'<nav class="tabs opportunity-tabs".*?</nav>',processed.text,re.S)[0]
        assert all('>'+label+'</a>' in nav for label in ['Selected for you by AI','Needs human review','Processed','Ignored','All positions'])
        assert all('>'+label+'</a>' not in nav for label in ['Hybrid','Excluded','Applied','Ignore','Want to apply','New'])
    with Store(db) as store:
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
        assert not store.db.execute('SELECT 1 FROM user_jobs WHERE user_id=? AND job_id=?',(alice,evaluated_pool['approved-role'])).fetchone()


def test_manual_selection_applied_and_ignore_are_owner_scoped_and_preserve_tracker_history(platform,evaluated_pool):
    db,key,alice,bob=platform;job=evaluated_pool['approved-role']
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.post(f'/jobs/{job}/state',data={'state':'want_to_apply','expected':'new'}).status_code==403
        data={'csrf':csrf,'state':'want_to_apply','expected':'new','return_to':'/matches?view=want_to_apply','user_id':bob}
        assert client.post(f'/jobs/{job}/state',data=data).status_code==200
        assert 'approved-role' in cards(client.get('/matches'))
        data.update(state='applied',expected='want_to_apply',return_to='/matches?view=applied')
        assert client.post(f'/jobs/{job}/state',data=data).status_code==200
        assert re.findall(r'class="application-title"[^>]*>([^<]+)</a>',client.get('/tracking?view=applied').text)==['approved-role']
        assert str(job) in client.get('/tracking').text
        with Store(db) as store:
            record=dict(store.db.execute('SELECT * FROM applications WHERE user_id=? AND job_id=?',(alice,job)).fetchone())
        data.update(state='ignore',expected='applied',application_revision=record['revision'],return_to='/matches?view=ignore')
        assert client.post(f'/jobs/{job}/state',data=data).status_code==200
        assert 'approved-role' in cards(client.get('/matches?view=ignore'))
        assert 'approved-role' not in re.findall(r'class="application-title"[^>]*>([^<]+)</a>',client.get('/tracking?view=applied').text)
        assert f'data-application-job="{job}"' not in client.get('/tracking').text
        with Store(db) as store:
            record=store.db.execute('SELECT * FROM applications WHERE user_id=? AND job_id=?',(alice,job)).fetchone()
            assert not record['tracked'] and store.db.execute('SELECT 1 FROM application_events WHERE user_id=? AND application_id=?',(alice,record['id'])).fetchone()
        assert cards(client.get('/?view=match'))==['approved-role']  # Manual decisions do not rewrite AI results.
        sign_in(client,'bob@example.test')
        for view in ['want_to_apply','applied','ignore']:
            assert cards(client.get('/matches?view='+view))==[]
        assert f'data-application-job="{job}"' not in client.get('/tracking').text


def test_detail_context_survives_notes_and_application_progress_without_open_redirects(platform,evaluated_pool):
    db,key,alice,_=platform;job=evaluated_pool['manual-role'];origin='/matches?view=want_to_apply&q=manual&sort=newest'
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        target=job_url(job,origin)
        page=client.get(target)
        assert html.unescape(re.search(r'class="back-link" href="([^"]+)"',page.text)[1])==origin
        assert re.search(r'href="/matches" class="selected"',page.text)
        page=client.post(f'/jobs/{job}',data={'csrf':csrf,'state':'want_to_apply','expected':'want_to_apply','notes':'Private preserved context','return_to':target})
        assert page.status_code==200 and html.unescape(re.search(r'class="back-link" href="([^"]+)"',page.text)[1])==origin
        state_data={'csrf':csrf,'state':'applied','expected':'want_to_apply','return_to':target}
        client.post(f'/jobs/{job}/state',data=state_data)
        with Store(db) as store:revision=store.db.execute('SELECT revision FROM applications WHERE user_id=? AND job_id=?',(alice,job)).fetchone()[0]
        track_target=job_url(job,'/tracking?view=active')
        result=client.post(f'/jobs/{job}/application',data={'csrf':csrf,'revision':revision,'action':'progress','stage':'screening','return_to':track_target})
        assert result.status_code==200
        assert html.unescape(re.search(r'class="back-link" href="([^"]+)"',result.text)[1])=='/tracking?view=active'
        for unsafe in ['https://evil.example/','//evil.example/','/jobs/999?from=/matches','/matches?user_id=other']:
            assert destination('/jobs/'+str(job)+'?'+urlencode({'from':unsafe}),'')==''
        redirected=client.post(f'/jobs/{job}',data={'csrf':csrf,'state':'applied','notes':'kept','return_to':'https://evil.example/'},follow_redirects=False)
        assert urlsplit(redirected.headers['location']).path==f'/jobs/{job}'


def test_legacy_personal_views_redirect_without_overwriting_inbox_context(platform):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.get('/?view=processed&q=backend').status_code==200
        with Store(db) as store:
            assert store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?',(alice,)).fetchone()[0]==''
        assert client.post('/navigation/context',data={'csrf':csrf,'destination':'/?view=processed&q=backend'}).status_code==200
        for old,current in [('saved','want_to_apply'),('applied','applied'),('dismissed','ignore')]:
            response=client.get('/?view='+old+'&q=backend',headers={'X-Job-Radar-Prefetch':'1'},follow_redirects=False)
            if current=='ignore':
                assert response.status_code==200 and '<h1>Inbox' in response.text
            else:
                assert response.status_code==303 and response.headers['location']==('/tracking?view=applied&q=backend' if current=='applied' else '/matches?view='+current+'&q=backend')
        client.get('/matches?view=applied')
        assert client.post('/navigation/context',data={'csrf':csrf,'destination':'/matches?view=ignore'}).status_code==200
        with Store(db) as store:
            assert store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?',(alice,)).fetchone()[0]=='view=processed&q=backend'
        with Store(db) as store,store.db:store.db.execute('UPDATE workspace_state SET inbox_query=? WHERE user_id=?',('view=want_to_apply',alice))
        response=client.get('/')
        assert urlsplit(str(response.url)).path=='/' and '<h1>Inbox' in response.text


def test_tracking_separates_outcomes_and_keeps_offer_decisions_and_other_closed_history(platform,row):
    db,key,alice,_=platform
    with Store(db) as store:
        ids={name:add_job(store,row,name) for name in ['progress-role','rejected-role','ghosted-role','offer-role','accepted-role','withdrawn-role']}
        for job in ids.values():state(store,alice,job)
        change(store,alice,'close',job=ids['rejected-role'],outcome='rejected',closed_on=tracker.today(),stage='applied')
        change(store,alice,'close',job=ids['ghosted-role'],outcome='ghosted',closed_on=tracker.today(),stage='applied')
        change(store,alice,'progress',job=ids['offer-role'],stage='offer')
        change(store,alice,'close',job=ids['accepted-role'],outcome='offer_accepted',closed_on=tracker.today(),stage='offer')
        change(store,alice,'close',job=ids['withdrawn-role'],outcome='withdrawn',closed_on=tracker.today(),stage='applied')
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        expected={'active':['progress-role'],'rejected':['rejected-role'],'ghosted':['ghosted-role'],'offer':['offer-role','accepted-role'],'closed':['rejected-role','ghosted-role','accepted-role','withdrawn-role']}
        for view,names in expected.items():
            response=client.get('/tracking?view='+view)
            assert response.status_code==200
            assert set(re.findall(r'class="application-title"[^>]*>([^<]+)',response.text))==set(names)
        assert 'Offer accepted' in client.get('/tracking?view=offer').text
        assert 'Application funnel' in client.get('/tracking?view=insights').text
        assert '<h1>Tracking' in client.get('/applications').text
        sign_in(client,'bob@example.test')
        assert 'data-application-job=' not in client.get('/tracking?view=closed').text
