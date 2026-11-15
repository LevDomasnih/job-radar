"""Notes are private annotations at every stage, with no automation side effects."""
import json
import re

from fastapi.testclient import TestClient

from job_radar.platform import applications, companies, notes
from job_radar.platform.evaluation import evaluation_key, screening_key
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import destination, job_url
from test_dashboard import platform, sign_in


def test_company_notes_are_private_lists_with_revision_csrf_and_safe_returns(platform):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as client:
        assert client.get('/position-notes',follow_redirects=False).status_code==303
        csrf=sign_in(client)
        assert 'No company notes yet.' in client.get('/companies').text
        assert 'class="position-row"' not in client.get('/companies').text
        assert client.post('/companies/1/notes',data={'text':'first'}).status_code==403
        data={'csrf':csrf,'text':'<script>private fact</script>','user_id':bob,'return_to':job_url(1,'/position-notes?q=private')}
        assert client.post('/companies/1/notes',data=data,headers={'origin':'https://evil.example'}).status_code==403
        response=client.post('/companies/1/notes',data=data,follow_redirects=False)
        assert response.status_code==303 and response.headers['location'].startswith('/jobs/1?from=')
        assert '&lt;script&gt;private fact&lt;/script&gt;' in client.get('/jobs/1').text
        assert '<script>private fact' not in client.get('/companies/1').text
        assert 'Acme' in client.get('/companies?q=private').text
        assert client.post('/companies/1/notes',data={'csrf':csrf,'text':'second fact','return_to':'https://evil.example/'}).headers['content-type'].startswith('text/html')
        with Store(db) as store:
            entries=notes.company_notes(store,alice,1)
            assert len(entries)==2 and notes.company_notes(store,bob,1)==[]
            first=next(n for n in entries if n['text'].startswith('<script>'))
        edit={'csrf':csrf,'revision':first['revision'],'text':'Edited fact'}
        path=f"/companies/1/notes/{first['id']}"
        assert client.post(path,data=edit).status_code==200
        assert client.post(path,data=edit|{'text':'stale overwrite'}).status_code==409
        assert client.post(path,data=edit|{'action':'delete'}).status_code==409
        sign_in(client,'bob@example.test')
        assert 'Edited fact' not in client.get('/companies/1').text
        assert 'class="position-row"' not in client.get('/companies').text
        assert client.post(path,data=edit|{'csrf':sign_in(client,'bob@example.test'),'revision':'2','action':'delete'}).status_code==404
        csrf=sign_in(client)
        assert client.post(path,data={'csrf':csrf,'revision':'2','action':'delete'}).status_code==200
        assert 'Edited fact' not in client.get('/companies/1').text
        for text in ['', ' '*4, 'x'*20001]:
            assert client.post('/companies/1/notes',data={'csrf':csrf,'text':text}).status_code==400
        assert client.post('/companies/1/notes',data={'csrf':csrf,'action':'delete'}).status_code==400
        assert client.post('/companies/999999/notes',data={'csrf':csrf,'text':'hidden'}).status_code==404
        assert client.get('/export').json()[0]['company_notes'][0]['text']=='second fact'
        with Store(db) as store:
            with store.db:
                company=store.db.execute("INSERT INTO companies(source_name,updated_at) VALUES ('No positions here','2026-11-15')").lastrowid
            note=notes.save(store,alice,company,'A private standalone note')
        response=client.post(f'/companies/{company}/notes/{note}',data={'csrf':csrf,'revision':'1','action':'delete'},follow_redirects=False)
        assert response.status_code==303 and response.headers['location']=='/companies?saved=1'


