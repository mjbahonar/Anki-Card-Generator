'use strict';
// Look of the settings window: theme (calm or classic) and mode (auto, light or dark). Loaded before the page is
// drawn, so it does not flash. The server keeps the choice (Cache/gui.json) and puts it on <html data-saved-...>:
// the browser's storage changes with the GUI's port and can be cleared. app.js sends changes (look.onSave).
const look = (() => {
  const THEMES = ['calm', 'classic'];
  const MODES = ['auto', 'light', 'dark'];
  const system = matchMedia('(prefers-color-scheme: dark)');
  const root = document.documentElement;
  const listeners = [];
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
    root.dataset.mode = isDark() ? 'dark' : 'light';
    root.style.colorScheme = root.dataset.mode;
    listeners.forEach((listener) => listener());
  }
  system.addEventListener('change', apply);
  apply();
  const api = {
    onSave: null,
    THEMES, MODES,
    get theme() { return now.theme; },
    get mode() { return now.mode; },
    get dark() { return isDark(); },
    // Calm theme: whether the user keeps the run log column open.
    get logOpen() { return log === 'open'; },
    keepLog(open) { log = open ? 'open' : 'closed'; keep('log', log); },
    set(name, value) { now[name] = value; keep(name, value); apply(); },
    onChange(listener) { listeners.push(listener); },
  };
  return api;
})();
