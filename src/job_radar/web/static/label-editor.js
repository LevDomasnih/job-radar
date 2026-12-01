/* Inline click-to-edit CSV personal labels on Job Detail: click chips -> CSV input -> Enter/blur saves. */
const states = new WeakMap();
const activeEditors = new Set();

function parseCsv(raw) {
  return String(raw || '')
    .split(',')
    .map(part => part.trim().slice(0, 80))
    .filter(Boolean)
    .slice(0, 20);
}

function renderChips(display, systemLabels, personalLabels) {
  display.replaceChildren();
  const seen = new Set();
  const appendTag = (text, tone = '') => {
    const clean = String(text || '').trim();
    const key = clean.toLowerCase();
    if (!clean || seen.has(key)) return;
    seen.add(key);
    const span = document.createElement('span');
    span.className = tone ? `tag ${tone}` : 'tag';
    span.textContent = clean;
    display.append(span);
  };
  for (const entry of systemLabels) {
    if (Array.isArray(entry)) appendTag(entry[0], entry[1] || '');
  }
  for (const label of personalLabels) {
    appendTag(label);
  }
  if (!display.children.length) {
    const plus = document.createElement('span');
    plus.className = 'tag label-empty-chip';
    plus.textContent = '+';
    display.append(plus);
  }
}

async function saveLabels(shell, {keepalive = false} = {}) {
  const state = states.get(shell);
  if (!state) return;
  const input = shell.querySelector('.label-inline-input');
  const display = shell.querySelector('[data-position-labels]');
  const card = shell.closest('.label-card');
  const status = card?.querySelector('[data-labels-status]');
  if (!input || !display) return;
  const nextList = parseCsv(input.value);
  const normalized = nextList.join(', ');
  if (normalized === state.lastSaved) {
    closeEditor(shell, false);
    return;
  }
  if (state.inFlight) return state.inFlight;
  const body = new URLSearchParams({
    csrf: shell.dataset.csrf || '',
    labels: normalized,
  });
  if (status) status.textContent = 'Saving…';
  const task = fetch(shell.dataset.action || location.pathname, {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    keepalive,
    headers: {
      'Accept': 'application/json',
      'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
    },
    body: body.toString(),
  }).then(async response => {
    if (!response.ok) {
      let detail = 'Could not save labels.';
      try {
        const data = await response.json();
        if (data?.detail) detail = String(data.detail);
      } catch (_) {}
      throw new Error(detail);
    }
    const payload = await response.json();
    const saved = Array.isArray(payload?.labels) ? payload.labels : nextList;
    state.lastSaved = saved.join(', ');
    shell.dataset.personalLabels = state.lastSaved;
    input.value = state.lastSaved;
    const fallbackInput = card?.querySelector('.label-fallback-form input[name="labels"]');
    if (fallbackInput) fallbackInput.value = state.lastSaved;
    renderChips(display, state.systemLabels, saved);
    closeEditor(shell, false);
    if (status) status.textContent = 'Saved';
  }).catch(err => {
    if (status) status.textContent = err?.message || 'Could not save labels.';
  }).finally(() => {
    state.inFlight = null;
  });
  state.inFlight = task;
  return task;
}

function openEditor(shell) {
  const state = states.get(shell);
  if (!state || state.editing) return;
  const display = shell.querySelector('[data-position-labels]');
  const input = shell.querySelector('.label-inline-input');
  const status = shell.closest('.label-card')?.querySelector('[data-labels-status]');
  if (!display || !input) return;
  state.editing = true;
  if (status) status.textContent = '';
  input.value = state.lastSaved;
  display.hidden = true;
  input.hidden = false;
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

function closeEditor(shell, restoreFocus = false) {
  const state = states.get(shell);
  if (!state || !state.editing) return;
  const display = shell.querySelector('[data-position-labels]');
  const input = shell.querySelector('.label-inline-input');
  if (!display || !input) return;
  state.editing = false;
  input.hidden = true;
  display.hidden = false;
  if (restoreFocus) display.focus();
}

export function initializeLabelEditors(root = document) {
  for (const shell of [...activeEditors]) {
    if (!shell.isConnected) activeEditors.delete(shell);
  }
  // Open #ratings-evidence automatically when jumping directly to a #finding-* anchor.
  if (location.hash.startsWith('#finding-')) {
    const ratings = document.getElementById('ratings-evidence');
    if (ratings && ratings.tagName === 'DETAILS') ratings.open = true;
    const target = document.getElementById(location.hash.slice(1));
    if (target && target.tagName === 'DETAILS') target.open = true;
  }
  root.querySelectorAll('[data-label-editor]').forEach(shell => {
    if (states.has(shell)) return;
    let systemLabels = [];
    try {
      const parsed = JSON.parse(shell.dataset.systemLabels || '[]');
      if (Array.isArray(parsed)) systemLabels = parsed;
    } catch (_) {}
    const state = {
      lastSaved: shell.dataset.personalLabels || '',
      systemLabels,
      editing: false,
      inFlight: null,
      cancelling: false,
    };
    states.set(shell, state);
    activeEditors.add(shell);
    const display = shell.querySelector('[data-position-labels]');
    const input = shell.querySelector('.label-inline-input');
    if (!display || !input) return;
    display.addEventListener('click', () => openEditor(shell));
    display.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openEditor(shell);
      }
    });
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter') {
        event.preventDefault();
        saveLabels(shell);
      } else if (event.key === 'Escape') {
        event.preventDefault();
        state.cancelling = true;
        input.value = state.lastSaved;
        closeEditor(shell, true);
        state.cancelling = false;
      }
    });
    input.addEventListener('blur', () => {
      if (state.cancelling || !state.editing) return;
      saveLabels(shell);
    });
  });
}

export function flushLabels({keepalive = false} = {}) {
  const pending = [];
  for (const shell of [...activeEditors]) {
    if (!shell.isConnected) {
      activeEditors.delete(shell);
      continue;
    }
    const state = states.get(shell);
    if (state?.editing) pending.push(saveLabels(shell, {keepalive}));
    else if (state?.inFlight) pending.push(state.inFlight);
  }
  return Promise.allSettled(pending);
}
