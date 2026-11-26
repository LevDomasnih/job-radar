"""Owner-scoped application workspaces, shared notes, saved evaluations and migration."""
import json
import sqlite3
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from job_radar.platform import account_deletion, applications, notes
from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.results import save_evaluation
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import application_url,destination
from test_dashboard import platform,sign_in,create_platform
from test_application_tracker import state,change,past
from test_manual_applications import fields


def note_fields(card,text,csrf):
    return {'csrf':csrf,'text':text,'notes_hash':card['notes_hash'],'note_target':card['target']}


def cards(store,owner,record):
    return {n['scope']:n for n in notes.application_note_cards(store,owner,record)}


@pytest.mark.parametrize('manual',[False,True])
def test_next_stage_action_and_required_closure_reason(platform,manual):
    db,key,owner,other=platform
    with Store(db) as store:
        if manual:
            with store.transaction():
                record,_=applications.create_manual(store,owner,fields(stage='applied',applied_on=past(3)))
        else:
            state(store,owner)
            record=applications.get(store,owner,1)
        target='/tracking/'+str(record['id'])

    def read():
        with Store(db) as store:
            return applications.get_by_id(store,owner,record['id'],history=True)

    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get(target).text
        status=page.split('<section class="application-progress"')[1].split('</section>')[0]
        actions=page.split('<section class="application-actions"')[1].split('</section>')[0]
        assert 'Proceed to Screening' in actions and 'Close application' in actions
        assert '<form' not in status and '<select name="stage"' not in actions
        assert '<select name="outcome" aria-label="Reason" required>' in actions and 'Choose a reason' in actions
        assert 'Note (optional)' in actions and 'offer_accepted' not in actions
        before=read()
        base={'csrf':csrf,'revision':before['revision'],'application_key':applications.record_key(before),'action':'advance','stage':'screening'}
        assert web.post(target,data=base|{'csrf':'wrong'}).status_code==403
        assert web.post(target,data=base,headers={'origin':'https://attacker.example'}).status_code==403
        assert web.post(target,data=base|{'stage':'offer'}).status_code==409
        assert read()==before
        response=web.post(target,data=base)
        assert response.status_code==200 and 'Proceed to Interviewing' in response.text
        current=read()
        assert current['stage']=='screening'
        assert current['milestones']['screening']==applications.today()
        assert current['events'][0]['action']=='progress'
        assert web.post(target,data=base).status_code==409
        assert read()==current
        for destination in ('interviewing','offer'):
            response=web.post(target,data=base|{'revision':current['revision'],'stage':destination})
            assert response.status_code==200
            current=read()
        assert 'Proceed to ' not in response.text
        assert 'offer_accepted' in response.text and set(current['milestones'])==set(applications.ORDER)
        assert web.post(target,data=base|{'revision':current['revision'],'stage':'offer'}).status_code==409
        assert read()==current
        close=base|{'revision':current['revision'],'action':'close','stage':'offer','reason':'Team <paused> hiring'}
        response=web.post(target,data=close)
        assert response.status_code==400 and 'Choose a reason for closing' in response.text
        assert 'Team &lt;paused&gt; hiring' in response.text and read()==current
        response=web.post(target,data=close|{'outcome':'rejected'})
        assert response.status_code==200 and 'Reopen application' in response.text
        closed=read()
        assert closed['stage']=='offer' and closed['outcome']=='rejected'
        assert closed['closed_on']==applications.today()
        assert closed['closure_reason']=='Team <paused> hiring'
        assert closed['events'][0]['note']==closed['closure_reason']
        assert closed['milestones']==current['milestones']
        assert web.post(target,data=base|{'revision':closed['revision']}).status_code==409
        assert read()==closed
        assert web.post(target,data=close|{'revision':closed['revision'],'outcome':'withdrawn','reason':''}).status_code==200
        assert read()['closure_reason']==''
        assert web.post(target,data=base|{'csrf':sign_in(web,'bob@example.test')}).status_code==404
    with Store(db) as store:
        assert applications.get_by_id(store,other,record['id']) is None
        for table in ('app_runs','usage_ledger','deliveries','email_deliveries'):
            assert not store.db.execute('SELECT 1 FROM '+table).fetchone()


