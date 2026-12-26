"""Isolated unit tests for the MacBook controls; Finder and caffeinate are mocked."""
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1] / 'core'))
from macbook_controls import MacBookControls


class FakeRunner:
    def __init__(self, hidden=False):
        self.hidden = hidden
        self.calls = []
        self.fail_finder_once = False

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if args[:3] == ['/usr/bin/defaults', 'read', 'com.apple.finder']:
            return SimpleNamespace(returncode=0, stdout='1' if self.hidden else '0', stderr='')
        if args[:3] == ['/usr/bin/defaults', 'write', 'com.apple.finder']:
            self.hidden = args[-1] == 'YES'
            return SimpleNamespace(returncode=0, stdout='', stderr='')
        if args == ['/usr/bin/killall', 'Finder']:
            if self.fail_finder_once:
                self.fail_finder_once = False
                raise subprocess.CalledProcessError(1, args, stderr='Finder refresh failed')
            return SimpleNamespace(returncode=0, stdout='', stderr='')
        raise AssertionError(args)


class FakeProcess:
    def __init__(self, args, **kwargs):
        self.args, self.kwargs = args, kwargs
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class MacBookControlsTest(unittest.TestCase):
    def setUp(self):
        self.settings = Mock()
        self.settings.get.side_effect = lambda *path: {
            ('macbook', 'keep_awake'): False,
            ('macbook', 'keep_display_awake'): False,
        }.get(path)

    def test_hidden_files_write_and_refresh_finder(self):
        runner = FakeRunner(hidden=False)
        manager = MacBookControls(self.settings, platform='darwin', run=runner, popen=FakeProcess, pid=123)
        state = manager.set_hidden_files(True)
        self.assertTrue(state['show_hidden_files'])
        self.assertEqual(runner.calls[1][0], ['/usr/bin/defaults', 'write', 'com.apple.finder', 'AppleShowAllFiles', '-bool', 'YES'])
        self.assertEqual(runner.calls[2][0], ['/usr/bin/killall', 'Finder'])

    def test_hidden_files_rolls_back_if_finder_does_not_refresh(self):
        runner = FakeRunner(hidden=False)
        runner.fail_finder_once = True
        manager = MacBookControls(self.settings, platform='darwin', run=runner, popen=FakeProcess, pid=123)
        with self.assertRaisesRegex(RuntimeError, 'Finder'):
            manager.set_hidden_files(True)
        self.assertFalse(runner.hidden)
        self.assertTrue(runner.calls[-1][0] == ['/usr/bin/killall', 'Finder'])

    def test_caffeinate_flags_and_owned_process_cleanup(self):
        processes = []

        def popen(args, **kwargs):
            p = FakeProcess(args, **kwargs)
            processes.append(p)
            return p

        manager = MacBookControls(self.settings, platform='darwin', run=FakeRunner(), popen=popen, pid=456)
        state = manager.set_sleep_prevention(True, True)
        self.assertTrue(state['keep_awake'])
        self.assertIn('-i', processes[0].args)
        self.assertIn('-d', processes[0].args)
        self.assertEqual(processes[0].args[-2:], ['-w', '456'])
        manager.set_sleep_prevention(True, False)
        self.assertTrue(processes[0].terminated)
        self.assertNotIn('-d', processes[1].args)
        manager.close()
        self.assertTrue(processes[1].terminated)

    def test_non_macos_never_runs_system_commands(self):
        runner = Mock()
        manager = MacBookControls(self.settings, platform='linux', run=runner, popen=FakeProcess)
        self.assertFalse(manager.state()['supported'])
        with self.assertRaisesRegex(RuntimeError, 'только в приложении ai_help'):
            manager.set_hidden_files(True)
        with self.assertRaisesRegex(RuntimeError, 'только в приложении ai_help'):
            manager.set_sleep_prevention(True, False)
        runner.assert_not_called()


if __name__ == '__main__':
    unittest.main()
