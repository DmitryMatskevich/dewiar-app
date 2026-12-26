/* Tools operate on the open Studio window. No system clipboard polling. */
window.taskTools = (() => {
  const panel = $("#tasks-work-content"), goal = $("#t-goal"), search = $("#t-search");
  const filter = $("#t-filter"), day = $("#t-date"), back = $("#t-back");
  const visible = el => !!el.getClientRects().length && !document.querySelector("dialog[open]");
  draftLayout.bind(goal,()=>!!S?.ui?.draft_auto_layout);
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
  back.onclick = () => { if (recent[1]) openTask(recent[1]); };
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
    const result=draftLayout.convert(source);
    if (source !== result) replace(result,a,b);
  };
  document.addEventListener("keydown", e=>{
    if (!visible(panel) || e.isComposing || e.defaultPrevented || e.repeat) return;
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && !e.altKey && e.code==="KeyK") {
      e.preventDefault(); expand(true); $("#t-shelf").open=true;
      $("#shelf-query").focus(); $("#shelf-query").select();
    } else if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.code==="KeyK") {
      e.preventDefault(); expand(true); search.focus(); search.select();
    } else if (e.altKey && e.shiftKey && !e.metaKey && !e.ctrlKey) {
      if (e.code==="ArrowLeft" && !back.disabled && !e.target.matches("input,textarea,[contenteditable=true]")) { e.preventDefault(); back.click(); }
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
  async function use(item) {
    if (!item.task) { insert(item.text); return; }
    try {
      const t=await core.call("task_get",{id:item.task});
      if (!t?.outputs?.some(entry=>entry.path===item.path)) return toast("Результат недоступен. Возможно, файл удалён.");
      tOutSel=item.path;
      await openTask(item.task);
      if (tCur===item.task && tTab!=="results") {
        tTab="results"; await openTask(item.task);
      }
      $("#o-view")?.scrollIntoView({block:"nearest"});
    } catch (e) {toast(e.message);}
  }
  const shelf=createTaskShelf({notify:message=>toast(message),use,copy:text=>chatCopyText(text)});
  async function receive(id) {
    for (let i=0; i<50 && (!core.connected || !S?.ui); ++i) await new Promise(resolve=>setTimeout(resolve,100));
    if (!core.connected) return toast("Нет связи с ядром. Повторите вставку.");
    const item=await shelf.find(id);
    if (!item) return toast("Фрагмент недоступен.");
    $("#tasks-work-tab").click();
    await use(item);
  }
  $("#t-float").onclick=async()=>{
    if (!api()?.open_task_shelf) return toast("Плавающее окно доступно в приложении Mac.");
    try {await api().open_task_shelf();} catch(e) {toast(e.message);}
  };
  function copied(text) {
    if (S?.ui?.task_copy_history && text?.trim()) shelf.store(text,{},true);
  }
  document.addEventListener("copy",()=>{
    if (!S?.ui?.task_copy_history || !visible(panel)) return;
    if (document.activeElement===goal) return copied(goal.value.slice(goal.selectionStart,goal.selectionEnd));
    const s=window.getSelection();
    if (s && !s.isCollapsed && $("#t-view").contains(s.anchorNode) && $("#t-view").contains(s.focusNode)) copied(s.toString());
  });
  const pop=document.createElement("div");
  pop.id="t-selection"; pop.hidden=true; pop.className="actions";
  let selected="";
  pop.onpointerdown=e=>e.preventDefault();
  pop.append(button("На полку","Сохранить выделение в недавних фрагментах",()=>{shelf.store(selected);pop.hidden=true;}),
    button("В задачу","Вставить выделение в описание новой задачи без запуска",()=>{insert(selected);pop.hidden=true;}),
    button("Без лишних пробелов","Убрать лишние пробелы и пустые строки и вставить в описание задачи",()=>{
      insert(selected.trim().replace(/[ \t\u00a0]+/g," ").replace(/ *\n */g,"\n").replace(/\n{3,}/g,"\n\n"));pop.hidden=true;
    }),
    button("Поиск","Найти задачи по выделенной фразе",()=>{
      const text=selected.trim().replace(/\s+/g," ");
      expand(true); search.value=text; apply(); search.focus(); pop.hidden=true;
    }),
    button("Копировать","Скопировать выделенный текст без форматирования",async()=>{
      const text=selected;pop.hidden=true;
      try {await chatCopyText(text); copied(text); toast("Скопировано");} catch(e) {toast(e.message);}
    }));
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
  const zoomByTask = new Map();
  function viewer(t,path,v,ext) {
    const bar=document.createElement("div");
    bar.className="actions task-view-tools";
    if (/^(png|jpg|jpeg|gif|webp|svg)$/.test(ext)) {
      const images=$$("#t-view .oi").filter(b=>/\.(png|jpe?g|gif|webp|svg)$/i.test(b.dataset.p));
      const i=images.findIndex(b=>b.dataset.p===path);
      if (i<0) return;
      const move=step=>{
        const next=images[(i+step+images.length)%images.length];
        refocusImage=t.id+"/"+next.dataset.p;
        next.click();
      };
      v.tabIndex=0;
      if (refocusImage===t.id+"/"+path) { v.focus({preventScroll:true}); refocusImage=""; }
      if (images.length>1) bar.append(button("←","Предыдущее изображение",()=>move(-1)),(i+1)+" / "+images.length,
        button("→","Следующее изображение",()=>move(1)));
      const img=v.querySelector("img");
      if (img) {
        v.classList.add("image-scroll");
        const label=document.createElement("span");
        const state=zoomByTask.get(t.id)||{zoom:100,x:0,y:0};
        zoomByTask.set(t.id,state);
        const restore=()=>{
          v.scrollLeft=state.x*Math.max(0,v.scrollWidth-v.clientWidth);
          v.scrollTop=state.y*Math.max(0,v.scrollHeight-v.clientHeight);
        };
        const zoom=value=>{
          state.zoom=Math.max(50,Math.min(400,value));
          img.style.width=state.zoom+"%";
          label.textContent=state.zoom+"%";
          requestAnimationFrame(restore);
        };
        v.onscroll=()=>{
          if (!img.complete || !v.isConnected) return;
          state.x=v.scrollLeft/Math.max(1,v.scrollWidth-v.clientWidth);
          state.y=v.scrollTop/Math.max(1,v.scrollHeight-v.clientHeight);
        };
        img.addEventListener("load",restore,{once:true});
        bar.append(button("−","Уменьшить изображение",()=>zoom(state.zoom-25)),label,
          button("+","Увеличить изображение",()=>zoom(state.zoom+25)),
          button("По ширине","Вернуть исходный масштаб и начало изображения",()=>{state.x=state.y=0;zoom(100);}));
        zoom(state.zoom);
      }
      v.onkeydown=e=>{
        if (images.length>1 && ["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); move(e.key==="ArrowLeft"?-1:1); }
      };
      v.querySelector("img")?.setAttribute("alt",path);
    } else if (ext==="md") {
      const headings=[...v.querySelectorAll("h1,h2,h3,h4")];
      const find=document.createElement("input");
      find.type="search";find.placeholder="Найти в документе";find.title="Введите текст и нажимайте Enter для перехода к следующему совпадению";
      find.setAttribute("aria-label",find.placeholder);
      const count=document.createElement("span");count.setAttribute("role","status");
      const content=v.querySelector(".md");
      let nodes=[],position=0;
      function jump(step) {
        if(!nodes.length) return;
        nodes[position].classList.remove("current");
        position=(position+step+nodes.length)%nodes.length;
        nodes[position].classList.add("current");
        nodes[position].scrollIntoView({block:"nearest"});
        count.textContent=(position+1)+" / "+nodes.length;
      }
      find.oninput=()=>{
        nodes.forEach(n=>n.replaceWith(document.createTextNode(n.textContent)));
        nodes=[];position=0;count.textContent="";
        const term=find.value.trim();
        if (!term || !content) return;
        content.normalize();
        const walker=document.createTreeWalker(content,NodeFilter.SHOW_TEXT),chunks=[];
        while(walker.nextNode())chunks.push(walker.currentNode);
        const rx=new RegExp(term.replace(/[.*+?^\u0024{}()|[\]\\]/g,"\\$&"),"giu");
        for (const n of chunks) {
          const frag=document.createDocumentFragment();let i=0;
          for (const m of n.data.matchAll(rx)) {
            const mark=document.createElement("mark");mark.textContent=m[0];nodes.push(mark);
            frag.append(n.data.slice(i,m.index),mark);i=m.index+m[0].length;
            if(nodes.length>=500)break;
          }
          if(i) {frag.append(n.data.slice(i));n.replaceWith(frag);}
          if(nodes.length>=500)break;
        }
        if(nodes.length)jump(0);else count.textContent="Не найдено";
      };
      find.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();jump(e.shiftKey?-1:1);}};
      bar.append(find,count);
      if (!headings.length) {v.before(bar);return;}
      const toc=document.createElement("select");
      toc.title="Перейти к разделу документа"; toc.setAttribute("aria-label","Оглавление");
      toc.append(new Option("Оглавление",""));
      headings.forEach((h,i)=>toc.append(new Option(h.textContent,String(i))));
      toc.onchange=()=>{ if (toc.value) headings[+toc.value].scrollIntoView({block:"nearest"}); };
      bar.append(toc);
    } else return;
    v.before(bar);
  }
  return {loaded, opened, viewer, voice, reset, receive, copied, saveFile:(task,path)=>shelf.store("",{task,path})};
})();
