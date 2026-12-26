"""Cocoa-оболочка прототипа Mac: существующие страницы и отдельный процесс ядра.

Только публичные оконные методы pywebview; GTK и Win32 не импортируются.
Ядро завершается вместе с интерфейсом; LaunchAgent добавляется после приёмки памяти.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from settings import CONFIG_DIR, STATE_DIR, WS_PORT, ensure_token

HUD_MIN_SIZE = (280, 330)


def core_authenticated(port, token):
    """A listening TCP socket alone may belong to a different application."""
    from websockets.sync.client import connect
    try:
        with connect(f"ws://127.0.0.1:{port}", open_timeout=0.6, close_timeout=0.2, proxy=None) as ws:
            ws.send(json.dumps({"cmd": "hello", "token": token}))
            message = json.loads(ws.recv(timeout=1))
            return message.get("type") == "hello" and isinstance(message.get("data", {}).get("settings"), dict)
    except Exception:  # noqa: BLE001 — absent core, wrong token or unrelated server
        return False


def free_core_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def start_owned_core(app, token, text_only, port):
    """Launch only our core; failed launches leave no process or open log behind."""
    logs = STATE_DIR / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stream = (logs / "mac-launch.log").open("a", encoding="utf-8")
    process = None
    try:
        command = ([sys.executable, "--core"] if getattr(sys, "frozen", False)
                   else [sys.executable, str(app.ROOT / "core/main.py")])
        if text_only:
            command.append("--server")
        env = dict(os.environ, DEWIAR_CORE_OWNER_PID=str(os.getpid()))
        process = subprocess.Popen(command, cwd=app.ROOT, stdout=stream, stderr=stream,
                                   start_new_session=True, env=env)
        deadline = time.monotonic() + 25
        while not core_authenticated(port, token):
            if process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"Ядро не запустилось; журнал: {logs / 'mac-launch.log'}")
            time.sleep(0.1)
        return process, stream
    except Exception:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        stream.close()
        raise


def source_checkout_update(root, timeout=120):
    """Safely update a ai_help checkout and return a small, UI-safe result.

    This is intentionally an allow-listed operation: the UI never accepts a shell
    command or a script path.  A dirty checkout is left untouched because an
    automatic pull must never overwrite a user's local work.
    """
    root = Path(root).resolve()
    if not (root / ".git").exists() or not (root / "tools" / "run_macos.sh").is_file():
        return {"ok": False, "reason": "not_source", "error": "исходная папка ai_help не найдена"}

    def run(args, limit=timeout):
        env = os.environ.copy()
        # A GUI update must fail clearly instead of waiting for a hidden password
        # or GitHub credential prompt in the background.
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            return subprocess.run(["git", *args], cwd=str(root), env=env, text=True,
                                  capture_output=True, timeout=limit, check=False)
        except FileNotFoundError:
            return None
        except subprocess.TimeoutExpired as exc:
            return subprocess.CompletedProcess(["git", *args], 124, "", f"тайм-аут через {limit} с: {exc}")

    status = run(["status", "--porcelain"], limit=min(timeout, 20))
    if status is None:
        return {"ok": False, "reason": "git_missing", "error": "Git не установлен. Установите Xcode Command Line Tools."}
    if status.returncode != 0:
        return {"ok": False, "reason": "git_error", "error": (status.stderr or status.stdout).strip()[-500:] or "не удалось проверить репозиторий"}
    dirty = status.stdout.strip()
    if dirty:
        return {"ok": False, "reason": "dirty", "error": "есть незакоммиченные изменения — сначала сохраните или закоммитьте их", "files": dirty.splitlines()[:20]}

    before = run(["rev-parse", "HEAD"], limit=min(timeout, 20))
    branch = run(["branch", "--show-current"], limit=min(timeout, 20))
    if before is None or before.returncode != 0:
        return {"ok": False, "reason": "git_error", "error": "не удалось определить текущую версию"}
    before_sha = before.stdout.strip()
    branch_name = (branch.stdout.strip() if branch and branch.returncode == 0 else "") or "текущая ветка"
    pulled = run(["pull", "--ff-only"], limit=timeout)
    if pulled is None or pulled.returncode != 0:
        text = ((pulled.stderr if pulled else "") or (pulled.stdout if pulled else "")).strip()
        return {"ok": False, "reason": "pull_failed", "branch": branch_name,
                "error": text[-700:] or "git pull --ff-only завершился ошибкой"}
    after = run(["rev-parse", "HEAD"], limit=min(timeout, 20))
    version = run(["log", "-1", "--oneline"], limit=min(timeout, 20))
    after_sha = after.stdout.strip() if after and after.returncode == 0 else before_sha
    return {"ok": True, "changed": after_sha != before_sha, "branch": branch_name,
            "version": (version.stdout.strip() if version and version.returncode == 0 else after_sha)[:180],
            "output": pulled.stdout.strip()[-500:]}


def _core_request(token, cmd, args=None, timeout=3):
    """Send one authenticated command to the local core (used by native Mac menus)."""
    from websockets.sync.client import connect
    with connect(f"ws://127.0.0.1:{WS_PORT}", open_timeout=timeout, close_timeout=1, proxy=None) as ws:
        deadline = time.monotonic() + timeout
        def receive(kind, identifier=None):
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('Ядро ai_help не ответило вовремя')
                message = json.loads(ws.recv(timeout=remaining))
                # This connection also receives levels/status/chat events. Only
                # a matching reply is the result of the permission probe.
                if isinstance(message, dict) and message.get('type') == kind and (identifier is None or message.get('id') == identifier):
                    return message
        ws.send(json.dumps({"cmd": "hello", "token": token}))
        receive('hello')
        ws.send(json.dumps({"id": 1, "cmd": cmd, "args": dict(args or {})}))
        reply = receive('reply', 1)
        if reply.get("error") or reply.get('ok') is False:
            raise RuntimeError(str(reply.get('error') or 'Ядро ai_help отклонило запрос'))
        return reply.get("data")


def install_meeting_status(api):
    """Install a small native status-bar controller for meetings running in background.

    This is deliberately kept outside pywebview: the prompter window may be hidden or
    closed while the core continues recording.  The item remains visible as ai_help and
    changes to a recording timer while a meeting is active.
    """
    try:
        import objc
        from AppKit import NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength
        from Foundation import NSObject, NSTimer
    except Exception:  # pragma: no cover - only available in a packaged Cocoa build
        return None

    class MeetingStatusTarget(NSObject):
        def initWithApi_(self, owner):
            self = objc.super(MeetingStatusTarget, self).init()
            if self is not None:
                self.owner = owner
                self.state = {}
                self.status = None
                self.item = None
                self.header = None
                self.pause_item = None
                self.stop_item = None
                self.meetings_item = None
                self.audio_item = None
            return self

        # A leading-underscore method is treated by PyObjC as a selector with
        # zero arguments.  Use explicit selector naming here because this
        # callback receives both the command and its JSON arguments.
        def runCommand_args_(self, command, args):
            def work():
                try:
                    _core_request(self.owner.token, command, args)
                except Exception:
                    pass
                self.refresh_(None)
            threading.Thread(target=work, name="dewiar-menu-command", daemon=True).start()

        def open_(self, _sender):
            self.owner.open_prompter()

        def frames_(self, _sender):
            self.owner.open_prompter()

        def meetings_(self, _sender):
            self.owner.open_settings("prompter")

        def update_(self, _sender):
            self.owner.update_from_source()

        def pause_(self, _sender):
            self.runCommand_args_("prompter_pause", {"on": not bool(self.state.get("paused"))})

        def stop_(self, _sender):
            self.runCommand_args_("prompter_stop", {"summary": True})

        def audio_(self, _sender):
            recording = self.state.get("recording") or {}
            self.runCommand_args_("prompter_audio_pause", {"on": not bool(recording.get("audio_paused"))})

        def refresh_(self, _timer):
            try:
                state = _core_request(self.owner.token, "prompter_state", timeout=1.5) or {}
            except Exception:
                state = {}
            self.state = state
            on = bool(state.get("on"))
            meeting = state.get("meeting") or {}
            recording = bool(on and meeting.get("record"))
            schedules = state.get("schedules") or []
            upcoming = sorted((x for x in schedules if x.get("state") in ("scheduled", "starting", "error")),
                              key=lambda x: float(x.get("start_at") or 0))
            next_item = upcoming[0] if upcoming else None
            title = str(meeting.get("title") or "Встреча")
            if recording:
                started = float(meeting.get("started") or time.time())
                elapsed = max(0, int(time.time() - started))
                label = f"● Запись {elapsed // 60}:{elapsed % 60:02d}"
                self.item.button().setTitle_(label)
                self.item.button().setToolTip_(f"Идёт запись: {title}. Нажмите для управления.")
                self.header.setTitle_(f"Записывается: {title}")
            elif on:
                self.item.button().setTitle_("ai_help")
                self.item.button().setToolTip_(f"Режим встречи работает: {title}")
                self.header.setTitle_(f"Режим встречи работает: {title}")
            elif next_item and next_item.get("state") == "error":
                reason = str(next_item.get("error") or (next_item.get("preflight") or {}).get("message") or "проверка не пройдена")
                self.item.button().setTitle_("⚠ Запись не готова")
                self.item.button().setToolTip_(f"{next_item.get('title', 'Встреча')}: {reason}")
                self.header.setTitle_(f"⚠ Запись не началась: {next_item.get('title', 'Встреча')}")
            elif next_item and next_item.get("state") == "starting":
                self.item.button().setTitle_("Запуск записи…")
                self.item.button().setToolTip_("ai_help запускает запланированную запись")
                self.header.setTitle_(f"Запуск записи: {next_item.get('title', 'Встреча')}")
            elif next_item:
                ts = float(next_item.get("start_at") or 0)
                when = datetime.fromtimestamp(ts).strftime("%H:%M") if ts else "—"
                self.item.button().setTitle_(f"Запись в {when}")
                pre = next_item.get("preflight") or {}
                suffix = " · проверка пройдена" if pre.get("state") == "ok" else " · проверка через 5 минут"
                self.item.button().setToolTip_(f"{next_item.get('title', 'Встреча')} начнётся в {when}{suffix}")
                self.header.setTitle_(f"Следующая запись: {next_item.get('title', 'Встреча')} · {when}")
            else:
                self.item.button().setTitle_("ai_help")
                self.item.button().setToolTip_("Открыть ai_help")
                self.header.setTitle_("Запись встречи не активна")
            active = bool(on)
            self.pause_item.setEnabled_(active)
            self.stop_item.setEnabled_(active)
            audio_enabled = bool(recording)
            self.audio_item.setEnabled_(audio_enabled)
            self.audio_item.setTitle_("Продолжить запись звука" if (state.get("recording") or {}).get("audio_paused") else "Пауза записи звука")
            if active:
                self.pause_item.setTitle_("Продолжить" if state.get("paused") else "Пауза")
            else:
                self.pause_item.setTitle_("Пауза")

    target = MeetingStatusTarget.alloc().initWithApi_(api)
    item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
    menu = NSMenu.alloc().init()
    header = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Запись встречи не активна", None, "")
    header.setEnabled_(False)
    menu.addItem_(header)
    menu.addItem_(NSMenuItem.separatorItem())
    open_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Открыть окно встречи", "open:", "")
    open_item.setTarget_(target); menu.addItem_(open_item)
    pause_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Пауза", "pause:", "")
    pause_item.setTarget_(target); menu.addItem_(pause_item)
    stop_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Завершить запись и сохранить итог", "stop:", "")
    stop_item.setTarget_(target); menu.addItem_(stop_item)
    audio_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Пауза записи звука", "audio:", "")
    audio_item.setTarget_(target); menu.addItem_(audio_item)
    menu.addItem_(NSMenuItem.separatorItem())
    frame_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Настройки кадров…", "frames:", "")
    frame_item.setTarget_(target); menu.addItem_(frame_item)
    meetings_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Открыть настройки встреч…", "meetings:", "")
    meetings_item.setTarget_(target); menu.addItem_(meetings_item)
    menu.addItem_(NSMenuItem.separatorItem())
    update_title = "Обновить и перезапустить ai_help" if not getattr(sys, "frozen", False) else "Проверить обновления ai_help"
    update_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(update_title, "update:", "")
    update_item.setTarget_(target); menu.addItem_(update_item)
    target.item, target.header, target.pause_item, target.stop_item, target.meetings_item, target.audio_item = item, header, pause_item, stop_item, meetings_item, audio_item
    item.setMenu_(menu)
    api._meeting_status = target
    target.refresh_(None)
    # Polling is intentional: it also works for schedules started with no window open.
    target.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(1.0, target, "refresh:", None, True)
    return target


def access_setup_on_start(path):
    """Show our preparation page once; repeating it is an explicit preference."""
    try:
        ui = json.loads(Path(path).read_text(encoding='utf-8')).get('ui') or {}
    except (OSError, ValueError):
        ui = {}
    return not ui.get('mac_access_setup_seen', False) or bool(ui.get('mac_access_at_startup', False))


def make_macos_menu(api):
    """Return pywebview's persistent native menu for every ai_help window."""
    from webview.menu import Menu, MenuAction, MenuSeparator

    update_title = "Обновить и перезапустить ai_help" if not getattr(sys, "frozen", False) else "Проверить обновления ai_help"
    actions = [
        MenuSeparator(),
        MenuAction("Показать агента", lambda: api.from_tray()),
        MenuAction("Открыть настройки", lambda: api.open_settings()),
        MenuAction("Доступы macOS", lambda: api.open_settings("safety", "&mac_access_setup=1")),
        MenuAction("Модели", lambda: api.open_settings("brain")),
        MenuAction(update_title, lambda: api.update_from_source()),
    ]
    # ``__app__`` inserts actions into the standard macOS application menu;
    # the explicit top-level menu remains easy to find even if macOS localizes
    # the app-name menu title.
    tools = [
        MenuAction("Плавающая полка", lambda: api.open_task_shelf()),
        MenuAction("Диктовать в черновик", lambda: api.toggle_draft()),
        MenuAction("Задачи", lambda: api.open_settings("tasks")),
        MenuAction("Календарь", lambda: api.open_settings("calendar")),
    ]
    return [Menu("__app__", actions), Menu("Агент ai_help", actions[1:] + tools)]


