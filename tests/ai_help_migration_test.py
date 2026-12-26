"""Offline regression checks for independent profile import and rollback."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "core")]
import migrate_ai_help as migration


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        self.pairs = [(home / "Dewiar", home / "ai_help"),
                      (home / "config/Dewiar", home / "config/ai_help")]
        self.old, self.new = self.pairs[-1]
        self.ws, self.dest = self.pairs[0]
        self.ws.mkdir()
        (self.ws / "note").write_text("one")
        (self.old / "state/updates").mkdir(parents=True)
        self.prefs = {"llm": {"profiles": {"p": {"id": 1}}}, "stt": {"lang": "ru"},
                      "tts": {"speed": 1.1}, "workspace": {"path": str(self.ws)}}
        (self.old / "settings.json").write_text(json.dumps(self.prefs))
        (self.old / "token").write_text("example")
        (self.old / "state/ui.lock").touch()
        (self.old / "state/chat.jsonl").write_text("example")

    def test_isolation_and_repeat(self):
        self.assertEqual(migration.migrate(self.pairs), 2)
        self.assertFalse(self.new.exists())
        self.assertEqual(migration.migrate(self.pairs, apply=True), 2)
        prefs = json.loads((self.new / "settings.json").read_bytes())
        self.assertEqual(prefs, dict(self.prefs, workspace={"path": str(self.dest)}))
        self.assertEqual(json.loads((self.old / "settings.json").read_bytes()), self.prefs)
        for rel in ("token", "state/ui.lock", "state/updates"):
            self.assertFalse((self.new / rel).exists())
            self.assertTrue((self.old / rel).exists())
        self.assertEqual((self.new / "state/chat.jsonl").read_text(), "example")
        (self.dest / "note").write_text("two")
        self.assertEqual((self.ws / "note").read_text(), "one")
        with self.assertRaises(FileExistsError):
            migration.migrate(self.pairs, apply=True)
        self.assertEqual((self.dest / "note").read_text(), "two")

    def test_rollback(self):
        publish = migration.publish
        def fail_second(src, dst):
            if dst == self.new:
                raise OSError("test")
            publish(src, dst)
        with patch.object(migration, "publish", fail_second), self.assertRaises(OSError):
            migration.migrate(self.pairs, apply=True)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.new.exists())
        self.assertTrue((self.old / "token").exists())

    def test_bad_json(self):
        (self.old / "settings.json").write_text("{")
        with self.assertRaises(ValueError):
            migration.migrate(self.pairs, apply=True)
        self.assertFalse(self.dest.exists())

    def test_link_refused(self):
        if os.name == 'nt':
            self.skipTest("Symlink creation requires Windows developer mode")
        self.new.symlink_to(self.old)
        with self.assertRaises(FileExistsError):
            migration.migrate(self.pairs, apply=True)

    def test_no_new_product_from_old_update_feed(self):
        from updater import Updater
        u = Updater(None, "1.0", self.home / "updater")
        with patch.object(u, "_fetch", return_value=({"name": "Dewiar", "version": "99.0",
                           "deb": "old.deb"}, "https://example.invalid")), patch.object(u, "_download") as download:
            self.assertIsNone(u.check())
            download.assert_not_called()

    def test_configuration_aliases(self):
        for keys, expected in [({"DEWIAR_PORT":"23101"},23101),
                               ({"AI_HELP_PORT":"23102","DEWIAR_PORT":"23101"},23102)]:
            env = {k:v for k,v in os.environ.items() if not k.startswith(("DEWIAR_", "AI_HELP_"))}
            env.update(keys, AI_HELP_CONFIG_DIR=str(self.new), AI_HELP_STATE_DIR=str(self.new/"state"))
            subprocess.run([sys.executable, "-B", "-c",
                            "import settings,sys; assert str(settings.CONFIG_DIR)==sys.argv[1]; "
                            "assert settings.WS_PORT==int(sys.argv[2])", str(self.new), str(expected)],
                           check=True, env=env, cwd=ROOT / "core")


if __name__ == "__main__":
    unittest.main()
