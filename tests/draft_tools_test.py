"""Fake STT, real command routes, no system microphone, clipboard, calendar or GUI."""
import os
import sys
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(os.environ.get("AI_HELP_TEST_ROOT", Path(__file__).resolve().parents[1]))
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "ui")]
from engine_commands import CommandsMixin
from engine_audio import AudioMixin


class Engine(CommandsMixin, AudioMixin):
    def __init__(self):
        self._dictation_lock = threading.RLock()
        self._dictation_session = 0
        self.dictation_active = self.muted = self.meeting = False
        self.state = "idle"
        self.events = []
        self.hold = None

    def set_state(self, state):
        self.state = state

    def emit(self, event, **payload):
        self.events.append((event, payload))

    def _dictation_layout_segments(self, text):
        raise AssertionError("A literal draft entered the command router")


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Command should not be allowed")


e = Engine()
e.bridge = SimpleNamespace(clients=[True])
e._say_quick = Mock()
assert e._window_cmd("Покажи мои задачи.")
assert e.events.pop()==("window", {"do":"studio", "page":"tasks"})
assert e._window_cmd("Открой календарь в студии!")
assert e.events.pop()==("window", {"do":"studio", "page":"calendar"})
assert not e._window_cmd("Открой задачи и удали их")
e.muted = True
task = {"owner": "task-" + "0"*24}
hud = {"owner": "hud-" + "1"*24}
rejected(lambda: e.command("draft_start", {}))
sid = e.command("draft_start", task)["session"]
rejected(lambda: e.command("draft_start", hud))
rejected(lambda: e.command("dictation_start", {}))
rejected(lambda: e.command("hold_start", {}))
assert not e.command("dictation_finish", {"submit": True})["ok"]
assert not e.command("draft_cancel", dict(hud, session=sid))["ok"]
for phrase in ["Лира, вставить", "Скопировать", "Лира, переключи раскладку", "Текст, Лира"]:
    e._dictation_result(phrase, "fixture", sid)
    assert e.events[-1][1]["text"] == phrase
assert e.command("draft_finish", dict(task, session=sid))["ok"]
e._dictation_result("Хвост", "fixture", sid)
e._dictation_done(sid)
assert e.events[-1][1]["submit"] is False and e.muted
assert all(k=="draft_dictation" and v["owner"]==task["owner"] for k,v in e.events)
sid2 = e.command("draft_start", hud)["session"]
assert not e.command("draft_finish", dict(task, session=sid))["ok"]
e._dictation_result("Запоздалый результат", "fixture", sid)
assert e.events[-1][1]["state"]=="recording"
e._draft_timer.function()
assert e.dictation_finish_requested
e.command("draft_cancel", dict(hud, session=sid2))
assert not e.dictation_active and e._draft_owner is None
print("OK draft sessions, literal speech, timeout, FIFO and stale events")

with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)/"task"
    out = directory/"outputs"
    out.mkdir(parents=True)
    (out/"a.png").write_bytes(b"fixture")
    (out/"b.png").write_bytes(b"other")
    (out/"link.png").symlink_to(Path(tmp)/"private.png")
    (Path(tmp)/"private.png").write_bytes(b"outside")
    e.tasks = Mock()
    e.tasks.get.return_value = SimpleNamespace(dir=directory, data={"outputs":[{"path":"outputs/"+p} for p in ("a.png","link.png")]})
    with patch("engine_commands.STATE_DIR", Path(tmp)):
        shelf = lambda action="list", **kw:e.command("task_shelf", dict(action=action, **kw))
        rejected(lambda:shelf("add", task="a",path="outputs/b.png"))
        rejected(lambda:shelf("add", text="x"*50001))
        ref = shelf("add",task="a",path="outputs/a.png")["recent"][0]
        assert ref["path"]=="outputs/a.png"
        shelf("remove",id=ref["id"])
        for i in range(14):
            rows=shelf("add",text="Запись "+str(i))["recent"]
        assert len(rows)==12 and rows[-1]["text"]=="Запись 2"
        assert shelf("add",text="Запись 13")["recent"]==rows
        assert not list(Path(tmp).glob("*.json"))
        entry=rows[0]
        shelf("pin",id=entry["id"])
        assert shelf("clear")["pins"]==[entry]
        other=Engine()
        new=other.command("task_shelf",{})
        assert not new["recent"] and new["pins"]==[entry]
        assert other.command("task_shelf",dict(action="unpin",id=entry["id"]))["recent"]==[entry]
        assert Engine().command("task_shelf",{})["pins"]==[]
        assert not (Path(tmp)/"task-shelf-pins.json").stat().st_mode & 0o077
        print("OK shared shelf, references, limits, duplicates, persistence and unpin")
    preview = lambda p:e.command("task_preview_result", {"id":"a","path":"outputs/"+p})
    assert preview("a.png")["mime"]=="image/png"
    rejected(lambda:preview("b.png"))
    rejected(lambda:preview("link.png"))
    with (out/"a.png").open("wb") as stream:
        stream.truncate(8*1024*1024+1)
    rejected(lambda:preview("a.png"))
