"""Named Mac application/window actions. No shell scripts, forced quits, clicks or arbitrary processes."""
import re
import subprocess
import json
import os
import sys
import time
from pathlib import Path
from macsys import applications


class AppNotFound(ValueError):pass


def norm(text):return ' '.join(str(text).casefold().replace('ё','е').strip(' «»".,').split())


def parse(text):
    t=' '.join(text.strip().split()).rstrip('.!')
    t=re.sub(r'^(?:пожалуйста[, ]+|(?:можешь|можно)\s+)', '', t, flags=re.I)
    t=re.sub(r'[, ]+пожалуйста$', '', t, flags=re.I)
    if re.search(r'\b(?:сайт|страниц|вкладк|задач|файл|папк|ссылк)\w*\b',t,re.I):return None
    from voice_commands import parse as parse_voice
    request=parse_voice(text)
    if request and request['action'] != 'yandex_search':
        return {k:v for k,v in request.items() if k not in ('enabled','title')}
    m=re.fullmatch(r'(?:перенеси|перемести|перенести|переместить)\s+(?:окно\s+)?(.+?)\s+на\s+(.+?)\s+(?:экран|монитор)',t,re.I)
    if m:return {'action':'move','application':m[1],'screen':m[2]}
    m=re.fullmatch(r'(?:перемести|переведи|перенеси|наведи)\s+(?:курсор|мышку|указатель|курсор мыши)\s+(?:к|на|в)\s+(?:окну\s+|окно\s+|приложение\s+)?(.+)',t,re.I)
    if m:return {'action':'cursor','application':m[1]}
    if re.fullmatch(r'(?:какие|покажи|список)\s+(?:подключены\s+)?(?:экраны|экранах|мониторы|мониторов)',t,re.I):return {'action':'screens'}
    return None


def resolve(query,rows,alias_config=None):
    from voice_commands import config, target
    aliases=config(alias_config)
    canonical=target(query,aliases)
    q=norm(canonical)
    exact=[r for r in rows if q in (norm(r.get('name', '')),norm(r.get('id', '')),norm(Path(r['path']).stem) if r.get('path') else '')]
    candidates=exact or [r for r in rows if len(q)>=3 and re.search(r'(?:^|\s)'+re.escape(q)+r'(?:\s|$)',norm(r['name']))]
    if not candidates:
        label=next((a['name'] for a in aliases['applications'] if norm(a['target']) == q),str(query))
        raise AppNotFound('Не найдено установленное приложение «'+label+'»')
    if len(candidates)>1:raise ValueError('Уточните приложение: '+', '.join(r['name'] for r in candidates[:8]))
    return candidates[0]


def permission():
    from ApplicationServices import AXIsProcessTrusted
    return {'granted':bool(AXIsProcessTrusted())}


def running():
    from AppKit import NSWorkspace
    result=[]
    for app in NSWorkspace.sharedWorkspace().runningApplications():
        try:
            # Policy 0 is a normal Dock application; policy 1 is an accessory
            # application (menu-bar utilities and helpers with a real UI).
            # The old ``!= 0`` filter silently dropped the latter, which made
            # the meeting/window list look incomplete.  Policy 2 is a
            # background-only process and is intentionally not an application
            # the user can close from the MacBook page.
            if app.activationPolicy() not in (0, 1) or app.isTerminated():continue
            # A localized name can fail to bridge for one process (PyObjC has
            # raised codec errors here). Keep that process searchable by its
            # stable bundle id and continue enumerating the rest of the apps.
            bundle_id=str(app.bundleIdentifier() or '')
            try:name=str(app.localizedName() or '')
            except Exception:name=''
            result.append({'name':name or bundle_id,'id':bundle_id,
                           'pid':int(app.processIdentifier()),'_app':app})
        except Exception:
            continue
    return result


def _bundle_path(app):
    """Return the stable .app path for an NSRunningApplication, if any."""
    try:
        url = app.bundleURL()
        path = str(url.path() if url is not None else "")
        return path if path.lower().endswith(".app") else ""
    except Exception:
        return ""


def _app_memory_gib(pid, app_path=""):
    """Best-effort RSS for one GUI application, including bundled helpers."""
    try:
        from device import memory_processes
        wanted = os.path.realpath(app_path) if app_path else ""
        for row in memory_processes(limit=128, include_dewiar=True):
            candidate = os.path.realpath(str(row.get("app_path") or ""))
            if wanted and candidate == wanted:
                return round(float(row.get("rss_gib") or 0), 2)
    except Exception:
        pass
    try:
        import psutil
        proc = psutil.Process(int(pid))
        total = proc.memory_info().rss
        for child in proc.children(recursive=True):
            try: total += child.memory_info().rss
            except (psutil.Error, OSError): pass
        return round(total / 2**30, 2)
    except Exception:
        return 0.0


