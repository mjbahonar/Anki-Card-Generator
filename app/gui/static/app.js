'use strict';
// Settings GUI for config.toml. All interface text comes from app/gui/i18n.py.

const $ = (selector) => document.querySelector(selector);
const state = {
  token: '', lang: document.documentElement.dataset.savedLang || localStorage.getItem('gui.lang') || 'en', strings: {}, info: null,
  schema: null, fields: new Map(), baseline: new Map(), values: new Map(), invalid: new Set(),
  order: [], baseOrder: [], decks: [], baseDecks: [], tab: localStorage.getItem('gui.tab') || 'languages', open: new Set(),
  job: { running: false }, logNext: 0, poller: null, busy: false,
};

const ICONS = {
  languages: '<path d="M3 5h12M9 3v2m1.5 0c-1 4-3.5 7-6.5 8.5M6 9c1.2 2 3.2 3.6 5.5 4.5"/><path d="M13 21l4-9 4 9m-6.8-3h5.6"/>',
  input: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 3v18"/>',
  dictionaries: '<path d="M5 4.5A2.5 2.5 0 0 1 7.5 2H19v17H7.5A2.5 2.5 0 0 0 5 21.5z"/><path d="M5 19.5V4.5M9 7h6M9 11h4"/>',
  cards: '<rect x="3" y="6" width="13" height="15" rx="2"/><path d="M8 3h11a2 2 0 0 1 2 2v12"/>',
  audio: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
  output: '<path d="M12 3v12m0 0-4-4m4 4 4-4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  appearance: '<circle cx="12" cy="12" r="9"/><circle cx="8.5" cy="10" r="1.2"/><circle cx="12" cy="7.5" r="1.2"/><circle cx="15.5" cy="10" r="1.2"/><path d="M12 21a2.5 2.5 0 0 1 0-5h2a3 3 0 0 0 3-3"/>',
  advanced: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  dictionary: '<path d="M4 4.5A2.5 2.5 0 0 1 6.5 2H20v17H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M4 21.5A2.5 2.5 0 0 1 6.5 19H20v3H6.5"/><circle cx="11.5" cy="9.5" r="3"/><path d="m14 12 2.5 2.5"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  setup: '<path d="M12 3v11m0 0-4-4m4 4 4-4"/><rect x="3" y="16" width="18" height="5" rx="1.5"/><path d="M17 18.5h.01"/>',
  other: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
};
// Flags for the interface language picker, drawn inline (flag emoji do not render on Windows).
function usFlag() {
  const stripe = 20 / 13;
  let svg = '<rect width="30" height="20" fill="#b22234"/>';
  for (let i = 1; i < 13; i += 2) svg += `<rect y="${(i * stripe).toFixed(3)}" width="30" height="${stripe.toFixed(3)}" fill="#fff"/>`;
  svg += `<rect width="12" height="${(7 * stripe).toFixed(3)}" fill="#3c3b6e"/>`;
  for (let row = 0; row < 5; row += 1) {
    for (let col = 0; col < 6 - (row % 2); col += 1) {
      svg += `<circle cx="${(1.1 + col * 2 + (row % 2)).toFixed(2)}" cy="${(1.1 + row * 2.05).toFixed(2)}" r="0.42" fill="#fff"/>`;
    }
  }
  return svg;
}
const FLAGS = {
  us: usFlag(),
  // Iran's lion-and-sun flag, simplified for a small icon: tricolour, the sun rising behind a lion that
  // faces left with a raised sword.
  'ir-lion-sun': '<rect width="30" height="20" fill="#fff"/><rect width="30" height="6.67" fill="#239f40"/>'
    + '<rect y="13.33" width="30" height="6.67" fill="#da0000"/>'
    + '<g stroke="#f2a900" stroke-width="0.5" stroke-linecap="round">'
    + [0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330].map((a) => {
      const r = Math.PI * a / 180;
      return `<line x1="${(16.9 + 1.6 * Math.cos(r)).toFixed(2)}" y1="${(8.2 + 1.6 * Math.sin(r)).toFixed(2)}" x2="${(16.9 + 2.5 * Math.cos(r)).toFixed(2)}" y2="${(8.2 + 2.5 * Math.sin(r)).toFixed(2)}"/>`;
    }).join('') + '</g>'
    + '<circle cx="16.9" cy="8.2" r="1.6" fill="#f7b500"/>'
    + '<g fill="#c8901c">'
    + '<rect x="12.6" y="9.45" width="5.2" height="1.75" rx="0.85"/>'
    + '<rect x="12.85" y="10.6" width="0.5" height="2.05" rx="0.2"/><rect x="13.7" y="10.6" width="0.5" height="2.05" rx="0.2"/>'
    + '<rect x="16.35" y="10.6" width="0.5" height="2.05" rx="0.2"/><rect x="17.15" y="10.6" width="0.5" height="2.05" rx="0.2"/>'
    + '</g>'
    + '<path d="M17.7 10c.7-.2 1-.8 1-1.6" fill="none" stroke="#c8901c" stroke-width="0.4" stroke-linecap="round"/>'
    + '<circle cx="18.7" cy="8.3" r="0.4" fill="#9a6410"/>'
    + '<circle cx="12.75" cy="9.35" r="1.35" fill="#9a6410"/>'
    + '<circle cx="12.25" cy="9.45" r="0.75" fill="#d9a43a"/>'
    + '<circle cx="11.95" cy="9.3" r="0.12" fill="#3a2a10"/>'
    + '<line x1="13.25" y1="9.7" x2="11.6" y2="6.35" stroke="#9aa0a6" stroke-width="0.38" stroke-linecap="round"/>'
    + '<line x1="12.45" y1="8.35" x2="13.35" y2="7.95" stroke="#9aa0a6" stroke-width="0.32" stroke-linecap="round"/>',
};
const flagIcon = (code) => (FLAGS[code] ? `<svg class="flag" viewBox="0 0 30 20" aria-hidden="true">${FLAGS[code]}</svg>` : '');

const CHEVRON_UP = '<svg viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/></svg>';
const CHEVRON_DOWN = '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>';

// ---------------------------------------------------------------- helpers
function t(key, vars = {}, fallback) {
  let text = state.strings[key] ?? fallback ?? key;
  for (const [name, value] of Object.entries(vars)) text = text.replaceAll('{' + name + '}', value);
  return text;
}
const dotted = (path) => path.join('.');
const humanize = (key) => key.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
const clone = (value) => (Array.isArray(value) ? [...value] : value);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key === 'html') node.innerHTML = value; // Only used for built-in icons.
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) if (child !== null && child !== undefined) node.append(child);
  return node;
}
// The name of a language code in the window's language: no -> Norwegian; '' for a code that is none.
function languageName(code) {
  try {
    const name = new Intl.DisplayNames([state.lang || 'en'], { type: 'language', fallback: 'none' }).of(code.trim());
    return name ? name.replace(/^./, (c) => c.toUpperCase()) : '';
  } catch { return ''; }
}
function fieldLabel(field) {
  if (dotted(field.path.slice(0, -1)) === 'audio.word') return languageName(field.key) || humanize(field.key);
  return t('field.' + dotted(field.path), {}, state.strings['field.' + field.key] ?? humanize(field.key));
}
// google_tts -> Google voice, lexin -> Lexin; other values (xlsx) as they are.
const optionName = (value) => t('option.' + value, {}, state.strings['source.' + value] ?? value);
function groupTitle(group) {
  const id = dotted(group.path);
  if (group.path[0] === 'sources') return t('source.' + group.path[1], {}, humanize(group.path[1]));
  return t('group.' + id, {}, humanize(group.path[group.path.length - 1] || 'Settings'));
}

