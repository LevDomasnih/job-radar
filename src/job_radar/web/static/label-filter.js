/* Fast local combobox for Inbox / Want-to-Apply label filtering (zero backend calls while typing). */
let popover = null;
let activeInput = null;
let activeIndex = -1;
let currentOptions = [];
let labelSeq = 0;

function readCatalog() {
  const el = document.querySelector('[data-label-catalog]');
  if (!el) return [];
  try {
    const parsed = JSON.parse(el.textContent || '[]');
    return Array.isArray(parsed) ? parsed : [];
  } catch (_) {
    return [];
  }
}

function matchCatalog(query) {
  const catalog = readCatalog();
  const q = String(query || '').trim().toLowerCase();
  if (!q) return catalog.slice(0, 12);
  const prefix = [];
  const contains = [];
  for (const item of catalog) {
    const name = String(item[0] || '');
    const lower = name.toLowerCase();
    if (lower.startsWith(q)) prefix.push(item);
    else if (lower.includes(q)) contains.push(item);
  }
  return [...prefix, ...contains].slice(0, 12);
}

function ensurePopover() {
  if (popover) return popover;
  popover = document.createElement('div');
  popover.className = 'label-popover';
  popover.setAttribute('role', 'listbox');
  popover.setAttribute('aria-label', 'Matching labels');
  popover.hidden = true;
  popover.addEventListener('mousedown', event => {
    if (event.target.closest('[data-label-option]')) event.preventDefault();
  });
  popover.addEventListener('click', event => {
    const btn = event.target.closest('[data-label-option]');
    if (!btn || !activeInput) return;
    selectLabel(activeInput, btn.dataset.labelOption || '');
  });
  document.body.append(popover);
  return popover;
}

function syncClear(input) {
  const clear = input.closest('.label-field')?.querySelector('.label-clear');
  if (clear) clear.hidden = !input.value.trim();
}

function applyFilter(input) {
  syncClear(input);
  input.dispatchEvent(new Event('change', {bubbles: true}));
}

function selectLabel(input, value) {
  input.value = value;
  closeLabelFilter();
  applyFilter(input);
  input.focus();
}

function renderPopover() {
  if (!popover || !activeInput) return;
  currentOptions = matchCatalog(activeInput.value);
  activeIndex = currentOptions.length ? Math.min(activeIndex, currentOptions.length - 1) : -1;
  popover.replaceChildren();
  if (!currentOptions.length) {
    const empty = document.createElement('div');
    empty.className = 'label-popover-empty small muted';
    empty.textContent = 'No matching labels in this view';
    popover.append(empty);
    return;
  }
  currentOptions.forEach(([name, count], idx) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'label-option' + (idx === activeIndex ? ' is-active' : '');
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', idx === activeIndex ? 'true' : 'false');
    btn.dataset.labelOption = name;
    const labelSpan = document.createElement('span');
    labelSpan.className = 'label-option-name';
    labelSpan.textContent = name;
    const countSpan = document.createElement('span');
    countSpan.className = 'label-option-count';
    countSpan.textContent = String(count);
    btn.append(labelSpan, countSpan);
    popover.append(btn);
  });
}

function positionPopover() {
  if (!popover || popover.hidden || !activeInput) return;
  const anchor = activeInput.closest('.label-field') || activeInput;
  const rect = anchor.getBoundingClientRect();
  const gap = 4;
  popover.style.minWidth = `${Math.round(rect.width)}px`;
  popover.style.top = `${Math.round(rect.bottom + gap + window.scrollY)}px`;
  let left = rect.left;
  const width = Math.max(rect.width, popover.getBoundingClientRect().width);
  if (left + width > window.innerWidth - 8) {
    left = Math.max(8, window.innerWidth - width - 8);
  }
  popover.style.left = `${Math.round(left + window.scrollX)}px`;
}

function openPopover(input) {
  const pop = ensurePopover();
  activeInput = input;
  activeIndex = -1;
  renderPopover();
  pop.hidden = false;
  positionPopover();
}

export function closeLabelFilter() {
  if (popover) popover.hidden = true;
  activeInput = null;
  activeIndex = -1;
}

document.addEventListener('mousedown', event => {
  if (!popover || popover.hidden || !activeInput) return;
  if (popover.contains(event.target)) return;
  const field = activeInput.closest('.label-field');
  if (field && field.contains(event.target)) return;
  closeLabelFilter();
});

window.addEventListener('resize', positionPopover);

export function initializeLabelFilters(root = document) {
  root.querySelectorAll('input[data-label-filter]:not([data-label-enhanced])').forEach(input => {
    input.dataset.labelEnhanced = '1';
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.autocomplete = 'off';

    const wrapper = document.createElement('span');
    wrapper.className = 'label-field';
    const parentLabel = input.parentElement?.tagName === 'LABEL' ? input.parentElement : null;
    if (parentLabel) {
      if (!input.id) input.id = `label-filter-${++labelSeq}`;
      parentLabel.htmlFor = input.id;
      const group = document.createElement('div');
      group.className = 'label-field-group';
      parentLabel.parentNode.insertBefore(group, parentLabel);
      group.append(parentLabel, wrapper);
      wrapper.append(input);
    } else {
      input.parentNode.insertBefore(wrapper, input);
      wrapper.append(input);
    }

    const clear = document.createElement('button');
    clear.type = 'button';
    clear.className = 'label-clear';
    clear.setAttribute('aria-label', 'Clear label filter');
    clear.tabIndex = -1;
    clear.textContent = '×';
    clear.hidden = !input.value.trim();
    clear.addEventListener('click', () => {
      selectLabel(input, '');
    });
    wrapper.append(clear);

    input.addEventListener('focus', () => openPopover(input));
    input.addEventListener('click', () => {
      if (activeInput !== input || !popover || popover.hidden) openPopover(input);
    });
    input.addEventListener('input', () => {
      syncClear(input);
      if (activeInput !== input || !popover || popover.hidden) openPopover(input);
      else { activeIndex = -1; renderPopover(); positionPopover(); }
    });
    input.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        if (!popover || popover.hidden) openPopover(input);
        if (currentOptions.length) {
          activeIndex = (activeIndex + 1) % currentOptions.length;
          renderPopover();
        }
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        if (currentOptions.length) {
          activeIndex = activeIndex <= 0 ? currentOptions.length - 1 : activeIndex - 1;
          renderPopover();
        }
      } else if (event.key === 'Enter') {
        event.preventDefault();
        if (activeIndex >= 0 && currentOptions[activeIndex]) {
          selectLabel(input, currentOptions[activeIndex][0]);
        } else {
          closeLabelFilter();
          applyFilter(input);
        }
      } else if (event.key === 'Escape') {
        closeLabelFilter();
      }
    });
  });
}