def _all_application_windows(row):
    """List every AX window, including minimized/off-screen Spaces windows.

    This deliberately does not use CGWindowListCopyWindowInfo: that API's
    on-screen mode was the reason meeting lists missed windows on another
    Space or behind another application.
    """
    from ApplicationServices import AXUIElementCreateApplication, AXUIElementSetMessagingTimeout
    root = AXUIElementCreateApplication(row['pid'])
    AXUIElementSetMessagingTimeout(root, 2)
    result = []
    for element in _get(root, 'AXWindows') or []:
        AXUIElementSetMessagingTimeout(element, 2)
        title = str(_get(element, 'AXTitle') or '').strip()
        try: rect = _rect(element)
        except (ValueError, TypeError): rect = None
        result.append({'number': len(result) + 1, 'title': title or 'Без названия',
                       'subrole': str(_get(element, 'AXSubrole') or ''),
                       'minimized': bool(_get(element, 'AXMinimized')),
                       'fullscreen': bool(_get(element, 'AXFullScreen')),
                       'rect': rect})
    return result


def active_applications():
    """Return all open user applications, their memory and all AX windows.

    Accessibility is needed for the complete window inventory.  Even without
    it we still return every running application, so the user can see that the
    list is not limited to the windows currently visible on the screen.
    """
    if sys.platform != 'darwin':
        return {'supported': False, 'accessibility': False, 'applications': [],
                'message': 'Список приложений доступен только в версии ai_help для macOS.'}
    rows = running()
    try:
        access = bool(permission().get('granted'))
    except Exception:
        access = False
    result = []
    for row in rows:
        app = row['_app']
        app_path = _bundle_path(app)
        try: active = bool(app.isActive())
        except Exception: active = False
        try: policy = int(app.activationPolicy())
        except Exception: policy = 0
        windows_ = []
        if access:
            try: windows_ = _all_application_windows(row)
            except Exception: windows_ = []
        # Accessory policy also covers many macOS agents with no user window
        # (Accessibility, location, update and menu-bar helpers). Keep a real
        # accessory application when it owns a window, but don't turn this page
        # into a background-process dump.
        if policy == 1 and not windows_:
            continue
        protected = row['id'] in {'com.apple.finder', 'pro.ai-help.macos'}
        result.append({'name': row['name'], 'id': row['id'], 'pid': row['pid'],
                       'path': app_path, 'active': active, 'policy': policy,
                       'memory_gib': _app_memory_gib(row['pid'], app_path),
                       'windows': windows_, 'window_count': len(windows_),
                       'closable': not protected, 'protected': protected})
    result.sort(key=lambda item: (not item['active'], item['name'].casefold(), item['pid']))
    return {'supported': True, 'accessibility': access, 'applications': result,
            'count': len(result),
            'message': '' if access else 'Разрешите ai_help доступ в Универсальном доступе macOS, чтобы увидеть все окна, включая окна на других рабочих столах.'}


def force_quit_application(pid):
    """Force-quit exactly one freshly resolved application by PID."""
    if sys.platform != 'darwin':
        raise RuntimeError('Принудительное закрытие доступно только в версии ai_help для macOS')
    try: pid = int(pid)
    except (TypeError, ValueError): raise ValueError('Некорректный PID приложения') from None
    row = next((item for item in running() if item['pid'] == pid), None)
    if not row:
        raise ValueError('Приложение уже закрылось или список устарел. Обновите список.')
    if row['id'] in {'com.apple.finder', 'pro.ai-help.macos'}:
        raise ValueError('Finder и сам ai_help нельзя закрыть из этого раздела')
    app = row['_app']
    if not app.forceTerminate():
        raise ValueError('macOS не приняла принудительное закрытие «' + row['name'] + '»')
    for _ in range(20):
        try:
            if app.isTerminated():
                return {'closed': True, 'name': row['name'], 'pid': pid}
        except Exception: break
        time.sleep(.1)
    return {'closed': False, 'name': row['name'], 'pid': pid,
            'message': 'Принудительное закрытие «' + row['name'] + '» запрошено.'}


