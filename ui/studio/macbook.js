/* MacBook settings: scoped toggles; the core owns Finder and caffeinate changes. */
(() => {
  const panel = document.getElementById('p-macbook');
  if (!panel) return;
  const hidden = document.getElementById('macbook-hidden-files');
  const awake = document.getElementById('macbook-keep-awake');
  const display = document.getElementById('macbook-keep-display');
  const hiddenStatus = document.getElementById('macbook-hidden-status');
  const sleepStatus = document.getElementById('macbook-sleep-status');
  let state = null, busy = false;
  const current = () => document.querySelector('nav button.cur')?.dataset.p === 'macbook';

  function message(node, value, bad = false) {
    node.textContent = value || '';
    node.classList.toggle('bad', !!bad);
  }
  function controlsDisabled(disabled) {
    [hidden, awake, display].forEach(input => { input.disabled = disabled || busy; });
  }
  function paint(next) {
    state = next;
    hidden.checked = !!next.show_hidden_files;
    awake.checked = !!next.keep_awake;
    display.checked = !!next.keep_display_awake;
    controlsDisabled(!next.supported);
    if (!next.supported) {
      message(hiddenStatus, 'Эти настройки работают в версии Dewiar для macOS.');
      message(sleepStatus, 'Режим сна MacBook доступен только на macOS.');
    } else {
      message(hiddenStatus, next.show_hidden_files ? 'Finder показывает скрытые файлы.' : 'Finder скрывает файлы, помеченные как скрытые.');
      message(sleepStatus, next.keep_awake
        ? (next.keep_display_awake ? 'Mac не уснёт, и экран останется включённым.' : 'Mac не уснёт; экран может выключиться.')
        : 'Режим предотвращения сна выключен.');
    }
  }
  async function load() {
    if (busy || !current() || typeof core === 'undefined') return;
    busy = true; controlsDisabled(true);
    try { paint(await core.call('macbook_state')); }
    catch (error) {
      message(hiddenStatus, 'Не удалось прочитать настройки: ' + error.message, true);
      message(sleepStatus, 'Откройте раздел ещё раз, чтобы повторить загрузку.', true);
      controlsDisabled(false);
    } finally { busy = false; if (state?.supported) controlsDisabled(false); }
  }
  async function saveHidden() {
    if (!state?.supported || busy) return;
    busy = true; controlsDisabled(true); message(hiddenStatus, 'Меняю настройку Finder…');
    try { paint(await core.call('macbook_hidden_files_set', {enabled: hidden.checked})); }
    catch (error) { message(hiddenStatus, 'Не удалось изменить Finder: ' + error.message, true); await reloadAfterError(); }
    finally { busy = false; if (state?.supported) controlsDisabled(false); }
  }
  async function saveSleep() {
    if (!state?.supported || busy) return;
    busy = true; controlsDisabled(true); message(sleepStatus, 'Применяю режим сна…');
    try { paint(await core.call('macbook_sleep_set', {enabled: awake.checked, keep_display_awake: display.checked})); }
    catch (error) { message(sleepStatus, 'Не удалось изменить режим сна: ' + error.message, true); await reloadAfterError(); }
    finally { busy = false; if (state?.supported) controlsDisabled(false); }
  }
  async function reloadAfterError() {
    try { paint(await core.call('macbook_state')); } catch (_) { /* keep the error visible */ }
  }
  hidden.addEventListener('change', saveHidden);
  awake.addEventListener('change', saveSleep);
  display.addEventListener('change', saveSleep);
  window.addEventListener('dewiar:studio-page', event => { if (event.detail?.page === 'macbook') load(); });
  core.on('hello', () => { if (current()) load(); });
  if (current()) setTimeout(load, 0);
})();
