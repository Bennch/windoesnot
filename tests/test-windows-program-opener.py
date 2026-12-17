#!/usr/bin/env python3
"""Focused App Bridge and MIME contract checks without opening the desktop."""
import configparser
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('windows_program', str(ROOT / 'desktop/bin/windoesnot-windows-program'))
spec = importlib.util.spec_from_loader(loader.name, loader)
opener = importlib.util.module_from_spec(spec)
loader.exec_module(opener)


class FakeBox:
    def get_first_child(self):
        return None


class FakeLabel:
    def set_text(self, text):
        self.text = text


class FakeWindow:
    filename = '/home/user/Setup.exe'
    busy = False
    waiting_for_setup = False
    def __init__(self):
        self.buttons = FakeBox()
        self.heading = FakeLabel()
        self.description = FakeLabel()
        self.status = FakeLabel()
        self.calls = []
        self.closed = False
        self.work = None
        self.done = None
    def add_button(self, label, callback, primary=False):
        self.calls.append((label, callback.__name__, primary))
    def close(self):
        self.closed = True
    def show_error(self, text):
        self.status.set_text(text)
    def show_work(self, title, text, cancel=False):
        self.work = (title, cancel)
    def show_done(self, title, text):
        self.done = title
    plan_text = staticmethod(opener.Window.plan_text)
    def follow_progress(self):
        pass
    open_store = opener.Window.open_store
    open_settings = opener.Window.open_settings
    open_web_app = opener.Window.open_web_app
    open_in_windows = opener.Window.open_in_windows
    open_interactive = opener.Window.open_interactive
    windows_answered = opener.Window.windows_answered
    setup_checked = opener.Window.setup_checked
    check_setup = opener.Window.check_setup


