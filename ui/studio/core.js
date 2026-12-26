/* Студия ai_help, основа: общее состояние, сохранение настроек и переключение разделов.
   S — снимок настроек из ядра (приходит в "hello" и событии "settings" — см. ai_help.js), personas/active/entities — личности.
   save(patch) шлёт core.call("settings_save", { patch }): ядро сливает частичный patch с настройками и возвращает их целиком.
   Клик по разделу слева подгружает его данные функциями из других файлов студии.
   ui/settings.html подключает файлы студии по порядку, и все они делят одну глобальную область: этот файл идёт первым,
   поэтому всё, что он вызывает сразу при загрузке, объявлено здесь же или раньше (assets/*.js); функции других файлов
   вызываются только из обработчиков кликов, когда всё уже загружено. */
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
// экранирование для innerHTML — общее для всех файлов студии (здесь, в первом файле: 24.10 у человека «escH is not defined»
// при подключении по коду — общий помощник жил в folder.js и пропал вместе с ним)
function escH(t) { return String(t == null ? "" : t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
// ошибки страницы — в журнал ядра (в отчёт): какой файл не загрузился и почему видно сразу, без догадок
window.__jsErr = window.__jsErr || [];
window.addEventListener("error", (e) => { window.__jsErr.push(`${e.message} @ ${(e.filename || "").split("/").pop()}:${e.lineno || 0}`); });
let S = null, personas = [], active = "lira", entities = [];
const brand = new AIHelpEntity($("#brand"), { style: "tactical", ring: false, still: true });
function updateStudioMark() {
  const mark = document.documentElement.classList.contains("st-light") ? "outline" : "filled";
  if (brand.assistantMark === mark) return;
  brand.assistantMark = mark;
  brand.configure();
}
updateStudioMark();
document.addEventListener("studio-skin-change", updateStudioMark);
const COLORS = ["#FFB547", "#3DF5C8", "#4FC3FF", "#9BD4FF", "#B78CFF", "#FF7AB6", "#FF6B5A", "#9BE15D", "#F5E663", "#7C8CFF", "#E6EEFF"];
const STYLE_NAMES = { nexus: "Нейросфера", aura: "Сфера", holobrain: "Голограмма мозга", lattice: "Кристалл", orbital: "Орбиты", tactical: "Радар", rings: "Кольца", strings: "Струны", particles: "Частицы" };

/* Состояние окна подтверждает оболочка. Скрытое окно не означает остановку ядра. */
let agentWindowVisible = false, agentWindowLoaded = false, agentCoreOnline = !!core.connected, agentToggleBusy = false;
let agentToggleTarget = null, agentStateRevision = 0;
function renderAgentToggle() {
  const b = $("#agent-toggle");
  if (!b) return;
  const name = (personas.find(p => p.id === active) || {}).name || "Помощник";
  const awake = agentToggleTarget !== false && agentWindowLoaded && agentWindowVisible && agentCoreOnline;
  $("#bname").textContent = name;
  b.setAttribute("aria-pressed", String(awake));
  b.setAttribute("aria-busy", String(agentToggleBusy));
  b.setAttribute("aria-disabled", String(agentToggleBusy));
  b.title = agentToggleBusy ? (agentToggleTarget === false ? `${name}: скрываю окно помощника…` : `${name}: загружаю помощника и открываю окно…`) : awake
    ? `${name}: скрыть окно помощника. Фоновые задачи продолжат работать. Повторное нажатие покажет окно.`
    : `${name}: помощник спит. Нажмите, чтобы загрузить его и показать окно. Скрытый портрет не означает отключение микрофона или фоновых задач.`;
  b.setAttribute("aria-label", b.title);
  b.classList.toggle("agent-sleeping", !awake);
  const state = awake ? "idle" : "sleeping";
  if (brand.state !== state) brand.set({state, level: 0});
}
function agentToggleState(state) {
  if (typeof state === "boolean") {
    agentWindowVisible = state; agentWindowLoaded = true;
  } else if (state) {
    agentWindowLoaded = state.loaded !== false;
    agentWindowVisible = state.visible !== undefined ? !!state.visible : !state.in_tray;
  }
  renderAgentToggle();
}
async function refreshAgentWindowState() {
  const a = window.api && window.api();
  const revision = agentStateRevision;
  if (a && typeof a.tray_state === "function") {
    const state = await a.tray_state();
    if (revision === agentStateRevision) agentToggleState(state);
  }
}
async function toggleAgentWindow() {
  if (agentToggleBusy) return;
  const a = window.api && window.api();
  if (!a || typeof a.show !== "function" || typeof a.hide !== "function") { toast("Окно агента доступно из запущенного ai_help.app"); return; }
  // Открытое окно скрываем сразу, даже если ядро потеряло связь.
  // Проверка состояния нужна только перед пробуждением: окно могли закрыть снаружи.
  const hiding = agentWindowLoaded && agentWindowVisible;
  agentToggleTarget = !hiding;
  agentStateRevision++;
  agentToggleBusy = true; renderAgentToggle();
  try {
    if (!hiding) await refreshAgentWindowState();
    const next = hiding ? false : !(agentWindowVisible && agentWindowLoaded);
    agentToggleTarget = next; renderAgentToggle();
    const result = await (next ? (typeof a.wake_agent === "function" ? a.wake_agent() : a.show("card")) : a.hide("card"));
    if (result && result.ok === false) throw new Error(result.error || "Не удалось загрузить помощника");
    agentToggleState(result && result.visible !== undefined ? result : next);
    await refreshAgentWindowState();
  } catch (e) { toast(e.message || "Не удалось изменить окно агента", 5000, "bad"); }
  finally { agentStateRevision++; agentToggleTarget = null; agentToggleBusy = false; renderAgentToggle(); }
}
const agentToggle = $("#agent-toggle");
if (agentToggle) {
  agentToggle.onclick = toggleAgentWindow;
  agentToggle.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleAgentWindow(); } };
  refreshAgentWindowState().catch(() => {});
  window.addEventListener("pywebviewready", () => refreshAgentWindowState().catch(() => {}));
  window.addEventListener("focus", () => refreshAgentWindowState().catch(() => {}));
  setInterval(() => { if (!document.hidden && !agentToggleBusy) refreshAgentWindowState().catch(() => {}); }, 2000);
}
core.on("hello", () => { agentCoreOnline = true; renderAgentToggle(); })
  .on("offline", () => { agentCoreOnline = false; renderAgentToggle(); });
