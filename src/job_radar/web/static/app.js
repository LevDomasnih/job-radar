import {owner, uiVersion, workspaceURL, route, currentWorkspace, deadline} from './workspace-document.js';
import {validateCV} from './cv-upload.js';
import {saveCriterion} from './criterion-switch.js';
import {updateLiveRegions} from './live-regions.js';
import {initializeNotes, flushNotes} from './note-editor.js';
import {initializeLabelEditors, flushLabels} from './label-editor.js';
import {initializeDatePickers, closeDatePicker} from './date-picker.js';
import {initializeLabelFilters, closeLabelFilter} from './label-filter.js';
import {initializeTelegramLink} from './telegram-link.js';

document.documentElement.classList.add('enhanced');
if (document.body?.hasAttribute('data-workspace-user')) {
  document.documentElement.classList.add('has-workspace');
}
try {
  const detectedTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (detectedTimezone) {
    document.querySelectorAll('[data-browser-timezone]').forEach(input => {
      if (!input.value) input.value = detectedTimezone;
    });
  }
} catch (_) {}
const menu = document.querySelector('[data-menu]');
const navigationGroups = [...document.querySelectorAll('#main-navigation [data-navigation-group]')];
const navigationStorageKey = 'jr-navigation-v1';
const isMobileViewport = () => window.innerWidth <= 800;
const workspaceShell = () => (isMobileViewport() && document.documentElement.classList.contains('has-workspace'))
  ? document.querySelector('.workspace')
  : null;
