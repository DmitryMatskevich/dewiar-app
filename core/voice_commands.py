"""Editable literal voice templates. Parsing/preview never executes an action."""
import copy
import re


def norm(value):
    return ' '.join(str(value).casefold().replace('ё', 'е').strip(' «»"„“.,!?').split())


def action(key, title, verbs, slot='приложение'):
    return {'id': key, 'title': title, 'enabled': True,
            'phrases': [v if '{' in v else v + ' {' + slot + '}' for v in verbs]}


DEFAULT = {
    'defaults_revision': 13,
    'actions': [
        action('open', 'Открыть приложение', ['открой', 'открыть', 'отрыть', 'запусти', 'запустить']),
        action('quit', 'Закрыть приложение', ['закрой', 'закрыть', 'закрой окно', 'закрыть окно', 'заверши', 'завершить', 'отключи', 'отключить', 'выключи', 'выключить']),
        action('minimize', 'Свернуть приложение', ['сверни', 'свернуть']),
        action('focus', 'Переключиться на приложение', ['переключись на', 'переключиться на', 'перейди в', 'активируй', 'активировать',
               'покажи приложение', 'переведи фокус на', 'переключи фокус на', 'установи фокус на', 'фокус на', 'фокус', 'активная на', 'активное на',
               'сделай {приложение} активной', 'сделай {приложение} активным', 'сделай активной {приложение}', 'сделай активным {приложение}']),
        {'id': 'dnd_on', 'title': 'Включить «Не беспокоить» на Mac', 'enabled': True,
         'phrases': ['не беспокоить', 'переговоры', 'включи не беспокоить', 'включи режим не беспокоить', 'включи фокусировку не беспокоить']},
        {'id': 'dnd_off', 'title': 'Выключить «Не беспокоить» на Mac', 'enabled': True,
         'phrases': ['выключи не беспокоить', 'выключи режим не беспокоить', 'отключи не беспокоить', 'отключи режим не беспокоить']},
        {'id': 'input_english', 'title': 'Переключить набор на английский', 'enabled': True,
         'phrases': ['английский', 'лира английский', 'лира, английский', 'вера английский', 'вера, английский']},
        {'id': 'input_russian', 'title': 'Переключить набор на русский', 'enabled': True,
         'phrases': ['русский', 'лира русский', 'лира, русский', 'вера русский', 'вера, русский']},
        {'id': 'macbook_hidden_files', 'title': 'Переключить показ скрытых файлов на Mac', 'enabled': True,
         'phrases': ['скрытые файлы']},
        {'id': 'macbook_keep_awake', 'title': 'Не усыплять MacBook', 'enabled': True,
         'phrases': ['не отключать ноутбук', 'не отключать MacBook', 'не отключать макбук',
                     'не выключать ноутбук', 'не выключать MacBook', 'не выключать макбук',
                     'не усыплять ноутбук', 'не усыплять MacBook']},
        {'id': 'macbook_keep_display_awake', 'title': 'Не выключать экран MacBook', 'enabled': True,
         'phrases': ['не отключать экран', 'не отключать экран MacBook', 'не отключать экран макбука',
                     'не выключать экран', 'не выключать экран MacBook', 'не выключать дисплей']},
        {'id': 'macbook_allow_sleep', 'title': 'Разрешить MacBook переходить в режим сна', 'enabled': True,
         'phrases': ['отключать ноутбук', 'отключать MacBook', 'отключать макбук',
                     'разрешить ноутбуку засыпать', 'разрешить MacBook засыпать']},
        {'id': 'macbook_allow_display_sleep', 'title': 'Разрешить экрану выключаться', 'enabled': True,
         'phrases': ['отключать экран', 'отключать экран MacBook', 'отключать экран макбука',
                     'разрешить отключать экран', 'разрешить экрану выключаться']},
        {'id': 'macbook_active_windows', 'title': 'Показать активные окна MacBook', 'enabled': True,
         'phrases': ['активные окна', 'покажи активные окна', 'показать активные окна',
                     'открытые окна', 'покажи открытые окна', 'показать открытые окна']},
        action('yandex_search', 'Найти песню в Яндекс Музыке', ['найди песню', 'открой песню', 'включи песню', 'найди трек', 'включи трек'], 'запрос'),
    ],
    'applications': [
        {'name': 'Claude', 'target': 'Claude', 'aliases': ['клод', 'клод код']},
        {'name': 'Codex', 'target': 'com.openai.codex', 'aliases': ['codex', 'кодекс', 'чатджипити', 'джипити']},
        {'name': 'ai_help', 'target': 'ai_help', 'aliases': ['девиар', 'агент', 'ассистент', 'помощник']},
        {'name': 'Cursor', 'target': 'Cursor', 'aliases': ['курсор', 'редактор код']},
        {'name': 'Yandex Music', 'target': 'ru.yandex.desktop.music', 'aliases': ['yandex music', 'яндекс музыка', 'яндекс музыку', 'музыка', 'музыку', 'песни']},
        {'name': 'WhatsApp', 'target': 'WhatsApp', 'aliases': ['WhatsApp']},
        {'name': 'DeepSeek Harness', 'target': 'DeepSeek Harness', 'aliases': ['дипсиик']},
        {'name': 'Visual Studio Code', 'target': 'Code', 'aliases': ['вскод', 'вс код', 'visual studio code']},
        {'name': 'Safari', 'target': 'Safari', 'aliases': ['сафари']},
        {'name': 'Telegram', 'target': 'Telegram', 'aliases': ['телеграм', 'телеграмм']},
        {'name': 'Google Chrome', 'target': 'Google Chrome', 'aliases': ['хром', 'гугл хром']},
        {'name': 'Calculator', 'target': 'Calculator', 'aliases': ['калькулятор']},
        {'name': 'Terminal', 'target': 'Terminal', 'aliases': ['терминал']},
        {'name': 'Notes', 'target': 'Notes', 'aliases': ['заметки']},
        {'name': 'Pages', 'target': 'com.apple.Pages', 'aliases': ['pages', 'пейджес']},
        {'name': 'Calendar', 'target': 'Calendar', 'aliases': ['календарь']},
        {'name': 'Numbers', 'target': 'com.apple.iWork.Numbers', 'aliases': ['таблица', 'таблицу', 'таблицы', 'намберс']},
        {'name': 'LibreOffice', 'target': 'org.libreoffice.script', 'aliases': ['офис', 'либреофис', 'либре офис', 'linbreoffice']},
        {'name': 'Mail', 'target': 'com.apple.mail', 'aliases': ['почта', 'почту']},
        {'name': 'Contacts', 'target': 'com.apple.AddressBook', 'aliases': ['контакты', 'контакт', 'контактов']},
        {'name': 'TextEdit', 'target': 'TextEdit', 'aliases': ['текстэдит', 'текстовый редактор']},
        {'name': 'Finder', 'target': 'Finder', 'aliases': ['файндер']},
        {'name': 'System Settings', 'target': 'System Settings', 'aliases': ['настройки системы']},
        {'name': 'Yandex', 'target': 'Yandex', 'aliases': ['яндекс браузер', 'яндекс']},
        {'name': 'Ollama', 'target': 'Ollama', 'aliases': ['оллама']},
        {'name': 'Strata', 'target': 'Strata', 'aliases': ['страта']},
    ],
}
IDS = {a['id'] for a in DEFAULT['actions']}
MACBOOK_ACTION_IDS = ('macbook_hidden_files', 'macbook_keep_awake', 'macbook_keep_display_awake',
                      'macbook_allow_sleep', 'macbook_allow_display_sleep', 'macbook_active_windows')
