# Сборка локального Mac-прототипа. Developer ID задаётся DEWIAR_CODESIGN_IDENTITY.
import os
import re
import subprocess
import uuid
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata

root = Path(SPECPATH).parent
import sys
sys.path.insert(0, str(root / 'tools'))
import runpy
runpy.run_path(str(root / 'tools/check_hud_scripts.py'))['check_hud_scripts'](root)
from mac_build_identity import write_manifest
build_id = uuid.uuid4().hex
manifest_path = root / 'build/mac-build-manifest.json'
write_manifest(root, manifest_path, build_id=build_id)
datas = [(str(root / name), name) for name in ("core", "ui", "data", "icons")]
datas += [(str(manifest_path), ".")]
datas += [(str(root / name), "tools") for name in
          ("tools/subscription_ui_smoke.js",)]
# The official MCP SDK runs in an optional venv; bundle only helper source and pins.
datas += [(str(root / "tools/content_mcp_runtime"), "tools/content_mcp_runtime"),
          (str(root / "requirements-content-mcp.txt"), ".")]
binaries = []
hidden = [p.stem for p in (root / "core").glob("*.py")] + ["macshell", "Vision", "ScreenCaptureKit", "webview.platforms.cocoa", "logging.handlers"]
for package in ("onnxruntime", "onnx_asr", "huggingface_hub", "vosk", "piper", "imageio_ffmpeg"):
    data, binary, imports = collect_all(package)
    datas += data
    binaries += binary
    hidden += imports
# Browser fallback: Playwright is used lazily by core/browser_backup.py.  The
# browser itself is not bundled; the fallback launches the installed Chrome or
# attaches to an explicitly configured CDP session.
try:
    data, binary, imports = collect_all("playwright")
    datas += data
    binaries += binary
    hidden += imports
except Exception as exc:  # noqa: BLE001 — keep builds usable without the optional wheel
    print(f"WARNING: playwright не найден — браузерный бэкап будет недоступен ({exc})")
for distribution in ("onnx-asr", "huggingface-hub"):
    datas += copy_metadata(distribution)
# Разбиение встречи по участникам: sherpa-onnx импортируется только в процессе «ai_help --diarize-worker».
hidden += ["diarization"] + ["diarization." + p.stem for p in (root / "core/diarization").glob("*.py") if p.stem != "__init__"]
try:
    data, binary, imports = collect_all("sherpa_onnx")
    datas += data
    binaries += binary
    hidden += imports
except Exception as exc:  # noqa: BLE001
    print(f"WARNING: sherpa-onnx не найден ({exc}) — разбиение по участникам в сборке будет недоступно")
# Звук приложений для записи встреч без BlackHole (Core Audio Process Tap, macOS 14.2+).
# Собирается заранее: tools/build_audio_tap.sh; если бинарника нет — встречи пишутся через BlackHole.
audio_tap = root / "native/macos/bin/ai_help-audio-tap"
if audio_tap.is_file():
    binaries += [(str(audio_tap), "native")]
else:
    print("WARNING: native/macos/bin/ai_help-audio-tap не собран — запись звука встреч только через BlackHole/Loopback")

a = Analysis([str(root / "tools/macos_entry.py")], pathex=[str(root / "core"), str(root / "ui")],
             binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["pytest", "tkinter", "gi", "PyQt5", "PyQt6", "PySide6"],
             noarchive=False)
pyz = PYZ(a.pure)
identity = os.environ.get("DEWIAR_CODESIGN_IDENTITY") or None
if not identity:
    available=subprocess.run(['security','find-identity','-v','-p','codesigning'],capture_output=True,text=True,check=True).stdout
    identities=re.findall(r'\b([A-F0-9]{40})\s+"(?:Apple Development:|Developer ID Application:)[^"]+"',available)
    if len(identities)==1:
        identity=identities[0]
    elif len(identities)>1:
        raise SystemExit('Several signing identities: choose DEWIAR_CODESIGN_IDENTITY explicitly; refusing an ad-hoc downgrade')
    else:
        previous=root/'dist/ai_help.app'
        if previous.exists():
            previous_signing=subprocess.run(['codesign','-dv',str(previous)],capture_output=True,text=True)
            if 'Authority=' in previous_signing.stderr:
                raise SystemExit('The previous app has a persistent signer. Restore that signing identity; refusing an ad-hoc downgrade.')
        print('WARNING: ad-hoc development build; macOS microphone permissions can reset after each rebuild. Configure Apple Development/Developer ID signing in Xcode.')
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ai_help", console=False,
          target_arch="arm64", codesign_identity=identity,
          entitlements_file=str(root / "packaging/macos-entitlements.plist"))
coll = COLLECT(exe, a.binaries, a.datas, name="ai_help")
app = BUNDLE(coll, name="ai_help.app", bundle_identifier="pro.ai-help.macos",
             icon=str(root / "icons/ai_help.icns"),
             info_plist={"CFBundleDisplayName": "ai_help", "CFBundleShortVersionString": "0.45.3",
                         "AIHelpBuildID": build_id,
                         "CFBundleDocumentTypes": [{
                             "CFBundleTypeName": "Markdown",
                             "CFBundleTypeRole": "Editor",
                             "LSHandlerRank": "Alternate",
                             "LSItemContentTypes": ["net.daringfireball.markdown"],
                             "CFBundleTypeExtensions": ["md", "markdown"],
                         }],
                         "UTImportedTypeDeclarations": [{
                             "UTTypeIdentifier": "net.daringfireball.markdown",
                             "UTTypeDescription": "Markdown",
                             "UTTypeConformsTo": ["public.plain-text"],
                             "UTTypeTagSpecification": {
                                 "public.filename-extension": ["md", "markdown"],
                                 "public.mime-type": "text/markdown",
                             },
                         }],
                         "NSContactsUsageDescription": "Импорт выбранных контактов в ai_help и создание новых карточек по вашему подтверждению",
                         "NSMicrophoneUsageDescription": "Голосовое общение с помощником ai_help",
                         "NSDocumentsFolderUsageDescription": "Чтение выбранных вами документов и сохранение заметок в рабочей папке ai_help",
                         "NSDesktopFolderUsageDescription": "Работа с файлами на Рабочем столе по вашему запросу",
                         "NSDownloadsFolderUsageDescription": "Открытие выбранных загрузок и сохранение результатов по вашему запросу",
                         "NSScreenCaptureUsageDescription": "Снимки экрана и OCR во время встречи по запросу пользователя",
                         "NSAudioCaptureUsageDescription": "Запись звука приложения звонка для локальной расшифровки встречи по вашему запросу",
                         "NSCameraUsageDescription": "Получение изображения по запросу пользователя",
                         "NSAppleEventsUsageDescription": "Управление выбранными пользователем приложениями",
                         "NSHighResolutionCapable": True})
