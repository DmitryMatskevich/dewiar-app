"""Small, app-owned macOS controls for Finder visibility and idle sleep."""
from __future__ import annotations

import os
import subprocess
import sys
import threading


class MacBookControls:
    """Manage only Finder's hidden-file preference and this process's caffeinate child."""

    def __init__(self, settings, *, platform=None, popen=None, run=None, pid=None):
        self.settings = settings
        self.platform = platform or sys.platform
        self._popen = popen or subprocess.Popen
        self._run = run or subprocess.run
        self._pid = pid or os.getpid()
        self._lock = threading.RLock()
        self._sleep_process = None
        self._keep_display_awake = bool(settings.get("macbook", "keep_display_awake"))
        if self.supported and settings.get("macbook", "keep_awake"):
            self._start_sleep_prevention(self._keep_display_awake)

    @property
    def supported(self):
        return self.platform == "darwin"

    def _finder_hidden_files(self):
        if not self.supported:
            return False
        result = self._run(["/usr/bin/defaults", "read", "com.apple.finder", "AppleShowAllFiles"],
                           capture_output=True, text=True, timeout=5)
        if result.returncode:
            return False
        return result.stdout.strip().casefold() in {"1", "true", "yes"}

    def state(self):
        with self._lock:
            running = bool(self._sleep_process and self._sleep_process.poll() is None)
            return {
                "supported": self.supported,
                "show_hidden_files": self._finder_hidden_files(),
                "keep_awake": running,
                "keep_display_awake": self._keep_display_awake,
            }

    def set_hidden_files(self, enabled):
        if not isinstance(enabled, bool):
            raise ValueError("Укажите, показывать ли скрытые файлы")
        if not self.supported:
            raise RuntimeError("Настройки MacBook доступны только в приложении ai_help для macOS")
        previous = self._finder_hidden_files()
        if previous == enabled:
            return self.state()
        value = "YES" if enabled else "NO"
        try:
            self._run(["/usr/bin/defaults", "write", "com.apple.finder", "AppleShowAllFiles", "-bool", value],
                      check=True, capture_output=True, text=True, timeout=5)
            self._run(["/usr/bin/killall", "Finder"], check=True, capture_output=True, text=True, timeout=5)
        except Exception as error:  # Finder preference and refresh should change together.
            try:
                self._run(["/usr/bin/defaults", "write", "com.apple.finder", "AppleShowAllFiles", "-bool",
                           "YES" if previous else "NO"], check=True, capture_output=True, text=True, timeout=5)
                self._run(["/usr/bin/killall", "Finder"], check=True, capture_output=True, text=True, timeout=5)
            except Exception:
                pass
            raise RuntimeError("Не удалось изменить показ скрытых файлов в Finder: " + str(error)) from error
        return self.state()

    def _start_sleep_prevention(self, keep_display_awake):
        args = ["/usr/bin/caffeinate", "-i"]
        if keep_display_awake:
            args.append("-d")
        args.extend(["-w", str(self._pid)])
        self._sleep_process = self._popen(args, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          start_new_session=True)

    def set_sleep_prevention(self, enabled, keep_display_awake):
        if not isinstance(enabled, bool) or not isinstance(keep_display_awake, bool):
            raise ValueError("Проверьте настройки режима сна MacBook")
        if not self.supported:
            raise RuntimeError("Настройки MacBook доступны только в приложении ai_help для macOS")
        with self._lock:
            old_enabled = bool(self._sleep_process and self._sleep_process.poll() is None)
            old_display = self._keep_display_awake
            if enabled and old_enabled and old_display == keep_display_awake:
                return self.state()
            if enabled:
                self._stop_sleep_prevention()
                try:
                    self._start_sleep_prevention(keep_display_awake)
                except Exception:
                    # If changing the display option failed, preserve a previously active mode.
                    if old_enabled:
                        try:
                            self._start_sleep_prevention(old_display)
                        except Exception:
                            pass
                    raise
            else:
                self._stop_sleep_prevention()
            self._keep_display_awake = keep_display_awake
            return self.state()

    def _stop_sleep_prevention(self):
        process, self._sleep_process = self._sleep_process, None
        if not process:
            return
        if process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    def close(self):
        with self._lock:
            self._stop_sleep_prevention()
