/* Same shelf in Studio and the floating Mac window. Only IDs travel between windows. */
window.createTaskShelf = function({notify,use,copy}) {
  const box=document.getElementById("task-shelf-body");
  box.innerHTML=`
    <textarea rows="2" id="t-scratch" placeholder="Заметка или фрагмент текста" aria-label="Заметка" title="Вставьте текст или наберите заметку. Для хранения после выхода закрепите фрагмент."></textarea>
    <div class="actions">
      <button id="t-store" class="btn small" title="Добавить заметку в недавние фрагменты · Ctrl или ⌘ + Enter">Сохранить фрагмент</button>
      <button id="t-clear-shelf" class="btn small danger" title="Удалить недавние фрагменты. Закреплённые останутся.">Очистить недавние</button>
    </div>
    <input type="search" id="shelf-query" title="Найти по тексту или имени файла. Стрелки вверх и вниз выбирают результат. Enter вставляет или открывает его." aria-label="Поиск по полке" placeholder="Найти на полке">
    <div id="t-snippets"></div>`;
  const q=id=>box.querySelector("#"+id), query=q("shelf-query"), scratch=q("t-scratch");
  let pins=[], recent=[], version=-1, matches=[], index=0, pending=null;
  function btn(label,title,fn) {
    const b=document.createElement("button");
    b.className="btn small"; b.type="button"; b.title=title; b.textContent=label;
    b.onclick=async()=>{b.disabled=true;try {await fn();}catch(e){notify(e.message);}finally{b.disabled=false;}};
    return b;
  }
  function draw() {
    const root=q("t-snippets"), needle=query.value.trim().toLowerCase();
    root.replaceChildren(); matches=[]; index=0;
    for (const [label,items] of [["Недавние",recent],["Закреплённые",pins]]) {
      const shown=items.filter(item=>item.text.toLowerCase().includes(needle));
      if (!shown.length) continue;
      const title=document.createElement("strong");
      title.textContent=label+" · "+shown.length; root.append(title);
      for (const item of shown) {
        const row=document.createElement("div"), preview=document.createElement("span");
        const pinned=items===pins;
        row.className="actions"; preview.textContent=item.text.slice(0,170)+(item.text.length>170?"…":"");
        const insert=btn(item.task?"К файлу":"Вставить",item.task?"Показать результат в исходной задаче":"Вставить в описание без запуска задачи",()=>use(item));
        matches.push(insert);
        const pin=btn(pinned?"Открепить":"Закрепить",pinned?"Убрать с диска и оставить в недавних":"Сохранить на этом компьютере после перезапуска, без шифрования",()=>call(pinned?"unpin":"pin",{id:item.id}));
        pin.setAttribute("aria-pressed",String(pinned));
        row.append(preview,insert,btn("Копировать","Скопировать полный текст в буфер обмена",async()=>{await copy(item.text);notify("Скопировано");}),pin,
          btn("Удалить","Удалить фрагмент с полки, исходный файл останется",()=>call("remove",{id:item.id})));
        root.append(row);
      }
    }
    if (!matches.length) root.textContent=needle?"Совпадений нет":"Здесь появятся сохранённые фрагменты.";
    q("t-clear-shelf").disabled=!recent.length;
  }
  async function call(action="list",args={}) {
    try {
      const data=await core.call("task_shelf",{action,...args});
      if (!Array.isArray(data?.recent)) throw Error("Полка недоступна. Проверьте подключение к ядру.");
      if (data.version>=version) {
        version=data.version; pins=data.pins; recent=data.recent; draw();
      }
      return true;
    } catch (e) {notify(e.message);return false;}
  }
  async function store(text,ref={},silent=false) {
    if (!text.trim() && !ref.task) { if (!silent) notify("Добавьте текст."); return false; }
    if (text.length>50000) { if (!silent) notify("Выделите фрагмент до 50 000 символов."); return false; }
    if (!await call("add",{text,...ref})) return false;
    if (!silent) { query.value=""; draw(); notify("Добавлено на полку"); }
    return true;
  }
  q("t-store").onclick=async()=>{
    const text=scratch.value;
    if (await store(text) && scratch.value===text) scratch.value="";
  };
  scratch.onkeydown=e=>{ if ((e.ctrlKey||e.metaKey) && e.key==="Enter") {e.preventDefault();q("t-store").click();} };
  q("t-clear-shelf").onclick=()=>call("clear");
  query.oninput=draw;
  query.onkeydown=e=>{
    if (e.isComposing || !matches.length) return;
    if (e.key==="Enter") {e.preventDefault(); if (!e.repeat) matches[index].click(); return;}
    if (!["ArrowDown","ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    matches[index].classList.remove("shelf-choice");
    index=(index+(e.key==="ArrowDown"?1:-1)+matches.length)%matches.length;
    matches[index].classList.add("shelf-choice");
    matches[index].scrollIntoView({block:"nearest"});
  };
  const panel=box.closest("details");
  const visible=()=>!panel || panel.open;
  panel?.addEventListener("toggle",()=>{if (visible() && core.connected) call();});
  core.on("task_shelf_changed",e=>{
    clearTimeout(pending);
    pending=setTimeout(()=>{if(visible() && e.version>version) call();},120);
  });
  core.on("hello",()=>{version=-1; if (visible()) call();});
  if (visible() && core.connected) call();
  draw();
  return {store, find:async id=>await call() && [...recent,...pins].find(r=>r.id===id)};
};
