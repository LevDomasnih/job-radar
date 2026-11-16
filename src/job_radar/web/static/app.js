document.documentElement.classList.add('enhanced');
const menu = document.querySelector('[data-menu]');
menu?.addEventListener('click', () => {
  const open = menu.getAttribute('aria-expanded') !== 'true';
  menu.setAttribute('aria-expanded', String(open));
  document.getElementById(menu.getAttribute('aria-controls')).classList.toggle('open', open);
});

const dirtyForms = new Set();
const originals = new WeakMap();
const initialized = new WeakSet();
let editVersion = 0;
const editable = form => [...form.elements].filter(input => ['INPUT','SELECT','TEXTAREA'].includes(input.tagName) && input.type !== 'hidden' && !input.readOnly);
const valueOf = input => ['checkbox','radio'].includes(input.type) ? input.checked : input.value;
function registerForms() {
  document.querySelectorAll('form').forEach(form => {
    if (!originals.has(form)) originals.set(form, new Map(editable(form).map(input => [input, input.type === 'password' ? '' : valueOf(input)])));
  });
}
function trackForm(form) {
  if (!form) return;
  const original = originals.get(form);
  if (original && (editable(form).length !== original.size || editable(form).some(input => !original.has(input) || valueOf(input) !== original.get(input)))) dirtyForms.add(form);
  else dirtyForms.delete(form);
}
function initializeView() {
  registerForms();
  initializeLocations();
  document.querySelectorAll('[data-criterion-kind], [name="screening"], [data-application-outcome], [data-search-geography], [data-location-area]').forEach(select => {
    if (initialized.has(select)) return;
    initialized.add(select);
    const update = () => {
      if (select.matches('[data-search-geography]')) select.closest('.search-editor').querySelectorAll('[data-location-filter]').forEach(field => { field.hidden = field.dataset.locationFilter !== select.value; });
      if (select.matches('[data-location-area]')) select.closest('.location-rule').querySelectorAll('[data-area-field]').forEach(field => { field.hidden = field.dataset.areaField !== select.value; });
      if (select.matches('[data-criterion-kind]')) select.form.querySelectorAll('[data-kind-fields]').forEach(group => { group.hidden = group.dataset.kindFields !== select.value; });
      if (select.name === 'screening') document.querySelectorAll('[data-screening-details]').forEach(group => { group.hidden = select.value !== 'jev'; });
      if (select.matches('[data-application-outcome]') && ['offer_accepted','offer_declined'].includes(select.value)) select.form.querySelector('[data-closing-stage]').value = 'offer';
    };
    select.addEventListener('change', update); update();
  });
  document.querySelector('[role="alert"]')?.focus();
}
initializeView();

