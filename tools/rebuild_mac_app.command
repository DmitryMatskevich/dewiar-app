#!/bin/bash
# Сборка → проверка → установка в /Applications/ai_help.app → запуск установленной версии.
# Двойной щелчок в Finder. Журнал: work/rebuild-<время>.log; итог — строка REBUILD_STATUS=OK|FAIL.
set -uo pipefail
case "${1:-}" in
  ""|--build-only|--no-launch) ;;
  *) echo "Использование: $0 [--build-only|--no-launch]" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/.."
TS=$(date +%Y%m%d-%H%M%S)
mkdir -p work
LOG="work/rebuild-$TS.log"
exec > >(tee -a "$LOG") 2>&1
step() { echo; echo "=== $(date +%T) $*"; }
fail() { echo; echo "!!! ОШИБКА: $*"; echo "REBUILD_STATUS=FAIL"; exit 1; }
PY=.venv/bin/python
[ -x "$PY" ] || fail "нет .venv/bin/python"

step "Тесты записи, доступов и поля ввода"
(
test_root=$(mktemp -d "${TMPDIR:-/tmp}/ai_help-rebuild-tests.XXXXXX") || exit 1
trap 'rm -rf "$test_root"' EXIT
for variable in ${!AI_HELP_@}; do unset "$variable"; done
export DEWIAR_CONFIG_DIR="$test_root/config" DEWIAR_STATE_DIR="$test_root/state"
export DEWIAR_WORKSPACE_DIR="$test_root/workspace"
DEWIAR_PORT=$("$PY" -B -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])') || exit 1
export DEWIAR_PORT
for t in packaged_credentials_test dispatcher_ui_test common_controls_ui_test light_surfaces_ui_test ai_help_migration_test macos_platform_test meeting_player_test prompter_dual_track_test prompter_links_test prompter_recording_test \
         prompter_capture_test meeting_capture_regression_test meeting_video_test prompter_schedule_test \
         mac_access_test macos_screen_startup_test macos_install_test dictation_engine_test \
         draft_tools_test draft_tools_ui_test hud_draft_actions_ui_test hud_voice_finish_ui_test screenshot_text_test screenshot_button_ui_test mac_access_ui_test \
         voice_commands_test social_commands_test macbook_controls_test macbook_settings_ui_test studio_navigation_ui_test markdown_finder_test mac_input_source_test background_dictation_test; do
  if "$PY" -B "tests/$t.py" >"work/rebuild-$TS-$t.log" 2>&1; then
    echo "OK   $t"
  else
    echo "Ошибка в тесте $t — см. work/rebuild-$TS-$t.log"
    exit 1
  fi
done
) || fail "проверки в отдельном окружении"

step "Хелпер звука ai_help-audio-tap"
bash tools/build_audio_tap.sh || fail "сборка ai_help-audio-tap"

if [ -d dist/ai_help.app ]; then
  step "Копия прежней сборки"
  ditto -c -k --sequesterRsrc --keepParent dist/ai_help.app "work/ai_help-before-meetings-$TS.zip" || fail "архив прежней сборки"
fi

step "Сборка PyInstaller"
"$PY" -m PyInstaller --noconfirm packaging/macos.spec || fail "PyInstaller"

step "Проверка сборки"
codesign --verify --deep --strict dist/ai_help.app && echo "OK   подпись" || fail "подпись dist/ai_help.app"
"$PY" - <<'PY' || fail "манифест свежести сборки"
import sys
from pathlib import Path
sys.path.insert(0, str(Path('tools').resolve()))
from mac_build_identity import validate_manifest, source_fingerprint
import plistlib
bundle = Path('dist/ai_help.app')
validate_manifest(bundle, Path('.').resolve(), source_fingerprint(Path('.').resolve()))
info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
icon = Path('icons/ai_help.icns')
if info.get('CFBundleIconFile') != icon.name or (bundle / 'Contents/Resources' / icon.name).read_bytes() != icon.read_bytes():
    raise SystemExit('Вместо значка ai_help упакована другая иконка Dock')
print('OK   иконка Dock ai_help')
print('OK   манифест свежести исходников')
PY
TAP=$(find dist/ai_help.app -name ai_help-audio-tap -type f | head -1)
[ -n "$TAP" ] && echo "OK   хелпер звука: $TAP" || echo "--   хелпер звука не вложен (запись — через BlackHole)"
UI=$(find dist/ai_help.app -path "*ui/studio/links.js" | head -1)
grep -q prMeetingBar "$UI" && echo "OK   новый интерфейс встреч в сборке" || fail "в сборке старый links.js"
[ -n "$(find dist/ai_help.app -name meeting_media.py | head -1)" ] || fail "нет core/meeting_media.py в сборке"

if [[ "${1:-}" == --build-only ]]; then
  echo "REBUILD_STATUS=OK (без установки)"
  exit 0
fi

step "Закрываю запущенный ai_help"
# The installed app stays available while the replacement is built and verified.
osascript -e 'if application id "pro.ai-help.macos" is running then tell application id "pro.ai-help.macos" to quit' >/dev/null 2>&1 || true
"$PY" -B - <<'PY' || fail "завершение прежней версии"
import os, signal, subprocess, time
from pathlib import Path
binaries = {str(p.resolve() / 'Contents/MacOS/ai_help') for p in
            (Path('dist/ai_help.app'), Path('/Applications/ai_help.app'))}
def running():
    return [int(pid) for line in subprocess.check_output(['ps', '-axo', 'pid=,command='], text=True).splitlines()
            for pid, command in [line.strip().split(None, 1)]
            if any(command == exe or command.startswith(exe + ' ') for exe in binaries)]
for pid in running():
    try: os.kill(pid, signal.SIGTERM)
    except ProcessLookupError: pass
for _ in range(30):
    if not running(): break
    time.sleep(0.5)
else: raise SystemExit('Старое ядро не завершилось; приложение не будет заменено')
PY

step "Установка в Applications"
if ! "$PY" -B tools/install_mac_app.py; then
  [ ! -d /Applications/ai_help.app ] || open /Applications/ai_help.app
  fail "установка /Applications/ai_help.app"
fi

if [[ "${1:-}" != --no-launch ]]; then
  step "Запуск установленной версии"
  open /Applications/ai_help.app || fail "запуск /Applications/ai_help.app"
fi
echo "REBUILD_STATUS=OK"