def test_position_and_company_notes_work_at_every_stage_without_changing_ai_or_state(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        job=dict(store.db.execute('SELECT * FROM jobs').fetchone());settings=store.settings(alice)
        keys=(evaluation_key(job,settings,[]),screening_key(job,settings,[]))
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        for state in ['new','want_to_apply','applied','ignore']:
            page=client.get('/jobs/1')
            proof=re.search(r'name="notes_hash" value="([^"]+)"',page.text)[1]
            assert client.post('/jobs/1',data={'csrf':csrf,'state':state,'notes':'Position fact '+state,'notes_hash':proof}).status_code==200
            assert client.post('/companies/1/notes',data={'csrf':csrf,'text':'Company fact '+state,'return_to':'/jobs/1'}).status_code==200
            assert 'Position fact '+state in client.get('/position-notes?q=fact').text
            assert 'Company fact '+state in client.get('/jobs/1').text
            assert client.post('/jobs/1',data={'csrf':csrf,'state':'new','notes':'stale','notes_hash':proof}).status_code==409
            assert client.get('/export').json()[0]['state']==state
        assert 'Position fact ignore' not in client.get('/position-notes?q=unrelated').text
        sign_in(client,'bob@example.test')
        assert 'Position fact' not in client.get('/position-notes').text
        assert 'Company fact' not in client.get('/jobs/1').text
    with Store(db) as store:
        assert store.company_sources(alice,job['company'],1)==[]
        assert (evaluation_key(job,settings,[]),screening_key(job,settings,[]))==keys
        assert not store.db.execute('SELECT 1 FROM evaluations').fetchone()
        for table in ['app_runs','usage_ledger','deliveries','email_deliveries']:
            assert not store.db.execute('SELECT 1 FROM '+table).fetchone()


def test_upgrade_preserves_private_company_content_original_rows_and_credentials(platform):
    db,key,alice,bob=platform
    vault=Vault(key)
    with Store(db) as store:
        store.save_secret(alice,'openrouter','synthetic-private-key',vault)
        companies.save_marks(store,alice,1,companies.CompanyMarks(notes='old freeform',labels=['favourite'],ratings={'company_prestige':0}))
        companies.save_observation(store,1,alice,companies.Observation(field='description',text='Old private sourced description.',source_url='https://example.com/about'))
        companies.save_observation(store,1,None,companies.Observation(field='description',text='Public research must stay out.',source_url='https://example.com/public'))
        companies.save_product(store,1,bob,companies.Product(name='Private product',description='Old private product description.',source_url='https://example.com/product'))
        with store.db:
            store.db.execute('INSERT INTO company_evidence(user_id,company,text,source_url,observed_at) VALUES (?,?,?,?,?)',(alice,'Acme','Old legacy source','https://example.com/legacy','2026-11-01'))
            store.db.execute('DROP TABLE company_notes')
            store.db.execute("DELETE FROM schema_migrations WHERE version='028_simple_company_notes.sql'")
        originals={t:[tuple(r) for r in store.db.execute('SELECT * FROM '+t)] for t in ['company_marks','company_observations','company_products','company_evidence','user_secrets','users','user_settings']}
        before_key=key.read_bytes()
    with Store(db) as store:
        for table,rows in originals.items():assert [tuple(r) for r in store.db.execute('SELECT * FROM '+table)]==rows
        mine='\n'.join(n['text'] for n in notes.company_notes(store,alice))
        theirs='\n'.join(n['text'] for n in notes.company_notes(store,bob))
        assert all(text in mine for text in ['old freeform','favourite','company_prestige','Old private sourced description','Old legacy source'])
        assert 'Private product' not in mine and 'Private product' in theirs
        assert 'Public research' not in mine+theirs
        assert store.secret(alice,'openrouter',vault)=='synthetic-private-key' and key.read_bytes()==before_key
        assert not store.db.execute('PRAGMA foreign_key_check').fetchall()
    with Store(db) as store:assert len(notes.company_notes(store,alice))==3


def test_tracking_starts_with_all_applied_and_old_applied_links_redirect(platform):
    db,key,alice,_=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        client.post('/jobs/1/state',data={'csrf':csrf,'state':'applied','expected':'new'})
        page=client.get('/tracking')
        nav=re.search(r'<nav class="tabs" aria-label="Tracking views">(.*?)</nav>',page.text,re.S)[1]
        assert re.search(r'<a[^>]*>Applied',nav)
        assert nav.index('Applied')<nav.index('In progress') and 'application-title' in page.text
        for path in ['/?view=applied','/matches?view=applied&q=backend']:
            response=client.get(path,follow_redirects=False)
            assert response.status_code==303 and response.headers['location'].startswith('/tracking?view=applied')
        assert '>Applied</a>' not in client.get('/matches').text
        assert '>Selected for you by AI</a>' in client.get('/?view=match').text
        assert 'data-navigation-group="notes"' in client.get('/position-notes').text
        assert destination('/jobs/1?from=https%3A%2F%2Fevil.example','')==''
        assert destination(job_url(1,'/companies/1'))==job_url(1,'/companies/1')


def test_account_erasure_removes_only_that_owners_new_notes(platform):
    from job_radar.platform import account_deletion
    db,_,alice,bob=platform
    with Store(db) as store:
        notes.save(store,alice,1,'Keep my note')
        notes.save(store,bob,1,'Erase my note')
        account_deletion.request(store,bob)
        assert account_deletion.purge_one(store)
        assert [n['text'] for n in notes.company_notes(store,alice)]==['Keep my note']
        assert notes.company_notes(store,bob)==[]
        assert not store.db.execute('PRAGMA foreign_key_check').fetchall()