def test_editing_unknown_closure_date_does_not_invent_a_date(platform):
    db,key,owner,_=platform
    with Store(db) as store:
        state(store,owner)
        record=change(store,owner,'close',stage='applied',outcome='ghosted',closed_on='')
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        response=web.post('/tracking/1',data={'csrf':csrf,'revision':record['revision'],'action':'close','stage':'applied','outcome':'withdrawn','reason':'I stopped pursuing it'})
        assert response.status_code==200
    with Store(db) as store:
        record=applications.get_by_id(store,owner,1,history=True)
        assert record['closed_on'] is None and record['events'][0]['occurred_on'] is None
        assert record['outcome']=='withdrawn'


def test_source_application_has_own_workspace_and_live_shared_notes(platform):
    db,key,owner,other=platform
    with Store(db) as store:
        state(store,owner)
        record=applications.get_by_id(store,owner,1)
        notes.save_position_note_text(store,owner,1,'Existing position note')
        notes.save_company_note_text(store,owner,1,'Existing company note')
        original=cards(store,owner,record)
        before=[tuple(r) for r in store.db.execute('SELECT * FROM applications')]
    target=application_url(record,'/tracking?view=active&q=backend')
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        response=web.get(target)
        assert response.status_code==200 and response.url.path=='/tracking/1'
        assert 'Existing position note' in response.text and 'Existing company note' in response.text
        assert 'Ratings &amp; supporting evidence' not in response.text
        assert 'No evaluation captured at application' in response.text
        assert 'href="/tracking?view=active&amp;q=backend"' in response.text
        assert destination(target)==target
        for scope,text in [('position','Updated shared position note'),('company','Updated shared company note')]:
            data=note_fields(original[scope],text,csrf)|{'return_to':target}
            assert web.post('/tracking/1/notes/'+scope,data=data,headers={'origin':'https://attacker.example'}).status_code==403
            assert web.post('/tracking/1/notes/'+scope,data=data|{'csrf':'bad'}).status_code==403
            saved=web.post('/tracking/1/notes/'+scope,data=data,follow_redirects=False)
            assert saved.status_code==303 and saved.headers['location']==target+'#'+scope+'-notes'
            assert text in web.get('/jobs/1').text
            assert web.post('/tracking/1/notes/'+scope,data=data).status_code==409
        posting=web.get('/jobs/1').text
        assert 'Open application' in posting and 'id="application-next-heading"' not in posting
        assert web.get('/tracking/1/evaluation').status_code==404
        sign_in(web,'bob@example.test')
        assert web.get(target).status_code==404
        assert web.get('/tracking/1/evaluation').status_code==404
    with Store(db) as store:
        assert [tuple(r) for r in store.db.execute('SELECT * FROM applications')]==before
        assert not notes.company_note_text(store,other,1)['text']
        for table in ('usage_ledger','app_runs','deliveries','email_deliveries'):
            assert not store.db.execute('SELECT 1 FROM '+table).fetchone()


