"""Controlled click-to-paint checks, hover churn and the real navigation fallback."""
from browser_helpers import reveal_navigation
import asyncio
from collections import defaultdict
import json
import os
from pathlib import Path
import statistics

import pytest

from job_radar.platform.models import fingerprint
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_browser import dashboard_server
from test_dashboard import platform
from test_workspace_navigation import browser_page


@pytest.mark.browser
@pytest.mark.benchmark
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline navigation benchmark')
def test_workspace_click_to_paint_with_232_jobs_and_45ms_request_latency(platform):
    from playwright.sync_api import expect, sync_playwright
    db,key,alice,_=platform
    with Store(db) as store:
        seed=dict(store.db.execute('SELECT * FROM jobs').fetchone())
        keys=set(seed)-{'id','first_seen_at','last_seen_at','last_updated_at'}
        seed={k:v for k,v in seed.items() if k in keys}
        seed['description']=('Build backend services with Python, Java and PostgreSQL. Own distributed systems, design APIs and review code. Work remotely from Germany. ' * 25)
        with store.db:
            for i in range(231):
                row=seed|{'public_slug':'performance-'+str(i),'company':'Synthetic employer '+str(i%26)}
                row['content_hash']=fingerprint(row)
                job_id,_=store.upsert(row,'S01')
                store.db.execute("INSERT INTO user_discoveries VALUES (?,?,'fixture')",(alice,job_id))
    app=create_app(db,key);calls=[]
    @app.middleware('http')
    async def latency(request,call_next):
        if request.headers.get('x-job-radar-navigation') or request.url.path=='/navigation/context':
            calls.append((request.url.path,request.headers.get('x-job-radar-prefetch','')))
            await asyncio.sleep(.045)
        return await call_next(request)
    with dashboard_server(platform,app=app) as origin,sync_playwright() as pw:
        browser,context,page=browser_page(lambda engine: getattr(pw,engine).launch(),origin,platform)
        page.evaluate('''() => {
          window.workspaceTimings = []; window.openingLabels = [];
          document.addEventListener('click', event => {
            if (event.target.closest('#main-navigation a')) window.switchStarted = performance.now();
          }, true);
          new MutationObserver(() => requestAnimationFrame(() => {
            if (window.switchStarted) {
              window.workspaceTimings.push({path: location.pathname, ms: performance.now()-window.switchStarted});
              window.switchStarted = 0;
            }
          })).observe(document.getElementById('main-content'),{childList:true});
          new MutationObserver(() => {
            const status = document.querySelector('[data-navigation-status]');
            if (!status.hidden && status.textContent.includes('Opening')) window.openingLabels.push(status.textContent);
          }).observe(document.querySelector('[data-navigation-status]'),{childList:true,attributes:true,subtree:true});
        }''')
        paths=['/overview','/companies','/preferences','/preferences/location','/preferences/compensation','/preferences/products','/weights','/criteria','/searches','/matches','/tracking','/connections','/runs','/']
        for _ in range(2):
            for path in paths:
                before=page.evaluate('workspaceTimings.length')
                page.locator('#main-navigation a[href="'+path+'"]').evaluate('a=>a.click()')
                page.wait_for_function('count=>workspaceTimings.length>count',arg=before)
                expect(page.locator('[data-navigation-status]')).to_be_hidden()
        timings=page.evaluate('workspaceTimings')
        assert not page.evaluate('openingLabels')
        by_path=defaultdict(list)
        for sample in timings:
            by_path[sample['path']].append(sample['ms'])
        assert set(by_path)==set(paths) and all(len(values)==2 for values in by_path.values()), by_path
        # Per-route best-of-2 catches real route regressions without failing on a single shared-runner GC/CPU pause.
        slow_routes={path: min(values) for path, values in by_path.items() if min(values)>=400}
        assert not slow_routes, slow_routes
        direct_median=statistics.median(sample['ms'] for sample in timings)
        assert direct_median<250, f'Direct navigation median {direct_median:.1f}ms >= 250ms: {timings}'
        assert all(sample['ms']<1200 for sample in timings), [sample for sample in timings if sample['ms']>=1200]
        # Traversing items faster than intentional hover must not start requests.
        before=len(calls)
        page.evaluate('''async () => {
          const links=[...document.querySelectorAll('#main-navigation a')].slice(1,7);
          for (const link of links) {
            link.dispatchEvent(new PointerEvent('pointerover',{bubbles:true}));
            await new Promise(resolve=>setTimeout(resolve,15));
            link.dispatchEvent(new PointerEvent('pointerout',{bubbles:true}));
          }
        }''')
        page.wait_for_timeout(160)
        assert len(calls)==before
        target=reveal_navigation(page, '/preferences')
        with page.expect_response(lambda response:response.url==origin+'/preferences' and response.request.headers.get('x-job-radar-prefetch')=='1'):
            target.hover()
        target.click()
        expect(page).to_have_url(origin+'/preferences')
        prefetched=[]
        prefetch_paths=['/overview','/companies','/criteria','/searches','/connections','/','/preferences']
        for _ in range(2):
            for path in prefetch_paths:
                target=reveal_navigation(page, path)
                with page.expect_response(lambda response:response.request.headers.get('x-job-radar-prefetch')=='1' and response.request.url==origin+path):
                    target.hover()
                page.wait_for_timeout(25)  # Let the complete unused response become available.
                direct_gets_before=sum(1 for req_path, prefetch in calls if req_path==path and prefetch!='1')
                before=page.evaluate('workspaceTimings.length')
                target.evaluate('a=>a.click()')
                page.wait_for_function('count=>workspaceTimings.length>count',arg=before)
                direct_gets_after=sum(1 for req_path, prefetch in calls if req_path==path and prefetch!='1')
                assert direct_gets_after==direct_gets_before, f'Prefetched click to {path} fell back to a direct HTML fetch'
                prefetched.append(page.evaluate('workspaceTimings.at(-1)'))
        prefetched_by_path=defaultdict(list)
        for sample in prefetched:
            prefetched_by_path[sample['path']].append(sample['ms'])
        slow_prefetched={path: min(values) for path, values in prefetched_by_path.items() if min(values)>=220}
        assert not slow_prefetched, slow_prefetched
        prefetch_median=statistics.median(sample['ms'] for sample in prefetched)
        assert prefetch_median<180, f'Prefetched navigation median {prefetch_median:.1f}ms >= 180ms: {prefetched}'
        assert all(sample['ms']<600 for sample in prefetched), [sample for sample in prefetched if sample['ms']>=600]
        report={'jobs':232,'simulated_request_latency_ms':45,'direct_median_ms':direct_median,
                'prefetched_median_ms':prefetch_median,'click_to_paint_ms':timings,
                'intent_prefetched_click_to_paint_ms':prefetched,'requests':len(calls)}
        Path('/tmp/job-radar-fast-navigation-browser.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
        browser.close()
