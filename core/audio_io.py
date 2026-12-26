"""Звук: эхоподавление (EchoCancel), микрофон (Capture), воспроизведение (Player), сигналы (tone, alarm_tone).

Linux: слушаем не сырой микрофон, а виртуальный dewiar_mic с эхоподавлением WebRTC (module-echo-cancel в
PipeWire/PulseAudio), а голос играем в парный dewiar_out. Система знает, что звучит из колонок, и вычитает это из
микрофона — ассистент не слышит сам себя, и его можно перебить. Модуль живёт только на время работы.
Без эхоподавления (и всегда в Windows) — полудуплекс: пока ассистент говорит, микрофон не слушаем.
Способы доступа к звуку (_backend): libpulse (pulse.py) → утилиты parec/pacat → sounddevice; кадры — 16 кГц int16.
"""

import logging
import math
import os
import sys
import shutil
import subprocess
import queue
import threading
import time
import wave

import numpy as np

import pulse

log = logging.getLogger("dewiar.audio")

RATE = 16000
FRAME = 512                         # 32 мс — родной размер кадра Silero VAD
AEC_SOURCE = "dewiar_mic"
AEC_SINK = "dewiar_out"
# Аналоговая АРУ WebRTC сама крутит громкость микрофона в системе и часто опускает её до 30 % —
# ассистент перестаёт слышать имя. Выключаем её, оставляя мягкое цифровое усиление тихой речи.
AEC_ARGS = 'aec_args="analog_gain_control=0 digital_gain_control=1"'


def _run(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)


WIN = os.name == "nt"
MAC = sys.platform == "darwin"


def _backend():
    """libpulse напрямую (есть в любой Ubuntu) → утилиты pulseaudio-utils → sounddevice (Windows)."""
    forced = os.environ.get("DEWIAR_AUDIO_BACKEND", "")
    if forced:
        return forced
    if WIN or MAC:                      # macOS: PulseAudio из Homebrew бывает наполовину (пакет 20.10: «dlopen libpulse.so.0») —
        return "sounddevice"            # CoreAudio через sounddevice надёжнее
    if pulse.available():
        return "libpulse"
    return "cli" if shutil.which("parec") and shutil.which("pacat") else "sounddevice"


def _pulsectl_ok():
    """Управлять устройствами через pulsectl, а не pactl: есть пакет и способ доступа не переопределён вручную."""
    if WIN or MAC:
        return False
    try:
        import pulsectl  # noqa: F401
        return os.environ.get("DEWIAR_AUDIO_BACKEND", "libpulse") == "libpulse"
    except ImportError:
        return False


# PortAudio snapshots attached devices during initialization. A newly connected device may stay hidden, and a
# removed device index can fail to open. sd_refresh rereads the snapshot only when all our PortAudio streams close.
_SD_LOCK, _SD_OPEN, _SD_AT = threading.RLock(), [0], [0.0]
_SD_REFRESH_REQUESTED = threading.Event()
_SD_REFRESH_DONE = threading.Event()


def _sd_open(n):
    with _SD_LOCK:
        _SD_OPEN[0] = max(0, _SD_OPEN[0] + n)
    if n < 0 and MAC and _SD_REFRESH_REQUESTED.is_set():
        _sd_refresh_after_stream_close()


def sd_refresh(force=False):
    """Перечитать устройства PortAudio. -> True, если перечитали. Не чаще раза в 3 с и только без открытых потоков:
    Pa_Terminate оборвал бы их."""
    import sounddevice as sd
    with _SD_LOCK:
        if _SD_OPEN[0] or (not force and time.monotonic() - _SD_AT[0] < 3):
            return False
        try:
            sd._terminate()
            sd._initialize()
        except Exception as e:  # noqa: BLE001
            log.warning("Список звуковых устройств не обновлён: %s", e)
            return False
        _SD_AT[0] = time.monotonic()
        return True


def _sd_refresh_after_stream_close():
    """Complete a macOS device rescan requested by the microphone picker after capture closes."""
    if not MAC or not _SD_REFRESH_REQUESTED.is_set():
        return False
    refreshed = False
    try:
        refreshed = sd_refresh(force=True)
    except Exception as e:  # noqa: BLE001 — device enumeration must not terminate the audio loop
        log.warning("Не удалось перечитать CoreAudio: %s", e)
    finally:
        with _SD_LOCK:
            still_active = _SD_OPEN[0] > 0
        # A TTS output stream may outlive capture briefly. Keep the request pending;
        # _sd_open(-1) retries when that final PortAudio stream closes.
        if refreshed or not still_active:
            _SD_REFRESH_REQUESTED.clear()
            _SD_REFRESH_DONE.set()
    return refreshed


def refresh_devices(restart_event=None, timeout=4.0):
    """Refresh CoreAudio's PortAudio snapshot without terminating an active capture stream.

    macOS caches CoreAudio devices when PortAudio initializes. When ai_help is already
    listening, ask its audio loop to close the stream, refresh the snapshot, then reopen it.
    """
    if not MAC:
        return list_devices()
    with _SD_LOCK:
        active = _SD_OPEN[0] > 0
    if not active:
        try:
            if sd_refresh(force=True):
                return list_devices()
        except Exception as e:  # noqa: BLE001 — keep the selector usable if enumeration fails
            log.warning("Список CoreAudio не обновлён: %s", e)
            return list_devices()
        # A capture/output stream may have opened between the check and the rescan.
        with _SD_LOCK:
            active = _SD_OPEN[0] > 0
        if not active:
            return list_devices()
    if restart_event is None:
        log.warning("Не удалось обновить CoreAudio: активный поток захвата нельзя безопасно перезапустить")
        return list_devices()
    _SD_REFRESH_DONE.clear()
    _SD_REFRESH_REQUESTED.set()
    restart_event.set()
    if not _SD_REFRESH_DONE.wait(max(0.1, float(timeout))):
        log.warning("Перечитывание CoreAudio не завершилось за %.1f с; показан текущий список устройств", timeout)
    return list_devices()


