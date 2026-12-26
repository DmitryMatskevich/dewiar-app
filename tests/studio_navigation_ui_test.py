"""Section search follows configured visibility and closes the compact menu on Enter."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


page_url = (Path(__file__).resolve().parents[1] / "ui" / "settings.html").as_uri()
with sync_playwright() as playwright:
    browser = getattr(playwright, os.environ.get("DEWIAR_TEST_BROWSER", "chromium")).launch()
    page = browser.new_page(viewport={"width": 640, "height": 460})
    page.route_web_socket("**/*", lambda socket: None)
    page.goto(page_url + "?port=1")
    assert page.locator("#p-chat").is_visible()
    menu = page.locator("#section-menu")
    search = page.locator("#section-search")
    mail = page.locator('#studio-nav button[data-p="mail"]')

    menu.click()
    search.fill("почта")
    assert mail.is_visible()
    mail.evaluate("button => button.hidden = true")
    page.locator("#section-empty").wait_for(state="visible")
    mail.evaluate("button => button.hidden = false")
    page.locator("#section-empty").wait_for(state="hidden")
    search.press("Enter")
    assert page.locator("#p-mail").is_visible()
    assert menu.get_attribute("aria-expanded") == "false"

    menu.click()
    search.fill("несуществующий раздел")
    search.press("Escape")
    assert search.input_value() == ""
    assert menu.get_attribute("aria-expanded") == "true"
    search.press("Escape")
    assert page.locator("#p-mail").is_visible()
    assert menu.evaluate("button => button === document.activeElement")
    browser.close()
print("OK: Studio navigation, feature visibility, keyboard selection and focus")