async function api(method, url, body) {
  let response;
  try {
    response = await fetch(url, {
      method, headers: { 'X-GUI-Token': state.token, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw { status: 0, error: t('error.network') };
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw { status: response.status, error: data.error || response.statusText };
  return data;
}

async function download(url, body, fallbackName) {
  let response;
  try {
    response = await fetch(url, {
      method: 'POST', headers: { 'X-GUI-Token': state.token, 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
  } catch {
    throw { status: 0, error: t('error.network') };
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw { status: response.status, error: data.error || response.statusText };
  }
  const name = response.headers.get('X-Filename') || fallbackName;
  const link = el('a', { href: URL.createObjectURL(await response.blob()), download: name, hidden: true });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  return name;
}

function banner(kind, text) {
  const node = $('#banner');
  node.hidden = !text;
  node.className = 'banner ' + kind;
  node.textContent = text || '';
}

function confirmBox(text) {
  const dialog = $('#confirm');
  $('#confirm-text').textContent = text;
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener('close', () => resolve(dialog.returnValue === 'ok'), { once: true }));
}

// ---------------------------------------------------------------- state
function changedPaths() {
  return [...state.values.keys()].filter((key) => !same(state.values.get(key), state.baseline.get(key)));
}
function orderChanged() { return !same(state.order, state.baseOrder); }
function decksChanged() { return !same(state.decks, state.baseDecks); }
function workersOnly() {
  const keys = changedPaths();
  return keys.length > 0 && !orderChanged() && !decksChanged()
    && keys.every((key) => key === 'runtime.parallel_lookups' || key === 'runtime.worker_proxies');
}
function dirtyCount() { return changedPaths().length + (orderChanged() ? 1 : 0) + (decksChanged() ? 1 : 0); }
function tabDirty(tab) {
  const changed = new Set(changedPaths());
  return tab.groups.some((g) => g.fields.some((f) => changed.has(dotted(f.path))))
    || (tab.id === 'dictionaries' && orderChanged())
    || (tab.groups.some((g) => dotted(g.path) === 'anki') && decksChanged());
}

function setValue(field, value) {
  state.values.set(dotted(field.path), value);
  refreshChrome();
}

async function load(keepBanner = false) {
  const info = await api('GET', '/api/state?lang=' + encodeURIComponent(state.lang));
  state.info = info;
  state.strings = info.strings;
  const meta = info.strings._meta || { dir: 'ltr' };
  document.documentElement.dir = meta.dir;
  document.documentElement.lang = state.lang;
  document.title = t('app.title') + ' — ' + t('app.subtitle');
  document.querySelectorAll('[data-t]').forEach((node) => { node.textContent = t(node.dataset.t); });
  document.querySelectorAll('[data-t-title]').forEach((node) => { node.title = t(node.dataset.tTitle); });
  document.querySelectorAll('[data-t-label]').forEach((node) => { node.setAttribute('aria-label', t(node.dataset.tLabel)); });
  $('#version').textContent = 'v' + info.app_version;
  $('#config-path').textContent = info.config_path;

  renderLanguagePicker(info.languages);
  renderLookButtons();
  $('#log').dataset.empty = t('log.empty');
  $('#find').placeholder = t('find.placeholder');
  $('#find').setAttribute('aria-label', t('find.placeholder'));
  $('#find').title = t('find.placeholder') + ' (Ctrl+K)';
  if (look.rail && look.logOpen) showLog(true);
  $('#language-picker').hidden = info.languages.length < 2;

  state.schema = info.schema;
  info.schema.tabs.push({ id: 'dictionary', groups: [] }, { id: 'database', groups: [] }, { id: 'setup', groups: [] }); // Not part of config.toml.
  state.fields.clear(); state.baseline.clear(); state.values.clear(); state.invalid.clear();
  for (const tab of info.schema.tabs) for (const group of tab.groups) for (const field of group.fields) {
    const key = dotted(field.path);
    state.fields.set(key, field);
    state.baseline.set(key, clone(field.value));
    state.values.set(key, clone(field.value));
  }
  state.order = [...info.schema.sources_order];
  state.baseOrder = [...info.schema.sources_order];
  state.baseDecks = info.schema.decks.map((d) => [...d]);
  state.decks = info.schema.decks.map((d) => [...d]);
  const active = [state.values.get('anki.deck_name'), state.values.get('anki.deck_id')];
  // A deck in use but not in the saved list is added, and stored on the next save.
  if (active[0] !== undefined && !state.decks.some((d) => same(d, active))) state.decks.unshift(active);
  if (!info.schema.tabs.some((tab) => tab.id === state.tab)) state.tab = info.schema.tabs[0].id;
  if (!keepBanner) banner('', '');
  render();
  if (info.job && info.job.running && !state.poller) { state.logNext = 0; $('#log').textContent = ''; poll(); }
}

function renderLanguagePicker(languages) {
  const current = languages.find((l) => l.code === state.lang) || languages[0];
  $('#language-button').innerHTML = flagIcon(current.flag) + '<span class="lang-name"></span><span class="lang-caret">▾</span>';
  $('#language-button .lang-name').textContent = current.name;
  $('#language-menu').replaceChildren(...languages.map((l) => {
    const item = el('li', {
      role: 'option', tabindex: '-1', 'aria-selected': String(l.code === state.lang), 'data-code': l.code,
      onclick: () => chooseLanguage(l.code),
      onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); chooseLanguage(l.code); } },
    }, el('span', { html: flagIcon(l.flag), style: 'display:contents' }), el('span', { class: 'lang-name', text: l.name, dir: l.dir }));
    return item;
  }));
}

// A list that opens from a button: the interface language, the theme and light/dark.
function toggleMenu(select, open) {
  const menu = select.querySelector('.lang-menu');
  const show = open ?? menu.hidden;
  menu.hidden = !show;
  select.querySelector('[aria-haspopup]').setAttribute('aria-expanded', String(show));
  if (show) (menu.querySelector('[aria-selected="true"]') || menu.firstElementChild)?.focus();
}

async function chooseLanguage(code) {
  toggleMenu($('#language-button').parentElement, false);
  if (code === state.lang) return;
  if (dirtyCount() && !(await confirmBox(t('confirm.reload')))) return;
  state.lang = code;
  localStorage.setItem('gui.lang', state.lang);
  look.onSave('lang', state.lang);
  await load();
}

// ---------------------------------------------------------------- rendering
function render() { renderTabs(); renderPage(); refreshChrome(); }

function renderTabs() {
  const nav = $('#tabs');
  const scrolled = nav.scrollLeft;  // Narrow windows: the pages are a row that scrolls.
  nav.replaceChildren(...state.schema.tabs.map((tab) => {
    let extra = null;
    if (tabDirty(tab)) extra = el('span', { class: 'changed', title: t('status.unsaved', { count: '' }) });
    else if (tab.id === 'dictionaries') {
      const on = state.order.filter((k) => state.values.get('sources.' + k + '.enabled')).length;
      extra = el('span', { class: 'count', text: String(on) });
    }
    return el('button', {
      class: 'tab', role: 'tab', 'aria-selected': String(tab.id === state.tab),
      onclick: () => { state.tab = tab.id; localStorage.setItem('gui.tab', tab.id); render(); window.scrollTo(0, 0); },
    }, el('span', { html: `<svg viewBox="0 0 24 24">${ICONS[tab.id] || ICONS.other}</svg>`, style: 'display:contents' }),
    el('span', { text: t('tab.' + tab.id, {}, humanize(tab.id)) }), extra);
  }));
  nav.scrollLeft = scrolled;
}

function renderPage() {
  const tab = state.schema.tabs.find((item) => item.id === state.tab);
  $('#page-title').textContent = t('tab.' + tab.id, {}, humanize(tab.id));
  $('#page-desc').textContent = t('tab.' + tab.id + '.desc', {}, '');
  const page = $('#page');
  document.querySelector('.content')?.classList.toggle('content-wide', tab.id === 'dictionary');
  // Themes with a rail show the run log beside the settings; these two pages use the whole width themselves.
  if (tab.id === 'setup') { document.body.dataset.page = 'settings'; page.replaceChildren(renderSetup()); return; }
  document.body.dataset.page = tab.id === 'dictionary' || tab.id === 'database' ? tab.id : 'settings';
  if (tab.id === 'dictionaries') page.replaceChildren(renderSources(tab));
  else if (tab.id === 'database') page.replaceChildren(renderDatabase());
  else if (tab.id === 'dictionary') page.replaceChildren(renderDictionary());
  else page.replaceChildren(...tab.groups.map(renderGroup),
    ...(tab.id === 'input' ? [renderTemplateCard()] : tab.id === 'appearance' ? [renderLook()] : tab.id === 'advanced' ? [renderTelegram(), renderSettingsFile()] : []));
}

function renderGroup(group) {
  if (dotted(group.path) === 'anki') return renderDecks(group);
  if (dotted(group.path) === 'monitor') return document.createDocumentFragment();  // Shown by renderTelegram.
  if (dotted(group.path) === 'runtime') {
    const count = group.fields.find((f) => f.key === 'parallel_lookups');
    const proxies = group.fields.find((f) => f.key === 'worker_proxies');
    if (count && proxies) {
      const rest = { ...group, fields: group.fields.filter((f) => f !== count && f !== proxies) };
      const fragment = document.createDocumentFragment();
      fragment.append(renderWorkers(count, proxies), renderGroup(rest));
      return fragment;
    }
  }
  return el('div', { class: 'card' },
    el('div', { class: 'card-head' }, el('h2', { text: groupTitle(group) }),
      group.help ? el('span', { class: 'hint', text: t('grouphelp.' + dotted(group.path), {}, group.help) }) : null),
    el('div', { class: 'card-body' }, group.fields.map(renderField)));
}

function renderField(field) {
  const key = dotted(field.path);
  const id = 'f-' + key.replace(/[^a-z0-9]+/gi, '-');
  const help = t('help.' + key, {}, field.help);
  const row = el('div', { class: 'field', 'data-key': key },
    el('div', { class: 'field-label' }, el('label', { for: id, text: fieldLabel(field) }), el('span', { class: 'key', text: key })),
    el('div', { class: 'field-control' }, control(field, id), key === 'input.first_row' ? continueButton() : null),
    help ? el('div', { class: 'field-help', text: help }) : null);
  return row;
}

// First row = the one below the last row a run did (app/input_progress.py).
function continueButton() {
  const status = el('span', { class: 'hint', 'aria-live': 'polite' });
  const button = el('button', { type: 'button', class: 'btn small', text: t('mark.continue'), title: t('mark.continue_help'), onclick: async () => {
    button.disabled = true;
    const value = (key) => state.values.get('input.' + key);
    try {
      const mark = await api('POST', '/api/input/mark', { ...inputForm(), last_row: value('last_row') });
      if (!mark.row) status.textContent = t('mark.none');
      else if (!mark.after) status.textContent = t('mark.finished', { row: mark.row, word: mark.word });
      else {
        const first = state.fields.get('input.first_row'), last = state.fields.get('input.last_row');
        markInvalid('input.first_row', false);
        setValue(first, mark.next);
        $('#f-input-first-row').value = String(mark.next);
        if (last && value('last_row') && value('last_row') < mark.next) {  // An end above the start would stop the run.
          markInvalid('input.last_row', false);
          setValue(last, 0);
          $('#f-input-last-row').value = '0';
        }
        status.textContent = t('mark.found', { row: mark.row, word: mark.word, next: mark.next, count: mark.after });
      }
    } catch (e) { status.textContent = e.error || String(e); } finally { button.disabled = false; }
  } });
  return el('div', { class: 'mark-row' }, button, status);
}

function control(field, id) {
  const key = dotted(field.path);
  const value = state.values.get(key);
  switch (field.type) {
    case 'bool':
      return el('label', { class: 'switch' },
        el('input', { id, type: 'checkbox', checked: value, onchange: (e) => setValue(field, e.target.checked) }), el('span'));
    case 'int':
    case 'float':
      return el('input', {
        id, type: 'number', value: String(value), step: field.type === 'int' ? '1' : 'any',
        oninput: (e) => {
          const raw = e.target.value.trim();
          const number = Number(raw);
          const ok = raw !== '' && Number.isFinite(number) && (field.type === 'float' || Number.isInteger(number));
          markInvalid(key, !ok);
          if (ok) setValue(field, number);
        },
      });
    case 'name_or_index':
      return el('input', { id, type: 'text', value, spellcheck: 'false', placeholder: t('field.name_or_index'),
        oninput: (e) => { markInvalid(key, !e.target.value.trim()); setValue(field, e.target.value.trim()); } });
    case 'text':
      return el('textarea', { id, oninput: (e) => setValue(field, e.target.value) }, value);
    case 'raw':
      return el('textarea', {
        id, class: 'code', oninput: (e) => {
          let ok = true;
          try { JSON.parse(e.target.value); } catch { ok = false; }
          markInvalid(key, !ok);
          if (ok) setValue(field, e.target.value);
        },
      }, value);
    case 'list':
      return chips(field);
    default:
      return textControl(field, id, value);
  }
}

function textControl(field, id, value) {
  if (field.mode === 'select') {
    const options = field.options.includes(value) ? field.options : [value, ...field.options];
    return el('select', { id, onchange: (e) => setValue(field, e.target.value) },
      options.map((option) => el('option', { value: option, text: t('option.' + option, {}, option), selected: option === value })));
  }
  if (field.mode === 'file') return fileControl(field, id, value);
  if (field.mode === 'path') return pathControl(field, id, value);
  const suggestions = field.mode === 'suggest' ? field.options : null;
  const input = el('input', { id, type: 'text', value, spellcheck: 'false', oninput: (e) => setValue(field, e.target.value) });
  if (!suggestions || !suggestions.length) return input;
  const listId = id + '-list';
  input.setAttribute('list', listId);
  const language = /^(language\.|practice\.\w+_language$)/.test(dotted(field.path));
  const options = el('datalist', { id: listId }, suggestions.map((s) => el('option', { value: s, label: language ? languageName(s) : undefined })));
  if (!language) return el('div', {}, input, options);
  const name = el('span', { class: 'language-name', 'aria-live': 'polite', text: languageName(value) });
  input.addEventListener('input', () => { name.textContent = languageName(input.value); });
  return el('div', { class: 'language-field' }, input, name, options);
}

// The word list as the form has it now, saved or not.
const inputForm = () => Object.fromEntries(['file', 'sheet', 'word_column', 'header', 'deduplicate'].map((key) => [key, state.values.get('input.' + key)]));

// What is in the chosen word list, under its path.
function fileInfo(info) {
  const place = (item) => t(info.text ? 'info.line' : 'info.row', { row: item.row, word: item.word });
  const counts = (items) => {
    const all = Object.entries(items).sort((a, b) => b[1] - a[1]);
    return all.slice(0, 15).map(([name, count]) => `${name} (${count})`).join(' · ') + (all.length > 15 ? ' …' : '');
  };
  const rows = [['info.words', String(info.words)]];
  if (info.first) rows.push(['info.first', place(info.first)], ['info.last', place(info.last)]);
  rows.push(['info.done', info.mark ? place(info.mark) : t('info.no_mark')]);
  if (info.mark) rows.push(['info.new', String(info.new)]);
  if (info.duplicates) rows.push(['info.duplicates', String(info.duplicates)]);
  if (info.words && !info.text) rows.push(['info.kinds', counts(info.kinds)]);
  if (Object.keys(info.tags).length) rows.push(['info.tags', counts(info.tags)]);
  if (info.meanings) rows.push(['info.meanings', String(info.meanings)]);
  if (info.sheets.length > 1) rows.push(['info.sheet', info.sheet + ' · ' + t('info.all_sheets', { names: info.sheets.join(', ') })]);
  if (info.skipped) rows.push(['info.skipped', [String(info.skipped), ...info.problems.map((p) => place(p) + ': ' + p.message),
    ...(info.skipped > info.problems.length ? ['…'] : [])].join('\n')]);
  return el('dl', { class: 'file-info' }, rows.flatMap(([key, value]) => [
    el('dt', { text: t(key) }), el('dd', { dir: 'auto', class: key === 'info.skipped' ? 'bad' : '', text: value })]));
}

// A folder, the database or the browser: its path, a Browse button and whether it is there.
function pathControl(field, id, value) {
  const status = el('span', { class: 'file-status', 'aria-live': 'polite' });
  const browser = field.browse === 'browser';
  const check = async () => {
    const path = input.value.trim();
    const name = browser && (!path || ['chrome', 'msedge'].includes(path.toLowerCase()));  // Not a path.
    if (!path || name) { status.textContent = ''; return; }
    try {
      const found = await api('GET', '/api/path?check=' + encodeURIComponent(path));
      if (path !== input.value.trim()) return;  // Changed meanwhile.
      const right = found.exists && found.folder === (field.browse === 'folder');
      status.className = 'file-status ' + (right ? 'ok' : browser || found.exists ? 'bad' : '');
      status.textContent = right ? t(field.browse === 'folder' ? 'path.folder_found' : 'file.found') + (found.bytes ? ' · ' + formatBytes(found.bytes) : '')
        : found.exists ? t(field.browse === 'folder' ? 'path.not_folder' : 'path.not_file')
          : t(browser ? 'path.missing' : 'path.new');  // Folders and the database are made when they are first needed.
    } catch (e) { status.textContent = e.error; }
  };
  let timer = null;
  const put = (next) => { input.value = next; setValue(field, next); showPick(); check(); };
  const input = el('input', { id, type: 'text', value, spellcheck: 'false', dir: 'ltr', placeholder: browser ? t('browser.placeholder') : '',
    oninput: (e) => { setValue(field, e.target.value); showPick(); clearTimeout(timer); timer = setTimeout(check, 350); } });
  const pick = browser ? el('div', { class: 'segmented style-pick', role: 'group' }) : null;
  const showPick = () => pick?.replaceChildren(...['', 'chrome', 'msedge'].map((name) => {
    const on = input.value.trim().toLowerCase() === name;
    return el('button', { type: 'button', class: on ? 'on' : '', 'aria-pressed': String(on), text: t('browser.' + (name || 'chromium')), onclick: () => put(name) });
  }));
  const browse = el('button', { type: 'button', class: 'btn small', text: t('file.browse'), onclick: async () => {
    browse.disabled = true;
    try {
      const result = await api('POST', '/api/browse', { kind: field.browse, current: ['', 'chrome', 'msedge'].includes(input.value) ? '' : input.value });
      if (result.path) put(result.path);
    } catch (e) { banner('error', e.error); } finally { browse.disabled = false; }
  } });
  showPick();
  check();
  return el('div', { class: 'file-control' }, pick, el('div', { class: 'file-row' }, input, browse), status);
}

function fileControl(field, id, value) {
  const kind = field.extensions.includes('.css') ? 'style' : 'input';
  const listId = id + '-list';
  const datalist = el('datalist', { id: listId });
  const status = el('span', { class: 'file-status' });
  const fill = (files) => {
    state.info.input_files = files.input_files;
    state.info.style_files = files.style_files;
    state.info.style_names = files.style_names;
    const list = kind === 'style' ? files.style_files : files.input_files;
    datalist.replaceChildren(...list.map((s) => el('option', { value: s })));
    status.className = 'file-status ' + (files.exists ? 'ok' : 'bad');
    status.textContent = files.exists ? t('file.found') : t('file.missing');
    if (files.exists && kind === 'input' && /\.txt$/i.test(input.value.trim())) status.textContent += ' · ' + t('file.text_note');
  };
  // The styles of the Styles folder by name; the path under them is for a file of your own.
  const styles = el('div', { class: 'segmented style-pick', role: 'group' });
  const showStyles = () => styles.replaceChildren(...(state.info.style_files || []).map((file) => {
    const on = input.value.trim().replace(/\\/g, '/') === file;
    return el('button', { type: 'button', class: on ? 'on' : '', 'aria-pressed': String(on), title: file, text: (state.info.style_names || {})[file] || file,
      onclick: () => { input.value = file; setValue(field, file); showStyles(); check(); } });
  }));
  const about = el('div', { 'aria-live': 'polite' });
  const infoButton = kind === 'input' ? el('button', { type: 'button', class: 'btn small', text: t('info.button'), title: t('info.button_help'), onclick: async () => {
    infoButton.disabled = true;
    const form = inputForm();
    about.replaceChildren(el('span', { class: 'hint', text: t('info.reading') }));
    try {
      const info = await api('POST', '/api/input/info', form);
      if (form.file === state.values.get('input.file')) about.replaceChildren(fileInfo(info));  // Else another file was chosen meanwhile.
    } catch (e) { about.replaceChildren(el('span', { class: 'file-status bad', text: e.error || String(e) })); } finally { infoButton.disabled = false; }
  } }) : null;
  const check = async () => {
    if (kind === 'style') showStyles();
    try { fill(await api('GET', '/api/files?check=' + encodeURIComponent(input.value))); } catch (e) { status.textContent = e.error; }
  };
  let timer = null;
  const input = el('input', {
    id, type: 'text', value, spellcheck: 'false', list: listId,
    oninput: (e) => { setValue(field, e.target.value); about.replaceChildren(); clearTimeout(timer); timer = setTimeout(check, 350); },
  });
  const browse = el('button', { type: 'button', class: 'btn small', text: t('file.browse'), onclick: async () => {
    browse.disabled = true;
    try {
      const result = await api('POST', '/api/browse', { kind, current: input.value });
      if (result.path) { input.value = result.path; setValue(field, result.path); about.replaceChildren(); }
      await check();
    } catch (e) { banner('error', e.error); } finally { browse.disabled = false; }
  } });
  const refresh = el('button', { type: 'button', class: 'icon-btn', title: t('file.refresh'), 'aria-label': t('file.refresh'),
    html: '<svg viewBox="0 0 24 24"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg>', onclick: check });
  check();
  return el('div', { class: 'file-control' }, kind === 'style' ? styles : null, el('div', { class: 'file-row' }, input, browse, infoButton, refresh), datalist, status, about);
}

function chips(field) {
  const key = dotted(field.path);
  const items = state.values.get(key);
  const update = (next) => { setValue(field, next); rerenderField(field); };
  const wrap = el('div', { class: 'chips' });
  items.forEach((item, index) => {
    wrap.append(el('span', { class: 'chip' },
      field.mode === 'ordered' ? el('span', { class: 'n', text: String(index + 1) }) : null,
      field.options ? optionName(item) : item,  // Your own tags stay as you wrote them.
      field.mode === 'ordered' && index > 0 ? el('button', {
        type: 'button', title: t('list.move_left'), 'aria-label': t('list.move_left'),
        text: document.documentElement.dir === 'rtl' ? '›' : '‹',
        onclick: () => { const next = [...items]; [next[index - 1], next[index]] = [next[index], next[index - 1]]; update(next); },
      }) : null,
      el('button', {
        type: 'button', title: t('list.remove'), 'aria-label': t('list.remove') + ' ' + item, text: '✕',
        onclick: () => update(items.filter((_, i) => i !== index)),
      })));
  });
  if (!items.length) wrap.append(el('span', { class: 'empty', text: t('list.empty') }));
  if (field.options) {
    const rest = field.options.filter((option) => !items.includes(option));
    if (rest.length) {
      wrap.append(el('select', {
        'aria-label': t('list.add'),
        onchange: (e) => { if (e.target.value) update([...items, e.target.value]); },
      }, el('option', { value: '', text: t('list.add') }), rest.map((option) => el('option', { value: option, text: optionName(option) }))));
    }
  } else {
    wrap.append(el('input', {
      type: 'text', placeholder: t('list.add_value'),
      onkeydown: (e) => {
        const text = e.target.value.trim();
        if (e.key === 'Enter' && text) { e.preventDefault(); if (!items.includes(text)) update([...items, text]); }
      },
    }));
  }
  return wrap;
}

// ---------------------------------------------------------------- parallel lookups
// runtime.parallel_lookups (1-10) and runtime.worker_proxies (one URL per worker, '' = direct) as one card.
const MAX_WORKERS = 10;  // app.parallel.MAX_WORKERS
const workerResults = [];  // Each worker row's result line, also filled by the run's automatic tests.
let shownTests = 0;  // Time of the automatic test last shown.
const PROXY_DEFAULT_PORT = { http: '10809', socks5: '10808' };  // v2rayN's local ports.
function parseProxy(url) {
  if (!url) return { kind: 'direct', host: '', port: '' };
  const match = /^(http|socks5):\/\/([^:/@\s]+):(\d{1,5})\/?$/i.exec(url.trim());
  return match ? { kind: match[1].toLowerCase(), host: match[2], port: match[3] } : { kind: 'custom', url: url.trim() };
}
function proxyUrl(p) {
  if (p.kind === 'direct') return '';
  if (p.kind === 'custom') return (p.url || '').trim();
  return `${p.kind}://${p.host.trim()}:${String(p.port).trim()}`;
}
function proxyValid(p) {
  if (p.kind === 'direct') return true;
  if (p.kind === 'custom') return /^(https?|socks5):\/\/\S+$/i.test((p.url || '').trim());
  const port = Number(p.port);
  return /^[^\s:/@]+$/.test(p.host.trim()) && Number.isInteger(port) && port >= 1 && port <= 65535;
}

function renderWorkers(countField, proxyField) {
  const countKey = dotted(countField.path), proxyKey = dotted(proxyField.path);
  const card = el('div', { class: 'card workers-card', 'data-key': countKey });
  const parsed = Array.from({ length: MAX_WORKERS }, (_, i) => parseProxy((state.values.get(proxyKey) || [])[i] || ''));
  // Typing only stores the value (no redraw, so the cursor stays); other changes redraw the card.
  const store = () => {
    const urls = parsed.map(proxyUrl);
    while (urls.length && !urls[urls.length - 1]) urls.pop();  // [] when every worker is direct.
    const bad = parsed.some((p) => !proxyValid(p));
    markInvalid(proxyKey, bad);
    card.classList.toggle('invalid', bad);
    state.values.set(proxyKey, urls);
    card.classList.toggle('changed', !same(urls, state.baseline.get(proxyKey))
      || !same(state.values.get(countKey), state.baseline.get(countKey)));
    refreshChrome();
  };
  const draw = () => {
    const count = Number(state.values.get(countKey)) || 1;
    const segment = el('div', { class: 'segmented', role: 'radiogroup', 'aria-label': fieldLabel(countField) },
      Array.from({ length: MAX_WORKERS }, (_, i) => i + 1).map((n) => el('button', {
        type: 'button', role: 'radio', 'aria-checked': String(n === count), class: n === count ? 'on' : '',
        title: n === 1 ? t('workers.speed_1') : t('workers.speed_n', { n }),
        onclick: () => { setValue(countField, n); draw(); },
      }, el('strong', { text: String(n) }), el('span', { text: n === 1 ? t('workers.speed_1') : t('workers.speed_short', { n }) }))));
    // Workers in use first; the others only when asked for (10 rows are long).
    // One with a wrong address is always shown, as it keeps the settings from being saved.
    const shown = Math.max(count, Math.min(MAX_WORKERS, Number(card.dataset.shown) || 0), parsed.findLastIndex((p) => !proxyValid(p)) + 1);
    const rows = parsed.map((p, i) => workerRow(p, i, i < count, { store, redraw: () => { store(); draw(); } }))
      .filter((_, i) => i < shown);
    const testAll = el('button', { type: 'button', class: 'btn small', text: t('workers.test_all'), title: t('workers.test_all_help'),
      onclick: () => card.querySelectorAll('.worker:not(.idle) .worker-test button').forEach((b) => b.click()) });
    const more = rows.length < MAX_WORKERS ? el('button', { type: 'button', class: 'btn small ghost', text: t('workers.show_all'),
      onclick: () => { card.dataset.shown = String(MAX_WORKERS); draw(); } }) : null;
    card.replaceChildren(
      el('div', { class: 'card-head' }, el('h2', { text: t('workers.title') }),
        el('span', { class: 'hint', text: t('workers.subtitle') }), testAll),
      el('div', { class: 'card-body workers-body' },
        el('div', { class: 'workers-top' },
          el('div', {}, el('div', { class: 'workers-label', text: fieldLabel(countField) }),
            el('div', { class: 'field-help', text: t('workers.count_help') })),
          segment),
        count > 1 ? el('div', { class: 'workers-note', text: t('workers.warning') }) : null,
        el('div', { class: 'workers-list' }, rows), more,
        el('div', { class: 'field-help workers-foot', text: t('workers.proxy_help') })));
    store();
  };
  draw();
  return card;
}

function workerRow(p, index, active, on) {
  const kinds = ['direct', 'http', 'socks5', ...(p.kind === 'custom' ? ['custom'] : [])];
  const result = el('span', { class: 'proxy-result', 'aria-live': 'polite' });
  const test = el('button', { type: 'button', class: 'btn small', text: t('workers.test'), title: t('workers.test_help'),
    onclick: async () => {
      if (!proxyValid(p)) { result.className = 'proxy-result bad'; result.textContent = t('workers.invalid'); return; }
      test.disabled = true;
      result.className = 'proxy-result busy';
      result.textContent = t('workers.testing');
      try {
        showTest(result, await api('POST', '/api/proxy/test', { proxy: proxyUrl(p) }));
      } catch (error) {
        result.className = 'proxy-result bad';
        result.textContent = error.error || String(error);
      } finally { test.disabled = false; }
    } });
  const kind = el('select', { 'aria-label': t('workers.connection', { n: index + 1 }),
    onchange: (e) => {
      p.kind = e.target.value;
      if (p.kind === 'http' || p.kind === 'socks5') {
        if (!p.host) p.host = '127.0.0.1';
        if (!p.port || Object.values(PROXY_DEFAULT_PORT).includes(String(p.port))) p.port = PROXY_DEFAULT_PORT[p.kind];
      }
      on.redraw();
    } }, kinds.map((k) => el('option', { value: k, text: t('workers.kind_' + k), selected: k === p.kind })));
  const input = (attrs, prop) => el('input', { type: 'text', spellcheck: 'false', dir: 'ltr', value: p[prop] || '', ...attrs,
    oninput: (e) => { p[prop] = e.target.value; e.target.classList.toggle('bad', !proxyValid(p)); on.store(); } });
  const address = p.kind === 'direct' ? el('span', { class: 'worker-direct', text: t('workers.direct_desc') })
    : p.kind === 'custom' ? input({ class: 'proxy-url', placeholder: 'socks5://127.0.0.1:10808', 'aria-label': t('workers.url') }, 'url')
    : el('div', { class: 'proxy-address', dir: 'ltr' },
        input({ class: 'proxy-host', placeholder: '127.0.0.1', 'aria-label': t('workers.host') }, 'host'),
        el('span', { class: 'colon', text: ':' }),
        input({ class: 'proxy-port', placeholder: PROXY_DEFAULT_PORT[p.kind], inputmode: 'numeric', 'aria-label': t('workers.port') }, 'port'));
  const row = el('div', { class: 'worker' + (active ? '' : ' idle') },
    el('div', { class: 'worker-badge', text: String(index + 1) }),
    el('div', { class: 'worker-name' },
      el('strong', { text: t('workers.worker', { n: index + 1 }) }),
      el('span', { text: active ? t(index ? 'workers.helper' : 'workers.main') : t('workers.unused') })),
    kind, address, el('div', { class: 'worker-test' }, test, result));
  workerResults[index] = result;
  return row;
}

// A test's result: one part per dictionary that is on, and the address sites see.
// "Fastdic 230 ms · Oxford: HTTP 429 (too many requests) · IP 104.28.165.67"
function showTest(result, r, auto = false) {
  result.className = 'proxy-result ' + (r.ok ? 'ok' : 'bad');
  const parts = (r.sites || []).map((s) => s.ok ? t('workers.site_ok', { site: s.title, ms: s.ms })
    : t('workers.site_bad', { site: s.title, error: concise(s.error) }));
  if (!parts.length) parts.push(r.ok ? t('workers.reachable', { ms: r.ms }) : t('workers.unreachable', { error: concise(r.error) }));
  if (r.ip) parts.push(t('workers.ip', { ip: r.ip }));
  if (auto && r.at) parts.push(t('workers.auto_at', { time: new Date(r.at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }));
  result.textContent = parts.join(' · ');
  result.title = r.error || '';
}

// The run's automatic worker tests (app.gui.monitor), shown in the worker rows when they are on screen.
function showAutoTests(tests) {
  if (!Array.isArray(tests) || !tests.length || tests[0].at === shownTests) return;
  shownTests = tests[0].at;
  for (const test of tests) {
    const result = workerResults[test.worker - 1];
    if (result && result.isConnected) showTest(result, test, true);
  }
}

function rerenderField(field) {
  const row = document.querySelector(`.field[data-key="${CSS.escape(dotted(field.path))}"]`);
  if (row) row.replaceWith(renderField(field));
  refreshChrome();
}

function markInvalid(key, bad) {
  if (bad) state.invalid.add(key); else state.invalid.delete(key);
  document.querySelector(`.field[data-key="${CSS.escape(key)}"]`)?.classList.toggle('invalid', bad);
  refreshChrome();
}

function renderSources(tab) {
  const groups = new Map(tab.groups.map((g) => [g.path[1], g]));
  const enabledOrder = state.order.filter((k) => state.values.get('sources.' + k + '.enabled'));
  const total = state.order.length;
  const list = el('div', { class: 'sources' },
    el('div', { class: 'summary-pill', text: t('source.enabled_count', { count: enabledOrder.length, total }) }));
  state.order.forEach((name, index) => {
    const group = groups.get(name);
    if (!group) return;
    const enabledField = group.fields.find((f) => f.key === 'enabled');
    const others = group.fields.filter((f) => f !== enabledField);
    const on = enabledField ? state.values.get(dotted(enabledField.path)) : true;
    const open = state.open.has(name);
    const move = (delta) => {
      const next = [...state.order];
      [next[index], next[index + delta]] = [next[index + delta], next[index]];
      state.order = next;
      render();
    };
    const rank = on ? String(enabledOrder.indexOf(name) + 1) : '–';
    const card = el('div', { class: 'source' + (on ? ' on' : ''), 'data-goto': 'sources.' + name },
      el('div', { class: 'source-head' },
        el('span', { class: 'source-rank', text: rank }),
        el('div', { class: 'source-text' },
          el('span', { class: 'source-name', text: groupTitle(group) }),
          enabledField && enabledField.help ? el('span', { class: 'source-desc',
            text: t('help.' + dotted(enabledField.path), {}, enabledField.help) }) : null,
          (state.info.site_urls || {})[name] ? el('a', { class: 'source-site', dir: 'ltr', href: state.info.site_urls[name], target: '_blank', rel: 'noopener noreferrer',
            title: t('source.site'), text: state.info.site_urls[name].replace(/^https:\/\/(www\.)?|\/$/g, '') }) : null),
        el('div', { class: 'source-tools' },
          el('button', { class: 'icon-btn', title: t('source.up'), 'aria-label': t('source.up'), disabled: index === 0, html: CHEVRON_UP, onclick: () => move(-1) }),
          el('button', { class: 'icon-btn', title: t('source.down'), 'aria-label': t('source.down'), disabled: index === total - 1, html: CHEVRON_DOWN, onclick: () => move(1) }),
          others.length ? el('button', {
            class: 'btn ghost small', text: t('source.settings') + (open ? ' ▴' : ' ▾'),
            onclick: () => { if (open) state.open.delete(name); else state.open.add(name); renderPage(); },
          }) : null,
          enabledField ? el('label', { class: 'switch', title: on ? t('source.on') : t('source.off') },
            el('input', { type: 'checkbox', checked: on, 'aria-label': groupTitle(group),
              onchange: (e) => { setValue(enabledField, e.target.checked); render(); } }), el('span')) : null)),
      open && others.length ? el('div', { class: 'source-body' }, others.map(renderField)) : null);
    list.append(card);
  });
  return list;
}

function renderDecks(group) {
  const nameField = state.fields.get('anki.deck_name');
  const idField = state.fields.get('anki.deck_id');
  const active = [state.values.get('anki.deck_name'), state.values.get('anki.deck_id')];
  const use = (deck) => { setValue(nameField, deck[0]); setValue(idField, deck[1]); render(); };
  const picker = el('select', { 'aria-label': t('deck.active'), onchange: (e) => use(state.decks[Number(e.target.value)]) },
    state.decks.map((deck, i) => el('option', { value: String(i), text: deck[0] + '  ·  ' + deck[1], selected: same(deck, active) })));
  const compactDecks = JSON.parse(state.values.get('anki.compact_decks') || '[]');
  // Tiles: a click uses the deck. With many of them, a box above finds one by name or ID.
  const tiles = el('div', { class: 'deck-grid' }, state.decks.map((deck, i) => {
    const inUse = same(deck, active);
    return el('div', { class: 'deck-tile' + (inUse ? ' active' : ''), 'data-find': (deck[0] + ' ' + deck[1]).toLowerCase() },
      el('button', { type: 'button', class: 'deck-use', 'aria-pressed': String(inUse), title: inUse ? deck[0] : t('deck.use') + ': ' + deck[0],
        onclick: () => { if (!inUse) use(deck); } },
      el('span', { class: 'deck-name', dir: 'auto', text: deck[0] }),
      el('span', { class: 'deck-meta' }, el('code', { text: String(deck[1]) }),
        compactDecks.includes(deck[1]) ? el('span', { text: t('deck.compact') }) : null,
        inUse ? el('span', { class: 'deck-now', text: '✓ ' + t('deck.in_use') }) : null)),
      inUse ? null : el('button', { type: 'button', class: 'deck-remove', text: '✕', title: t('deck.remove'), 'aria-label': t('deck.remove') + ' ' + deck[0],
        onclick: async () => {
          if (!(await confirmBox(t('deck.remove_confirm', { name: deck[0] })))) return;
          state.decks = state.decks.filter((_, j) => j !== i);
          render();
        } }));
  }));
  const none = el('div', { class: 'hint', hidden: true, text: t('deck.find_none') });
  const find = state.decks.length > 8 ? el('input', { type: 'search', class: 'deck-find', placeholder: t('deck.find'), 'aria-label': t('deck.find'),
    oninput: (e) => {
      const text = e.target.value.trim().toLowerCase();
      for (const tile of tiles.children) tile.hidden = !tile.dataset.find.includes(text);
      none.hidden = [...tiles.children].some((tile) => !tile.hidden);
    } }) : null;
  const nextId = Math.max(0, ...state.decks.map((d) => d[1])) + 1;
  const newName = el('input', { type: 'text', placeholder: t('deck.name'), 'aria-label': t('deck.name') });
  const newId = el('input', { type: 'number', value: String(nextId), step: '1', min: '1', 'aria-label': t('deck.id') });
  // The ID and the name are checked against the saved decks while they are typed.
  const idState = el('span', { class: 'hint', 'aria-live': 'polite' });
  const checkNew = () => {
    const other = state.decks.find((d) => d[1] === Number(newId.value));
    const taken = state.decks.some((d) => d[0] === newName.value.trim());
    idState.textContent = other ? t('deck.id_used', { name: other[0] }) : taken ? t('deck.name_used') : newId.value ? t('deck.id_free') : '';
    idState.classList.toggle('bad', Boolean(other || taken));
    addButton.disabled = Boolean(other || taken);
  };
  const randomId = el('button', { type: 'button', class: 'btn', text: '🎲 ' + t('deck.random'), title: t('deck.random_help'), onclick: () => {
    let id;
    do id = 2 ** 30 + crypto.getRandomValues(new Uint32Array(1))[0] % 2 ** 30; while (state.decks.some((d) => d[1] === id));
    newId.value = String(id);
    checkNew();
  } });
  const add = () => {
    const name = newName.value.trim();
    const id = Number(newId.value);
    if (!name || state.decks.some((d) => d[0] === name)) { banner('error', t('deck.error_name')); return; }
    if (!Number.isSafeInteger(id) || id < 1 || state.decks.some((d) => d[1] === id)) { banner('error', t('deck.error_id')); return; }
    banner('', '');
    state.decks = [...state.decks, [name, id]];
    use([name, id]);
  };
  const addButton = el('button', { class: 'btn', text: t('deck.add_button'), onclick: add });
  newName.addEventListener('input', checkNew);
  newId.addEventListener('input', checkNew);
  newName.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
  const row = (title, control, help, key) => el('div', { class: 'field', 'data-goto': key },
    el('div', { class: 'field-label' }, el('label', { text: title })), el('div', { class: 'field-control' }, control),
    help ? el('div', { class: 'field-help', text: help }) : null);
  const compact = state.fields.get('anki.compact_decks');  // A list of deck IDs, shown as a switch for the active deck.
  const compactIds = compact ? JSON.parse(state.values.get('anki.compact_decks') || '[]') : [];
  const compactRow = compact ? row(fieldLabel(compact), el('label', { class: 'switch' },
    el('input', { type: 'checkbox', id: 'deck-compact', 'aria-label': fieldLabel(compact), checked: compactIds.includes(active[1]), onchange: (e) => {
      const ids = compactIds.filter((id) => id !== active[1]);
      const next = '[' + (e.target.checked ? [...ids, active[1]] : ids).join(', ') + ']';
      const before = state.baseline.get('anki.compact_decks') || '[]';  // Switched back: no change, whatever the order.
      const sorted = (text) => JSON.stringify(JSON.parse(text).sort((a, b) => a - b));
      setValue(compact, sorted(next) === sorted(before) ? before : next);
      render();
    } }), el('span')), t('help.anki.compact_decks'), 'anki.compact_decks') : null;
  const tags = [state.fields.get('anki.tags'), state.fields.get('anki.show_tags')].filter(Boolean);
  const subdecks = [state.fields.get('anki.subdecks'), state.fields.get('anki.subdeck_tags')].filter(Boolean);
  const style = state.fields.get('style.file');  // Also on the Appearance page.
  const others = group.fields.filter((f) => !['deck_name', 'deck_id', 'tags', 'show_tags', 'subdecks', 'subdeck_tags', 'compact_decks'].includes(f.key));
  const changed = !same(active, [state.baseline.get('anki.deck_name'), state.baseline.get('anki.deck_id')]) || decksChanged();
  return el('div', { class: 'card' },
    el('div', { class: 'card-head' }, el('h2', { text: groupTitle(group) }), changed ? el('span', { class: 'changed-dot' }) : null),
    el('div', { class: 'card-body' },
      row(t('deck.active'), picker, t('deck.active_help'), 'anki.deck_name'),
      compactRow,
      tags.map(renderField),
      subdecks.map(renderField),
      style ? renderField(style) : null,
      el('div', { class: 'field deck-saved' },
        el('div', { class: 'deck-saved-head' }, el('label', { text: `${t('deck.saved')} (${state.decks.length})` }), find),
        tiles, none, el('div', { class: 'field-help', text: t('deck.saved_help') })),
      row(t('deck.add'), el('div', { class: 'deck-add' }, newName, newId, randomId, addButton, idState), t('deck.add_help')),
      others.map(renderField)));
}

// ---------------------------------------------------------------- look of this window (theme.js)
const LOOK_ICONS = {
  theme: '<path d="M12 3a9 9 0 1 0 0 18c1.2 0 1.8-.8 1.8-1.7 0-1.2-1-1.5-1-2.6 0-.9.7-1.5 1.7-1.5H17a4 4 0 0 0 4-4C21 6.500 17 3 12 3z"/><circle cx="7.500" cy="11" r="1"/><circle cx="11" cy="7.200" r="1"/><circle cx="15.800" cy="8.300" r="1"/>',
  auto: '<circle cx="12" cy="12" r="8.500"/><path d="M12 3.500v17M12 8l5.500-2.500M12 12.500l8-1.500M12 17l6-1.500"/>',
  light: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.600 5.600 7 7M17 17l1.400 1.400M5.600 18.400 7 17M17 7l1.400-1.400"/>',
  dark: '<path d="M20 14.500A8.500 8.500 0 1 1 9.500 4a7 7 0 0 0 10.500 10.500z"/>',
};
function renderLookButtons() {
  const drawn = (icon) => el('span', { html: `<svg viewBox="0 0 24 24" aria-hidden="true">${LOOK_ICONS[icon]}</svg>`, style: 'display:contents' });
  const button = (name, icon, options) => {
    const value = t(`look.${name}.${look[name]}`);
    const title = `${t('look.' + name)}: ${value}`;
    const choose = (option) => { look.set(name, option); $(`#look-buttons .look-btn[data-look="${name}"]`)?.focus(); };  // Drawn again, closed.
    return el('div', { class: 'lang-select' },
      el('button', { type: 'button', class: 'look-btn', title, 'aria-label': title, 'data-look': name, 'aria-haspopup': 'listbox', 'aria-expanded': 'false',
        onclick: (e) => toggleMenu(e.currentTarget.parentElement) }, drawn(icon), el('span', { text: value })),
      el('ul', { class: 'lang-menu', role: 'listbox', 'aria-label': t('look.' + name), hidden: true }, options.map((option) => el('li', {
        role: 'option', tabindex: '-1', 'aria-selected': String(option === look[name]), 'data-value': option, onclick: () => choose(option),
        onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(option); } },
      }, name === 'theme' ? el('img', { src: look.icon(option), alt: '' }) : drawn(option), el('span', { text: t(`look.${name}.${option}`) })))));
  };
  $('#look-buttons').replaceChildren(button('theme', 'theme', look.THEMES), button('mode', look.mode, look.MODES));
}

function renderLook() {
  const row = (name, options) => el('div', { class: 'field' },
    el('div', { class: 'field-label' }, el('label', { for: 'look-' + name, text: t('look.' + name) })),
    el('div', { class: 'field-control' }, el('select', { id: 'look-' + name, onchange: (e) => look.set(name, e.target.value) },
      options.map((value) => el('option', { value, text: t(`look.${name}.${value}`), selected: value === look[name] })))),
    el('div', { class: 'field-help', text: t(`look.${name}_help`) }));
  return el('div', { class: 'card look-card' },
    el('div', { class: 'card-head' }, el('h2', { text: t('look.title') })),
    el('div', { class: 'card-body' }, row('theme', look.THEMES), row('mode', look.MODES)));
}
look.onSave = (name, value) => api('POST', '/api/look', { [name]: value }).catch((error) => banner('error', error.error));
look.onChange(() => {
  if (!state.info) return;
  renderLookButtons();
  for (const name of ['theme', 'mode']) { const select = $('#look-' + name); if (select) select.value = look[name]; }
  updateFolds();
});

// Themes with a rail: a click on a section's title folds it. Folded sections are remembered for this browser session.
const folded = new Set(JSON.parse(sessionStorage.getItem('gui.folded') || '[]'));
const foldKey = (head) => state.tab + ':' + (head.querySelector('h2')?.textContent || '');
function updateFolds() {
  const folds = look.rail;
  document.querySelectorAll('#page .card > .card-head').forEach((head) => {
    const title = head.querySelector('h2');
    if (!title) return;
    const shut = folds && folded.has(foldKey(head));
    head.parentElement.classList.toggle('folded', shut);
    for (const [name, value] of [['role', 'button'], ['tabindex', '0'], ['aria-expanded', String(!shut)]]) {
      if (folds) title.setAttribute(name, value); else title.removeAttribute(name);
    }
  });
}
function toggleFold(event) {
  if (!look.rail) return;
  const head = event.target.closest('#page .card > .card-head');
  if (!head || event.target.closest('button, a, input, select, label')) return;
  const key = foldKey(head);
  if (!folded.delete(key)) folded.add(key);
  sessionStorage.setItem('gui.folded', JSON.stringify([...folded]));
  updateFolds();
}

// ---------------------------------------------------------------- extra cards
function renderTemplateCard() {
  const button = el('button', { class: 'btn', text: t('template.download'), onclick: async () => {
    button.disabled = true;
    try { await download('/api/template', {}, 'Template.xlsx'); } catch (e) { banner('error', e.error); } finally { button.disabled = false; }
  } });
  return el('div', { class: 'card' },
    el('div', { class: 'card-head' }, el('h2', { text: t('template.title') })),
    el('div', { class: 'card-body' }, el('div', { class: 'field' },
      el('div', { class: 'cache-row' }, button),
      el('div', { class: 'field-help', text: t('template.desc') }))));
}

// [monitor]: worker tests every few minutes during a run and progress reports to a Telegram group. Saved by
// its own button (/api/monitor/save): the bot token goes to .env, the rest to config.toml.
function renderTelegram() {
  const card = el('div', { class: 'card telegram-card', 'data-goto': 'monitor' });
  const status = el('div', { class: 'proxy-result', 'aria-live': 'polite' });
  const say = (kind, text) => { status.className = 'proxy-result ' + kind; status.textContent = text; };
  const number = (value) => el('input', { type: 'number', min: '0', max: '1440', step: '1', value: String(value), class: 'short' });
  const text = (value, attrs = {}) => el('input', { type: 'text', spellcheck: 'false', dir: 'ltr', value: value || '', ...attrs });
  const row = (label, help, ...controls) => el('div', { class: 'field' },
    el('label', { class: 'field-label', text: label }), el('div', { class: 'cache-row' }, ...controls),
    help ? el('div', { class: 'field-help', text: help }) : null);
  api('GET', '/api/monitor').then((m) => {
    const tests = number(m.test_every_minutes), reports = number(m.report_every_minutes);
    const token = el('input', { type: 'password', autocomplete: 'off', spellcheck: 'false', dir: 'ltr',
      placeholder: m.token_saved ? t('telegram.token_saved') : '123456789:AA...' });
    const chat = text(m.telegram_chat_id, { placeholder: '-1001234567890' });
    const proxy = text(m.telegram_proxy, { placeholder: t('telegram.proxy_direct') });
    const chats = el('div', { class: 'telegram-chats' });
    // An empty box keeps the default (10 / 15), not 0 = off.
    const minutes = (input, fallback) => input.value.trim() === '' ? fallback : Number(input.value);
    const body = () => ({ test_every_minutes: minutes(tests, 10), report_every_minutes: minutes(reports, 15),
      telegram_chat_id: chat.value.trim(), telegram_proxy: proxy.value.trim(), token: token.value.trim() || undefined });
    const busy = async (button, work) => {
      button.disabled = true; say('busy', t('workers.testing'));
      try { await work(); } catch (e) { say('bad', e.error || String(e)); } finally { button.disabled = false; }
    };
    const find = el('button', { type: 'button', class: 'btn small', text: t('telegram.find') });
    find.onclick = () => busy(find, async () => {
      const r = await api('POST', '/api/monitor/chats', body());
      chats.replaceChildren(...r.chats.map((c) => el('button', { type: 'button', class: 'btn small ghost',
        text: `${c.title} (${c.id})`, onclick: () => { chat.value = c.id; chats.replaceChildren(); say('ok', t('telegram.chosen', { name: c.title })); } })));
      say(r.chats.length ? 'ok' : 'bad', r.chats.length ? t('telegram.pick') : t('telegram.none'));
    });
    const message = el('button', { type: 'button', class: 'btn small', text: t('telegram.test') });
    message.onclick = () => busy(message, async () => { await api('POST', '/api/monitor/message', body()); say('ok', t('telegram.sent')); });
    const save = el('button', { type: 'button', class: 'btn primary small', text: t('telegram.save') });
    save.onclick = () => busy(save, async () => {
      const r = await api('POST', '/api/monitor/save', body());
      if (state.schema) state.schema.version = r.version;  // The settings file changed: the main Save stays valid.
      token.value = ''; token.placeholder = r.token_saved ? t('telegram.token_saved') : '123456789:AA...';
      say('ok', t('telegram.saved'));
    });
    card.replaceChildren(
      el('div', { class: 'card-head' }, el('h2', { text: t('telegram.title') }), el('span', { class: 'hint', text: t('telegram.subtitle') })),
      el('div', { class: 'card-body' },
        row(t('telegram.tests'), t('telegram.tests_help'), tests, el('span', { class: 'hint', text: t('telegram.minutes') })),
        row(t('telegram.reports'), t('telegram.reports_help'), reports, el('span', { class: 'hint', text: t('telegram.minutes') })),
        row(t('telegram.token'), t('telegram.token_help'), token),
        row(t('telegram.chat'), t('telegram.chat_help'), chat, find),
        chats,
        row(t('telegram.proxy'), t('telegram.proxy_help'), proxy),
        el('div', { class: 'cache-row' }, save, message), status));
  }).catch((e) => card.replaceChildren(el('div', { class: 'card-body', text: e.error || String(e) })));
  return card;
}

// ---------------------------------------------------------------- setup page
// What the program needs, in one place: downloads, paths and the shortcuts with its icon (app/first_run.py).
const SETUP_PATHS = ['input.file', 'dictionary_cache.path', 'audio.directory', 'output.directory', 'media.anki_directory', 'style.file'];
function renderSetup() {
  const wrap = el('div', { class: 'setup' });
  const needs = el('div', { class: 'card' }), icons = el('div', { class: 'card' });
  const head = (key, hint) => el('div', { class: 'card-head' }, el('h2', { text: t(key) }), hint ? el('span', { class: 'hint', text: hint }) : null);
  const field = (key) => state.fields.has(key) ? renderField(state.fields.get(key)) : null;
  const row = (title, ok, text, help, ...controls) => el('div', { class: 'field' },
    el('div', { class: 'field-label' }, el('label', { text: title })),
    el('div', { class: 'field-control' }, el('div', { class: 'cache-row' }, el('span', { class: 'file-status ' + (ok ? 'ok' : 'bad'), text }), ...controls)),
    help ? el('div', { class: 'field-help', text: help }) : null);
  const drawIcons = (shortcuts) => {
    const places = Object.keys(shortcuts);
    icons.hidden = !places.length;
    icons.replaceChildren(head('setup.icon'), el('div', { class: 'card-body' }, places.map((where) => {
      const input = el('input', { id: 'shortcut-' + where, type: 'checkbox', checked: shortcuts[where], onchange: async () => {
        input.disabled = true;
        try { drawIcons((await api('POST', '/api/setup/shortcut', { where, on: input.checked })).shortcuts); }
        catch (e) { input.checked = !input.checked; input.disabled = false; banner('error', e.error); }
      } });
      return el('div', { class: 'field' }, el('div', { class: 'field-label' }, el('label', { for: 'shortcut-' + where, text: t('setup.icon_' + where) })),
        el('div', { class: 'field-control' }, el('label', { class: 'switch' }, input, el('span'))),
        el('div', { class: 'field-help', text: t('setup.icon_' + where + '_help') }));
    })));
  };
  const fill = async () => {
    let s;
    try { s = await api('GET', '/api/setup'); } catch (e) { needs.replaceChildren(el('div', { class: 'card-body', text: e.error || String(e) })); return; }
    const missing = s.packages.filter((p) => !p.ok);
    const list = el('div', { class: 'setup-packages', dir: 'ltr' }, s.packages.map((p) => el('span', { class: 'form-chip' + (p.ok ? '' : ' bad'), text: p.name + (p.version && p.version !== '?' ? ' ' + p.version : '') })));
    const download = el('button', { type: 'button', class: 'btn primary small', text: t('setup.download'), disabled: state.job.running, 'data-idle': true, onclick: () => start('setup') });
    const makeInput = el('button', { type: 'button', class: 'btn small', text: t('setup.make_input'), onclick: async () => {
      makeInput.disabled = true;
      try { const made = await api('POST', '/api/setup/input', {}); renderPage(); banner('ok', t('setup.input_made', { name: made.name })); }
      catch (e) { banner('error', e.error); makeInput.disabled = false; }
    } });
    const used = s.browser ? s.browser_ok : Boolean(s.chromium);
    needs.replaceChildren(head('setup.needs', used && !missing.length ? t('setup.ready') : t('setup.not_ready')), el('div', { class: 'card-body' },
      row(t('setup.python'), true, s.python, s.python_path),
      row(t('setup.packages'), !missing.length, missing.length ? t('setup.missing', { names: missing.map((p) => p.name).join(', ') }) : t('setup.all_installed', { count: s.packages.length }), '', missing.length ? download : null),
      list,
      row(t('setup.chromium'), Boolean(s.chromium) || used, s.chromium ? t('setup.downloaded') : t(used ? 'setup.not_needed' : 'setup.not_downloaded'), s.chromium || t('setup.chromium_help'),
        s.chromium || missing.length ? null : download),
      field('runtime.browser'),
      s.input_missing ? row(t('setup.input'), false, t('setup.input_missing', { name: s.input_missing }), t('setup.input_help'), makeInput) : null));
    drawIcons(s.shortcuts);
  };
  needs.append(el('div', { class: 'card-body db-loading', text: t('setup.checking') }));
  icons.hidden = true;
  wrap.append(needs, el('div', { class: 'card' }, head('setup.paths'), el('div', { class: 'card-body' }, SETUP_PATHS.map(field))), icons);
  fill();
  return wrap;
}

function renderSettingsFile() {
  const exportButton = el('button', { class: 'btn', text: t('settings.export'), onclick: async () => {
    try { await download('/api/settings/export', {}, 'config.toml'); } catch (e) { banner('error', e.error); }
  } });
  const picker = el('input', { type: 'file', accept: '.toml,text/plain', hidden: true });
  picker.addEventListener('change', async () => {
    const file = picker.files[0];
    picker.value = '';
    if (!file) return;
    if (dirtyCount() && !(await confirmBox(t('confirm.reload')))) return;
    if (!(await confirmBox(t('settings.import_confirm', { name: file.name })))) return;
    try {
      const result = await api('POST', '/api/settings/import', { text: await file.text() });
      await load(true);
      const notes = [t('settings.imported', { backup: result.backup })];
      if ((result.decks || []).length) notes.push(t('settings.import_decks', { names: result.decks.join(', ') }));
      if ((result.kept || []).length) notes.push(t('settings.import_kept', { names: result.kept.join(', ') }));
      if ((result.ids || []).length) notes.push(t('settings.import_ids', { names: result.ids.join(', ') }));
      banner('ok', notes.join(' '));
    } catch (e) { banner('error', e.status === 409 ? t('error.busy') : e.error); }
  });
  const importButton = el('button', { class: 'btn', text: t('settings.import'), disabled: state.job.running, 'data-idle': true,
    onclick: () => picker.click() });
  return el('div', { class: 'card' },
    el('div', { class: 'card-head' }, el('h2', { text: t('settings.title') })),
    el('div', { class: 'card-body' }, el('div', { class: 'field' },
      el('div', { class: 'cache-row' }, exportButton, importButton, picker),
      el('div', { class: 'field-help', text: t('settings.desc') }))));
}

// ---------------------------------------------------------------- dictionary tab
function savedSearches() {
  try {
    const list = JSON.parse(localStorage.getItem('dict.recent') || '[]');
    return Array.isArray(list) ? list.filter((w) => typeof w === 'string') : [];
  } catch { return []; }
}
function savedList(key) {
  try {
    const list = JSON.parse(localStorage.getItem(key) || '[]');
    return Array.isArray(list) ? list.filter((w) => typeof w === 'string') : [];
  } catch { return []; }
}
const dict = { q: '', result: null, loading: false, recent: savedSearches(), choices: null,
  source: localStorage.getItem('dict.source') || 'all', hits: null, card: null, saved: null,
  databases: null, off: savedList('dict.off_databases') };
// "Lexin · Persian" for a Lexin result in another translation language; the dictionary's name otherwise.
const dictSourceName = (name, translation) =>
  name === 'lexin' && translation ? `${sourceName(name)} · ${t('option.' + translation, {}, translation)}` : sourceName(name);
const SPEAKER = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18 6a8.5 8.5 0 0 1 0 12"/></svg>';
const COPY_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6a2.5 2.5 0 0 0-2.5-2.5H6A2.5 2.5 0 0 0 3.5 6v7A2.5 2.5 0 0 0 6 15.5h2.5"/></svg>';
const CHECK_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';
// Copy text to the clipboard; the button shows a tick for a moment.
async function copyText(text, button) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = el('textarea', { style: 'position:fixed;opacity:0' });
    area.value = text;
    document.body.append(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
  button.innerHTML = CHECK_ICON;
  button.classList.add('copied');
  button.title = t('dict.copied');
  clearTimeout(button._reset);
  button._reset = setTimeout(() => { button.innerHTML = COPY_ICON; button.classList.remove('copied'); button.title = t('dict.copy'); }, 1400);
}
const SEARCH_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>';
// Inside a result sheet: the card style, plus clickable pronunciation buttons.
const PAPER_CSS = `:host { display: block; }
  .dict-group, .dict-extra, .gt-container { scroll-margin-top: 18px; }
  .lexin-form-play { cursor: pointer; transition: background .15s, color .15s, border-color .15s, transform .1s; }
  .lexin-form-play:hover { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
  .lexin-form-play:active { transform: scale(.94); }
  .lexin-form-play.playing { background: var(--accent); border-color: var(--accent); color: var(--accent-text); }
  .gt-container { background: var(--panel) !important; max-width: none !important; margin: 0 0 16px !important; padding: var(--sheet-padding, 18px 22px) !important;
    border: var(--sheet-border, 1px solid var(--line)) !important; border-radius: var(--sheet-radius, 18px) !important; box-shadow: var(--shadow) !important; }
  .gt-container:last-child { margin-bottom: 0 !important; }
  .lexin-form-note { margin-top: 6px !important; }
  img { max-width: 100%; height: auto; }
  .lexin-content { font-size: 15px; line-height: 1.55; }
  .lexin-content dt { color: var(--muted) !important; font-size: 11.5px !important; letter-spacing: .02em; }
  .lexin-content dt span + span { text-transform: uppercase; font-size: 10.5px; letter-spacing: .06em; opacity: .85; }
  .lexin-content dd[lang]:not([lang="nb"]):not([lang="nn"]) { color: var(--muted); }
  .lexin-content dd[lang]:not([lang="nb"]):not([lang="nn"]) b { color: var(--text); font-size: 1.08em; }
  .lexin-content dd[lang="fa"] { font-family: "Vazirmatn", "Segoe UI", system-ui, sans-serif; font-size: 1.05em; text-align: start; }
  .lexin-content .grunnform { font-size: 1.35em; font-weight: 750; color: var(--accent); font-family: var(--word-font, Georgia, "Times New Roman", serif); }
  .lexin-content .pronunciation { color: var(--muted); margin-inline-start: 6px; }
  .lexin-content hr { border-top-color: var(--line) !important; opacity: .8; }
  /* Inflection tables: rounded, quiet headers, each form a chip with its own play button. */
  .lexin-content .dictionary-ordbank { margin: 14px 0 !important; }
  .lexin-content table { border-collapse: separate !important; border-spacing: 0; min-width: 420px; font-size: 14px !important;
    border: 1px solid var(--line); border-radius: 14px; overflow: hidden; background: var(--panel-2); margin-bottom: 10px; }
  .lexin-content th, .lexin-content td { border: 0 !important; border-inline-end: 1px solid var(--line) !important;
    border-bottom: 1px solid var(--line) !important; padding: 8px 12px !important; }
  .lexin-content tr > :last-child { border-inline-end: 0 !important; }
  .lexin-content tbody tr:last-child > *, .lexin-content table > tr:last-child > * { border-bottom: 0 !important; }
  .lexin-content th { background: color-mix(in srgb, var(--accent) 7%, var(--panel)) !important; color: var(--muted);
    font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; }
  .lexin-content td { background: var(--panel); font-weight: 600; color: var(--text); }
  .lexin-content td > div { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
  .lexin-content td em { font-weight: 400; color: var(--muted); }
  .lexin-content td.dict-current { background: var(--accent-soft); color: var(--accent); }
  .lexin-content td.dict-current em { color: inherit; opacity: .8; }
  .lexin-form-play { width: 28px !important; min-height: 28px !important; height: 28px; margin: 0 !important; font-size: 11px !important;
    border-color: var(--line) !important; color: var(--muted) !important; background: var(--panel) !important; flex: none; }
  .lexin-form-play:hover { border-color: var(--accent) !important; color: var(--accent) !important; background: var(--accent-soft) !important; }
  .lexin-form-play.playing { background: var(--accent) !important; border-color: var(--accent) !important; color: var(--accent-text) !important; }
  /* The word and its forms in examples. */
  mark.dict-hit { background: none; color: var(--accent); font-weight: 650; }
  mark.dict-hit.self { background: var(--accent-soft); border-radius: 5px; padding: 0 3px; font-weight: 750; }
  .dict-found { background: var(--accent-soft); border-radius: 8px; box-shadow: 0 0 0 4px var(--accent-soft); }
  @media (max-width: 600px) {
    .gt-container { padding: 14px 12px !important; }
    .lexin-content dt span + span { text-transform: none; letter-spacing: 0; font-size: 11px; }
    .lexin-content table { min-width: 340px; font-size: 13px !important; }
    .lexin-content th, .lexin-content td { padding: 6px 8px !important; }
  }`;
let dictPlayer = null;
look.onChange(() => document.querySelectorAll('.dict-paper').forEach((paper) =>
  paper.shadowRoot?.querySelector('.dict-sheet')?.classList.toggle('nightMode', look.dark)));

// db: a database's name, for a card from another database (full-text search); the open one otherwise.
const mediaUrl = (name, db) => '/media/' + encodeURIComponent(name) + (db ? '?db=' + encodeURIComponent(db) : '');

function playSound(src, button) {
  if (dictPlayer) { dictPlayer.audio.pause(); dictPlayer.button?.classList.remove('playing'); }
  const audio = new Audio(src);
  dictPlayer = { audio, button };
  button?.classList.add('playing');
  const done = () => { button?.classList.remove('playing'); if (dictPlayer?.audio === audio) dictPlayer = null; };
  audio.addEventListener('ended', done);
  audio.addEventListener('error', done);
  audio.play().catch(done);
}

// Dictionary HTML on its own sheet: shadow DOM keeps the card style apart from the page. Scripts and
// event attributes are removed (the page's security policy would block them anyway); sounds and
// images point to /media/.
// Forms in an entry's inflection tables, without the "å", "har" and "!" around them.
function tableForms(entry) {
  const forms = new Set();
  entry.querySelectorAll('td span').forEach((span) => {
    if (span.closest('button')) return;
    const copy = span.cloneNode(true);
    copy.querySelectorAll('em').forEach((em) => em.remove());
    copy.textContent.split(/[\s,/;()]+/).forEach((form) => { if (form.length > 1) forms.add(form.toLowerCase()); });
  });
  return forms;
}

// Marks the looked-up word (and the other forms of each entry's word) in the Norwegian examples, and its
// cell in the inflection table.
function markWord(content, word) {
  const self = (word || '').toLowerCase().trim();
  if (!self) return;
  const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const entries = content.querySelectorAll('.gt-container');
  (entries.length ? [...entries] : [content]).forEach((entry) => {
    entry.querySelectorAll('td').forEach((td) => {
      const span = td.querySelector('span');
      if (!span) return;
      const copy = span.cloneNode(true);
      copy.querySelectorAll('em').forEach((em) => em.remove());
      if (copy.textContent.trim().toLowerCase() === self) td.classList.add('dict-current');
    });
    const forms = [...new Set([self, ...tableForms(entry)])].sort((a, b) => b.length - a.length);
    const pattern = new RegExp('(?<![\\p{L}\\p{N}])(' + forms.map(escape).join('|') + ')(?![\\p{L}\\p{N}])', 'giu');
    entry.querySelectorAll('dd[lang="nb"], dd[lang="nn"]').forEach((dd) => {
      if (dd.querySelector('.grunnform, table')) return;
      const walker = document.createTreeWalker(dd, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach((node) => {
        const text = node.nodeValue;
        pattern.lastIndex = 0;
        if (!pattern.test(text)) return;
        pattern.lastIndex = 0;
        const frag = document.createDocumentFragment();
        let last = 0;
        for (const match of text.matchAll(pattern)) {
          frag.append(text.slice(last, match.index));
          const mark = document.createElement('mark');
          mark.className = 'dict-hit' + (match[0].toLowerCase() === self ? ' self' : '');
          mark.textContent = match[0];
          frag.append(mark);
          last = match.index + match[0].length;
        }
        frag.append(text.slice(last));
        node.replaceWith(frag);
      });
    });
  });
}

// An inert document of dictionary HTML. Event attributes are dropped from the text first: the page's
// security policy would block them anyway, but parsing them still logs a warning for each one.
function parseInert(html) {
  const text = String(html || '').replace(/<[a-z][^>]*>/gi, (tag) =>
    tag.replace(/\s+on[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, ''));
  return new DOMParser().parseFromString(text, 'text/html');
}

function resultSheet(html, css, rtl, word, db, terms) {
  const host = el('div', { class: 'dict-paper', dir: rtl ? 'rtl' : 'ltr' });
  const root = host.attachShadow({ mode: 'open' });
  const parsed = parseInert(html).body;
  parsed.querySelectorAll('script, iframe, object, embed, link, meta, style, form, base').forEach((node) => node.remove());
  parsed.querySelectorAll('*').forEach((node) => {
    for (const attr of [...node.attributes]) {
      if (/^on/i.test(attr.name) || (/^(href|src|xlink:href)$/i.test(attr.name) && /^\s*javascript:/i.test(attr.value))) node.removeAttribute(attr.name);
    }
  });
  parsed.querySelectorAll('audio[src], img[src], source[src]').forEach((node) => {
    const src = node.getAttribute('src');
    if (src && !/[/\\:]/.test(src)) node.setAttribute('src', mediaUrl(src, db));
  });
  parsed.querySelectorAll('a[href]').forEach((a) => { a.setAttribute('target', '_blank'); a.setAttribute('rel', 'noopener noreferrer'); });
  const content = document.createDocumentFragment();
  content.append(...[...parsed.childNodes].map((node) => document.adoptNode(node)));
  markWord(content, word);
  if (terms && terms.length) markTerms(content, terms);
  const style = document.createElement('style');
  style.textContent = (css || '') + PAPER_CSS;
  // The card style's own night mode (as in AnkiDroid) follows the page's light/dark theme.
  const sheet = el('div', { class: 'dict-sheet' + (look.dark ? ' nightMode' : '') });
  sheet.append(content);
  root.append(style, sheet);
  root.addEventListener('click', (e) => {
    const jump = e.target.closest('.form-jump, .form-back');  // The list of what the word can be, and back to it.
    if (jump) {
      const target = jump.classList.contains('form-back') ? jump.closest('.dict-sheet').querySelector('.lexin-form-note.described')
        : jump.closest('.dict-sheet').querySelector(`.form-target[data-form="${jump.dataset.to}"]`);
      if (target) target.scrollIntoView({ block: 'start' });
      return;
    }
    const button = e.target.closest('.lexin-form-play');
    if (!button) return;
    const audio = button.nextElementSibling;
    if (audio && audio.tagName === 'AUDIO' && audio.src) playSound(audio.src, button);
  });
  return host;
}

// The Dictionary page's contents on the left (wide windows): the word, the "also appears" strip, each
// dictionary and, under it, the parts of its card (parts of speech, word family, idioms ... or Lexin's
// entries). A link scrolls to its part; the part in view is marked.
function withToc(top, sections, { word, strip = null, names = [] }) {
  const main = el('div', { class: 'dict-main' }, ...top, ...sections);
  if (sections.length < 2 && !sections.some((s) => cardParts(s).length > 2)) return main;  // Short: no list.
  const links = [];
  const link = (text, target, cls, pos = '') => {
    const tag = posTag(pos);
    const a = el('button', { class: 'dict-toc-link ' + cls, type: 'button', title: pos ? `${text} (${pos})` : text },
      el('span', { class: 'dict-toc-text', text }), tag ? el('span', { class: 'dict-toc-pos ' + tag.cls, text: tag.short }) : null);
    Object.assign(a, {
      onclick: () => {
        if (target.tagName === 'DETAILS') target.open = true;
        target.scrollIntoView({ block: 'start' });
      } });
    links.push([a, target]);
    return a;
  };
  const items = [link(word, top[top.length - 1], 'word')];
  if (strip) items.push(link(t('dict.toc_elsewhere'), strip, 'aside'));
  sections.forEach((section, i) => {
    items.push(link(names[i] || '', section, 'source'));
    for (const [text, node, pos] of cardParts(section)) items.push(link(text, node, 'part', pos));
  });
  const nav = el('nav', { class: 'dict-toc', 'aria-label': t('dict.toc') }, el('div', { class: 'dict-toc-title', text: t('dict.toc') }), ...items,
    el('button', { class: 'dict-toc-top', type: 'button', text: '↑ ' + t('dict.toc_top'), onclick: () => window.scrollTo(0, 0) }));
  const watch = new IntersectionObserver(() => {  // The last part whose top has passed the upper third.
    let current = links[0];
    for (const pair of links) if (pair[1].getBoundingClientRect().top < window.innerHeight / 3) current = pair;
    links.forEach(([a]) => a.classList.toggle('on', a === current[0]));
  }, { threshold: [0, 1], rootMargin: '0px 0px -60% 0px' });
  setTimeout(() => links.forEach(([, target]) => watch.observe(target)), 0);
  return el('div', { class: 'dict-with-toc' }, nav, main);
}

// [label, element] for the parts of the card in a section: dictionary groups by part of speech and the parts
// after the meanings (dict-v2 cards), or Lexin's entries (headword and word class).
function cardParts(section) {
  const root = section.querySelector('.dict-paper')?.shadowRoot;
  if (!root) return [];
  const found = [];
  // A part of speech: the headword with its tag (book n., book v.); a part after the meanings: its title.
  const word = (root.querySelector('.dict-hw')?.textContent || '').trim();
  root.querySelectorAll('.dict-group > .dict-pos, .dict-oxford > .dict-head, .dict-extra > .dict-extra-title').forEach((node) => {
    const pos = node.querySelector('.dict-pos-en')?.textContent.trim() || '';
    const own = node.closest('.dict-oxford')?.querySelector('.dict-hw')?.textContent.trim();
    if (pos) found.push([own || word || pos, node.parentElement, pos]);
    else if (node.textContent.trim()) found.push([node.textContent.trim(), node.parentElement, '']);
  });
  if (!found.length) {
    const entries = root.querySelectorAll('.lexin-container');
    if (entries.length > 1) entries.forEach((entry) => {
      const head = entry.querySelector('.grunnform')?.textContent.trim() || '';
      // The headword and its first translation (two entries of one word differ there), with its word class.
      const meaning = entry.querySelector('dd[lang]:not([lang="nb"]):not([lang="nn"]) b')?.textContent.trim() || '';
      const kind = entry.querySelector('.ordbank-boyning dd span span span')?.textContent.trim() || '';
      if (head) found.push([meaning ? `${head} · ${meaning}` : head, entry, kind]);
    });
  }
  return found;
}

// A part of speech (English or Lexin's Norwegian word class) as a short coloured tag: noun -> n.
const POS_TAGS = [
  [/phrasal verb/, 'phr. v.', 'pos-verb'], [/modal|auxiliary/, 'aux.', 'pos-verb'],
  [/^(noun|substantiv)/, 'n.', 'pos-noun'], [/^(verb)/, 'v.', 'pos-verb'], [/^(adjective|adjektiv)/, 'adj.', 'pos-adjective'],
  [/^(adverb)/, 'adv.', 'pos-adverb'], [/^(preposition|preposisjon)/, 'prep.', 'pos-other'],
  [/^(pronoun|pronomen)/, 'pron.', 'pos-other'], [/^(conjunction|konjunksjon|subjunksjon)/, 'conj.', 'pos-other'],
  [/^(determiner|determinativ|article)/, 'det.', 'pos-other'], [/^(exclamation|interjection|interjeksjon)/, 'interj.', 'pos-other'],
  [/^(number|tallord)/, 'num.', 'pos-other'], [/^(abbreviation|forkortelse)/, 'abbr.', 'pos-other'],
  [/^(prefix|prefiks)/, 'pref.', 'pos-other'], [/^(suffix|suffiks)/, 'suff.', 'pos-other'],
  [/^(idiom|uttrykk|phrase)/, 'phr.', 'pos-other'], [/^(infinitive marker|infinitivsmerke)/, 'inf.', 'pos-other'],
];
function posTag(text) {
  const name = String(text || '').trim().toLowerCase();
  if (!name) return null;
  for (const [pattern, short, cls] of POS_TAGS) if (pattern.test(name)) return { short, cls };
  return { short: name.split(/[\s-]/)[0].slice(0, 5) + '.', cls: 'pos-other' };
}

function baseWords(result) {
  const bases = new Set();
  for (const source of result.sources) {
    if (source.status !== 'ok' || !source.html.includes('lexin-form-note')) continue;
    parseInert(source.html).querySelectorAll('.lexin-form-note b').forEach((b) => bases.add(b.textContent.trim()));
  }
  const looked = (result.lookup || result.word).toLowerCase();
  return [...bases].filter((b) => b && b.toLowerCase() !== looked);
}

function rememberSearch(word) {
  dict.recent = [word, ...dict.recent.filter((w) => w.toLowerCase() !== word.toLowerCase())].slice(0, 10);
  localStorage.setItem('dict.recent', JSON.stringify(dict.recent));
}

function renderDictionary() {
  const input = el('input', { type: 'search', value: dict.q, placeholder: t('dict.placeholder'), 'aria-label': t('dict.title'),
    autocomplete: 'off', spellcheck: 'false', lang: 'no' });
  const button = el('button', { class: 'btn primary dict-go', text: t('dict.search') });
  const recent = el('div', { class: 'dict-recent' });
  const out = el('div', { class: 'dict-results', 'aria-live': 'polite' });
  // Which dictionary to search: the ones on in the settings, or any single one (Lexin per language).
  const picker = el('select', { class: 'dict-picker', 'aria-label': t('dict.search_in'), title: t('dict.search_in'),
    onchange: () => {
      dict.source = picker.value;
      localStorage.setItem('dict.source', dict.source);
      if (dict.q) search(dict.q);
    } });
  // The dictionaries saved in the chosen databases (Lexin once per language), then the others that can be
  // looked up online for this language; "on" marks the ones on in the settings.
  const fillPicker = (choices) => {
    const option = (c) => el('option', { value: c.id, selected: c.id === dict.source,
      text: dictSourceName(c.source, c.translation) + (c.enabled ? ' · ' + t('dict.on') : '') });
    const saved = choices.filter((c) => c.saved), online = choices.filter((c) => !c.saved && c.online);
    picker.replaceChildren(...[el('option', { value: 'all', text: t('dict.all_dictionaries'), selected: dict.source === 'all' }),
      choices.some((c) => c.source === 'lexin')
        ? el('option', { value: 'lexin:all', text: t('dict.all_lexin'), selected: dict.source === 'lexin:all' }) : null,
      saved.length ? el('optgroup', { label: t('dict.saved_dictionaries') }, saved.map(option)) : null,
      online.length ? el('optgroup', { label: t('dict.online_dictionaries') }, online.map(option)) : null].filter(Boolean));
    if (choices.length && picker.value !== dict.source) { dict.source = 'all'; picker.value = 'all'; }  // Not before they load.
  };
  const loadChoices = () => api('POST', '/api/dictionary/choices', { databases: chosenDatabases() })
    .then((r) => { dict.choices = r.choices; fillPicker(r.choices); }).catch(() => {});
  if (dict.choices) fillPicker(dict.choices);
  else fillPicker([]);

  // While a lookup runs the button is Stop: the page is free at once, the server ends the lookup at its
  // next step (like Skip in a run), and the stopped lookup's answer is ignored when it comes.
  const busy = (on) => {
    dict.loading = on;
    const current = dict.button || button;  // The page drawn now (it may have been drawn again meanwhile).
    current.textContent = on ? t('dict.stop') : t('dict.search');
    current.classList.toggle('danger', on);
  };
  dict.button = button;
  if (dict.loading) busy(true);
  const stop = () => {
    if (!dict.loading) return;
    dict.request = (dict.request || 0) + 1;
    busy(false);
    api('POST', '/api/dictionary/stop', {}).catch(() => {});
    dict.result = null;
    show(null, { stopped: true });
  };
  const search = async (word) => {
    const q = (word ?? input.value).trim();
    if (!q) return;
    if (dict.loading) stop();
    const request = dict.request = (dict.request || 0) + 1;
    input.value = q;
    dict.q = q;
    busy(true);
    rememberSearch(q);
    drawRecent();
    dict.card = null;
    dict.hits = null;
    const meaningsOnly = INDEX_ONLY.test(q);  // Persian, Cyrillic ...: no dictionary has it as a headword.
    out.replaceChildren(el('div', { class: 'dict-skeleton' }, el('div', { class: 'sk sk-title' }), el('div', { class: 'sk sk-line' }),
      el('div', { class: 'sk sk-block' }), el('div', { class: 'hint', text: t(meaningsOnly ? 'dict.searching_meanings' : 'dict.searching', { word: q }) })));
    dict.saved = null;
    const hits = api('GET', '/api/search?q=' + encodeURIComponent(q) + hitFilter()).catch(() => null);
    try {
      if (meaningsOnly) {
        const found = await hits;
        if (request !== dict.request) return;
        dict.result = null;
        dict.hits = found;
        show(null);
        return;
      }
      const result = await api('POST', '/api/dictionary', { word: q, dictionary: dict.source, databases: chosenDatabases() });
      const found = await hits;
      if (request !== dict.request) return;  // Stopped, or another search began.
      dict.result = result;
      dict.hits = found;
      show(dict.result);
    } catch (e) {
      if (request !== dict.request) return;
      out.replaceChildren(el('div', { class: 'dict-empty' }, el('div', { class: 'dict-empty-icon', html: SEARCH_ICON }),
        el('p', { text: e.error })));
    } finally {
      if (request === dict.request) busy(false);
    }
  };

  const drawRecent = () => {
    recent.replaceChildren(...(dict.recent.length ? [
      el('span', { class: 'dict-recent-label', text: t('dict.recent') }),
      ...dict.recent.map((w) => el('button', { class: 'dict-chip', text: w, lang: 'no', onclick: () => search(w) })),
      el('button', { class: 'dict-chip ghost', text: t('dict.clear_recent'), onclick: () => {
        dict.recent = []; localStorage.removeItem('dict.recent'); drawRecent();
      } })] : []));
  };

  const show = (result, { stopped = false } = {}) => {
    if (dict.card) { showCard(dict.card); return; }
    if (stopped) {  // Stop: what the search index already found, if anything.
      out.replaceChildren(el('div', { class: 'dict-empty small' }, el('h3', { text: t('dict.stopped', { word: dict.q }) })));
      api('GET', '/api/search?q=' + encodeURIComponent(dict.q) + hitFilter()).then((found) => {
        if (dict.loading || dict.result) return;
        dict.hits = found;
        const list = hitList(found);
        if (list) out.append(list);
      }).catch(() => {});
      return;
    }
    if (!result) {  // Meanings only (Persian ...).
      const list = hitList(dict.hits);
      out.replaceChildren(...[el('div', { class: 'dict-hits-title' }, el('h3', { text: t('dict.meanings_title', { word: dict.q }) }),
        el('span', { class: 'hint', text: t('dict.meanings_hint') })), indexState(dict.hits),
        list || el('div', { class: 'dict-empty' }, el('div', { class: 'dict-empty-icon', html: SEARCH_ICON }),
          el('h3', { text: t('dict.no_hits', { word: dict.q }) }))].filter(Boolean));
      return;
    }
    const found = result.sources.filter((s) => s.status === 'ok');
    const missing = result.sources.filter((s) => s.status !== 'ok');
    if (!found.length) {
      const list = hitList(dict.hits);
      out.replaceChildren(...[list ? el('div', { class: 'dict-hits-title' }, el('h3', { text: t('dict.found_inside', { word: result.word }) }),
        el('span', { class: 'hint', text: t('dict.not_headword', { word: result.word }) })) : null, indexState(dict.hits), list,
        el('div', { class: 'dict-empty' + (list ? ' small' : '') },
        el('div', { class: 'dict-empty-icon', html: SEARCH_ICON }),
        el('h3', { text: t('dict.nothing', { word: result.word }) }),
        (result.suggestions || []).length ? el('div', { class: 'dict-suggest' }, el('span', { text: t('dict.did_you_mean') }),
          result.suggestions.map((w) => el('button', { class: 'dict-chip accent', text: w, lang: 'no', onclick: () => search(w) }))) : null,
        missing.length ? el('div', { class: 'dict-missing' }, missing.map((s) => el('span', { class: 'dict-pill ' + (s.status === 'fail' ? 'bad' : ''),
          title: s.message, text: `${dictSourceName(s.name, s.translation)} · ${s.status === 'empty' ? t('dict.not_found') : t('dict.failed', { message: concise(s.message) })}` }))) : null)].filter(Boolean));
      return;
    }
    const looked = new Set([result.word, result.lookup].filter(Boolean).map((w) => w.toLowerCase()));
    const elsewhere = hitList(dict.hits, { skipHead: looked });
    const bases = baseWords(result);
    const play = result.audio ? el('button', { class: 'dict-play', title: t('dict.play'), 'aria-label': t('dict.play'), html: SPEAKER,
      onclick: (e) => playSound(mediaUrl(result.audio, result.audio_db), e.currentTarget) }) : null;
    const head = el('div', { class: 'dict-head' },
      el('div', { class: 'dict-word-row' }, el('h2', { class: 'dict-word', lang: 'no', dir: 'ltr', text: result.word }), play,
        el('button', { class: 'dict-copy', title: t('dict.copy'), 'aria-label': t('dict.copy'), html: COPY_ICON,
          onclick: (e) => copyText(result.word, e.currentTarget) })),
      bases.length ? el('div', { class: 'dict-bases' }, el('span', { class: 'dict-bases-label', text: t('dict.also_form') }),
        bases.map((b) => el('button', { class: 'dict-chip accent', lang: 'no', text: b, title: t('dict.look_up', { word: b }), onclick: () => search(b) }))) : null,
      el('div', { class: 'dict-pills' },
        found.map((s) => el('span', { class: 'dict-pill ' + (s.offline ? 'info' : 'ok') },
          el('b', { text: dictSourceName(s.name, s.translation) }), ' · ' + (s.offline ? t('dict.offline') : s.cached ? t('dict.saved') : t('dict.fetched')))),
        missing.map((s) => el('span', { class: 'dict-pill ' + (s.status === 'fail' ? 'bad' : 'muted'), title: s.message },
          el('b', { text: dictSourceName(s.name, s.translation) }), ' · ' + (s.status === 'empty' ? t('dict.not_found') : t('dict.failed', { message: concise(s.message) }))))));
    const strip = elsewhere ? el('details', { class: 'dict-also' },
      el('summary', {}, el('span', { text: t('dict.also_in', { count: elsewhere.count }) })), elsewhere) : null;
    const sections = found.map((s) => el('section', { class: 'dict-source' },
      el('div', { class: 'dict-source-head' }, el('span', { class: 'dict-dot' }), el('h3', { text: dictSourceName(s.name, s.translation) }),
        s.offline ? el('span', { class: 'badge info', text: t('dict.offline') }) : null),
      resultSheet(s.html, result.css, s.rtl, result.lookup || result.word, s.db)));
    // The pills under the word jump to their dictionary.
    head.querySelectorAll('.dict-pill.ok, .dict-pill.info').forEach((pill, i) => {
      pill.classList.add('jump');
      pill.addEventListener('click', () => sections[i].scrollIntoView({ block: 'start' }));
    });
    out.replaceChildren(withToc([head, strip].filter(Boolean), sections, {
      word: result.word, strip, names: found.map((s) => dictSourceName(s.name, s.translation)) }));
  };

  // A hit's saved card, with a way back to the list.
  const openHit = async (row) => {
    try {
      const card = await api('GET', `/api/search/card?db=${encodeURIComponent(row.db)}&ref=${encodeURIComponent(row.ref)}`);
      // The results stay as they are (folded or open, Show more, where the page was) for Back.
      dict.saved = { nodes: [...out.childNodes], scroll: window.scrollY, out };
      const matched = [...`${row.text}\n${row.meaning}`.matchAll(/\x02([^\x03]*)\x03/g)].map((m) => m[1]);
      dict.card = Object.assign(card, { row, terms: [...new Set([...matched, ...dict.q.split(/\s+/)])] });
      showCard(dict.card);
      window.scrollTo(0, 0);
    } catch (e) {
      banner('error', e.error);
    }
  };
  const showCard = (card) => {
    const sheet = resultSheet(card.html, card.css, false, '', card.db, card.terms);
    const back = el('button', { class: 'btn dict-back', text: t('dict.back_to_results'), onclick: () => {
      dict.card = null;
      if (dict.saved && dict.saved.out === out) {  // Not after the page was drawn again (another tab).
        out.replaceChildren(...dict.saved.nodes);
        const scroll = dict.saved.scroll;
        setTimeout(() => window.scrollTo(0, scroll), 0);
      } else show(dict.result);
    } });
    const play = card.audio ? el('button', { class: 'dict-play', title: t('dict.play'), 'aria-label': t('dict.play'), html: SPEAKER,
      onclick: (e) => playSound(mediaUrl(card.audio, card.db), e.currentTarget) }) : null;
    const cardHead = el('div', { class: 'dict-head' },
        el('div', { class: 'dict-word-row' }, el('h2', { class: 'dict-word', dir: 'auto', text: card.word }), play,
          el('button', { class: 'dict-chip accent', text: t('dict.look_up', { word: card.word }), lang: 'no', onclick: () => search(card.word) })),
        el('div', { class: 'dict-pills' }, el('span', { class: 'dict-pill ok' }, el('b', { text: dictSourceName(card.source, card.translation) }),
          ' · ' + t('dict.saved')), el('span', { class: 'dict-pill', text: t('dict.from_database', { name: card.db }) })));
    out.replaceChildren(withToc([back, cardHead], [el('section', { class: 'dict-source' }, sheet)],
      { word: card.word, names: [dictSourceName(card.source, card.translation)] }));
    const line = card.row ? findHitLine(sheet.shadowRoot, card.row) : null;
    if (line) line.classList.add('dict-found');
    const target = line || sheet.shadowRoot.querySelector('mark.dict-term');
    if (target) setTimeout(() => target.scrollIntoView({ block: 'center' }), 50);
  };

  // Where the search index finds the words: grouped by section, 3 rows each with "show more"; examples
  // folded. skipHead leaves out headword rows of the word on show. null when nothing is found.
  const hitList = (hits, { skipHead = null } = {}) => {
    if (!hits || !hits.sections) return null;
    let count = 0;
    const blocks = [];
    for (const section of hits.sections) {
      const rows = skipHead && section.id === 'head'
        ? section.rows.filter((r) => !skipHead.has(plainHit(r.head).toLowerCase())) : section.rows;
      if (!rows.length) continue;
      const total = Math.max(rows.length, section.total - (section.rows.length - rows.length));
      count += total;
      const list = el('div', { class: 'dict-hit-rows' });
      const draw = (n) => {
        list.replaceChildren(...rows.slice(0, n).map((row) => hitRow(row, section.id)));
        if (rows.length > n) list.append(el('button', { class: 'dict-more', text: t('dict.show_more', { count: rows.length - n }),
          onclick: () => draw(n + 20) }));
        else if (total > rows.length) list.append(el('div', { class: 'hint dict-more-note', text: t('dict.more_hits', { count: total - rows.length }) }));
      };
      draw(3);
      const title = el('span', { class: 'dict-hit-title' }, t('dict.section.' + section.id), el('span', { class: 'dict-hit-count', text: String(total) }));
      blocks.push(section.id === 'example'
        ? el('details', { class: 'dict-hit-section' }, el('summary', {}, title), list)
        : el('div', { class: 'dict-hit-section' }, el('div', { class: 'dict-hit-summary' }, title), list));
    }
    if (!blocks.length) return null;
    return Object.assign(el('div', { class: 'dict-hits' }, blocks), { count });
  };
  const hitRow = (row, section) => {
    const language = { en: 'english', fa: 'persian', uk: 'ukrainian' }[row.language];
    const snippet = el('span', { class: 'dict-hit-snippet', dir: 'auto' });
    const text = section === 'head' || (section === 'main' && !/\x02/.test(row.text)) ? '' : row.text;
    if (text) snippet.append(marked(text));
    if (text && row.meaning) snippet.append(el('span', { class: 'dict-hit-sep', text: ' — ' }));
    if (row.meaning) snippet.append(el('span', { class: 'dict-hit-meaning', dir: 'auto' }, marked(row.meaning)));
    return el('button', { class: 'dict-hit-row', title: t('dict.open_card'), onclick: (e) => {
      out.querySelectorAll('.dict-hit-row.last').forEach((node) => node.classList.remove('last'));
      e.currentTarget.classList.add('last');  // Still marked after Back.
      openHit(row);
    } },
      el('b', { class: 'dict-hit-head', dir: 'auto' }, marked(row.head || plainHit(row.text))),
      el('span', { class: 'dict-hit-source', text: dictSourceName(row.source, row.source === 'lexin' ? language : '') }),
      snippet);
  };
  // Which databases the search inside entries reads (all but the ones turned off here), as chips.
  const databases = el('div', { class: 'dict-dbs' });
  const drawDatabases = () => {
    const names = dict.databases || [];
    databases.replaceChildren(...(names.length > 1 ? [
      el('span', { class: 'dict-recent-label', text: t('dict.search_databases') }),
      ...names.map((name) => el('button', { class: 'dict-chip toggle' + (dict.off.includes(name) ? '' : ' on'),
        'aria-pressed': String(!dict.off.includes(name)), text: name, title: t('dict.database_toggle'), onclick: () => {
          const off = dict.off.includes(name) ? dict.off.filter((n) => n !== name) : [...dict.off, name];
          if (names.every((n) => off.includes(n))) return;  // At least one database.
          dict.off = off;
          localStorage.setItem('dict.off_databases', JSON.stringify(off));
          drawDatabases();
          loadChoices();
          if (dict.q && !dict.loading) search(dict.q);  // The card and the hits both follow the databases.
        } }))] : []));
  };
  if (dict.databases) { drawDatabases(); if (!dict.choices) loadChoices(); }
  else api('GET', '/api/search/status').then((r) => {
    dict.databases = r.status.map((s) => s.db);
    drawDatabases();
    loadChoices();
  }).catch(() => loadChoices());

  const indexState = (hits) => {
    const status = (hits && hits.status) || [];
    const waiting = status.filter((s) => !s.ready || s.queued);
    if (!waiting.length) return null;
    return el('div', { class: 'hint dict-index-state' }, t('dict.index_building', {
      names: waiting.map((s) => s.db + (s.queued ? ` (${s.queued})` : '')).join(', ') }));
  };

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') search();
    if (e.key === 'Escape') { input.value = ''; }
  });
  button.addEventListener('click', () => (dict.loading ? stop() : search()));
  drawRecent();
  if (dict.result || dict.hits || dict.card) show(dict.result);
  else out.replaceChildren(el('div', { class: 'dict-welcome' }, el('div', { class: 'dict-empty-icon', html: SEARCH_ICON }),
    el('h3', { text: t('dict.welcome_title') }), el('p', { text: t('dict.help') })));
  setTimeout(() => input.focus(), 0);
  return el('div', { class: 'dict' },
    el('div', { class: 'dict-search' }, el('span', { class: 'dict-search-icon', html: SEARCH_ICON }), input, picker, button),
    databases, recent, out);
}

// The words a search found, marked wherever the card has them as whole words (ی/ي, ک/ك and the half-space
// are the same, as in the search).
function markTerms(content, terms) {
  const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const loose = (s) => escape(s.trim()).replace(/[یيى]/g, '[یيى]').replace(/[کك]/g, '[کك]').replace(/\s+/g, '[\\s\u200c]+');
  const list = [...new Set(terms.map((s) => String(s || '').trim()).filter((s) => s.length > 1))].sort((a, b) => b.length - a.length);
  if (!list.length) return;
  const pattern = new RegExp('(?<![\\p{L}\\p{N}])(' + list.map(loose).join('|') + ')(?![\\p{L}\\p{N}])', 'giu');
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {  // Not in labels and titles (Bokmål, oppslagsord, table heads).
    const node = walker.currentNode;
    if (!node.parentElement || !node.parentElement.closest('style, script, mark, dt, th, .gt-title, .part-of-speech')) nodes.push(node);
  }
  for (const node of nodes) {
    const text = node.nodeValue;
    pattern.lastIndex = 0;
    if (!pattern.test(text)) continue;
    pattern.lastIndex = 0;
    const frag = document.createDocumentFragment();
    let last = 0;
    for (const match of text.matchAll(pattern)) {
      frag.append(text.slice(last, match.index), el('mark', { class: 'dict-hit self dict-term', text: match[0] }));
      last = match.index + match[0].length;
    }
    frag.append(text.slice(last));
    node.replaceWith(frag);
  }
}

// The search inside entries follows the dictionary picker (all, or the chosen one) and the database chips.
// The line of the card a search hit came from (a compound, an example ...): the smallest part of the card
// whose text has the hit's text, compared without spaces, Lexin's | marks or Persian letter variants.
function findHitLine(content, row) {
  const squash = (s) => plainHit(s).toLowerCase().replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').replace(/[\s‌|]+/g, '');
  const wanted = squash(row.text) || squash(row.meaning);
  if (!wanted) return null;
  const parts = [...content.querySelectorAll('dd, .dict-def, .dict-ex, .dict-phrase, .dict-syn-row, .dict-sense, .dict-chip, .example, p, li')]
    .filter((node) => !node.closest('dt, th') && squash(node.textContent).includes(wanted));
  parts.sort((a, b) => a.textContent.length - b.textContent.length);
  return parts[0] || null;
}

// The databases chosen with the chips (null: all of them, before the list is known).
function chosenDatabases() {
  return dict.databases ? dict.databases.filter((n) => !dict.off.includes(n)) : null;
}

function hitFilter() {
  let filter = '&dict=' + encodeURIComponent(dict.source || 'all');
  const names = dict.databases || [];
  if (names.length && dict.off.length) filter += '&dbs=' + encodeURIComponent(names.filter((n) => !dict.off.includes(n)).join('|'));
  return filter;
}

// Search-index text with \x02 ... \x03 around the matched words, as text nodes and <mark>s.
const INDEX_ONLY = /[\u0600-\u06FF\u0400-\u04FF]/;
const plainHit = (text) => String(text || '').replace(/[\x02\x03]/g, '');
function marked(text) {
  const frag = document.createDocumentFragment();
  String(text || '').split(/(\x02[^\x03]*\x03)/).forEach((part) => {
    if (part.startsWith('\x02')) frag.append(el('mark', { class: 'dict-hit-mark', text: part.slice(1, -1) }));
    else if (part) frag.append(part);
  });
  return frag;
}

function concise(message) {
  const text = String(message || '').split('\n')[0];
  return text.length > 80 ? text.slice(0, 77) + '…' : text;
}

// ---------------------------------------------------------------- database tab
const db = { q: '', source: '', status: '', rows: [], total: 0, open: new Set(), selected: new Set() };

function formatBytes(bytes) {
  if (!bytes) return '⁦0 B⁩';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return '⁦' + (bytes / 1024 ** i).toFixed(i ? 1 : 0) + ' ' + units[i] + '⁩'; // Isolated: stays "1.5 KB" in RTL.
}
const sourceName = (s) => t('source.' + s, {}, humanize(s));

async function dbAction(url, body, confirmText) {
  if (confirmText && !(await confirmBox(confirmText))) return null;
  try {
    const result = await api('POST', url, body || {});
    renderPage();
    return result;
  } catch (error) {
    banner('error', error.error === 'busy' ? t('db.busy') : error.error);
    return null;
  }
}

function renderDatabase() {
  const wrap = el('div', { class: 'db' });
  const statsCard = el('div', { class: 'card' }, el('div', { class: 'card-body db-loading', text: t('db.loading') }));
  const searchCard = el('div', { class: 'card' });
  wrap.append(statsCard, renderFormLookup(), searchCard, renderCacheTools());
  loadStats(statsCard);
  renderSearch(searchCard, true);
  return wrap;
}

async function loadStats(card) {
  let stats;
  try { stats = await api('GET', '/api/db/stats'); } catch (e) { card.replaceChildren(el('div', { class: 'card-body', text: e.error })); return; }
  db.sources = [...new Set(stats.sources.map((s) => s.source))];
  const tile = (label, value, sub) => el('div', { class: 'tile' }, el('span', { class: 'tile-label', text: label }),
    el('strong', { text: value }), sub ? el('span', { class: 'tile-sub', text: sub }) : null);
  // Recordings are files in this database's audio folder (Audio/<database name>).
  const folder = stats.audio_folder || { files: 0, bytes: 0, providers: {} };
  const audio = { files: folder.files, bytes: folder.bytes,
    sub: [formatBytes(folder.bytes), ...Object.entries(folder.providers || {}).sort((a, b) => b[1] - a[1])
      .map(([name, n]) => `${t('db.audio_' + name, {}, name)}: ${n}`)].join(' · ') };
  const table = el('table', { class: 'db-table' },
    el('thead', {}, el('tr', {}, [t('db.source'), t('db.results'), t('db.indirect'), t('db.not_found'), t('db.text'), t('db.last_saved'), ''].map((h) => el('th', { text: h })))),
    el('tbody', {}, stats.sources.map((s) => el('tr', {},
      el('td', { text: dictSourceName(s.source, s.translation) }), el('td', { text: String(s.results) }),
      el('td', { text: String(s.indirect || 0) }), el('td', { text: String(s.not_found) }), el('td', { text: formatBytes(s.text_bytes) }),
      el('td', { text: s.newest || '' }),
      el('td', {}, s.not_found ? el('button', { class: 'btn ghost small', text: t('db.forget_not_found'),
        disabled: state.job.running, 'data-idle': true,
        onclick: () => dbAction('/api/db/forget_not_found', { source: s.source, translation: s.translation || null },
          t('db.forget_confirm', { source: dictSourceName(s.source, s.translation), count: s.not_found })) }) : null)))));
  card.replaceChildren(
    el('div', { class: 'card-head' }, el('h2', { text: t('db.overview') }), el('span', { class: 'hint', text: stats.path }),
      el('span', { class: 'spacer' }),
      el('button', { class: 'btn ghost small', text: t('db.refresh'), onclick: () => renderPage() }),
      stats.not_found ? el('button', { class: 'btn ghost small', text: t('db.forget_all_not_found', { count: stats.not_found }),
        disabled: state.job.running, 'data-idle': true,
        onclick: () => dbAction('/api/db/forget_not_found', {}, t('db.forget_all_confirm', { count: stats.not_found })) }) : null,
      el('button', { class: 'btn small', text: t('db.compact'), disabled: state.job.running || !stats.exists, onclick: async () => {
        const result = await dbAction('/api/db/compact', {});
        if (result) banner('ok', t('db.compacted', { before: formatBytes(result.before), after: formatBytes(result.after) }));
      } })),
    stats.exists ? el('div', { class: 'card-body' },
      el('div', { class: 'tiles' },
        tile(t('db.file'), formatBytes(stats.file_bytes)),
        tile(t('db.words'), String(stats.words), t('db.results_n', { count: stats.results })),
        tile(t('db.indirect'), String(stats.indirect || 0), t('db.indirect_sub')),
        tile(t('db.not_found'), String(stats.not_found), t('db.not_found_sub')),
        tile(t('db.entries'), String(stats.entries || 0), t('db.entries_sub')),
        tile(t('db.forms'), String(stats.forms || 0), t('db.forms_sub')),
        tile(t('db.audio'), String(audio.files), audio.sub),
        tile(t('db.media'), formatBytes(stats.media_bytes), stats.media.map((m) => `${m.kind}: ${m.files}`).join(' · ')),
        tile(t('db.text'), formatBytes(stats.text_bytes), stats.oldest ? t('db.since', { date: '⁦' + stats.oldest.slice(0, 10) + '⁩' }) : '')),
      table)
      : el('div', { class: 'card-body', text: t('db.missing') }));
  const filter = document.querySelector('#db-source');
  if (filter && filter.options.length <= 1) {
    filter.append(...db.sources.map((s) => el('option', { value: s, text: sourceName(s), selected: s === db.source })));
  }
}

function renderFormLookup() {
  const input = el('input', { type: 'search', placeholder: t('forms.placeholder'), 'aria-label': t('forms.title') });
  const out = el('div', { class: 'forms-result' }, el('span', { class: 'hint', text: t('forms.help') }));
  const variantName = (v) => t('forms.variant_' + v, {}, v);
  const chip = (text) => el('span', { class: 'form-chip', text });
  const show = async () => {
    const q = input.value.trim();
    if (!q) { out.replaceChildren(el('span', { class: 'hint', text: t('forms.help') })); return; }
    let info;
    try { info = await api('GET', '/api/db/forms?q=' + encodeURIComponent(q)); } catch (e) { out.textContent = e.error; return; }
    const parts = [];
    for (const h of info.headword) {
      parts.push(el('div', { class: 'forms-line' },
        el('span', { class: 'badge ok', text: t('forms.is_headword', { variant: variantName(h.variant) }) }),
        el('span', { class: 'hint', text: t('forms.meanings', { count: h.entries }) })),
        el('div', { class: 'form-chips' }, h.forms.map(chip)));
    }
    if (info.bases.length) {
      parts.push(el('div', { class: 'forms-line' },
        el('span', { class: 'badge info', text: t('forms.is_form') }),
        info.bases.map((b) => el('span', { class: 'form-base' }, el('b', { text: b.headword }),
          el('span', { class: 'hint', text: ` ${variantName(b.variant)} · ${t('forms.meanings', { count: b.entries })}` })))));
      if (info.headword.length) parts.push(el('div', { class: 'hint', text: t('forms.headword_wins') }));
    }
    if (!parts.length) parts.push(el('span', { class: 'hint', text: t('forms.unknown', { word: q }) }));
    out.replaceChildren(...parts);
  };
  let timer = null;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(show, 300); });
  return el('div', { class: 'card' },
    el('div', { class: 'card-head' }, el('h2', { text: t('forms.title') })),
    el('div', { class: 'card-body forms-body' }, input, out));
}