def _sd_devices():
    """Windows: устройства одного звукового API, чтобы не показывать дубли из разных API.
    На macOS и Linux оставляем устройства всех API: CoreAudio меняет доступность входов при смене конфигурации."""
    import sounddevice as sd
    devs = sd.query_devices()
    api = None
    if WIN:
        try:
            api = devs[sd.default.device[0]]["hostapi"] if sd.default.device[0] >= 0 else 0
        except Exception:  # noqa: BLE001
            api = 0
    out = []
    for i, d in enumerate(devs):
        if api is not None and d["hostapi"] != api:
            continue
        name = d["name"].strip()
        if d["max_input_channels"] > 0:
            out.append({"name": name, "description": name, "kind": "source", "index": i})
        if d["max_output_channels"] > 0:
            out.append({"name": name, "description": name, "kind": "sink", "index": i})
    return out


def _sd_index(name, kind):
    """Имя из настроек → номер устройства (None — по умолчанию)."""
    if not name:
        return None
    try:
        for d in _sd_devices():
            if d["kind"] == kind and d["name"] == name:
                return d["index"]
    except Exception:  # noqa: BLE001
        pass
    log.warning("Устройство «%s» не найдено — беру устройство по умолчанию", name)
    return None


def _sd_loopback_index():
    """Найти виртуальный вход, в который можно направить звук с macOS.

    CoreAudio не предоставляет монитор выхода как обычный input. Поэтому на Mac
    запись системного звука разрешена только через явно установленный виртуальный
    драйвер (BlackHole, Loopback, Soundflower и совместимые). Никогда не выбираем
    микрофон по умолчанию как запасной вариант: это было бы незаметной записью голоса.
    """
    if not MAC:
        return None, ""
    words = ("blackhole", "loopback", "soundflower", "background music", "vb-cable",
             "virtual audio", "virtual input")
    try:
        import sounddevice as sd
        candidates = []
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) <= 0:
                continue
            name = str(d.get("name", "")).strip()
            low = name.casefold()
            if any(w in low for w in words):
                # Предпочитаем стерео-вход и короткие понятные имена.
                candidates.append((0 if "blackhole" in low else 1, -int(d.get("max_input_channels", 0)), name, i))
        if candidates:
            candidates.sort()
            _, _, name, i = candidates[0]
            return i, name
    except Exception as e:  # noqa: BLE001 — sounddevice может быть не установлен на сервере
        log.info("Виртуальный вход macOS не проверен: %s", e)
    return None, ""


def list_devices():
    """-> [{"name", "description", "kind": "source" | "sink"}] — микрофоны и выходы, без наших dewiar_* и мониторов."""
    if WIN or MAC:
        try:
            sd_refresh()                        # подключили микрофон после запуска — студия его увидит
            with _SD_LOCK:
                return [{k: d[k] for k in ("name", "description", "kind")} for d in _sd_devices()]
        except Exception as e:  # noqa: BLE001
            log.warning("Список звуковых устройств не получен: %s", e)
            return []
    if _pulsectl_ok():
        try:
            return pulse.list_devices()
        except Exception as e:  # noqa: BLE001
            log.warning("Список устройств через libpulse не получен: %s", e)
    out = []
    for kind in ("sources", "sinks"):
        code, text, _ = _run(["pactl", "list", kind])
        if code:
            continue
        name = None
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("Name:"):
                name = s.split(":", 1)[1].strip()
            elif s.startswith("Description:") and name:
                desc = s.split(":", 1)[1].strip()
                is_monitor = name.endswith(".monitor")
                if not name.startswith("dewiar_") and not is_monitor:
                    out.append({"name": name, "description": desc, "kind": kind[:-1]})
                name = None
    return out


