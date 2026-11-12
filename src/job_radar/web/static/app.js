document.documentElement.classList.add('enhanced');
const menu = document.querySelector('[data-menu]');
menu?.addEventListener('click', () => {
  const open = menu.getAttribute('aria-expanded') !== 'true';
  menu.setAttribute('aria-expanded', String(open));
  document.getElementById(menu.getAttribute('aria-controls')).classList.toggle('open', open);
});
document.querySelectorAll('input[readonly]').forEach(input => input.addEventListener('click', () => input.select()));
document.querySelectorAll('[data-destination-select]').forEach(select => select.addEventListener('change', () => location.assign(select.value)));

const dirtyForms = new Set();
const originals = new WeakMap();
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
  if (original && editable(form).some(input => original.has(input) && valueOf(input) !== original.get(input))) dirtyForms.add(form);
  else dirtyForms.delete(form);
}
registerForms();
document.querySelectorAll('[data-manual-destination]').forEach(input => input.addEventListener('input', () => {
  const apply = input.form.querySelector('[name="update_destination"]');
  if (apply) apply.checked = true;
  trackForm(input.form);
}));
let submitting = false;
document.addEventListener('input', event => trackForm(event.target.form));
document.addEventListener('change', event => trackForm(event.target.form));
document.addEventListener('submit', event => {
  const question = event.submitter?.dataset.confirm;
  if (question && !window.confirm(question)) { event.preventDefault(); return; }
  if ([...dirtyForms].some(form => form !== event.target) && !window.confirm('Other unsaved changes on this page will be lost. Continue?')) { event.preventDefault(); return; }
  submitting = true;
});
window.addEventListener('beforeunload', event => {
  if (dirtyForms.size && !submitting) { event.preventDefault(); event.returnValue = ''; }
});

document.querySelectorAll('[data-criterion-kind]').forEach(select => {
  const update = () => select.form.querySelectorAll('[data-kind-fields]').forEach(group => { group.hidden = group.dataset.kindFields !== select.value; });
  select.addEventListener('change', update); update();
});
const screening = document.querySelector('[name="screening"]');
if (screening) {
  const update = () => document.querySelectorAll('[data-screening-details]').forEach(group => { group.hidden = screening.value !== 'jev'; });
  screening.addEventListener('change', update); update();
}
document.querySelectorAll('[data-company-selector]').forEach(select => {
  const products = select.form.querySelector('[data-product-selector]');
  const update = () => {
    if (!products) return;
    for (const option of products.options) {
      const relevant = !option.value || option.dataset.company === select.value;
      option.hidden = !relevant; option.disabled = !relevant;
      if (!relevant && option.selected) products.value = '';
    }
  };
  select.addEventListener('change', update); update();
});
const error = document.querySelector('[role="alert"]');
if (error) error.focus();

let refreshTimer;
let refreshing = false;
let refreshDelay = 5000;
function scheduleRefresh(delay = refreshDelay) {
  clearTimeout(refreshTimer);
  if (document.querySelector('[data-refresh]') && !document.hidden) refreshTimer = setTimeout(refreshProgress, delay);
}
async function refreshProgress() {
  if (refreshing || document.hidden || !document.querySelector('[data-refresh]')) return;
  if (dirtyForms.size) { scheduleRefresh(); return; }
  refreshing = true;
  try {
    const response = await fetch(location.href, {headers: {'X-Job-Radar-Refresh': '1'}, cache: 'no-store'});
    if (new URL(response.url).pathname === '/login') {
      location.assign('/login?next=' + encodeURIComponent(location.pathname + location.search)); return;
    }
    if (!response.ok) throw new Error('Progress unavailable');
    const next = new DOMParser().parseFromString(await response.text(), 'text/html');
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
    registerForms(); window.scrollTo(scroll); refreshDelay = 5000;
  } catch (_) { refreshDelay = Math.min(refreshDelay * 2, 30000); }
  finally { refreshing = false; scheduleRefresh(); }
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) scheduleRefresh(0); else clearTimeout(refreshTimer); });
scheduleRefresh();
