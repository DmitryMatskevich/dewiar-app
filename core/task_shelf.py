"""Private task shelf. Recent entries live in the engine, only explicit pins reach disk."""
import json
import os
import tempfile
import threading
import uuid
from pathlib import Path

_LOCK = threading.RLock()
LIMIT = 12


class Shelf:
    def __init__(self, path):
        self.path = Path(path)
        self.recent = []
        self.version = 0
        try:
            self.pins = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.pins, list) or not all(
                isinstance(x, dict) and isinstance(x.get("text"), str) and isinstance(x.get("id"), str)
                for x in self.pins
            ):
                raise ValueError("Повреждён файл закреплённых фрагментов.")
        except FileNotFoundError:
            self.pins = []

    def save(self, pins):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".shelf-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(pins, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.pins = pins

    def apply(self, engine, args):
        action = args.get("action", "list")
        if action == "add":
            text = str(args.get("text") or "")
            task = str(args.get("task") or "")
            path = str(args.get("path") or "")
            if task or path:
                t = engine.tasks.get(task)
                if not path or path not in {x.get("path") for x in t.data.get("outputs", [])}:
                    raise ValueError("Файл отсутствует в результатах этой задачи.")
                text = str(t.data.get("title") or task) + " · " + path
            if not text.strip() or len(text) > 50000:
                raise ValueError("Добавьте от 1 до 50 000 символов.")
            old = next((r for r in self.pins+self.recent if (r["text"],r.get("task"),r.get("path"))==(text,task,path)), None)
            entry = old or dict(id=uuid.uuid4().hex, text=text, task=task, path=path)
            if entry not in self.pins:
                self.recent = ([entry]+[x for x in self.recent if x!=entry])[:LIMIT]
        elif action == "clear":
            self.recent.clear()
        elif action in {"pin", "unpin", "remove"}:
            row = next((r for r in self.pins+self.recent if r["id"] == args.get("id")), None)
            if row is None:
                raise ValueError("Фрагмент уже удалён.")
            if action == "pin" and row not in self.pins:
                if len(self.pins) >= LIMIT:
                    raise ValueError("Уже закреплено 12 фрагментов. Сначала открепите один.")
                self.save([row]+self.pins)
                self.recent.remove(row)
            elif action in {"unpin","remove"} and row in self.pins:
                self.save([x for x in self.pins if x!=row])
                if action == "unpin":
                    self.recent = ([row]+self.recent)[:LIMIT]
            elif action == "remove":
                self.recent.remove(row)
        elif action != "list":
            raise ValueError("Неизвестное действие полки.")
        if action != "list":
            self.version += 1
        return dict(version=self.version, recent=list(self.recent), pins=list(self.pins))


def command(engine, args, state_dir):
    with _LOCK:
        if not hasattr(engine, "_task_shelf"):
            engine._task_shelf = Shelf(Path(state_dir)/"task-shelf-pins.json")
        data = engine._task_shelf.apply(engine, args)
    if args.get("action","list") != "list":
        engine.emit("task_shelf_changed", version=data["version"])
    return data