LITERAL_ACTIONS = {'dnd_on', 'dnd_off', 'input_english', 'input_russian', *MACBOOK_ACTION_IDS}
ASSISTANT_REQUIRED_IDS = set(MACBOOK_ACTION_IDS)
QUERY_ACTIONS = {'yandex_search'}
NEW_APPLICATIONS = {'com.apple.iWork.Numbers', 'org.libreoffice.script', 'com.apple.mail', 'com.apple.AddressBook', 'com.apple.Pages'}


def config(value=None):
    result = copy.deepcopy(DEFAULT)
    if isinstance(value, dict):
        for key in ('actions', 'applications'):
            if key in value:
                result[key] = copy.deepcopy(value[key])
        if 'social_network_aliases' in value:
            saved_aliases = value['social_network_aliases']
            if isinstance(saved_aliases, dict) and isinstance(result.get('social_network_aliases'), dict):
                result['social_network_aliases'].update(copy.deepcopy(saved_aliases))
            else:
                result['social_network_aliases'] = copy.deepcopy(saved_aliases)
        # Add only newly introduced defaults to old saved editors. Never restore
        # removed aliases of older apps or replace a user's existing assignment.
        revision = value.get('defaults_revision', 1)
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise ValueError('Неверная версия настроек голосовых команд')
        if revision < 2:
            if isinstance(result['actions'], list) and all(isinstance(a, dict) for a in result['actions']):
                known = {a.get('id') for a in result['actions']}
                result['actions'].extend(copy.deepcopy(a) for a in DEFAULT['actions'] if a['id'] in LITERAL_ACTIONS and a['id'] not in known)
            if isinstance(result['applications'], list) and all(isinstance(a, dict) for a in result['applications']):
                used = {norm(x) for a in result['applications'] for x in [a.get('name', ''), a.get('target', '')] + (a.get('aliases') if isinstance(a.get('aliases'), list) else [])}
                for a in DEFAULT['applications']:
                    labels = {norm(x) for x in [a['name'], a['target']] + a['aliases']}
                    if a['target'] in NEW_APPLICATIONS and not labels.intersection(used):
                        result['applications'].append(copy.deepcopy(a)); used.update(labels)
        if revision < 4 and isinstance(result['actions'], list) and all(isinstance(a, dict) for a in result['actions']):
            known = {a.get('id') for a in result['actions']}
            result['actions'].extend(copy.deepcopy(a) for a in DEFAULT['actions']
                                     if a['id'] in {'input_english', 'input_russian'} and a['id'] not in known)
        if revision < 5 and isinstance(result['actions'], list):
            defaults = {a['id']: a for a in DEFAULT['actions']}
            for saved in result['actions']:
                if isinstance(saved, dict) and saved.get('id') in {'input_english', 'input_russian'}:
                    phrases = saved.get('phrases')
                    if isinstance(phrases, list):
                        phrases.extend(p for p in defaults[saved['id']]['phrases']
                                       if p.startswith('вера') and p not in phrases)
        if revision < 6 and isinstance(result['actions'], list):
            for saved in result['actions']:
                if isinstance(saved, dict) and saved.get('id') in {'input_english', 'input_russian'}:
                    phrases = saved.get('phrases')
                    bare = 'английский' if saved['id'] == 'input_english' else 'русский'
                    if isinstance(phrases, list) and bare not in phrases:
                        phrases.append(bare)
        if revision < 7 and isinstance(result['actions'], list) and all(isinstance(a, dict) for a in result['actions']):
            known = {a.get('id') for a in result['actions']}
            result['actions'].extend(copy.deepcopy(a) for a in DEFAULT['actions']
                                     if a['id'] in ASSISTANT_REQUIRED_IDS and a['id'] not in known)
        if revision < 8 and isinstance(result['actions'], list) and all(isinstance(a, dict) for a in result['actions']):
            known = {a.get('id') for a in result['actions']}
            result['actions'].extend(copy.deepcopy(a) for a in DEFAULT['actions']
                                     if a['id'] in {'macbook_keep_awake', 'macbook_keep_display_awake'}
                                     and a['id'] not in known)
        if revision < 9 and isinstance(result['actions'], list) and all(isinstance(a, dict) for a in result['actions']):
            known = {a.get('id') for a in result['actions']}
            result['actions'].extend(copy.deepcopy(a) for a in DEFAULT['actions']
                                     if a['id'] in {'macbook_allow_sleep', 'macbook_allow_display_sleep'}
                                     and a['id'] not in known)
        if revision < 11 and isinstance(result['actions'], list) and all(isinstance(a, dict) for a in result['actions']):
            known = {a.get('id') for a in result['actions']}
            result['actions'].extend(copy.deepcopy(a) for a in DEFAULT['actions']
                                     if a['id'] == 'macbook_active_windows' and a['id'] not in known)
        if revision < 12 and isinstance(result['applications'], list) and all(isinstance(a, dict) for a in result['applications']):
            used = {norm(x) for a in result['applications'] for x in [a.get('name', ''), a.get('target', '')] + (a.get('aliases') if isinstance(a.get('aliases'), list) else [])}
            for a in DEFAULT['applications']:
                labels = {norm(x) for x in [a['name'], a['target']] + a['aliases']}
                if a['target'] in NEW_APPLICATIONS and not labels.intersection(used):
                    result['applications'].append(copy.deepcopy(a)); used.update(labels)
        if isinstance(result['actions'], list):
            result['actions'] = [a for a in result['actions']
                                 if not (isinstance(a, dict) and a.get('id') == 'song_process')]
    return result


