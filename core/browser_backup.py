"""Upload backup pairs through an authenticated browser session.

The API uploaders remain the preferred path.  This module is deliberately a
small, optional fallback for installations where OAuth credentials are not in
the ai_help vault.  It uses a persistent Chromium profile so the user logs in
once through the normal web UI; ai_help never handles the password.
"""

from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote


class BrowserBackupError(RuntimeError):
    """The web UI could not complete or verify a backup upload."""


_BROWSER_LOCK = threading.RLock()
_DEFAULT_PROFILE = Path.home() / "Library/Application Support/ai_help/BackupBrowser"
_POLL_SECONDS = 2.0
_UPLOAD_TIMEOUT = 30 * 60


def browser_fallback_enabled() -> bool:
    """Return whether the browser fallback is enabled.

    It is on by default.  ``DEWIAR_BACKUP_BROWSER_FALLBACK=0`` is an explicit
    opt-out for unattended or privacy-local installations.
    """

    return os.environ.get("DEWIAR_BACKUP_BROWSER_FALLBACK", "1").strip().lower() not in {
        "0", "false", "no", "off"
    }


def _folder_url(provider: str, target: str) -> str:
    if provider == "yandex":
        return "https://disk.yandex.ru/client/disk/" + quote(str(target or "").strip("/"), safe="/")
    if provider == "google":
        return "https://drive.google.com/drive/folders/" + quote(str(target or "").strip(), safe="")
    raise BrowserBackupError(f"Браузерная загрузка не поддерживает назначение «{provider}».")


def _profile_dir() -> Path:
    raw = os.environ.get("DEWIAR_BACKUP_BROWSER_PROFILE", "").strip()
    profile = Path(raw).expanduser() if raw else _DEFAULT_PROFILE
    profile.mkdir(parents=True, exist_ok=True)
    return profile


def _human_size(size: int) -> tuple[float, str]:
    if size >= 1024 ** 3:
        return size / (1024 ** 3), "GB"
    if size >= 1024 ** 2:
        return size / (1024 ** 2), "MB"
    return size / 1024, "KB"


def _size_matches(text: str, size: int) -> bool:
    """Accept the rounded units used by Yandex and Google Drive."""

    value, unit = _human_size(size)
    wanted = {unit, {"GB": "ГБ", "MB": "МБ", "KB": "КБ"}.get(unit, unit)}
    numbers = re.findall(r"\d+(?:[.,]\d+)?", text or "")
    for raw in numbers:
        try:
            got = float(raw.replace(",", "."))
        except ValueError:
            continue
        # The 3% tolerance covers the rounded binary/decimal labels on the
        # two services.
        if abs(got - value) <= max(2.0, value * 0.03) and any(token in (text or "") for token in wanted):
            return True
    return False


def _progress_from_page(page, total: int):
    try:
        body = page.locator("body").inner_text(timeout=1000)
    except Exception:  # noqa: BLE001 - a transient UI update is harmless
        return None
    match = re.search(r"(?:Upload|Загрузка)\s+(\d+(?:[.,]\d+)?)\s*%", body, re.I)
    if not match:
        return None
    try:
        percent = max(0.0, min(100.0, float(match.group(1).replace(",", "."))))
    except ValueError:
        return None
    return int(total * percent / 100)


def _page_for(context, provider: str, target: str):
    domain = "disk.yandex.ru" if provider == "yandex" else "drive.google.com"
    for page in context.pages:
        if domain in (page.url or ""):
            return page
    page = context.new_page()
    page.goto(_folder_url(provider, target), wait_until="domcontentloaded", timeout=60000)
    return page


def _launch_context(playwright):
    """Connect to an explicitly configured browser or launch a persistent one."""

    cdp_url = os.environ.get("DEWIAR_BACKUP_BROWSER_CDP_URL", "").strip()
    if cdp_url:
        try:
            browser = playwright.chromium.connect_over_cdp(cdp_url)
        except Exception as exc:  # noqa: BLE001
            raise BrowserBackupError(f"Не удалось подключиться к браузеру по CDP: {exc}") from exc
        if not browser.contexts:
            raise BrowserBackupError("CDP-браузер не предоставил ни одного контекста.")
        return browser, browser.contexts[0], False

    kwargs = {
        "headless": False,
        "args": ["--no-first-run", "--no-default-browser-check"],
    }
    profile = str(_profile_dir())
    try:
        context = playwright.chromium.launch_persistent_context(profile, channel="chrome", **kwargs)
    except Exception as chrome_error:  # noqa: BLE001
        candidates = (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Yandex.app/Contents/MacOS/Yandex",
            "/Applications/Yandex Browser.app/Contents/MacOS/Yandex Browser",
        )
        for executable in candidates:
            if not Path(executable).is_file():
                continue
            try:
                context = playwright.chromium.launch_persistent_context(
                    profile, executable_path=executable, **kwargs
                )
                break
            except Exception:  # noqa: BLE001 - try the next installed browser
                continue
        else:
            raise BrowserBackupError(
                "Не удалось открыть Chromium для браузерного бэкапа. "
                "Установите Google Chrome или задайте DEWIAR_BACKUP_BROWSER_CDP_URL."
            ) from chrome_error
        return None, context, True
    return None, context, True