def screens():
    from AppKit import NSScreen
    from Quartz import CGMainDisplayID
    raw=list(NSScreen.screens());main_id=int(CGMainDisplayID())
    main=next((s for s in raw if int(s.deviceDescription()['NSScreenNumber'])==main_id),raw[0] if raw else None)
    if not main:return []
    top=main.frame().origin.y+main.frame().size.height
    result=[]
    for s in raw:
        f=s.visibleFrame();full=s.frame();sid=int(s.deviceDescription()['NSScreenNumber'])
        result.append({'id':sid,'name':str(s.localizedName()),'main':sid==main_id,
                       'x':float(f.origin.x),'y':float(top-f.origin.y-f.size.height),'w':float(f.size.width),'h':float(f.size.height),
                       'full':(float(full.origin.x),float(top-full.origin.y-full.size.height),float(full.size.width),float(full.size.height))})
    result.sort(key=lambda s:(not s['main'],s['x'],s['y'],s['id']))
    return [dict(s,number=i+1) for i,s in enumerate(result)]


def intersection(a,b):return max(0,min(a['x']+a['w'],b['x']+b['w'])-max(a['x'],b['x']))*max(0,min(a['y']+a['h'],b['y']+b['h'])-max(a['y'],b['y']))


def choose_screen(value,displays,rect):
    if not displays:raise ValueError('Нет доступных экранов')
    current=max(displays,key=lambda s:intersection(rect,s));q=norm(value or 'следующий')
    nums={'первый':1,'первом':1,'основной':1,'главный':1,'второй':2,'втором':2,'третий':3,'четвертый':4}
    number=int(q) if q.isdecimal() else nums.get(q)
    if number is not None:
        target=next((s for s in displays if s['number']==number),None)
        if not target:raise ValueError(f'Экран {number} не подключён; доступно {len(displays)}')
    elif q in ('другой','следующий','предыдущий'):
        if len(displays)<2:raise ValueError('Подключён только один экран')
        target=displays[(displays.index(current)+(-1 if q=='предыдущий' else 1))%len(displays)]
    elif q in ('левый','правый','верхний','нижний'):
        axis='x' if q in ('левый','правый') else 'y';sign=-1 if q in ('левый','верхний') else 1
        candidates=[s for s in displays if sign*(s[axis]-current[axis])>1]
        if not candidates:raise ValueError('В этом направлении другого экрана нет')
        target=min(candidates,key=lambda s:abs(s[axis]-current[axis]))
    else:raise ValueError('Укажите номер экрана, основной, другой, левый или правый')
    if target['id']!=current['id'] and target.get('full')==current.get('full'):
        raise ValueError('Экраны дублируются; для переноса нужен расширенный рабочий стол')
    return current,target


def fit(rect,source,target):
    w,h=min(rect['w'],target['w']),min(rect['h'],target['h'])
    rx=max(0,min(1,(rect['x']-source['x'])/max(1,source['w']-rect['w'])))
    ry=max(0,min(1,(rect['y']-source['y'])/max(1,source['h']-rect['h'])))
    return {'x':target['x']+rx*(target['w']-w),'y':target['y']+ry*(target['h']-h),'w':w,'h':h}


def _get(element,name):
    from ApplicationServices import AXUIElementCopyAttributeValue
    code,value=AXUIElementCopyAttributeValue(element,name,None)
    return value if code==0 else None


def _set(element,name,value):
    from ApplicationServices import AXUIElementSetAttributeValue
    code=AXUIElementSetAttributeValue(element,name,value)
    if code!=0:raise ValueError('Приложение не разрешило изменение окна ('+str(code)+')')


def _rect(window):
    from ApplicationServices import AXValueGetValue,kAXValueCGPointType,kAXValueCGSizeType
    p=_get(window,'AXPosition');s=_get(window,'AXSize')
    if p is None or s is None:raise ValueError('Не удалось прочитать положение окна')
    ok,pos=AXValueGetValue(p,kAXValueCGPointType,None);ok2,size=AXValueGetValue(s,kAXValueCGSizeType,None)
    if not ok or not ok2:raise ValueError('Недоступны координаты окна')
    return {'x':float(pos.x),'y':float(pos.y),'w':float(size.width),'h':float(size.height)}


