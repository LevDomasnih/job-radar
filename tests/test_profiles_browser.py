from browser_helpers import submit_native
"""CV-first setup and independent enrichment on phones, desktop and native forms."""
import os

import pytest

from job_radar.platform import cv
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, empty_platform as platform
from test_cv_profiles import CV_TEXT, docx_bytes, parser


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript',[(320,'chromium',False),(375,'webkit',True),(1440,'chromium',True)])
def test_cv_setup_enrichment_private_replace_and_reflow(browser_factory, browser_artifacts, platform,parser,width,engine,javascript):
    from playwright.sync_api import expect
    db,key,alice,_=platform
    with Store(db) as store:
        store.save_settings(alice,Settings(background='',target_roles='',salary_min=0))
        with store.db:store.db.execute('INSERT OR REPLACE INTO workspace_state(user_id,setup_complete) VALUES (?,0)',(alice,))
    captures=browser_artifacts;captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        browser=browser_factory(engine)
        context=browser.new_context(viewport={'width':width,'height':900},java_script_enabled=javascript)
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test');page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True));expect(page).to_have_url(origin+'/how-it-works')
        page.get_by_role('link',name='Go to Overview',exact=False).click();expect(page).to_have_url(origin+'/overview')
        page.locator('[data-setup-part="cv"] a').click()
        expect(page).to_have_url(origin+'/preferences/cv')
        if javascript:expect(page.locator('[data-cv-submit]')).to_be_hidden()
        page.locator('.cv-panel').screenshot(path=str(captures/f'upload-empty-{width}.png'))
        if width==1440:
            transfer=page.evaluate_handle('data=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array(data)],"resume.docx",{type:"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}));return dt}',list(docx_bytes()))
            page.locator('[data-cv-drop]').dispatch_event('drop',{'dataTransfer':transfer})
        else:page.locator('[name="cv_file"]').set_input_files({'name':'resume.docx','mimeType':'application/octet-stream','buffer':docx_bytes()})
        if not javascript:page.get_by_role('button',name='Upload CV',exact=True).click()
        expect(page).to_have_url(origin+'/preferences/cv?saved=1')
        assert page.locator('.profile-tabs a').all_text_contents()==['CV','Target role','Additional experience','Additional skills','Additional education','Filtering notes']
        assert page.locator('.cv-panel.panel, .cv-panel .panel').count()==0
        assert page.locator('[name="cv_file"]').evaluate("e=>getComputedStyle(e).borderTopWidth")=='0px'
        expect(page.get_by_text('resume.docx',exact=True)).to_be_visible()
        page.get_by_text('Text used by AI',exact=True).click();expect(page.locator('.cv-text')).to_contain_text(CV_TEXT)
        page.locator('.cv-panel').screenshot(path=str(captures/f'cv-{width}.png'))
        for path,label,value in [
            ('target-role','Roles & work you want','Own backend and distributed systems.'),
            ('experience','Additional experience','Built additional event-driven platforms.'),
            ('skills','Additional skills','Rust, Kafka, Kubernetes'),
            ('education','Additional education','Training in distributed systems, beyond my CV.'),
            ('filtering','Filtering notes','Avoid customer-facing consulting.'),
        ]:
            if javascript:page.evaluate('window.profileSidebar=document.querySelector(".sidebar")')
            page.locator('.profile-tabs a[href="/preferences/'+path+'"]').click()
            expect(page).to_have_url(origin+'/preferences/'+path)
            if javascript:assert page.evaluate('window.profileSidebar===document.querySelector(".sidebar")')
            page.get_by_label(label,exact=True).fill(value)
            assert page.locator('[name="current_title"]').count()==0
            assert page.locator('a.button[href="/searches#search-suggestions"]').count()==0
            submit_native(page, page.get_by_role('button',name='Save profile',exact=True))
            expect(page.get_by_text('Changes saved.',exact=True)).to_be_visible()
            expect(page.get_by_label(label,exact=True)).to_have_value(value)
            if path=='education':assert page.locator('main textarea').count()==1
            for scale in ('100%','200%'):
                page.evaluate('v=>document.documentElement.style.fontSize=v',scale)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(path,width,scale)
            page.evaluate('document.documentElement.style.fontSize="100%"')
            page.screenshot(path=str(captures/f'{path}-{width}.png'),full_page=True)
        page.locator('.profile-tabs a[href="/preferences/cv"]').click()
        expect(page).to_have_url(origin+'/preferences/cv')
        for scale in ('100%','200%'):
            page.evaluate('v=>document.documentElement.style.fontSize=v',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),('cv',width,scale)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        with Store(db) as store:
            before=cv.metadata(store,alice)
            settings=store.settings(alice)
            assert settings.snapshot_version==1 and cv.text(settings,Vault(key),alice)==CV_TEXT
            assert settings.additional_skills=='Rust, Kafka, Kubernetes'
            assert settings.background=='Built additional event-driven platforms.'
            assert settings.filtering_notes=='Avoid customer-facing consulting.'
            assert store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?',(alice,)).fetchone()[0]==1
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        if javascript:
            page.locator('[name="cv_file"]').set_input_files({'name':'unsafe.exe','mimeType':'application/octet-stream','buffer':b'invalid'})
            expect(page.locator('[data-cv-status]')).to_have_text('Choose a PDF or DOCX file.')
            page.locator('[name="cv_file"]').set_input_files([])
            expect(page.locator('[data-cv-status]')).to_be_empty()
        page.locator('[name="cv_file"]').set_input_files({'name':'broken.pdf','mimeType':'application/pdf','buffer':b'not a valid PDF'})
        if not javascript:page.get_by_role('button',name='Replace CV',exact=True).click()
        expect(page.get_by_role('alert')).to_be_visible();expect(page.get_by_text('resume.docx',exact=True)).to_be_visible()
        with Store(db) as store:assert cv.metadata(store,alice)==before
        page.wait_for_load_state('load')
        page.locator('[name="cv_file"]').set_input_files({'name':'updated.docx','mimeType':'application/octet-stream','buffer':docx_bytes(CV_TEXT+' Added synthetic experience.')})
        if not javascript:page.get_by_role('button',name='Replace CV',exact=True).click()
        expect(page.get_by_text('updated.docx',exact=True)).to_be_visible()
        with Store(db) as store:
            assert cv.metadata(store,alice)['revision']!=before['revision']
            assert 'Added synthetic experience.' in cv.text(store.settings(alice),Vault(key),alice)
        assert not errors
