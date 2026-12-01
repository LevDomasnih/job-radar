export function updateLiveRegions(next, initializeView) {
    const expanded = new Map();
    document.querySelectorAll('[data-live]').forEach(block => {
      block.querySelectorAll('details').forEach((item, index) => {
        const job = item.closest('.run-result');
        const siblings = job ? [...job.querySelectorAll('details')] : [...block.querySelectorAll('details')];
        expanded.set((job?.id || block.dataset.live) + ':' + (job ? siblings.indexOf(item) : index), item.open);
      });
    });
    const shell = window.innerWidth <= 800 && document.documentElement.classList.contains('has-workspace')
      ? document.querySelector('.workspace')
      : null;
    const scroll = shell ? {top: shell.scrollTop, left: shell.scrollLeft} : {top: window.scrollY, left: window.scrollX};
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
    initializeView();
    if (shell) shell.scrollTo(scroll);
    else window.scrollTo(scroll);
}