# Accessibility actions are the desktop equivalent of Codex's computer-use
# tool: first inspect the visible controls, then address one control by its
# title/description and finally verify the returned result.  Coordinates are
# deliberately not accepted here; a stale coordinate can hit another app.
_UI_LIMIT = 180
_UI_ROLES = {"AXButton", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuItem",
             "AXTextField", "AXTextArea", "AXSearchField", "AXDateField", "AXTokenField", "AXComboBox", "AXSlider", "AXLink",
             "AXStaticText", "AXScrollArea", "AXWebArea", "AXGroup"}


def _ui_attrs(element):
    from ApplicationServices import AXUIElementCopyAttributeValue
    result = {}
    for key in ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXHelp", "AXPlaceholderValue", "AXEnabled", "AXValue", "AXFocused", "AXSettable"):
        try:
            code, value = AXUIElementCopyAttributeValue(element, key, None)
        except Exception:  # noqa: BLE001 — an inaccessible child must not abort the tree
            continue
        if code != 0 or value is None:
            continue
        if key == "AXValue" and str(result.get("AXSubrole", "")).lower().find("secure") >= 0:
            continue
        if key == "AXValue" and result.get("AXRole") in ("AXTextField", "AXTextArea") and "password" in str(result.get("AXTitle", "")).lower():
            continue
        if isinstance(value, (str, int, float, bool)):
            result[key] = value
    return result


def _ui_children(element):
    from ApplicationServices import AXUIElementCopyAttributeValue
    try:
        code, value = AXUIElementCopyAttributeValue(element, "AXChildren", None)
    except Exception:  # noqa: BLE001
        return []
    return list(value or []) if code == 0 else []


def _ui_tree(element, depth=0, state=None):
    """Build a bounded, serialisable accessibility tree and retain elements for actions."""
    state = state or {"elements": [], "count": 0}
    if state["count"] >= _UI_LIMIT or depth > 8:
        return None
    attrs = _ui_attrs(element)
    role = attrs.get("AXRole", "")
    if role not in _UI_ROLES and not attrs.get("AXTitle") and not attrs.get("AXDescription"):
        # Containers without a label are still traversed, but do not consume a
        # visible node in the result.
        children = [_ui_tree(child, depth + 1, state) for child in _ui_children(element)]
        return {"children": [x for x in children if x]} if any(children) else None
    state["count"] += 1
    index = len(state["elements"])
    state["elements"].append(element)
    node = {"index": index, "role": role}
    labels = {"title": "AXTitle", "description": "AXDescription", "help": "AXHelp", "placeholder": "AXPlaceholderValue",
              "value": "AXValue", "enabled": "AXEnabled", "focused": "AXFocused", "settable": "AXSettable"}
    for out, key in labels.items():
        if key in attrs and attrs[key] not in ("", None):
            value = attrs[key]
            if out == "value" and isinstance(value, str):
                value = value[:240]
            node[out] = value
    children = [_ui_tree(child, depth + 1, state) for child in _ui_children(element)]
    node["children"] = [x for x in children if x]
    return node


def _ui_label(node):
    return " ".join(str(node.get(k, "")) for k in ("title", "description", "help", "placeholder", "value", "role")).strip()


def _find_ui(root, target):
    state = {"elements": [], "count": 0}
    tree = _ui_tree(root, state=state)
    query = norm(target)
    if not query:
        raise ValueError("Укажите название кнопки, поля или другого элемента интерфейса")
    nodes = []
    def visit(node):
        if not node:
            return
        nodes.append(node)
        for child in node.get("children", []):
            visit(child)
    visit(tree)
    exact = [n for n in nodes if query == norm(_ui_label(n)) or query == norm(str(n.get("title", "")))]
    candidates = exact or [n for n in nodes if query in norm(_ui_label(n))]
    if not candidates:
        raise ValueError(f"В окне не найден элемент «{target}». Сначала выполните inspect и используйте точное название.")
    if len(candidates) > 1:
        labels = [(_ui_label(n) or n.get("role", "элемент"))[:80] for n in candidates[:6]]
        raise ValueError("Нашлось несколько элементов: " + "; ".join(labels) + ". Уточните target.")
    return state["elements"][candidates[0]["index"]], candidates[0], tree


def _activate_window(row, element):
    from AppKit import NSApplicationActivateIgnoringOtherApps
    from ApplicationServices import AXUIElementPerformAction
    app = row["_app"]
    app.unhide()
    if not app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps):
        raise ValueError("macOS не приняла переключение приложения")
    if AXUIElementPerformAction(element, "AXRaise") != 0:
        raise ValueError("Не удалось вывести выбранное окно вперёд")


