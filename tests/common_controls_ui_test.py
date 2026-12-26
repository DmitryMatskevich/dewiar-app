"""Offline regression checks for shared actions, links, stage labels and task tab focus."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from dispatcher_ui_test import BANNER, RATIO, TASK, UI

GALLERY = """() => {
 const node=document.createElement('div');
 node.id='sample-controls';
 node.style.cssText='position:fixed;top:24px;left:24px;width:760px;min-height:290px;background:var(--ui-panel);color:var(--ui-text);padding:28px;z-index:50005;display:grid;gap:20px;font:15px system-ui';
 node.innerHTML=`
 <div style="display:flex;justify-content:space-between;align-items:center">
   <strong style="font-size:22px">Задачи</strong><small>ai_help · ТЕСТ — отдельные данные</small>
 </div>
 <div role="tablist" style="display:flex;gap:8px">
   <button class="btn on" role="tab" aria-selected="true">План</button>
   <button class="btn" role="tab" aria-selected="false">Журнал</button>
   <button class="btn" role="tab" aria-selected="false">Результаты</button>
 </div>
 <div style="display:flex;gap:10px">
   <button class="btn">Просмотр</button><button class="btn">Редактировать</button>
   <button class="btn">Создать</button><button class="btn">Удалить</button>
 </div>
 <div style="display:flex;gap:10px">
   <i class="badge done">Готово</i><i class="badge running">В работе</i>
   <i class="badge waiting">Нужен ответ</i><i class="dws warn">Предупреждение</i>
   <i class="badge failed">Ошибка</i>
 </div>
 <div><a href="https://example.org/private?test=hidden">Протокол встречи.pdf</a></div>`;
 document.body.append(node);
}"""


def run():
    with sync_playwright() as pw:
        browser = getattr(pw, os.getenv('DEWIAR_TEST_BROWSER', 'chromium')).launch()
        page = browser.new_page(offline=True, viewport={'width': 960, 'height': 820})
        page.set_default_timeout(5000)
        page.add_init_script('window.pywebview={api:{}};window.WebSocket=class{static OPEN=1;readyState=3;close(){};send(){}}')
        page.goto((UI / 'settings.html').as_uri()+'?port=65534')
        page.evaluate(BANNER)
        page.add_style_tag(content='*{transition:none!important;animation:none!important}')
        page.evaluate(TASK)
        page.wait_for_selector('#t-ansgo')
        assert page.locator('#t-view .pi[data-ui-state=success][title]').count() == 3
        assert page.locator('#t-view .pi[data-ui-state=attention][title]').count() == 1
        tabs = page.locator('#t-view .tabs [role=tab]')
        tabs.first.focus()
        for key, index in [('ArrowRight', 1), ('End', -1), ('Home', 0), ('ArrowLeft', -1)]:
            page.keyboard.press(key)
            page.wait_for_selector('#t-view [role=tab][aria-selected=true]:focus')
            active = tabs.nth(index)
            assert active.evaluate("n=>n===document.activeElement && n.tabIndex===0 && n.title.length>20")
            assert page.locator('#t-content').get_attribute('aria-labelledby') == active.get_attribute('id')
        page.evaluate(GALLERY)
        sample = page.locator('#sample-controls')
        buttons = sample.locator('[data-ui-kind]')
        assert buttons.evaluate_all('ns=>ns.map(n=>n.dataset.uiKind)') == ['view','edit','create','delete']
        # Studio batches descriptions for newly added controls on the next animation frame.
        expect(sample.locator('button[title],i[title],a[title]')).to_have_count(13)
        link = sample.locator('a')
        assert 'example.org' in link.get_attribute('title') and 'hidden' not in link.get_attribute('title')
        for skin, color in [('brand','rgb(255, 223, 99)'), ('neusky','rgb(0, 79, 196)')]:
            page.evaluate("id=>studioSkin(id)", skin)
            page.mouse.move(930, 640)
            assert link.evaluate("a=>getComputedStyle(a).color") == color
            assert link.evaluate("a=>getComputedStyle(a).textDecorationLine") == 'underline'
            for group, count in [(buttons, 4), (sample.locator('i'), 5)]:
                masks = group.evaluate_all("ns=>ns.map(n=>getComputedStyle(n,'::before').maskImage)")
                assert len(set(masks)) == count and 'none' not in masks
                assert len(set(group.evaluate_all("ns=>ns.map(n=>getComputedStyle(n).color)"))) == count
            ratios = page.evaluate(RATIO, '#sample-controls :is(button,i,a)')
            assert len(ratios) == 13 and min(x[1] for x in ratios) >= 4.5, (skin,ratios)
            if folder := os.getenv('AI_HELP_TEST_SHOTS'):
                Path(folder).mkdir(parents=True, exist_ok=True)
                sample.screenshot(path=str(Path(folder)/f'controls-{skin}.png'))
            buttons.first.hover()
            assert buttons.first.evaluate("n=>getComputedStyle(n).boxShadow") != 'none'
            buttons.first.evaluate("n=>n.disabled=true")
            assert buttons.first.is_disabled()
            buttons.first.evaluate("n=>n.disabled=false")
        buttons.first.evaluate("n=>n.textContent='Удалить'")
        assert buttons.first.get_attribute('data-ui-kind') == 'delete'
        buttons.first.evaluate("n=>n.textContent='Отмена'")
        assert buttons.count() == 3
        browser.close()
    print('OK shared controls, status icons, private links, keyboard navigation and both palettes')


if __name__ == '__main__':
    run()
