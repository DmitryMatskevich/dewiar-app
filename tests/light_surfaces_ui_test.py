"""Full production styles with offline placeholders. No macOS permission requests."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from dispatcher_ui_test import UI, BANNER, RATIO

WHITE = 'rgb(255, 255, 255)'


def shot(page, name):
    if folder := os.getenv('AI_HELP_TEST_SHOTS'):
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(folder) / (name + '.png')))


def open_page(page, name):
    page.goto((UI / (name+'.html')).as_uri()+'?port=65534')
    page.evaluate(BANNER)
    page.add_style_tag(content='*{transition:none!important;animation:none!important}')
    page.evaluate("document.fonts.ready")


def check_studio_mark(page):
    # The first frame is rendered before any profile supplies a colour.
    page.wait_for_function("""()=>{
      const c=document.querySelector('#brand');
      return c.width>0 && c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data[3]>200;
    }""")
    page.evaluate("""()=>{
      loadGallery=async()=>{};
      personas=[{id:'coder',name:'Кодер',style:'tactical',color:'#3DF5C8'}];
      active='coder';
      renderPersonas();
    }""")
    for skin, light in [('neusky',True),('brand',False),('snow',True)]:
        page.evaluate("id=>studioSkin(id)",skin)
        for awake in (False,True):
            page.evaluate("on=>{agentCoreOnline=true;agentToggleState(on)}",awake)
            page.wait_for_function("""light=>{
              const c=document.querySelector('#brand'),x=c.getContext('2d');
              if(!c.width || getComputedStyle(c).filter!=='none') return false;
              const pixel=(a,b)=>x.getImageData(c.width*a,c.height*b,1,1).data;
              const spark=pixel(.5,.5),inside=pixel(.72,.48);
              return spark[3]===255 && spark[1]===(light?89:39) &&
                inside[3]===(light?0:255) && pixel(.5,.09)[3]===0;
            }""",arg=light)
            if awake:
                assert page.locator('#bname').evaluate("n=>getComputedStyle(n,'::before').content!=='none'")
            if skin!='snow' and not awake and (folder:=os.getenv('AI_HELP_TEST_SHOTS')):
                Path(folder).mkdir(parents=True,exist_ok=True)
                page.locator('#agent-toggle').screenshot(path=str(Path(folder)/f'launcher-{skin}.png'))


def check_settings(page):
    open_page(page, 'settings')
    check_studio_mark(page)
    page.evaluate("""()=>{
      document.querySelectorAll('main section').forEach(n=>n.classList.toggle('cur',n.id==='p-safety'));
      document.querySelectorAll('nav button[data-p]').forEach(n=>n.classList.toggle('cur',n.dataset.p==='safety'));
      for(const n of document.querySelectorAll('#mac-access,#mac-access-setup,#mac-access-screen-recovery')) n.hidden=false;
      document.querySelector('#mac-access-mic').textContent='Микрофон не разрешён. Выберите «Разрешить микрофон» или откройте настройки macOS.';
      document.querySelector('#mac-access-screen').textContent='Подтвердите доступ к экрану в настройках macOS.';
      document.querySelector('#mac-access-screen-startup').checked=true;
    }""")
    for skin in page.evaluate("DEWIAR_SKINS.filter(s=>s.light).map(s=>s.id)"):
        page.evaluate('id=>studioSkin(id)',skin)
        colors = page.locator('#mac-access,#mac-access .btn.primary,#studio-nav,main').evaluate_all(
            'ns=>ns.map(n=>getComputedStyle(n).backgroundColor)')
        assert len(colors)>=6 and set(colors)=={WHITE},(skin,colors)
        assert page.locator('#mac-access').evaluate("n=>getComputedStyle(n).backgroundImage==='none'")
        ratios = page.evaluate(RATIO,'#mac-access :is(h2,h3,.hint,button)')
        assert len(ratios)>10 and min(r[1] for r in ratios)>=4.5, (skin,ratios)
        if skin=='neusky':
            page.locator('#mac-access').evaluate("n=>n.scrollIntoView()")
            shot(page,'permissions-white')
    page.evaluate("studioSkin('brand')")
    assert page.locator('#mac-access-mic-allow').evaluate('n=>getComputedStyle(n).backgroundColor')=='rgb(116, 226, 206)'


def check_widget(page):
    page.set_viewport_size(dict(width=380,height=500))
    open_page(page,'hud')
    page.evaluate("""()=>{
      window.saved=[];
      core.call=async (cmd,data)=>{
        if(cmd==='settings_save'){saved.push(data.patch);return data.patch;}
        return {};
      };
      applyLook({skin:'neusky'});
      entity.configure({style:'tactical',color:'#3DF5C8'});
      openAsk();
      showCap('Подготовь итоги встречи','Протокол готов. Проверьте сроки и список участников.');
      $('ask-model').textContent='qwen3.6:35b';
      $('ask-model').classList.remove('off');
      $('askin').value='Покажи черновик письма';
      fitAsk();
    }""")
    switch = page.locator('#b-theme')
    expect(switch).to_have_attribute('aria-pressed','false')
    for width in (260,280,320,380,500):
        page.set_viewport_size(dict(width=width,height=500))
        assert page.evaluate("""()=>{
          const [l,m,r]=['corner-l','ask-model','corner-r'].map(k=>$(k).getBoundingClientRect());
          return l.right<=m.left && m.right<=r.left && m.width>50 && r.right<=innerWidth;
        }"""),width
    page.set_viewport_size(dict(width=380,height=500))
    page.wait_for_function("""()=>{
      const c=$('cv'),x=c.getContext('2d');
      return c.width>10 && x.getImageData(c.width/2,c.height/2,1,1).data[3]>230;
    }""")
    # The light mark leaves the background visible around the spark.
    page.wait_for_function("""()=>{
      const c=$('cv'),x=c.getContext('2d');
      const pixels=x.getImageData(0,0,c.width,c.height).data;
      const painted=pixels.filter((v,i)=>i%4===3 && v>150).length;
      const center=x.getImageData(c.width/2,c.height/2,1,1).data;
      return center[0]===23 && center[1]===89 && painted>c.width*c.height*.05 && painted<c.width*c.height*.25;
    }""")
    assert page.locator('#a-att,#a-send').evaluate_all("ns=>ns.map(n=>getComputedStyle(n).backgroundColor)")==[WHITE,WHITE]
    shot(page,'assistant-light')
    switch.click()
    expect(switch).to_have_attribute('aria-pressed','true')
    assert page.evaluate('saved')==[{'ui':{'skin':'brand'}}]
    assert page.locator('#b-theme .sun').is_visible()
    page.wait_for_function("""()=>{
      const c=$('cv'),x=c.getContext('2d');
      const mint=x.getImageData(c.width*.72,c.height*.48,1,1).data;
      return mint[0]===146 && mint[1]===235 && mint[2]===219;
    }""")
    page.mouse.move(1,1)
    shot(page,'assistant-dark')
    switch.press('Enter')
    expect(switch).to_have_attribute('aria-pressed','false')
    assert page.evaluate('saved.at(-1)')=={'ui':{'skin':'neusky'}}
    expect(page.locator('#askin')).to_have_value('Покажи черновик письма')
    page.evaluate("applyLook({skin:'ocean'});applyLook({skin:'snow'})")
    switch.click()
    expect(switch).to_have_attribute('aria-pressed','true')
    assert page.evaluate('saved.at(-1)')=={'ui':{'skin':'ocean'}}
    page.evaluate("()=>{core.call=async()=>{throw Error('offline')}}")
    switch.click()
    page.wait_for_function("!$('b-theme').dataset.busy")
    expect(switch).to_have_attribute('aria-pressed','true')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = getattr(pw,os.getenv('DEWIAR_TEST_BROWSER','chromium')).launch()
        page = browser.new_page(offline=True, viewport=dict(width=1080,height=820))
        page.set_default_timeout(5000)
        page.add_init_script('window.pywebview={api:{}};window.WebSocket=class{static OPEN=1;readyState=3;close(){};send(){}}')
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        check_settings(page)
        for name, selector in [('html-editor','#ai-ask'), ('capture','#wrap'), ('capture','#go')]:
            page.goto((UI / (name+'.html')).as_uri()+'?port=65534&skin=neusky')
            page.evaluate(BANNER)
            expect(page.locator(selector)).to_have_css('background-color',WHITE)
        check_widget(page)
        assert not errors,errors
        browser.close()
    print('OK white permission surfaces, controls, widget theme and assistant icon')