def _window_item(row, args):
    root, items = windows(row)
    for _ in range(15):
        if items:
            break
        time.sleep(0.2)
        root, items = windows(row)
    if not items:
        raise ValueError("У приложения нет доступного обычного окна")
    index = args.get("window")
    if index is not None:
        if isinstance(index, bool) or not isinstance(index, int) or not 1 <= index <= len(items):
            raise ValueError("Укажите существующий номер окна")
        item = items[index - 1]
    else:
        focused = _get(root, "AXFocusedWindow")
        item = next((i for i in items if i["_element"] == focused), None)
        if item is None and len(items) > 1:
            raise ValueError("Несколько окон: укажите номер окна из списка")
        item = item or items[0]
    return root, item


def _key_event(key):
    import Quartz
    raw = str(key or "").strip().lower().replace("+", " ")
    parts = raw.split()
    if not parts:
        raise ValueError("Укажите клавишу: Enter, Tab, Escape, Cmd+A и т. п.")
    name = parts[-1]
    codes = {"return": 36, "enter": 36, "tab": 48, "space": 49, "backspace": 51, "delete": 117,
             "escape": 53, "esc": 53, "left": 123, "right": 124, "down": 125, "up": 126,
             "home": 115, "end": 119, "pageup": 116, "pagedown": 121}
    codes.update(dict(zip("abcdefghijklmnopqrstuvwxyz", (0, 11, 8, 2, 14, 3, 5, 4, 34, 38, 40, 37, 46,
                                                              45, 31, 35, 12, 15, 1, 17, 32, 9, 13, 7, 16, 6))))
    if name not in codes:
        raise ValueError("Неподдерживаемая клавиша. Используйте Enter, Tab, Escape, стрелки, Delete или Cmd/Ctrl + клавишу.")
    flags = 0
    flags |= Quartz.kCGEventFlagMaskCommand if "cmd" in parts or "command" in parts else 0
    flags |= Quartz.kCGEventFlagMaskControl if "ctrl" in parts or "control" in parts else 0
    flags |= Quartz.kCGEventFlagMaskShift if "shift" in parts else 0
    flags |= Quartz.kCGEventFlagMaskAlternate if "alt" in parts or "option" in parts else 0
    code = codes[name]
    down = Quartz.CGEventCreateKeyboardEvent(None, code, True)
    up = Quartz.CGEventCreateKeyboardEvent(None, code, False)
    for event in (down, up):
        Quartz.CGEventSetFlags(event, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
    return name


def _type_unicode(text):
    """Type Unicode without putting the user's text on the clipboard."""
    import Quartz
    down = Quartz.CGEventCreateKeyboardEvent(None, 0, True)
    up = Quartz.CGEventCreateKeyboardEvent(None, 0, False)
    Quartz.CGEventKeyboardSetUnicodeString(down, len(text), text)
    Quartz.CGEventKeyboardSetUnicodeString(up, len(text), text)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, down)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, up)


def windows(row):
    from ApplicationServices import AXUIElementCreateApplication,AXUIElementSetMessagingTimeout
    root=AXUIElementCreateApplication(row['pid']);AXUIElementSetMessagingTimeout(root,2)
    result=[]
    for element in _get(root,'AXWindows') or []:
        AXUIElementSetMessagingTimeout(element,2)
        if _get(element,'AXSubrole') not in (None,'AXStandardWindow'):continue
        try:rect=_rect(element)
        except ValueError:continue
        result.append({'number':len(result)+1,'title':str(_get(element,'AXTitle') or ''),'rect':rect,'_element':element})
    return root,result


