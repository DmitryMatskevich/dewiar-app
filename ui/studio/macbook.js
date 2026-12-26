/* MacBook settings: scoped toggles; the core owns Finder and caffeinate changes. */
(() => {
  const panel = document.getElementById('p-macbook');
  if (!panel) return;
  const hidden = document.getElementById('macbook-hidden-files');
  const awake = document.getElementById('macbook-keep-awake');
  const display = document.getElementById('macbook-keep-display');
  const hiddenStatus = document.getElementById('macbook-hidden-status');
  const sleepStatus = document.getElementById('macbook-sleep-status');
  const appsOpen = document.getElementById('macbook-apps-open');
  const appsDialog = document.getElementById('macbook-apps-dlg');
  const appsDone = document.getElementById('macbook-apps-done');
  const appsRefresh = document.getElementById('macbook-apps-refresh');
  const appsStatus = document.getElementById('macbook-apps-status');
  const appsList = document.getElementById('macbook-apps-list');
  const sortName = document.getElementById('macbook-sort-name');
  const sortMemory = document.getElementById('macbook-sort-memory');
  const appsFilter = document.getElementById('macbook-app-filter');
  let state = null, busy = false, appsBusy = false, appsData = null, appsSort = 'memoryDesc', appsQuery = '';
  const current = () => document.querySelector('nav button.cur')?.dataset.p === 'macbook';

  function message(node, value, bad = false) {
    node.textContent = value || '';
    node.classList.toggle('bad', !!bad);
  }
  function controlsDisabled(disabled) {
    [hidden, awake, display].forEach(input => { input.disabled = disabled || busy; });
  }
  function appButton(label, handler, disabled = false) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'btn small danger'; button.textContent = label;
    button.disabled = disabled; button.addEventListener('click', handler); return button;
  }
  function sortApplications(items) {
    const rows = [...items];
    const byName = (a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ru', {sensitivity: 'base'}) || Number(a.pid || 0) - Number(b.pid || 0);
    const byMemory = (a, b) => Number(a.memory_gib || 0) - Number(b.memory_gib || 0) || byName(a, b);
    const filtered = rows.filter(item => !appsQuery || String(item.name || '').toLocaleLowerCase('ru').includes(appsQuery));
    return filtered.sort(appsSort === 'nameAsc' ? byName : appsSort === 'nameDesc' ? (a, b) => byName(b, a)
      : appsSort === 'memoryAsc' ? byMemory : (a, b) => byMemory(b, a));
  }
  function paintSortButtons() {
    if (sortName) {
      const asc = appsSort === 'nameAsc'; sortName.title = `Сортировать по имени: ${asc ? 'А–Я' : 'Я–А'}. Нажмите ещё раз для ${asc ? 'Я–А' : 'А–Я'}.`;
      sortName.classList.toggle('primary', appsSort.startsWith('name')); sortName.setAttribute('aria-pressed', appsSort.startsWith('name') ? 'true' : 'false');
    }
    if (sortMemory) {
      const asc = appsSort === 'memoryAsc'; sortMemory.title = `Сортировать по памяти: ${asc ? 'меньше → больше' : 'больше → меньше'}. Нажмите ещё раз для ${asc ? 'больше → меньше' : 'меньше → больше'}.`;
      sortMemory.classList.toggle('primary', appsSort.startsWith('memory')); sortMemory.setAttribute('aria-pressed', appsSort.startsWith('memory') ? 'true' : 'false');
    }
  }
  function renderApplications(data) {
    if (!appsList) return;
    if (data) appsData = data;
    data = appsData || {};
    appsList.replaceChildren();
    const allApplications = data?.applications || [];
    const applications = sortApplications(allApplications);
    paintSortButtons();
    const count = applications.length, totalCount = allApplications.length;
    if (appsStatus) {
      const access = data?.accessibility ? '' : ' Окна будут видны после разрешения «Универсальный доступ». ';
      message(appsStatus, data?.supported === false ? (data.message || 'Функция доступна только на macOS.')
        : `Показано приложений: ${count} из ${totalCount}.${access}${data?.message || ''}`, !data?.supported);
    }
    if (!applications.length) {
      const empty = document.createElement('div'); empty.className = 'macbook-app-empty';
      empty.textContent = data?.supported === false ? 'Список приложений недоступен на этой системе.' : 'Открытых приложений не найдено.';
      appsList.append(empty); return;
    }
    applications.forEach(item => {
      const row = document.createElement('div'); row.className = 'macbook-app-row';
      if (item.active) row.classList.add('is-active');
      const info = document.createElement('div'); info.className = 'macbook-app-info';
      const title = document.createElement('div'); title.className = 'macbook-app-title';
      const name = document.createElement('b'); name.textContent = item.name || 'Приложение';
      const memory = document.createElement('strong'); memory.textContent = `ОЗУ ${Number(item.memory_gib || 0).toFixed(2)} ГБ`;
      title.append(name, memory);
      const meta = document.createElement('div'); meta.className = 'macbook-app-meta';
      meta.textContent = `${item.active ? 'активно · ' : ''}PID ${item.pid} · окон: ${item.window_count || 0}` + (item.path ? ` · ${item.path}` : '');
      const windows = document.createElement('div'); windows.className = 'macbook-app-windows';
      (item.windows || []).forEach(win => {
        const chip = document.createElement('span'); chip.className = 'macbook-app-window';
        if (win.minimized) chip.classList.add('minimized');
        chip.title = win.minimized ? 'Свернутое окно' : 'Окно приложения';
        chip.textContent = win.title || 'Без названия'; windows.append(chip);
      });
      if (!item.windows?.length) {
        const noWindows = document.createElement('span'); noWindows.className = 'macbook-app-meta';
        noWindows.textContent = data?.accessibility ? 'Доступных окон нет' : 'Окна скрыты без разрешения macOS'; windows.append(noWindows);
      }
      info.append(title, meta, windows); row.append(info);
      if (item.closable) {
        const close = appButton('Принудительно закрыть', async () => {
          const ok = typeof ask === 'function'
            ? await ask(`Принудительно закрыть «${item.name}»? Несохранённые данные могут потеряться.`, {ok: 'Закрыть', danger: true})
            : window.confirm(`Принудительно закрыть «${item.name}»? Несохранённые данные могут потеряться.`);
          if (!ok) return;
          close.disabled = true; message(appsStatus, `Закрываю «${item.name}» принудительно…`);
          try {
            const result = await core.call('macbook_force_quit', {pid: item.pid});
            message(appsStatus, result.closed ? `«${item.name}» закрыто принудительно.` : (result.message || 'Закрытие запрошено.'));
            await loadApplications();
          } catch (error) { message(appsStatus, 'Не удалось закрыть приложение: ' + error.message, true); close.disabled = false; }
        }, !!item.protected);
        row.append(close);
      } else {
        const protectedNote = document.createElement('span'); protectedNote.className = 'macbook-app-meta';
        protectedNote.textContent = 'защищено'; row.append(protectedNote);
      }
      appsList.append(row);
    });
  }
  function chooseSort(key) {
    if (key === 'name') appsSort = appsSort === 'nameAsc' ? 'nameDesc' : 'nameAsc';
    else appsSort = appsSort === 'memoryAsc' ? 'memoryDesc' : 'memoryAsc';
    renderApplications();
  }
  function openApplications() {
    if (!appsDialog) return;
    if (!appsDialog.open) appsDialog.showModal();
    loadApplications();
  }
  async function loadApplications() {
    if (appsBusy || !current() || typeof core === 'undefined') return;
    appsBusy = true; if (appsRefresh) appsRefresh.disabled = true;
    if (appsStatus && !appsList.children.length) message(appsStatus, 'Получаю все открытые приложения и окна…');
    try { renderApplications(await core.call('macbook_applications')); }
    catch (error) { message(appsStatus, 'Не удалось получить список приложений: ' + error.message, true); }
    finally { appsBusy = false; if (appsRefresh) appsRefresh.disabled = !state?.supported; }
  }
  function paint(next) {
    state = next;
    hidden.checked = !!next.show_hidden_files;
    awake.checked = !!next.keep_awake;
    display.checked = !!next.keep_display_awake;
    controlsDisabled(!next.supported);
    if (!next.supported) {
      message(hiddenStatus, 'Эти настройки работают в версии ai_help для macOS.');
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
    loadApplications();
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
  if (appsRefresh) appsRefresh.addEventListener('click', loadApplications);
  if (appsOpen) appsOpen.addEventListener('click', openApplications);
  if (appsDone) appsDone.addEventListener('click', () => appsDialog?.close());
  if (appsDialog) appsDialog.addEventListener('click', event => { if (event.target === event.currentTarget) appsDialog.close(); });
  if (sortName) sortName.addEventListener('click', () => chooseSort('name'));
  if (sortMemory) sortMemory.addEventListener('click', () => chooseSort('memory'));
  if (appsFilter) appsFilter.addEventListener('input', () => { appsQuery = appsFilter.value.trim().toLocaleLowerCase('ru'); renderApplications(); });
  window.addEventListener('ai_help:studio-page', event => { if (event.detail?.page === 'macbook') load(); });
  core.on('hello', () => { if (current()) load(); });
  core.on('voice_command', event => {
    if (current() && event?.action === 'macbook_active_windows') openApplications();
    else if (current() && event?.action?.startsWith('macbook_')) load();
  });
  if (current()) setTimeout(() => { load(); if (new URLSearchParams(location.search).has('macbook_windows')) openApplications(); }, 0);
})();
