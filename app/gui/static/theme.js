'use strict';
// Look of the settings window: theme (calm, classic or mac) and mode (auto, light or dark). Loaded before the page is
// drawn, so it does not flash. The server keeps the choice (Cache/gui.json) and puts it on <html data-saved-...>:
// the browser's storage changes with the GUI's port and can be cleared. app.js sends changes (look.onSave).
const look = (() => {
  const THEMES = ['calm', 'classic', 'mac'];
  const RAIL = ['calm', 'mac'];  // Themes laid out by rail.css.
  const MODES = ['auto', 'light', 'dark'];
  const system = matchMedia('(prefers-color-scheme: dark)');
  const root = document.documentElement;
  const listeners = [];
  // The browser tab's icon is the logo in the sidebar: index.html has the calm theme's, these are the others'.
  const icon = document.querySelector('link[rel="icon"]');
  const svg = (size, shapes) => 'data:image/svg+xml,'
    + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}">${shapes}</svg>`);
  const icons = {
    calm: icon.href,
    classic: svg(34, '<rect x="2" y="6" width="22" height="26" rx="6" fill="#5b5bd6"/><rect x="11" y="1" width="22" height="26" rx="6" fill="#adadea"/>'),
    mac: svg(36, '<linearGradient id="g" x2="0" y2="1"><stop stop-color="#4aa5ff"/><stop offset="1" stop-color="#0a63d8"/></linearGradient>'
      + '<rect width="36" height="36" rx="9" fill="url(#g)"/><rect x="8" y="11" width="14" height="18" rx="3.500" fill="#a9d2ff"/><rect x="14" y="7" width="14" height="18" rx="3.500" fill="#fff"/>'),
  };
  const saved = (name, allowed) => {
    const value = root.getAttribute('data-saved-' + name);
    return allowed.includes(value) ? value : allowed[0];
  };
  const keep = (name, value) => { if (api.onSave) api.onSave(name, value); };
  const now = { theme: saved('theme', THEMES), mode: saved('mode', MODES) };
  let log = saved('log', ['closed', 'open']);
  const isDark = () => (now.mode === 'auto' ? system.matches : now.mode === 'dark');
  function apply() {
    root.dataset.theme = now.theme;
    root.dataset.layout = api.rail ? 'rail' : 'wide';
    root.dataset.mode = isDark() ? 'dark' : 'light';
    root.style.colorScheme = root.dataset.mode;
    icon.href = icons[now.theme];
    listeners.forEach((listener) => listener());
  }
  const api = {
    onSave: null,
    THEMES, MODES,
    get theme() { return now.theme; },
    get rail() { return RAIL.includes(now.theme); },
    icon: (theme) => icons[theme],
    get mode() { return now.mode; },
    get dark() { return isDark(); },
    // Themes with a rail: whether the user keeps the run log column open.
    get logOpen() { return log === 'open'; },
    keepLog(open) { log = open ? 'open' : 'closed'; keep('log', log); },
    set(name, value) { now[name] = value; keep(name, value); apply(); },
    onChange(listener) { listeners.push(listener); },
  };
  system.addEventListener('change', apply);
  apply();
  return api;
})();