def screenshot_window_action(pid, window_id, title, action):
    """Minimise/restore or enter/leave fullscreen on one listed screenshot window."""
    if action not in ('minimize', 'restore', 'fullscreen'):
        raise ValueError('Неизвестное действие с окном')
    if not permission()['granted']:
        raise PermissionError('Для управления окнами разрешите ai_help в настройках macOS → Конфиденциальность и безопасность → Универсальный доступ.')
    from ApplicationServices import AXUIElementCreateApplication, AXUIElementSetMessagingTimeout
    root = AXUIElementCreateApplication(int(pid))
    AXUIElementSetMessagingTimeout(root, 2)
    matches = []
    for element in _get(root, 'AXWindows') or []:
        AXUIElementSetMessagingTimeout(element, 2)
        number = _get(element, 'AXWindowNumber')
        try:
            if number is not None and int(number) == int(window_id):
                matches = [element]
                break
        except (TypeError, ValueError):
            pass
        if str(_get(element, 'AXTitle') or '') == str(title or ''):
            matches.append(element)
    if len(matches) != 1:
        raise ValueError('Не удалось однозначно найти окно. Обновите список окон и повторите действие.')
    element = matches[0]
    if action in ('minimize', 'restore'):
        _set(element, 'AXMinimized', action == 'minimize')
        if bool(_get(element, 'AXMinimized')) != (action == 'minimize'):
            raise ValueError('Приложение не подтвердило изменение состояния окна')
    else:
        entering = not bool(_get(element, 'AXFullScreen'))
        _set(element, 'AXFullScreen', entering)
        if bool(_get(element, 'AXFullScreen')) != entering:
            raise ValueError('Приложение не подтвердило полноэкранный режим')
    return {'action': action, 'minimized': bool(_get(element, 'AXMinimized')),
            'fullscreen': bool(_get(element, 'AXFullScreen'))}