renderAgentToggle();

function toast(t, ms, kind = "") {
  const el = $("#toast");
  el.textContent = t; el.className = "toast show";
  if (kind) el.classList.add(kind);
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), ms || 1800);
}
const get = (path) => path.split(".").reduce((o, k) => (o || {})[k], S);
function patchOf(path, v) { const keys = path.split("."), out = {}; let cur = out; keys.slice(0, -1).forEach(k => cur = cur[k] = {}); cur[keys.at(-1)] = v; return out; }
let saveT = {};
function save(patch, quiet) {
  return core.call("settings_save", { patch }).then(s => { S = s; if (!quiet) toast("Сохранено"); refreshStatic(); }).catch(e => toast(e.message));
}

/* «Безопасность» → «Ваши данные»: общий текст assets/privacy.js (тот же — на телефоне и у самой помощницы) */
if (window.DEWIAR_PRIVACY && $("#priv-box")) {
  const e = (t) => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  $("#priv-box").innerHTML = ($("#priv-box").closest("details") ? "" : `<h3 style="font-size:15px;margin-bottom:8px">${e(DEWIAR_PRIVACY.title)}</h3>`)
    + DEWIAR_PRIVACY.items.map(([t, x]) => `<p class="hint" style="margin:0 0 6px"><b style="color:var(--ink);font-weight:600">${e(t)}.</b> ${e(x)}</p>`).join("");
}

/* навигация */
/* «Душа»: дневник, душа, конституция и «Обо мне» — один пункт слева; каждая страница остаётся отдельной <section>,
   а сверху у неё полоска вкладок. Вкладку открывает скрытая кнопка nav с тем же data-p; _direct отличает такой
   переход от клика по пункту «Душа», который возвращает на последнюю открытую вкладку (soul_tab). */