class EchoCancel:
    """Загрузка и выгрузка module-echo-cancel. setup() -> True, если эхоподавление работает (своё или оставшееся
    от прошлого запуска, если тот завершился аварийно); False — работаем в полудуплексе."""

    def __init__(self):
        self.module_id = None
        self.active = False

    def setup(self, source_master="", sink_master=""):
        if WIN or MAC:
            if not getattr(EchoCancel, "_said", False):     # один раз, а не при каждом переподключении микрофона
                log.info("Системного эхоподавления нет — пока ассистент говорит, микрофон не слушаем "
                         "(в наушниках включите «Я в наушниках»)")
                EchoCancel._said = True
            return False
        if _pulsectl_ok():
            try:
                if pulse.has_source(AEC_SOURCE):
                    log.info("Эхоподавление уже загружено (остался модуль от прошлого запуска) — использую его")
                    self.active = True
                    return True
                args = (f"aec_method=webrtc source_name={AEC_SOURCE} sink_name={AEC_SINK} "
                        "source_properties=device.description=ai_help-mic sink_properties=device.description=ai_help-voice")
                if source_master:
                    args += f" source_master={source_master}"
                if sink_master:
                    args += f" sink_master={sink_master}"
                try:
                    self.module_id = str(pulse.load_module("module-echo-cancel", args + " " + AEC_ARGS))
                except Exception:  # noqa: BLE001 — сервер не понял настройки усиления (AEC_ARGS): загружаем без них
                    self.module_id = str(pulse.load_module("module-echo-cancel", args))
                self.active = True
                log.info("Эхоподавление WebRTC включено (модуль %s)", self.module_id)
                return True
            except Exception as e:  # noqa: BLE001
                log.warning("Не удалось включить эхоподавление (%s) — работаю в полудуплексе", e)
                return False
        if not shutil.which("pactl"):
            log.warning("Нет pactl (pulseaudio-utils) — работаю без эхоподавления")
            return False
        code, text, _ = _run(["pactl", "list", "short", "sources"])
        if code == 0 and AEC_SOURCE in text:
            log.info("Эхоподавление уже загружено (остался модуль от прошлого запуска) — использую его")
            self.active = True
            return True
        args = ["pactl", "load-module", "module-echo-cancel", "aec_method=webrtc",
                f"source_name={AEC_SOURCE}", f"sink_name={AEC_SINK}",
                "source_properties=device.description=ai_help-микрофон",
                "sink_properties=device.description=ai_help-голос"]
        if source_master:
            args.append(f"source_master={source_master}")
        if sink_master:
            args.append(f"sink_master={sink_master}")
        code, text, err = _run(args + [AEC_ARGS], timeout=10)
        if code != 0:
            code, text, err = _run(args, timeout=10)
        if code != 0:
            log.warning("Не удалось включить эхоподавление (%s) — работаю в полудуплексе", err or text)
            return False
        self.module_id = text.strip()
        self.active = True
        log.info("Эхоподавление WebRTC включено (модуль %s)", self.module_id)
        return True

    def teardown(self):
        if self.module_id:
            try:
                if _pulsectl_ok():
                    pulse.unload_module(self.module_id)
                else:
                    _run(["pactl", "unload-module", self.module_id])
            except Exception as e:  # noqa: BLE001
                log.warning("Модуль эхоподавления не выгружен: %s", e)
            log.info("Эхоподавление выключено")
        self.module_id, self.active = None, False


class Capture:
    """Поток кадров int16 по 512 сэмплов 16 кГц. Источник — libpulse напрямую, запасные —
    parec и sounddevice, для тестов — WAV-файл."""

    def __init__(self, device="", wav_path=None, realtime=True, strict_device=False, channels=1):
        self.device, self.wav_path, self.realtime, self.strict_device = device, wav_path, realtime, strict_device
        self.channels = channels
        self.overflows = 0
        self.dropped_frames = 0
        self.proc = None
        self.stream = None
        self._sd_q = None
        self.pa = None
        self._pa_lock = threading.Lock()

    def open(self):
        if self.wav_path:
            w = wave.open(str(self.wav_path), "rb")
            assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
            self._wav = w
            self._t0 = time.monotonic()
            self._n = 0
            return "файл " + str(self.wav_path)
        backend = _backend()
        if backend == "libpulse":
            try:
                self.pa = pulse.SimpleStream(RATE, True, device=self.device, name="ai_help: слушаю", latency_ms=30)
                return self.device or "микрофон по умолчанию"
            except (OSError, pulse.PulseError) as e:
                log.warning("libpulse: микрофон не открылся (%s), пробую запасные способы", e)
                if self.device:                 # выбранный микрофон не подменяем другим — ошибку видно в окне
                    raise
        if backend in ("libpulse", "cli") and shutil.which("parec"):
            cmd = ["parec", "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1",
                   "--latency-msec=30", "--client-name=ai_help"]
            if self.device:
                cmd.append(f"--device={self.device}")
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
            return self.device or "микрофон по умолчанию"
        import queue
        import sounddevice as sd
        self._sd_q = queue.Queue(maxsize=200)

        def cb(data, frames, timing, status):
            if status:
                self.overflows += 1
            raw = bytes(data)
            if self.channels > 1:
                samples = np.frombuffer(raw, dtype=np.int16).reshape(-1, self.channels)
                raw = samples.astype(np.int32).mean(axis=1).astype(np.int16).tobytes()
            try:
                self._sd_q.put_nowait(raw)
            except queue.Full:                  # ядро не успевает — старый кадр не нужен
                self.dropped_frames += 1
        mk = lambda i: sd.RawInputStream(samplerate=RATE, blocksize=FRAME, channels=self.channels, dtype="int16", callback=cb, device=i)
        label = self.device or "микрофон по умолчанию"
        with _SD_LOCK:
            try:
                self.stream = mk(_sd_index(self.device, "source"))
            except sd.PortAudioError as e:     # номер устарел (микрофон отключили, переподключили) — перечитать список
                log.warning("Микрофон не открылся (%s) — перечитываю список устройств", e)
                sd_refresh(force=True)
                idx = _sd_index(self.device, "source")
                try:
                    self.stream = mk(idx)
                except sd.PortAudioError:
                    if idx is None:
                        raise
                    if self.strict_device:
                        raise
                    log.warning("«%s» недоступен — беру микрофон по умолчанию", self.device)
                    self.stream = mk(None)
                    label = "микрофон по умолчанию (выбранный недоступен)"
            self.stream.start()
            _sd_open(1)
        return label

    def read(self) -> bytes:
        """Блокирующее чтение одного кадра. b"" — источник закончился/упал."""
        need = FRAME * 2
        if self.wav_path:
            data = self._wav.readframes(FRAME)
            if len(data) < need:
                return b""
            self._n += FRAME
            if self.realtime:
                lag = self._t0 + self._n / RATE - time.monotonic()
                if lag > 0:
                    time.sleep(lag)
            return data
        if self.pa is not None:
            with self._pa_lock:
                if self.pa is None:
                    return b""
                try:
                    return self.pa.read(need)
                except pulse.PulseError as e:
                    log.warning("libpulse: %s", e)
                    return b""
        if self.proc:
            buf = b""
            while len(buf) < need:
                chunk = self.proc.stdout.read(need - len(buf))
                if not chunk:
                    return b""
                buf += chunk
            return buf
        import queue
        try:
            return self._sd_q.get(timeout=2)
        except queue.Empty:                     # микрофон отключили — пусть ядро переоткроет
            log.warning("Микрофон молчит больше 2 секунд")
            return b""

    def close(self):
        if self.pa is not None:
            with self._pa_lock:          # ждём конца текущего чтения (≤ 32 мс)
                pa, self.pa = self.pa, None
                if pa:
                    pa.close()
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None
        if self.stream:
            s, self.stream = self.stream, None
            try:
                s.stop()
                s.close()
            finally:
                _sd_open(-1)


