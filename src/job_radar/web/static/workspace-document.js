export const owner = document.body.dataset.workspaceUser;
export const uiVersion = document.querySelector('meta[name="job-radar-ui"]')?.content;
export function workspaceURL(value) {
  const url = new URL(value, location.href);
  if (!owner || url.origin !== location.origin || url.username || url.password || url.href.length > 2400 || url.searchParams.has('reset')) return null;
  return /^(?:\/(?:companies(?:\/\d+)?|overview|exports|searches(?:\/(?:presets|from-profile|advanced))?|matches|tracking(?:\/(?:new|\d+(?:\/evaluation)?))?|applications|position-notes|preferences(?:\/(?:location|search|compensation|products|cv|experience|skills|target-role|education|filtering))?|weights|criteria|connections|schedule|evaluation|budget|account|setup|how-it-works|admin|jobs\/\d+(?:\/evaluations\/\d+\/view)?|runs(?:\/[0-9a-f-]{36})?)?)$/.test(url.pathname) ? url : null;
}
export function route(url) { return url.pathname + url.search; }
export function currentWorkspace(next) {
  return next.getElementById('main-content') && next.body.dataset.workspaceUser === owner &&
    next.querySelector('meta[name="job-radar-ui"]')?.content === uiVersion;
}

export function deadline(controller) {
  const timer = setTimeout(() => controller.abort(), 10000);
  return () => clearTimeout(timer);
}