def make_api(app):
    import webview
    from macsys import open_target

    class MacApi(app.Api):
        _mic_permission_lock = threading.RLock()
        _screen_permission_lock = threading.RLock()
        _files_permission_lock = threading.RLock()

        _social_browser_apps = (
            ("chrome", "com.google.Chrome", "Google Chrome"),
            ("yandex", "ru.yandex.desktop.yandex-browser", "Яндекс Браузер"),
            ("safari", "com.apple.Safari", "Safari"),
            ("firefox", "org.mozilla.firefox", "Firefox"),
            ("edge", "com.microsoft.edgemac", "Microsoft Edge"),
            ("brave", "com.brave.Browser", "Brave"),
        )

        def _social_browser_paths(self):
            from AppKit import NSWorkspace
            workspace = NSWorkspace.sharedWorkspace()
            found = {}
            for ident, bundle_id, name in self._social_browser_apps:
                url = workspace.URLForApplicationWithBundleIdentifier_(bundle_id)
                if url:
                    found[ident] = {"id": ident, "name": name, "path": str(url.path())}
            return found

        def social_browsers(self):
            """Installed browser choices for per-network social account settings."""
            return [{"id": "default", "name": "Системный браузер"}, *[
                {"id": item["id"], "name": item["name"]} for item in self._social_browser_paths().values()
            ]]

        def open_social_sites(self, entries):
            """Open approved social URLs through each configured, installed browser."""
            from urllib.parse import urlsplit
            from content.social_store import HOSTS
            from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication, NSWorkspace
            from Foundation import NSBundle, NSURL

            if not isinstance(entries, list) or not 1 <= len(entries) <= 50:
                raise ValueError("Нужно выбрать от 1 до 50 страниц соцсетей")
            browsers = self._social_browser_paths()
            opened = 0
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("Некорректная страница соцсети")
                platform = entry.get("platform")
                browser = entry.get("browser", "default")
                raw_url = entry.get("url")
                if platform not in HOSTS or browser not in ("default", *browsers):
                    raise ValueError("Неизвестная соцсеть или браузер")
                if not isinstance(raw_url, str) or len(raw_url) > 2000:
                    raise ValueError("Некорректная ссылка соцсети")
                parsed = urlsplit(raw_url)
                host = (parsed.hostname or "").lower()
                allowed_hosts = HOSTS[platform] + (("accounts.google.com",) if platform == "youtube" else ())
                if parsed.scheme != "https" or parsed.username or parsed.password or not any(host == item or host.endswith("." + item) for item in allowed_hosts):
                    raise ValueError("Ссылка не принадлежит выбранной соцсети")
                app_path = browsers.get(browser, {}).get("path")
                bundle_id = next((candidate for ident, candidate, _ in self._social_browser_apps
                                  if ident == browser), None)
                if not app_path:
                    # Resolve the user's system default for this URL so the page
                    # opens in that browser and we can bring its window forward.
                    app_url = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.URLWithString_(raw_url))
                    if app_url:
                        app_path = str(app_url.path())
                        bundle = NSBundle.bundleWithURL_(app_url)
                        bundle_id = str(bundle.bundleIdentifier() or "") if bundle else None
                command = ["/usr/bin/open"] + (["-a", app_path] if app_path else []) + [raw_url]
                result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
                if result.returncode:
                    detail = (result.stderr or result.stdout or "macOS не приняла ссылку").strip()
                    browser_name = browsers.get(browser, {}).get("name") or "браузере по умолчанию"
                    raise RuntimeError(f"Не удалось открыть страницу в {browser_name}: {detail[-400:]}")
                # `open -a … URL` sometimes leaves a pywebview HUD in front, even
                # after the browser loaded the URL. Explicitly activate the chosen
                # browser so voice navigation is visible to the person.
                running = []
                deadline = time.monotonic() + 3
                while bundle_id and not running and time.monotonic() < deadline:
                    running = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id) or []
                    if not running:
                        time.sleep(0.1)
                for application in running:
                    application.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
                opened += 1
            return {"opened": opened}

        def microphone_permission(self):
            from macsys import microphone_permission
            with self._mic_permission_lock:
                status=microphone_permission()
                if status['state']!='not_determined':self._mic_permission_pending=False
                if getattr(self,'_mic_permission_pending',False) and time.monotonic()-self._mic_permission_started>=60:
                    self._mic_permission_pending=False
                requested=bool(getattr(self,'_mic_permission_requested',False))
                pending=bool(getattr(self,'_mic_permission_pending',False))
                return dict(status,pending=pending,requested=requested,
                            retry_blocked=requested and not pending and status['state']=='not_determined',
                            request_supported=bool(getattr(sys, "frozen", False)))

        def request_microphone_access(self):
            with self._mic_permission_lock:
                status = self.microphone_permission()
                if not status["request_supported"]:
                    return status  # A source launch could grant access to Python/Terminal rather than ai_help.
                if status["state"] != "not_determined" or status["pending"] or status['requested']:
                    return status
                self._mic_permission_requested=True
                self._mic_permission_pending=True
                self._mic_permission_started=time.monotonic()
            from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
            from PyObjCTools import AppHelper
            def completed(granted):
                with self._mic_permission_lock:self._mic_permission_pending = False

            def request():
                try:
                    AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeAudio, completed)
                except Exception:
                    with self._mic_permission_lock:self._mic_permission_pending = False
            AppHelper.callAfter(request)
            return self.microphone_permission()

        _contacts_lock = threading.RLock()

        def contacts_permission(self):
            from mac_contacts import permission
            with self._contacts_lock:
                status=permission();pending=bool(getattr(self,'_contacts_pending',False))
                if status['state']!='not_determined' or (pending and time.monotonic()-self._contacts_started>=60):
                    self._contacts_pending=False;pending=False
                return dict(status,pending=pending,requested=bool(getattr(self,'_contacts_requested',False)),request_supported=bool(getattr(sys,'frozen',False)))

        def request_contacts_access(self):
            with self._contacts_lock:
                status=self.contacts_permission()
                if not status['request_supported'] or status['state']!='not_determined' or status['pending'] or status['requested']:return status
                self._contacts_requested=True;self._contacts_pending=True;self._contacts_started=time.monotonic()
            from Contacts import CNContactStore,CNEntityTypeContacts
            from PyObjCTools import AppHelper
            def completed(granted,error):
                with self._contacts_lock:self._contacts_pending=False
            def request():
                try:
                    self._contacts_native_store=CNContactStore.alloc().init()
                    self._contacts_native_store.requestAccessForEntityType_completionHandler_(CNEntityTypeContacts,completed)
                except Exception:
                    with self._contacts_lock:self._contacts_pending=False
            AppHelper.callAfter(request)
            return self.contacts_permission()

        def open_contacts_settings(self):
            open_target("x-apple.systempreferences:com.apple.preference.security?Privacy_Contacts")
            return True

        def accessibility_permission(self):
            from mac_control import permission
            return dict(permission(), packaged=bool(getattr(sys, "frozen", False)))

        def open_accessibility_settings(self):
            open_target("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")
            return True

        def open_microphone_settings(self):
            open_target("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone")
            return True

        def open_sound_settings(self):
            open_target("x-apple.systempreferences:com.apple.preference.sound")
            return True

        def screen_capture_permission(self):
            """Return the Screen Recording status for this running ai_help process."""
            try:
                from Quartz import CGPreflightScreenCaptureAccess
                granted = bool(CGPreflightScreenCaptureAccess())
            except Exception as e:  # noqa: BLE001 — older macOS/PyObjC
                return {"state": "unknown", "granted": False, "error": str(e)}
            with self._screen_permission_lock:
                from mac_screen_access import was_requested
                if granted or (getattr(self, '_screen_pending', False) and time.monotonic()-self._screen_started > 90):
                    self._screen_pending = False
                if granted:self._screen_error = ''
                return {"state": "authorized" if granted else "denied", "granted": granted,
                        "error": getattr(self, '_screen_error', ''),
                        "pending": bool(getattr(self, '_screen_pending', False)),
                        "requested": bool(getattr(self, '_screen_requested', False) or was_requested()),
                        "request_supported": bool(getattr(sys, 'frozen', False))}

        def request_screen_access(self, automatic=False):
            with self._screen_permission_lock:
                status = self.screen_capture_permission()
                if not status.get('request_supported') or status.get('granted') or status.get('pending'):
                    return status
                if status.get('requested'):
                    if not automatic:
                        self.open_screen_settings()
                    return status
                self._screen_requested = self._screen_pending = True
                self._screen_started = time.monotonic()
            from PyObjCTools import AppHelper
            def request():
                try:
                    from macsys import request_screen_capture_permission
                    from mac_screen_access import mark_requested
                    # Written immediately before dispatch to macOS, not when merely
                    # inspecting status. A denial must not prompt on every launch.
                    try:
                        mark_requested()
                    except OSError as error:
                        print(f'Не удалось сохранить попытку запроса экрана: {error}', file=sys.stderr)
                    if not request_screen_capture_permission():
                        if automatic:
                            # pywebview creates windows after startup only from a
                            # worker thread. Calling it on Cocoa's main thread
                            # leaves an uninitialised Studio window behind.
                            threading.Thread(target=self.open_settings,
                                             args=('safety', '&mac_access_setup=1'),
                                             name='screen-access-setup', daemon=True).start()
                        else:
                            self.open_screen_settings()
                except Exception as error:
                    with self._screen_permission_lock:self._screen_error = str(error)
                finally:
                    with self._screen_permission_lock:self._screen_pending = False
            AppHelper.callAfter(request)
            return self.screen_capture_permission()

        def startup_screen_access(self):
            """Called only after Cocoa starts, from the packaged GUI process."""
            try:
                ui = json.loads(app.SETTINGS_PATH.read_text()).get('ui') or {}
            except (OSError, ValueError):
                ui = {}
            if ui.get('mac_screen_request_at_startup', True):
                return self.request_screen_access(automatic=True)
            return self.screen_capture_permission()

        def files_access_state(self, refresh=False):
            # Recheck previously requested folders after returning from Settings.
            # Never interpret a cached grant as the current macOS decision.
            if refresh and getattr(sys, 'frozen', False):
                from mac_screen_access import was_requested
                if was_requested('files'):
                    return self.request_files_access('features', open_settings=False)
            folders = _core_request(self.token, 'mac_files_access', timeout=3) or {}
            with self._files_permission_lock:
                cached = getattr(self, '_files_access', {})
                for key, value in cached.items():
                    if key == 'selected':
                        folders[key] = value
                    elif key in folders and (not value.get('path') or folders[key].get('path') == value.get('path')):
                        merged = dict(folders[key], **value)
                        merged['path'] = value.get('path') or folders[key].get('path', '')
                        folders[key] = merged
                return {"folders": folders, "pending": getattr(self, '_files_pending', ''),
                        "request_supported": bool(getattr(sys, 'frozen', False))}

        def startup_files_access(self):
            """Request folder access for this installed build, after the screen dialog."""
            from mac_screen_access import was_requested, mark_requested
            if not getattr(sys, 'frozen', False):
                return
            try:
                ui = json.loads(app.SETTINGS_PATH.read_text()).get('ui') or {}
            except (OSError, ValueError):
                ui = {}
            if not ui.get('mac_files_request_at_startup', True) or was_requested('files'):
                return
            with self._files_permission_lock:
                if getattr(self, '_files_startup_running', False):
                    return
                self._files_startup_running = True
            def request():
                try:
                    while self.screen_capture_permission().get('pending'):
                        time.sleep(.2)
                    denied = False
                    for target in ('workspace', 'documents'):
                        with self._files_permission_lock:
                            if getattr(self, '_files_pending', ''):
                                return  # An explicit request owns the dialog; retry on the next launch.
                            self._files_pending = target
                        try:
                            result = _core_request(self.token, 'mac_files_access', {'target':target}, timeout=90)
                            if not isinstance(result, dict) or result.get('state') not in ('authorized', 'denied', 'missing'):
                                raise RuntimeError('Не удалось проверить доступ к папке')
                            with self._files_permission_lock:
                                if not hasattr(self, '_files_access'):self._files_access = {}
                                self._files_access[target] = result
                            denied = denied or result['state'] == 'denied'
                        finally:
                            with self._files_permission_lock:self._files_pending = ''
                    mark_requested('files')
                    if denied:
                        self.open_settings('safety', '&mac_access_setup=1')
                        self.open_files_settings()
                except Exception as error:
                    # Do not mark an unavailable core as a completed permission request.
                    print(f'Не удалось подготовить доступ к файлам: {error}', file=sys.stderr)
                    self.open_settings('safety', '&mac_access_setup=1')
                finally:
                    with self._files_permission_lock:self._files_startup_running = False
            threading.Thread(target=request, name='files-access-startup', daemon=True).start()

        def request_files_access(self, target="workspace", open_settings=True):
            if target not in ('workspace', 'documents', 'desktop', 'downloads', 'selected', 'features'):
                raise ValueError('Неизвестная папка')
            if not getattr(sys, 'frozen', False):
                return self.files_access_state()
            with self._files_permission_lock:
                if getattr(self, '_files_pending', ''):
                    return self.files_access_state()
                self._files_pending = target
                targets = ('documents', 'workspace') if target == 'features' else (target,)
                if not hasattr(self, '_files_access'):self._files_access = {}
                for key in targets:
                    self._files_access.pop(key, None)
            def request():
                selected = ''
                current = targets[0]
                try:
                    if target == 'selected':
                        selected = self.pick_folder()
                        if not selected:return
                    denied = False
                    for current in targets:
                        result = _core_request(self.token, 'mac_files_access', {"target":current, "selected":selected}, timeout=90)
                        if not isinstance(result, dict) or not result.get('state'):
                            raise RuntimeError('Не удалось проверить доступ к папке')
                        with self._files_permission_lock:self._files_access[current] = result
                        denied = denied or result.get('state') == 'denied'
                    if target == 'features':
                        from mac_screen_access import mark_requested
                        mark_requested('files')
                    if denied and open_settings:
                        self.open_files_settings()
                except Exception as error:
                    with self._files_permission_lock:
                        if not hasattr(self, '_files_access'):self._files_access = {}
                        self._files_access[current] = {"state":"error", "readable":False, "error":str(error), "path":selected}
                finally:
                    with self._files_permission_lock:self._files_pending = ''
            threading.Thread(target=request, name='files-permission', daemon=True).start()
            return self.files_access_state()

        def open_files_settings(self):
            open_target('x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders')
            return True

        def open_mac_privacy_settings(self, category):
            """Open a specific macOS privacy pane without changing its permission."""
            panes = {
                'accessibility': 'Privacy_Accessibility',
                'full-disk': 'Privacy_AllFiles',
                'remote-desktop': 'Privacy_RemoteDesktop',
                'app-management': 'Privacy_AppManagement',
                'mail': 'Privacy_Mail',
            }
            pane = panes.get(str(category or ''))
            if not pane:
                return False
            open_target(f'x-apple.systempreferences:com.apple.preference.security?{pane}')
            return True

        def open_keychain_access(self):
            app = '/System/Applications/Utilities/Keychain Access.app'
            if not os.path.exists(app):
                raise OSError('Не найдено приложение «Связка ключей» macOS')
            open_target(app)
            return True

        def open_screen_settings(self):
            open_target("x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture")
            return True

        def get_pos(self, mode="card"):
            return [self._hud.x, self._hud.y] if self._hud else [0, 0]

        def move_to(self, mode, x, y):
            if self._hud is not None:          # окна виджета нет (закрыто или ещё не создано) — двигать нечего
                self._hud.move(int(x), int(y))

        def _ensure_hud(self):
            """Return the HUD, recreating it if the user closed its window."""
            if self._hud is not None:
                try:
                    self._hud.show()
                    return self._hud
                except Exception:
                    self._hud = None
            ui = app.ui_settings()
            zoom = app.zoom_of(ui.get("zoom"))
            width = ui.get("hud_w") or app.CARD_DEFAULT[0]
            height = ui.get("hud_h") or app.CARD_DEFAULT[1]
            window = webview.create_window(
                "ТЕСТ — отдельные данные" if os.environ.get("DEWIAR_TEST_MODE") == "contacts" else "ai_help",
                self._url("hud.html", "&mode=card"), width=round(width * zoom), height=round(height * zoom),
                min_size=HUD_MIN_SIZE, js_api=self, on_top=True,
                background_color="#0b0b0e", menu=getattr(self, "_mac_menu_spec", []),
            )
            self._hud = window
            self._hud_shown = True
            self.wins["card"] = window

            def closed():
                if self._hud is window:
                    self._hud = None
                    self._hud_shown = False
                    self.in_tray = True
                    self.wins.pop("card", None)

            def shown():
                if self._hud is window:
                    self._hud_shown = True
                    self.in_tray = False

            def minimized():
                if self._hud is window:
                    self._hud_shown = False
                    self.in_tray = True

            window.events.closed += closed
            window.events.shown += shown
            window.events.restored += shown
            window.events.minimized += minimized
            return window

        def _activate(self, mode="card"):
            hud = self._ensure_hud()
            hud.show()
            hud.restore()

        def show(self, mode="card"):
            self.from_tray()

        def wake_agent(self):
            """Start a stopped owned core, then recreate/show a closed HUD."""
            ensure = getattr(self, "_wake_core", None)
            if ensure:
                ensure()
            self.from_tray()
            return {"ok": True, **self.tray_state()}

        def hide(self, mode="card"):
            # Окно HUD ещё не создано (первый запуск, студия без виджета) — скрывать нечего.
            # Раньше здесь падал AttributeError: 'NoneType' object has no attribute 'hide'.
            if self._hud is not None:
                self._hud.hide()
            self._hud_shown = False
            self.in_tray = True

        def _hide_now(self, mode="card"):
            self.hide(mode)

        def to_tray(self, quiet=False):
            self.in_tray = True
            self.hide()

        def from_tray(self, quiet=False):
            self._activate()
            self.in_tray = False
            self._hud_shown = True

        def bring_back(self):
            self.from_tray()

        def tray_state(self):
            loaded = self._hud is not None
            visible = loaded and bool(getattr(self, "_hud_shown", not self.in_tray))
            return {"in_tray": not visible, "icon": False, "loaded": loaded, "visible": visible}

        def set_mode(self, mode="card", auto=False):
            self.mode = "card"
            self.from_tray()

        def card_size(self):
            if self._hud is None:
                return list(app.SIZES.get("card") or (340, 500))
            return [self._hud.width, self._hud.height]

        def resize_card(self, w, h, final=False):
            if self._hud is not None:
                min_w, min_h = HUD_MIN_SIZE
                self._hud.resize(max(min_w, min(640, int(w))), max(min_h, min(1000, int(h))))

        def set_zoom(self, z):
            if app.set_zoom_sizes(z) and self._hud is not None:
                self._hud.resize(*app.SIZES["card"])
            return self.get_pos()

        def copy_image_data(self, url):
            from macsys import copy_image_data
            return copy_image_data(url)

        def clipboard_image(self):
            if os.environ.get("DEWIAR_MAC_SMOKE_FEATURES") and os.environ.get("DEWIAR_MAC_SMOKE_REPORT"):
                return ""  # GUI probes must not copy personal pasteboard contents into their fixture.
            from macsys import clipboard_image
            return clipboard_image()

        def clip_secret(self, text, sec=30):
            from macsys import clip_secret
            return clip_secret(text, sec)

        def _mac_panel(self, attr, title, page, width, height, extra=""):
            old = getattr(self, attr, None)
            if old is not None:
                old.show()
                old.restore()
                return old
            window = webview.create_window(title, self._url(page, extra), width=width, height=height,
                                           min_size=(280, 260), on_top=True, js_api=self,
                                           background_color="#12131b", menu=self._mac_menu_spec)
            setattr(self, attr, window)

            def closed():
                if getattr(self, attr, None) is window:
                    setattr(self, attr, None)
                    if attr == "_pad":
                        self._pad_on = False
                    elif attr == "_capture":
                        self._capture_shown = False
            window.events.closed += closed
            return window

        def show_capture(self):
            if getattr(self, "_capture_shown", False):
                self.close_capture()
                return True
            self._capture_shown = True
            win = self._mac_panel("_capture", app.CAPTURE_TITLE, "capture.html", 600, 440)
            win.events.loaded += lambda: win.evaluate_js("window.capOpen && capOpen()")
            # A reused window is already loaded; restore its draft and clipboard preview.
            win.evaluate_js("window.capOpen && capOpen()")
            return True

        def capture_status(self):
            message = "На Mac пока открывайте «Закинуть идею» кнопкой в приложении; глобальное сочетание ещё не перенесено"
            return {"on": False, "key": "", "works": False, "command": "", "how": message, "error": message}

        def capture_set(self, on=True, key=""):
            return self.capture_status()

        def open_prompter(self):
            self._mac_panel("_prompter", app.PROMPTER_TITLE, "prompter.html", 440, 680)
            return True

        def pad_open(self, mode="notes"):
            self._pad_mode = "play" if mode == "play" else "notes"
            self._pad_on = True
            win = self._mac_panel("_pad", app.PAD_TITLE, "pad.html", 540, 600,
                                  "&side=left&gap=0&mode=" + self._pad_mode)
            win.evaluate_js("window.padMode && padMode(" + json.dumps(self._pad_mode) + ")")
            self._js("window.padMark && padMark(true, " + json.dumps(self._pad_mode) + ")")
            return True

        def pad_hide(self):
            self._pad_on = False
            if getattr(self, "_pad", None):
                self._pad.hide()
            self._js("window.padMark && padMark(false)")

        def pad_size(self):
            win = getattr(self, "_pad", None)
            return [win.width, win.height] if win else [540, 600]

        def pad_resize(self, w, h, final=False):
            if getattr(self, "_pad", None):
                self._pad.resize(max(280, min(1200, int(w))), max(260, min(1200, int(h))))
            return self.pad_size()

        def pad_flip(self):
            return False  # Native Mac panel is independent of the HUD.

        def pad_full(self, on):
            on = bool(on)
            if getattr(self, "_pad", None) and on != getattr(self, "_pad_full", False):
                self._pad.toggle_fullscreen()
                self._pad_full = on
            return on

        def subscription_claude_login(self):
            # Fixed official executable and fixed /login command; no user-controlled shell text.
            import shlex
            import tempfile
            from subscriptions import executable, _env
            cli = executable("claude")
            fd, path = tempfile.mkstemp(prefix="dewiar-claude-login-", suffix=".command")
            script = "#!/bin/zsh\nrm -- " + shlex.quote(path) + "\ncd /private/tmp\n"
            script += "unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL CLAUDE_CODE_OAUTH_TOKEN CLAUDECODE\n"
            script += shlex.quote(cli) + " --safe-mode --setting-sources '' /login\n"
            with os.fdopen(fd, "w") as f:
                f.write(script)
            os.chmod(path, 0o700)
            subprocess.Popen(["/usr/bin/open", "-a", "Terminal", path], env=_env("claude"))
            return True

        def open_url(self, url):
            from urllib.parse import parse_qs, urlparse
            parsed = urlparse(str(url))
            if parsed.scheme == "yandexmusic" and (parsed.netloc.lower() != "search" or parsed.path not in ("", "/") or not parse_qs(parsed.query).get("text")):
                raise ValueError("недопустимая ссылка Яндекс Музыки")
            if parsed.scheme not in ("http", "https", "mailto", "obsidian", "tg", "yandexmusic"):
                raise ValueError("неподдерживаемая схема адреса")
            open_target(url)
            return True

        def keyboard_layout_state(self):
            from mac_control import current_input_language
            return current_input_language()

        def set_keyboard_layout(self, language):
            if language not in ("english", "russian"):
                raise ValueError("Выберите английскую или русскую раскладку")
            from mac_control import set_input_language
            return set_input_language("English" if language == "english" else "Russian")

        def open_meeting_file(self, relative, summary_path):
            """Open a meeting artifact, but never an arbitrary path from the page."""
            rel = str(relative or "").replace("\\", "/")
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                raise ValueError("недопустимая ссылка на файл встречи")
            summary = Path(str(summary_path or "")).expanduser().resolve()
            meeting_root = summary.parent
            if summary.suffix.lower() != ".md" or meeting_root.name != "Встречи":
                raise ValueError("ссылка не относится к итогам встречи")
            target = (meeting_root / rel).resolve()
            # Файл встречи или её папка (раздел «Папки встречи» в итоге) — только внутри «Встречи».
            if not (target == meeting_root or meeting_root in target.parents) or not (target.is_file() or target.is_dir()):
                raise ValueError("файл или папка встречи не найдены")
            open_target(target)
            return True

        def open_settings(self, page="", query=""):
            if self._studio is not None:
                if query:
                    self._studio.load_url(self._url("settings.html", query))
                self._studio.show()
                self._studio.restore()
                if page:
                    self._studio.evaluate_js("document.querySelector(" + json.dumps(f'nav button[data-p="{page}"]') + ")?.click()")
                return
            w, h = self._studio_size()
            test_mode = os.environ.get("DEWIAR_TEST_MODE") == "contacts"
            self._studio = webview.create_window("ТЕСТ — Контакты ai_help" if test_mode else "ai_help — Студия", self._url("settings.html", query),
                                                 width=w, height=h, min_size=(640, 460), js_api=self, text_select=True,
                                                 background_color="#0b0b0e", menu=self._mac_menu_spec)
            self._studio.events.closed += self._mac_studio_closed
            if page:
                self._studio.events.loaded += lambda: self._studio.evaluate_js(
                    "document.querySelector(" + json.dumps(f'nav button[data-p="{page}"]') + ")?.click()")

        def markdown_edit_state(self, doc_id, dirty):
            """Protect unsaved Studio edits when the user closes the window or quits macOS."""
            if self._studio:
                self._markdown_active = doc_id if doc_id in self._markdown_files else None
                self._studio.confirm_close = bool(dirty)
                if dirty:
                    self._studio.localization.update({
                        "global.quitConfirmation": "В документе Markdown есть несохранённые изменения. Закрыть без сохранения?",
                        "global.quit": "Закрыть без сохранения", "global.cancel": "Отмена",
                    })

        def _mac_studio_closed(self):
            self._markdown_active = None
            self._studio = None

        def _raise_studio(self):
            if self._studio:
                self._studio.show()
                self._studio.restore()

        def studio_min(self):
            if self._studio:
                self._studio.minimize()

        def studio_max(self):
            if self._studio:
                self._studio.toggle_fullscreen()

        def studio_close(self):
            if self._studio:
                self._studio.destroy()

        def _source_notice(self, text, error=False):
            """Show a transient status in the agent window and keep a terminal log."""
            print(f"ai_help update: {text}", file=sys.stderr, flush=True)
            code = "(window.showCap && (showCap(null, " + json.dumps(str(text), ensure_ascii=False) + ", " + ("true" if error else "false") + "), window.hideCapLater && hideCapLater(9000)))"
            self._js(code)

        def source_update_status(self):
            state = getattr(self, "_source_update", None)
            if state is None:
                return {"running": False, "source": not bool(getattr(sys, "frozen", False))}
            return dict(state)

        def update_from_source(self):
            """Pull the current source branch and restart only after a fast-forward.

            Packaged builds deliberately do not run Git; their normal signed updater
            remains in the «Обновления» section.  Source builds use the same command
            that was previously typed in Terminal, but only this fixed action is
            exposed to the UI.
            """
            if getattr(sys, "frozen", False):
                result = {"ok": False, "source": False, "error": "Это установленная сборка. Откройте раздел «Обновления» и используйте официальный обновлятор."}
                self._source_update = {"running": False, **result}
                self._source_notice(result["error"], error=True)
                return result
            current = getattr(self, "_source_update", None) or {}
            if current.get("running"):
                return dict(current)
            root = Path(app.ROOT).resolve()
            self._source_update = {"running": True, "stage": "checking", "root": str(root), "started": time.time()}
            self._source_notice("Проверяю исходники ai_help…")

            def work():
                result = source_checkout_update(root)
                if not result.get("ok"):
                    self._source_update = {"running": False, "stage": "error", **result}
                    if result.get("reason") == "dirty":
                        detail = "Сначала сохраните изменения в Git, затем повторите обновление."
                    else:
                        detail = result.get("error") or "обновление не выполнено"
                    self._source_notice("Обновление не выполнено: " + detail, error=True)
                    return
                self._source_update = {"running": False, "stage": "ready", **result}
                if not result.get("changed"):
                    self._source_notice("Уже установлена последняя версия ai_help (" + result.get("version", "") + ").")
                    return
                self._source_update = {"running": True, "stage": "restarting", **result}
                self._source_notice("ai_help обновлён. Перезапускаю приложение…")
                time.sleep(0.6)
                self.restart("ai_help обновлён из GitHub.")

            threading.Thread(target=work, name="dewiar-source-update", daemon=True).start()
            return {"ok": True, "started": True, "source": True}

        def install_update(self, *args):
            return {"ok": False, "error": "Обновление Mac-прототипа пока выполняется вручную"}

        def restart_core(self):
            return {"ok": False, "error": "Перезапустите Mac-прототип целиком"}

        def open_task_shelf(self):
            self._mac_panel("_shelf_window", "ai_help — Полка", "shelf.html", 414, 590)
            return True

        def shelf_to_task(self, entry_id):
            import re
            if not re.fullmatch(r"[a-f0-9]{32}", str(entry_id)):
                raise ValueError("Неизвестный фрагмент")
            self.open_settings("tasks")
            window = self._studio
            if not window or not window.events.loaded.wait(6):
                raise ValueError("Не удалось открыть задачи.")
            window.evaluate_js("window.taskTools?.receive(" + json.dumps(str(entry_id)) + "); true")
            return True

        def toggle_draft(self):
            # Also callable through BetterTouchTool's menu item action. Avoid
            # evaluating JS on the Cocoa main thread while activating the HUD.
            def invoke():
                self._activate()
                window = self._hud
                if window and window.events.loaded.wait(5) and window is self._hud:
                    window.evaluate_js("window.hudDraft?.toggle(); true")
            threading.Thread(target=invoke, name="ai-help-draft", daemon=True).start()

        _calendar_lock = threading.RLock()

        def show_meeting_alert(self, payload=None):
            import re
            from calsync import meeting_link
            data = payload if isinstance(payload, dict) else {}
            with self._calendar_lock:
                pending = getattr(self, "_calendar_alerts", [])
                # Invitation links can contain passcodes. Keep them out of the webview URL.
                alert = {key: re.sub(r"https?://\S+", "", str(data.get(key) or ""), flags=re.I).strip()[:512]
                         for key in ("title", "place", "start")}
                alert["join"] = meeting_link(data.get("join")) or meeting_link(data.get("place"))
                if alert not in pending:
                    pending.append(alert)
                self._calendar_alerts = pending
                if not getattr(self, "_calendar_window", None):
                    self._next_meeting_alert()

        def _next_meeting_alert(self):
            if not self._calendar_alerts:
                return
            import uuid
            from urllib.parse import urlsplit
            alert = self._calendar_alerts[0]
            self._alert_id = uuid.uuid4().hex
            query = urlencode(dict(title=alert["title"], place=alert["place"], start=alert["start"], calendar="1",
                                   service=urlsplit(alert["join"]).hostname or "", alert_id=self._alert_id))
            window = webview.create_window("ai_help — Встреча", self._url("alarm.html", "&" + query),
                                           full_screen=True, on_top=True, js_api=self,
                                           background_color="#151c25", menu=self._mac_menu_spec)
            self._calendar_window = window

            def closed():
                with self._calendar_lock:
                    if self._calendar_window is window:
                        self._calendar_window = None
                        self._calendar_alerts.pop(0)
                        self._next_meeting_alert()
            window.events.closed += closed

        def close_meeting_alert(self, alert_id="", action="close"):
            with self._calendar_lock:
                window = getattr(self, "_calendar_window", None)
                if not window or (alert_id and alert_id != self._alert_id):
                    return False
                alert = self._calendar_alerts[0].copy()
                if action == "join":
                    if not alert_id or not alert["join"]:
                        raise ValueError("Нет ссылки для входа")
                    self.open_url(alert["join"])
                elif action in ("1", "5"):
                    def repeat():
                        if app.ui_settings().get("meeting_fullscreen"):
                            self.show_meeting_alert(alert)
                    timer = threading.Timer(int(action)*60, repeat)
                    timer.daemon = True
                    timer.start()
                elif action != "close":
                    raise ValueError("Неизвестное действие")
                self._alert_id = None
            window.destroy()
            return True

        def show_alarm(self, payload=None):
            payload = payload if isinstance(payload, dict) else {}
            old = getattr(self, "_alarm", None)
            rid = str(payload.get("id") or "")
            if old:
                if getattr(self, "_alarm_id", "") == rid:
                    old.show()
                    old.restore()
                    return
                old.destroy()
            self._alarm_id = rid
            query = dict(payload, rep=payload.get("repeat_text", ""), late="1" if payload.get("late") else "")
            window = webview.create_window("ai_help — Напоминание", self._url("alarm.html", "&" + urlencode(query)),
                                                width=420, height=400, on_top=True, js_api=self,
                                                background_color="#0b0b0e", menu=self._mac_menu_spec)
            self._alarm = window

            def closed():
                if getattr(self, "_alarm", None) is window:
                    self._alarm = None
            window.events.closed += closed

        def close_alarm(self, rid=""):
            if rid and rid != getattr(self, "_alarm_id", ""):
                return
            if getattr(self, "_alarm", None):
                old = self._alarm
                self._alarm = None
                old.destroy()

        def quit_all(self):
            for window in list(webview.windows):
                window.destroy()

        def open_skills_folder(self, path=""):
            target = CONFIG_DIR / "skills"
            target.mkdir(parents=True, exist_ok=True)
            open_target(target)

    return MacApi