def _choose_files(page, provider: str, files: list[str]):
    """Open the provider's visible upload control and fill its file chooser."""

    try:
        if provider == "yandex":
            button = page.get_by_role("button", name=re.compile(r"^(Upload|Загрузить)$", re.I)).first
            with page.expect_file_chooser(timeout=15000) as chooser_info:
                button.click(timeout=15000)
            chooser_info.value.set_files(files)
            return

        create = page.get_by_role("button", name=re.compile(r"^(Создать|Create|New)$", re.I)).first
        with page.expect_file_chooser(timeout=15000) as chooser_info:
            create.click(timeout=15000)
            item = page.get_by_role("menuitem", name=re.compile(r"(Загрузить файл|Upload file)", re.I)).first
            item.click(timeout=15000)
        chooser_info.value.set_files(files)
    except Exception as exc:  # noqa: BLE001
        raise BrowserBackupError(
            f"Не удалось открыть выбор файлов в веб-интерфейсе {provider}: {exc}"
        ) from exc


def _row_texts(page, filename: str):
    pattern = re.compile(re.escape(filename))
    try:
        rows = page.get_by_role("row", name=pattern).all()
        return [row.inner_text(timeout=1000) for row in rows]
    except Exception:  # noqa: BLE001 - provider may redraw its table
        return []


def _wait_for_file(page, provider: str, filename: str, size: int, cancel, progress):
    deadline = time.monotonic() + _UPLOAD_TIMEOUT
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Выгрузка резервной копии остановлена пользователем.")
        current = _progress_from_page(page, size)
        if current is not None:
            progress(current, size)
        rows = _row_texts(page, filename)
        for text in rows:
            # Yandex shows "Close" while the upload panel is active and
            # "Share" after the row is committed. Google rows contain a date
            # and the size; upload-panel rows do not.
            committed = "Close" not in text and "Отменить" not in text and (
                "Share" in text or re.search(r"\d{1,2}[:/.]\d{2}", text)
            )
            if committed and _size_matches(text, size):
                progress(size, size)
                return text
        if cancel is not None:
            cancel.wait(_POLL_SECONDS)
        else:
            time.sleep(_POLL_SECONDS)
    raise BrowserBackupError(f"Веб-интерфейс не подтвердил загрузку файла «{filename}» за 30 минут.")


def upload_backup_pair(provider: str, archive: Path, manifest: Path, target: str, cancel, progress):
    """Upload ZIP + manifest through a logged-in browser and verify both rows."""

    if provider not in {"yandex", "google"}:
        raise BrowserBackupError(f"Неподдерживаемый браузерный провайдер: {provider}.")
    archive = Path(archive).resolve()
    manifest = Path(manifest).resolve()
    if not archive.is_file() or not manifest.is_file():
        raise BrowserBackupError("Для браузерной загрузки нужны ZIP и manifest.")
    files = [str(archive), str(manifest)]
    total = archive.stat().st_size + manifest.stat().st_size
    sent_before = 0

    def pair_progress(done, _size):
        nonlocal sent_before
        sent_before = max(sent_before, min(total, int(done)))
        progress(sent_before, total)

    with _BROWSER_LOCK:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserBackupError(
                "Браузерный fallback требует пакет Playwright. Установите зависимости ai_help."
            ) from exc
        with sync_playwright() as playwright:
            browser, context, owned = _launch_context(playwright)
            try:
                page = _page_for(context, provider, target)
                page.bring_to_front()
                _choose_files(page, provider, files)
                _wait_for_file(page, provider, archive.name, archive.stat().st_size, cancel, pair_progress)
                sent_before = archive.stat().st_size
                _wait_for_file(page, provider, manifest.name, manifest.stat().st_size, cancel, pair_progress)
                pair_progress(total, total)
                return "веб-интерфейс подтвердил ZIP и manifest по имени и размеру"
            finally:
                # A CDP connection belongs to the user's existing browser and
                # must not be closed. A dedicated persistent context is closed
                # after the task; its login cookies remain on disk.
                if owned:
                    context.close()