function getScrollPosition() {
  const shell = workspaceShell();
  return shell ? [shell.scrollLeft, shell.scrollTop] : [window.scrollX, window.scrollY];
}
function setScrollPosition(position) {
  const [x, y] = position || [0, 0];
  const shell = workspaceShell();
  if (shell) shell.scrollTo(x, y);
  else window.scrollTo(x, y);
}
function syncMobileBarHeights() {
  if (!isMobileViewport()) return;
  const sidebar = document.querySelector('.sidebar');
  if (sidebar) {
    const height = Math.max(56, Math.ceil(sidebar.getBoundingClientRect().height));
    document.documentElement.style.setProperty('--mobile-bar-height', `${height}px`);
  }
  const primaryNav = document.querySelector('.primary-navigation');
  if (primaryNav && !document.body.classList.contains('keyboard-open')) {
    const bottomHeight = Math.ceil(primaryNav.getBoundingClientRect().height);
    if (bottomHeight > 0) {
      document.documentElement.style.setProperty('--mobile-bottom-bar-height', `${bottomHeight}px`);
    }
  }
}
const nonTextInputTypes = new Set(['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'range', 'color', 'hidden', 'image']);
const isTextEntry = el => Boolean(el && (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !nonTextInputTypes.has((el.type || 'text').toLowerCase())) || el.isContentEditable));
const isCoarsePointer = () => Boolean(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
let keyboardBlurTimer = 0;
function syncKeyboardState() {
  if (!isMobileViewport()) {
    document.body.classList.remove('keyboard-open');
    document.documentElement.style.removeProperty('--app-viewport-height');
    return;
  }
  const vv = window.visualViewport;
  const viewportShrunk = Boolean(vv && (window.innerHeight - vv.height) > 120);
  const open = viewportShrunk || (isTextEntry(document.activeElement) && isCoarsePointer());
  document.body.classList.toggle('keyboard-open', open);
  if (viewportShrunk && vv) {
    document.documentElement.style.setProperty('--app-viewport-height', `${Math.round(vv.height)}px`);
  } else {
    document.documentElement.style.removeProperty('--app-viewport-height');
  }
}
syncMobileBarHeights();
if (typeof ResizeObserver === 'function') {
  const barObserver = new ResizeObserver(syncMobileBarHeights);
  const sidebarEl = document.querySelector('.sidebar');
  const primaryNavEl = document.querySelector('.primary-navigation');
  if (sidebarEl) barObserver.observe(sidebarEl);
  if (primaryNavEl) barObserver.observe(primaryNavEl);
}
document.addEventListener('focusin', () => {
  clearTimeout(keyboardBlurTimer);
  syncKeyboardState();
});
document.addEventListener('focusout', () => {
  clearTimeout(keyboardBlurTimer);
  keyboardBlurTimer = window.setTimeout(syncKeyboardState, 80);
});
window.visualViewport?.addEventListener('resize', syncKeyboardState);
function setMenuOpen(open) {
  const active = Boolean(open);
  if (active && isMobileViewport()) syncMobileBarHeights();
  menu?.setAttribute('aria-expanded', String(active));
  document.getElementById(menu?.getAttribute('aria-controls'))?.classList.toggle('open', active);
  document.body.classList.toggle('menu-open', active && isMobileViewport());
}
function saveNavigationState() {
  try {
    if (!owner) { sessionStorage.removeItem(navigationStorageKey); return; }
    // Only fixed menu IDs and disclosure state; never page content or drafts.
    sessionStorage.setItem(navigationStorageKey, JSON.stringify({owner,
      open: navigationGroups.filter(group => group.open).map(group => group.dataset.navigationGroup),
      more: !isMobileViewport() && menu?.getAttribute('aria-expanded') === 'true'}));
  } catch (_) { /* Navigation still works when browser storage is unavailable. */ }
}
if (owner) {
  try {
    const raw = sessionStorage.getItem(navigationStorageKey);
    const saved = raw && raw.length < 1024 ? JSON.parse(raw) : null;
    const known = navigationGroups.map(group => group.dataset.navigationGroup);
    if (saved?.owner === owner && Array.isArray(saved.open) && saved.open.length <= known.length &&
        saved.open.every(id => known.includes(id)) && typeof saved.more === 'boolean') {
      navigationGroups.forEach(group => { group.open ||= saved.open.includes(group.dataset.navigationGroup); });
      setMenuOpen(!isMobileViewport() && saved.more);
    }
  } catch (_) { /* Invalid or blocked storage falls back to the server defaults. */ }
  navigationGroups.forEach(group => group.addEventListener('toggle', saveNavigationState));
  window.addEventListener('pagehide', saveNavigationState);
}
saveNavigationState();
menu?.addEventListener('click', () => {
  const open = menu.getAttribute('aria-expanded') !== 'true';
  setMenuOpen(open);
  saveNavigationState();
});
document.getElementById('main-navigation')?.addEventListener('click', event => {
  if (isMobileViewport() && event.target.closest('a[href]')) {
    setMenuOpen(false);
    saveNavigationState();
  }
});
window.addEventListener('keydown', event => {
  if (event.key === 'Escape' && isMobileViewport() && menu?.getAttribute('aria-expanded') === 'true') {
    setMenuOpen(false);
    saveNavigationState();
    menu.focus();
  }
});
window.addEventListener('resize', () => {
  if (!isMobileViewport()) {
    document.body.classList.remove('menu-open');
    document.body.classList.remove('keyboard-open');
    document.documentElement.style.removeProperty('--app-viewport-height');
  } else {
    syncMobileBarHeights();
    syncKeyboardState();
  }
});
document.addEventListener('click', event => {
  const btn = event.target.closest('[data-tracking-dates-toggle]');
  if (!btn) return;
  const fields = btn.closest('form')?.querySelector('[data-tracking-date-fields]');
  if (!fields) return;
  const open = !fields.classList.contains('open');
  fields.classList.toggle('open', open);
  btn.setAttribute('aria-expanded', String(open));
});

const dirtyForms = new Set();
const originals = new WeakMap();
const initialized = new WeakSet();
const criterionSaves = new Set();
let editVersion = 0;
const editable = form => [...form.elements].filter(input => ['INPUT','SELECT','TEXTAREA'].includes(input.tagName) && input.type !== 'hidden' && !input.readOnly && !input.hasAttribute('data-ui-only'));
const valueOf = input => ['checkbox','radio'].includes(input.type) ? input.checked : input.value;
function initialValueOf(input) {
  if (['checkbox','radio'].includes(input.type)) return input.defaultChecked;
  if (input.tagName === 'SELECT') {
    return [...input.options].filter(option => option.defaultSelected).at(-1)?.value ??
      [...input.options].find(option => !option.disabled)?.value ?? '';
  }
  return input.defaultValue;
}
function registerForms() {
  document.querySelectorAll('form').forEach(form => {
    if (!originals.has(form)) {
      originals.set(form, new Map(editable(form).map(input => [input, initialValueOf(input)])));
      trackForm(form); // Edits made before the modules loaded are still drafts.
    }
  });
}
function trackForm(form) {
  if (!form || form.hasAttribute('data-note-autosave') || form.hasAttribute('data-auto-filter') || form.hasAttribute('data-no-dirty')) return;
  const original = originals.get(form);
  if (original && (editable(form).length !== original.size || editable(form).some(input => !original.has(input) || valueOf(input) !== original.get(input)))) dirtyForms.add(form);
  else dirtyForms.delete(form);
}
function initializeFactEditors() {
  document.querySelectorAll('[data-fact-editor]').forEach(editor => {
    if (initialized.has(editor)) return;
    initialized.add(editor);
    const list = editor.querySelector('[data-fact-list]');
    const addButton = editor.querySelector('[data-fact-add]');
    const counter = editor.querySelector('[data-fact-counter]');
    const form = editor.closest('form');
    const label = editor.dataset.factLabel || 'Item';
    const maxChars = Number(editor.dataset.factMax) || 6000;
    const maxItems = Number(editor.dataset.factLimit) || 30;
    if (!list) return;
    const sync = () => {
      const cards = [...list.querySelectorAll('[data-fact-card]')];
      let total = 0;
      let nonEmpty = 0;
      cards.forEach((card, index) => {
        const titleInput = card.querySelector('input[name="fact_title"]');
        const bodyInput = card.querySelector('textarea');
        const removeBtn = card.querySelector('[data-fact-remove]');
        if (removeBtn) removeBtn.value = 'remove_fact:' + index;
        if (bodyInput) bodyInput.setAttribute('aria-label', index === 0 ? label : `${label} item ${index + 1}`);
        const t = (titleInput?.value || '').trim();
        const b = (bodyInput?.value || '').trim();
        if (t || b) {
          if (nonEmpty > 0) total += 2;
          total += (t && b) ? (3 + t.length + 1 + b.length) : t ? (3 + t.length) : b.length;
          nonEmpty += 1;
        }
      });
      if (addButton) addButton.disabled = cards.length >= maxItems;
      if (counter) {
        counter.textContent = `${total.toLocaleString()} / ${maxChars.toLocaleString()} characters`;
        counter.classList.toggle('tone-negative', total > maxChars);
      }
      if (form) trackForm(form);
    };
    editor.addEventListener('input', sync);
    editor.addEventListener('click', event => {
      const add = event.target.closest('[data-fact-add]');
      if (add) {
        event.preventDefault();
        const cards = list.querySelectorAll('[data-fact-card]');
        if (cards.length >= maxItems || !cards[0]) return;
        const clone = cards[0].cloneNode(true);
        clone.querySelectorAll('input, textarea').forEach(el => { el.value = ''; });
        list.append(clone);
        sync();
        clone.querySelector('input[name="fact_title"]')?.focus();
        return;
      }
      const remove = event.target.closest('[data-fact-remove]');
      if (remove) {
        event.preventDefault();
        const card = remove.closest('[data-fact-card]');
        const cards = list.querySelectorAll('[data-fact-card]');
        if (cards.length <= 1) {
          card?.querySelectorAll('input, textarea').forEach(el => { el.value = ''; });
        } else {
          card?.remove();
        }
        sync();
      }
    });
    sync();
  });
}
function initializeView() {
  initializeTelegramLink();
  registerForms();
  initializeLocations();
  initializeLanguages();
  initializeNotes();
  initializeLabelEditors();
  initializeDatePickers();
  initializeLabelFilters();
  initializeAutoFilters();
  initializeFactEditors();
  document.querySelectorAll('[data-criterion-kind], [name="screening"]').forEach(select => {
    if (initialized.has(select)) return;
    initialized.add(select);
    const update = () => {
      if (select.matches('[data-criterion-kind]')) select.form.querySelectorAll('[data-kind-fields]').forEach(group => { group.hidden = group.dataset.kindFields !== select.value; });
      if (select.name === 'screening') {
        const form = select.form;
        const summaries = form?.querySelector('[name="summaries"]');
        form?.querySelectorAll('[data-screening-details]').forEach(group => { group.hidden = select.value !== 'jev'; });
        form?.querySelectorAll('[data-summaries-field]').forEach(group => { group.hidden = select.value === 'llm'; });
        form?.querySelectorAll('[data-text-model-field]').forEach(group => { group.hidden = select.value === 'rules' && !summaries?.checked; });
      }
    };
    select.addEventListener('change', update); update();
  });
  document.querySelectorAll('form[action="/evaluation/ai"], form[action="/connections/ai"]').forEach(form => {
    if (initialized.has(form)) return;
    initialized.add(form);
    const screening = form.querySelector('[name="screening"]');
    const summaries = form.querySelector('[name="summaries"]');
    const update = () => {
      form.querySelectorAll('[data-text-model-field]').forEach(group => { group.hidden = screening?.value === 'rules' && !summaries?.checked; });
    };
    summaries?.addEventListener('change', update);
    update();
  });
  document.querySelectorAll('form[action="/connections/notifications"]').forEach(form => {
    if (initialized.has(form)) return;
    initialized.add(form);
    const settings = form.closest('[data-notifications-settings]');
    if (!settings) return;
    const websiteOnly = form.elements.namedItem('website_only');
    const email = form.elements.namedItem('email_enabled');
    const telegram = form.elements.namedItem('telegram_enabled');
    const update = () => {
      const website = Boolean(websiteOnly?.checked);
      settings.querySelector('[data-notification-options]').hidden = website;
      const any = !website && Boolean(email?.checked || telegram?.checked);
      settings.querySelectorAll('[data-digest-selection]').forEach(group => {
        group.hidden = !any;
        group.querySelectorAll('input').forEach(input => { input.disabled = !any; });
      });
      settings.querySelector('[data-notifications-submit]').textContent = website ? 'Save website only' : 'Save notifications';
    };
    websiteOnly?.addEventListener('change', update);
    email?.addEventListener('change', update);
    telegram?.addEventListener('change', update);
    form.addEventListener('reset', () => queueMicrotask(update));
    update();
  });
  document.querySelectorAll('form[action="/schedule"], form[action="/connections/schedule"]').forEach(form => {
    if (initialized.has(form)) return;
    initialized.add(form);
    const options = form.querySelector('[data-schedule-options]');
    const interval = form.querySelector('[name="interval_value"]');
    const unit = form.querySelector('[name="interval_unit"]');
    const update = () => {
      const automatic = form.querySelector('[name="mode"]:checked')?.value === 'automatic';
      options.hidden = !automatic;
      options.querySelectorAll('input, select').forEach(input => { input.disabled = !automatic; });
      interval.max = unit.value === 'hours' ? '8760' : '365';
    };
    form.querySelectorAll('[name="mode"], [name="interval_unit"]').forEach(input => input.addEventListener('change', update));
    update();
  });
  if (isMobileViewport()) {
    document.querySelectorAll('.mobile-section-nav a.active, .tabs a.active').forEach(el => {
      try { el.scrollIntoView({inline: 'nearest', block: 'nearest'}); } catch (_) {}
    });
  }
  document.querySelector('[role="alert"]')?.focus();
}
initializeView();

function initializeLanguages() {
  document.querySelectorAll('[data-language-picker]').forEach(picker => {
    if (initialized.has(picker)) return;
    initialized.add(picker);
    const filter = picker.querySelector('[data-language-filter]');
    const options = [...picker.querySelectorAll('[data-language-option]')];
    filter.hidden = false;
    const update = () => {
      const selected = options.filter(row => row.querySelector('input').checked);
      picker.querySelector('[data-language-summary]').textContent = selected.map(row => row.textContent.trim()).join(', ') || 'All languages (default · no posting-language filter)';
      const term = filter.value.trim().toLocaleLowerCase();
      options.forEach(row => {row.hidden = !row.textContent.toLocaleLowerCase().includes(term);});
      picker.querySelector('[data-language-empty]').hidden = options.some(row => !row.hidden);
    };
    filter.addEventListener('input', update);
    filter.addEventListener('keydown', event => {
      if (event.key === 'Enter') event.preventDefault();
      if (event.key === 'Escape') {event.preventDefault(); picker.querySelector('details').open = false; picker.querySelector('summary').focus();}
    });
    picker.addEventListener('change', update);
    update();
  });
}

function initializeLocations() {
  window.initializeDestinationLocations?.(form => {trackForm(form); editVersion++;});
}

function initializeAutoFilters() {
  document.querySelectorAll('form[data-auto-filter]').forEach(form => {
    if (initialized.has(form)) return;
    initialized.add(form);
    const isTextControl = target => target.matches('input:not([type="checkbox"]):not([type="radio"]):not([type="date"]):not([data-date-enhanced]):not([data-label-filter])');
    const schedule = delay => {
      clearTimeout(filterTimer);
      if (!delay) { applyAutoFilter(form); return; }
      filterTimer = setTimeout(() => applyAutoFilter(form), delay);
    };
    form.addEventListener('input', event => {
      if (event.isComposing || !isTextControl(event.target)) return;
      schedule(200);
    });
    form.addEventListener('compositionend', event => {
      if (isTextControl(event.target)) schedule(200);
    });
    form.addEventListener('change', event => {
      if (event.target.matches('select, input[type="checkbox"], input[type="radio"], input[type="date"], input[data-date-enhanced], input[data-label-filter]')) schedule(0);
    });
  });
}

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
  if (event.target.matches('[name="cv_file"]')) {
    const input = event.target;
    validateCV(input);
    if (input.files?.length && !input.form.dataset.uploading && input.reportValidity()) input.form.requestSubmit(input.form.querySelector('[data-cv-submit]'));
  }
  if (event.target.matches('[data-destination-select]')) navigate(event.target.value);
});
let submitting = false;
const reauthDialog = document.getElementById('reauth-dialog');
const reauthForm = document.getElementById('reauth-form');
const reauthPasswordField = reauthDialog?.querySelector('[data-reauth-password-field]');
const reauthPasswordInput = reauthDialog?.querySelector('input[name="reauth_password"]');
const reauthCopy = reauthDialog?.querySelector('[data-reauth-copy]');
const reauthSubmit = reauthDialog?.querySelector('[data-reauth-submit]');
const reauthGoogle = reauthDialog?.querySelector('[data-reauth-google]');
const reauthAlt = reauthDialog?.querySelector('[data-reauth-alt]');
const reauthAltLink = reauthDialog?.querySelector('[data-reauth-alt-link]');
let pendingReauth = null;