def test_saved_evaluation_and_match_are_linked_without_current_rescoring(platform):
    db,key,owner,other=platform
    with Store(db) as store:
        settings=store.settings(owner)
        job=dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        assessment=Assessment(summary='Original evaluation',findings=[Finding(criterion_id=c.id,value='met' if c.kind=='requirement' else 8 if c.kind=='rating' else None,confidence=.99) for c in settings.active_criteria()])
        save_evaluation(store,owner,job,evaluation_key(job,settings),assessment,settings)
        state(store,owner)
        record=applications.get(store,owner,1)
        assert record['match_at_apply']==8 and record['evaluation_id']
        with store.transaction():
            store.db.execute('UPDATE user_jobs SET overrides_json=? WHERE user_id=? AND job_id=1',(json.dumps({'technical_fit':1}),owner))
        original=[tuple(r) for r in store.db.execute('SELECT * FROM evaluations')]
    with TestClient(create_app(db,key)) as web:
        sign_in(web)
        page=web.get(application_url(record,'/tracking?view=active&q=backend'))
        assert 'Evaluation at application · 8.0/10' in page.text
        saved=web.get('/tracking/'+str(record['id'])+'/evaluation?'+urlencode({'from':'/tracking?view=active&q=backend'}))
        assert 'Original evaluation' in saved.text and 'Match when applied: 8.0/10' in saved.text
        assert 'from=%2Ftracking%3Fview%3Dactive%26q%3Dbackend' in saved.text
        assert '/runs' not in saved.text.split('Technical export')[-1].split('</details>')[0]
        sign_in(web,'bob@example.test')
        assert web.get('/tracking/'+str(record['id'])+'/evaluation').status_code==404
    with Store(db) as store:
        assert [tuple(r) for r in store.db.execute('SELECT * FROM evaluations')]==original
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_manual_company_notes_share_only_after_explicit_selection_and_reject_stale_target(platform):
    db,key,owner,other=platform
    with Store(db) as store:
        first,_=applications.create_manual(store,owner,fields(url=''))
        second,_=applications.create_manual(store,owner,fields(url=''))
        foreign,_=applications.create_manual(store,other,fields(url=''))
        first_cards=cards(store,owner,first)
        second_cards=cards(store,owner,second)
        foreign_cards=cards(store,other,foreign)
        assert first_cards['company']['target']!=second_cards['company']['target']
        public=[tuple(r) for r in store.db.execute('SELECT * FROM companies')]
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        base='/tracking/'+str(second['id'])
        assert web.post(base,data={'csrf':csrf,'revision':second['revision'],'action':'company_notes','company_id':foreign_cards['company']['target'].split(':')[1]}).status_code==404
        response=web.post(base,data={'csrf':csrf,'revision':second['revision'],'action':'company_notes','company_id':first_cards['company']['target'].split(':')[1]})
        assert response.status_code==200
        # Both notes started empty: a hash alone cannot detect the changed company identity.
        stale=web.post(base+'/notes/company',data=note_fields(second_cards['company'],'Wrong target',csrf),headers={'accept':'application/json'})
        assert stale.status_code==409
        for scope,text in [('company','Shared private company note'),('position','Private application position note')]:
            response=web.post('/tracking/'+str(first['id'])+'/notes/'+scope,data=note_fields(first_cards[scope],text,csrf),headers={'accept':'application/json'})
            assert response.status_code==200 and response.json()['versions']
        page=web.get(base)
        assert 'Shared private company note' in page.text and 'Private application position note' not in page.text
        exported=web.get('/exports/notes').json()
        assert exported['manual_position_notes'][0]['text']=='Private application position note'
        assert 'Shared private company note' in json.dumps(exported['manual_company_notes'])
        assert 'Private application position note' in web.get('/export').text
        sign_in(web,'bob@example.test')
        assert web.get(base).status_code==404
        assert 'Shared private company note' not in web.get('/exports/notes').text
    with Store(db) as store:
        assert [tuple(r) for r in store.db.execute('SELECT * FROM companies')]==public
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        with pytest.raises(sqlite3.IntegrityError),store.transaction():
            store.db.execute('UPDATE manual_position_notes SET company_id=? WHERE user_id=? AND application_id=?',(foreign_cards['company']['target'].split(':')[1],owner,first['id']))


def test_followups_dates_closed_notes_and_revision_conflicts_remain_independent(platform):
    db,key,owner,_=platform
    with Store(db) as store:
        state(store,owner)
        record=change(store,owner,'followup',next_action='Call recruiter',follow_up_on=applications.today())
        record=change(store,owner,'dates',applied_on=past(2))
        assert record['next_action']=='Call recruiter' and record['follow_up_on']==applications.today()
        note=cards(store,owner,record)['position']
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        data={'csrf':csrf,'revision':record['revision'],'action':'progress','stage':'interviewing','stage_on':'2999-01-01'}
        invalid=web.post('/tracking/1',data=data)
        assert invalid.status_code==400 and '2999-01-01' in invalid.text and 'application-editor" open' in invalid.text
        valid=data|{'stage_on':applications.today()}
        assert web.post('/tracking/1',data=valid).status_code==200
        assert web.post('/tracking/1',data=valid).status_code==409
        with Store(db) as store:current=applications.get(store,owner,1)
        assert web.post('/tracking/1',data={'csrf':csrf,'revision':current['revision'],'action':'close','stage':'interviewing','outcome':'ghosted','closed_on':applications.today()}).status_code==200
        assert web.post('/tracking/1/notes/position',data=note_fields(note,'Visible after closing',csrf)).status_code==200
        closed=web.get('/tracking/1').text
        assert 'Visible after closing' in closed and 'Reopen application' in closed
        assert 'id="application-next-heading"' not in closed
        with Store(db) as store:current=applications.get(store,owner,1)
        assert web.post('/tracking/1',data={'csrf':csrf,'revision':current['revision'],'action':'followup','next_action':'Cannot change closed work'}).status_code==409