async function renderSearch(card, reset) {
  if (reset) { db.rows = []; db.total = 0; }
  const input = el('input', { type: 'search', id: 'db-q', value: db.q, placeholder: t('db.search_placeholder'), 'aria-label': t('db.search') });
  const source = el('select', { id: 'db-source', 'aria-label': t('db.source') }, el('option', { value: '', text: t('db.all_sources') }),
    (db.sources || []).map((s) => el('option', { value: s, text: sourceName(s), selected: s === db.source })));
  const status = el('select', { 'aria-label': t('db.status') }, [['', t('db.all')], ['found', t('db.found')], ['indirect', t('db.indirect')], ['offline', t('db.offline')], ['not_found', t('db.not_found')]]
    .map(([v, label]) => el('option', { value: v, text: label, selected: v === db.status })));
  const list = el('div', { class: 'db-rows' });
  const indexNote = el('div', { class: 'db-index-note', hidden: true });
  const count = el('span', { class: 'hint' });
  const selectAll = el('input', { type: 'checkbox', 'aria-label': t('db.select_all'), title: t('db.select_all') });
  const deleteSelected = el('button', { class: 'btn small danger-text', disabled: true });
  const deleteMatching = el('button', { class: 'btn small danger-text' });
  const scope = el('select', { 'aria-label': t('export.scope') },
    ['filtered', 'all', 'direct', 'bases', 'forms'].map((v) => el('option', { value: v, text: t('export.' + v) })));
  const format = el('select', { 'aria-label': t('export.format') }, ['xlsx', 'csv'].map((v) => el('option', { value: v, text: v.toUpperCase() })));
  const exportButton = el('button', { class: 'btn small', text: t('export.button'), onclick: async () => {
    exportButton.disabled = true;
    try {
      const name = await download('/api/db/export', { scope: scope.value, format: format.value, q: db.q, source: db.source, status: db.status },
        'words.' + format.value);
      banner('ok', t('export.saved', { name }));
    } catch (e) { banner('error', e.error); } finally { exportButton.disabled = false; }
  } });
  const updateBulk = () => {
    const shown = db.rows.map((r) => r.key);
    db.selected = new Set([...db.selected].filter((k) => shown.includes(k)));
    deleteSelected.textContent = t('db.delete_selected', { count: db.selected.size });
    deleteSelected.disabled = !db.selected.size || state.job.running;
    selectAll.checked = shown.length > 0 && shown.every((k) => db.selected.has(k));
    selectAll.indeterminate = db.selected.size > 0 && !selectAll.checked;
    deleteMatching.textContent = t('db.delete_matching', { count: db.total });
    deleteMatching.disabled = !db.total || state.job.running;
  };
  db.updateBulk = updateBulk;
  selectAll.addEventListener('change', () => {
    db.selected = selectAll.checked ? new Set(db.rows.map((r) => r.key)) : new Set();
    list.querySelectorAll('.db-check').forEach((box) => { box.checked = selectAll.checked; });
    updateBulk();
  });
  deleteSelected.addEventListener('click', () => dbAction('/api/db/delete', { keys: [...db.selected] },
    t('db.delete_selected_confirm', { count: db.selected.size })).then((r) => { if (r) db.selected.clear(); }));
  deleteMatching.addEventListener('click', () => {
    const filters = [db.q && `"${db.q}"`, db.source && sourceName(db.source),
      db.status && t({ not_found: 'db.not_found', indirect: 'db.indirect', offline: 'db.offline', found: 'db.found' }[db.status])].filter(Boolean).join(' · ') || t('db.all');
    dbAction('/api/db/delete_matching', { q: db.q, source: db.source, status: db.status },
      t('db.delete_matching_confirm', { count: db.total, filters }));
  });
  let asked = 0;
  const run = async (more) => {
    const request = ++asked;
    db.q = input.value.trim(); db.source = source.value; db.status = status.value;
    const offset = more ? db.rows.length : 0;
    if (!more) showIndex(db.q);
    try {
      const result = await api('GET', `/api/db/search?q=${encodeURIComponent(db.q)}&source=${encodeURIComponent(db.source)}&status=${db.status}&offset=${offset}`);
      if (request !== asked) return;  // A slower answer to an earlier search.
      db.rows = more ? db.rows.concat(result.rows) : result.rows;
      db.total = result.total;
      drawRows();
    } catch (e) { if (request === asked) list.replaceChildren(el('div', { class: 'empty', text: e.error })); }
  };
  // The form index: which saved base word an inflected form belongs to (gikk -> gå).
  const showIndex = async (q) => {
    indexNote.hidden = true;
    if (!q) return;
    let info;
    try { info = await api('GET', '/api/db/forms?q=' + encodeURIComponent(q)); } catch (e) { return; }
    if (q !== db.q || !info.bases.length) return;  // A newer search has started, or the index does not know it.
    const variantName = (v) => t('forms.variant_' + v, {}, v);
    indexNote.replaceChildren(...[
      el('span', { class: 'badge info', text: t('db.index_form', { word: q }) }),
      ...info.bases.map((b) => el('button', { class: 'btn ghost small form-base-link', title: t('db.index_open', { word: b.headword }),
        onclick: () => { input.value = b.headword; run(false); } },
        el('b', { text: b.headword }), el('span', { class: 'hint', text: ` ${variantName(b.variant)} · ${t('forms.meanings', { count: b.entries })}` }))),
      info.headword.length ? el('span', { class: 'hint', text: t('forms.headword_wins') }) : null].filter(Boolean));
    indexNote.hidden = false;
  };
  const drawRows = () => {
    count.textContent = t('db.showing', { shown: db.rows.length, total: db.total });
    list.replaceChildren(...(db.rows.length ? db.rows.map(renderDbRow) : [el('div', { class: 'db-empty', text: t('db.no_rows') })]));
    if (db.rows.length < db.total) list.append(el('button', { class: 'btn ghost', text: t('db.more'), onclick: () => run(true) }));
    updateBulk();
  };
  let timer = null;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => run(false), 300); });
  source.addEventListener('change', () => run(false));
  status.addEventListener('change', () => run(false));
  card.replaceChildren(
    el('div', { class: 'card-head' }, el('h2', { text: t('db.search') }), count),
    el('div', { class: 'card-body' }, el('div', { class: 'db-filters' }, input, source, status),
      indexNote,
      el('div', { class: 'db-bulk' }, el('label', { class: 'db-select-all' }, selectAll, el('span', { text: t('db.select_all') })),
        el('span', { class: 'spacer' }), deleteSelected, deleteMatching),
      el('div', { class: 'db-export' }, el('span', { class: 'hint', text: t('export.title') }), scope, format, exportButton), list));
  run(false);
}