def audio_tap_path():
    """Путь к native-хелперу ai_help-audio-tap (Core Audio Process Tap) или "" если его нет.

    Порядок: DEWIAR_AUDIO_TAP → внутри собранного .app → native/macos/bin в исходниках.
    """
    from pathlib import Path
    candidates = []
    if os.environ.get("DEWIAR_AUDIO_TAP"):
        candidates.append(Path(os.environ["DEWIAR_AUDIO_TAP"]))
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates += [base / "native" / "ai_help-audio-tap", Path(sys.executable).parent / "ai_help-audio-tap"]
    candidates.append(Path(__file__).resolve().parent.parent / "native" / "macos" / "bin" / "ai_help-audio-tap")
    for p in candidates:
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return ""


def _macos_at_least(major, minor):
    import platform
    try:
        parts = [int(x) for x in (platform.mac_ver()[0] or "0").split(".")[:2]] + [0]
        return (parts[0], parts[1]) >= (major, minor)
    except ValueError:
        return False


def audio_tap_supported():
    """Можно ли записывать звук приложений без BlackHole (macOS 14.2+ и собранный хелпер)."""
    if os.environ.get("DEWIAR_AUDIO_TAP"):
        return bool(audio_tap_path())             # явный хелпер (в том числе тестовый) — без проверки версии
    return MAC and _macos_at_least(14, 2) and bool(audio_tap_path())


def list_audio_apps(timeout=5):
    """Приложения, подключённые к звуку: [{bundle, name, playing, pids}] — для выбора «чей звук писать»."""
    import json
    exe = audio_tap_path()
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--list"], capture_output=True, text=True, timeout=timeout)
        rows = json.loads(r.stdout or "[]")
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        log.info("Список приложений со звуком не получен: %s", e)
        return []


class TapCapture:
    """Звук приложений macOS через ai_help-audio-tap: те же кадры, что у Capture (512 сэмплов 16 кГц int16).

    Хелпер отдаёт поток строго по часам (тишина — нулями), сам пересоздаёт tap при смене
    наушников/колонок и процессов звонка и пишет состояние JSON-строками в stderr.
    target: "all" — весь звук системы, кроме ai_help; иначе bundle id через запятую.
    """

    def __init__(self, target="all", exe=None, exclude_pids=None):
        import collections
        self.target = str(target or "all")
        self.exe = exe or audio_tap_path()
        self.exclude_pids = list(exclude_pids or [os.getpid()])
        self.proc = None
        self.state = ""
        self.status = ""
        self.warning = ""
        self.error = ""
        self.rate = 16000
        self.channels = 1
        self.events = collections.deque(maxlen=50)
        self._ready = threading.Event()

    def _stderr(self, proc):
        import json
        for raw in iter(proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                ev = {"ev": "log", "text": line}
            self.events.append(ev)
            kind = ev.get("ev")
            # Current macOS helper emits the negotiated stream as `tap`
            # (older builds used a separate `ready` event).  Both mean that
            # stdout can be consumed; otherwise open() waits the full 60 s.
            if kind in ("ready", "tap"):
                self._ready.set()
            if kind == "tap":
                # `tap` describes the native format of the selected process
                # (often 48 kHz/stereo). The helper resamples and downmixes
                # before writing stdout; the recorder must keep the negotiated
                # output format from the `ready` event (16 kHz/mono). Using
                # the input format here makes a 16 kHz stream play 3x fast.
                pass
            elif kind == "ready":
                try:
                    self.rate = int(ev.get("rate") or self.rate)
                    self.channels = int(ev.get("channels") or self.channels)
                except (TypeError, ValueError):
                    pass
            elif kind == "status":
                self.status, self.state = str(ev.get("text") or ""), str(ev.get("state") or "")
            elif kind == "warning":
                self.warning = str(ev.get("text") or "")
            elif kind == "error":
                self.error = str(ev.get("text") or "")
            log.info("audio-tap: %s", ev.get("text") or ev)

    def open(self):
        if not self.exe:
            raise RuntimeError("нет хелпера ai_help-audio-tap — соберите его: tools/build_audio_tap.sh")
        cmd = [self.exe, "--capture", self.target]
        for pid in self.exclude_pids:
            cmd += ["--exclude-pid", str(pid)]
        env = dict(os.environ)
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=0, env=env, start_new_session=True)
        self._ready.clear()
        threading.Thread(target=self._stderr, args=(self.proc,), name="audio-tap-log", daemon=True).start()
        # Первый запуск может ждать ответа в системном окне. Не уничтожать
        # helper через пять секунд, пока пользователь ещё читает запрос macOS.
        deadline = time.monotonic() + 60
        while not self._ready.wait(0.05):
            proc = self.proc
            if proc is None:
                raise RuntimeError("Подключение источника записи остановлено")
            if proc.poll() is not None or time.monotonic() > deadline:
                code = proc.poll()
                self.close()
                raise RuntimeError(self.error or f"хелпер записи звука не запустился (код {code})")
        what = "звук системы (кроме ai_help)" if self.target == "all" else "звук приложения " + self.target
        return what + " через Core Audio"

    def read(self) -> bytes:
        """Return the legacy 16 kHz/mono-sized chunk expected by STT callers."""
        return self._read_bytes(FRAME * 2)

    def read_native(self) -> bytes:
        """Return one native helper frame without discarding channels/rate."""
        return self._read_bytes(max(1, FRAME * int(self.channels or 1) * 2))

    def _read_bytes(self, need: int) -> bytes:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return b""
        buf = b""
        import select
        deadline = time.monotonic() + 2
        while len(buf) < need:
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([proc.stdout], [], [], remaining)[0]:
                    return b""
                chunk = os.read(proc.stdout.fileno(), need - len(buf))
            except (OSError, ValueError):
                return b""
            if not chunk:
                return b""
            buf += chunk
        return buf

    def close(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        import signal
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=2)
        except OSError:
            pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass


class LoopbackCapture:
    """Звук компьютера — то, что играет в колонках или наушниках (голос собеседника в онлайн-встрече), для суфлёра
    (core/prompter.py). Те же кадры, что у Capture: 512 сэмплов 16 кГц int16. Linux — монитор устройства вывода по
    умолчанию (@DEFAULT_MONITOR@ в PulseAudio/PipeWire) через Capture; Windows — WASAPI loopback (библиотека soundcard);
    macOS — установленный виртуальный вход BlackHole/Loopback/Soundflower; для проверок — WAV-файл (wav_path).
    open() -> что слушаем; нет способа — RuntimeError с понятным текстом."""

    def __init__(self, wav_path=None, backend="auto", tap_target="all"):
        self.wav_path = wav_path
        self.backend = str(backend or "auto").lower()      # auto | tap | blackhole
        self.tap_target = tap_target or "all"
        self.kind = ""                                     # tap | blackhole | monitor | wasapi | file
        self._cap = None
        self._rec = None
        self._ctx = None

    @property
    def warning(self):
        """Предупреждение хелпера tap (например, нули из-за отсутствия разрешения)."""
        return getattr(self._cap, "warning", "") if self.kind == "tap" else ""

    def _use_tap(self):
        if self.backend not in ("auto", "tap"):
            return False
        return audio_tap_supported() and (MAC or bool(os.environ.get("DEWIAR_AUDIO_TAP")))

    def probe(self):
        """Проверить источник без записи: для tap — хелпер на месте и отвечает (без запроса разрешения),
        для BlackHole — открыть и закрыть вход."""
        if self.wav_path:
            return "файл " + str(self.wav_path)
        if self.backend == "tap" and not self._use_tap():
            raise RuntimeError("Core Audio недоступен: нужен Mac с поддерживаемой macOS и собранный хелпер записи")
        if self._use_tap():
            exe = audio_tap_path()
            try:
                subprocess.run([exe, "--list"], capture_output=True, timeout=5, check=True)
            except (OSError, subprocess.SubprocessError) as e:
                if self.backend == "tap":
                    raise RuntimeError(f"хелпер записи звука не отвечает: {e}") from e
            else:
                return "звук приложений через Core Audio (без BlackHole)"
        try:
            return self.open()
        finally:
            self.close()

    def open(self):
        if self.backend == "tap" and not self._use_tap():
            raise RuntimeError("Core Audio недоступен: соберите хелпер записи или выберите автоматический способ")
        if self.wav_path:
            self._cap = Capture(device="", wav_path=self.wav_path)
            self.kind = "file"
            got = self._cap.open()
            return got
        if self._use_tap():
            cap = TapCapture(self.tap_target)
            try:
                desc = cap.open()
                self._cap, self.kind = cap, "tap"
                return desc
            except Exception as e:  # noqa: BLE001 — запасной путь BlackHole
                if self.backend == "tap":
                    raise
                log.warning("Core Audio tap не запустился (%s) — пробую BlackHole/Loopback", e)
        if MAC:
            _, name = _sd_loopback_index()
            if not name:
                hint = "" if audio_tap_path() else (
                    " (или на macOS 14.2+ соберите хелпер tools/build_audio_tap.sh — тогда BlackHole не нужен)")
                raise RuntimeError("на Mac нет виртуального входа для системного звука — установите BlackHole 2ch или Loopback" + hint)
            self._cap = Capture(device=name, strict_device=True, channels=2)
            self._cap.open()
            self.kind = "blackhole"
            return "системный звук через " + name
        if os.name != "nt":
            self._cap = Capture(device="@DEFAULT_MONITOR@")
            self._cap.open()
            self.kind = "monitor"
            return "звук компьютера"
        try:
            import soundcard as sc
        except Exception as e:  # noqa: BLE001
            raise RuntimeError("для звука компьютера нужна библиотека soundcard — обновите ai_help") from e
        spk = sc.default_speaker()
        mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
        self._ctx = mic.recorder(samplerate=RATE, channels=1, blocksize=FRAME)
        self._rec = self._ctx.__enter__()
        self.kind = "wasapi"
        return "звук компьютера: " + spk.name

    def read(self) -> bytes:
        if self._cap is not None:
            return self._cap.read()
        if self._rec is None:
            return b""
        try:
            a = self._rec.record(numframes=FRAME)
        except Exception as e:  # noqa: BLE001 — устройство вывода сменили или отключили
            log.warning("Звук компьютера: %s", e)
            return b""
        a = np.asarray(a, dtype=np.float32).reshape(-1)
        return (np.clip(a, -1.0, 1.0) * 32767).astype(np.int16).tobytes()

    def close(self):
        if self._cap is not None:
            self._cap.close()
            self._cap = None
        if self._ctx is not None:
            try:
                self._ctx.__exit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass
            self._ctx = self._rec = None


