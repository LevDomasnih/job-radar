import {owner, deadline} from './workspace-document.js';

let active = null;

export function initializeTelegramLink() {
  active?.stop();
  active = null;
  const root = document.querySelector('[data-telegram-link]');
  if (!root || !owner) return;
  const message = root.querySelector('[data-telegram-link-status]');
  const expires = Number(root.dataset.linkExpires) * 1000;
  if (!message || !Number.isFinite(expires)) return;
  let timer, controller, stopped = false, delay = 2000;
  message.hidden = false;
  const terminal = {
    expired: 'This link has expired. Return to Notifications to connect again.',
    replaced: 'A newer connection link was created. Return to Notifications to continue.',
    conflict: 'This Telegram account is linked to another Job Radar account. Return to Notifications to resolve it.',
    inactive: 'This connection request is no longer active. Return to Notifications to connect again.',
  };
  function stop() {
    stopped = true;
    clearTimeout(timer);
    controller?.abort();
  }
  function schedule(wait = delay) {
    clearTimeout(timer);
    if (!stopped && root.isConnected && !document.hidden) timer = setTimeout(check, wait);
  }
  async function check() {
    if (stopped || controller || !root.isConnected || document.hidden) return;
    controller = new AbortController();
    const finishDeadline = deadline(controller);
    try {
      const response = await fetch('/connections/telegram/link-status', {
        signal: controller.signal, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: {'Accept': 'application/json', 'X-Job-Radar-Refresh': '1',
          'X-Job-Radar-Link-Attempt': root.dataset.linkAttempt, 'X-Job-Radar-Link-Baseline': root.dataset.linkBaseline},
      });
      if (stopped || !root.isConnected || document.hidden) return;
      if (response.status === 401 || response.status === 403) {
        message.textContent = 'Sign in again to check your Telegram connection.';
        stop(); return;
      }
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Unavailable');
      const result = await response.json();
      if (stopped || !root.isConnected || document.hidden) return;
      if (result.owner !== owner) {
        message.textContent = 'Your signed-in account changed. Return to Notifications to continue.';
        stop(); return;
      }
      if (result.status === 'connected') {
        stop();
        location.replace('/connections?section=notifications#telegram');
        return;
      }
      if (terminal[result.status]) {
        message.textContent = terminal[result.status];
        stop(); return;
      }
      if (result.status !== 'pending') throw new Error('Unavailable');
      message.textContent = 'Waiting for Start in Telegram. This tab will return to Notifications once connected.';
      delay = 2000;
    } catch (_) {
      if (!stopped && root.isConnected && !document.hidden) {
        message.textContent = 'Connection check unavailable. Retrying shortly; you can also return to Notifications.';
        delay = Math.min(delay * 2, 15000);
      }
    } finally {
      finishDeadline(); controller = null;
      if (!stopped && Date.now() >= expires) {
        message.textContent = terminal.expired;
        stop();
      }
      schedule();
    }
  }
  active = {stop, resume: () => schedule(0), pause: () => {clearTimeout(timer); controller?.abort();}};
  schedule(0);
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) active?.pause();
  else active?.resume();
});
window.addEventListener('focus', () => active?.resume());
window.addEventListener('pagehide', () => active?.stop());