function openReauthDialog(form, submitter) {
  const main = document.getElementById('main-content');
  const mode = main?.dataset.reauthMode || 'password';
  const googleUrl = main?.dataset.googleConfirmUrl || '';
  pendingReauth = {form, submitter};
  if (reauthPasswordInput) reauthPasswordInput.value = '';
  if (mode === 'google' && googleUrl) {
    if (reauthCopy) reauthCopy.textContent = 'Confirm with your Google account before completing this security change.';
    if (reauthPasswordField) reauthPasswordField.hidden = true;
    if (reauthPasswordInput) reauthPasswordInput.required = false;
    if (reauthSubmit) reauthSubmit.hidden = true;
    if (reauthGoogle) { reauthGoogle.href = googleUrl; reauthGoogle.hidden = false; }
    if (reauthAlt) reauthAlt.hidden = true;
  } else {
    if (reauthCopy) reauthCopy.textContent = 'Enter your current password to continue with this security change.';
    if (reauthPasswordField) reauthPasswordField.hidden = false;
    if (reauthPasswordInput) reauthPasswordInput.required = true;
    if (reauthSubmit) reauthSubmit.hidden = false;
    if (reauthGoogle) reauthGoogle.hidden = true;
    if (reauthAlt && reauthAltLink) {
      reauthAltLink.href = googleUrl || '#';
      reauthAlt.hidden = !googleUrl;
    }
  }
  reauthDialog.showModal();
  if (mode === 'google' && googleUrl) reauthGoogle?.focus();
  else reauthPasswordInput?.focus();
}