function renderDbRow(row) {
  const open = db.open.has(row.key);
  const details = el('div', { class: 'db-details' });
  const check = el('input', { type: 'checkbox', class: 'db-check', checked: db.selected.has(row.key), 'aria-label': row.word,
    onchange: (e) => { if (e.target.checked) db.selected.add(row.key); else db.selected.delete(row.key); db.updateBulk?.(); } });
  const line = el('div', { class: 'db-row' + (open ? ' open' : '') }, check,
    el('button', { class: 'db-word', text: row.word, title: t('db.view'), onclick: () => {
      if (db.open.has(row.key)) db.open.delete(row.key); else db.open.add(row.key);
      line.replaceWith(renderDbRow(row));
    } }),
    el('span', { class: 'db-source', text: dictSourceName(row.source, row.translation !== 'english' ? row.translation : '') }),
    el('span', { class: 'badge ' + (row.not_found ? 'warn' : row.indirect.length ? 'info' : 'ok'),
      title: row.lexin_missed ? t('db.missed_help') : row.offline ? t('db.offline_help') : row.indirect.length ? t('db.indirect_help') : '',
      text: row.not_found ? t('db.not_found') : row.indirect.length
        ? t(row.offline ? 'db.offline_of' : 'db.indirect_of', { base: row.indirect.join(', ') }) : t('db.found') }),
    el('span', { class: 'db-meta' }, [formatBytes(row.text_bytes), row.media_files ? `${row.media_files} ${t('db.files')}` : '',
      row.media_files ? formatBytes(row.media_bytes) : '', (row.saved_at || '').slice(0, 16)].filter(Boolean)
      .flatMap((part, i) => [i ? ' · ' : null, el('bdi', { text: part })])),
    el('span', { class: 'db-actions' },
      el('button', { class: 'btn ghost small', text: t('db.fetch_again'), disabled: state.job.running, 'data-idle': true, title: t('db.fetch_again_help'),
        onclick: () => start('refresh_word', { word: row.word, source: row.source,
          ...(row.source === 'lexin' ? { translation: row.translation || 'english' } : {}) }) }),
      el('button', { class: 'btn ghost small danger-text', text: t('db.delete'), disabled: state.job.running, 'data-idle': true,
        onclick: () => dbAction('/api/db/delete', { keys: [row.key] }, t('db.delete_confirm', { word: row.word, source: sourceName(row.source) })) })),
    open ? details : null);
  if (open) loadEntry(row, details);
  return line;
}