def test_manual_notes_erasure_and_application_deletion_preserve_shared_company_notes(platform):
    db,key,owner,other=platform
    with Store(db) as store:
        first,_=applications.create_manual(store,other,fields(url=''))
        second,_=applications.create_manual(store,other,fields(url=''))
        own,_=applications.create_manual(store,owner,fields(url=''))
        for record in (first,second,own):
            for card in cards(store,record['user_id'],record).values():
                with store.transaction():notes.save_application_note(store,record['user_id'],record,card['scope'],'Keep private',card['notes_hash'],card['target'])
        with store.transaction():applications.delete_record(store,other,first['id'],first['revision'])
        assert not store.db.execute('SELECT 1 FROM manual_position_notes WHERE application_id=?',(first['id'],)).fetchone()
        assert store.db.execute('SELECT 1 FROM manual_company_notes WHERE user_id=?',(other,)).fetchone()
        account_deletion.request(store,other)
        assert account_deletion.purge_one(store)
        for table in ('manual_company_notes','manual_position_notes','note_versions'):
            assert not store.db.execute('SELECT 1 FROM '+table+' WHERE user_id=?',(other,)).fetchone()
            assert store.db.execute('SELECT 1 FROM '+table+' WHERE user_id=?',(owner,)).fetchone()
        assert not store.db.execute('PRAGMA foreign_key_check').fetchone()


def test_upgrade_backfills_distinct_manual_note_identities_and_preserves_existing_history(tmp_path,row,monkeypatch):
    original_glob=Path.glob
    with monkeypatch.context() as older:
        older.setattr(Path,'glob',lambda path,pattern:(p for p in original_glob(path,pattern) if p.name not in {'011_tracking_workspace_notes.sql','012_application_notes.sql'}))
        db,key,owner,other=create_platform(tmp_path,row)
        with Store(db) as store,store.transaction():
            for _ in range(2):store.db.execute("INSERT INTO applications(user_id,manual_title,manual_company,created_at,updated_at) VALUES (?,'Engineer','Same company','before','before')",(owner,))
            notes.save_position_note_text(store,owner,1,'Existing note and version')
            previous=[tuple(r) for r in store.db.execute('SELECT * FROM note_versions')]
    with Store(db) as store:
        assert [tuple(r) for r in store.db.execute("SELECT * FROM note_versions WHERE scope='position'")]==previous
        identities=store.db.execute('SELECT company_id FROM manual_position_notes WHERE user_id=?',(owner,)).fetchall()
        assert len(identities)==2 and len({r[0] for r in identities})==2
        assert not store.db.execute('PRAGMA foreign_key_check').fetchone()
        before=[tuple(r) for r in store.db.execute('SELECT * FROM manual_position_notes')]
    with TestClient(create_app(db,key)) as web:
        sign_in(web)
        assert web.get('/tracking/1').status_code==200
    with Store(db) as store:assert [tuple(r) for r in store.db.execute('SELECT * FROM manual_position_notes')]==before


def test_deleted_manual_application_editor_cannot_write_to_a_reused_application_id(platform):
    db,_,owner,_=platform
    with Store(db) as store:
        first,_=applications.create_manual(store,owner,fields(url=''))
        stale=cards(store,owner,first)['position']
        with store.transaction():applications.delete_record(store,owner,first['id'],first['revision'])
        second,_=applications.create_manual(store,owner,fields(url='',title='Different application'))
        assert second['id']==first['id']
        with pytest.raises(applications.TrackerError,match='changed'),store.transaction():
            applications.update_by_id(store,owner,second['id'],first['revision'],'followup',
                                      {'application_key':applications.record_key(first),'next_action':'Stale application form'})
        with pytest.raises(applications.TrackerError,match='changed'),store.transaction():
            applications.delete_record(store,owner,second['id'],first['revision'],expected_key=applications.record_key(first))
        with pytest.raises(notes.NoteError,match='changed in another tab'),store.transaction():
            notes.save_application_note(store,owner,second,'position','Belongs to the deleted application',stale['notes_hash'],stale['target'])
        assert not notes.manual_notes(store,owner,second['id'])['position_text']
        assert applications.get_by_id(store,owner,second['id'])['next_action']==''


@pytest.mark.parametrize('company_id',['²','x','0','999999999999999999999999',None])
def test_invalid_manual_company_selection_is_rejected_without_changes(platform,company_id):
    db,_,owner,_=platform
    with Store(db) as store:
        record,_=applications.create_manual(store,owner,fields(url=''))
        before=notes.manual_notes(store,owner,record['id'])
        with pytest.raises(applications.TrackerError),store.transaction():
            applications.update_by_id(store,owner,record['id'],record['revision'],'company_notes',{'company_id':company_id})
        assert notes.manual_notes(store,owner,record['id'])==before
        assert applications.get_by_id(store,owner,record['id'])['revision']==record['revision']