reauthDialog?.querySelector('[data-reauth-cancel]')?.addEventListener('click', () => {
  reauthDialog.close('cancel');
});
reauthDialog?.addEventListener('close', () => {
  if (reauthPasswordInput) reauthPasswordInput.value = '';
  pendingReauth = null;
});
reauthForm?.addEventListener('submit', event => {
  event.preventDefault();
  const target = pendingReauth;
  const password = reauthPasswordInput?.value || '';
  if (!target || !password) return;
  let field = target.form.querySelector('input[type="hidden"][name="current_password"]');
  if (!field) {
    field = document.createElement('input');
    field.type = 'hidden';
    field.name = 'current_password';
    target.form.append(field);
  }
  field.value = password;
  if (target.submitter?.name) {
    let actionField = target.form.querySelector('input[data-reauth-submitter]');
    if (!actionField) {
      actionField = document.createElement('input');
      actionField.type = 'hidden';
      actionField.dataset.reauthSubmitter = '1';
      target.form.append(actionField);
    }
    actionField.name = target.submitter.name;
    actionField.value = target.submitter.value;
  }
  const formToSubmit = target.form;
  reauthDialog.close('confirmed');
  clearPrefetches();
  submitting = true;
  HTMLFormElement.prototype.submit.call(formToSubmit);
});

const unsavedDialog = document.getElementById('unsaved-dialog');
const unsavedForm = document.getElementById('unsaved-form');
const unsavedCopy = unsavedDialog?.querySelector('[data-unsaved-copy]');
const unsavedError = unsavedDialog?.querySelector('[data-unsaved-error]');
const unsavedSave = unsavedDialog?.querySelector('[data-unsaved-save]');
const unsavedDiscard = unsavedDialog?.querySelector('[data-unsaved-discard]');
const unsavedCancel = unsavedDialog?.querySelector('[data-unsaved-cancel]');
let unsavedPrompt = null;

function primarySubmitter(form) {
  return form.querySelector('button.primary[type="submit"], button.primary:not([type])') ||
    form.querySelector('button[name="action"][value="save"]') ||
    form.querySelector('button[type="submit"]:not([formnovalidate]), button:not([type]):not([formnovalidate])');
}

function canSaveDirectly(forms) {
  return forms.length > 0 && forms.every(form => {
    const method = (form.getAttribute('method') || 'get').toLowerCase();
    if (method !== 'post' || form.hasAttribute('data-recent-auth') || form.hasAttribute('data-no-dirty') || form.matches('[data-cv-upload]')) return false;
    const submitter = primarySubmitter(form);
    return !submitter?.dataset.confirm;
  });
}

async function saveDirtyForms(forms) {
  for (const form of forms) {
    if (!form.reportValidity()) return {ok: false, invalid: true};
    const submitter = primarySubmitter(form);
    const body = submitter ? new FormData(form, submitter) : new FormData(form);
    try {
      const actionUrl = form.getAttribute('action') || location.href;
      const response = await fetch(actionUrl, {method: 'POST', credentials: 'same-origin', cache: 'no-store', body});
      if (!response.ok || new URL(response.url).pathname === '/login') {
        return {ok: false, message: 'Could not save your changes. Stay on this page to review them.'};
      }
      originals.set(form, new Map(editable(form).map(input => [input, valueOf(input)])));
      dirtyForms.delete(form);
    } catch (_) {
      return {ok: false, message: 'Could not save your changes. Stay on this page to review them.'};
    }
  }
  return {ok: true};
}

