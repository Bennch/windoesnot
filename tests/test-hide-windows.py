#!/usr/bin/env python3
"""Run show-desktop against PATH stubs and a fixture state file."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'desktop/config/hypr/hide_windows.sh'
with tempfile.TemporaryDirectory(prefix='windoesnot-show-desktop-') as tmp:
    work = Path(tmp)
    state = work / 'hidden-windows'
    # The production script fixes its state path in /tmp; only redirect that
    # literal in a temporary copy, so the host's live state is never touched.
    script = work / 'hide_windows.sh'
    script.write_text(SOURCE.read_text().replace('/tmp/hyprdesk_hidden_windows', str(state)))
    clients = work / 'clients.json'
    clients.write_text(json.dumps([
        {'address': '0xabc', 'class': 'foot', 'workspace': {'id': 2, 'name': '2'}},
        {'address': '0xdef', 'class': 'quickshell', 'workspace': {'id': 2, 'name': '2'}},
    ]))
    log = work / 'dispatch.jsonl'
    bin_dir = work / 'bin'
    bin_dir.mkdir()
    hyprctl = bin_dir / 'hyprctl'
    hyprctl.write_text('#!/bin/sh\n[ "$2" = -j ] || exit 2\ncase "$1" in clients) cat "$TEST_CLIENTS";; monitors) cat "$TEST_MONITORS";; *) exit 2;; esac\n')
    hyprctl.chmod(0o755)
    dispatcher = bin_dir / 'windoesnot-hyprctl'
    dispatcher.write_text('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ['TEST_DISPATCH_LOG'], 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
''')
    dispatcher.chmod(0o755)
    env = {**os.environ, 'PATH': str(bin_dir) + os.pathsep + os.environ['PATH'],
           'TEST_CLIENTS': str(clients), 'TEST_DISPATCH_LOG': str(log), 'TEST_MONITORS': str(work / 'monitors.json')}
    (work / 'monitors.json').write_text(json.dumps([{'id': 0, 'activeWorkspace': {'id': 2}}, {'id': 2, 'activeWorkspace': {'id': 1}}]))

    def run():
        subprocess.run(['bash', str(script)], env=env, check=True, capture_output=True, text=True)

    run()
    assert state.read_text() == '0xabc|2|0\n'
    assert [json.loads(line) for line in log.read_text().splitlines()] == [
        ['dispatch', 'movetoworkspacesilent', 'special:minimized,address:0xabc']]

    clients.write_text(json.dumps([{'address': '0xabc', 'class': 'foot',
                                    'workspace': {'id': -99, 'name': 'special:minimized'}}]))
    run()
    assert not state.exists()
    assert json.loads(log.read_text().splitlines()[-1]) == [
        'dispatch', 'movetoworkspacesilent', '2,address:0xabc']

    # An empty leftover state must start a new hide pass, not consume the click.
    state.touch()
    clients.write_text(json.dumps([{'address': '0xabc', 'class': 'foot',
                                    'workspace': {'id': 2, 'name': '2'}}]))
    run()
    assert state.read_text() == '0xabc|2|0\n'
    assert json.loads(log.read_text().splitlines()[-1]) == [
        'dispatch', 'movetoworkspacesilent', 'special:minimized,address:0xabc']

    # Main monitor whose workspace has no id (Hyprland showed "undefined"): its windows must be hidden too and come back on that monitor.
    state.unlink(); log.write_text('')
    clients.write_text(json.dumps([
        {'address': '0xff1', 'class': 'firefox', 'monitor': 2, 'workspace': {'address': 'undefined', 'name': 'undefined'}},
        {'address': '0xff2', 'class': 'firefox', 'monitor': 2, 'workspace': {'address': 'undefined', 'name': 'undefined'}},
        {'address': '0xg', 'class': 'ghostty', 'monitor': 1, 'workspace': {'id': 3, 'name': '3'}},
        {'address': '0xq', 'class': 'quickshell', 'monitor': 2, 'workspace': {'id': 1, 'name': '1'}},
        {'address': '0xs', 'class': 'scratch', 'monitor': 2, 'workspace': {'id': -98, 'name': 'special:scratchpad'}},
    ]))
    run()
    assert sorted(state.read_text().splitlines()) == ['0xff1|-|2', '0xff2|-|2', '0xg|3|1'], state.read_text()
    assert sorted(json.loads(l)[2] for l in log.read_text().splitlines()) == [
        'special:minimized,address:0xff1', 'special:minimized,address:0xff2', 'special:minimized,address:0xg']
    log.write_text('')
    clients.write_text(json.dumps([{'address': a, 'class': 'x', 'monitor': 2, 'workspace': {'id': -99, 'name': 'special:minimized'}}
                                   for a in ('0xff1', '0xff2', '0xg')]))
    run()
    assert sorted(json.loads(l)[2] for l in log.read_text().splitlines()) == ['1,address:0xff1', '1,address:0xff2', '3,address:0xg'], log.read_text()
print('show-desktop hide, restore and empty-state dispatch OK')
