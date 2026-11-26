"""Dedicated Tracking, linked saved evaluations and live shared notes."""
import os

import pytest
from browser_helpers import submit_native

from job_radar.platform import applications,notes,sessions
from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.models import Assessment,Finding
from job_radar.platform.results import save_evaluation
from job_radar.platform.store import Store
from test_application_tracker import state
from test_browser import dashboard_server
from test_dashboard import platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width,javascript',[(320,False),(1440,True)])
def test_application_workspace_keeps_notes_and_saved_evaluation_separate(browser_factory,browser_artifacts,platform,width,javascript):
    from playwright.sync_api import expect
    db,_,owner,_=platform
    with Store(db) as store:
        settings=store.settings(owner)
        job=dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        assessment=Assessment(summary='Saved evaluation for the original application.',findings=[Finding(criterion_id=c.id,value='met' if c.kind=='requirement' else 8 if c.kind=='rating' else None,confidence=.99) for c in settings.active_criteria()])
        save_evaluation(store,owner,job,evaluation_key(job,settings),assessment,settings)
        state(store,owner)
        application=applications.get(store,owner,1)
        notes.save_position_note_text(store,owner,1,'Prepare an example of backend ownership.')
        notes.save_company_note_text(store,owner,1,'Ask about engineering decisions.')
        token=sessions.issue(store,owner)
    with dashboard_server(platform) as origin:
        browser=browser_factory('chromium')
        context=browser.new_context(viewport={'width':width,'height':1000},java_script_enabled=javascript)
        context.add_cookies([{'name':'jr_session','value':token,'url':origin}])
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page()
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/tracking?view=applied&q=Backend')
        page.get_by_role('link',name='Senior Backend Engineer',exact=True).click()
        expect(page.locator('.application-workspace')).to_be_visible()
        assert '/tracking/'+str(application['id']) in page.url
        expect(page.get_by_role('heading',name='Posting summary',exact=True)).to_have_count(0)
        expect(page.get_by_role('heading',name='Next action',exact=True)).to_have_count(0)
        expect(page.get_by_role('heading',name='Activity',exact=True)).to_have_count(0)
        expect(page.get_by_label('Application note',exact=True)).to_be_visible()
        expect(page.get_by_label('Private notes',exact=True)).to_have_value('Prepare an example of backend ownership.')
        expect(page.get_by_label('Company note',exact=True)).to_have_value('Ask about engineering decisions.')
        page.get_by_label('Application note',exact=True).fill('Recruiter screening scheduled for Tuesday.')
        if javascript:
            app_note=page.get_by_label('Application note',exact=True)
            before_h=app_note.bounding_box()['height']
            long_text='\n'.join(f'Round {i}: notes about architecture and team.' for i in range(1,16))
            app_note.fill(long_text)
            assert app_note.bounding_box()['height']>before_h
            assert app_note.evaluate('e=>e.scrollHeight<=e.clientHeight+2')
            app_note.fill('Recruiter screening scheduled for Tuesday.')
            app_note.blur()
            expect(page.locator('#application-notes [data-note-status]')).to_have_text('Saved')
        else:submit_native(page,page.get_by_role('button',name='Save application note',exact=True))
        page.get_by_label('Company note',exact=True).fill('Shared note updated in Tracking.')
        if javascript:
            page.get_by_label('Company note',exact=True).blur()
            expect(page.locator('#company-notes [data-note-status]')).to_have_text('Saved')
        else:submit_native(page,page.get_by_role('button',name='Save company note',exact=True))
        assert '/tracking/'+str(application['id']) in page.url
        if javascript:
            # Stage pills update in place without a full page reload.
            page.evaluate('window.__noStageReload=1')
            page.locator('.stage-pills').get_by_role('button',name='Screening',exact=True).click()
            expect(page.locator('.stage-pills [aria-current=step]')).to_have_text('Screening')
            assert page.evaluate('window.__noStageReload')==1
            page.locator('.stage-pills').get_by_role('button',name='Applied',exact=True).click()
            expect(page.locator('.stage-pills [aria-current=step]')).to_have_text('Applied')
            assert page.evaluate('window.__noStageReload')==1
            # Close application opens a modal popup without shifting the action button row.
            before_box=page.locator('.application-controls').bounding_box()
            page.locator('.application-controls').get_by_role('button',name='Close application',exact=True).click()
            close_dialog=page.locator('#close-application-dialog')
            expect(close_dialog).to_be_visible()
            after_box=page.locator('.application-controls').bounding_box()
            assert abs(before_box['height']-after_box['height'])<2
            close_dialog.get_by_role('button',name='Cancel',exact=True).click()
            expect(close_dialog).to_be_hidden()
            # History lives flat under Application details with edit + confirmed delete.
            page.locator('details.application-maintenance > summary').click()
            # Clicking date text edits text without opening popover; clicking empty space or calendar button opens popover.
            applied_input=page.get_by_label('Applied on',exact=True)
            popover=page.locator('.date-popover')
            applied_input.click(position={'x':24,'y':20})
            expect(popover).to_be_hidden()
            page.locator('.date-toggle').first.click()
            expect(popover).to_be_visible()
            popover.get_by_role('button',name='Today',exact=True).click()
            expect(popover).to_be_hidden()
            assert applied_input.input_value()==applications.today()
            page.locator('.history-item-edit > summary').first.click()
            page.locator('.history-item-edit textarea[name="note"]').first.fill('Initial application note in history')
            submit_native(page,page.locator('.history-item-edit').get_by_role('button',name='Save entry',exact=True).first)
            page.locator('details.application-maintenance > summary').click()
            expect(page.locator('.application-timeline')).to_contain_text('Initial application note in history')
            page.locator('.history-item-actions').get_by_role('button',name='Delete',exact=True).first.click()
            remove_dialog=page.locator('#remove-dialog')
            expect(remove_dialog).to_be_visible()
            submit_native(page,remove_dialog.get_by_role('button',name='Delete entry',exact=True))
            page.locator('details.application-maintenance > summary').click()
            expect(page.get_by_role('heading',name='History · 2',exact=True)).to_be_visible()
        page.get_by_role('link',name='Evaluation at application · 8.0/10 →',exact=True).click()
        expect(page.get_by_text('Saved evaluation for the original application.',exact=True)).to_be_visible()
        expect(page.get_by_text('Evaluation saved for this application. Match when applied: 8.0/10.',exact=True)).to_be_visible()
        page.get_by_role('link',name='← Application',exact=True).click()
        expect(page.get_by_label('Application note',exact=True)).to_have_value('Recruiter screening scheduled for Tuesday.')
        expect(page.get_by_label('Company note',exact=True)).to_have_value('Shared note updated in Tracking.')
        for scale in ['100%','200%']:
            page.evaluate('scale=>document.documentElement.style.fontSize=scale',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,scale)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(browser_artifacts/f'tracking-workspace-{width}-{javascript}.png'),full_page=True)
        expect(page.get_by_role('link',name='Posting evaluation →',exact=True)).to_have_count(0)
        page.goto(origin+'/jobs/1')
        expect(page.get_by_label('Company note',exact=True)).to_have_value('Shared note updated in Tracking.')
        expect(page.get_by_role('link',name='Open application →',exact=True)).to_be_visible()
        expect(page.get_by_role('heading',name='Activity',exact=True)).to_have_count(0)
        assert not errors,errors
    with Store(db) as store:
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