function resolveUnsaved(forms, {other = false} = {}) {
  if (!unsavedDialog?.showModal) {
    return Promise.resolve(window.confirm(other ? 'Other unsaved changes on this page will be lost. Continue?' : 'Unsaved changes on this page will be lost. Continue?') ? 'discarded' : 'cancelled');
  }
  if (unsavedPrompt) return unsavedPrompt;
  unsavedPrompt = new Promise(resolve => {
    const cleanup = outcome => {
      unsavedSave?.removeEventListener('click', onSave);
      unsavedDiscard?.removeEventListener('click', onDiscard);
      unsavedCancel?.removeEventListener('click', onCancel);
      unsavedDialog.removeEventListener('cancel', onDialogCancel);
      unsavedPrompt = null;
      if (unsavedDialog.open) unsavedDialog.close(outcome);
      resolve(outcome);
    };
    const setBusy = busy => {
      if (unsavedSave) { unsavedSave.disabled = busy; unsavedSave.textContent = busy ? 'Saving…' : 'Save changes'; }
      if (unsavedDiscard) unsavedDiscard.disabled = busy;
      if (unsavedCancel) unsavedCancel.disabled = busy;
    };
    const onSave = async () => {
      setBusy(true);
      if (unsavedError) { unsavedError.textContent = ''; unsavedError.hidden = true; }
      const result = await saveDirtyForms(forms);
      setBusy(false);
      if (result.ok) { clearPrefetches(); cleanup('saved'); return; }
      if (result.invalid) { cleanup('cancelled'); return; }
      if (unsavedError) { unsavedError.textContent = result.message; unsavedError.hidden = false; }
    };
    const onDiscard = () => cleanup('discarded');
    const onCancel = () => cleanup('cancelled');
    const onDialogCancel = event => { event.preventDefault(); cleanup('cancelled'); };
    if (unsavedCopy) unsavedCopy.textContent = other
      ? 'Another form on this page has unsaved changes. Save them before continuing or discard them?'
      : 'You have unsaved changes on this page. Save them before leaving or discard them?';
    if (unsavedError) { unsavedError.textContent = ''; unsavedError.hidden = true; }
    if (unsavedSave) unsavedSave.hidden = !canSaveDirectly(forms);
    setBusy(false);
    unsavedSave?.addEventListener('click', onSave);
    unsavedDiscard?.addEventListener('click', onDiscard);
    unsavedCancel?.addEventListener('click', onCancel);
    unsavedDialog.addEventListener('cancel', onDialogCancel);
    unsavedDialog.showModal();
  });
  return unsavedPrompt;
}

const removeDialog = document.getElementById('remove-dialog');
const removeForm = document.getElementById('remove-form');
const removeTitle = removeDialog?.querySelector('[data-remove-title]');
const removeCopy = removeDialog?.querySelector('[data-remove-copy]');
const removeInbox = removeDialog?.querySelector('[data-remove-inbox]');
const removeIgnore = removeDialog?.querySelector('[data-remove-ignore]');
const removeDirect = removeDialog?.querySelector('[data-remove-direct]');
const removeCancel = removeDialog?.querySelector('[data-remove-cancel]');

removeCancel?.addEventListener('click', () => removeDialog?.close('cancel'));

document.addEventListener('click', event => {
  const trigger = event.target.closest('[data-remove-trigger]');
  if (!trigger || !removeDialog?.showModal || !removeForm) return;
  event.preventDefault();
  const kind = trigger.dataset.removeKind;
  removeForm.action = trigger.dataset.removeAction || '';
  const liveCsrf = document.querySelector('#main-content input[name="csrf"]')?.value;
  if (liveCsrf) removeForm.querySelector('input[name="csrf"]').value = liveCsrf;
  removeForm.querySelector('input[name="return_to"]').value = trigger.dataset.removeReturn || '';
  removeForm.querySelector('input[name="expected"]').value = trigger.dataset.removeExpected || '';
  removeForm.querySelector('input[name="revision"]').value = trigger.dataset.removeRevision || '';
  removeForm.querySelector('input[name="application_revision"]').value = trigger.dataset.removeAppRevision || '';
  const applicationKey = removeForm.querySelector('input[name="application_key"]');
  if (applicationKey) applicationKey.value = trigger.dataset.removeKey || '';
  const actionInput = removeForm.querySelector('input[name="action"]');
  if (actionInput) actionInput.value = '';
  const eventIdInput = removeForm.querySelector('input[name="event_id"]');
  if (eventIdInput) eventIdInput.value = '';
  if (kind === 'shortlist') {
    removeTitle.textContent = 'Remove from Want to Apply?';
    removeCopy.textContent = 'Choose whether to return this position to your Inbox or move it to Ignored.';
    removeInbox.hidden = false; removeInbox.name = 'state'; removeInbox.value = 'new'; removeInbox.textContent = 'Return to Inbox';
    removeIgnore.hidden = false; removeIgnore.name = 'state'; removeIgnore.value = 'ignore'; removeIgnore.textContent = 'Move to Ignored';
    removeDirect.hidden = true;
  } else if (kind === 'tracked') {
    removeTitle.textContent = 'Delete this application?';
    removeCopy.textContent = 'This permanently deletes the application, application note, milestones, and history from Tracking and Insights. Your position note, company note, and AI evaluation stay intact.';
    removeInbox.hidden = false; removeInbox.name = 'target_state'; removeInbox.value = 'new'; removeInbox.textContent = 'Delete & return to Inbox';
    removeIgnore.hidden = false; removeIgnore.name = 'target_state'; removeIgnore.value = 'ignore'; removeIgnore.textContent = 'Delete & ignore';
    removeDirect.hidden = true;
  } else if (kind === 'history_event') {
    removeTitle.textContent = 'Delete this history entry?';
    removeCopy.textContent = 'This permanently removes this entry from the application history. Current stage and milestone dates are not changed.';
    if (actionInput) actionInput.value = 'delete_event';
    if (eventIdInput) eventIdInput.value = trigger.dataset.removeEventId || '';
    removeInbox.hidden = true; removeInbox.removeAttribute('name');
    removeIgnore.hidden = true; removeIgnore.removeAttribute('name');
    removeDirect.hidden = false; removeDirect.textContent = 'Delete entry';
  } else {
    removeTitle.textContent = 'Delete this application?';
    removeCopy.textContent = 'This permanently deletes the application, application note, position note, milestones, and history from Tracking and Insights. Company notes are kept.';
    removeInbox.hidden = true; removeInbox.removeAttribute('name');
    removeIgnore.hidden = true; removeIgnore.removeAttribute('name');
    removeDirect.hidden = false; removeDirect.textContent = 'Delete application';
  }
  removeDialog.showModal();
});

function openModalDialog(dialog) {
  if (!dialog?.showModal) return;
  const formId = dialog.dataset.dialogForm;
  if (formId) {
    const form = document.getElementById(formId);
    if (form && form.parentElement !== dialog) dialog.append(form);
  }
  dialog.showModal();
  dialog.querySelector('select, input, textarea, button')?.focus();
}