def _install_document_delegate(api, initial=None):
    """Connect Finder before Cocoa starts. Never call blocking JS from AppKit."""
    from queue import SimpleQueue
    from webview.platforms.cocoa import BrowserView
    from AppKit import NSApplicationDelegateReplySuccess, NSApplicationDelegateReplyFailure

    pending = SimpleQueue()

    class AIHelpDocumentDelegate(BrowserView.AppDelegate):
        def application_openFiles_(self, application, filenames):
            accepted = [str(p) for p in filenames if Path(str(p)).suffix.lower() in (".md", ".markdown")]
            if accepted:
                pending.put(accepted)
            application.replyToOpenOrPrint_(NSApplicationDelegateReplySuccess if accepted
                                            else NSApplicationDelegateReplyFailure)

    # pywebview 6.2 reuses this delegate for each window. Keep its quit and
    # state restoration handlers, including when a second window is created.
    BrowserView._shared_app_delegate = AIHelpDocumentDelegate.alloc().init()
    if initial:
        pending.put([initial])

    def deliver():
        while True:
            paths = pending.get()
            try:
                api.open_settings()
                window = api._studio
                if not window.events.loaded.wait(30) or api._studio is not window:
                    continue
                try:
                    doc = api._select_markdown_file(paths[0])
                except (ValueError, OSError) as exc:
                    window.evaluate_js("toast(" + json.dumps(str(exc)) + ", 6000, 'bad')")
                    continue
                window.evaluate_js("window.openFinderMarkdown(" + json.dumps(doc) + "); true")
                if len(paths) > 1:
                    window.evaluate_js("toast('Открыт первый файл. Выбирайте по одному документу.', 6000)")
            except Exception as exc:
                print(f"Не удалось открыть Markdown: {exc}", file=sys.stderr)

    return threading.Thread(target=deliver, name="finder-markdown", daemon=True)


