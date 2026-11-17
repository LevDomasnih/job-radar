import {owner, uiVersion, deadline} from './workspace-document.js';

export async function saveCriterion(form, beginSave, isCurrent, clearPrefetches) {
  const card = form.closest('.criterion');
  const button = form.querySelector('button');
  const message = card.querySelector('[data-criterion-status]');
  const name = card.querySelector('h3').textContent;
  const enabled = form.elements.enabled.value === 'on';
  const epoch = beginSave();
  button.setAttribute('aria-disabled', 'true');
  form.setAttribute('aria-busy', 'true');
  message.classList.add('sr-only'); message.textContent = 'Saving ' + name + '…';
  const controller = new AbortController();
  const finishDeadline = deadline(controller);
  try {
    const response = await fetch(form.action, {method: 'POST', body: new URLSearchParams(new FormData(form)),
      headers: {Accept: 'application/json'}, signal: controller.signal, cache: 'no-store', redirect: 'error'});
    if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Unconfirmed change');
    const saved = await response.json();
    if (saved.owner !== owner || saved.ui !== uiVersion || card.id !== 'criterion-' + saved.criterion || saved.enabled !== enabled) throw new Error('Workspace changed');
    if (!form.isConnected || !isCurrent(epoch)) return;
    button.setAttribute('aria-checked', String(saved.enabled));
    button.title = (saved.enabled ? 'Disable ' : 'Enable ') + name;
    form.elements.enabled.value = saved.enabled ? 'off' : 'on';
    card.dataset.enabled = String(saved.enabled);
    message.textContent = name + (saved.enabled ? ' enabled.' : ' disabled.');
    button.removeAttribute('aria-disabled');
  } catch (_) {
    if (!form.isConnected || !isCurrent(epoch)) return;
    // The server may have committed even if its response was lost. Keep the
    // last confirmed state, stop repeat clicks, and recover through a fresh GET.
    message.classList.remove('sr-only');
    message.textContent = 'Couldn’t confirm the change. ';
    const reload = document.createElement('a'); reload.href = '/criteria';
    reload.dataset.fullNavigation = 'true';
    reload.textContent = 'Reload to check'; message.append(reload);
  } finally {
    finishDeadline(); clearPrefetches(); form.removeAttribute('aria-busy');
  }
}
