"""Isolated browser smoke test for MacBook settings with a visible test-data banner."""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/macbook-settings-ui'
OUT.mkdir(parents=True, exist_ok=True)
fixture = """(() => {
  const marker = () => { const badge = document.createElement('div'); badge.id = 'dewiar-test-data';
    badge.textContent = 'ТЕСТ — отдельные данные';
    badge.style.cssText = 'position:fixed;z-index:99999;top:0;right:0;padding:6px 10px;background:#b3261e;color:white;font:700 13px sans-serif';
    document.body.prepend(badge); };
  document.addEventListener('DOMContentLoaded', marker, {once:true});
  window.pywebview = {api: new Proxy({}, {get: () => () => Promise.resolve(true)})};
  const ready = () => {
    if (!window.core) return setTimeout(ready, 5);
    core.retry = () => {}; core.connect = () => {};
    if (core.ws) { core.ws.onclose = null; core.ws.onerror = null; core.ws.close(); }
    window.calls = [];
    window.fixtureState = {supported:true, show_hidden_files:false, keep_awake:false, keep_display_awake:false};
    const copy = () => JSON.parse(JSON.stringify(fixtureState));
    core.call = async (cmd, args = {}) => {
      calls.push([cmd, args]);
      if (cmd === 'macbook_state') return copy();
      if (cmd === 'macbook_hidden_files_set') { fixtureState.show_hidden_files = args.enabled; return copy(); }
      if (cmd === 'macbook_sleep_set') {
        fixtureState.keep_awake = args.enabled; fixtureState.keep_display_awake = args.keep_display_awake; return copy();
      }
      return {};
    };
  };
  ready();
})();"""

with sync_playwright() as pw:
    browser = getattr(pw, os.environ.get('DEWIAR_TEST_BROWSER', 'chromium')).launch()
    page = browser.new_page(viewport={'width': 1280, 'height': 900})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script(fixture)
    page.goto((ROOT / 'ui/settings.html').as_uri() + '?port=65534')
    assert page.locator('#dewiar-test-data').inner_text() == 'ТЕСТ — отдельные данные'
    page.click('nav button[data-p="macbook"]')
    page.wait_for_function("document.querySelector('#macbook-hidden-status').textContent.includes('Finder скрывает')")
    page.locator('#macbook-hidden-files').check()
    page.wait_for_function("fixtureState.show_hidden_files === true")
    assert page.locator('#macbook-hidden-status').inner_text() == 'Finder показывает скрытые файлы.'
    page.locator('#macbook-keep-awake').check()
    page.wait_for_function("fixtureState.keep_awake === true")
    page.locator('#macbook-keep-display').check()
    page.wait_for_function("fixtureState.keep_display_awake === true")
    assert 'экран останется включённым' in page.locator('#macbook-sleep-status').inner_text()
    assert page.evaluate("calls.filter(c => c[0].startsWith('macbook_')).length") == 4
    assert not errors, errors
    page.screenshot(path=str(OUT / 'macbook-settings.png'), full_page=True)
    browser.close()

print('OK: MacBook settings UI uses isolated test data; Finder and sleep controls update correctly')
