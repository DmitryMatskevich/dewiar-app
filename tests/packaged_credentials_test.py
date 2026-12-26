"""Offline checks for accidental credential inclusion. Never print matched values."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANVAS = ROOT / "ui/assets/canvas"


class PackagedCredentials(unittest.TestCase):
    def test_canvas_integrity(self):
        self.assertFalse((CANVAS.parent / "vendor/canvas").exists())
        self.assertFalse((CANVAS.parent / "canvas-boot.js").exists())
        self.assertFalse((ROOT / "tools/canvas/package.json").exists())
        modules = set(CANVAS.glob("*.js"))
        self.assertIn(CANVAS / "editor.js", modules)
        for path in modules:
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"@excalidraw/|VITE_APP_FIREBASE_CONFIG|EXCALIDRAW_ASSET_PATH")
            for name in re.findall(r"""(?m)^import\s+(?:[^\n]+?\s+from\s*)?['"]([^'"]+)['"]""", source):
                self.assertRegex(name, r"^\./[a-z-]+\.js$")
                self.assertIn(CANVAS / name, modules)

    def test_canvas_loaded_only_in_editor(self):
        ui = ROOT / "ui"
        consumers = {p.relative_to(ui).as_posix() for p in ui.rglob("*.html")
                     if "assets/canvas/" in p.read_text(encoding="utf-8")}
        self.assertEqual(consumers, {"canvas.html"})

    def test_no_google_api_key_in_ui(self):
        for root in ("ui", "android/assets", "data"):
            for path in (ROOT / root).rglob("*"):
                if path.suffix in {".js", ".css", ".json", ".html", ".map", ".py"} and path.is_file():
                    if re.search(rb"AIza[0-9A-Za-z_-]{35}", path.read_bytes()):
                        self.fail(f"Google credential in {path.relative_to(ROOT)}")

    def test_no_embedded_music_credentials(self):
        src = ROOT / "tools/yandex_music_auth_check.py"
        values = {t.id: node.value for node in ast.parse(src.read_bytes()).body
                  if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
        for name in ("CLIENT_ID", "CLIENT_SECRET", "SIGN_KEY"):
            expression = values[name]
            self.assertIn("os.environ.get", ast.unparse(expression), name)
            self.assertFalse(any(isinstance(n, ast.Constant) and n.value and
                                 n.value != "YANDEX_MUSIC_" + name for n in ast.walk(expression)), name)


if __name__ == "__main__":
    unittest.main()
