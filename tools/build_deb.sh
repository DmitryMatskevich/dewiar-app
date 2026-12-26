#!/bin/bash
# Сборка .deb:  tools/build_deb.sh [папка_вывода]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-$ROOT/dist}"
VER="$(awk '/^Version:/{print $2}' "$ROOT/packaging/DEBIAN/control")"
STAGE="$(mktemp -d)/ai-help-assistant_${VER}_all"
APP="$STAGE/opt/ai_help"
mkdir -p "$APP" "$STAGE/DEBIAN" "$STAGE/usr/bin" "$STAGE/usr/share/applications" "$STAGE/etc/xdg/autostart" "$OUT"
cp "$ROOT"/packaging/DEBIAN/* "$STAGE/DEBIAN/"
cp -r "$ROOT/core" "$ROOT/ui" "$ROOT/data" "$ROOT/icons" "$APP/"
cp "$ROOT/requirements.txt" "$ROOT/requirements-extra.txt" "$ROOT/packaging/ai_help-setup" "$ROOT/packaging/ai_help-env" "$APP/"
cp "$ROOT/install.sh" "$APP/install.sh"                 # любой Linux без dpkg: им же ставится и обновляется (ui/app.py)
cp "$ROOT/packaging/ai_help" "$APP/ai_help"
ln -s /opt/ai_help/ai_help "$STAGE/usr/bin/ai_help"
cp "$ROOT/packaging/ai_help-server" "$APP/ai_help-server"; ln -s /opt/ai_help/ai_help-server "$STAGE/usr/bin/ai_help-server"   # ai_help на сервере
cp "$ROOT/packaging/desktop/ai_help.desktop" "$ROOT/packaging/desktop/ai_help-studio.desktop" "$STAGE/usr/share/applications/"
cp "$ROOT/packaging/desktop/ai_help-autostart.desktop" "$STAGE/etc/xdg/autostart/ai_help.desktop"
for s in 48 64 128 256; do
  install -Dm644 "$ROOT/icons/ai_help-$s.png" "$STAGE/usr/share/icons/hicolor/${s}x${s}/apps/ai_help.png"
done
install -Dm644 "$ROOT/packaging/mime/ai_help.xml" "$STAGE/usr/share/mime/packages/ai_help.xml"
install -Dm644 "$ROOT/icons/ai_help-512.png" "$STAGE/usr/share/icons/hicolor/512x512/apps/ai_help.png"
# Преднастроенная сборка: положите свой provision.json рядом с build_deb.sh или передайте PROVISION=путь
PROV="${PROVISION:-}"                                   # только явно: адресов и ключей в сборке по умолчанию нет
[ -n "$PROV" ] && [ -f "$PROV" ] && cp "$PROV" "$APP/data/provision.json" && echo "Встроены настройки: $PROV"
rm -f "$APP/data/vosk-model-small-ru-0.22.zip"      # скачивается при установке (postinst) — пакет маленький
find "$STAGE" -name '__pycache__' -prune -exec rm -rf {} +
find "$STAGE" -name '*.png' -path '*/ui/*' ! -path '*/ui/assets/*' -delete
chmod 755 "$STAGE"/DEBIAN/{preinst,postinst,prerm,postrm} "$APP/ai_help" "$APP/ai_help-setup" "$APP/ai_help-env" "$APP/ai_help-server" "$APP/core/main.py" "$APP/ui/app.py" "$APP/install.sh"
dpkg-deb --build --root-owner-group -Zxz "$STAGE" "$OUT/ai-help-assistant_${VER}_all.deb" >/dev/null
python3 "$ROOT/tools/release_notes.py" "$OUT" >/dev/null 2>&1 || true   # «что нового» для кабинета: dewiar-notes-X.Y.Z.txt
echo "$OUT/ai-help-assistant_${VER}_all.deb"