document.addEventListener('click', event => {
  const opener = event.target.closest('[data-open-dialog]');
  if (opener) {
    const dialog = document.getElementById(opener.dataset.openDialog);
    if (dialog?.showModal) {
      event.preventDefault();
      openModalDialog(dialog);
    }
    return;
  }
  const closer = event.target.closest('[data-close-dialog]');
  if (closer) {
    const dialog = closer.closest('dialog');
    const form = dialog?.querySelector('form');
    if (form) { form.reset(); dirtyForms.delete(form); }
    dialog?.close('cancel');
  }
});

function openAutoDialogs() {
  document.querySelectorAll('dialog[data-auto-open]').forEach(dialog => {
    if (!dialog.open && dialog.showModal) openModalDialog(dialog);
  });
}
openAutoDialogs();

let stageBusy = false;
async function submitAsyncStage(form) {
  if (stageBusy) return;
  stageBusy = true;
  const bar = form.closest('.application-status-bar');
  const buttons = bar ? [...bar.querySelectorAll('.stage-pills button')] : [];
  buttons.forEach(btn => { btn.disabled = true; });
  try {
    await flushNotes();
    const response = await fetch(form.getAttribute('action') || location.href, {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      body: new FormData(form),
    });
    if (new URL(response.url).pathname === '/login') {
      location.assign(response.url);
      return;
    }
    const contentType = response.headers.get('content-type') || '';
    if (!response.ok || !contentType.includes('text/html')) {
      location.reload();
      return;
    }
    const html = await response.text();
    const nextDoc = new DOMParser().parseFromString(html, 'text/html');
    const nextBar = nextDoc.querySelector('#application .application-status-bar');
    const nextDialog = nextDoc.getElementById('close-application-dialog');
    const nextMaint = nextDoc.querySelector('#application .application-maintenance');
    const curBar = document.querySelector('#application .application-status-bar');
    const curDialog = document.getElementById('close-application-dialog');
    const curMaint = document.querySelector('#application .application-maintenance');
    if (!nextBar || !curBar) {
      location.reload();
      return;
    }
    curBar.replaceWith(nextBar);
    if (curDialog && nextDialog) curDialog.replaceWith(nextDialog);
    if (curMaint && nextMaint) {
      nextMaint.open = curMaint.open;
      curMaint.replaceWith(nextMaint);
      initializeDatePickers(nextMaint);
    }
    closeDatePicker();
    clearPrefetches();
  } catch (_) {
    location.reload();
  } finally {
    stageBusy = false;
    buttons.forEach(btn => { if (btn.isConnected) btn.disabled = false; });
  }
}

document.addEventListener('submit', event => {
  const form = event.target;
  if (form === reauthForm || form === unsavedForm) return;
  if (form === removeForm) { clearPrefetches(); submitting = true; return; }
  const question = event.submitter?.dataset.confirm;
  if (question && !window.confirm(question)) { event.preventDefault(); return; }
  if (form.matches('.criterion-toggle')) {
    event.preventDefault();
    if (form.querySelector('button').getAttribute('aria-disabled') === 'true') return;
    const pending = saveCriterionSwitch(form);
    criterionSaves.add(pending);
    pending.finally(() => criterionSaves.delete(pending));
    return;
  }
  if (form.matches('[data-cv-upload]') && form.dataset.uploading) { event.preventDefault(); return; }
  const method = (event.submitter?.formMethod || form.method).toLowerCase();
  if (method === 'get') {
    if (form.hasAttribute('data-auto-filter')) {
      const url = filterFormURL(form);
      if (url) { event.preventDefault(); applyAutoFilter(form); return; }
    }
    const url = new URL(event.submitter?.getAttribute('formaction') || form.getAttribute('action') || location.href, location.href);
    url.search = new URLSearchParams(new FormData(form)).toString();
    if (workspaceURL(url)) { event.preventDefault(); navigate(url, {ignoreForm: form}); return; }
  }
  const otherDirty = [...dirtyForms].filter(item => item !== form);
  if (otherDirty.length) {
    event.preventDefault();
    const submitter = event.submitter;
    resolveUnsaved(otherDirty, {other: true}).then(outcome => {
      if (outcome === 'cancelled') return;
      otherDirty.forEach(item => dirtyForms.delete(item));
      if (submitter && form.contains(submitter)) form.requestSubmit(submitter);
      else form.requestSubmit();
    });
    return;
  }
  if (form.matches('[data-async-stage]')) {
    event.preventDefault();
    submitAsyncStage(form);
    return;
  }
  if (form.hasAttribute('data-recent-auth') && reauthDialog?.showModal && !form.querySelector('input[name="current_password"]')?.value) {
    event.preventDefault();
    openReauthDialog(form, event.submitter);
    return;
  }
  clearPrefetches(); submitting = true;
  if (form.matches('[data-cv-upload]')) {
    form.dataset.uploading = 'true';
    form.querySelector('[data-cv-status]').textContent = 'Processing CV…';
    form.querySelector('button').disabled = true;
  }
});
window.addEventListener('beforeunload', event => {
  if (dirtyForms.size && !submitting) { event.preventDefault(); event.returnValue = ''; }
});

