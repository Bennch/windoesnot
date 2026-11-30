#!/usr/bin/env python3
"""Build the Task Manager on an isolated headless Wayland display."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if not shutil.which('mutter'):
    print('SKIP: mutter headless compositor unavailable')
    raise SystemExit(0)

PROGRAM = r'''
import faulthandler; faulthandler.enable()
import importlib.machinery, importlib.util
from gi.repository import GLib
path = 'desktop/bin/windoesnot-taskmanager'
loader = importlib.machinery.SourceFileLoader('taskmgr_ui', path)
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec); loader.exec_module(module)
for css in (module.CSS, module.LIGHT_CSS):
    provider = module.Gtk.CssProvider(); provider.load_from_data(css)
app = module.App(); app.register(); window = module.Window(app)
window.present()
assert len(window.stack.get_pages()) == 7
for view in (window.history_list, window.startup_list, window.users_list, window.details_list, window.services_list):
    assert isinstance(view, module.Gtk.ColumnView)
    assert all(column.get_sorter() for column in view.get_columns())
system = {'cpu': 2.0, 'cores': [2.0], 'memory_total': 10000000, 'memory_used': 1000000,
          'swap_used': 0, 'swap_total': 0, 'memory_available': 9000000, 'memory_cached': 0,
          'cpu_model': 'Test CPU', 'process_count': 1, 'thread_count': 1, 'handles': 10,
          'disk_read': 0, 'disk_write': 0, 'net_down': 0, 'net_up': 0, 'uptime': 10,
          'devices': {'disk': [{'name': 'sda', 'active': 10, 'type': 'SSD', 'model': 'Test', 'read': 0, 'write': 0}],
                      'network': [], 'gpu': [], 'battery': []}}
proc = {'pid': 321, 'ppid': 1, 'name': 'demo', 'state': 'S', 'user': 'test', 'uid': 1000,
        'cpu': 2.0, 'memory': 1000, 'threads': 1, 'nice': 0, 'command': 'demo',
        'start': 100, 'affinity': [0]}
group = {'key': 'pid:321', 'name': 'demo', 'pids': [321], 'cpu': 2.0,
         'memory': 1000, 'disk': 0, 'category': 'apps', 'own': True}
snapshot = {'system': system, 'processes': [proc], 'groups': [group], 'history': {}}
window.apply(snapshot)
row = window.rows['pid:321']
window.apply(snapshot)
assert window.rows['pid:321'] is row
assert 'gpu' not in window.column_heads and 'network' not in window.column_heads
window.toggle_category(None, 'apps')
assert not window.filter_func(row)
assert window.filter_func(window.category_rows['apps'][0])
window.toggle_category(None, 'apps')
assert window.filter_func(row)
window.sorter.set_selected(3)
window.sort_changed()
assert window.sort == 'disk'
window.stack.set_visible_child_name('performance')
window.apply(snapshot)
assert ('disk', 'sda') in window.device_cards
window.stack.set_visible_child_name('details')
window.apply(snapshot)
assert window.details_list._tm_store.get_n_items() == 1
assert not window.detail_buttons[0].get_sensitive()
window.go_to_details(321)
assert module.table_selected(window.details_list)['pid'] == 321
assert window.detail_buttons[0].get_sensitive()
assert window.affinity_text(list(range(20))) != ','.join(map(str, range(20)))
window.sessions = [{'session': '7', 'uid': 1000, 'user': 'test', 'seat': 'seat0'},
                   {'session': '8', 'uid': 1000, 'user': 'test', 'seat': 'seat0'}]
window.stack.set_visible_child_name('users')
window.apply(snapshot)
assert window.users_list._tm_store.get_n_items() == 1
assert window.users_list._tm_store.get_item(0).record['sessions'] == ['7', '8']
assert not window.signout_button.get_sensitive()
window.toggle_user(window.users_list, 0)
assert window.users_list._tm_store.get_n_items() == 2
assert window.users_list._tm_store.get_item(1).record['_child']
window.stack.set_visible_child_name('details')
kernel = dict(proc, pid=322, name='kworker', command='[kworker]', kernel=True)
window.apply({**snapshot, 'processes': [proc, kernel]})
assert window.details_list._tm_store.get_n_items() == 1
window.kernel_toggle.set_active(True)
assert window.details_list._tm_store.get_n_items() == 2
assert window.service_state('enabled') == 'enabled'
module.update_table(window.history_list, [('a', {'name': 'A', 'cpu_seconds': 1.0, 'disk_bytes': 10}),
                                          ('b', {'name': 'B', 'cpu_seconds': 3.0, 'disk_bytes': 20})])
window.history_list.sort_by_column(window.history_list.get_columns().get_item(1), module.Gtk.SortType.DESCENDING)
assert window.history_list._tm_selection.get_item(0).record['name'] == 'B'
print('TASKMGR_UI_PASS')
'''

with tempfile.TemporaryDirectory(prefix='wdn-taskmgr-ui-') as tmp:
    runtime = Path(tmp) / 'runtime'; runtime.mkdir(mode=0o700)
    env = {**os.environ, 'XDG_RUNTIME_DIR': str(runtime), 'WAYLAND_DISPLAY': 'wdn-taskmgr-ui',
           'XDG_CONFIG_HOME': str(Path(tmp) / 'config'), 'HOME': tmp,
           'GDK_BACKEND': 'wayland', 'DISPLAY': '', 'LANGUAGE': 'en', 'LANG': 'C.UTF-8'}
    compositor = subprocess.Popen(['dbus-run-session', '--', 'mutter', '--wayland', '--headless', '--no-x11',
                                   '--wayland-display=wdn-taskmgr-ui', '--virtual-monitor=1280x800'],
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    try:
        socket = runtime / 'wdn-taskmgr-ui'
        for _ in range(100):
            if socket.exists(): break
            if compositor.poll() is not None: raise AssertionError('headless compositor exited')
            time.sleep(0.05)
        else: raise AssertionError('headless compositor did not start')
        # The socket is created before Mutter has finished setting up its display.
        for attempt in range(20):
            result = subprocess.run([sys.executable, '-c', PROGRAM], cwd=ROOT, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20)
            if result.returncode == 0 or "Gtk couldn't be initialized" not in result.stdout: break
            if compositor.poll() is not None: break
            time.sleep(0.5)
        detail = f'exit {result.returncode}, compositor {compositor.poll()}: {result.stdout}'
        if compositor.poll() is not None: detail += compositor.stderr.read().decode(errors='replace')[-1000:]
        assert result.returncode == 0 and 'TASKMGR_UI_PASS' in result.stdout, detail
        print('TASKMGR_UI_PASS')
    finally:
        os.killpg(compositor.pid, signal.SIGTERM)
        try: compositor.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(compositor.pid, signal.SIGKILL)
            compositor.wait(timeout=5)