async function loadEntry(row, box) {
  box.textContent = t('db.loading');
  let entry;
  try { entry = await api('GET', '/api/db/entry?key=' + encodeURIComponent(row.key)); } catch (e) { box.textContent = e.error; return; }
  const settings = Object.entries(entry.settings || {}).map(([k, v]) => `${k} = ${JSON.stringify(v)}`).join(' · ');
  const preview = entry.not_found ? el('p', { class: 'hint', text: t('db.not_found_detail', { source: sourceName(entry.source) }) })
    : el('iframe', { class: 'db-preview', sandbox: '', title: t('db.preview'),
      srcdoc: '<!doctype html><meta charset="utf-8"><style>body{font:14px system-ui,sans-serif;margin:12px;color:#222}img{max-width:120px}</style>' + entry.content });
  box.replaceChildren(...[
    settings ? el('div', { class: 'hint', text: t('db.settings') + ': ' + settings }) : null,
    preview,
    entry.media.length ? el('div', { class: 'db-media' }, entry.media.map((m) => el('code', { text: `${m.kind}: ${m.filename} (${formatBytes(m.bytes)})` }))) : null,
  ].filter(Boolean));
}

function renderCacheTools() {
  const select = el('select', { 'aria-label': t('cache.source') },
    state.info.cache_sources.map((s) => el('option', { value: s, text: t('source.' + s, {}, humanize(s)) })));
  return el('div', { class: 'card' },
    el('div', { class: 'card-head' }, el('h2', { text: t('cache.title') })),
    el('div', { class: 'card-body' }, el('div', { class: 'field' },
      el('div', { class: 'field-label' }, el('label', { text: t('dbfile.title') })),
      el('div', { class: 'cache-row' }, el('code', { class: 'db-path', text: String(state.values.get('dictionary_cache.path') || '') }),
        ...[[false, 'dbfile.open'], [true, 'dbfile.create']].map(([create, label]) => el('button', {
          class: 'btn', text: t(label), disabled: state.job.running, 'data-idle': true, onclick: async (e) => {
            if (dirtyCount() && !(await confirmBox(t('confirm.reload')))) return;
            e.target.disabled = true;
            try {
              const result = await api('POST', '/api/db/choose', { create });
              if (result.path) { await load(true); banner('ok', t(create ? 'dbfile.created' : 'dbfile.opened', { path: result.path })); }
            } catch (err) { banner('error', err.status === 409 ? t('error.busy') : err.error); } finally { e.target.disabled = false; }
          } }))),
      el('div', { class: 'field-help', text: t('dbfile.desc') })),
      el('div', { class: 'field' },
      el('div', { class: 'field-label' }, el('label', { text: t('cache.source') })),
      el('div', { class: 'cache-row' }, select, el('button', {
        class: 'btn', text: t('cache.clear'), disabled: state.job.running, 'data-idle': true,
        onclick: async () => {
          const name = select.options[select.selectedIndex].text;
          if (await confirmBox(t('cache.confirm', { source: name }))) start('clear_cache', { source: select.value });
        },
      })),
      el('div', { class: 'field-help', text: t('cache.desc') })),
      el('div', { class: 'field' },
        el('div', { class: 'field-label' }, el('label', { text: t('cache.upgrade_title') })),
        el('div', { class: 'cache-row' }, el('button', {
          class: 'btn', text: t('cache.upgrade'), disabled: state.job.running, 'data-idle': true,
          onclick: async () => { if (await confirmBox(t('cache.upgrade_confirm'))) start('upgrade_cache'); },
        })),
        el('div', { class: 'field-help', text: t('cache.upgrade_desc') })),
      el('div', { class: 'field' },
        el('div', { class: 'field-label' }, el('label', { text: t('cache.offline_title') })),
        el('div', { class: 'cache-row' }, el('button', {
          class: 'btn', text: t('cache.offline_refresh'), disabled: state.job.running, 'data-idle': true,
          onclick: async () => { if (await confirmBox(t('cache.offline_confirm'))) start('refresh_offline'); },
        })),
        el('div', { class: 'field-help', text: t('cache.offline_desc') })),
      renderLexinCopy(), renderLexinAudio(), renderNotFoundAudio()));
}