const SOUL_TABS = [["diary", "Дневник"], ["soul", "Душа"], ["const", "Конституция"], ["me", "Обо мне"]];
const lsGet = (k, d) => { try { return LS.get(k, d); } catch (e) { return d; } };   // LS объявлен позже, в memory.js
function soulGo(p) { const b = $(`nav button[data-p="${p}"]`); if (!b) return; b._direct = true; b.click(); b._direct = false; }
SOUL_TABS.forEach(([p]) => {
  const sec = $("#p-" + p); if (!sec) return;
  const bar = document.createElement("div"); bar.className = "stabs";
  bar.innerHTML = SOUL_TABS.map(([q, t]) => `<button data-go="${q}">${t}</button>`).join("");
  $$("button", bar).forEach(x => x.onclick = () => soulGo(x.dataset.go));
  sec.insertBefore(bar, sec.firstChild);
});
$$("nav button[data-p]").forEach(b => b.onclick = () => {
  if (b.dataset.p === "diary" && !b._direct) {                 // «Душа» слева — открываем вкладку, на которой были
    const t = lsGet("soul_tab", "diary");
    if (t !== "diary" && SOUL_TABS.some(x => x[0] === t)) return soulGo(t);
  }
  $$("nav button").forEach(x => x.classList.toggle("cur", x === b));
  const voicePage = b.dataset.p === "voice";
  $$("section").forEach(s => s.classList.toggle("cur", voicePage
    ? (s.id === "p-voice" || s.id === "p-sound")
    : s.id === "p-" + b.dataset.p));
  window.dispatchEvent(new CustomEvent("ai_help:studio-page", { detail: { page: b.dataset.p } }));
  if (SOUL_TABS.some(t => t[0] === b.dataset.p)) { $('nav button[data-p="diary"]').classList.add("cur"); $$(".stabs button").forEach(x => x.classList.toggle("on", x.dataset.go === b.dataset.p)); try { LS.set("soul_tab", b.dataset.p); } catch (e) { } }
  if (b.dataset.p === "soul") loadSoul();
  if (b.dataset.p === "const") loadConst();
  if (b.dataset.p === "ref") loadRefs();             // «Рефералы» — с облака, настройки не нужны
  if (b.dataset.p === "notes") loadNotesPage();      // «Заметки» — файлы папки ассистента
  if (b.dataset.p === "pay" && window.loadPayPage) loadPayPage();      // «Платежи» (studio/pay.js)
  if (b.dataset.p === "vault" && window.loadVaultPage) loadVaultPage();  // «Сейф паролей» (studio/vault.js)
  if (!S) return;                                    // данные подгрузятся после связи с ядром
  if (b.dataset.p === "voice" || b.dataset.p === "sound") loadDevices();
  if (b.dataset.p === "about") core.call("status").then(renderStatus).catch(() => {});
  if (b.dataset.p === "skills") { loadPlugins(); core.call("skills").then(renderSkills).catch(() => {}); core.call("mcp_status").then(renderMcp).catch(() => {});
    if (S.skills && S.skills.catalog_url) { $("#cat-url").value = S.skills.catalog_url; openCatalog(); } }
  if (b.dataset.p === "me") loadMe();
  if (b.dataset.p === "tricks") loadTricks();       // «Что я умею» — data/tricks.json через ядро
  clearInterval(mTimer);
  if (b.dataset.p === "memory") { loadNotes(); loadMemory(!!mNet); setTimeout(mPanes, 0); mTimer = setInterval(() => { if (!document.hidden) loadMemory(true); }, 30000); }
  if (b.dataset.p === "voice") core.call("voices_warm").catch(() => {});
  if (b.dataset.p === "brain") core.call("cloud_status", { refresh: true }).then(cloudFill).catch(() => {});
  if (b.dataset.p === "dw") { dwLoad(); dwQr(); }
  if (b.dataset.p === "hands") { core.call("tools").then(renderTools).catch(() => {}); }
  if (b.dataset.p === "reminders") loadReminders();
  if (b.dataset.p === "servers") svLoad();
  if (b.dataset.p === "calendar") loadCalendar();
  if (b.dataset.p === "folder") loadFolder();
  if (b.dataset.p === "diary") loadDiary();
  if (b.dataset.p === "safety") { loadSafety(); loadVault(); loadBackups(); }
  if (b.dataset.p === "tasks") loadTasks();
  if (b.dataset.p === "prompter") loadMeetings();
  if (b.dataset.p === "about") core.call("update_status").then(renderUpdate).catch(() => {});
  if (b.dataset.p === "voice") loadVosk();
  if (b.dataset.p === "look") loadLook();
  if (b.dataset.p === "close") loadClose(true);
  if (b.dataset.p === "chat") loadChat();
  if (b.dataset.p === "home" && window.loadHome) loadHome();
});
