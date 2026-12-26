"""Voice settings, persistence and routing. No real desktop or network actions."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
import voice_commands as vc
import tools
from settings import Settings
from engine_music import MusicMixin
from engine_commands import CommandsMixin


class VoiceCommandsTest(unittest.TestCase):
    def test_requested_aliases(self):
        for target, words in {
            'Claude': ['Клод', 'клод код'], 'com.openai.codex': ['кодекс', 'чатджипити', 'джипити'],
            'ai_help': ['агент', 'ассистент', 'помощник'], 'Cursor': ['курсор', 'редактор код'],
            'ru.yandex.desktop.music': ['музыка', 'песни'], 'WhatsApp': ['WhatsApp'], 'DeepSeek Harness': ['дипсиик'],
            'Code': ['вскод', 'вс код'],
            'com.apple.iWork.Numbers': ['таблица', 'таблицу', 'таблицы', 'Numbers'],
            'org.libreoffice.script': ['офис', 'LibreOffice', 'LinbreOffice'],
            'com.apple.mail': ['почта', 'почту', 'mail'],
            'com.apple.AddressBook': ['контакты', 'контакт', 'Contacts'],
            'com.apple.Pages': ['Pages', 'пейджес'],
        }.items():
            for word in words:
                with self.subTest(word=word):self.assertEqual(vc.parse('открой ' + word)['application'], target)
        vscode = next(a for a in vc.DEFAULT['applications'] if a['target'] == 'Code')
        self.assertNotIn('код', vscode['aliases'])

    def test_dnd_literal_commands_are_explicit_and_not_substring_matches(self):
        for phrase in ['не беспокоить', 'переговоры', 'включи режим не беспокоить', 'Пожалуйста, не беспокоить', 'переговоры, пожалуйста']:
            self.assertEqual(vc.parse(phrase)['action'], 'dnd_on', phrase)
        self.assertEqual(vc.parse('выключи не беспокоить')['action'], 'dnd_off')
        for phrase in ['запланируй переговоры завтра', 'что значит не беспокоить', 'у меня переговоры завтра', 'не включай режим не беспокоить']:
            self.assertIsNone(vc.parse(phrase), phrase)
        c = vc.config(); next(a for a in c['actions'] if a['id'] == 'dnd_on')['enabled'] = False
        self.assertFalse(vc.parse('переговоры', c)['enabled'])
        self.assertIsNone(vc.parse('таблица'))
        self.assertIsNone(vc.parse('открой таблицу из файла'))

    def test_keyboard_layout_literal_commands(self):
        for phrase in ['Лира русский', 'Лира, русский', 'Лира. Русский.', 'Вера русский']:
            with self.subTest(phrase=phrase): self.assertEqual(vc.parse(phrase)['action'], 'input_russian')
        for phrase in ['Лира английский', 'Лира, английский', 'Лира. Английский.', 'Вера английский']:
            with self.subTest(phrase=phrase): self.assertEqual(vc.parse(phrase)['action'], 'input_english')
        for old_phrase in ['переключить английский', 'шрифт русский', 'клавиатура английский', 'набор русский']:
            self.assertIsNone(vc.parse(old_phrase), old_phrase)
        self.assertEqual(vc.parse('Патрик. Русский.', assistant_names=['Патрик'])['action'], 'input_russian')
        self.assertEqual(vc.parse('Эва английский', assistant_names=['Эва'])['action'], 'input_english')

    def test_hidden_files_voice_command_requires_an_assistant_name(self):
        self.assertIsNone(vc.parse('скрытые файлы'))
        self.assertEqual(vc.parse('Лира, скрытые файлы', assistant_names=['Лира'])['action'], 'macbook_hidden_files')
        self.assertEqual(vc.parse('Вера. Скрытые файлы.', assistant_names=['Вера'])['action'], 'macbook_hidden_files')
        self.assertIsNone(vc.parse('покажи скрытые файлы', assistant_names=['Лира']))
        self.assertIsNone(vc.parse('Лира, покажи скрытые файлы', assistant_names=['Лира']))
        self.assertEqual(vc.match_named_literal('скрытые файлы.', 'macbook_hidden_files')['action'], 'macbook_hidden_files')

    def test_active_windows_voice_command_opens_macbook_inventory(self):
        for phrase in ['активные окна', 'покажи активные окна', 'показать открытые окна']:
            with self.subTest(phrase=phrase):
                self.assertIsNone(vc.parse(phrase, assistant_names=['Лира']))
                parsed = vc.parse('Лира, ' + phrase, assistant_names=['Лира'])
                self.assertEqual(parsed['action'], 'macbook_active_windows')
                self.assertEqual(vc.match_named_literal(phrase, 'macbook_active_windows')['action'], 'macbook_active_windows')

    def test_close_window_voice_alias_resolves_application(self):
        self.assertEqual(vc.parse('закрой окно Safari')['action'], 'quit')
        self.assertEqual(vc.parse('закрой окно Safari')['application'], 'Safari')
        self.assertEqual(vc.parse('закрой приложение Pages')['application'], 'com.apple.Pages')
        self.assertEqual(vc.parse('закрой окно Pages')['application'], 'com.apple.Pages')

    def test_sleep_voice_commands_require_assistant_name_and_are_idempotent_actions(self):
        cases = {
            'не отключать ноутбук': 'macbook_keep_awake',
            'не отключать MacBook': 'macbook_keep_awake',
            'не отключать экран': 'macbook_keep_display_awake',
            'не отключать экран MacBook': 'macbook_keep_display_awake',
            'отключать ноутбук': 'macbook_allow_sleep',
            'отключать экран': 'macbook_allow_display_sleep',
        }
        for phrase, action in cases.items():
            with self.subTest(phrase=phrase):
                self.assertIsNone(vc.parse(phrase, assistant_names=['Лира']))
                parsed = vc.parse('Лира, ' + phrase + '.', assistant_names=['Лира'])
                self.assertEqual(parsed['action'], action)
                self.assertTrue(parsed['enabled'])
                self.assertEqual(vc.match_named_literal(phrase, action)['action'], action)
        self.assertEqual(vc.parse('Вера, не отключать экран', assistant_names=['Вера'])['action'],
                         'macbook_keep_display_awake')
        self.assertEqual(vc.parse('Лира, отключать ноутбук', assistant_names=['Лира'])['action'],
                         'macbook_allow_sleep')

    def test_sleep_voice_commands_are_direct_dictation_actions(self):
        self.assertEqual(vc.layout_segments('Лира, не отключать ноутбук.', None, ['Лира']),
                         [('macbook', 'macbook_keep_awake')])
        self.assertEqual(vc.layout_segments('Пишу письмо. Лира, не отключать экран.', None, ['Лира']),
                         [('text', 'Пишу письмо.'), ('macbook', 'macbook_keep_display_awake')])
        self.assertEqual(vc.layout_segments('Лира, отключать ноутбук.', None, ['Лира']),
                         [('macbook', 'macbook_allow_sleep')])
        self.assertEqual(vc.layout_segments('Лира, отключать экран.', None, ['Лира']),
                         [('macbook', 'macbook_allow_display_sleep')])
        self.assertIsNone(vc.layout_segments('не отключать экран', None, ['Лира']))

    def test_sleep_voice_commands_run_without_confirmation_or_chat_reply(self):
        from types import MethodType, SimpleNamespace
        config = vc.config()
        manager = Mock()
        manager.state.return_value = {'keep_display_awake': False}
        manager.set_sleep_prevention.return_value = {'keep_awake': True, 'keep_display_awake': False}
        settings = SimpleNamespace(get=lambda *args: config, update=Mock(), snapshot=lambda: {'macbook': {'keep_awake': True, 'keep_display_awake': False}})
        engine = SimpleNamespace(s=settings, macbook_controls=manager, emit=Mock(), note=Mock(),
                                 state='listening', set_state=Mock())
        engine._run_macbook_voice_command = MethodType(MusicMixin._run_macbook_voice_command, engine)
        self.assertTrue(MusicMixin._dispatch_macbook_command(engine, 'не отключать ноутбук'))
        manager.set_sleep_prevention.assert_called_once_with(True, False)
        settings.update.assert_called_once_with({'macbook': {'keep_awake': True, 'keep_display_awake': False}})
        engine.emit.assert_any_call('voice_command', action='macbook_keep_awake', status='done')
        engine.note.assert_not_called()
        engine.set_state.assert_called_once_with('idle')

        manager.reset_mock(); settings.update.reset_mock(); engine.emit.reset_mock(); engine.set_state.reset_mock()
        manager.state.return_value = {'keep_display_awake': False}
        manager.set_sleep_prevention.return_value = {'keep_awake': True, 'keep_display_awake': True}
        settings.snapshot = lambda: {'macbook': {'keep_awake': True, 'keep_display_awake': True}}
        self.assertTrue(MusicMixin._dispatch_macbook_command(engine, 'не отключать экран'))
        manager.set_sleep_prevention.assert_called_once_with(True, True)
        settings.update.assert_called_once_with({'macbook': {'keep_awake': True, 'keep_display_awake': True}})
        engine.emit.assert_any_call('voice_command', action='macbook_keep_display_awake', status='done')
        engine.note.assert_not_called()
        engine.set_state.assert_called_once_with('idle')

        manager.reset_mock(); settings.update.reset_mock(); engine.emit.reset_mock(); engine.set_state.reset_mock()
        manager.state.return_value = {'keep_display_awake': True}
        manager.set_sleep_prevention.return_value = {'keep_awake': False, 'keep_display_awake': True}
        settings.snapshot = lambda: {'macbook': {'keep_awake': False, 'keep_display_awake': True}}
        self.assertTrue(MusicMixin._dispatch_macbook_command(engine, 'отключать ноутбук'))
        manager.set_sleep_prevention.assert_called_once_with(False, True)
        settings.update.assert_called_once_with({'macbook': {'keep_awake': False, 'keep_display_awake': True}})
        engine.emit.assert_any_call('voice_command', action='macbook_allow_sleep', status='done')
        engine.note.assert_not_called()
        engine.set_state.assert_called_once_with('idle')

        manager.reset_mock(); settings.update.reset_mock(); engine.emit.reset_mock(); engine.set_state.reset_mock()
        manager.state.return_value = {'keep_display_awake': True}
        manager.set_sleep_prevention.return_value = {'keep_awake': True, 'keep_display_awake': False}
        settings.snapshot = lambda: {'macbook': {'keep_awake': True, 'keep_display_awake': False}}
        self.assertTrue(MusicMixin._dispatch_macbook_command(engine, 'отключать экран'))
        manager.set_sleep_prevention.assert_called_once_with(True, False)
        settings.update.assert_called_once_with({'macbook': {'keep_awake': True, 'keep_display_awake': False}})
        engine.emit.assert_any_call('voice_command', action='macbook_allow_display_sleep', status='done')
        engine.note.assert_not_called()
        engine.set_state.assert_called_once_with('idle')

    def test_hidden_files_dictation_command_is_not_inserted_as_text(self):
        self.assertEqual(vc.layout_segments('Лира, скрытые файлы.', None, ['Лира']),
                         [('macbook', 'macbook_hidden_files')])
        self.assertEqual(vc.layout_segments('Лира. Скрытые файлы.', None, ['Лира']),
                         [('macbook', 'macbook_hidden_files')])
        self.assertEqual(vc.layout_segments('Напиши, Лира, скрытые файлы, дальше.', None, ['Лира']),
                         [('text', 'Напиши'), ('macbook', 'macbook_hidden_files'), ('text', 'дальше.')])
        self.assertIsNone(vc.layout_segments('скрытые файлы', None, ['Лира']))

    def test_hidden_files_command_runs_silently_without_model(self):
        from types import MethodType, SimpleNamespace
        config = vc.config()
        manager = Mock()
        manager.state.return_value = {'show_hidden_files': False}
        manager.set_hidden_files.return_value = {'show_hidden_files': True}
        settings = SimpleNamespace(get=lambda *args: config, update=Mock(), snapshot=lambda: {'macbook': {'show_hidden_files': True}})
        engine = SimpleNamespace(s=settings, macbook_controls=manager, emit=Mock(), note=Mock(), state='listening', set_state=Mock())
        engine._run_macbook_voice_command = MethodType(MusicMixin._run_macbook_voice_command, engine)
        with patch.object(tools, 'MAC', True):
            self.assertTrue(MusicMixin._dispatch_macbook_command(engine, 'скрытые файлы'))
        manager.set_hidden_files.assert_called_once_with(True)
        settings.update.assert_called_once_with({'macbook': {'show_hidden_files': True}})
        engine.emit.assert_any_call('voice_command', action='macbook_hidden_files', status='done')
        engine.note.assert_not_called()
        engine.set_state.assert_called_once_with('idle')
        self.assertFalse(hasattr(engine, 'ask'))

    def test_keyboard_layout_command_switches_silently(self):
        config = vc.config()
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *_: config),
                                 personas=SimpleNamespace(all=lambda: [{'name': 'Патрик'}]),
                                 toolbox=Mock(), _say_quick=Mock(), confirm=Mock(return_value=False))
        engine.toolbox.policy.return_value = (True, True)
        with patch.object(tools, 'MAC', True), patch.object(tools, 't_control_mac_app', return_value='Включена русская раскладка.') as run:
            self.assertTrue(MusicMixin._pc_cmd(engine, 'Патрик. Русский.'))
        self.assertEqual(run.call_args.args[0]['action'], 'input_russian')
        engine.confirm.assert_not_called()
        engine._say_quick.assert_not_called()

    def test_layout_segments_in_dictation(self):
        names = ['Лира', 'Патрик']
        self.assertEqual(vc.layout_segments('Английский', None, names), [('layout', 'input_english')])
        self.assertEqual(vc.layout_segments('Лира, русский.', None, names), [('layout', 'input_russian')])
        self.assertEqual(vc.layout_segments('Лира. Английский.', None, names), [('layout', 'input_english')])
        self.assertEqual(vc.layout_segments('Привет. Английский. Hello.', None, names),
                         [('text', 'Привет.'), ('layout', 'input_english'), ('text', 'Hello.')])
        self.assertEqual(vc.layout_segments('Пишу, Патрик, русский, дальше', None, names),
                         [('text', 'Пишу'), ('layout', 'input_russian'), ('text', 'дальше')])
        self.assertEqual(vc.layout_segments('Лира английский Лира вставить', None, names),
                         [('layout', 'input_english'), ('text', 'Лира вставить')])
        self.assertEqual(vc.layout_segments('Копировать', None, names), [('clipboard', 'copy')])
        self.assertEqual(vc.layout_segments('Вставить.', None, names), [('clipboard', 'insert')])
        self.assertEqual(vc.layout_segments('Ставить.', None, names), [('clipboard', 'insert')])
        self.assertEqual(vc.layout_segments('Привет. Копировать. Дальше.', None, names),
                         [('text', 'Привет.'), ('clipboard', 'copy'), ('text', 'Дальше.')])
        for text in ['надо копировать', 'копировать текст', 'скопировать', 'Лира, копировать',
                     'вставить текст', 'Лира, вставить']:
            self.assertIsNone(vc.layout_segments(text, None, names), text)
        for text in ['Перевод на английский язык.', 'Лира, английский язык сложный.', 'Русский язык', 'Обычный текст']:
            self.assertIsNone(vc.layout_segments(text, None, names), text)
        off = vc.config()
        for action in off['actions']:
            if action['id'] == 'input_english': action['enabled'] = False
        self.assertIsNone(vc.layout_segments('Английский.', off, names))
        self.assertEqual(vc.layout_segments('Русский.', off, names), [('layout', 'input_russian')])
        custom = vc.config()
        for action in custom['actions']:
            if action['id'] == 'input_english': action['phrases'] = ['лира инглиш']
        self.assertEqual(vc.layout_segments('Инглиш.', custom, names), [('layout', 'input_english')])
        self.assertIsNone(vc.layout_segments('Английский.', custom, names))

    def test_dictation_layout_switch_is_silent(self):
        engine = SimpleNamespace(toolbox=Mock(), note=Mock(), emit=Mock(), emit_keyboard_layout=Mock(), _say_quick=Mock())
        engine.toolbox.policy.return_value = (True, True)
        with patch.object(tools, 't_control_mac_app', return_value='Включена английская раскладка.') as run:
            self.assertTrue(MusicMixin._switch_input_layout(engine, 'input_english'))
        self.assertEqual(run.call_args.args[0], {'action': 'input_english'})
        engine.note.assert_not_called(); engine._say_quick.assert_not_called()
        with patch.object(tools, 't_control_mac_app', side_effect=ValueError('В настройках macOS не включена английская раскладка клавиатуры')):
            self.assertFalse(MusicMixin._switch_input_layout(engine, 'input_english'))
        engine.note.assert_called_once()
        engine.toolbox.policy.return_value = (False, False)
        with patch.object(tools, 't_control_mac_app') as run:
            self.assertFalse(MusicMixin._switch_input_layout(engine, 'input_russian'))
        run.assert_not_called()

    def test_numbers_missing_names_the_app_instead_of_bundle_id(self):
        import mac_control
        with self.assertRaisesRegex(mac_control.AppNotFound, '«Numbers»'):
            mac_control.resolve('com.apple.iWork.Numbers', [])

    def test_new_defaults_migrate_without_replacing_user_choices(self):
        c = vc.config(); c.pop('defaults_revision')
        c['applications'] = [a for a in c['applications'] if a['target'] not in vc.NEW_APPLICATIONS]
        c['actions'] = [a for a in c['actions'] if a['id'] not in vc.LITERAL_ACTIONS]
        c['applications'][0]['aliases'] = ['мой клод']
        next(a for a in c['applications'] if a['name'] == 'Cursor')['aliases'].append('офис')
        migrated = vc.validate(c)
        self.assertEqual(vc.parse('открой офис', migrated)['application'], 'Cursor')
        self.assertEqual(vc.parse('открой таблицу', migrated)['application'], 'com.apple.iWork.Numbers')
        self.assertEqual(vc.parse('переговоры', migrated)['action'], 'dnd_on')
        self.assertEqual(vc.target('клод', migrated), 'клод')
        migrated['applications'] = [a for a in migrated['applications'] if a['target'] != 'com.apple.iWork.Numbers']
        self.assertEqual(vc.target('таблица', vc.config(migrated)), 'таблица')

    def test_focus_routes_without_model_and_obeys_tool_permissions(self):
        c = vc.config()
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *args: c), toolbox=Mock(), _say_quick=Mock())
        engine.toolbox.policy.return_value = (True, False)
        with patch.object(tools, 'MAC', True), patch.object(tools, 't_control_mac_app', return_value='Включено') as run:
            self.assertTrue(MusicMixin._pc_cmd(engine, 'переговоры'))
            self.assertEqual(run.call_args.args[0], {'action': 'dnd_on'})
            run.reset_mock()
            next(a for a in c['actions'] if a['id'] == 'dnd_on')['enabled'] = False
            self.assertTrue(MusicMixin._pc_cmd(engine, 'переговоры'))
            run.assert_not_called()

    def test_pages_quit_routes_to_mac_control_with_bundle_id(self):
        c = vc.config()
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *args: c), toolbox=Mock(), _say_quick=Mock())
        engine.toolbox.policy.return_value = (True, False)
        with patch.object(tools, 'MAC', True), patch.object(tools, 't_control_mac_app', return_value='Приложение «Pages» закрыто.') as run:
            self.assertTrue(MusicMixin._pc_cmd(engine, 'закрой приложение Pages'))
        self.assertEqual(run.call_args.args[0], {'action': 'quit', 'application': 'com.apple.Pages'})

    def test_focus_preview_and_validation_do_not_change_system(self):
        c = vc.config()
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *args: c), toolbox=Mock())
        engine.toolbox.policy.return_value = (True, False)
        with patch('mac_focus.set_dnd') as run:
            result = CommandsMixin.command(engine, 'voice_command_test', {'text': 'переговоры'})
            self.assertEqual(result['action'], 'dnd_on'); run.assert_not_called()
        next(a for a in c['actions'] if a['id'] == 'dnd_on')['phrases'] = ['режим {приложение}']
        with self.assertRaisesRegex(ValueError, 'без подстановок'):vc.validate(c)

    def test_yandex_song_template_precedes_generic_open(self):
        song = 'Земфира — Хочешь & Live 2026'
        for verb in ['найди', 'открой', 'включи']:
            result = vc.parse(verb + ' песню ' + song)
            self.assertEqual(result['action'], 'yandex_search'); self.assertEqual(result['query'], song)
        self.assertEqual(vc.parse('открой музыку')['application'], 'ru.yandex.desktop.music')
        self.assertEqual(vc.parse('найди песню Пожалуйста')['query'], 'Пожалуйста')

    def test_old_song_processing_voice_action_is_pruned(self):
        old = vc.config()
        old['defaults_revision'] = 9
        old['actions'].append({'id':'song_process','title':'Обработать песню','enabled':True,
                               'phrases':['обработать песню {запрос}']})
        migrated = vc.validate(old)
        self.assertNotIn('song_process', {a['id'] for a in migrated['actions']})
        self.assertIsNone(vc.parse('обработать песню Ленинград МГА', migrated))

    def test_edit_remove_disable_and_validate(self):
        c = vc.config(); self.assertEqual(vc.validate(c), c)
        c['actions'][0]['phrases'] = ['покажи мне {приложение}']
        self.assertIsNone(vc.parse('открой клод', c))
        self.assertEqual(vc.parse('покажи мне клод', c)['application'], 'Claude')
        c['actions'][0]['enabled'] = False
        self.assertFalse(vc.parse('покажи мне клод', c)['enabled'])
        c['actions'][0]['phrases'] = ['закрой {приложение}']
        with self.assertRaisesRegex(ValueError, 'Повторяющаяся'):vc.validate(c)
        c = vc.config(); c['applications'][1]['aliases'].append('клод')
        with self.assertRaisesRegex(ValueError, 'разным приложениям'):vc.validate(c)
        c = vc.config(); c['actions'][0]['phrases'] = ['открой .*']
        with self.assertRaises(ValueError):vc.validate(c)

    def test_settings_save_reload_and_reject_invalid_without_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'; settings = Settings(path)
            c = vc.config(); c['applications'][0]['aliases'] = ['мой клод']
            settings.update({'voice_commands': c})
            self.assertEqual(Settings(path).get('voice_commands'), c)
            self.assertEqual(vc.parse('открой мой клод', Settings(path).get('voice_commands'))['application'], 'Claude')
            before = path.read_bytes(); bad = copy.deepcopy(c); bad['actions'][0]['phrases'] = []
            with self.assertRaises(ValueError):settings.update({'voice_commands': bad})
            self.assertEqual(path.read_bytes(), before)

    def test_preview_never_executes_and_reports_permission(self):
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *args: {}), toolbox=Mock())
        engine.toolbox.policy.return_value = (True, True)
        with patch.object(tools, 't_control_mac_app') as run, patch.object(tools, 't_yandex_music') as music:
            result = CommandsMixin.command(engine, 'voice_command_test', {'text': 'Закрой клод'})
            self.assertEqual(result['application'], 'Claude'); self.assertTrue(result['confirm'])
            run.assert_not_called(); music.assert_not_called()

    def test_music_routing_uses_yandex_and_respects_disabled_action(self):
        c = vc.config()
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *args: c), toolbox=Mock(), _say_quick=Mock(), _yandex_cmd=Mock(return_value=True))
        engine.toolbox.policy.return_value = (True, False)
        self.assertTrue(MusicMixin._pc_cmd(engine, 'Включи песню Любимую музыку'))
        engine._yandex_cmd.assert_called_once_with('Любимую музыку', 'Включи песню Любимую музыку', exact=True)
        engine._yandex_cmd.reset_mock()
        c['actions'][-1]['enabled'] = False
        self.assertTrue(MusicMixin._pc_cmd(engine, 'Включи песню Любимую музыку'))
        engine._yandex_cmd.assert_not_called()

    def test_yandex_native_detection_and_encoded_query(self):
        row = {'id': 'ru.yandex.desktop.music', 'name': 'Яндекс Музыка'}
        with patch.object(tools, 'DRY', None), patch.object(tools, 'MAC', True), patch.object(tools, 'desktop_apps', return_value=[row]), \
             patch.object(tools, 'launch') as launch:
            self.assertTrue(tools.yandex_music_installed())
            tools.t_yandex_music({'query': 'Кино & Live'}, {})
            self.assertIn('yandexmusic://search?text=%D0%9A%D0%B8%D0%BD%D0%BE%20%26%20Live', launch.call_args.args[0])

    def test_removed_alias_not_restored_by_native_resolver(self):
        import mac_control
        c = vc.config(); c['applications'][0]['aliases'] = ['мой клод']
        rows = [{'name': 'Claude', 'id': 'claude'}]
        self.assertEqual(mac_control.resolve('мой клод', rows, c)['name'], 'Claude')
        with self.assertRaises(mac_control.AppNotFound):mac_control.resolve('клод', rows, c)

    def test_packaged_dewiar_is_discovered_outside_applications(self):
        import macsys
        import plistlib
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / 'ai_help.app'; (bundle / 'Contents').mkdir(parents=True)
            (bundle / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleName': 'ai_help', 'CFBundleIdentifier': 'pro.ai-help.macos'}))
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(bundle / 'Contents/MacOS/ai_help')), \
                 patch.object(Path, 'glob', return_value=[]):
                rows = macsys.applications()
            self.assertEqual(rows[0]['path'], str(bundle))

    def test_custom_command_confirmation_cannot_execute_on_no(self):
        c = vc.config(); c['actions'][1]['phrases'] = ['попрощайся с {приложение}']
        engine = SimpleNamespace(s=SimpleNamespace(get=lambda *args: c), toolbox=Mock(), _say_quick=Mock(), confirm=Mock())
        engine.toolbox.policy.return_value = (True, True)
        def inline_thread(**args):return SimpleNamespace(start=args['target'])
        with patch.object(tools, 'MAC', True), patch('engine_music.threading.Thread', side_effect=inline_thread), \
             patch.object(tools, 't_control_mac_app', return_value='Закрыто') as execute:
            engine.confirm.return_value = False
            self.assertTrue(MusicMixin._pc_cmd(engine, 'попрощайся с клод')); execute.assert_not_called()
            engine.confirm.return_value = True
            self.assertTrue(MusicMixin._pc_cmd(engine, 'попрощайся с клод'))
            self.assertEqual(execute.call_args.args[0], {'action': 'quit', 'application': 'Claude'})


if __name__ == '__main__':unittest.main()