def validate(value):
    if not isinstance(value, dict):
        raise ValueError('Настройки команд должны быть объектом')
    c = config(value)
    if not isinstance(c['actions'], list) or not isinstance(c['applications'], list) or len(c['applications']) > 300:
        raise ValueError('Неверный список команд или приложений (не более 300 приложений)')
    seen, templates = set(), {}
    for a in c['actions']:
        if not isinstance(a, dict) or a.get('id') not in IDS or a['id'] in seen:
            raise ValueError('Неизвестное или повторяющееся действие')
        seen.add(a['id'])
        if not isinstance(a.get('title'), str) or not 1 <= len(a['title']) <= 120:raise ValueError('Укажите название действия')
        if not isinstance(a.get('enabled'), bool):raise ValueError('Укажите, включено ли действие')
        phrases = a.get('phrases')
        if not isinstance(phrases, list) or not 1 <= len(phrases) <= 100:
            raise ValueError('Для действия нужно от 1 до 100 фраз')
        slot = '{запрос}' if a['id'] in QUERY_ACTIONS else '{приложение}'
        for phrase in phrases:
            if a['id'] in LITERAL_ACTIONS:
                if not isinstance(phrase, str) or not 3 <= len(phrase) <= 160 or re.search(r'[{}\n\r]', phrase):
                    raise ValueError('Для фокусировки укажите цельную фразу без подстановок')
                key = norm(phrase)
                if key in templates:raise ValueError('Повторяющаяся фраза: ' + phrase)
                templates[key] = a['id']
                continue
            if not isinstance(phrase, str) or not 3 <= len(phrase) <= 160 or phrase.count(slot) != 1:
                raise ValueError('Каждая фраза должна содержать ровно один ' + slot)
            before, after = phrase.split(slot)
            if not before.strip() or re.search(r'[{}\n\r]', before + after):
                raise ValueError('Перед подстановкой нужно название команды; фигурные скобки — только для ' + slot)
            key = norm(phrase).replace(slot, '{цель}')
            if key in templates:raise ValueError('Повторяющаяся фраза: ' + phrase)
            templates[key] = a['id']
    if seen != IDS:raise ValueError('Нужно сохранить все встроенные действия; ненужное можно выключить')
    names = {}
    for app in c['applications']:
        if not isinstance(app, dict):raise ValueError('Неверная запись приложения')
        for key in ('name', 'target'):
            if not isinstance(app.get(key), str) or not app[key].strip() or len(app[key]) > 200:
                raise ValueError('Укажите название и системное имя приложения')
        aliases = app.get('aliases')
        if not isinstance(aliases, list) or len(aliases) > 100:raise ValueError('Не более 100 названий у приложения')
        for alias in [app['name'], app['target']] + aliases:
            if not isinstance(alias, str) or not norm(alias) or len(alias) > 200:raise ValueError('Пустое или слишком длинное название приложения')
            key = norm(alias)
            if key in names and names[key] != app['target']:
                raise ValueError('Название «' + alias + '» назначено разным приложениям')
            names[key] = app['target']
    social_aliases = c.get('social_network_aliases')
    if not isinstance(social_aliases, dict):
        raise ValueError('Названия соцсетей должны быть списком по каждой сети')
    unknown_platforms = set(social_aliases) - set(SOCIAL_SPEECH_NAMES)
    if unknown_platforms:
        raise ValueError('Неизвестная соцсеть в настройках названий')
    spoken_names = {}
    for platform in SOCIAL_SPEECH_NAMES:
        configured = social_aliases.get(platform, [])
        if not isinstance(configured, list) or len(configured) > 40:
            raise ValueError('Для каждой соцсети можно задать до 40 названий')
        aliases = list(SOCIAL_SPEECH_NAMES[platform]) + configured
        for alias in aliases:
            if not isinstance(alias, str) or not norm(alias) or len(alias) > 100:
                raise ValueError('Название соцсети не должно быть пустым или длиннее 100 символов')
            key = _plain(alias)
            if key in spoken_names and spoken_names[key] != platform:
                raise ValueError('Название «' + alias + '» назначено разным соцсетям')
            spoken_names[key] = platform
    return c


