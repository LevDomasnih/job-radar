/* Progressive monochrome console date picker wrapping native <input type="date">. */
const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
const WEEKDAYS = ['Mo','Tu','We','Th','Fr','Sa','Su'];

let popover = null;
let activeInput = null;
let viewYear = 0;
let viewMonth = 0;
let dateSeq = 0;

function pad(n) { return String(n).padStart(2, '0'); }
function toISO(y, m, d) { return `${y}-${pad(m + 1)}-${pad(d)}`; }
function todayISO() {
  const now = new Date();
  return toISO(now.getFullYear(), now.getMonth(), now.getDate());
}
function parseISO(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || '').trim());
  if (!m) return null;
  const y = Number(m[1]), mo = Number(m[2]) - 1, d = Number(m[3]);
  const dt = new Date(y, mo, d);
  if (dt.getFullYear() !== y || dt.getMonth() !== mo || dt.getDate() !== d) return null;
  return {y, m: mo, d};
}
function isDisabled(iso, input) {
  const min = input.dataset.dateMin;
  const max = input.dataset.dateMax;
  return Boolean((min && iso < min) || (max && iso > max));
}

function ensurePopover() {
  if (popover) return popover;
  popover = document.createElement('div');
  popover.className = 'date-popover';
  popover.setAttribute('role', 'dialog');
  popover.setAttribute('aria-label', 'Choose date');
  popover.hidden = true;
  popover.addEventListener('mousedown', event => {
    if (event.target.closest('button')) event.preventDefault();
  });
  popover.addEventListener('click', event => {
    const btn = event.target.closest('button');
    if (!btn || !activeInput) return;
    if (btn.dataset.nav) {
      const delta = Number(btn.dataset.nav);
      const next = new Date(viewYear, viewMonth + delta, 1);
      viewYear = next.getFullYear();
      viewMonth = next.getMonth();
      renderPopover();
    } else if (btn.dataset.iso !== undefined) {
      applyValue(activeInput, btn.dataset.iso);
      closeDatePicker();
      activeInput?.focus();
    }
  });
  document.body.append(popover);
  return popover;
}

function applyValue(input, value) {
  if (input.value === value) return;
  input.value = value;
  syncClear(input);
  input.dispatchEvent(new Event('input', {bubbles: true}));
  input.dispatchEvent(new Event('change', {bubbles: true}));
}

function syncClear(input) {
  const clear = input.closest('.date-field')?.querySelector('.date-clear');
  if (clear) clear.hidden = !input.value.trim();
}

function renderPopover() {
  if (!popover || !activeInput) return;
  const selected = activeInput.value.trim();
  const today = todayISO();
  const first = new Date(viewYear, viewMonth, 1);
  const startOffset = (first.getDay() + 6) % 7; // Monday-first
  const startDate = new Date(viewYear, viewMonth, 1 - startOffset);

  const header = document.createElement('div');
  header.className = 'date-popover-header';
  const prev = document.createElement('button');
  prev.type = 'button'; prev.className = 'date-nav'; prev.dataset.nav = '-1'; prev.setAttribute('aria-label', 'Previous month'); prev.textContent = '←';
  const title = document.createElement('span');
  title.className = 'date-popover-title'; title.textContent = `${MONTHS[viewMonth]} ${viewYear}`;
  const next = document.createElement('button');
  next.type = 'button'; next.className = 'date-nav'; next.dataset.nav = '1'; next.setAttribute('aria-label', 'Next month'); next.textContent = '→';
  header.append(prev, title, next);

  const weekdays = document.createElement('div');
  weekdays.className = 'date-popover-weekdays';
  for (const wd of WEEKDAYS) {
    const span = document.createElement('span');
    span.textContent = wd;
    weekdays.append(span);
  }

  const grid = document.createElement('div');
  grid.className = 'date-popover-grid';
  for (let i = 0; i < 42; i++) {
    const dt = new Date(startDate.getFullYear(), startDate.getMonth(), startDate.getDate() + i);
    const iso = toISO(dt.getFullYear(), dt.getMonth(), dt.getDate());
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'date-day';
    btn.textContent = String(dt.getDate());
    btn.dataset.iso = iso;
    if (dt.getMonth() !== viewMonth) btn.classList.add('is-outside');
    if (iso === today) btn.classList.add('is-today');
    if (iso === selected) { btn.classList.add('is-selected'); btn.setAttribute('aria-pressed', 'true'); }
    if (isDisabled(iso, activeInput)) btn.disabled = true;
    grid.append(btn);
  }

  const footer = document.createElement('div');
  footer.className = 'date-popover-footer';
  const todayBtn = document.createElement('button');
  todayBtn.type = 'button'; todayBtn.className = 'text-button'; todayBtn.textContent = 'Today'; todayBtn.dataset.iso = today;
  if (isDisabled(today, activeInput)) todayBtn.disabled = true;
  footer.append(todayBtn);
  if (selected) {
    const clearBtn = document.createElement('button');
    clearBtn.type = 'button'; clearBtn.className = 'text-button'; clearBtn.textContent = 'Clear'; clearBtn.dataset.iso = '';
    footer.append(clearBtn);
  }

  popover.replaceChildren(header, weekdays, grid, footer);
}