def main_mac(args, extra, app):
    global WS_PORT
    import fcntl
    import webview
    import settings
    try:
        saved_voice = json.loads(settings.SETTINGS_PATH.read_text()).get("audio", {}).get("voice_enabled", False)
    except (OSError, ValueError):
        saved_voice = False
    # AVFoundation must first be loaded after Cocoa/NSApplication starts. Loading it here
    # can stall later permission requests when restoring a saved voice preference.
    wanted_voice = not args.text_only and (getattr(args, "enable_voice", False) or saved_voice)
    args.text_only = True
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    held = (STATE_DIR / "ui.lock").open("w")
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise RuntimeError("ai_help уже запущен: завершите предыдущий экземпляр")
    process = None
    stream = None
    token = ensure_token()
    own_core = False
    if app.core_alive():
        if os.environ.get("DEWIAR_PORT"):
            own_core = core_authenticated(WS_PORT, token)
            if not own_core:
                raise RuntimeError(f"Порт {WS_PORT} занят другой программой; выберите свободный DEWIAR_PORT")
        else:
            # Do not send our token to an unknown WebSocket service on the default port.
            WS_PORT = free_core_port()
            settings.WS_PORT = app.WS_PORT = WS_PORT
    os.environ["DEWIAR_MAC_DESKTOP"] = "1"
    os.environ["AI_HELP_PORT"] = os.environ["DEWIAR_PORT"] = str(WS_PORT)
    core_start_lock = threading.Lock()

    def ensure_owned_core():
        nonlocal process, stream
        with core_start_lock:
            if process is not None and process.poll() is None:
                if core_authenticated(WS_PORT, token):
                    return
                raise RuntimeError("Ядро ещё работает, но не отвечает. Повторный экземпляр не запускается.")
            if app.core_alive():
                if core_authenticated(WS_PORT, token):
                    return
                raise RuntimeError("Порт ядра занят другой программой. Не удалось загрузить помощника.")
            if stream:
                stream.close()
            process, stream = start_owned_core(app, token, args.text_only, WS_PORT)

    if not own_core:
        ensure_owned_core()
    port_file = STATE_DIR / "core-port.json"
    port_file.write_text(json.dumps({"port": WS_PORT, "ui_pid": os.getpid()}), encoding="utf-8")
    os.chmod(port_file, 0o600)
    api = make_api(app)(token)
    api._wake_core = ensure_owned_core
    documents = _install_document_delegate(api, getattr(args, "markdown", None))
    api._mac_menu_spec = make_macos_menu(api)
    api._ensure_hud()
    setup_access = not os.environ.get('DEWIAR_MAC_SMOKE_REPORT') and access_setup_on_start(app.SETTINGS_PATH)
    if setup_access:
        api.open_settings('safety', extra + '&mac_access_setup=1')
    elif args.settings or getattr(args, "request_microphone", False) or not app.SETTINGS_PATH.exists():
        api.open_settings("sound" if getattr(args, "request_microphone", False) else "", extra)

    def ready():
        documents.start()
        # Native status item stays available when the prompter window is hidden or closed.
        # pywebview calls its ready callback from a worker thread, while AppKit
        # requires NSStatusItem/NSMenu creation on the Cocoa main thread.
        if not getattr(api, "_meeting_status", None) and not getattr(api, "_meeting_status_pending", False):
            api._meeting_status_pending = True
            from PyObjCTools import AppHelper
            def install_status_on_main():
                try:
                    api._meeting_status = install_meeting_status(api)
                except Exception as e:  # noqa: BLE001 — status bar must not stop the assistant
                    print(f"Статус встречи не установлен: {e}", file=sys.stderr)
                finally:
                    api._meeting_status_pending = False
            AppHelper.callAfter(install_status_on_main)
        report = os.environ.get("DEWIAR_MAC_SMOKE_REPORT")
        if not report:
            api.startup_screen_access()
            api.startup_files_access()
        if not report and wanted_voice and api.microphone_permission().get("granted"):
            app._core_call(token, "audio_enable", timeout=15)
        if getattr(args, "request_microphone", False) and not report:
            permission = api.request_microphone_access()
            if permission["state"] in ("denied", "restricted"):
                api.open_microphone_settings()
        if report:
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    state = json.loads(api._hud.evaluate_js("JSON.stringify({title:document.title,body:document.body.innerText.length,bridge:!!window.pywebview.api,connected:!!window.core?.connected,text_mode:audioMode === 'text',mic_disabled:!!document.getElementById('b-mic')?.disabled,mic_switch:document.getElementById('b-mic')?.title.startsWith('Включить голосовой режим')})"))
                    state["studio"] = bool(api._studio and api._studio.evaluate_js(
                        "!!window.core?.connected && !!window.pywebview?.api && document.body.innerText.length > 100"))
                    state["mic_permission"] = api.microphone_permission()["state"]
                    state["contacts_permission"] = api.contacts_permission()["state"]
                    state["mic_permission_ui"] = bool(api._studio and api._studio.evaluate_js("document.getElementById('mac-mic-access').style.display === 'block'"))
                    state["subscription_ui"] = bool(api._studio and api._studio.evaluate_js("document.querySelectorAll('#subscription-cards [data-a=use]').length === 2 && document.querySelectorAll('#subscription-cards [data-a=model]').length === 2"))
                    if state.get("connected") and state["studio"] and state["text_mode"] and (state["mic_disabled"] or state["mic_switch"]) and state["mic_permission_ui"]:
                        break
                    time.sleep(0.1)
                # Exercise real WebKit controls with a metadata fixture, never a real subscription.
                fixture = Path(__file__).resolve().parents[1] / "tools" / "subscription_ui_smoke.js"
                if fixture.exists() and api._studio:
                    api._studio.evaluate_js(fixture.read_text())
                    until = time.monotonic() + 10
                    while time.monotonic() < until:
                        result = api._studio.evaluate_js("window.__subscriptionSmoke || {}")
                        if result.get("done"):
                            state["subscription_flow"] = result
                            break
                        time.sleep(.1)
                # Exercise the real HUD controls in both network modes without changing settings.
                api._hud.evaluate_js("""window.__hudControlsSmoke = null; (async () => {
                    const savedModels = hudModels, savedCall = core.call, savedApi = window.api;
                    const savedLocal = document.getElementById('corner-l').classList.contains('lo');
                    const visited = []; const result = {};
                    try {
                        window.api = () => ({open_settings: page => visited.push(page)});
                        setLocal(false);
                        const shield = document.getElementById('b-lo'), brain = document.getElementById('ask-model');
                        result.external_shield = !shield.hidden && shield.title.includes('разрешены') && getComputedStyle(document.getElementById('corner-l')).opacity === '1';
                        shield.click(); setLocal(true);
                        result.local_shield = !shield.hidden && shield.title.includes('запрещены');
                        setModelSettings({active:'fixture',profiles:{fixture:{model:'fixture-model',name:'Local'}}});
                        core.call = async () => ({automatic:false});
                        await refreshModelHint();
                        result.model_hint = brain.textContent.includes('fixture-model');
                        brain.click(); result.navigation = visited.join(',') === 'safety,brain';
                        hudModels.auto_select = true;
                        core.call = async () => ({automatic:true,next:null,selected:null});
                        await refreshModelHint(); result.unavailable = brain.textContent.includes('нет доступной модели');
                        window.__hudControlsSmoke = result;
                    } catch (error) {
                        window.__hudControlsSmoke = {failed:false,error:String(error)};
                    } finally {
                        window.api = savedApi; core.call = savedCall; setLocal(savedLocal);
                        setModelSettings(savedModels); refreshModelHint();
                    }
                })()""")
                until = time.monotonic() + 5
                while time.monotonic() < until:
                    hud_result = api._hud.evaluate_js('window.__hudControlsSmoke')
                    if hud_result:
                        break
                    time.sleep(.1)
                state['hud_controls'] = hud_result or {'timeout':False}
                if not all(state['hud_controls'].values()):
                    raise RuntimeError('HUD security/model controls failed: '+str(state['hud_controls']))
                api._hud.evaluate_js("document.getElementById('ask-model').click()")
                until = time.monotonic() + 5
                while time.monotonic() < until:
                    if api._studio.evaluate_js("!!document.querySelector('#p-brain.cur')"):
                        state['hud_controls']['native_models_navigation'] = True
                        break
                    time.sleep(.1)
                if not state['hud_controls'].get('native_models_navigation'):
                    raise RuntimeError('HUD did not open Models settings')
                if os.environ.get("DEWIAR_MAC_SMOKE_FEATURES"):
                    def loaded(window):
                        until = time.monotonic() + 12
                        while time.monotonic() < until:
                            if window.evaluate_js("!!window.core?.connected && !!window.pywebview?.api && document.body.innerText.length > 50"):
                                return True
                            time.sleep(0.1)
                        return False

                    api.show_capture()
                    state["capture"] = loaded(api._capture)
                    api._capture.evaluate_js("document.getElementById('t').value='Mac video acceptance idea'; document.getElementById('go').click()")
                    until = time.monotonic() + 8
                    while time.monotonic() < until:
                        if api._capture.evaluate_js("document.getElementById('done').classList.contains('on')"):
                            break
                        time.sleep(0.1)
                    idea_root = Path(os.environ["DEWIAR_WORKSPACE_DIR"]) / "Заметки"
                    state["capture_saved"] = any("Mac video acceptance idea" in p.read_text(encoding="utf-8") for p in idea_root.rglob("*.md"))
                    # Wait out the page's delayed hide before testing reopen.
                    time.sleep(1.5)
                    api.close_capture()
                    api.show_capture()
                    state["capture_reopened"] = loaded(api._capture) and api._capture_shown
                    api.close_capture()
                    api.pad_open()
                    state["pad"] = loaded(api._pad)
                    api.pad_hide()
                    api.pad_open()
                    state["pad_reopened"] = loaded(api._pad) and api.pad_state()["open"]
                    api.open_prompter()
                    state["prompter"] = loaded(api._prompter)
                    api.show_alarm({"text": "Mac video acceptance reminder", "repeat_text": "каждый день", "late": True})
                    state["alarm"] = loaded(api._alarm) and api._alarm.evaluate_js("document.getElementById('text').textContent === 'Mac video acceptance reminder' && document.getElementById('sub').textContent.includes('каждый день') && document.getElementById('kind').textContent === 'Пропущенное напоминание'")
                    api.set_zoom(1.2)
                    until = time.monotonic() + 3
                    while api._hud.width != app.SIZES["card"][0] and time.monotonic() < until:
                        time.sleep(0.1)
                    state["zoom"] = api._hud.width == app.SIZES["card"][0]
                    state["zoom_size"] = [api._hud.width, api._hud.height, list(app.SIZES["card"])]
                    api.set_zoom(0.75)
                    until = time.monotonic() + 3
                    while api._hud.width != app.SIZES["card"][0] and time.monotonic() < until:
                        time.sleep(0.1)
                    state["zoom_small"] = api._hud.width == app.SIZES["card"][0]
                state = json.dumps(state)
                Path(report).write_text(str(state), encoding="utf-8")
            finally:
                api.quit_all()
    try:
        # Keep the running Dock tile in sync with CFBundleIconFile.
        webview.start(ready, gui="cocoa", icon=str(app.ROOT / "icons/ai_help.icns"),
                      debug=bool(os.environ.get("DEWIAR_UI_DEBUG")))
    finally:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if stream:
            stream.close()
        port_file.unlink(missing_ok=True)
        held.close()