def test_application_note_lifecycle_export_conflict_and_deletion_cascade(platform):
    db,key,owner,other=platform
    with Store(db) as store:
        state(store,owner)
        app_record=applications.get(store,owner,1)
        initial=cards(store,owner,app_record)
        assert {'application','position','company'}<=set(initial)
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        page=web.get(f"/tracking/{app_record['id']}").text
        assert 'id="close-application-dialog"' in page
        assert 'Next action' not in page
        assert 'Application note' in page
        saved=web.post(f"/tracking/{app_record['id']}/notes/application",
                       headers={'Accept':'application/json'},
                       data={'csrf':csrf,'text':'Recruiter call went well; system design next.',
                             'notes_hash':initial['application']['notes_hash'],
                             'note_target':initial['application']['target']})
        assert saved.status_code==200
        assert saved.json()['text']=='Recruiter call went well; system design next.'
        assert len(saved.json()['versions'])==1
        # Stale hash fails closed with 409
        conflict=web.post(f"/tracking/{app_record['id']}/notes/application",
                          headers={'Accept':'application/json'},
                          data={'csrf':csrf,'text':'Overwrite','notes_hash':initial['application']['notes_hash'],
                                'note_target':initial['application']['target']})
        assert conflict.status_code==409
        exported=web.get('/exports/notes').json()
        assert len(exported['application_notes'])==1
        assert exported['application_notes'][0]['text']=='Recruiter call went well; system design next.'
        # Other tenant cannot read or write this application note
        other_csrf=sign_in(web,'bob@example.test')
        assert web.post(f"/tracking/{app_record['id']}/notes/application",
                        data={'csrf':other_csrf,'text':'Foreign','notes_hash':saved.json()['notes_hash'],
                              'note_target':initial['application']['target']}).status_code==404
        assert 'Recruiter call went well' not in web.get('/exports/notes').text
    # Deleting the application cascades application_notes and erases its note_versions
    with Store(db) as store,store.transaction():
        current=applications.get_by_id(store,owner,app_record['id'])
        applications.delete_record(store,owner,app_record['id'],current['revision'],target_state='new')
        assert not store.db.execute('SELECT 1 FROM application_notes WHERE application_id=?',(app_record['id'],)).fetchone()
        assert not store.db.execute("SELECT 1 FROM note_versions WHERE scope='application' AND target_id=?",(app_record['id'],)).fetchone()


def test_history_entries_can_be_edited_and_deleted_with_owner_and_revision_checks(platform):
    db,key,owner,other=platform
    with Store(db) as store:
        state(store,owner)
        app_record=applications.get(store,owner,1,history=True)
        event_id=app_record['events'][0]['id']
    with TestClient(create_app(db,key)) as web:
        csrf=sign_in(web)
        with Store(db) as store:
            current=applications.get_by_id(store,owner,app_record['id'])
        # Edit event date and note
        res=web.post(f"/tracking/{app_record['id']}",
                     data={'csrf':csrf,'revision':current['revision'],'application_key':applications.record_key(current),
                           'action':'edit_event','event_id':str(event_id),'occurred_on':past(2),'note':'Applied via referral'},
                     follow_redirects=False)
        assert res.status_code==303
        with Store(db) as store:
            updated=applications.get_by_id(store,owner,app_record['id'],history=True)
            assert updated['revision']==current['revision']+1
            assert len(updated['events'])==1
            assert updated['events'][0]['occurred_on']==past(2)
            assert updated['events'][0]['note']=='Applied via referral'
        # Stale revision rejected
        stale=web.post(f"/tracking/{app_record['id']}",
                       data={'csrf':csrf,'revision':current['revision'],'application_key':applications.record_key(current),
                             'action':'delete_event','event_id':str(event_id)})
        assert stale.status_code==409
        # Cross-tenant delete rejected
        other_csrf=sign_in(web,'bob@example.test')
        assert web.post(f"/tracking/{app_record['id']}",
                        data={'csrf':other_csrf,'revision':updated['revision'],
                              'action':'delete_event','event_id':str(event_id)}).status_code==404
        # Owner delete removes history entry without changing current stage
        csrf=sign_in(web)
        deleted=web.post(f"/tracking/{app_record['id']}",
                         data={'csrf':csrf,'revision':updated['revision'],'application_key':applications.record_key(updated),
                               'action':'delete_event','event_id':str(event_id)},
                         follow_redirects=False)
        assert deleted.status_code==303
        with Store(db) as store:
            after=applications.get_by_id(store,owner,app_record['id'],history=True)
            assert after['event_count']==0
            assert after['stage']=='applied'
            assert after['revision']==updated['revision']+1