function positionPopover() {
  if (!popover || popover.hidden || !activeInput) return;
  const anchor = activeInput.closest('.date-field') || activeInput;
  const rect = anchor.getBoundingClientRect();
  const popRect = popover.getBoundingClientRect();
  const gap = 6;
  let top = rect.bottom + gap;
  if (top + popRect.height > window.innerHeight - 8 && rect.top - popRect.height - gap >= 8) {
    top = rect.top - popRect.height - gap;
  }
  let left = rect.left;
  if (left + popRect.width > window.innerWidth - 8) {
    left = Math.max(8, window.innerWidth - popRect.width - 8);
  }
  popover.style.top = `${Math.round(top + window.scrollY)}px`;
  popover.style.left = `${Math.round(left + window.scrollX)}px`;
}

function openDatePicker(input) {
  const pop = ensurePopover();
  activeInput = input;
  const parsed = parseISO(input.value) || parseISO(input.dataset.dateMax && todayISO() > input.dataset.dateMax ? input.dataset.dateMax : todayISO());
  viewYear = parsed.y;
  viewMonth = parsed.m;
  renderPopover();
  pop.hidden = false;
  positionPopover();
}

export function closeDatePicker() {
  if (popover) popover.hidden = true;
  activeInput = null;
}

document.addEventListener('mousedown', event => {
  if (!popover || popover.hidden || !activeInput) return;
  if (popover.contains(event.target)) return;
  const field = activeInput.closest('.date-field');
  if (field && field.contains(event.target)) return;
  closeDatePicker();
});

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && popover && !popover.hidden) {
    const target = activeInput;
    closeDatePicker();
    target?.focus();
  }
});

window.addEventListener('resize', positionPopover);

function clickedOnText(input, event) {
  const text = input.value.trim();
  if (!text) return false;
  const style = getComputedStyle(input);
  const paddingLeft = parseFloat(style.paddingLeft) || 0;
  const canvas = clickedOnText._c || (clickedOnText._c = document.createElement('canvas'));
  const ctx = canvas.getContext('2d');
  if (!ctx) return false;
  ctx.font = style.font;
  const textWidth = ctx.measureText(text).width;
  const clickX = event.clientX - input.getBoundingClientRect().left;
  return clickX >= paddingLeft && clickX <= paddingLeft + textWidth + 6;
}

export function initializeDatePickers(root = document) {
  root.querySelectorAll('input[type="date"]:not([data-date-enhanced])').forEach(input => {
    input.dataset.dateEnhanced = '1';
    input.dataset.dateMin = input.getAttribute('min') || input.getAttribute('data-min') || '';
    input.dataset.dateMax = input.getAttribute('max') || input.getAttribute('data-max') || '';
    input.type = 'text';
    input.inputMode = 'numeric';
    input.autocomplete = 'off';
    input.placeholder = 'YYYY-MM-DD';
    input.classList.add('date-input');

    const wrapper = document.createElement('span');
    wrapper.className = 'date-field';
    const parentLabel = input.parentElement?.tagName === 'LABEL' ? input.parentElement : null;
    if (parentLabel) {
      if (!input.id) input.id = `date-input-${++dateSeq}`;
      parentLabel.htmlFor = input.id;
      const group = document.createElement('div');
      group.className = 'date-field-group';
      parentLabel.parentNode.insertBefore(group, parentLabel);
      group.append(parentLabel, wrapper);
      wrapper.append(input);
    } else {
      input.parentNode.insertBefore(wrapper, input);
      wrapper.append(input);
    }

    const clear = document.createElement('button');
    clear.type = 'button';
    clear.className = 'date-clear';
    clear.setAttribute('aria-label', 'Clear date');
    clear.tabIndex = -1;
    clear.textContent = '×';
    clear.hidden = !input.value.trim();
    clear.addEventListener('click', () => {
      applyValue(input, '');
      if (activeInput === input) renderPopover();
      input.focus();
    });

    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'date-toggle';
    toggle.setAttribute('aria-label', 'Choose date');
    toggle.innerHTML = '<svg class="icon" aria-hidden="true"><use href="/static/icons.svg#calendar"></use></svg>';
    toggle.addEventListener('click', () => {
      if (activeInput === input && popover && !popover.hidden) closeDatePicker();
      else openDatePicker(input);
    });

    wrapper.append(clear, toggle);

    input.addEventListener('click', event => {
      if (clickedOnText(input, event)) return;
      if (activeInput !== input || !popover || popover.hidden) openDatePicker(input);
    });
    input.addEventListener('input', () => {
      syncClear(input);
      if (activeInput === input && popover && !popover.hidden) {
        const parsed = parseISO(input.value);
        if (parsed) { viewYear = parsed.y; viewMonth = parsed.m; }
        renderPopover();
      }
    });
    input.addEventListener('change', () => { syncClear(input); });
  });
}