class OpenerTest(unittest.TestCase):
    def show(self, action, windows='windows-mode', alternative=None):
        window = FakeWindow()
        answer = {'action': action, 'windows': windows, 'name': 'Setup',
                  'alternative': alternative, 'reason': 'Unsupported reason'}
        opener.Window.show_decision(window, answer)
        return window

    def test_native_store_and_windows_choice(self):
        window = self.show('native', alternative={'storeId': 'com.spotify.Client'})
        self.assertEqual([x[1] for x in window.calls], ['open_store', 'open_in_windows'])
        with mock.patch.object(opener.subprocess, 'Popen') as popen:
            window.open_store()
        popen.assert_called_once_with(['windoesnot-store', '--app', 'com.spotify.Client'])
        self.assertTrue(window.closed)

    def test_native_setup_choice(self):
        window = self.show('native', 'setup', {'storeId': 'com.spotify.Client'})
        self.assertEqual([x[1] for x in window.calls], ['open_store', 'open_settings'])

    def test_setup_waits_then_opens_file(self):
        window = self.show('setup', 'setup')
        self.assertEqual([x[1] for x in window.calls], ['open_settings'])
        with mock.patch.object(opener.subprocess, 'Popen') as popen, mock.patch.object(opener.GLib, 'timeout_add_seconds') as timer:
            window.open_settings()
        popen.assert_called_once_with(['qs', 'ipc', 'call', 'windoesnot-welcome', 'settings', 'winmode'])
        timer.assert_called_once()
        with mock.patch.object(opener.threading, 'Thread') as thread:
            window.setup_checked({'windows': 'windows-mode'})
        thread.assert_called_once()
        self.assertFalse(window.waiting_for_setup)

    def test_windows_mode_result(self):
        window = self.show('windows-mode')
        self.assertEqual([x[1] for x in window.calls], ['open_in_windows'])
        with mock.patch.object(opener.threading, 'Thread') as thread:
            window.open_in_windows()
        thread.assert_called_once()
        window.windows_answered({'ok': False, 'error': 'failed'})
        self.assertEqual(window.status.text, 'failed')
        window.windows_answered({'ok': True})
        # Success shows a tick, then the window closes on its own.
        self.assertTrue(window.done)

    def test_silent_portable_and_interactive_calls(self):
        for flags, option in (({'silent': True}, '--silent'), ({'portable': True}, '--portable')):
            window = FakeWindow()
            window.answer = flags
            with mock.patch.object(opener.threading, 'Thread') as thread, mock.patch.object(opener, 'winmode') as winmode, \
                    mock.patch.object(opener.GLib, 'idle_add'):
                window.open_in_windows()
                thread.call_args.kwargs['target']()
            winmode.assert_called_once_with('open-file', option, window.filename)
            window.busy = False
            window.windows_answered({'ok': False, 'error': 'failed', 'interactive': True})
            self.assertIn('open_interactive', [x[1] for x in window.calls])
            with mock.patch.object(opener.threading, 'Thread') as thread, mock.patch.object(opener, 'winmode') as winmode, \
                    mock.patch.object(opener.GLib, 'idle_add'):
                window.open_interactive()
                thread.call_args.kwargs['target']()
            winmode.assert_called_once_with('open-file', window.filename)

    def test_known_installer_errors_are_translated_only_in_german(self):
        error = "The installer couldn't be copied. Check there's space on this PC."
        with mock.patch.object(opener, 'GERMAN', True):
            self.assertIn('Speicherplatz', opener.installer_error(error))
            self.assertEqual(opener.installer_error('unexpected'), 'unexpected')
        with mock.patch.object(opener, 'GERMAN', False):
            self.assertEqual(opener.installer_error(error), error)

    def test_reasons_and_no_windows_action(self):
        for action in ('unsupported', 'home', 'cannot', 'not-windows'):
            with self.subTest(action=action):
                window = self.show(action, action)
                self.assertEqual(window.calls, [])
                self.assertTrue(window.description.text)

    def test_blocked_actions_offer_only_known_store_alternative(self):
        for action in ('unsupported', 'home', 'cannot'):
            with self.subTest(action=action):
                window = self.show(action, action, {'storeId': 'org.libreoffice.LibreOffice'})
                self.assertEqual([x[1] for x in window.calls], ['open_store'])

    def test_native_web_app_opens_url(self):
        window = self.show('native', 'home', {'webApp': 'https://teams.microsoft.com'})
        self.assertEqual([x[1] for x in window.calls], ['open_web_app'])
        with mock.patch.object(opener.Gio.AppInfo, 'launch_default_for_uri') as launch:
            window.open_web_app()
        launch.assert_called_once_with('https://teams.microsoft.com', None)

    def test_command_json_uses_run_and_winmode(self):
        result = mock.Mock(returncode=0, stdout=json.dumps({'action': 'setup'}))
        with mock.patch.object(opener.subprocess, 'run', return_value=result) as run:
            self.assertEqual(opener.decision('/x.exe')['action'], 'setup')
            self.assertEqual(opener.winmode('open-file', '/x.exe')['action'], 'setup')
        self.assertEqual(run.call_args_list[0].args[0], ('windoesnot-run', '--json', '/x.exe'))
        self.assertEqual(run.call_args_list[1].args[0], ('windoesnot-winmode', 'open-file', '/x.exe'))

    def test_mime_contract(self):
        desktop = configparser.ConfigParser(interpolation=None)
        desktop.read(ROOT / 'desktop/share/applications/windoesnot-windows-program.desktop')
        mime_types = set(filter(None, desktop['Desktop Entry']['MimeType'].split(';')))
        self.assertEqual(desktop['Desktop Entry']['Exec'], 'windoesnot-run %f')
        for filename in ('desktop/share/applications/mimeapps.list', 'desktop/defaults/config/mimeapps.list'):
            apps = configparser.ConfigParser(interpolation=None)
            apps.read(ROOT / filename)
            for mime in mime_types:
                self.assertEqual(apps['Default Applications'][mime], 'windoesnot-windows-program.desktop')


if __name__ == '__main__':
    unittest.main()