function initializeLocations() {
  document.querySelectorAll('[data-location-editor]').forEach(editor => {
    if (initialized.has(editor)) return;
    initialized.add(editor);
    const form = editor.closest('form');
    const container = editor.querySelector('[data-office-rows]');
    const update = () => {
      const base = [form.elements.base_city.value.trim(), form.elements.country.value.trim()].filter(Boolean).join(', ');
      const parts = form.elements.remote_enabled.checked ? ['Remote from ' + (base || 'your base location')] : [];
      for (const [mode, label] of [['hybrid','Hybrid'],['onsite','Office']]) {
        const places = [...container.querySelectorAll('[data-office-row]')].filter(row => row.querySelector(`[name$="_${mode}"]`).checked).map(row => row.querySelector('[data-place-input]').value.trim()).filter(Boolean);
        if (places.length) parts.push(label + ' in ' + places.join('; '));
      }
      if (form.elements.remote_enabled.checked && form.elements.remote_excluded_countries.value.trim()) parts.push('Remote country exclusions: ' + form.elements.remote_excluded_countries.value.trim());
      editor.querySelector('[data-location-summary]').textContent = parts.length ? parts.join('. ') + '.' : 'Choose remote work or at least one office place.';
      editor.querySelector('[data-office-add]').disabled = container.children.length >= 100;
    };
    const reindex = () => {
      [...container.children].forEach((row, i) => {
        row.querySelectorAll('input').forEach(input => {input.name = input.name.replace(/office_(?:\d+|__index__)_/, 'office_' + i + '_');});
        row.querySelector('datalist').id = 'office-choices-' + i;
        row.querySelector('[data-place-input]').setAttribute('list', 'office-choices-' + i);
        row.querySelector('[data-office-remove]').value = 'remove_office:' + i;
      });
      form.elements.office_count.value = container.children.length;
    };
    editor.addEventListener('click', event => {
      const add = event.target.closest('[data-office-add]');
      const remove = event.target.closest('[data-office-remove]');
      if (!add && !remove) return;
      event.preventDefault();
      if (add && container.children.length < 100) container.append(editor.querySelector('[data-office-template]').content.firstElementChild.cloneNode(true));
      if (remove) remove.closest('[data-office-row]').remove();
      reindex(); initializeLocations(); update();
      trackForm(form); editVersion++;
      if (add) container.lastElementChild?.querySelector('input').focus();
      else editor.querySelector('[data-office-add]').focus();
    });
    editor.addEventListener('input', update); editor.addEventListener('change', update);
    update();
  });
  document.querySelectorAll('[data-place-input]').forEach(input => {
    if (initialized.has(input)) return;
    initialized.add(input);
    const list = document.getElementById(input.getAttribute('list'));
    const choices = [...list.options].map(option => option.value);
    let timer, controller;
    input.addEventListener('input', () => {
      clearTimeout(timer); controller?.abort();
      const last = input.value.lastIndexOf(';');
      const tail = input.value.slice(last + 1);
      const prefix = (last < 0 ? '' : input.value.slice(0, last + 1)) + (tail.match(/^\s*/)?.[0] || '');
      const term = tail.trim();
      const local = choices.filter(value => value.toLocaleLowerCase().startsWith(term.toLocaleLowerCase())).slice(0, 25);
      const fill = values => list.replaceChildren(...values.map(value => new Option(value, prefix + value)));
      fill(local);
      if (input.hasAttribute('data-countries-only') || term.length < 2 || term.length > 80 || /[,;·]/.test(term) || choices.some(value => value.toLocaleLowerCase() === term.toLocaleLowerCase())) return;
      timer = setTimeout(async () => {
        controller = new AbortController();
        const active = controller;
        try {
          const response = await fetch('/locations/suggest?q=' + encodeURIComponent(term), {signal: active.signal, credentials: 'same-origin', cache: 'no-store'});
          const value = await response.json();
          if (active.signal.aborted || !input.isConnected || !Array.isArray(value.cities)) return;
          fill([...new Set([...local, ...value.cities.filter(item => typeof item === 'string')])]);
        } catch (_) { /* Country choices and manual city entry stay usable. */ }
      }, 250);
    });
  });
}

function validateCV(input) {
  const status = input.form?.querySelector('[data-cv-status]');
  const file = input.files?.[0];
  const error = input.files?.length > 1 ? 'Choose one CV at a time.' : file && !/\.(pdf|docx)$/i.test(file.name) ? 'Choose a PDF or DOCX file.' : file && file.size > 5 * 1024 * 1024 ? 'Keep your CV below 5 MiB.' : '';
  input.setCustomValidity(error);
  if (status) status.textContent = error;
}
document.addEventListener('dragover', event => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  const zone = event.target.closest('[data-cv-drop]');
  event.dataTransfer.dropEffect = zone ? 'copy' : 'none';
  zone?.classList.add('dragging');
});
document.addEventListener('dragleave', event => event.target.closest('[data-cv-drop]')?.classList.remove('dragging'));
document.addEventListener('drop', event => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  const zone = event.target.closest('[data-cv-drop]');
  if (!zone) return;
  zone.classList.remove('dragging');
  const input = zone.querySelector('input[type="file"]');
  input.files = event.dataTransfer.files;
  input.dispatchEvent(new Event('change', {bubbles: true}));
});