// Keep normal URLs/forms as the fallback. Private HTML is never put in browser
// storage or HTTP cache; only an unconsumed, short-lived intent prefetch is held.
const status = document.querySelector('[data-navigation-status]');
const prefetches = new Map();
let prefetchTimer;
let navigationController;
let navigationSequence = 0;
let filterTimer;
let filterController;
let filterSequence = 0;
let viewEpoch = 0;
let renderedURL = new URL(location.href);
let historyIndex = 0;
let restoringHistory = false;
let scrollTimer;
function cancelAutoFilter() {
  clearTimeout(filterTimer);
  filterController?.abort();
  filterController = null;
}
function filterFormURL(form) {
  const url = new URL(form.getAttribute('action') || location.pathname, location.href);
  const params = new URLSearchParams();
  for (const [key, value] of new FormData(form)) {
    const text = String(value);
    if (text) params.append(key, text);
  }
  url.search = params.toString();
  return workspaceURL(url);
}
async function applyAutoFilter(form) {
  const url = filterFormURL(form);
  if (!url || route(url) === route(renderedURL)) return;
  const epoch = viewEpoch;
  const sequence = ++filterSequence;
  clearTimeout(filterTimer);
  filterController?.abort();
  const controller = new AbortController();
  filterController = controller;
  const results = document.querySelector('[data-filter-sync="results"]');
  status.replaceChildren(); status.hidden = true;
  results?.setAttribute('aria-busy', 'true');
  try {
    const result = await loadView(url, controller);
    if (epoch !== viewEpoch || sequence !== filterSequence || controller.signal.aborted) return;
    if (result.full) { location.assign(result.full); return; }
    const next = new DOMParser().parseFromString(result.html, 'text/html');
    if (!currentWorkspace(next)) { location.assign(result.url.href); return; }
    const target = new URL(result.url);
    document.querySelectorAll('[data-filter-sync]').forEach(node => {
      const replacement = next.querySelector(`[data-filter-sync="${node.dataset.filterSync}"]`);
      if (replacement) node.replaceChildren(...replacement.childNodes);
    });
    document.title = next.title;
    history.replaceState({...history.state, jrIndex: historyIndex, scroll: getScrollPosition()}, '', target.href);
    renderedURL = target;
    clearPrefetches();
    registerForms();
    if (target.pathname === '/' && target.search) {
      const csrfInput = document.querySelector('input[name="csrf"]');
      if (csrfInput) fetch('/navigation/context', {method: 'POST', cache: 'no-store', keepalive: true, body: new URLSearchParams({csrf: csrfInput.value, destination: route(target)})}).catch(() => {});
    }
  } catch (error) {
    if (epoch !== viewEpoch || sequence !== filterSequence || controller.signal.aborted && error.name === 'AbortError' && filterController !== controller) return;
    status.textContent = 'Couldn’t update filters. Your current list is still here. ';
    const retry = document.createElement('a'); retry.href = url.href; retry.textContent = 'Try again'; status.append(retry); status.hidden = false;
  } finally {
    if (sequence === filterSequence) {
      filterController = null;
      results?.removeAttribute('aria-busy');
    }
  }
}
function saveScroll() {
  if (owner) history.replaceState({...history.state, jrIndex: historyIndex, scroll: getScrollPosition()}, '', location.href);
}
if (owner) { history.scrollRestoration = 'manual'; saveScroll(); }
const onScroll = () => {
  clearTimeout(scrollTimer);
  if (!navigationController) scrollTimer = setTimeout(saveScroll, 100);
};
window.addEventListener('scroll', onScroll, {passive: true});
document.querySelector('.workspace')?.addEventListener('scroll', () => {
  closeDatePicker();
  closeLabelFilter();
  onScroll();
}, {passive: true});
function clearPrefetches() {
  clearTimeout(prefetchTimer);
  for (const entry of prefetches.values()) { clearTimeout(entry.expiry); entry.controller.abort(); }
  prefetches.clear();
}
function saveCriterionSwitch(form) {
  return saveCriterion(form, () => {
    // A switch click supersedes a view request started from this same screen.
    const pendingIndex = history.state?.jrIndex;
    if (navigationController && Number.isInteger(pendingIndex) && pendingIndex !== historyIndex) {
        restoringHistory = true; history.go(historyIndex - pendingIndex);
    }
    navigationSequence++; navigationController?.abort(); navigationController = null;
    cancelAutoFilter();
    refreshController?.abort(); clearPrefetches();
    document.getElementById('main-content').removeAttribute('aria-busy');
    status.replaceChildren(); status.hidden = true;
    return viewEpoch;
  }, epoch => viewEpoch === epoch, clearPrefetches);
}
async function loadView(url, controller, prefetch = false) {
  const finishDeadline = deadline(controller);
  try {
    const response = await fetch(url, {signal: controller.signal, cache: 'no-store', headers: {'X-Job-Radar-Navigation': '1', ...(prefetch ? {'X-Job-Radar-Prefetch': '1'} : {})}});
    const actualURL = new URL(response.url);
    const canonical = response.headers.get('X-Job-Radar-URL');
    const finalURL = canonical ? workspaceURL(canonical) : actualURL;
    if (!finalURL || finalURL.origin !== actualURL.origin || finalURL.pathname !== actualURL.pathname) return {full: url.href};
    if (!response.ok || !response.headers.get('content-type')?.includes('text/html') || !workspaceURL(finalURL)) return {full: finalURL.origin === location.origin ? finalURL.href : url.href};
    return {html: await response.text(), url: finalURL};
  } finally { finishDeadline(); }
}
function prefetch(event) {
  const link = event.target.closest('a');
  if (!link?.hasAttribute('href') || !link.matches('#main-navigation a, .tabs a, .mobile-section-nav a') || link.contains(event.relatedTarget) || dirtyForms.size || criterionSaves.size || document.hidden || navigator.connection?.saveData) return;
  const url = workspaceURL(link.href);
  // Security/account screens and live run state are fetched fresh on selection.
  if (!url || !['/', '/matches', '/overview', '/setup', '/how-it-works', '/exports', '/searches', '/searches/presets', '/searches/from-profile', '/searches/advanced', '/position-notes', '/companies', '/preferences', '/preferences/location', '/preferences/search', '/preferences/compensation', '/preferences/products', '/weights', '/criteria', '/connections', '/schedule', '/evaluation', '/budget'].includes(url.pathname) || route(url) === route(renderedURL)) return;
  const key = route(url), existing = prefetches.get(key);
  if (existing && performance.now() - existing.created < 5000) return;
  clearPrefetches();
  // Crossing several menu items must not start several expensive server reads.
  prefetchTimer = setTimeout(() => {
    if (dirtyForms.size || criterionSaves.size || document.hidden) return;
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
  else setScrollPosition(position || [0, 0]);
}
async function navigate(value, options = {}) {
  closeDatePicker();
  closeLabelFilter();
  const url = workspaceURL(value);
  if (!url) { location.assign(value); return false; }
  const dirty = [...dirtyForms].filter(form => form !== options.ignoreForm);
  if (dirty.length) {
    const outcome = await resolveUnsaved(dirty);
    if (outcome === 'cancelled') {
      navigationSequence++; navigationController?.abort(); navigationController = null;
      document.getElementById('main-content').removeAttribute('aria-busy'); status.replaceChildren(); status.hidden = true;
      scheduleRefresh(); return false;
    }
  }
  const acceptedEdits = editVersion;
  const sequence = ++navigationSequence;
  navigationController?.abort();
  cancelAutoFilter();
  refreshController?.abort(); clearTimeout(refreshTimer); clearTimeout(scrollTimer);
  if (!options.pop) saveScroll();
  const controller = new AbortController(); navigationController = controller;
  const main = document.getElementById('main-content');
  status.replaceChildren(); status.hidden = true;
  main.setAttribute('aria-busy', 'true');
  try {
    // Read the next screen only after submitted switches and edited notes finish, so a return
    // cannot render the state from before its last save.
    await Promise.allSettled([...criterionSaves, flushNotes(), flushLabels()]);
    if (sequence !== navigationSequence || controller.signal.aborted) return true;
    const entry = prefetches.get(route(url)); prefetches.delete(route(url)); clearPrefetches();
    if (entry) { clearTimeout(entry.expiry); controller.signal.addEventListener('abort', () => entry.controller.abort(), {once: true}); }
    const prefetched = entry && performance.now() - entry.created < 5000 ? await entry.promise : null;
    if (entry && !prefetched) entry.controller.abort();
    let result;
    if (prefetched && !prefetched.full) {
      // Validate the current cookie/CSRF identity before showing private prefetched
      // HTML. This also records a real visit and renews activity only on selection.
      const finishDeadline = deadline(controller);
      try {
        const proof = await fetch('/navigation/context', {method: 'POST', signal: controller.signal, cache: 'no-store',
          body: new URLSearchParams({csrf: document.querySelector('input[name="csrf"]').value, destination: route(prefetched.url)})});
        const context = proof.ok && proof.headers.get('content-type')?.includes('application/json') ? await proof.json() : null;
        result = context?.owner === owner && context?.ui === uiVersion ? prefetched : {full: url.href};
      } finally { finishDeadline(); }
    } else result = await loadView(url, controller);
    if (sequence !== navigationSequence || controller.signal.aborted) return true;
    if (result.full) { location.assign(result.full); return true; }
    const next = new DOMParser().parseFromString(result.html, 'text/html');
    const nextMain = next.getElementById('main-content');
    if (!currentWorkspace(next)) { location.assign(result.url.href); return true; }
    // A user can edit the current view while its replacement is in flight.
    const lateDirty = editVersion !== acceptedEdits ? [...dirtyForms].filter(form => form !== options.ignoreForm) : [];
    if (lateDirty.length && await resolveUnsaved(lateDirty) === 'cancelled') {
      if (options.pop) { restoringHistory = true; history.go(historyIndex - options.index); }
      return false;
    }
    const target = new URL(result.url); target.hash = url.hash || target.hash;
    main.replaceChildren(...nextMain.childNodes);
    main.dataset.reauthMode = nextMain.dataset.reauthMode || '';
    main.dataset.googleConfirmUrl = nextMain.dataset.googleConfirmUrl || '';
    document.title = next.title;
    document.querySelectorAll('#main-navigation a').forEach(link => {
      const selected = [...next.querySelectorAll('#main-navigation a')].find(item => item.getAttribute('href') === link.getAttribute('href'))?.hasAttribute('aria-current');
      link.classList.toggle('selected', Boolean(selected));
      if (selected) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    menu?.classList.toggle('has-active', Boolean(next.querySelector('[data-menu]')?.classList.contains('has-active')));
    navigationGroups.forEach(group => {
      if (next.querySelector(`[data-navigation-group="${group.dataset.navigationGroup}"]`)?.open) group.open = true;
    });
    if (isMobileViewport()) setMenuOpen(false);
    saveNavigationState();
    if (options.pop) historyIndex = options.index;
    else history.pushState({jrIndex: ++historyIndex, scroll: [0, 0]}, '', target.href);
    renderedURL = target; viewEpoch++; dirtyForms.clear(); submitting = false;
    if (!(prefetched && !prefetched.full) && target.pathname === '/' && target.search) {
      const csrfInput = document.querySelector('input[name="csrf"]');
      if (csrfInput) fetch('/navigation/context', {method: 'POST', cache: 'no-store', keepalive: true, body: new URLSearchParams({csrf: csrfInput.value, destination: route(target)})}).catch(() => {});
    }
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
  let link = event.target.closest('a');
  if (!link && !event.target.closest('button, input, select, textarea, label, summary, .quick-status')) {
    const card = event.target.closest('.job-card');
    if (card && !String(window.getSelection?.())) link = card.querySelector('a.job-title');
  }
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
window.addEventListener('pagehide', () => { flushNotes({keepalive: true}); flushLabels({keepalive: true}); clearPrefetches(); cancelAutoFilter(); navigationController?.abort(); refreshController?.abort(); });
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
  const finishDeadline = deadline(controller);
  try {
    const response = await fetch(location.href, {signal: controller.signal, headers: {'X-Job-Radar-Refresh': '1'}, cache: 'no-store'});
    const html = await response.text();
    if (epoch !== viewEpoch || navigationController || controller.signal.aborted || dirtyForms.size) return;
    if (new URL(response.url).pathname === '/login') {
      location.assign('/login?next=' + encodeURIComponent(location.pathname + location.search)); return;
    }
    if (!response.ok || !response.headers.get('content-type')?.includes('text/html')) throw new Error('Progress unavailable');
    const next = new DOMParser().parseFromString(html, 'text/html');
    if (new URL(response.url).origin !== location.origin || route(new URL(response.url)) !== route(new URL(location.href)) || !currentWorkspace(next)) {
      clearPrefetches(); location.reload(); return;
    }
    updateLiveRegions(next, initializeView); refreshDelay = 5000;
  } catch (_) { if (!controller.signal.aborted) refreshDelay = Math.min(refreshDelay * 2, 30000); }
  finally { finishDeadline(); refreshing = false; refreshController = null; scheduleRefresh(); }
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) scheduleRefresh(0);
  else { flushNotes({keepalive: true}); flushLabels({keepalive: true}); clearTimeout(refreshTimer); clearPrefetches(); }
});
scheduleRefresh();
