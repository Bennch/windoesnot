#!/usr/bin/env python3
"""Show desktop toggle against a small compositor simulator (PATH stubs): hide, restore, windows on a workspace without an id,
lost dispatches (must be repeated), windows closed meanwhile, a window that never moves (state kept for the next click)."""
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
    # The production script fixes its state path in /tmp; only redirect that literal in a temporary copy.
    script = work / 'hide_windows.sh'
    script.write_text(SOURCE.read_text().replace('/tmp/hyprdesk_hidden_windows', str(state)))
    clients, monitors = work / 'clients.json', work / 'monitors.json'
    fail_once, fail_always, log = work / 'fail-once', work / 'fail-always', work / 'dispatch.log'
    bin_dir = work / 'bin'; bin_dir.mkdir()
    hyprctl = bin_dir / 'hyprctl'
    hyprctl.write_text('#!/bin/sh\n[ "$2" = -j ] || exit 2\ncase "$1" in clients) cat "$TEST_CLIENTS";; monitors) cat "$TEST_MONITORS";; *) exit 2;; esac\n')
    hyprctl.chmod(0o755)
    dispatcher = bin_dir / 'windoesnot-hyprctl'
    dispatcher.write_text('''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
_, name, *rest = sys.argv[1:]
argument = ' '.join(rest)
if name != 'movetoworkspacesilent':
    with open(os.environ['TEST_LOG'], 'a') as f: f.write(json.dumps([name, argument]) + '\\n')
    sys.exit(0)
target, address = argument.split(',address:')
with open(os.environ['TEST_LOG'], 'a') as f: f.write(json.dumps([target, address]) + '\\n')
once, always = Path(os.environ['TEST_FAIL_ONCE']), Path(os.environ['TEST_FAIL_ALWAYS'])
if always.exists() and address in always.read_text().split(): sys.exit(0)           # accepted but nothing happens
if once.exists() and address in once.read_text().split():
    once.write_text(' '.join(a for a in once.read_text().split() if a != address)); sys.exit(0)   # lost once
import fcntl
path = Path(os.environ['TEST_CLIENTS'])
# The script sends moves in parallel; Hyprland applies each atomically, so the fake must not lose updates to a read-modify-write race.
with open(str(path) + '.lock', 'w') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    data = json.loads(path.read_text())
    for c in data:
        if c['address'] == address:
            c['workspace'] = ({'id': -99, 'name': target} if target.startswith('special:') else {'id': int(target), 'name': target})
    tmp = Path(str(path) + '.tmp'); tmp.write_text(json.dumps(data)); os.replace(tmp, path)
''')
    dispatcher.chmod(0o755)
    env = {**os.environ, 'HIDE_WINDOWS_DEBOUNCE_MS': '0', 'PATH': str(bin_dir) + os.pathsep + os.environ['PATH'], 'XDG_RUNTIME_DIR': str(work),
           'TEST_CLIENTS': str(clients), 'TEST_MONITORS': str(monitors), 'TEST_LOG': str(log),
           'TEST_FAIL_ONCE': str(fail_once), 'TEST_FAIL_ALWAYS': str(fail_always)}

    def run(check=True):
        result = subprocess.run(['bash', str(script)], env=env, check=False, capture_output=True, text=True)
        if check and result.returncode:
            raise AssertionError(f'hide_windows.sh exit {result.returncode}\nstdout: {result.stdout[-2000:]}\nstderr: {result.stderr[-2000:]}')
        return result

    def where():
        return {c['address']: c['workspace'].get('name') for c in json.loads(clients.read_text())}

    def reset(items, monitor_workspaces=((0, 2), (1, 3), (2, 1))):
        clients.write_text(json.dumps(items))
        monitors.write_text(json.dumps([{'id': m, 'activeWorkspace': {'id': w}} for m, w in monitor_workspaces]))
        for f in (state, fail_once, fail_always, log, work / 'hide-windows.stamp'):
            f.unlink(missing_ok=True)

    def client(address, cls, workspace, monitor=0):
        return {'address': address, 'class': cls, 'mapped': True, 'monitor': monitor, 'workspace': workspace}

    # 1. hide + restore, quickshell untouched
    reset([client('0xabc', 'foot', {'id': 2, 'name': '2'}), client('0xdef', 'quickshell', {'id': 2, 'name': '2'})])
    run()
    assert where() == {'0xabc': 'special:minimized', '0xdef': '2'} and state.read_text() == '0xabc|2|0\n'
    run()
    assert where() == {'0xabc': '2', '0xdef': '2'} and not state.exists()

    # 2. an empty leftover state must start a hide pass, not consume the click
    state.touch()
    run()
    assert where()['0xabc'] == 'special:minimized' and state.read_text() == '0xabc|2|0\n'
    run()

    # 3. windows on a workspace without an id (Hyprland showed "undefined"): hidden too, back on what the monitor shows
    broken = {'address': 'undefined', 'name': 'undefined'}
    reset([client('0xff1', 'firefox', broken, 2), client('0xff2', 'chrome', broken, 2), client('0xg', 'ghostty', {'id': 3, 'name': '3'}, 1),
           client('0xs', 'scratch', {'id': -98, 'name': 'special:scratchpad'}, 2)])
    run()
    assert where() == {'0xff1': 'special:minimized', '0xff2': 'special:minimized', '0xg': 'special:minimized', '0xs': 'special:scratchpad'}, where()
    assert sorted(state.read_text().splitlines()) == ['0xff1|-|2', '0xff2|-|2', '0xg|3|1']
    run()
    assert where() == {'0xff1': '1', '0xff2': '1', '0xg': '3', '0xs': 'special:scratchpad'}, where()

    # 4. a dispatch that was lost is repeated, on hide and on restore
    reset([client('0xa', 'one', {'id': 1, 'name': '1'}, 2), client('0xb', 'two', {'id': 1, 'name': '1'}, 2), client('0xc', 'three', {'id': 2, 'name': '2'}, 0)])
    fail_once.write_text('0xb')
    run()
    assert set(where().values()) == {'special:minimized'}, where()
    fail_once.write_text('0xa 0xc')
    run()
    assert where() == {'0xa': '1', '0xb': '1', '0xc': '2'}, where()
    assert not state.exists() and 'round 2 repeats' in (work / 'hide-windows.log').read_text()

    # 5. a window closed while hidden does not make the restore fail
    reset([client('0xa', 'one', {'id': 1, 'name': '1'}, 2), client('0xb', 'two', {'id': 2, 'name': '2'}, 0)])
    run()
    clients.write_text(json.dumps([c for c in json.loads(clients.read_text()) if c['address'] != '0xb']))
    run()
    assert where() == {'0xa': '1'} and not state.exists()

    # 6. a window that never moves: the script says so (exit 1) and keeps the state for the next click
    reset([client('0xa', 'one', {'id': 1, 'name': '1'}, 2), client('0xb', 'two', {'id': 2, 'name': '2'}, 0)])
    run()
    fail_always.write_text('0xa')
    result = run(check=False)
    assert result.returncode == 1 and state.exists() and where() == {'0xa': 'special:minimized', '0xb': '2'}, (result, where())
    assert 'GAVE UP on: 0xa' in (work / 'hide-windows.log').read_text()
    fail_always.unlink()
    run()
    assert where() == {'0xa': '1', '0xb': '2'} and not state.exists()
    # 7. a second call right after a run (double click / double delivery) is ignored; a later one toggles again
    reset([client('0xa', 'one', {'id': 1, 'name': '1'}, 2)])
    debounced = {**env, 'HIDE_WINDOWS_DEBOUNCE_MS': '1500'}
    subprocess.run(['bash', str(script)], env=debounced, check=True, capture_output=True)
    assert where() == {'0xa': 'special:minimized'}
    subprocess.run(['bash', str(script)], env=debounced, check=True, capture_output=True)   # immediately again: ignored
    assert where() == {'0xa': 'special:minimized'} and 'skipped: repeated call' in (work / 'hide-windows.log').read_text()
    (work / 'hide-windows.stamp').write_text('0')                                             # the debounce time has passed
    subprocess.run(['bash', str(script)], env=debounced, check=True, capture_output=True)
    assert where() == {'0xa': '1'}
    # 8. subcommands used by the taskbar and the menus: minimize / restore (with workspace hints, --focus)
    def sub(*args, check=True):
        return subprocess.run(['bash', str(script), *args], env=env, check=check, capture_output=True, text=True)
    reset([client('0xa', 'one', {'id': 1, 'name': '1'}, 2), client('0xb', 'two', {'id': 1, 'name': '1'}, 2), client('0xc', 'three', {'id': 3, 'name': '3'}, 1)])
    fail_once.write_text('0xb')
    sub('minimize', '0xa', '0xb', 'not-an-address; rm -rf /')
    assert where() == {'0xa': 'special:minimized', '0xb': 'special:minimized', '0xc': '3'}, where()   # lost dispatch repeated, junk ignored
    assert not state.exists()                                                                       # subcommands never touch the toggle state
    sub('restore', '0xa:1', '0xb:undefined')                                                        # "undefined" = back to what the monitor shows
    assert where() == {'0xa': '1', '0xb': '1', '0xc': '3'}, where()
    sub('minimize', '0xa', '0xc')
    log.write_text('')
    sub('restore', '--focus', '0xc:-1', '0xa:')                                                     # -1 and empty are no workspace: the window's monitor decides
    assert where() == {'0xa': '1', '0xb': '1', '0xc': '3'}, where()
    lines = [json.loads(l) for l in log.read_text().splitlines()]
    assert [l[0] for l in lines[-3:]] == ['focuswindow', 'resizeactive', 'resizeactive'] and lines[-3][1] == 'address:0xc', lines
print('show-desktop toggle: hide, restore, id-less workspaces, lost dispatches, closed windows, stuck window, double call, minimize/restore subcommands OK')