class AudioOutError(Exception):
    """Вывод звука не открылся: нет устройства, занято, выключено."""


class Player:
    """Воспроизведение PCM s16le mono с мгновенной остановкой: start(rate) → write()… → finish(); stop() — из
    другого потока. Пишем с опережением не больше AHEAD — поэтому «стоп» срабатывает сразу, а уровень громкости
    для анимации (on_level) совпадает со звуком. null=True — без звука, куски копятся в captured
    (тесты, запуск с --null-audio)."""

    AHEAD = 0.25
    LEAD = 0.25          # тишина перед ответом: устройство вывода (и эхоподавление) «просыпается» на первых долях секунды —
                         # без неё пропадала первая буква («Я Лира» звучало «лира», отзыв 17.10)

    def __init__(self, device="", on_level=None, null=False):
        self.device, self.on_level, self.null = device, on_level, null
        self.proc = None
        self.rate = 22050
        self._lock = threading.Lock()
        self._stopped = False
        self._t0 = 0.0
        self._written = 0
        self.captured = []           # для тестов (null=True)
        self.gain = 1.0              # приглушить, пока пользователь начинает говорить поверх ответа

    def start(self, rate):
        with self._lock:
            self._kill()
            self.rate, self._stopped, self.gain = rate, False, 1.0
            self._t0, self._written = time.monotonic(), 0
            self._lead = 0 if self.null else int(rate * self.LEAD) * 2
            if self.null:
                return
            backend = _backend()
            if backend == "libpulse":
                try:
                    self.proc = _PulseOut(rate, self.device)
                    return
                except (OSError, pulse.PulseError) as e:
                    log.warning("libpulse: вывод звука не открылся (%s), пробую запасные способы", e)
            if backend in ("libpulse", "cli") and shutil.which("pacat"):
                cmd = ["pacat", "--playback", "--raw", "--format=s16le", f"--rate={rate}", "--channels=1",
                       "--latency-msec=80", "--client-name=ai_help"]
                if self.device:
                    cmd.append(f"--device={self.device}")
                self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
            else:
                try:
                    import sounddevice as sd
                    with _SD_LOCK:
                        index = _sd_index(self.device, "sink")
                        # CoreAudio devices may reject TTS/pitch rates (e.g. 22050/23152 Hz),
                        # especially while their microphone is already open.
                        self._output_rate = int(sd.query_devices(index, "output")["default_samplerate"]) if MAC else rate
                        self._resample_state = None
                        self.proc = sd.RawOutputStream(samplerate=self._output_rate, channels=1, dtype="int16",
                                                       device=index)
                        self.proc.start()
                        _sd_open(1)
                except Exception as e:  # noqa: BLE001 — PortAudioError, нет библиотеки: нет устройства вывода или оно занято
                    self.proc = None
                    raise AudioOutError(f"вывод звука не открылся (нет устройства или оно занято): {e}") from e

    def write(self, pcm: bytes) -> bool:
        """Пишет кусками по 40 мс, выдерживая опережение AHEAD. -> False — остановлено (перебили) или вывод упал."""
        step = int(self.rate * 0.04) * 2
        if getattr(self, "_lead", 0):
            pcm, self._lead = b"\x00" * self._lead + pcm, 0
        for i in range(0, len(pcm), step):
            if self._stopped:
                return False
            chunk = pcm[i:i + step]
            if self.gain != 1.0:
                chunk = (np.frombuffer(chunk, dtype=np.int16).astype(np.float32) * self.gain).astype(np.int16).tobytes()
            ahead = self._t0 + self._written / self.rate - time.monotonic()
            if ahead > self.AHEAD:
                time.sleep(ahead - self.AHEAD)
            if self._written == 0 or ahead < 0:
                # догоняем реальное время (после паузы между фразами)
                self._t0 = time.monotonic() - self._written / self.rate
            try:
                if self.null:
                    self.captured.append(chunk)
                elif hasattr(self.proc, "stdin"):
                    self.proc.stdin.write(chunk)
                    self.proc.stdin.flush()
                else:
                    output = chunk
                    if MAC and getattr(self, "_output_rate", self.rate) != self.rate:
                        import audioop
                        output, self._resample_state = audioop.ratecv(chunk, 2, 1, int(self.rate),
                                                                     self._output_rate, self._resample_state)
                    self.proc.write(output)
            except (BrokenPipeError, OSError, AttributeError):   # AttributeError: stop() обнулил self.proc на ходу
                return False
            self._written += len(chunk) // 2
            if self.on_level:
                a = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
                self.on_level(min(1.0, float(np.sqrt(np.mean(a * a))) / 6000.0) if a.size else 0.0)
        return not self._stopped

    def finish(self):
        """Дождаться, пока доиграет хвост (и буфер сервера или звуковой карты, не дольше 1.5 с), и закрыть вывод."""
        rest = self._t0 + self._written / self.rate - time.monotonic()
        end = time.monotonic() + max(0.0, rest) + 0.15
        while time.monotonic() < end and not self._stopped:
            time.sleep(0.03)
        lat = 0.0
        if isinstance(self.proc, _PulseOut):          # хвост ещё в буфере сервера — доиграть
            lat = self.proc.latency()
        elif self.proc is not None and hasattr(self.proc, "latency") and not hasattr(self.proc, "stdin"):
            try:
                lat = float(self.proc.latency)        # sounddevice: буфер звуковой карты
            except (TypeError, ValueError):
                lat = 0.0
        if lat:
            end = time.monotonic() + min(1.5, lat)
            while time.monotonic() < end and not self._stopped:
                time.sleep(0.03)
        with self._lock:
            self._kill()
        if self.on_level:
            self.on_level(0.0)

    def stop(self):
        self._stopped = True
        with self._lock:
            self._kill()
        if self.on_level:
            self.on_level(0.0)

    def _kill(self):
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            if isinstance(p, _PulseOut):
                p.close()
            elif hasattr(p, "stdin"):
                p.kill()
                p.wait(timeout=2)
            else:
                try:
                    p.abort()
                    p.close()
                finally:
                    _sd_open(-1)
        except Exception:  # noqa: BLE001
            pass