def target(name, c):
    key = norm(name)
    matches = {a['target'] for a in c['applications'] if key in {norm(v) for v in [a['name'], a['target']] + a['aliases']}}
    if len(matches) > 1:raise ValueError('Уточните приложение: ' + name)
    return next(iter(matches), name)


def parse(text, value=None, assistant_names=None):
    from media_intent import protected
    if protected(text):
        return None
    c = config(value)
    t = ' '.join(str(text).strip().split()).rstrip('.!')
    t = re.sub(r'^(?:пожалуйста[, ]+|(?:можешь|можно)\s+)', '', t, flags=re.I)
    matches = []
    for a in c['actions']:
        if a['id'] in LITERAL_ACTIONS:
            literal = re.sub(r'[, ]+пожалуйста$', '', t, flags=re.I)
            literal = ' '.join(re.sub(r'[.,!?;:]+', ' ', literal).split())
            phrases = [] if a['id'] in ASSISTANT_REQUIRED_IDS else list(a['phrases'])
            if a['id'] in {'input_english', 'input_russian'}:
                language = 'английский' if a['id'] == 'input_english' else 'русский'
                names = assistant_names or []
                if isinstance(names, str): names = [names]
                phrases.extend(f'{name} {language}' for name in names
                               if isinstance(name, str) and name.strip())
            if any(norm(literal) == norm(phrase) for phrase in phrases):
                matches.append((1000, {'action': a['id'], 'enabled': a['enabled'], 'title': a['title']}))
            if a['id'] in ASSISTANT_REQUIRED_IDS:
                names = assistant_names or []
                if isinstance(names, str): names = [names]
                named_phrases = [f'{name} {phrase}' for name in names
                                 if isinstance(name, str) and name.strip()
                                 for phrase in a['phrases']]
                if any(norm(literal) == norm(phrase) for phrase in named_phrases):
                    matches.append((1000, {'action': a['id'], 'enabled': a['enabled'], 'title': a['title']}))
            continue
        slot = '{запрос}' if a['id'] in QUERY_ACTIONS else '{приложение}'
        for phrase in a['phrases']:
            before, after = phrase.split(slot)
            pattern = re.escape(before.strip()) + r'\s+(.+?)' + (r'\s+' + re.escape(after.strip()) if after.strip() else '')
            candidate = re.sub(r'[, ]+пожалуйста$', '', t, flags=re.I) if slot == '{приложение}' else t
            m = re.fullmatch(pattern, candidate, re.I)
            if not m:continue
            name = m[1].strip(' «»"„“')
            if slot == '{приложение}':
                if re.search(r'\b(?:сайт|страниц|вкладк|задач|файл|папк|ссылк)\w*\b', t, re.I):continue
                name = re.sub(r'^(?:приложени[еяюи]|программ[ауы]|программе|окн(?:о|а|у|ом|е))\s+', '', name, flags=re.I).strip(' «»"„“')
                if re.fullmatch(r'(?:(?:на|в)\s+)?(?:приложени[еяюи]|программ[ауы]|программе|все(?:\s+приложения|\s+программы)?)', name, re.I):continue
            if name:
                request = {'action': a['id'], 'enabled': a['enabled'], 'title': a['title']}
                request['query' if slot == '{запрос}' else 'application'] = name if slot == '{запрос}' else target(name, c)
                matches.append((len(before) + len(after), request))
    if not matches:return None
    matches.sort(key=lambda x: x[0], reverse=True)
    best = [r for score, r in matches if score == matches[0][0]]
    if len({r['action'] for r in best}) > 1:raise ValueError('Команда соответствует нескольким действиям. Уточните фразы в настройках.')
    result = best[0]
    return result