def execute(args, alias_config=None):
    action=args.get('action');query=str(args.get('application') or '').strip()
    if action in ('dnd_on', 'dnd_off'):
        from mac_focus import set_dnd
        return set_dnd(action == 'dnd_on')
    if action in ('input_english', 'input_russian'):
        return set_input_language('English' if action == 'input_english' else 'Russian')
    if action not in ('screens','list','open','quit','focus','minimize','move','cursor','windows','inspect','click','type','key','scroll'):
        raise ValueError('Неизвестное действие с приложением')
    if action=='screens':return {'screens':screens()}
    # Prefer an already-running app: it may be installed outside the standard
    # bundle search paths, and `open -a` alone does not reliably raise its UI.
    if action=='open':
        try:
            active_rows=running()
        except Exception:  # AppKit enumeration can fail on localized names/builds.
            active_rows=[]
        try:
            row=resolve(query,active_rows,alias_config)
        except AppNotFound:
            row=resolve(query,applications(),alias_config)
            p=subprocess.run(['/usr/bin/open','-a',row['path']],capture_output=True,text=True,timeout=15)
            if p.returncode:raise ValueError('macOS не открыла приложение: '+row['name'])
            # Resolve the newly launched process by bundle id and explicitly
            # activate it so the command's contract includes moving focus.
            for _ in range(20):
                row=next((app for app in running() if app.get('id')==row.get('id')),None)
                if row:break
                time.sleep(.1)
            if not row:
                return {'message':'Приложение открыто. macOS пока не предоставила доступ к его окну.'}
        from AppKit import NSApplicationActivateIgnoringOtherApps
        app=row['_app']
        app.unhide()
        if not app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps):
            raise ValueError('Приложение «'+row['name']+'» открыто, но macOS не приняла переключение фокуса')
        return {'message':'Фокус переведён на приложение «'+row['name']+'».'}
    rows=running()
    if action=='list':return {'applications':[{k:v for k,v in row.items() if k!='_app'} for row in rows]}
    row=resolve(query,rows,alias_config);app=row['_app']
    if action=='quit':
        if row['id'] in ('com.apple.finder','pro.ai-help.macos'):raise ValueError('Это приложение не завершаю этой командой')
        if not app.terminate():raise ValueError('macOS не приняла запрос завершения')
        for _ in range(15):
            if app.isTerminated():return {'message':'Приложение «'+row['name']+'» закрыто.'}
            time.sleep(.1)
        return {'message':'Завершение «'+row['name']+'» запрошено. Если есть несохранённые документы, ответьте на диалог приложения; принудительное закрытие не применяется.'}
    from AppKit import NSApplicationActivateIgnoringOtherApps
    if action=='focus':
        app.unhide()
        if not app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps):raise ValueError('macOS не приняла переключение приложения')
        return {'message':'Переключение на «'+row['name']+'» запрошено.'}
    if action=='minimize':
        if not permission()['granted']:raise PermissionError('Разрешите ai_help: Системные настройки → Конфиденциальность и безопасность → Универсальный доступ. Затем повторите команду.')
        _,items=windows(row)
        if not items:raise ValueError('У приложения нет доступного обычного окна')
        index=args.get('window')
        if index is not None:
            if isinstance(index,bool) or not isinstance(index,int) or not 1<=index<=len(items):raise ValueError('Укажите существующий номер окна')
            items=[items[index-1]]
        if any(_get(item['_element'],'AXFullScreen') for item in items):
            raise ValueError('Выйдите из полноэкранного режима приложения и повторите команду')
        for item in items:
            element=item['_element']
            if not _get(element,'AXMinimized'):_set(element,'AXMinimized',True)
            if not _get(element,'AXMinimized'):raise ValueError('Приложение не подтвердило сворачивание окна')
        return {'message':'Окна приложения «'+row['name']+'» свёрнуты.', 'windows':len(items)}
    if action in ('inspect','click','type','key','scroll'):
        if not permission()['granted']:
            raise PermissionError('Разрешите ai_help: Системные настройки → Конфиденциальность и безопасность → Универсальный доступ. Затем повторите команду.')
        root, item = _window_item(row, args)
        element = item['_element']
        if action == 'inspect':
            state = {'elements': [], 'count': 0}
            tree = _ui_tree(element, state=state)
            return {'application': row['name'], 'window': item['number'], 'title': item['title'],
                    'tree': tree or {}, 'count': state['count'],
                    'next': 'Используйте title/description элемента как target для click или type.'}
        if action == 'key':
            _activate_window(row, element)
            return {'message': f"Клавиша «{_key_event(args.get('key'))}» отправлена в окно «{row['name']}»."}
        target = str(args.get('target') or '').strip()
        target_element, target_node, _ = _find_ui(element, target)
        role = target_node.get('role', '')
        if action == 'click':
            _activate_window(row, element)
            from ApplicationServices import AXUIElementPerformAction
            code = AXUIElementPerformAction(target_element, 'AXPress')
            if code != 0:
                raise ValueError(f"Элемент «{target}» не принимает нажатие (код macOS {code})")
            return {'message': f"Нажат элемент «{target}» в приложении «{row['name']}».", 'role': role}
        if action == 'type':
            if role not in ('AXTextField', 'AXTextArea', 'AXSearchField', 'AXDateField', 'AXTokenField', 'AXComboBox'):
                raise ValueError(f"«{target}» не является полем ввода (роль {role or 'неизвестна'})")
            if target_node.get('settable') is False:
                raise ValueError(f"Поле «{target}» не разрешает ввод")
            text = str(args.get('text') or '')
            if len(text) > 20000:
                raise ValueError('Слишком длинный ввод: максимум 20 000 символов')
            mode = str(args.get('mode') or 'replace').lower()
            if mode not in ('replace', 'append'):
                raise ValueError('mode должен быть replace или append')
            current = _get(target_element, 'AXValue') if mode == 'append' else ''
            value = (str(current or '') + text) if mode == 'append' else text
            _activate_window(row, element)
            method = 'accessibility'
            try:
                _set(target_element, 'AXValue', value)
            except ValueError:
                # Chromium/WebKit sometimes exposes a field as settable but
                # rejects AXValue.  Focus it and type through HID events,
                # without copying the text to the clipboard.
                from ApplicationServices import AXUIElementPerformAction
                if AXUIElementPerformAction(target_element, 'AXPress') != 0:
                    raise
                _type_unicode(text)
                method = 'keyboard'
            return {'message': f"Текст введён в поле «{target}» приложения «{row['name']}».", 'characters': len(text), 'mode': mode, 'method': method}
        if action == 'scroll':
            direction = norm(args.get('direction') or 'down')
            if direction not in ('up', 'down', 'left', 'right'):
                raise ValueError('direction должен быть up, down, left или right')
            _activate_window(row, element)
            from ApplicationServices import AXUIElementPerformAction
            action_name = {'up': 'AXScrollUp', 'down': 'AXScrollDown', 'left': 'AXScrollLeft', 'right': 'AXScrollRight'}[direction]
            code = AXUIElementPerformAction(target_element, action_name)
            if code != 0:
                raise ValueError(f"Элемент «{target}» не поддерживает прокрутку (код macOS {code})")
            return {'message': f"Прокрутка «{direction}» выполнена в «{target}» приложения «{row['name']}»."}
    if action not in ('move','cursor','windows'):raise ValueError('Неизвестное действие с приложением')
    if not permission()['granted']:raise PermissionError('Разрешите ai_help: Системные настройки → Конфиденциальность и безопасность → Универсальный доступ. Затем повторите команду.')
    root,items=windows(row)
    if action=='windows':return {'windows':[{k:v for k,v in item.items() if k!='_element'} for item in items]}
    if not items:raise ValueError('У приложения нет доступного обычного окна')
    index=args.get('window')
    if index is not None:
        if isinstance(index,bool) or not isinstance(index,int) or not 1<=index<=len(items):raise ValueError('Укажите существующий номер окна')
        item=items[index-1]
    else:
        focused=_get(root,'AXFocusedWindow')
        item=next((i for i in items if i['_element']==focused),None)
        if item is None and len(items)>1:raise ValueError('Несколько окон: укажите номер окна из списка')
        item=item or items[0]
    element=item['_element'];rect=item['rect']
    if _get(element,'AXFullScreen'):raise ValueError('Выйдите из полноэкранного режима приложения и повторите команду')
    if _get(element,'AXMinimized'):raise ValueError('Окно свёрнуто. Сначала разверните его')
    displays=screens()
    if action=='move':
        source,target=choose_screen(args.get('screen','другой'),displays,rect);new=fit(rect,source,target)
        from ApplicationServices import AXValueCreate,kAXValueCGPointType,kAXValueCGSizeType
        from Quartz import CGPointMake,CGSizeMake
        if new['w']!=rect['w'] or new['h']!=rect['h']:
            _set(element,'AXSize',AXValueCreate(kAXValueCGSizeType,CGSizeMake(new['w'],new['h'])))
            actual=_rect(element);new=fit(actual,source,target)
        _set(element,'AXPosition',AXValueCreate(kAXValueCGPointType,CGPointMake(new['x'],new['y'])))
        actual=_rect(element)
        if not (target['x']<=actual['x']+actual['w']/2<=target['x']+target['w'] and target['y']<=actual['y']+actual['h']/2<=target['y']+target['h']):raise ValueError('Приложение не подтвердило перенос на выбранный экран')
        return {'message':f"Окно «{row['name']}» перенесено на экран {target['number']}.",'screen':target['number'],'rect':actual}
    from ApplicationServices import AXUIElementPerformAction
    from Quartz import CGWarpMouseCursorPosition,CGPointMake
    app.unhide()
    if not app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps) or AXUIElementPerformAction(element,'AXRaise')!=0:
        raise ValueError('Не удалось вывести выбранное окно вперёд; курсор не перемещён')
    rect=_rect(element);visible=max(displays,key=lambda s:intersection(rect,s))
    x=max(visible['x']+1,min(visible['x']+visible['w']-1,rect['x']+rect['w']/2))
    y=max(visible['y']+1,min(visible['y']+visible['h']-1,rect['y']+rect['h']/2))
    if not rect['x']<=x<=rect['x']+rect['w'] or not rect['y']<=y<=rect['y']+rect['h']:raise ValueError('Окно вне видимой области экрана')
    if CGWarpMouseCursorPosition(CGPointMake(x,y))!=0:raise ValueError('macOS не переместила курсор')
    return {'message':'Курсор перемещён к окну «'+row['name']+'», без нажатия.','point':{'x':x,'y':y}}