class _PulseOut:
    """Выход через libpulse. Запись и закрытие — под одним замком: libpulse-simple не потокобезопасен,
    а «стоп» приходит из другого потока."""

    def __init__(self, rate, device):
        # Буфер сервера (2×200 мс) больше, чем Player пишет наперёд (0.25 с), — запись никогда не
        # блокируется, поэтому «стоп» из другого потока не ждёт; незвучавший хвост сбрасывается при закрытии.
        self.s = pulse.SimpleStream(rate, False, device=device, name="ai_help: голос", latency_ms=200)
        self.lock = threading.Lock()

    def write(self, data):
        with self.lock:
            if self.s is None:
                raise OSError("закрыт")
            self.s.write(data)

    def latency(self):
        with self.lock:
            try:
                return self.s.latency() if self.s is not None else 0.0
            except Exception:  # noqa: BLE001
                return 0.0

    def close(self):
        with self.lock:
            s, self.s = self.s, None
        if s:
            s.close()           # незвучавший хвост сбрасывается сервером


def _fm_note(out, rate, start, f, dur, amp, ratio=3.5, index=2.2, decay=0.55, glide=0.0):
    """FM-колокол (как в tools/alarm_sounds.py): стеклянно-металлический тембр фирменного мотива."""
    i0 = int(rate * start)
    n = min(int(rate * dur), len(out) - i0)
    if n <= 0:
        return
    t = np.arange(n) / rate
    env = np.minimum(1, t / 0.003) * np.exp(-t / decay)
    ff = f * (1 - glide * np.exp(-t / 0.035))
    ph = 2 * math.pi * np.cumsum(ff) / rate
    out[i0:i0 + n] += (amp * env * np.sin(ph + index * np.exp(-t / (decay * 0.35)) * np.sin(ph * ratio))).astype(np.float32)


def _room(x, rate, seconds=1.4, decay=0.5, wet=0.24):
    """Мягкий «зал» без scipy: свёртка с затухающим шумом через FFT."""
    n = int(rate * seconds)
    rng = np.random.default_rng(7)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / rate / decay)
    ir = np.convolve(ir, np.ones(4) / 4, mode="same")              # чуть темнее
    ir /= np.sqrt(np.sum(ir ** 2))
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return ((1 - wet) * x + wet * 0.9 * y).astype(np.float32)


def signature_tone(rate=22050):
    """«Фирменный» звонок ai_help — тот же мотив, что на телефоне (android/res/raw/alarm_signature.ogg):
    вверх на квинту, мягко вниз на терцию, искра; затем ответ выше."""
    hz = {"G5": 783.99, "D6": 1174.66, "B5": 987.77, "D7": 2349.32, "G6": 1567.98}
    out = np.zeros(int(rate * 3.4), dtype=np.float32)
    for st, nt, a, g in [(0.04, "G5", 0.7, 0.03), (0.2, "D6", 0.75, 0.02), (0.42, "B5", 0.65, 0.0)]:
        _fm_note(out, rate, st, hz[nt], 1.8, a, glide=g)
    _fm_note(out, rate, 0.62, hz["D7"], 1.0, 0.18, ratio=2.0, index=1.2, decay=0.35)
    for st, nt, a, g in [(1.55, "G5", 0.5, 0.03), (1.71, "D6", 0.55, 0.02), (1.93, "G6", 0.5, 0.0)]:
        _fm_note(out, rate, st, hz[nt], 1.4, a, glide=g)
    out = _room(out, rate)
    f = int(rate * 0.25)
    out[-f:] *= np.linspace(1, 0, f) ** 2
    out = out / max(1e-6, float(np.max(np.abs(out)))) * 0.6
    return (out * 32767).astype(np.int16).tobytes()


BRAND_SOUNDS = ("struna", "chasha", "kolodec", "hor", "glubina")     # data/sounds/alarm_*.wav (tools/brand_sounds.py)