print("OK task preview, registration, symlink, size limit")

from calsync import meeting_link, parse_ics, occurrences
meet="https://meet.google.com/abc-defg-hij"
for link in (meet, "https://us02web.zoom.us/j/555?pwd=example", "https://teams.microsoft.com/l/meetup-join/test",
             "https://telemost.yandex.ru/j/555", "https://meet.jit.si/Example","https://sample.webex.com/meet/room"):
    assert meeting_link("Join ("+link+").")==link
for link in (meet.replace("https","http"),meet.replace(".com",".com.invalid"),meet.replace("meet.","user@meet."),"https://zoom.us/", "https://[a"):
    assert not meeting_link(link)
items=parse_ics("BEGIN:VEVENT\nUID:a\nDTSTART:20260630T090000\nDESCRIPTION:Join "+meet+"\nEND:VEVENT")
assert occurrences(items, datetime(2026,6,30),datetime(2026,7,1))[0]["join"]==meet
print("OK invitation links and host validation")

for enabled,meeting,minutes,expected in [(False,False,10,0),(True,True,10,0),(True,False,0,0),(True,False,10,1)]:
    e = Engine()
    e.meeting = meeting
    e.s = SimpleNamespace(get=lambda k,v:minutes if v=="remind_minutes" else enabled)
    e.stopping = Mock()
    e.stopping.is_set.side_effect = [False,False,True]
    e.push, e.announce = Mock(), Mock()
    e.calendars = Mock()
    e.calendars.public.return_value = {}
    event = dict(title="ТЕСТ",start=datetime.now()+timedelta(minutes=3),cid="c",allday=False)
    e.calendars.events.return_value = [event,dict(event,allday=True,title="Весь день"),dict(event,start=datetime.now()-timedelta(minutes=3))]
    e._calendar_loop()
    assert len([k for k,v in e.events if k=="calendar_alert"])==expected
    assert e.push.call_count == int(minutes>0)
print("OK calendar eligibility, deduplication and quiet mode")

if sys.platform == "darwin":
    from macshell import make_api, make_macos_menu
    api = make_api(SimpleNamespace(Api=object))()
    api._url = lambda page, query: page+query
    api._mac_menu_spec = []
    owner = Mock()
    for item in make_macos_menu(owner)[1].items[-3:]:
        item.function()
    owner.toggle_draft.assert_called_once()
    owner.open_settings.assert_any_call("tasks")
    owner.open_settings.assert_any_call("calendar")
    class Event:
        def __iadd__(self, cb):
            self.cb = cb
            return self
    def create(*a,**kw):
        assert kw["full_screen"] and kw["on_top"] and "calendar=1" in a[1]
        closed = Event()
        return SimpleNamespace(events=SimpleNamespace(closed=closed),destroy=lambda:closed.cb())
    with patch("webview.create_window",side_effect=create) as windows:
        for name in ["A","A","B"]:
            api.show_meeting_alert({"title":name})
        assert windows.call_count==1
        api.close_meeting_alert()
        assert windows.call_count==2
        api.close_meeting_alert()
        assert not api._calendar_window
        with patch.object(api,"open_url") as browse, patch("threading.Timer") as timer:
            api.show_meeting_alert({"title":"Test","place":meet})
            url=windows.call_args.args[1]
            assert "meet.google.com" in url and "abc-defg" not in url
            assert not api.close_meeting_alert("stale","join")
            browse.assert_not_called()
            assert api.close_meeting_alert(api._alert_id,"join")
            browse.assert_called_once_with(meet)
            for minutes in ("1","5"):
                api.show_meeting_alert({"title":"Later"})
                assert api.close_meeting_alert(api._alert_id,minutes)
                assert timer.call_args.args[0]==60*int(minutes)
            assert timer.return_value.start.call_count==2
        rejected(lambda:api.shelf_to_task("bad_id"))
    print("OK Mac menu, fullscreen queue, join and snooze")