def match_named_literal(text, action_id, value=None):
    """Match the command tail after the wake name was recognized by the speech pipeline."""
    c = config(value)
    action_ = next((a for a in c['actions'] if a.get('id') == action_id), None)
    if not action_:
        return None
    literal = norm(re.sub(r'[.,!?;:]+', ' ', str(text or '')).strip())
    if not literal or not any(literal == norm(phrase) for phrase in action_.get('phrases', [])):
        return None
    return {'action': action_id, 'enabled': action_['enabled'], 'title': action_['title']}


LAYOUT_IDS = ('input_english', 'input_russian')
DICTATION_DIRECT_IDS = MACBOOK_ACTION_IDS
_SEP = r'[\s,.:;!?…—–-]'


def _plain(value):
    """«Лира, Английский.» → «лира английский»: регистр, ё и знаки препинания не важны."""
    words = re.sub(r'[^\w-]+', ' ', str(value).casefold().replace('ё', 'е')).split()
    return ' '.join(w.strip('-') for w in words if w.strip('-'))


def _words_rx(plain):
    return (_SEP + '+').join(re.escape(w).replace('е', '[её]') for w in plain.split())


SOCIAL_SPEECH_NAMES = {
    'facebook': ('facebook', 'фейсбук', 'фейсбука', 'фейсбуке', 'фейсбуком', 'фейс бука'),
    'threads': ('threads', 'thread', 'тредс', 'тредсс', 'трендс', 'трендсс', 'тредсах', 'тредсами',
                'транс', 'трэнс', 'трэдс', 'нити'),
    'vk': ('вконтакте', 'в контакте', 'вк', 'в ка', 'vk'),
    'linkedin': ('linkedin', 'линкедин', 'линкед ин', 'линкедине', 'линкедином'),
    'instagram': ('instagram', 'инстаграм', 'инстаграме'),
    'youtube': ('youtube', 'ютуб', 'ютубе'),
    'pinterest': ('pinterest', 'пинтерест', 'пинтересте'),
    'x': ('x', 'икс', 'твиттер', 'твиттере'),
    'telegram': ('telegram', 'телеграм', 'телеграме'),
    'dzen': ('дзен', 'dzen', 'яндекс дзен'),
    'max': ('max', 'макс'),
}
SOCIAL_PLATFORM_LABELS = {
    'linkedin': 'LinkedIn', 'facebook': 'Facebook', 'threads': 'Threads', 'x': 'X', 'vk': 'ВКонтакте',
    'telegram': 'Telegram', 'pinterest': 'Pinterest', 'dzen': 'Яндекс Дзен', 'max': 'MAX',
    'youtube': 'YouTube', 'instagram': 'Instagram',
}
DEFAULT['social_network_aliases'] = {key: [] for key in SOCIAL_SPEECH_NAMES}
DEFAULT['social_network_aliases']['threads'] = ['трендс', 'тредс', 'транс', 'трэнс', 'трэдс', 'нити']