// Recordings of words no dictionary has: first count them, then delete them after a confirmation.
function renderNotFoundAudio() {
  const result = el('span', { class: 'hint' });
  const remove = el('button', { class: 'btn danger', text: t('cache.audio_delete'), hidden: true });
  const find = el('button', { class: 'btn', text: t('cache.audio_find'), disabled: state.job.running });
  const ask = async (del) => api('POST', '/api/db/not_found_audio', { delete: del });
  find.onclick = async () => {
    find.disabled = true;
    remove.hidden = true;
    result.textContent = t('cache.audio_finding');
    try {
      const r = await ask(false);
      result.textContent = r.count ? t('cache.audio_found', { count: r.count.toLocaleString(), size: formatBytes(r.bytes) })
        : t('cache.audio_none');
      remove.hidden = !r.count;
      remove.textContent = t('cache.audio_delete', { count: r.count.toLocaleString() });
      remove.onclick = async () => {
        if (!(await confirmBox(t('cache.audio_confirm', { count: r.count.toLocaleString(), size: formatBytes(r.bytes), folder: r.folder })))) return;
        remove.disabled = true;
        try {
          const done = await ask(true);
          result.textContent = t('cache.audio_deleted', { count: done.deleted.toLocaleString() });
          remove.hidden = true;
        } catch (err) { banner('error', err.status === 409 ? t('error.busy') : err.error); } finally { remove.disabled = false; }
      };
    } catch (err) {
      result.textContent = '';
      banner('error', err.status === 409 ? t('error.busy') : err.error);
    } finally { find.disabled = false; }
  };
  return el('div', { class: 'field' },
    el('div', { class: 'field-label' }, el('label', { text: t('cache.audio_title') })),
    el('div', { class: 'cache-row' }, find, remove, result),
    el('div', { class: 'field-help', text: t('cache.audio_desc') }));
}