document.addEventListener('click', async event => {
  const button = event.target.closest('[data-copy-target]');
  if (!button) return;
  const target = document.getElementById(button.dataset.copyTarget);
  if (!target) return;
  try {
    await navigator.clipboard.writeText(target.textContent);
    button.textContent = 'Copied';
  } catch (_) {
    const range = document.createRange(); range.selectNodeContents(target);
    const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
    button.textContent = 'Text selected — copy';
  }
});

document.addEventListener('input', event => {
  editVersion++;
  if (event.target.matches('[data-manual-destination]')) {
    const apply = event.target.form.querySelector('[name="update_destination"]');
    if (apply) apply.checked = true;
  }
  trackForm(event.target.form);
});
document.addEventListener('change', event => {
  editVersion++;
  trackForm(event.target.form);
  if (event.target.matches('[name="cv_file"]')) validateCV(event.target);
  if (event.target.matches('[data-destination-select]')) navigate(event.target.value);
});
let submitting = false;
document.addEventListener('submit', event => {
  const question = event.submitter?.dataset.confirm;
  if (question && !window.confirm(question)) { event.preventDefault(); return; }
  const form = event.target;
  const method = (event.submitter?.formMethod || form.method).toLowerCase();
  if (method === 'get') {
    const url = new URL(event.submitter?.getAttribute('formaction') || form.action, location.href);
    url.search = new URLSearchParams(new FormData(form)).toString();
    if (workspaceURL(url)) { event.preventDefault(); navigate(url, {ignoreForm: form}); return; }
  }
  if ([...dirtyForms].some(form => form !== event.target) && !window.confirm('Other unsaved changes on this page will be lost. Continue?')) { event.preventDefault(); return; }
  clearPrefetches(); submitting = true;
  if (form.matches('[data-cv-upload]')) {
    form.querySelector('[data-cv-status]').textContent = 'Processing CV…';
    form.querySelector('button').disabled = true;
  }
});
window.addEventListener('beforeunload', event => {
  if (dirtyForms.size && !submitting) { event.preventDefault(); event.returnValue = ''; }
});

