"""Offline contrast and layout regression tests with synthetic task data."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from contrast_lib import COLLECT, audit

UI = Path(os.getenv("AI_HELP_TEST_UI", Path(__file__).resolve().parents[1] / "ui"))
SHOTS = os.getenv("AI_HELP_TEST_SHOTS")
BANNER = """() => {
  document.title='ТЕСТ — отдельные данные';
  const tag = document.createElement('span');
  tag.textContent=document.title;
  tag.style.cssText='position:fixed;bottom:0;left:0;z-index:50000;font:700 11px system-ui;color:#fff;background:#233146;padding:4px;pointer-events:none';
  document.body.append(tag);
}"""
# Resolve solid backgrounds including transparent ancestors. Report only control ids and ratios.
RATIO = """selector=>{
 const rgb=c=>c.match(/[.0-9]+/g).map(Number);
 const lum=c=>c.slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
   .reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],.05);
 const mix=(fg,bg)=>fg.slice(0,3).map((v,i)=>v*(fg[3]??1)+bg[i]*(1-(fg[3]??1)));
 const result=[];
 for(const n of document.querySelectorAll(selector)){
   if(!n.getClientRects().length)continue;
   const layers=[];
   for(let p=n;p;p=p.parentElement)layers.unshift(rgb(getComputedStyle(p).backgroundColor));
   const bg=layers.reduce((a,b)=>mix(b,a),[255,255,255]);
   const fg=mix(rgb(getComputedStyle(n).color),bg),a=lum(fg),b=lum(bg);
   result.push([n.id||n.className||n.tagName,Math.max(a,b)/Math.min(a,b)]);
 }
 return result;
}"""
TASK = """async()=>{
 S={ui:{},llm:{profiles:{}},tasks:{}};
 const fixture={id:'a1234567',title:'Итоги встречи',dir:'/tmp/fixture',status:'waiting',status_ru:'Ждёт ответа',
 created:'2026-05-14T10:42:00',steps:3,progress:[3,4],activity:'Письмо готово к проверке',
 question:'Отправить Анне протокол встречи?',plan:'- [x] Расшифровать запись\\n- [x] Подготовить протокол\\n- [x] Проверить сроки\\n- [ ] Отправить письмо',
 notebook:'- Срок запуска 15 мая',journal:'Протокол составлен',outputs:[{path:'Протокол.pdf'}]};
 const list=[fixture,{...fixture,id:'b1234567',title:'Сверка каталога',status:'running',status_ru:'В работе',progress:[6,12]},
   {...fixture,id:'c1234567',title:'Обзор рынка',status:'done',status_ru:'Готово',progress:[4,4]}];
 core.call=async (cmd,data)=>cmd==='tasks_list'?list:cmd==='task_get'?structuredClone(list.find(x=>x.id===data.id)):{};
 document.querySelectorAll('main section').forEach(s=>s.classList.toggle('cur',s.id==='p-tasks'));
 document.querySelectorAll('nav button[data-p]').forEach(s=>{
   s.classList.toggle('cur',s.dataset.p==='tasks');
   if(s.dataset.p==='tasks')s.setAttribute('aria-current','page');else s.removeAttribute('aria-current');
 });
 await loadTasks();
}"""


def check_surfaces(page, selector, skin):
    colors = page.locator(selector).evaluate_all("""nodes => nodes.map(n => getComputedStyle(n).backgroundColor)""")
    assert len(colors) == len(selector.split(',')), (skin,selector,colors)
    if skin == 'brand':
        assert 'rgb(255, 255, 255)' not in colors, (skin,selector,colors)
    else:
        assert set(colors) == {'rgb(255, 255, 255)'}, (skin,selector,colors)


def run():
    with sync_playwright() as pw:
        browser = getattr(pw, os.getenv('DEWIAR_TEST_BROWSER', 'chromium')).launch()
        page = browser.new_page(offline=True)
        page.add_init_script('''window.pywebview={api:{}};window.WebSocket=class{static OPEN=1;readyState=3;close(){};send(){}}''')
        page.set_default_timeout(5000)
        samples = []
        for screen in ['settings', 'hud']:
            page.goto((UI / (screen + '.html')).as_uri()+'?port=65534')
            page.evaluate(BANNER)
            page.add_style_tag(content='*{transition:none!important;animation:none!important}')
            if screen == 'settings':
                page.evaluate(TASK)
                page.wait_for_selector('#t-ansgo')
                assert page.locator('#t-content').count() == 1
                assert page.locator('#t-list .cur').count() == 1
                selector = '#t-view .question,#t-new,#t-ans,#t-ansgo,#t-view .badge,#t-list .badge,#t-view .tabs button,#t-view .pi span,#p-tasks>.actions button,#t-view .tline em,#t-view .task-steps h3,#t-list .titem>b'
            else:
                page.evaluate("openAsk();showCap('Проверь письмо','Готов черновик ответа.')")
                selector = '#askin,#a-send,#bot,#you,#ask-model,#bar .btn'
            for skin in page.evaluate('DEWIAR_SKINS.map(s=>s.id)'):
                page.evaluate("id=>studioSkin(id)" if screen=='settings' else "id=>applyLook({skin:id})", skin)
                page.evaluate("document.fonts.ready")
                if skin in ('brand','neusky','snow'):
                    surfaces = '#studio-workspace main,#studio-nav,#t-list,#t-view,#t-view .tq' if screen=='settings' else '#card,#bar,#askbox'
                    check_surfaces(page, surfaces, skin)
                results = page.evaluate(RATIO, selector)
                if screen=='hud':
                    draft = page.locator('#askin')
                    draft.fill('Проверить текст')
                    for trigger,menu,items in [('#a-att','#att-menu','button,h4'),('#a-text-menu','#a-text-menu-popup','button,small')]:
                        page.locator(trigger).click()
                        popup = page.evaluate(RATIO, f'{menu} :is({items})')
                        assert len(popup)>=3, (menu,skin,popup)
                        results.extend(popup)
                        page.locator(trigger).click()
                    draft.fill('')
                assert results, screen
                samples.extend(results)
                bad = [(name,round(value,2)) for name,value in results if value<4.5]
                assert not bad,(screen,skin,bad)
                if skin not in ('brand','neusky'):
                    continue
                sizes = [(1280,720),(900,650),(760,650)] if screen=='settings' else [(420,740),(320,620)]
                for w,h in sizes:
                    page.set_viewport_size({'width':w,'height':h})
                    page.wait_for_timeout(120)
                    if screen=='settings':
                        assert page.locator('#t-list').evaluate("""list => {
                          const box = list.getBoundingClientRect();
                          const items = [...list.querySelectorAll('.titem')];
                          return items.length===3 && items.every(el => {
                            const card = el.getBoundingClientRect();
                            return card.left>=box.left && card.right<=box.right+1 &&
                              card.bottom<=box.bottom+1 && el.scrollWidth<=el.clientWidth+1;
                          });
                        }"""), (skin,w,'task cards clipped')
                        rect=page.locator('#t-ansgo').bounding_box()
                        assert rect and rect['x']+rect['width']<=w and rect['y']+rect['height']<=h,(skin,w,rect)
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    if SHOTS:
                        page.screenshot(path=str(Path(SHOTS)/f'{screen}-{skin}-{w}.png'))
            if screen=='settings':
                page.locator('[data-tab=journal]').click()
                page.wait_for_function("document.querySelector('#t-content').textContent.includes('Протокол составлен')")
                assert page.locator('#t-content').count()==1
                page.locator('[data-tab=plan]').click()
                page.wait_for_selector('.task-steps')
                # Compare the painted background with visible text. Closed mail
                # sections should expose their summaries, then their controls on open.
                page.set_viewport_size({'width':1280,'height':1000})
                page.evaluate("""() => {
                  for (const [id,label] of [['s-who','Лира'],['plg-cats','Все']]) {
                    const el=document.createElement('button');
                    el.className='chip on'; el.textContent=label;
                    document.getElementById(id).replaceChildren(el);
                  }
                }""")
                for skin in ('neusky','snow','brand'):
                    page.evaluate('id=>studioSkin(id)',skin)
                    for key in ('#ml-save','#ml-ir-add','#cl-me em','#s-who .on','#plg-cats .on'):
                        item=page.locator(key)
                        item.evaluate("""e=>document.querySelectorAll('main section').forEach(
                            s=>s.classList.toggle('cur',s.contains(e)))""")
                        if key.startswith('#ml-'):
                            item.evaluate("e=>e.closest('details').open=false")
                            assert not page.evaluate(COLLECT,[key])
                            item.evaluate("e=>e.closest('details').open=true")
                        item.evaluate("""async e=>{
                            await document.fonts.ready;
                            e.scrollIntoView({block:'center',behavior:'instant'});
                            await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                        }""")
                        item.scroll_into_view_if_needed()
                        # Allow the WebKit compositor to finish scrolling after opening details.
                        if browser.browser_type.name == 'webkit':
                            page.screenshot()  # Flush pending paints before hiding text for the sample.
                        assert page.evaluate(COLLECT,[key]), (skin,key,'label invisible')
                        failures=audit(page,key,4.5,50)
                        assert not failures,(skin,key,failures)
                print('PASS: 15 screenshot checks for mail, personal card and active filters')
        # Serve local modules from memory. No live bridge, credentials, or network.
        def asset(route):
            name=route.request.url.split('?')[0].removeprefix('http://127.0.0.1:48909/')
            file=(UI / name).resolve()
            if name=='assets/ai_help.js':
                route.fulfill(content_type='application/javascript', body="""window.api=()=>null;
                window.core={connected:true,snapshot:{},on(){},async call(cmd){
                  if(cmd==='canvas_open')return {id:'test',title:'Пример схемы',sources:[],elements:[],files:{},appState:{},libraryItems:[]};
                  if(cmd==='canvas_list')return [];
                  if(cmd==='canvas_chat_state')return {objects:[],messages:[]};
                  if(cmd==='canvas_save')return {revision:1};
                  return null;
                }}""")
            elif UI.resolve() in file.parents and file.is_file():
                route.fulfill(path=file)
            else:
                route.abort()
        page.route('**/*',asset)
        for skin in ('brand','neusky'):
            for w,h in [(1280,800),(640,760)]:
                page.set_viewport_size({'width':w,'height':h})
                page.goto(f'http://127.0.0.1:48909/canvas.html?id=test&skin={skin}')
                page.evaluate(BANNER)
                page.wait_for_function('!!window.canvasEditor')
                page.evaluate("""async()=>{await canvasEditor.insertMermaid('flowchart LR; A[Запись] --> B{Проверка}; B -- Да --> C[Отправка]');}""")
                page.wait_for_timeout(120)
                assert page.locator('#canvas-assistant').is_visible()==(w>980)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert page.evaluate("document.documentElement.dataset.tone")==('dark' if skin=='brand' else 'light')
                check_surfaces(page, 'body > header,body > footer', skin)
                checks=page.evaluate(RATIO,'#drawing-tools button,#drawing-options button,#drawing-zoom button,header button,nav button,#canvas-assistant button,footer button,#status')
                assert len(checks)>25
                assert not [key for key,v in checks if v<4.5], (skin,w,[(key,round(v,1)) for key,v in checks if v<4.5])
                samples.extend(checks)
                if SHOTS:
                    page.screenshot(path=str(Path(SHOTS)/f'canvas-{skin}-{w}.png'))
        browser.close()
        print('ALL OK', len(samples),'contrast checks, minimum',round(min(v for _,v in samples),2))


if __name__ == '__main__':
    run()
