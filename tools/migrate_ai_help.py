"""Import a local Dewiar profile into separate ai_help directories. Dry run by default."""
import argparse
import ctypes
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def locations(home):
    """Pairs in commit order. Publish settings last so incomplete profiles stay private."""
    if sys.platform == "darwin":
        bases = [(home, "Dewiar"), (home / "Library/Application Support", "Dewiar")]
    elif os.name == "nt":
        bases = [(home / "Documents", "Dewiar"),
                 (Path(os.getenv("LOCALAPPDATA") or home / "AppData/Local"), "Dewiar"),
                 (Path(os.getenv("APPDATA") or home / "AppData/Roaming"), "Dewiar")]
    else:
        bases = [(home, "Dewiar"), (home / ".local/share", "dewiar"), (home / ".config", "dewiar")]
    return [(base / old, base / "ai_help") for base, old in bases]


def clone(src, dst):
    if sys.platform == "darwin":
        # APFS copy-on-write, no fallback to copying tens of gigabytes of weights.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.clonefile(os.fsencode(src), os.fsencode(dst), 1):  # CLONE_NOFOLLOW
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), src)
    else:
        shutil.copytree(src, dst, symlinks=True, copy_function=shutil.copy2)


def publish(src, dst):
    if sys.platform == "darwin":
        # RENAME_EXCL also refuses a concurrently created empty destination.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.renamex_np(os.fsencode(src), os.fsencode(dst), 4):
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), dst)
    else:
        if os.path.lexists(dst):
            raise FileExistsError(dst)
        src.rename(dst)


def migrate(pairs, *, apply=False):
    old_config, new_config = pairs[-1]
    source_settings = old_config / "settings.json"
    if source_settings.is_symlink() or not source_settings.is_file():
        raise ValueError("Нет обычного файла настроек исходного профиля")
    raw = source_settings.read_bytes()
    prefs = json.loads(raw)
    if not isinstance(prefs, dict):
        raise ValueError("Повреждён исходный профиль")
    sources = []
    for src, dst in pairs:
        if os.path.lexists(dst):
            raise FileExistsError(f"Цель уже существует, объединение отменено: {dst}")
        if src.is_symlink() or (src.exists() and not src.is_dir()):
            raise ValueError(f"Нужен обычный исходный каталог: {src}")
        if src.is_dir():
            sources.append((src, dst))
    if not apply:
        return len(sources)
    staged, published = [], []
    try:
        for src, dst in sources:
            root = Path(tempfile.mkdtemp(prefix=".ai_help-import-", dir=dst.parent))
            tmp = root / "profile"
            staged.append((root, tmp, dst))
            clone(src, tmp)
            tmp.chmod(0o700)
            if dst == new_config:
                config = tmp / "settings.json"
                if config.is_symlink() or config.read_bytes() != raw:
                    raise RuntimeError("Настройки изменились в процессе переноса")
                workspace = prefs.get("workspace") or {}
                old_ws, new_ws = pairs[0]
                if workspace.get("path") == str(old_ws) and old_ws.is_dir():
                    workspace["path"] = str(new_ws)
                    config.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
                config.chmod(0o600)
                if json.loads(config.read_bytes()) != prefs:
                    raise RuntimeError("Не удалось проверить сохранённые настройки")
                # Each local bridge must obtain its own token. Leave the old one intact.
                (tmp / "token").unlink(missing_ok=True)
            if dst == new_config and len(pairs) == 2:
                state = tmp / "state"
            elif len(pairs) == 3 and dst == pairs[1][1]:
                state = tmp
            else:
                continue
            if state.is_symlink():
                raise ValueError("Каталог состояния не должен быть ссылкой")
            for name in ("core-port.json", "ui.lock", "health.json", "screen-access-request.json",
                         "files-access-request.json"):
                (state / name).unlink(missing_ok=True)
            updates = state / "updates"
            if updates.is_symlink():
                updates.unlink()
            elif updates.is_dir():
                shutil.rmtree(updates)
        if source_settings.read_bytes() != raw:
            raise RuntimeError("Исходные настройки изменились, повторите перенос")
        for root, tmp, dst in staged:
            publish(tmp, dst)
            published.append((tmp, dst))
    except BaseException:
        for tmp, dst in reversed(published):
            dst.rename(tmp)
        raise
    finally:
        for root, _, _ in staged:
            shutil.rmtree(root, ignore_errors=True)
    return len(published)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Create an independent copy. Close both apps first.")
    args = parser.parse_args()
    try:
        count = migrate(locations(Path.home()), apply=args.apply)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Перенос отменён. {exc}\n")
    print(("Перенесено" if args.apply else "Готово к переносу") + f" каталогов: {count}")
