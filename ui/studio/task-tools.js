/* Tools operate on the open Studio window. No system clipboard polling. */
window.taskTools = (() => {
  const panel = $("#tasks-work-content"), goal = $("#t-goal"), search = $("#t-search");
  const filter = $("#t-filter"), day = $("#t-date"), back = $("#t-back");
  const visible = el => !!el.getClientRects().length && !document.querySelector("dialog[open]");
  const voice = bindDraftInput({
    name:"task", input:goal, mic:$("#t-dictate"), status:$("#t-voice-state"),
    enabled:()=>visible(goal), busy:()=>$("#t-go").disabled, swipe:()=>!!S?.ui?.draft_swipe,
    prepare:async () => {
      if ((await core.call("audio_state"))?.audio_mode === "text")
        throw Error("Сначала включите голосовой режим кнопкой микрофона в окне помощника.");
    }
  });
  const visibility = new MutationObserver(() => {
    if (voice.active() && !visible(goal)) voice.cancel();
  });
  for (const el of [panel, $("#p-tasks"), $("#t-form")])
    visibility.observe(el,{attributes:true, attributeFilter:["hidden","class","style"]});

  const toggle = $("#t-tools-toggle"), tools = $("#t-tools");
  function expand(on) {
    toggle.setAttribute("aria-expanded", String(on));
    tools.hidden = !on;
  }
  toggle.onclick = ()=>expand(tools.hidden);
  let rows = [], recent = [], undo = null;
  const shelf = [];
  function apply() {
    const needle = search.value.toLowerCase().trim(), mode = filter.value;
    let count = 0;
    for (const row of rows) {
      const match = !mode || mode === row.status || (mode === "active" && ["running","sleeping"].includes(row.status))
        || (mode === "attention" && ["waiting","paused"].includes(row.status))
        || (mode === "pinned" && row.el.classList.contains("pinned"));
      row.el.hidden = !match || !row.key.includes(needle) || !!day.value && day.value !== row.date;
      if (!row.el.hidden) ++count;
    }
    $("#t-found").textContent = count ? count + " из " + rows.length : rows.length ? "Совпадений нет" : "Нет задач";
    $("#t-reset").disabled = !(needle || mode || day.value);
    $("#t-filter-count").textContent = $("#t-reset").disabled ? "" : " · "+count+"/"+rows.length;
  }
  function reset() { search.value = filter.value = day.value = ""; apply(); }
  for (const el of [search,filter,day]) el.addEventListener("input",apply);
  $("#t-reset").onclick = reset;
  search.onkeydown = e => {
    if (e.key === "Escape") { e.preventDefault(); reset(); }
    if (e.key === "Enter") rows.find(row=>!row.el.hidden)?.el.click();
  };
  back.onclick = () => { if (recent[1]) { reset(); openTask(recent[1]); } };
  function loaded(list) {
    const items = $$("#t-list .titem");
    rows = list.map((t,i)=>{
      const date = new Date(t.created), el = items[i];
      el.tabIndex = 0;
      el.title = "Открыть задачу «" + t.title + "» · " + (t.status_ru || t.status);
      el.onkeydown = e => {
        if (e.target === el && ["Enter"," "].includes(e.key)) { e.preventDefault(); el.click(); }
      };
      return {el, key:(t.title+" "+t.id).toLowerCase(), status:t.status,
        date:[date.getFullYear(),date.getMonth()+1,date.getDate()].map(n=>String(n).padStart(2,"0")).join("-")};
    });
    recent = recent.filter(id=>rows.some(r=>r.el.dataset.taskId===id));
    back.disabled = recent.length < 2;
    apply();
  }
  function opened(id) {
    recent = [id,...recent.filter(item=>item!==id)].slice(0,2);
    back.disabled = recent.length < 2;
  }
  function replace(text, a=goal.selectionStart, b=goal.selectionEnd) {
    if (voice.active()) return toast("Сначала завершите диктовку.");
    undo = {value:goal.value,a,b};
    goal.setRangeText(text,a,b,"end");
    undo.after = goal.value;
    $("#t-undo").disabled = false;
    goal.focus();
  }
  goal.addEventListener("input",()=>{ undo = null; $("#t-undo").disabled = true; });
  $("#t-undo").onclick = () => {
    if (!undo || undo.after !== goal.value || voice.active()) return;
    goal.value = undo.value;
    goal.setSelectionRange(undo.a,undo.b);
    goal.focus(); undo = null; $("#t-undo").disabled = true;
  };
  $("#t-layout").onclick = () => {
    let a=goal.selectionStart, b=goal.selectionEnd;
    if (a===b) { a=0; b=goal.value.length; }
    if (!b) return toast("Введите или выделите текст.");
    const source=goal.value.slice(a,b);
    const en="`qwertyuiop[]asdfghjkl;'zxcvbnm,.", ru="ёйцукенгшщзхъфывапролджэячсмитьбю";
    const reverse = (source.match(/[а-яё]/gi)||[]).length > (source.match(/[a-z]/gi)||[]).length;
    const [from,to] = reverse ? [ru,en] : [en,ru];
    const result = Array.from(source,c=>{
      const i=from.indexOf(c.toLowerCase());
      if (i<0) return c;
      return c===c.toLowerCase()?to[i]:to[i].toUpperCase();
    }).join("");
    if (source !== result) replace(result,a,b);
  };
  document.addEventListener("keydown", e=>{
    if (!visible(panel) || e.isComposing || e.defaultPrevented || e.repeat) return;
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.code==="KeyK") {
      e.preventDefault(); expand(true); search.focus(); search.select();
    } else if (e.altKey && e.shiftKey && !e.metaKey && !e.ctrlKey) {
      if (e.code==="ArrowLeft" && !back.disabled) { e.preventDefault(); back.click(); }
      if (e.code==="KeyL" && e.target===goal) { e.preventDefault(); $("#t-layout").click(); }
    }
  });
  function button(label,title,action) {
    const b=document.createElement("button");
    b.type="button"; b.className="btn small"; b.textContent=label; b.title=title; b.onclick=action;
    return b;
  }
  function insert(text) {
    if (!visible(goal)) $("#t-new").click();
    if (visible(goal)) replace(text);
  }
  function draw() {
    $("#t-snippets").replaceChildren(...shelf.map(text=>{
      const row=document.createElement("div"), preview=document.createElement("span");
      row.className="actions"; preview.textContent=text.slice(0,120)+(text.length>120?"…":"");
      row.append(preview,button("Вставить","Вставить в описание задачи у курсора",()=>insert(text)),
        button("Копировать","Скопировать весь фрагмент",()=>chatCopyText(text).then(()=>toast("Скопировано")).catch(e=>toast(e.message))),
        button("Удалить","Убрать этот фрагмент с полки",()=>{ shelf.splice(shelf.indexOf(text),1); draw(); }));
      return row;
    }));
    $("#t-clear-shelf").disabled=!shelf.length;
  }
  function store(text) {
    if (!text.trim()) { toast("Добавьте текст."); return false; }
    if (text.length>50000) { toast("Выделите фрагмент до 50 000 символов."); return false; }
    if (shelf.includes(text)) shelf.splice(shelf.indexOf(text),1);
    shelf.unshift(text); shelf.length=Math.min(12,shelf.length);
    draw(); toast("На полке · "+shelf.length+" из 12"); return true;
  }
  $("#t-store").onclick=()=>{ if (store($("#t-scratch").value)) $("#t-scratch").value=""; };
  $("#t-clear-shelf").onclick=()=>{ shelf.length=0; draw(); };
  draw();
  const pop=document.createElement("div");
  pop.id="t-selection"; pop.hidden=true; pop.className="actions";
  let selected="";
  pop.onpointerdown=e=>e.preventDefault();
  pop.append(button("На полку","Сохранить выделение в этом окне",()=>{store(selected);pop.hidden=true;}),
    button("В задачу","Вставить выделение в описание новой задачи без запуска",()=>{insert(selected);pop.hidden=true;}));
  panel.append(pop);
  document.addEventListener("selectionchange",()=>{
    const s=window.getSelection();
    pop.hidden=true;
    if (!s?.rangeCount || s.isCollapsed || !visible(panel) || !$("#t-view").contains(s.anchorNode) ||
        !$("#t-view").contains(s.focusNode) || document.activeElement.matches("input,textarea")) return;
    selected=s.toString();
    if (!selected.trim()) return;
    const rect=s.getRangeAt(0).getBoundingClientRect();
    pop.hidden=false;
    pop.style.left=Math.max(6,Math.min(innerWidth-pop.offsetWidth-6,rect.left))+"px";
    pop.style.top=Math.max(6,Math.min(innerHeight-pop.offsetHeight-6,rect.top-pop.offsetHeight-6))+"px";
  });
  window.addEventListener("scroll",()=>pop.hidden=true,true);
  let refocusImage = "";
  function viewer(t,path,v,ext) {
    const bar=document.createElement("div");
    bar.className="actions task-view-tools";
    if (/^(png|jpg|jpeg|gif|webp|svg)$/.test(ext)) {
      const images=$$("#t-view .oi").filter(b=>/\.(png|jpe?g|gif|webp|svg)$/i.test(b.dataset.p));
      const i=images.findIndex(b=>b.dataset.p===path);
      if (i<0 || images.length<2) return;
      const move=step=>{
        const next=images[(i+step+images.length)%images.length];
        refocusImage=t.id+"/"+next.dataset.p;
        next.click();
      };
      if (refocusImage===t.id+"/"+path) { v.focus({preventScroll:true}); refocusImage=""; }
      bar.append(button("←","Предыдущее изображение",()=>move(-1)),(i+1)+" / "+images.length,
        button("→","Следующее изображение",()=>move(1)));
      v.tabIndex=0;
      v.onkeydown=e=>{
        if (["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); move(e.key==="ArrowLeft"?-1:1); }
      };
      v.querySelector("img")?.setAttribute("alt",path);
    } else if (ext==="md") {
      const headings=[...v.querySelectorAll("h1,h2,h3,h4")];
      if (!headings.length) return;
      const toc=document.createElement("select");
      toc.title="Перейти к разделу документа"; toc.setAttribute("aria-label","Оглавление");
      toc.append(new Option("Оглавление",""));
      headings.forEach((h,i)=>toc.append(new Option(h.textContent,String(i))));
      toc.onchange=()=>{ if (toc.value) headings[+toc.value].scrollIntoView({block:"nearest"}); };
      bar.append(toc);
    } else return;
    v.before(bar);
  }
  return {loaded, opened, viewer, voice, reset};
})();