def social_open_command(text, assistant_names=(), value=None):
    """Разбирает «Лира, открой соцсеть Threads» и «открыть сеть ВКонтакте».
    Возвращает (текст до команды, название сети/закладки, id сети) либо None."""
    raw = ' '.join(str(text or '').split())
    if not raw:
        return None
    plain = _plain(raw)
    names = sorted({_plain(n) for n in assistant_names if isinstance(n, str) and _plain(n)}, key=len, reverse=True)
    c = config(value)
    aliases = c.get('social_network_aliases') or {}
    alias_map = {key: sorted({_plain(x) for x in list(SOCIAL_SPEECH_NAMES.get(key, ())) + list(aliases.get(key, ()))
                             if isinstance(x, str) and _plain(x)}, key=len, reverse=True)
                 for key in SOCIAL_SPEECH_NAMES}
    descriptor = r'(?:соц(?:сет|[еэ]т)\w*|социальн\w*\s+сет\w*|сет\w*)'
    verb = r'(?:открой|открыть|откройте|открывай|зайди(?:те)?\s+в|перейди(?:те)?\s+в|покажи(?:те)?)'
    command = r'(?:(?P<social_type>' + descriptor + r')|' + verb + r'(?:\s+(?P<social_type_after>' + descriptor + r'))?)'
    patterns = [command]
    if names:
        patterns = [r'(?:' + _words_rx(name) + r')\s+' + command for name in names] + patterns
    for pattern in patterns:
        match = re.search(r'(?<!\w)(?:' + pattern + r')(?:\s+(?P<target>[\w-]+(?:\s+[\w-]+){0,7}))?[.!?,;:…\s]*$', plain)
        if match:
            prefix_words = len(plain[:match.start()].split())
            prefix = ' '.join(raw.split()[:prefix_words]).rstrip(' ,;:—–-')
            spoken_target = _plain(match.group('target') or '')
            if not spoken_target:
                if match.group('social_type') or match.group('social_type_after'):
                    return prefix, '', ''
                continue
            resolved = next(((key, alias) for key, variants in alias_map.items() for alias in variants
                             if spoken_target == alias or spoken_target.startswith(alias + ' ')), None)
            if resolved:
                platform, alias = resolved
                suffix = spoken_target[len(alias):].strip()
                target = SOCIAL_PLATFORM_LABELS[platform] + ((' ' + suffix) if suffix else '')
                return prefix, target, platform
            # An explicit “сеть/соцсеть” may refer to a destination's own
            # voice_names in the social catalog, even before a platform alias is configured.
            if match.group('social_type') or match.group('social_type_after'):
                return prefix, spoken_target, ''
    # Short natural form: «Лира, ВКонтакте» / «Лира, Facebook ЦОД».
    # Require a known network name at the start so ordinary addressed dictation stays text.
    for name in names:
        match = re.search(r'(?<!\w)' + _words_rx(name) + r'\s+(?P<target>[\w-]+(?:\s+[\w-]+){0,7})[.!?,;:…\s]*$', plain)
        if not match:
            continue
        target = match.group('target')
        spoken_target = _plain(target)
        resolved = next(((key, alias) for key, variants in alias_map.items() for alias in variants
                         if spoken_target == alias or spoken_target.startswith(alias + ' ')), None)
        if not resolved:
            continue
        prefix_words = len(plain[:match.start()].split())
        prefix = ' '.join(raw.split()[:prefix_words]).rstrip(' ,;:—–-')
        platform, alias = resolved
        suffix = spoken_target[len(alias):].strip()
        target = SOCIAL_PLATFORM_LABELS[platform] + ((' ' + suffix) if suffix else '')
        return prefix, target, platform
    # After the wake name has already been consumed by the normal voice listener,
    # a single unambiguous network name still means “open this network”.
    for platform, variants in alias_map.items():
        if plain in variants:
            return '', SOCIAL_PLATFORM_LABELS[platform], platform
    return None