// Save the words already saved from Lexin (English) in Lexin Persian or Ukrainian too, text only.
function renderLexinCopy() {
  const target = el('select', { 'aria-label': t('cache.lexin_language') },
    ['persian', 'ukrainian'].map((v) => el('option', { value: v, text: `Lexin · ${t('option.' + v)}` })));
  return el('div', { class: 'field' },
    el('div', { class: 'field-label' }, el('label', { text: t('cache.lexin_title') })),
    el('div', { class: 'cache-row' }, target, el('button', {
      class: 'btn', text: t('cache.lexin_fetch'), disabled: state.job.running, 'data-idle': true,
      onclick: async () => {
        const name = `Lexin · ${t('option.' + target.value)}`;
        if (await confirmBox(t('cache.lexin_confirm', { name }))) start('fetch_lexin', { translation: target.value });
      },
    })),
    el('div', { class: 'field-help', text: t('cache.lexin_desc') }));
}

// Lexin's own recordings for the inflection tables already saved, word by word in alphabetical order.
function renderLexinAudio() {
  const which = el('select', { 'aria-label': t('cache.lexin_audio_which') },
    ['all', 'missing', 'input'].map((v) => el('option', { value: v, text: t('cache.lexin_audio_' + v) })));
  return el('div', { class: 'field' },
    el('div', { class: 'field-label' }, el('label', { text: t('cache.lexin_audio_title') })),
    el('div', { class: 'cache-row' }, which, el('button', {
      class: 'btn', text: t('cache.lexin_audio_fetch'), disabled: state.job.running, 'data-idle': true,
      onclick: async () => {
        const what = t('cache.lexin_audio_' + which.value);
        if (await confirmBox(t('cache.lexin_audio_confirm', { what }))) start('fetch_lexin_audio', { which: which.value });
      },
    })),
    el('div', { class: 'field-help', text: t('cache.lexin_audio_desc') }));
}

const PARALLEL_JOBS = ['run', 'fetch_lexin', 'fetch_lexin_audio']; // As in server.py: workers can change while they run.

const jobStopped = (job) => job.returncode === 2 && (PARALLEL_JOBS.includes(job.kind) || job.kind === 'setup');
function finishText(job) {
  if (job.returncode === 0) return t('status.done');
  if (job.kind === 'setup' && jobStopped(job)) return t('status.download_stopped');
  if (job.returncode === 2 && PARALLEL_JOBS.includes(job.kind)) return t(job.kind === 'run' ? 'status.stopped' : 'status.fetch_stopped');
  return t('status.failed', { code: job.returncode });
}

function refreshChrome() {
  const count = dirtyCount();
  const running = state.job.running;
  const progress = state.job.progress;
  const invalid = state.invalid.size > 0;
  // During a run only the parallel lookups card can be saved; the run uses it from the next word.
  const savable = !running || (PARALLEL_JOBS.includes(state.job.kind) && workersOnly());
  $('#save').disabled = !count || !savable || invalid || state.busy;
  $('#revert').disabled = !count || !savable || state.busy;
  $('#run').hidden = running;
  $('#run-db').hidden = running;
  $('#stop').hidden = !running;
  $('#skip').hidden = !(running && state.job.kind === 'run' && progress && !state.job.stopping);
  const parallel = running && PARALLEL_JOBS.includes(state.job.kind) && !state.job.stopping && state.job.workers;
  $('#workers-box').hidden = !parallel;
  if (parallel && document.activeElement !== $('#workers')) $('#workers').value = String(state.job.workers);
  $('#run').disabled = invalid || state.busy;
  $('#run-db').disabled = invalid || state.busy;
  $('#check').disabled = running || invalid || state.busy;
  $('#reload').disabled = running || state.busy;
  // Buttons drawn during a run come back when it ends (and go grey when one starts), without redrawing the page.
  document.querySelectorAll('[data-idle]').forEach((button) => { button.disabled = running; });
  document.querySelectorAll('.field[data-key]').forEach((row) => {
    const key = row.dataset.key;
    row.classList.toggle('changed', !same(state.values.get(key), state.baseline.get(key)));
  });
  const dot = $('#dirty-dot');
  $('#progress').hidden = !(running && progress);
  if (running) {
    dot.className = 'dot busy';
    let text = state.job.stopping ? t('status.stopping') : state.job.kind === 'check' ? t('status.checking') : state.job.kind === 'setup' ? t('status.downloading') : t('status.running');
    if (progress && !state.job.stopping) {
      text = t('status.progress', progress);
      $('#progress-bar').style.width = (100 * progress.current / progress.total) + '%';
    }
    $('#status').textContent = text;
  } else if (state.busy) {
    dot.className = 'dot busy';
    $('#status').textContent = t('status.saving');
  } else if (count) {
    dot.className = 'dot dirty';
    $('#status').textContent = t('status.unsaved', { count });
  } else if (state.job.kind && state.job.returncode) {
    dot.className = jobStopped(state.job) ? 'dot dirty' : 'dot bad';
    $('#status').textContent = finishText(state.job);
  } else {
    dot.className = 'dot';
    $('#status').textContent = state.job.kind ? t('status.done') : t('status.saved');
  }
  const nav = $('#tabs');
  if (nav.children.length) renderTabsLight();
}

function renderTabsLight() {
  // Update the unsaved markers on the tabs without rebuilding the page.
  [...$('#tabs').children].forEach((button, i) => {
    const tab = state.schema.tabs[i];
    const marker = button.querySelector('.changed');
    if (tab && tabDirty(tab) !== Boolean(marker)) { renderTabs(); }
  });
}

