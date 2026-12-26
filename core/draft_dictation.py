"""Scoped literal dictation. A closed window must never leave capture on indefinitely."""
import re
import threading


def command(engine, cmd, args):
    owner = str(args.get("owner") or "")
    if not re.fullmatch(r"(hud|task)-[0-9a-f]{24}", owner):
        raise ValueError("Неизвестное поле диктовки")
    with engine._dictation_lock:
        if cmd == "draft_start":
            if engine.dictation_active or getattr(engine, "hold", None) is not None:
                raise ValueError("Уже идёт запись. Завершите её перед началом диктовки.")
            engine._draft_owner = owner
            try:
                result = engine.dictation_start()
            except Exception:
                engine._draft_owner = None
                raise
            session = result["session"]

            def expire():
                with engine._dictation_lock:
                    if engine._draft_owner == owner and engine._dictation_session == session:
                        engine.dictation_finish(keep_draft=True)

            engine._draft_timer = threading.Timer(120, expire)
            engine._draft_timer.daemon = True
            engine._draft_timer.start()
            return result
        if (getattr(engine, "_draft_owner", None) != owner
                or engine._dictation_session != args.get("session") or not engine.dictation_active):
            return {"ok": False, "state": "idle"}
        if cmd == "draft_cancel":
            return engine.dictation_cancel()
        if cmd == "draft_finish":
            return engine.dictation_finish(keep_draft=True)
        raise ValueError("Неизвестная команда диктовки")
