/* Shared, literal dictation for the HUD and Studio. Do not write partial speech
   into a field: cancellation must leave its text, caret and selection intact. */
window.bindDraftInput = function ({name, mic, input, status, enabled, prepare, busy, swipe, refresh}) {
  let run = null, pointer = null, suppress = false, wheel = 0, lastWheel = 0, latched = false;
  const idleTitle = mic.title;
  const hint = "Удерживайте микрофон или Ctrl+Shift+Пробел, чтобы диктовать в черновик. Ctrl+Shift+D — начать или закончить. Esc — отменить.";
  const show = text => { status.textContent = text; status.hidden = !text; };
  function reset(message) {
    if (!run) return;
    clearTimeout(run.timeout);
    run = null;
    mic.classList.remove("recording");
    mic.setAttribute("aria-pressed", "false");
    mic.title = idleTitle;
    mic.setAttribute("aria-label", idleTitle);
    refresh?.();
    show(message);
  }
  async function end(cancel = false) {
    const current = run;
    if (!current || current.closing) return;
    if (current.stop === "draft_cancel") cancel = true;
    current.stop = cancel ? "draft_cancel" : "draft_finish";
    if (current.session == null) return;
    current.closing = true;
    show(cancel ? "Отменяю…" : "Завершаю распознавание…");
    try {
      const result = await core.call(current.stop, {owner:current.owner, session:current.session});
      if (run === current && (cancel || result?.ok === false)) reset("Запись остановлена. Поле не изменено.");
    } catch (e) {
      if (run === current) {
        current.closing = false;
        show("Не удалось остановить запись. Повторите нажатие или Esc. " + e.message);
      }
    }
  }
  async function start(by) {
    if (run || !enabled() || busy()) return;
    if (!core.connected) return show("Нет связи с ядром. Повторите после подключения.");
    const owner = name + "-" + Array.from(crypto.getRandomValues(new Uint8Array(12)), n=>n.toString(16).padStart(2,"0")).join("");
    const current = run = { by, owner, text:[], value:input.value, a:input.selectionStart, b:input.selectionEnd };
    show("Готовлю микрофон…");
    try {
      await prepare();
      if (run !== current) return;
      if (current.stop || !enabled()) return reset("Запись не начата.");
      const result = await core.call("draft_start", {owner});
      if (run !== current) return;
      if (result?.session == null) throw Error("Нет ответа от микрофона.");
      current.session = result.session;
      mic.classList.add("recording");
      mic.setAttribute("aria-pressed","true");
      mic.title = "Остановить запись и вставить текст в черновик. Esc — отменить без вставки.";
      mic.setAttribute("aria-label", mic.title);
      current.timeout = setTimeout(()=>end(), 120000);
      if (current.stop) return end(current.stop === "draft_cancel");
      show(by === "toggle" ? "Слушаю · Нажмите ещё раз для вставки · Esc — отменить" : "Слушаю · Отпустите для вставки · Esc — отменить");
    } catch (e) { if (run === current) reset(e.message || "Не удалось включить микрофон."); }
  }
  function toggle() { return run ? end() : start("toggle"); }
  core.on("draft_dictation", e => {
    if (!run || e.owner !== run.owner || (run.session != null && run.session !== e.session)) return;
    if (e.state === "cancelled") return reset("Диктовка отменена.");
    if (e.state === "partial" && e.text) {
      run.text.push(e.text.trim());
      if (!run.closing) show("Слушаю · " + run.text.join(" ").slice(-70));
    }
    if (e.state !== "done") return;
    const {value, a, b, text, stop} = run;
    const words = text.join(" ").trim();
    if (stop === "draft_cancel" || !words) return reset(stop === "draft_cancel" ? "Диктовка отменена." : "Речь не распознана.");
    const changed = input.value !== value;
    const left = changed ? input.value.length : a, right = changed ? left : b;
    const space = /\S$/.test(input.value.slice(0,left)) ? " " : "";
    const tail = /^[\p{L}\p{N}]/u.test(input.value.slice(right)) ? " " : "";
    input.setRangeText(space + words + tail, left, right, "end");
    input.dispatchEvent(new Event("input",{bubbles:true}));
    reset(changed ? "Поле изменилось. Диктовка добавлена в конец." : "Текст в черновике. Проверьте его.");
  });
  core.on("offline", () => reset("Связь прервана. Проверьте микрофон."));
  function consume(e) { e.preventDefault(); e.stopImmediatePropagation(); }
  document.addEventListener("keydown", e => {
    if (e.isComposing) return;
    if (e.key === "Escape" && (run || pointer)) { consume(e); clearPointer(); end(true); return; }
    if (!enabled() || !e.ctrlKey || !e.shiftKey || e.altKey || e.metaKey || !["Space","KeyD"].includes(e.code)) return;
    consume(e);
    if (!e.repeat) e.code === "KeyD" ? toggle() : start("key");
  }, true);
  document.addEventListener("keyup", e => {
    if (e.code === "Space" && run?.by === "key") { consume(e); end(); }
  }, true);
  function clearPointer() {
    if (pointer) { clearTimeout(pointer.timer); pointer = null; suppress = true; }
  }
  window.addEventListener("blur", () => { clearPointer(); if (run && run.by !== "toggle") end(); });
  window.addEventListener("pagehide", () => end(true));
  mic.addEventListener("pointerdown", e => {
    if (busy() || pointer || !enabled() || ![0,1].includes(e.button)) return;
    suppress = false;
    if (run) return;
    e.preventDefault();
    mic.setPointerCapture(e.pointerId);
    pointer = {id:e.pointerId};
    const begin = () => { suppress = true; start("pointer"); };
    if (e.button === 1) begin();
    else pointer.timer = setTimeout(begin, 280);
  });
  function release(e) {
    if (pointer?.id !== e.pointerId) return;
    clearTimeout(pointer.timer);
    pointer = null;
    if (run?.by === "pointer") end(e.type !== "pointerup");
  }
  for (const event of ["pointerup","pointercancel","lostpointercapture"]) mic.addEventListener(event, release);
  mic.addEventListener("click", e => {
    if (suppress && e.detail) { suppress = false; consume(e); return; }
    if (run || name === "task") { consume(e); toggle(); }
  }, true);
  mic.addEventListener("wheel", e => {
    if (!swipe() || !enabled() || busy() || e.ctrlKey || e.deltaMode || Math.abs(e.deltaX) <= 1.5*Math.abs(e.deltaY)) return;
    e.preventDefault();
    if (e.timeStamp - lastWheel > 400) { wheel = 0; latched = false; }
    lastWheel = e.timeStamp;
    if (latched) return;
    wheel += e.deltaX;
    if (Math.abs(wheel) >= 55) { latched = true; toggle(); }
  }, {passive:false});
  mic.title = idleTitle + " " + hint;
  mic.setAttribute("aria-label", mic.title);
  return {active:()=>!!run, cancel:()=>end(true), toggle, hint};
};