// Keep normal URLs/forms as the fallback. Private HTML is never put in browser
// storage or HTTP cache; only an unconsumed, short-lived intent prefetch is held.
const owner = document.body.dataset.workspaceUser;
const uiVersion = document.querySelector('meta[name="job-radar-ui"]')?.content;
const status = document.querySelector('[data-navigation-status]');
const prefetches = new Map();
let prefetchTimer;
let navigationController;
let navigationSequence = 0;
let viewEpoch = 0;
let renderedURL = new URL(location.href);
let historyIndex = 0;
let restoringHistory = false;
let scrollTimer;
function workspaceURL(value) {
  const url = new URL(value, location.href);
  if (!owner || url.origin !== location.origin || url.username || url.password || url.href.length > 2400 || url.searchParams.has('reset')) return null;
  return /^(?:\/(?:companies(?:\/\d+)?|overview|searches|matches|tracking|applications|position-notes|preferences(?:\/(?:location|search|compensation|products|cv|experience|skills|target-role|education|filtering))?|weights|criteria|connections|account|setup|admin|jobs\/\d+(?:\/evaluations\/\d+\/view)?|runs(?:\/[0-9a-f-]{36})?)?)$/.test(url.pathname) ? url : null;
}
function route(url) { return url.pathname + url.search; }
function saveScroll() {
  if (owner) history.replaceState({...history.state, jrIndex: historyIndex, scroll: [scrollX, scrollY]}, '', location.href);
}
if (owner) { history.scrollRestoration = 'manual'; saveScroll(); }
window.addEventListener('scroll', () => {
  clearTimeout(scrollTimer);
  if (!navigationController) scrollTimer = setTimeout(saveScroll, 100);
}, {passive: true});
function clearPrefetches() {
  clearTimeout(prefetchTimer);
  for (const entry of prefetches.values()) { clearTimeout(entry.expiry); entry.controller.abort(); }
  prefetches.clear();
}
async function loadView(url, controller, prefetch = false) {
  const timer = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch(url, {signal: controller.signal, cache: 'no-store', headers: {'X-Job-Radar-Navigation': '1', ...(prefetch ? {'X-Job-Radar-Prefetch': '1'} : {})}});
    const actualURL = new URL(response.url);
    const canonical = response.headers.get('X-Job-Radar-URL');
    const finalURL = canonical ? workspaceURL(canonical) : actualURL;
    if (!finalURL || finalURL.origin !== actualURL.origin || finalURL.pathname !== actualURL.pathname) return {full: url.href};
    if (!response.ok || !response.headers.get('content-type')?.includes('text/html') || !workspaceURL(finalURL)) return {full: finalURL.origin === location.origin ? finalURL.href : url.href};
    return {html: await response.text(), url: finalURL};
  } finally { clearTimeout(timer); }
}
function prefetch(event) {
  const link = event.target.closest('a');
  if (!link?.hasAttribute('href') || !link.matches('#main-navigation a, .tabs a') || link.contains(event.relatedTarget) || dirtyForms.size || document.hidden || navigator.connection?.saveData) return;
  const url = workspaceURL(link.href);
  // Security/account screens and live run state are fetched fresh on selection.
  if (!url || !['/', '/matches', '/overview', '/searches', '/position-notes', '/companies', '/preferences', '/preferences/location', '/preferences/search', '/preferences/compensation', '/preferences/products', '/weights', '/criteria', '/connections'].includes(url.pathname) || route(url) === route(renderedURL)) return;
  const key = route(url), existing = prefetches.get(key);
  if (existing && performance.now() - existing.created < 5000) return;
  clearPrefetches();
  // Crossing several menu items must not start several expensive server reads.
  prefetchTimer = setTimeout(() => {
    if (dirtyForms.size || document.hidden) return;
    const controller = new AbortController();
    const entry = {controller, created: performance.now()};
    entry.promise = loadView(url, controller, true).catch(() => null);
    prefetches.set(key, entry);
    entry.expiry = setTimeout(() => { if (prefetches.get(key) === entry) { prefetches.delete(key); controller.abort(); } }, 5000);
  }, 120);
}
document.addEventListener('pointerover', prefetch);
document.addEventListener('focusin', prefetch);
for (const name of ['pointerout', 'focusout']) document.addEventListener(name, event => {
  const link = event.target.closest('a');
  if (link && !link.contains(event.relatedTarget)) clearTimeout(prefetchTimer);
});
function scrollView(url, position) {
  let fragment = url.hash.slice(1);
  try { fragment = decodeURIComponent(fragment); } catch (_) { /* Keep malformed fragments harmless. */ }
  const anchor = fragment && document.getElementById(fragment);
  if (anchor) anchor.scrollIntoView();
  else window.scrollTo(...(position || [0, 0]));
}
async function navigate(value, options = {}) {
  const url = workspaceURL(value);
  if (!url) { location.assign(value); return false; }
  if ([...dirtyForms].some(form => form !== options.ignoreForm) && !window.confirm('Unsaved changes on this page will be lost. Continue?')) {
    navigationSequence++; navigationController?.abort(); navigationController = null;
    document.getElementById('main-content').removeAttribute('aria-busy'); status.replaceChildren(); status.hidden = true;
    scheduleRefresh(); return false;
  }
  const acceptedEdits = editVersion;
  const sequence = ++navigationSequence;
  navigationController?.abort();
  refreshController?.abort(); clearTimeout(refreshTimer); clearTimeout(scrollTimer);
  if (!options.pop) saveScroll();
  const controller = new AbortController(); navigationController = controller;
  const main = document.getElementById('main-content');
  status.replaceChildren(); status.hidden = true;
  main.setAttribute('aria-busy', 'true');
  try {
    const entry = prefetches.get(route(url)); prefetches.delete(route(url)); clearPrefetches();
    if (entry) { clearTimeout(entry.expiry); controller.signal.addEventListener('abort', () => entry.controller.abort(), {once: true}); }
    const prefetched = entry && performance.now() - entry.created < 5000 ? await entry.promise : null;
    if (entry && !prefetched) entry.controller.abort();
    let result;
    if (prefetched && !prefetched.full) {
      // Validate the current cookie/CSRF identity before showing private prefetched
      // HTML. This also records a real visit and renews activity only on selection.
      const timer = setTimeout(() => controller.abort(), 10000);
      try {
        const proof = await fetch('/navigation/context', {method: 'POST', signal: controller.signal, cache: 'no-store',
          body: new URLSearchParams({csrf: document.querySelector('input[name="csrf"]').value, destination: route(prefetched.url)})});
        const context = proof.ok && proof.headers.get('content-type')?.includes('application/json') ? await proof.json() : null;
        result = context?.owner === owner && context?.ui === uiVersion ? prefetched : {full: url.href};
      } finally { clearTimeout(timer); }
    } else result = await loadView(url, controller);
    if (sequence !== navigationSequence || controller.signal.aborted) return true;
    if (result.full) { location.assign(result.full); return true; }
    const next = new DOMParser().parseFromString(result.html, 'text/html');
    const nextMain = next.getElementById('main-content');
    if (!nextMain || next.body.dataset.workspaceUser !== owner || next.querySelector('meta[name="job-radar-ui"]')?.content !== uiVersion) { location.assign(result.url.href); return true; }
    // A user can edit the current view while its replacement is in flight.
    if (editVersion !== acceptedEdits && [...dirtyForms].some(form => form !== options.ignoreForm) && !window.confirm('Unsaved changes on this page will be lost. Continue?')) {
      if (options.pop) { restoringHistory = true; history.go(historyIndex - options.index); }
      return false;
    }
    const target = new URL(result.url); target.hash = url.hash || target.hash;
    main.replaceChildren(...nextMain.childNodes);
    document.title = next.title;
    const breadcrumb = document.querySelector('.breadcrumb');
    if (breadcrumb) breadcrumb.textContent = next.querySelector('.breadcrumb')?.textContent || '';
    document.querySelectorAll('#main-navigation a').forEach(link => {
      const selected = [...next.querySelectorAll('#main-navigation a')].find(item => item.getAttribute('href') === link.getAttribute('href'))?.hasAttribute('aria-current');
      link.classList.toggle('selected', Boolean(selected));
      if (selected) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    document.querySelectorAll('[data-navigation-group]').forEach(group => {
      group.open = Boolean(next.querySelector(`[data-navigation-group="${group.dataset.navigationGroup}"]`)?.open);
    });
    if (options.pop) historyIndex = options.index;
    else history.pushState({jrIndex: ++historyIndex, scroll: [0, 0]}, '', target.href);
    renderedURL = target; viewEpoch++; dirtyForms.clear(); submitting = false;
    menu?.setAttribute('aria-expanded', 'false'); document.getElementById(menu?.getAttribute('aria-controls'))?.classList.remove('open');
    main.focus({preventScroll: true}); initializeView(); scrollView(target, options.scroll);
  } catch (error) {
    if (sequence !== navigationSequence || controller.signal.aborted && error.name === 'AbortError' && navigationController !== controller) return true;
    status.textContent = 'Couldn’t open this view. Your current page is still here. ';
    const retry = document.createElement('a'); retry.href = url.href; retry.textContent = 'Try again'; status.append(retry); status.hidden = false;
    if (options.pop) { restoringHistory = true; history.go(historyIndex - options.index); }
    return true;
  } finally {
    if (sequence === navigationSequence) {
      navigationController = null; main.removeAttribute('aria-busy');
      if (!status.querySelector('a')) status.hidden = true;
      scheduleRefresh();
    }
  }
  return true;
}
document.addEventListener('click', event => {
  if (event.target.matches('input[readonly]')) event.target.select();
  const link = event.target.closest('a');
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !link?.hasAttribute('href') || link.hasAttribute('download') || link.target && link.target !== '_self' || link.hasAttribute('data-full-navigation')) return;
  const url = workspaceURL(link.href);
  if (!url || route(url) === route(renderedURL) && url.hash) return;
  if (link.getAttribute('aria-current') === 'page' && route(url) === route(renderedURL)) { event.preventDefault(); return; }
  event.preventDefault(); navigate(url);
});
window.addEventListener('popstate', async event => {
  clearTimeout(scrollTimer);
  if (restoringHistory) { restoringHistory = false; return; }
  const url = new URL(location.href);
  if (route(url) === route(renderedURL)) { renderedURL = url; scrollView(url, event.state?.scroll); return; }
  if (!Number.isInteger(event.state?.jrIndex)) { location.reload(); return; }
  const accepted = await navigate(url, {pop: true, index: event.state.jrIndex, scroll: event.state.scroll});
  if (!accepted && !restoringHistory) { restoringHistory = true; history.go(historyIndex - event.state.jrIndex); }
});
window.addEventListener('pagehide', () => { clearPrefetches(); navigationController?.abort(); refreshController?.abort(); });
window.addEventListener('pageshow', event => { if (event.persisted && owner) location.reload(); });

let refreshTimer;
let refreshController;
let refreshing = false;
let refreshDelay = 5000;
function scheduleRefresh(delay = refreshDelay) {
  clearTimeout(refreshTimer);
  if (!navigationController && document.querySelector('[data-refresh]') && !document.hidden) refreshTimer = setTimeout(refreshProgress, delay);
}
async function refreshProgress() {
  if (refreshing || navigationController || document.hidden || !document.querySelector('[data-refresh]')) return;
  if (dirtyForms.size) { scheduleRefresh(); return; }
  const epoch = viewEpoch;
  const controller = new AbortController(); refreshController = controller; refreshing = true;
  try {
    const response = await fetch(location.href, {signal: controller.signal, headers: {'X-Job-Radar-Refresh': '1'}, cache: 'no-store'});
    const html = await response.text();
    if (epoch !== viewEpoch || navigationController || controller.signal.aborted || dirtyForms.size) return;
    if (new URL(response.url).pathname === '/login') {
      location.assign('/login?next=' + encodeURIComponent(location.pathname + location.search)); return;
    }
    if (!response.ok) throw new Error('Progress unavailable');
    const next = new DOMParser().parseFromString(html, 'text/html');
    const expanded = new Map();
    document.querySelectorAll('[data-live]').forEach(block => {
      block.querySelectorAll('details').forEach((item, index) => {
        const job = item.closest('.run-result');
        const siblings = job ? [...job.querySelectorAll('details')] : [...block.querySelectorAll('details')];
        expanded.set((job?.id || block.dataset.live) + ':' + (job ? siblings.indexOf(item) : index), item.open);
      });
    });
    const scroll = {top: window.scrollY, left: window.scrollX};
    next.querySelectorAll('[data-live]').forEach(block => {
      const current = document.querySelector('[data-live="' + block.dataset.live + '"]');
      if (current) current.replaceWith(block);
    });
    document.querySelectorAll('[data-live]').forEach(block => {
      block.querySelectorAll('details').forEach((item, index) => {
        const job = item.closest('.run-result');
        const siblings = job ? [...job.querySelectorAll('details')] : [...block.querySelectorAll('details')];
        const key = (job?.id || block.dataset.live) + ':' + (job ? siblings.indexOf(item) : index);
        if (expanded.has(key)) item.open = expanded.get(key);
      });
    });
    initializeView(); window.scrollTo(scroll); refreshDelay = 5000;
  } catch (_) { if (!controller.signal.aborted) refreshDelay = Math.min(refreshDelay * 2, 30000); }
  finally { refreshing = false; scheduleRefresh(); }
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) scheduleRefresh(0);
  else { clearTimeout(refreshTimer); clearPrefetches(); }
});
scheduleRefresh();
