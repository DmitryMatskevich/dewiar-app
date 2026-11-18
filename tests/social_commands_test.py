"""Deterministic social-section command routing and isolated draft persistence."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
from engine_answer import AnswerMixin
from tools import SERVER_OFF, t_social_post_draft, t_open_social_section
from content.social_posts import get, listing
from content.store import ContentStore


class Workspace:
    def __init__(self, root):
        self.root = Path(root)

    def ensure(self):
        self.root.mkdir(parents=True, exist_ok=True)
        return self.root


class SocialOpenEngine(AnswerMixin):
    def __init__(self):
        self.toolbox = SimpleNamespace(policy=Mock(return_value=(True, False)),
                                       run=Mock(return_value="Открыл раздел соцсетей"))
        self._dispatch_input_layout_command = Mock(return_value=False)
        self._explicit_external_music = Mock(return_value=False)
        self._say_quick = Mock()


class SocialCommands(unittest.TestCase):
    def test_social_tools_are_available_in_desktop_core_server_mode(self):
        self.assertNotIn("open_social_section", SERVER_OFF)
        self.assertNotIn("social_post_draft", SERVER_OFF)

    def test_open_social_section_phrases_use_deterministic_tool_route(self):
        for phrase in ("Открой соцсети", "Открой раздел соцсетей.", "Покажи социальные сети"):
            engine = SocialOpenEngine()
            AnswerMixin.ask(engine, phrase)
            engine.toolbox.run.assert_called_once_with("open_social_section", {})
            engine._say_quick.assert_called_once()
            self.assertEqual(engine._say_quick.call_args.args[1], phrase)

    def test_draft_tool_saves_and_opens_local_draft_without_publishing(self):
        with tempfile.TemporaryDirectory(prefix="dewiar-social-command-") as folder:
            root = Path(folder)
            opened, section = [], []
            ctx = {"workspace": Workspace(root / "workspace"),
                   "open_social_draft": opened.append,
                   "open_social_section": lambda: section.append(True)}
            result = t_social_post_draft({"title": "Проверка команды", "text": "Тестовый текст"}, ctx)
            self.assertIn("Публикация не выполнялась", result["text"])
            self.assertEqual(len(opened), 1)
            store = ContentStore(root / "workspace" / "Контент")
            saved = get(store, {"id": opened[0]})
            self.assertEqual((saved["title"], saved["text"]), ("Проверка команды", "Тестовый текст"))
            self.assertEqual(listing(store, {"limit": 10, "offset": 0})["total"], 1)
            self.assertTrue(t_open_social_section({}, ctx).startswith("Открыл"))
            self.assertEqual(section, [True])


if __name__ == "__main__":
    unittest.main()
