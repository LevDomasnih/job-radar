/* Editable notes without buttons: save on blur, navigation, or page close — never per keystroke. */
const states = new WeakMap();
const activeForms = new Set();
const RETRY_DELAYS = [2500, 5000];
const TRANSIENT_STATUSES = new Set([429, 502, 503, 504]);

function autoSize(textarea) {
  if (!textarea) return;
  textarea.style.height = 'auto';
  textarea.style.height = `${textarea.scrollHeight}px`;
}

window.addEventListener('resize', () => {
  for (const form of activeForms) {
    if (form.isConnected) autoSize(form.querySelector('[data-note-editor]'));
  }
});

function renderHistory(card, versions) {
  const container = card?.querySelector('[data-note-history-list]');
  if (!container) return;
  container.replaceChildren();
  if (!Array.isArray(versions) || !versions.length) {
    const empty = document.createElement('p');
    empty.className = 'small muted';
    empty.textContent = 'No previous versions yet.';
    container.append(empty);
    return;
  }
  for (const version of versions) {
    const entry = document.createElement('div');
    entry.className = 'note-version';
    const meta = document.createElement('div');
    meta.className = 'note-version-meta';
    const stamp = document.createElement('span');
    stamp.className = 'small muted';
    stamp.textContent = `${String(version.created_at || '').slice(0, 16).replace('T', ' ')} UTC`;
    const restore = document.createElement('button');
    restore.type = 'button';
    restore.className = 'text-button note-restore';
    restore.dataset.noteRestore = version.text || '';
    restore.textContent = 'Restore';
    meta.append(stamp, restore);
    const body = document.createElement('p');
    body.className = 'note-text';
    body.textContent = version.text || '';
    entry.append(meta, body);
    container.append(entry);
  }
}

export async function saveNote(form, {keepalive = false} = {}) {
  const state = states.get(form);
  if (!state) return;
  const textarea = form.querySelector('[data-note-editor]');
  const hashInput = form.querySelector('input[name="notes_hash"]');
  const csrfInput = form.querySelector('input[name="csrf"]');
  const card = form.closest('.note-card');
  const status = card?.querySelector('[data-note-status]');
  if (!textarea || !csrfInput) return;
  if (state.retryTimer) {
    clearTimeout(state.retryTimer);
    state.retryTimer = null;
  }
  const value = textarea.value;
  if (value === state.lastSaved) return;
  if (state.inFlight) {
    if (state.inFlightValue === value) return state.inFlight;
    if (!keepalive) {
      state.queued = true;
      return state.inFlight;
    }
  }
  const body = new URLSearchParams({
    csrf: csrfInput.value,
    notes_hash: hashInput?.value || '',
    text: value,
  });
  const noteTarget = form.querySelector('input[name="note_target"]');
  if (noteTarget) body.set('note_target', noteTarget.value);
  if (status && !keepalive) status.textContent = 'Saving…';
  state.inFlightValue = value;
  const scheduleRetry = () => {
    if (keepalive || !form.isConnected || state.retryCount >= RETRY_DELAYS.length) return false;
    const delay = RETRY_DELAYS[state.retryCount];
    state.retryCount += 1;
    if (status) status.textContent = 'Reconnecting — retrying save…';
    state.retryTimer = setTimeout(() => {
      state.retryTimer = null;
      if (form.isConnected) saveNote(form);
    }, delay);
    return true;
  };
  const task = (async () => {
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        keepalive,
        headers: {'Accept': 'application/json'},
        body,
      });
      if (response.status === 409) {
        state.retryCount = 0;
        if (status) status.textContent = 'Changed in another tab — reload';
        return;
      }
      if (TRANSIENT_STATUSES.has(response.status)) {
        if (!scheduleRetry() && status) status.textContent = 'Could not save — edits kept in editor';
        return;
      }
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
        state.retryCount = 0;
        if (status) status.textContent = 'Could not save';
        return;
      }
      const data = await response.json();
      state.lastSaved = value;
      state.retryCount = 0;
      if (hashInput && typeof data.notes_hash === 'string') hashInput.value = data.notes_hash;
      renderHistory(card, data.versions);
      if (status) status.textContent = 'Saved';
    } catch (_) {
      if (!scheduleRetry() && status && !keepalive) status.textContent = 'Could not save — edits kept in editor';
    } finally {
      state.inFlight = null;
      state.inFlightValue = null;
      if (state.queued) {
        state.queued = false;
        saveNote(form);
      }
    }
  })();
  state.inFlight = task;
  return keepalive ? undefined : task;
}

export async function flushNotes({keepalive = false} = {}) {
  const tasks = [];
  for (const form of [...activeForms]) {
    if (!form.isConnected) {
      activeForms.delete(form);
      continue;
    }
    tasks.push(saveNote(form, {keepalive}));
  }
  if (!keepalive) await Promise.allSettled(tasks);
}

export function initializeNotes() {
  for (const form of [...activeForms]) {
    if (!form.isConnected) activeForms.delete(form);
  }
  document.querySelectorAll('form[data-note-autosave]').forEach(form => {
    if (states.has(form)) {
      activeForms.add(form);
      return;
    }
    const textarea = form.querySelector('[data-note-editor]');
    if (!textarea) return;
    states.set(form, {lastSaved: textarea.value, inFlight: null, inFlightValue: null, queued: false, retryTimer: null, retryCount: 0});
    activeForms.add(form);
    autoSize(textarea);
    textarea.addEventListener('input', () => {
      autoSize(textarea);
      const st = states.get(form);
      if (st) {
        st.retryCount = 0;
        if (st.retryTimer) {
          clearTimeout(st.retryTimer);
          st.retryTimer = null;
        }
      }
    });
    textarea.addEventListener('blur', () => { saveNote(form); });
    const card = form.closest('.note-card');
    card?.addEventListener('click', event => {
      const restore = event.target.closest('[data-note-restore]');
      if (!restore) return;
      textarea.value = restore.dataset.noteRestore || '';
      autoSize(textarea);
      const details = card.querySelector('[data-note-history]');
      if (details) details.open = false;
      saveNote(form);
      textarea.focus();
    });
  });
}