def layout_segments(text, value=None, assistant_names=()):
    """Продиктованный фрагмент → текст, команда раскладки или одиночная clipboard-команда.
    None — команды раскладки во фрагменте нет.

    Команда — отдельное предложение («… Английский. …», можно с именем: «Лира, английский»)
    или имя помощника с фразой внутри предложения, если после фразы конец предложения
    или знак препинания («пишу письмо, Лира, английский, dear John»). Без имени слово
    внутри предложения остаётся текстом («перевод на английский язык»)."""
    c = config(value)
    clipboard = {'копировать': 'copy', 'вставить': 'insert', 'ставить': 'insert'}
    names = sorted({_plain(n) for n in assistant_names or () if isinstance(n, str) and _plain(n)},
                   key=len, reverse=True)
    whole, core = {}, {}
    for a in c['actions']:
        if not isinstance(a, dict) or a.get('id') not in (*LAYOUT_IDS, *DICTATION_DIRECT_IDS) or not a.get('enabled'):
            continue
        for phrase in a.get('phrases') or []:
            p = _plain(phrase)
            if not p:
                continue
            bare = next((p[len(n) + 1:] for n in names if p.startswith(n + ' ')), p)
            named_keys = [n + ' ' + bare for n in names]
            for key in (named_keys if a['id'] in ASSISTANT_REQUIRED_IDS else [p, bare] + named_keys):
                whole.setdefault(key, a['id'])
            core.setdefault(bare, a['id'])
    if not core:
        return None
    inside = None
    if names:
        name_rx = '(?:' + '|'.join(_words_rx(n) for n in names) + r')(?!\w)'
        # после фразы — конец, знак препинания или следующее обращение («Лира английский Лира вставить» без точек)
        inside = re.compile(r'(?<!\w)' + name_rx + _SEP + r'+(?P<cmd>'
                            + '|'.join(_words_rx(p) for p in sorted(core, key=len, reverse=True))
                            + r')(?!\w)(?=\s*(?:[.,!?;:…—–-]|$|' + name_rx + r'))[\s.,!?;:…—–-]*', re.I)
    items = []
    for sentence in re.split(r'(?<=[.!?…])\s+', ' '.join(str(text or '').split())):
        if not sentence:
            continue
        clipboard_action = clipboard.get(_plain(sentence))
        if clipboard_action:
            items.append(('clipboard', clipboard_action))
            continue
        action = whole.get(_plain(sentence))
        if action is None and items and items[-1][0] == 'text' and _plain(items[-1][1]) in names:
            candidate = core.get(_plain(sentence))
            if candidate in DICTATION_DIRECT_IDS:
                action = candidate
        if action:
            # «Лира. Английский.» — распознаватель отделил имя точкой: это одна команда,
            # а не имя в конце черновика (оно отправило бы сообщение).
            if items and items[-1][0] == 'text' and _plain(items[-1][1]) in names:
                items.pop()
            items.append(('macbook', action) if action in DICTATION_DIRECT_IDS else ('layout', action))
            continue
        pos = 0
        for match in inside.finditer(sentence) if inside else ():
            before = sentence[pos:match.start()].rstrip(' ,;:—–-')
            if before.strip():
                items.append(('text', before))
            action_id = core[_plain(match['cmd'])]
            items.append(('macbook', action_id) if action_id in DICTATION_DIRECT_IDS else ('layout', action_id))
            pos = match.end()
        if sentence[pos:].strip():
            items.append(('text', sentence[pos:].strip()))
    if not any(kind in ('layout', 'clipboard', 'macbook') for kind, _ in items):
        return None
    merged = []
    for kind, value in items:
        if kind == 'text' and merged and merged[-1][0] == 'text':
            merged[-1] = ('text', merged[-1][1] + ' ' + value)
        else:
            merged.append((kind, value))
    return merged