// ---------------------------------------------------------------- actions
async function save() {
  if (!dirtyCount()) return true;
  state.busy = true; refreshChrome();
  try {
    const changes = changedPaths().map((key) => ({ path: state.fields.get(key).path, value: state.values.get(key) }));
    if (decksChanged()) changes.push({ path: ['anki', 'saved_decks'], decks: state.decks });
    const result = await api('POST', '/api/save', {
      changes, sources_order: orderChanged() ? state.order : null, version: state.schema.version,
    });
    state.busy = false;
    await load(true);
    if (result.warning) banner('warn', t('warning.title') + ': ' + result.warning);
    else banner('ok', t('status.saved_now'));
    setTimeout(() => { if ($('#banner').classList.contains('ok')) banner('', ''); }, 2500);
    return true;
  } catch (error) {
    state.busy = false;
    banner('error', error.error === 'conflict' ? t('error.conflict') : error.error === 'busy' ? t('error.busy') : error.error);
    refreshChrome();
    return false;
  }
}

async function start(kind, extra = {}) {
  if (dirtyCount() && !(await save())) return;
  try {
    const job = await api('POST', '/api/run', { kind, ...extra });
    state.job = job;
    state.logNext = 0;
    $('#log').textContent = '';
    // With a rail: the bar at the bottom shows the progress; the log opens by itself only for Check and for errors (poll).
    showLog(!look.rail || look.logOpen || kind === 'check');
    refreshChrome();
    poll();
  } catch (error) {
    banner('error', error.error === 'busy' ? t('error.busy') : error.error);
  }
}

// ---------------------------------------------------------------- from the log to a setting
// Shows a setting ('input.file', 'sources.lexin', 'monitor'): its page, its section open, and marked for a moment.
const GOTO_PLACES = { 'anki.deck_id': 'anki.deck_name', 'runtime.worker_proxies': 'runtime.parallel_lookups' };  // Shown together.
function settingTab(key) {
  const top = key.split('.')[0];
  const tab = state.schema.tabs.find((item) => item.groups.some((g) => g.fields.some((f) => dotted(f.path) === key)))
    || state.schema.tabs.find((item) => item.groups.some((g) => (g.path[0] || dotted(g.fields[0]?.path || [])) === top));
  return tab ? tab.id : top === 'monitor' ? 'advanced' : null;  // Its card is there without a [monitor] section too.
}
function goToSetting(wanted) {
  const place = GOTO_PLACES[wanted] || (wanted.startsWith('monitor.') ? 'monitor' : wanted);
  const [top, name] = place.split('.');
  const find = () => $(`#page [data-key="${CSS.escape(place)}"], #page [data-goto="${CSS.escape(place)}"]`)
    || (top === 'sources' && $(`#page [data-goto="${CSS.escape('sources.' + name)}"]`));
  const id = settingTab(place);
  if (!id) return;
  if (top === 'sources' && name && !state.open.has(name)) { state.open.add(name); if (state.tab === id) renderPage(); }
  if (state.tab !== id && !find()) {  // A setting can be on two pages (the card style): stay on this one.
    state.tab = id;
    localStorage.setItem('gui.tab', id);
    render();
  }
  const target = find() || $('#page');
  const head = target.closest('.card')?.querySelector(':scope > .card-head');
  if (head && folded.delete(foldKey(head))) sessionStorage.setItem('gui.folded', JSON.stringify([...folded]));
  updateFolds();
  // In the middle of the window; a tall section from its top.
  const show = () => target.scrollIntoView({ block: target.offsetHeight > window.innerHeight * 0.6 ? 'start' : 'center' });
  show();
  if (!target.childElementCount) {  // The Telegram card is filled a moment later.
    const filled = new MutationObserver(() => { filled.disconnect(); show(); });
    filled.observe(target, { childList: true });
  }
  // On a small window the log lies over the page: it makes way when it hides the setting.
  const box = target.getBoundingClientRect(), log = $('#log-panel').getBoundingClientRect();
  if (box.left < log.right && box.right > log.left && box.top < log.bottom && box.bottom > log.top) showLog(false);
  document.querySelectorAll('.goto-mark').forEach((node) => node.classList.remove('goto-mark'));
  void target.offsetWidth;  // Starts the animation again on a second click.
  if (target.id !== 'page') target.classList.add('goto-mark');
  target.querySelector('.field-control :is(input, select, textarea), input, select, button')?.focus({ preventScroll: true });
}

// ---------------------------------------------------------------- find a setting (Ctrl+K)
const plainText = (text) => String(text || '').toLowerCase().replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').replace(/\u200c/g, ' ');
function findSettings(query) {
  const wanted = plainText(query).split(/\s+/).filter(Boolean);
  if (!wanted.length) return [];
  const all = [...state.fields].filter(([key]) => !key.startsWith('monitor.') && !/^sources\..*\.enabled$/.test(key)).map(([key, field]) => {
    const group = groupTitle({ path: field.path.slice(0, -1) });
    return { key, label: fieldLabel(field), group, more: `${key} ${t('help.' + key, {}, field.help)}` };
  });
  for (const name of state.order) all.push({ key: 'sources.' + name, label: groupTitle({ path: ['sources', name] }), group: t('tab.dictionaries'), more: name });
  all.push({ key: 'monitor', label: t('telegram.title'), group: t('tab.advanced'), more: 'telegram monitor' });
  const score = (item) => {
    const label = plainText(item.label), group = plainText(item.group), more = plainText(item.more);
    let sum = 0;
    for (const word of wanted) {
      const points = label.startsWith(word) ? 4 : label.includes(word) ? 3 : group.includes(word) ? 2 : more.includes(word) ? 1 : 0;
      if (!points) return 0;
      sum += points;
    }
    return sum + (wanted.some((word) => group.startsWith(word)) ? 0.5 : 0);
  };
  return all.map((item) => ({ ...item, score: score(item) })).filter((item) => item.score && settingTab(item.key))
    .sort((a, b) => b.score - a.score).slice(0, 8);
}
function setUpFinder() {
  const input = $('#find'), list = $('#find-list');
  let at = 0;
  const mark = () => [...list.children].forEach((item, i) => {
    item.setAttribute('aria-selected', String(i === at));
    if (i === at && item.id) { input.setAttribute('aria-activedescendant', item.id); item.scrollIntoView({ block: 'nearest' }); }
  });
  const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
  const choose = (key) => { input.value = ''; close(); goToSetting(key); };
  const draw = () => {
    if (!input.value.trim()) { close(); return; }
    const found = findSettings(input.value);
    at = 0;
    list.replaceChildren(...(found.length ? found.map((item, i) => el('li', { id: 'find-' + i, role: 'option', 'data-key': item.key,
      onmousedown: (e) => { e.preventDefault(); choose(item.key); } }, el('strong', { text: item.label }), el('span', { text: item.group })))
      : [el('li', { class: 'none', text: t('find.none') })]));
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    mark();
  };
  input.addEventListener('input', draw);
  input.addEventListener('focus', draw);
  input.addEventListener('blur', close);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { input.value = ''; close(); return; }
    const items = [...list.children].filter((item) => item.dataset.key);
    if (list.hidden || !items.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length; mark(); }
    if (e.key === 'Enter') { e.preventDefault(); choose(items[at].dataset.key); }
  });
}

const hasSetting = (key) => Boolean(state.fields.has(key) || key === 'monitor' || (key.startsWith('sources.') && state.order.includes(key.slice(8))));
function settingLink(text, key) {
  if (!key || !hasSetting(key)) return text;
  const field = state.fields.get(key);
  const name = key === 'monitor' ? t('telegram.title') : !field ? groupTitle({ path: key.split('.') })
    : groupTitle({ path: field.path.slice(0, -1) }) + ' · ' + fieldLabel(field);
  return el('button', { type: 'button', class: 'log-link', title: t('log.go', { name }), text, onclick: () => goToSetting(key) });
}
// text cut at the separators (kept as they are), each piece a link to the setting settingOf(piece) names.
const linkPieces = (text, separator, settingOf) => text.split(separator)
  .map((piece, i) => (i % 2 ? piece : settingLink(piece, settingOf(piece, i / 2))));
function sourceSetting(title) {
  const names = state.info.source_titles || {};
  const name = title.startsWith('Lexin') ? 'lexin' : Object.keys(names).find((n) => title === names[n]);
  return name ? 'sources.' + name : null;
}
function tagSetting(tag) {  // A card type's own tag, or else one from the input file.
  const own = [...state.fields.keys()].find((key) => /^cards\.\w+\.tag$/.test(key)
    && String(state.values.get(key)).trim().replace(/\s+/g, '_') === tag);
  return own || 'input.file';
}
function audioSetting() {
  const language = state.values.get('language.source');
  const own = 'audio.word.' + (['nb', 'nn'].includes(language) && !hasSetting('audio.word.' + language) ? 'no' : language);  // As in a run.
  return state.values.get('audio.enabled') === false ? 'audio.enabled' : hasSetting(own) ? own : 'audio.priority';
}
const kindSettings = (text) => linkPieces(text, /(, )/, (kind) => `cards.${kind}.audio`);
// The lines of Check (app/run_summary.py): the setting of the name, and the pieces of the value with settings of their own.
const FACT_SETTINGS = {
  Words: ['input.max_words'],
  Input: ['input.file', (text) => linkPieces(text, /( · )/, (piece, i) => (i === 0 ? 'input.file' : piece.startsWith('sheet ') ? 'input.sheet'
    : piece === 'random order' ? 'input.order' : 'input.first_row'))],
  Language: ['language.source', (text) => linkPieces(text, /( → )/, (_, i) => (i ? 'language.translation_target' : 'language.source'))],
  Exercises: ['practice.question_language', (text) => linkPieces(text, /( → |, )/, (_, i) => (i % 2 ? 'practice.answer_language' : 'practice.question_language'))],
  Dictionaries: ['dictionaries', (text) => linkPieces(text, /(, )/, sourceSetting)],
  'Not used': ['dictionaries', (text) => {
    const [, names, reason] = text.match(/^(.*?)( \(not for [^()]*\))?$/);
    return [...linkPieces(names, /(, )/, sourceSetting), ...(reason ? [' ', settingLink(reason.trim(), 'language.source')] : [])];
  }],
  'Word audio': [audioSetting, (text) => {
    const [, order, accent, silent] = text.match(/^(.*?)( \(\w+ accent\))?(?:; off for (.*))?$/);
    return [settingLink(order, audioSetting()), ...(accent ? [' ', settingLink(accent.trim(), 'audio.english_accent')] : []),
      ...(silent ? ['; off for ', ...kindSettings(silent)] : [])];
  }],
  'Exercise audio': ['audio.enabled', (text) => {
    const [, voice, kinds] = text.match(/^(.*?)(?: \(([^()]*)\))?$/);
    return [settingLink(voice, 'audio.enabled'), ...(kinds ? [' (', ...kindSettings(kinds), ')'] : [])];
  }],
  'My meanings': [() => (state.values.get('meaning.enabled') ? 'meaning.html' : 'meaning.enabled'), (text) => text.split(/( · title .*)$/).filter(Boolean)
    .map((piece) => settingLink(piece, piece.startsWith(' · title') ? 'meaning.title' : state.values.get('meaning.enabled') ? 'meaning.html' : 'meaning.enabled'))],
  Deck: ['anki.deck_name'],
  'Card fields': ['anki.compact_decks'],
  Subdecks: [() => (state.values.get('anki.subdecks') ? 'anki.subdeck_tags' : 'anki.subdecks')],
  'Deck tags': ['anki.tags'],
  'Card tags': ['cards.normal.tag', (text) => linkPieces(text, /(, )/, tagSetting)],
  'Card style': ['style.file'],
  Output: ['output.formats'],
  Database: ['dictionary_cache.path', (text) => (text.startsWith('off') ? [settingLink(text, 'dictionary_cache.enabled')]
    : linkPieces(text, /( · )/, (piece) => (piece.includes('(refresh)') ? 'dictionary_cache.refresh' : 'dictionary_cache.path')))],
  Speed: ['runtime.parallel_lookups'],
  Telegram: ['monitor'],
};
function factLine(label, text) {
  const [setting, pieces] = FACT_SETTINGS[label] || [];
  const key = typeof setting === 'function' ? setting() : setting;
  const name = key === 'dictionaries' ? el('button', { type: 'button', class: 'log-link', title: t('log.go', { name: t('tab.dictionaries') }),
    text: label, onclick: () => goToSetting('sources') }) : settingLink(label, key);
  return el('span', { class: 'fact' }, el('span', { class: 'dim' }, name),
    el('span', {}, pieces && text !== 'none' ? pieces(text) : settingLink(text, key)));
}
// A setting named in a message ("input.file: ..."): a link too.
function withSettings(line) {
  return line.split(/((?<![\w./\\])[a-z_]+(?:\.[a-z_]+)+(?![\w/\\]))/).map((piece, i) => (i % 2 ? settingLink(piece, piece) : piece))
    .filter((piece) => piece !== '');
}

function appendLog(lines) {
  const log = $('#log');
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  for (const line of lines) {
    const trimmed = line.trim();
    let cls = '';
    if (/^\[\d+\/\d+\]/.test(trimmed) || trimmed === 'FINAL REPORT' || trimmed.startsWith('FINAL REPORT')) cls = 'head';
    else if (trimmed.startsWith('✓')) cls = 'ok';
    else if (trimmed.startsWith('✗')) cls = 'bad';
    else if (trimmed.startsWith('–')) cls = 'dim';
    else if (trimmed.startsWith('♪')) cls = 'info';
    else if (trimmed.startsWith('!') || trimmed.startsWith('»') || trimmed.startsWith('WARN')) cls = 'warn';
    else if (/^(OK|EMPTY)\b/.test(trimmed) || /^Status: COMPLETED$/.test(trimmed) || trimmed.startsWith('Saved:') || trimmed.startsWith('Marked row') || trimmed.startsWith('Done up to row') || trimmed.startsWith('Configuration OK') || trimmed.startsWith('Removed ')) cls = 'ok';
    else if (/^(FAIL|FAILED|SKIP|Cannot|Run failed|Run stopped|Traceback)\b/.test(trimmed) || /^\w+(Error|Exception):/.test(trimmed)) cls = 'bad';
    else if (/^=+$/.test(trimmed)) cls = /^=+$/.test(trimmed) ? 'dim rule' : 'dim';
    // "Saved: <path>" shows the file name; the whole path is in its tooltip.
    const file = trimmed.match(/^Saved: .*[\\/]([^\\/]+)$/);
    const fact = line.match(/^  ([A-Z][a-z]+(?: [a-z]+)?) {2,}(\S.*)$/);  // The summary of Check: name and value.
    if (fact) {
      log.append(factLine(fact[1], fact[2]), '\n');
      continue;
    }
    log.append(file ? el('span', { class: cls, text: 'Saved: ' + file[1], title: trimmed.slice(7) })
      : cls ? el('span', { class: cls }, withSettings(line)) : line, '\n');
  }
  if (atBottom) log.scrollTop = log.scrollHeight;
}

async function poll() {
  clearTimeout(state.poller);
  try {
    const job = await api('GET', '/api/job?since=' + state.logNext);
    appendLog(job.lines);
    state.logNext = job.next;
    state.job = job;
    showAutoTests(job.worker_tests);
    $('#log-status').textContent = job.running ? '' : finishText(job);
    refreshChrome();
    if (job.running) { state.poller = setTimeout(poll, 500); return; }
    state.poller = null;
    if (job.kind && job.returncode) showLog(true);
    if (state.tab === 'database' || (state.tab === 'setup' && job.kind === 'setup')) renderPage();
  } catch (error) {
    state.poller = setTimeout(poll, 2000);
    $('#log-status').textContent = error.error;
  }
}

function showLog(show) {
  $('#log-panel').hidden = !show;
  document.body.classList.toggle('log-open', show);
  $('#toggle-log').setAttribute('aria-expanded', String(show));
}

function takeToken() {
  const match = location.hash.match(/token=([\w-]+)/);
  if (match) {
    sessionStorage.setItem('gui.token', match[1]);
    if (new URLSearchParams(location.search).get('page') === 'setup') { state.tab = 'setup'; showLog(true); }  // First start: the download is going on.
    history.replaceState(null, '', location.pathname);
  }
  state.token = sessionStorage.getItem('gui.token') || '';
  return Boolean(match);
}

async function boot() {
  takeToken();
  window.addEventListener('hashchange', () => { if (takeToken()) load().catch((e) => banner('error', e.error)); });
  $('#save').addEventListener('click', save);
  $('#revert').addEventListener('click', async () => {
    if (!(await confirmBox(t('confirm.discard')))) return;
    for (const [key, value] of state.baseline) state.values.set(key, clone(value));
    state.order = [...state.baseOrder];
    state.decks = state.baseDecks.map((d) => [...d]);
    state.invalid.clear();
    render();
  });
  $('#reload').addEventListener('click', async () => {
    if (dirtyCount() && !(await confirmBox(t('confirm.reload')))) return;
    await load();
  });
  $('#run').addEventListener('click', () => start('run'));
  $('#run-db').addEventListener('click', () => start('run', { database_only: true }));
  $('#check').addEventListener('click', () => start('check'));
  $('#stop').addEventListener('click', async () => { await api('POST', '/api/stop', {}); poll(); });
  $('#workers').addEventListener('change', async () => {
    try { await api('POST', '/api/workers', { count: Number($('#workers').value) }); } catch (e) { banner('error', e.error); }
    poll();
  });
  $('#skip').addEventListener('click', async () => {
    try { await api('POST', '/api/skip', {}); } catch (e) { banner('error', e.error); }
    poll();
  });
  $('#page').addEventListener('click', toggleFold);
  $('#page').addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.card-head > h2[role="button"]')) { e.preventDefault(); toggleFold(e); }
  });
  new MutationObserver(updateFolds).observe($('#page'), { childList: true, subtree: true });  // Cards drawn later, too.
  $('#toggle-log').addEventListener('click', () => { const show = $('#log-panel').hidden; look.keepLog(show); showLog(show); });
  $('#close-log').addEventListener('click', () => { look.keepLog(false); showLog(false); });
  $('#clear-log').addEventListener('click', () => { $('#log').textContent = ''; });
  $('#open-output').addEventListener('click', () => api('POST', '/api/open', { what: 'output' }).catch((e) => banner('error', e.error)));
  $('#language-button').addEventListener('click', (e) => toggleMenu(e.currentTarget.parentElement));
  document.addEventListener('click', (e) => document.querySelectorAll('.lang-select').forEach((select) => {
    if (!select.contains(e.target)) toggleMenu(select, false);
  }));
  document.addEventListener('keydown', (e) => {
    const menu = e.target.closest?.('.lang-menu');
    if (!menu) return;
    const items = [...menu.children];
    const index = items.indexOf(document.activeElement);
    if (e.key === 'Escape') { toggleMenu(menu.parentElement, false); menu.parentElement.querySelector('[aria-haspopup]').focus(); }
    if (e.key === 'Tab') toggleMenu(menu.parentElement, false);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      items[(index + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length].focus();
    }
  });
  setUpFinder();
  window.addEventListener('beforeunload', (e) => { if (dirtyCount()) e.preventDefault(); });
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); if (!$('#save').disabled) save(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !document.querySelector('dialog[open]')) { e.preventDefault(); $('#find').focus(); $('#find').select(); }
  });
  try {
    await load();
  } catch (error) {
    banner('error', error.status === 403 ? t('error.token', {}, 'Open the GUI with the link printed by: python main.py --gui') : error.error);
  }
}

boot();
