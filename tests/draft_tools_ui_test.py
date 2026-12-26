"""Real Studio and HUD over mock localhost HTTP in Chromium/WebKit, no live bridge or microphone."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

UI = Path(os.environ.get("AI_HELP_TEST_UI", Path(__file__).resolve().parents[1]/"ui"))
MOCK = """
window.calls=[];window.closedAlerts=0;
window.api=()=>({close_meeting_alert(id,action){closedAlerts++;window.action=[id,action]},shelf_to_task(id){window.used=id}});
window.core={connected:true,handlers:{},on(k,f){(this.handlers[k]??=[]).push(f);return this},
emit(k,data){for(const f of this.handlers[k]||[]) f(data)},
async call(k,a={}){
 calls.push([k,a]);
 if(k==='task_shelf'){
   const data=window.shelfData??={version:0,recent:[],pins:[]};
   if(a.action==='add')data.recent.unshift({id:String(data.version),...a});
   if(a.action==='clear')data.recent=[];
   if(a.action==='pin'){data.pins.push(data.recent.find(x=>x.id===a.id)); data.recent=data.recent.filter(x=>x.id!==a.id);}
   if(a.action==='remove')for(const key of ['recent','pins'])data[key]=data[key].filter(x=>x.id!==a.id);
   data.version++;return data;
 }
 if(k==='draft_start'){
   window.sid=(window.sid||0)+1;
   window.owner=a.owner;
   if(window.delay) await new Promise(resolve=>window.releaseStart=resolve);
   return {session:sid};
 }
 if(k==='draft_finish'||k==='draft_cancel'){
   if(k==='draft_finish')core.emit('draft_dictation',{...a,state:'partial',text:'Текст, Лира'});
   core.emit('draft_dictation',{...a,state:k==='draft_finish'?'done':'cancelled',submit:false});
   return {ok:true};
 }
 if(k==='tasks_list')return items;
 if(k==='task_get')return items.find(item=>item.id===a.id);
 if(k==='task_preview_result')return {mime:'image/png',data:'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='};
 if(k==='ws_read')return {text:a.path.endsWith('.html')?'<img src="https://blocked.invalid/tracker"><script>parent.evil=1</script><h1>HTML</h1>':'# Начало\\n## Итог'};
 return {};
},async sendLater(k,a){calls.push([k,a])}};
window.drafts=()=>calls.filter(c=>c[0].startsWith('draft_')).map(c=>c[0]);
"""
with sync_playwright() as pw:
    browser = getattr(pw,os.environ.get("DEWIAR_TEST_BROWSER","chromium")).launch()
    page = browser.new_page(viewport={"width":1000,"height":830})
    page.set_default_timeout(4500)
    errors, external = [], []
    page.on("pageerror",lambda e: errors.append(str(e)))
    origin = "http://127.0.0.1:49197/"
    def route(r):
        if not r.request.url.startswith(origin):
            external.append(r.request.url)
            return r.abort()
        rel = r.request.url[len(origin):].split("?")[0]
        if rel=="assets/ai_help.js":
            return r.fulfill(body=MOCK,content_type="text/javascript")
        p = (UI/rel).resolve()
        if UI.resolve() in p.parents and p.is_file():
            return r.fulfill(path=p)
        return r.abort()
    page.route("**/*",route)
    page.goto(origin+"hud.html")
    page.evaluate("""() => {
      personas=[{id:'lira',name:'Лира',color:'#5588ff',style:'aura'}];
      applyPersona('lira'); openAsk(); setState('idle'); audioMode='voice';
    }""")
    field=page.locator("#askin")
    field.fill("Один два")
    field.evaluate("e=>e.setSelectionRange(5,8)")
    keys=page.keyboard
    keys.down("Control"); keys.down("Shift"); keys.down("Space"); keys.down("Space")
    page.wait_for_function("window.sid===1")
    keys.up("Control");keys.up("Shift");keys.up("Space")
    assert field.input_value()=="Один Текст, Лира",field.input_value()
    assert page.evaluate("drafts()")==["draft_start","draft_finish"]
    keys.press("Control+Shift+d")
    page.evaluate("core.emit('draft_dictation',{owner,session:sid,state:'partial',text:'Отмена'})")
    keys.press("Escape")
    assert page.evaluate("drafts().at(-1)")== "draft_cancel"
    assert field.input_value()=="Один Текст, Лира"
    mic=page.locator("#a-mic")
    for button in ("left","middle"):
        before=page.evaluate("drafts().length")
        mic.hover()
        page.mouse.down(button=button)
        page.wait_for_timeout(390)
        page.mouse.up(button=button)
        assert page.evaluate("drafts().length")==before+2, page.evaluate("drafts()")
    page.evaluate("""() => {
      window.swipe=(x,y)=>document.querySelector('#a-mic').dispatchEvent(new WheelEvent('wheel',{deltaX:x,deltaY:y,cancelable:true}));
      swipe(85,1); window.draftSwipe=true; swipe(3,120);
    }""")
    assert page.evaluate("drafts().at(-1)")=="draft_finish"
    page.evaluate("swipe(70,0); swipe(140,0)")
    assert page.evaluate("drafts().at(-1)")=="draft_start"
    page.wait_for_timeout(460)
    page.evaluate("swipe(-90,0)")
    assert page.evaluate("drafts().at(-1)")=="draft_finish"
    field.fill("Пример ()")
    field.evaluate("e=>e.setSelectionRange(8,8)")
    keys.press("Control+Shift+d")
    keys.press("Control+Shift+d")
    assert field.input_value()=="Пример (Текст, Лира)",field.input_value()
    field.fill("Мой текст")
    keys.press("Control+Shift+d")
    page.evaluate("core.emit('draft_dictation',{owner,session:sid,state:'partial',text:'часть фразы'});core.emit('offline',{})")
    assert field.input_value()=="Мой текст"
    keys.press("Control+Shift+y")
    assert field.input_value()=="Мой текст часть фразы"
    page.locator(".draft-recovery button").last.click()
    keys.press("Control+Shift+y")
    assert field.input_value()=="Мой текст часть фразы"
    page.evaluate("window.draftOptions={draft_auto_layout:true,draft_gesture:'direction',draft_threshold:'soft',draft_middle:'toggle'}")
    field.fill("")
    field.press_sequentially("ghbdtn ")
    assert field.input_value()=="привет ",field.input_value()
    keys.press("Backspace")
    assert field.input_value()=="ghbdtn "
    mic.click(button="middle")
    assert page.evaluate("drafts().at(-1)")=="draft_start"
    mic.click(button="middle")
    assert page.evaluate("drafts().at(-1)")=="draft_finish"
    page.wait_for_timeout(450)
    page.evaluate("swipe(34,0)")
    assert page.evaluate("drafts().at(-1)")=="draft_start"
    page.wait_for_timeout(450)
    page.evaluate("swipe(-34,0)")
    assert page.evaluate("drafts().at(-1)")=="draft_finish"
    page.wait_for_timeout(450)
    field.fill("")
    page.evaluate("draftOptions.draft_gesture='repeat'; swipe(35,0)")
    assert field.input_value()=="Текст, Лира"
    print("OK brackets, offline recovery, forget, spelling undo, middle toggle and gesture actions")
    page.evaluate("window.delay=true")
    keys.press("Control+Shift+Space")
    page.wait_for_function("typeof window.releaseStart==='function'")
    page.evaluate("releaseStart()")
    page.wait_for_function("drafts().at(-1)==='draft_finish'")
    assert not page.evaluate("calls.some(c=>['dictation_start','say','hold_start'].includes(c[0]))")
    mic.click()
    assert page.evaluate("calls.some(c=>c[0]==='dictation_start')")
    assert not errors,errors
    print("OK hold with repeats, cancel, delayed start, left/middle mouse, trackpad threshold, ordinary click")
    page.goto(origin+"settings.html")
    page.evaluate("""() => {
      S={ui:{},llm:{profiles:{}},tasks:{}};
      window.items=['Альфа','Бета'].map((title,i)=>({title,id:'aa00000'+i,created:'2026-04-0'+(i+1)+'T12:00:00',
        status:i?'done':'running',status_ru:i?'Готово':'В работе',steps:1,dir:'/tmp/Задачи/test',
        plan:'Текст плана',outputs:['a.png','b.png','a.md','preview.html'].map(p=>({path:'outputs/'+p}))}));
      document.querySelectorAll('main section').forEach(e=>e.classList.toggle('cur',e.id==='p-tasks'));
      loadTasks();
    }""")
    page.wait_for_selector("#t-copy")
    keys.press("Control+k")
    assert page.evaluate("document.activeElement.id")== "t-search"
    page.fill("#t-search","БЕТ")
    assert page.locator("#t-list .titem:visible").count()==1
    keys.press("Enter")
    page.wait_for_function("tCur==='aa000001' && !document.querySelector('#t-back').disabled")
    page.click("#t-back")
    page.wait_for_function("tCur==='aa000000'")
    assert page.input_value("#t-search")=="БЕТ"
    page.select_option("#t-filter","done")
    assert page.locator("#t-list .titem:visible").count()==1
    page.fill("#t-date","2026-04-01")
    assert page.locator("#t-list .titem:visible").count()==0
    page.click("#t-reset")
    page.click("#t-new")
    goal=page.locator("#t-goal")
    goal.fill("Ghbdtn")
    page.click("#t-layout")
    assert goal.input_value()=="Привет"
    page.click("#t-undo")
    assert goal.input_value()=="Ghbdtn"
    goal.fill("")
    page.click("#t-dictate")
    page.click("#t-go")
    assert not page.evaluate("calls.some(c=>c[0]==='task_create')")
    page.click("#t-dictate")
    assert goal.input_value()=="Текст, Лира"
    keys.press("Control+Shift+k")
    assert page.evaluate("document.activeElement.id")== "shelf-query"
    page.fill("#t-scratch","<b>Заметка</b>")
    page.click("#t-store")
    assert not page.locator("#t-snippets b").count()
    page.click("#t-snippets button:first-of-type")
    assert "Заметка" in goal.input_value()
    page.evaluate("""() => {
      document.activeElement.blur();
      const r=document.createRange(); r.selectNodeContents(document.querySelector('#t-content'));
      const s=window.getSelection(); s.removeAllRanges(); s.addRange(r);
    }""")
    page.click("#t-selection button:first-child")
    assert page.locator("#t-snippets .actions").count()==2
    keys.press("Control+Shift+k")
    keys.press("ArrowDown")
    assert "Заметка" in page.locator("#t-snippets .shelf-choice").evaluate("b=>b.parentNode.textContent")
    page.fill("#shelf-query","Заметка")
    assert page.locator("#t-snippets .actions").count()==1
    page.get_by_role("button",name="Закрепить",exact=True).click()
    page.click("#t-clear-shelf")
    assert page.locator("#t-snippets .actions").count()==1
    page.fill("#shelf-query","")
    goal.fill("Пример")
    goal.evaluate("e=>{e.select();document.dispatchEvent(new Event('copy'))}")
    assert page.locator("#t-snippets .actions").count()==1
    goal.evaluate("e=>{S.ui.task_copy_history=true;e.select();document.dispatchEvent(new Event('copy'))}")
    assert page.locator("#t-snippets .actions").count()==2
    page.click("#t-clear-shelf")
    page.fill("#shelf-query","заметка")
    keys.press("Enter")
    assert "Заметка" in goal.input_value()
    page.fill("#shelf-query","")
    page.click("#t-shelf summary")
    page.click('#t-view [data-tab="results"]')
    page.click('.oi[data-p="outputs/a.png"]')
    page.wait_for_selector("#o-view img")
    page.locator(".task-view-tools").get_by_text("+",exact=True).click()
    assert page.locator("#o-view img").evaluate("img=>img.style.width")=="125%"
    page.locator(".task-view-tools").get_by_text("→",exact=True).click()
    page.wait_for_function("tOutSel==='outputs/b.png'")
    page.wait_for_selector("#o-view img")
    assert page.locator("#o-view img").evaluate("img=>img.style.width")=="125%"
    page.click("#o-shelf")
    assert page.evaluate("shelfData.recent[0].path")=="outputs/b.png"
    page.click('.oi[data-p="outputs/a.md"]')
    assert page.locator(".task-view-tools select option").count()==3
    find=page.locator(".task-view-tools input")
    find.fill(".*")
    assert not page.locator("#o-view mark").count()
    find.fill("итог")
    assert page.locator("#o-view mark.current").inner_text()=="Итог"
    page.evaluate("taskTools.receive(shelfData.recent[0].id)")
    page.wait_for_selector("#o-view img")
    assert page.evaluate("tOutSel")=="outputs/b.png"
    page.click('.oi[data-p="outputs/preview.html"]')
    page.wait_for_selector("#o-view iframe")
    assert page.locator("#o-view iframe").get_attribute("sandbox")==""
    assert not page.evaluate("window.evil") and not any("blocked.invalid" in u for u in external)
    for width in [720,1200]:
        page.set_viewport_size({"width":width,"height":760})
        for light in [True,False]:
            page.evaluate("light=>document.documentElement.classList.toggle('st-light',light)",light)
            assert page.evaluate("()=>[...document.querySelectorAll('.task-tools,#t-form .actions')].every(e=>e.scrollWidth<=e.clientWidth+3)")
    assert not errors,errors
    print("OK search, recent, filters, layout undo, task draft, snippets, selection, images, Markdown, HTML, themes")
    page.goto(origin+"alarm.html?calendar=1&title=%3Cb%3ETEST%3C/b%3E&start=2026-01-02T09:30:00&place=room")
    assert page.inner_text("#text")=="<b>TEST</b>" and page.inner_text("#time")=="09:30"
    assert not page.locator("#snooze").is_visible()
    for tone in ("light","dark"):
        ratios=page.evaluate("""tone=>{
          document.documentElement.dataset.tone=tone;
          function luminance(rgb) {
            const c=rgb.match(/[0-9.]+/g).slice(0,3).map(Number).map(x=>x/255).map(x=>x<=0.04045?x/12.92:((x+0.055)/1.055)**2.4);
            return 0.2126*c[0]+0.7152*c[1]+0.0722*c[2];
          }
          const bg=luminance(getComputedStyle(document.querySelector('#wrap')).backgroundColor);
          return ['#text','#kind','#sub','#time','#hint'].map(id=>{
            const fg=luminance(getComputedStyle(document.querySelector(id)).color);
            return (Math.max(fg,bg)+0.05)/(Math.min(fg,bg)+0.05);
          });
        }""",tone)
        assert min(ratios)>=4.5,(tone,ratios)
    keys.press("Escape")
    assert page.evaluate("closedAlerts") == 1
    assert not page.evaluate("calls.some(c=>c[0].startsWith('alarm_'))")
    assert not errors,errors
    print("OK meeting overlay and independent dismissal")
    for label,action in (("Войти · meet.google.com","join"),("Через 1 мин","1"),("Через 5 мин","5")):
        page.goto(origin+"alarm.html?calendar=1&service=meet.google.com&alert_id=abc")
        page.get_by_text(label,exact=True).click()
        assert page.evaluate("window.action")==["abc",action]
    page.goto(origin+"shelf.html")
    page.set_viewport_size({"width":360,"height":550})
    page.fill("#t-scratch","Тест "*80)
    keys.press("Control+Enter")
    page.locator("#t-snippets button").first.click()
    assert page.evaluate("window.used===shelfData.recent[0].id")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors,errors
    print("OK alert actions, standalone Mac shelf and task transfer")
    browser.close()