def _wav_tone(name, rate):
    """Готовый звонок из data/sounds (моно 16 бит); другая частота — пересчёт линейной интерполяцией. Нет файла — None."""
    import wave
    from settings import DATA_DIR
    p = DATA_DIR / "sounds" / f"alarm_{name}.wav"
    try:
        with wave.open(str(p), "rb") as w:
            sr, ch, data = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    except (OSError, EOFError, wave.Error):
        return None
    a = np.frombuffer(data, dtype=np.int16).astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != rate:
        n = int(len(a) * rate / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
    return np.clip(a, -32768, 32767).astype(np.int16).tobytes()


def alarm_tone(style="bells", rate=22050) -> bytes:
    """Звонок будильника: signature — фирменный «Струна» (24.10, data/sounds/alarm_struna.wav); chasha, kolodec, hor,
    glubina — коллекция; motif — прежний фирменный мотив (signature_tone); bells/soft/classic — синтез ниже."""
    if style == "signature" or style in BRAND_SOUNDS:
        pcm = _wav_tone("struna" if style == "signature" else style, rate)
        if pcm:
            return pcm
        return signature_tone(rate)
    if style == "motif":
        return signature_tone(rate)
    pats = {"bells": [(1046.5, 0.0), (1318.5, 0.18), (1568.0, 0.36), (2093.0, 0.54), (1568.0, 1.2), (2093.0, 1.38)],
            "soft": [(659.3, 0.0), (783.99, 0.3), (987.8, 0.6), (783.99, 1.2), (987.8, 1.5)],
            "classic": [(1760.0, x * 0.12) for x in range(8)] + [(1760.0, 1.2 + x * 0.12) for x in range(8)]}
    seq = pats.get(style, pats["bells"])
    total = 2.4
    out = np.zeros(int(rate * total), dtype=np.float32)
    for f, start in seq:
        dur = 0.09 if style == "classic" else 1.0
        n = int(rate * dur)
        t = np.arange(n) / rate
        env = np.exp(-t * (30 if style == "classic" else 4.5)) * np.minimum(1, t / 0.004)
        w = (np.sin(2 * math.pi * f * t) + 0.35 * np.sin(2 * math.pi * 2 * f * t) + 0.12 * np.sin(2 * math.pi * 3.01 * f * t))
        i = int(rate * start)
        seg = (0.28 * w * env)[: len(out) - i]
        out[i:i + len(seg)] += seg
    out = np.clip(out, -0.95, 0.95)
    return (out * 32767).astype(np.int16).tobytes()


def tone(kind: str, rate=22050) -> bytes:
    """Короткие сигналы состояний — синтезируются, без звуковых файлов. Колокольчиком: основной тон и мягкие обертоны,
    быстрая атака и затухание, ноты слегка наслаиваются. «Слушаю» — вверх и звонко, «не слушаю» / «сплю» — вниз и ниже,
    «ваша очередь» (ответ закончен, можно говорить без имени) — тихо и мягко, чтобы не надоедал в долгом разговоре.
    Отличаются на слух, не глядя на экран."""
    seq = {"wake": [(1046.5, 0.0), (1568.0, 0.07)],          # до → соль, вверх
           "turn": [(1318.5, 0.0), (1046.5, 0.11)],          # ми → до, мягко: «я договорила, ваша очередь»
           "done": [(1318.5, 0.0), (1760.0, 0.06)],
           "sleep": [(784.0, 0.0), (523.3, 0.08)],           # соль → до октавой ниже: «перестала слушать»
           "error": [(440.0, 0.0), (349.2, 0.12)]}.get(kind, [(1000.0, 0.0)])
    total = max(t for _, t in seq) + 0.26
    n = int(rate * total)
    a = np.zeros(n, dtype=np.float32)
    for f, start in seq:
        i0 = int(rate * start)
        t = np.arange(n - i0) / rate
        env = np.minimum(1.0, t / 0.004) * np.exp(-t / 0.075)            # щелчка нет, хвост — короткий
        wave = np.sin(2 * math.pi * f * t) + 0.28 * np.sin(2 * math.pi * 2 * f * t) + 0.08 * np.sin(2 * math.pi * 3.01 * f * t)
        a[i0:] += ((0.11 if kind == "turn" else 0.17) * env * wave).astype(np.float32)   # «ваша очередь» звучит часто — тише
    fade = min(n, int(rate * 0.01))
    a[-fade:] *= np.linspace(1, 0, fade)
    return (np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes()


class ToneOut:
    """Вывод для сигналов: открывается на первый сигнал и держится открытым ещё IDLE секунд — следующий звучит сразу
    (открытие звука занимает десятки–сотни миллисекунд). Свой Player — сигнал не мешает голосу ассистента."""

    IDLE = 30.0

    def __init__(self, device="", null=False):
        self.device, self.null = device, null
        self.pl, self.last, self._lock = None, 0.0, threading.Lock()
        self.q = queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()

    def play(self, pcm: bytes):
        self.q.put(pcm)

    def _run(self):
        while True:
            try:
                pcm = self.q.get(timeout=5)
            except queue.Empty:
                if self.pl is not None and time.monotonic() - self.last > self.IDLE:
                    self.pl.stop()
                    self.pl = None
                continue
            try:
                if self.pl is None:
                    self.pl = Player(device=self.device, null=self.null)
                    self.pl.start(22050)
                if not self.pl.write(pcm):                  # вывод упал (устройство пропало) — откроем заново
                    self.pl.stop()
                    self.pl = None
                self.last = time.monotonic()
            except Exception as e:  # noqa: BLE001 — сигнал не важнее работы: не вышло — тихо
                log.debug("сигнал не прозвучал: %s", e)
                self.pl = None
