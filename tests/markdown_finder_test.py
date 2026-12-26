"""Finder → Studio → native save. Only temporary documents, no running core."""
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "ui"))
from app import Api

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    api = Api("fixture")
    path = Path(folder) / "Заметка #1 'тест'.md"
    path.write_text("# Пример\n", encoding="utf-8")
    ns = 1780000000123456789
    os.utime(path, ns=(ns, ns))
    doc = api._select_markdown_file(path)
    assert doc["mtime_ns"] == str(path.stat().st_mtime_ns)
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.route_web_socket("**/*", lambda socket: None)
    page.expose_function("writeDocument", api.save_markdown_file)
    page.goto((root / "ui/settings.html").as_uri() + "?port=1")
    page.evaluate("window.api = () => ({save_markdown_file: window.writeDocument})")
    page.evaluate("doc => window.openFinderMarkdown(doc)", doc)
    editor = page.locator("#f-editor")
    assert editor.is_visible() and editor.input_value() == "# Пример\n"
    assert not page.locator("#f-dl").count()
    editor.fill("Изменения")
    page.evaluate("doc => window.openFinderMarkdown(doc)", doc)
    assert editor.input_value() == "Изменения"
    editor.press("Meta+s")
    page.wait_for_function("() => !fEdit.saving && fEdit.text === fEdit.original")
    assert path.read_text() == "Изменения"
    editor.fill("Ещё одна правка")
    page.locator("#f-save").click()
    page.wait_for_function("() => !fEdit.saving && fEdit.text === fEdit.original")
    assert path.read_text() == "Ещё одна правка"
    path.write_text("Внешняя правка")
    editor.fill("Конфликт")
    editor.press("Meta+s")
    page.locator("#toast").filter(has_text="изменился").wait_for()
    assert path.read_text() == "Внешняя правка"
    assert editor.input_value() == "Конфликт"
    browser.close()
    for name, payload in [("bad.txt", b"no"), ("bad.md", b"\xff"), ("large.markdown", b"x" * 2097153)]:
        other = path.with_name(name)
        other.write_bytes(payload)
        try:
            api._select_markdown_file(other)
        except ValueError:
            continue
        raise AssertionError(name)
print("OK: Finder Markdown, keyboard save, repeated writes and external edits")
