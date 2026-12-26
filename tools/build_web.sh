#!/bin/bash
# Веб-версия ai_help (19.10: «у меня iPhone», «MacBook», «не хочу ставить программу») — тот же интерфейс телефона
# (android/assets/www + общие файлы, android/tools/www_assemble.sh), но вместо Bridge.java — android/web/webbridge.js
# (слух, голос, напоминания, радио средствами браузера). Ставится на сайт в dwrapp/web/ (tools/build_server_zip.sh
# кладёт её в архив сервера): вход, облако и голоса — тот же адрес, без CORS. Можно «На экран Домой» (manifest.json, sw.js).
#   bash tools/build_web.sh <папка>   → <папка>/web/
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$(mkdir -p "${1:?папка}" && cd "$1" && pwd)/web"
VER=$(sed -n 's/.*static final String VERSION = "\([0-9.]*\)".*/\1/p' "$ROOT/android/src/pro/dewiar/app/BuildInfo.java")
PC=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$ROOT/core/version.py")
rm -rf "$OUT"; mkdir -p "$OUT"
bash "$ROOT/android/tools/www_assemble.sh" "$OUT"
cp "$ROOT/android/web/webbridge.js" "$OUT/"
python3 - "$OUT" "$ROOT" "$VER" "$PC" <<'PY'
import json, re, sys, hashlib
from pathlib import Path
from PIL import Image
out, root, ver, pc = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
web = f"{ver}-web"
(out / "webver.js").write_text(f'window.DEWIAR_WEB_VERSION = "{web}";\n', encoding="utf-8")
# значки: «На экран Домой» (iPhone — apple-touch-icon 180, Android и компьютер — 192 и 512)
src = Image.open(root / "android/web/icon.png").convert("RGBA")          # значок ai_help — тот же, что на сайте
for n in (180, 192, 512):
    bg = Image.new("RGBA", (n, n), (10, 10, 15, 255))
    ic = src.resize((int(n * .84), int(n * .84)), Image.LANCZOS)
    bg.alpha_composite(ic, ((n - ic.width) // 2, (n - ic.height) // 2))
    bg.convert("RGB").save(out / f"icon-{n}.png", optimize=True)
(out / "manifest.json").write_text(json.dumps({
    "name": "ai_help", "short_name": "ai_help", "lang": "ru", "dir": "ltr",
    "description": "Голосовой ассистент с персонажами — в браузере, без установки",
    "start_url": "./index.html", "scope": "./", "display": "standalone", "orientation": "portrait",
    "background_color": "#0a0a0f", "theme_color": "#0a0a0f",
    "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]}, ensure_ascii=False, indent=1), encoding="utf-8")
# страница: мост браузера — до app.js; версия у файлов — чтобы после обновления сайта браузер не взял старые из кэша
html = (out / "index.html").read_text(encoding="utf-8")
html = re.sub(r'(<(?:script src|link rel="stylesheet" href)=")([^"?]+\.(?:js|css))(")', lambda m: f'{m.group(1)}{m.group(2)}?v={web}{m.group(3)}', html)
html = html.replace(f'<script src="app.js?v={web}"></script>', f'<script src="webver.js?v={web}"></script>\n<script src="webbridge.js?v={web}"></script>\n<script src="app.js?v={web}"></script>')
assert "webbridge.js" in html, "не нашёл app.js в index.html"
head = ('<meta name="theme-color" content="#0a0a0f">\n<meta name="apple-mobile-web-app-capable" content="yes">\n'
        '<meta name="mobile-web-app-capable" content="yes">\n<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n'
        '<meta name="apple-mobile-web-app-title" content="ai_help">\n<meta name="description" content="ai_help — голосовой ассистент с персонажами, в браузере без установки">\n'
        '<link rel="manifest" href="manifest.json">\n<link rel="icon" href="icon-192.png">\n<link rel="apple-touch-icon" href="icon-180.png">\n'
        '<script>if ("serviceWorker" in navigator && location.protocol === "https:") addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => {}));</script>\n')
html = html.replace("</head>", head + "</head>", 1)
html = html.replace('<html lang="ru">', '<html lang="ru" class="web">', 1)
(out / "index.html").write_text(html, encoding="utf-8")
# сайт с PHP, где папка открывается через index.php, а не index.html, — тоже откроет страницу
(out / "index.php").write_text("<?php\n// Веб-версия ai_help: та же страница, что index.html (на сайтах, где папку открывает index.php)\n"
                               "header('Content-Type: text/html; charset=utf-8');\nheader('Cache-Control: no-cache');\nreadfile(__DIR__ . '/index.html');\n", encoding="utf-8")
# офлайн-оболочка: страница и её файлы — в кэше (без mermaid и обликов — они догружаются по ходу)
files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p.name not in ("sw.js", "index.php")
               and not str(p.relative_to(out)).startswith(("vendor/", "skins/", "live/")) and p.suffix in (".html", ".js", ".css", ".png", ".json", ".webp", ".svg"))
shell = ["./"] + [f + (f"?v={web}" if f.endswith((".js", ".css")) and "/" not in f else "") for f in files]
key = hashlib.sha1(("\n".join(shell) + web).encode()).hexdigest()[:10]
(out / "sw.js").write_text(f"""/* ai_help в браузере: оболочка работает и без связи (страница, стили, код); разговор и облако — только по сети.
   Перехватываем только свои файлы (папка web/) — cloud.php, вход и голоса идут мимо кэша. Новый выпуск — новый кэш. */
const CACHE = "ai_help-web-{key}", SHELL = {json.dumps(shell, ensure_ascii=False)};
self.addEventListener("install", e => {{ e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); }});
self.addEventListener("activate", e => {{ e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith("ai_help-web-") && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); }});
self.addEventListener("fetch", e => {{
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin || !u.pathname.startsWith(new URL("./", self.registration.scope).pathname)) return;
  if (r.mode === "navigate") {{   // страница — сначала свежая с сайта, без связи — из кэша
    e.respondWith(fetch(r).then(x => {{ const c = x.clone(); caches.open(CACHE).then(k => k.put("./", c)); return x; }}).catch(() => caches.match("./")));
    return;
  }}
  e.respondWith(caches.match(r).then(hit => hit || fetch(r).then(x => {{ if (x.ok && x.type === "basic") {{ const c = x.clone(); caches.open(CACHE).then(k => k.put(r, c)); }} return x; }})));
}});
""", encoding="utf-8")
print(f"веб-версия {web}: {len(files)} файлов в оболочке")
PY
echo "$OUT"