def _desired_input_source(layout_ids, language):
    from mac_input_source import desired_input_source
    return desired_input_source(layout_ids, str(language).casefold())


def _input_source_worker(*args):
    """Use a main-thread subprocess even when the caller has no Cocoa run loop."""
    command = ([sys.executable, '--input-source-worker'] if getattr(sys, 'frozen', False)
               else [sys.executable, '-B', str(Path(__file__).with_name('mac_input_source.py'))])
    try:
        result = subprocess.run(command + list(args), capture_output=True, text=True,
                                encoding='utf-8', timeout=5,
                                env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    except subprocess.TimeoutExpired as error:
        raise RuntimeError('Служба переключения раскладки macOS не ответила вовремя') from error
    try:
        data = json.loads(result.stdout)
    except (ValueError, TypeError) as error:
        raise RuntimeError(f'Служба переключения раскладки macOS завершилась без ответа (код {result.returncode})') from error
    if not isinstance(data, dict):
        raise RuntimeError('Служба переключения раскладки macOS вернула неверный ответ')
    if result.returncode != 0 or data.get('ok') is not True:
        raise RuntimeError(data.get('error') or f'Ошибка переключения раскладки macOS (код {result.returncode})')
    return data


def set_input_language(language):
    """Select an enabled layout without native calls in the engine/UI threads."""
    desired = str(language).casefold()
    if desired not in ('english', 'russian'):
        raise ValueError('Выберите английскую или русскую раскладку')
    return _input_source_worker('select', desired)


def current_input_language():
    """Read the selected layout; the optional indicator must never crash the app."""
    try:
        return _input_source_worker('current')['language']
    except Exception:
        return ''
