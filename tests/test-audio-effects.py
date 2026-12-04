#!/usr/bin/env python3
"""audio_effects.py: preset discovery, enable/disable/autostart, load with validated names; no real service is started."""
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('audio_effects', ROOT / 'desktop/config/quickshell/default/widgets/audio_effects.py')
ae = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ae)

with tempfile.TemporaryDirectory(prefix='wdn-audio-effects-') as temp:
    home, system = Path(temp) / 'home', Path(temp) / 'system'
    for base, pipeline, names in ((home / 'data', 'output', ['Perfect EQ', 'Bass Boosted']), (system, 'output', ['Perfect EQ', 'Dolby Atmos']),
                                  (system, 'input', ['Noise Reduction'])):
        folder = base / 'easyeffects' / pipeline
        folder.mkdir(parents=True)
        for name in names:
            (folder / f'{name}.json').write_text('{}')
        (folder / 'readme.txt').write_text('x')
    env = dict(XDG_DATA_HOME=str(home / 'data'), XDG_DATA_DIRS=str(system), XDG_CONFIG_HOME=str(home / 'config'))
    with patch.dict(os.environ, env):
        # presets: both folders merged, duplicates once, only .json, sorted ignoring case
        assert ae.presets('output') == ['Bass Boosted', 'Dolby Atmos', 'Perfect EQ'], ae.presets('output')
        assert ae.presets('input') == ['Noise Reduction'] and ae.presets('nothing') == []

        # not installed: nothing is started, nothing remembered
        with patch.object(ae.shutil, 'which', return_value=None):
            assert ae.status()['installed'] is False and ae.enable() == {'ok': False, 'error': 'not-installed'}
            assert not ae.marker().exists()

        calls = []
        def fake_call(*args, timeout=4):
            calls.append(args)
            return 0, 'Perfect EQ' if args[:1] == ('-a',) and args[1] == 'output' else ''
        with patch.object(ae.shutil, 'which', return_value='/usr/bin/easyeffects'), patch.object(ae, 'call', fake_call):
            # status while running reports the loaded preset only when it is a known one
            with patch.object(ae, 'running', return_value=True):
                st = ae.status()
                assert st['running'] and st['current'] == {'output': 'Perfect EQ', 'input': ''} and st['enabled'] is False
            # status while not running never calls the app (its client would wait forever)
            calls.clear()
            with patch.object(ae, 'running', return_value=False):
                st = ae.status()
                assert not st['running'] and calls == []

            # enable: starts the service once, remembers it
            started = []
            with patch.object(ae, 'running', side_effect=[False, True, True]), patch.object(ae, 'ready', return_value=True), \
                 patch.object(ae.subprocess, 'Popen', lambda cmd, **kw: started.append(cmd)):
                assert ae.enable() == {'ok': True}
            assert started == [['/usr/bin/easyeffects', '--service-mode', '--hide-window']] and ae.marker().is_file()

            # autostart: only when remembered and not yet running
            with patch.object(ae, 'running', return_value=True):
                assert ae.autostart() == {'ok': True, 'started': False}
            started.clear()
            with patch.object(ae, 'running', side_effect=[False, False, True]), patch.object(ae, 'ready', return_value=True), patch.object(ae.subprocess, 'Popen', lambda cmd, **kw: started.append(cmd)):
                assert ae.autostart()['started'] is True and len(started) == 1

            # load: unknown / odd names are refused before anything is run; known names go as one argument
            calls.clear()
            with patch.object(ae, 'running', return_value=True):
                for bad in ('nope', '../x', 'Perfect EQ; reboot', ''):
                    assert ae.load(bad) == {'ok': False, 'error': 'unknown-preset'}
                assert ae.load('Dolby Atmos', 'sideways') == {'ok': False, 'error': 'unknown-preset'}
                assert calls == []
                assert ae.load('Dolby Atmos') == {'ok': True} and calls == [('-l', 'Dolby Atmos')]
            with patch.object(ae, 'running', return_value=False):
                assert ae.load('Dolby Atmos') == {'ok': False, 'error': 'not-running'}

            # disable: forgets and quits the running service, and waits until it is really gone (never touches real processes)
            calls.clear()
            killed = []
            def fake_kill(pid, sig): killed.append((pid, sig))
            import contextlib
            @contextlib.contextmanager
            def quiet():
                with patch.object(ae.os, 'kill', fake_kill), patch.object(ae.time, 'sleep', lambda s: None):
                    yield
            with patch.object(ae, 'running', lambda: ('--quit',) not in calls), patch.object(ae, 'pids', return_value=[]), quiet():
                assert ae.disable() == {'ok': True}
            assert not ae.marker().exists() and calls == [('--quit',)] and killed == []
            # a service that hangs on quit is ended with SIGTERM
            ae.marker().parent.mkdir(parents=True, exist_ok=True); ae.marker().write_text('1\n')
            with patch.object(ae, 'running', lambda: not killed), patch.object(ae, 'pids', return_value=[4242]), quiet():
                assert ae.disable() == {'ok': True}
            assert killed == [(4242, 15)]
            # one that survives even that is reported as not stopped
            killed.clear()
            with patch.object(ae, 'running', return_value=True), patch.object(ae, 'pids', return_value=[4242]), quiet():
                assert ae.disable() == {'ok': False}
            with patch.object(ae, 'running', return_value=False):
                assert ae.disable() == {'ok': True}      # nothing remembered: still fine

        # without a listening service the app's command line is never started: it would become a whole new instance with a window
        def must_not_run(*a, **k): raise AssertionError('app started as a client without a service')
        with patch.object(ae.shutil, 'which', return_value='/usr/bin/easyeffects'), patch.object(ae, 'ready', return_value=False), patch.object(ae.subprocess, 'run', must_not_run):
            assert ae.call('-a', 'output') == (1, '') and ae.call('--quit') == (1, '')
        with tempfile.TemporaryDirectory() as run_dir, patch.dict(ae.os.environ, {'XDG_RUNTIME_DIR': run_dir}):
            assert ae.ready() is False                       # no socket
            import socket as _socket
            server = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM); server.bind(run_dir + '/EasyEffectsServer'); server.listen(1)
            assert ae.ready() is True                        # listening
            server.close()
            assert ae.ready() is False                       # stale socket file of a dead service

        # the command line tool: valid JSON, usage error exit code
        assert ae.main(['x', 'bogus']) == 1
print('PASS: audio effects helper (presets, enable/disable/autostart, validated load)')
