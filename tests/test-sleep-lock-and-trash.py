#!/usr/bin/env python3
"""Sleep waits for the lock screen; emptying the trash never follows a link."""
import ast
import os
import shutil
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
loader = SourceFileLoader("sleep_lock", str(ROOT / "desktop/bin/windoesnot-sleep-lock"))
sl = module_from_spec(spec_from_loader("sleep_lock", loader))
loader.exec_module(sl)

started, up = [], iter([False, False, True])
now = [0.0]
tick = lambda s: now.__setitem__(0, now[0] + s)
assert sl.lock_and_wait("lock.sh", lambda: next(up), lambda a, **k: started.append(a), lambda: now[0], tick)
assert started == [["bash", "lock.sh", "--sleep"]]
started.clear()
assert sl.lock_and_wait("lock.sh", lambda: True, lambda a, **k: started.append(a)) and not started
now[0] = 0
assert not sl.lock_and_wait("lock.sh", lambda: False, lambda a, **k: None, lambda: now[0], tick)

# "No password after sleep" in Settings > Power switches the sleep lock off; anything else keeps it on.
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    conf = Path(tmp) / "hypridle.conf"
    assert sl.password_wanted(conf)                                  # no file: existing installs keep locking
    for text, wanted in (('# windoesnot-idle: {"require_password":false}\n', False),
                         ('# windoesnot-idle: {"require_password":true}\n', True),
                         ('# windoesnot-idle: broken\n', True), ("general {}\n", True)):
        conf.write_text(text)
        assert sl.password_wanted(conf) is wanted, text

source = (ROOT / "desktop/config/hyprdesk/hyprdesk.py").read_text()
function = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "empty_trash")
space = {"Path": Path, "os": os, "shutil": shutil, "sys": sys}
exec(compile(ast.Module([function], []), "hyprdesk", "exec"), space)
with tempfile.TemporaryDirectory() as tmp:
    trash, outside = Path(tmp, "Trash"), Path(tmp, "outside")
    for d in (trash / "files", trash / "info", outside, trash / "files/folder"):
        d.mkdir(parents=True, exist_ok=True)
    (outside / "keep").write_text("x")
    (trash / "files/dirlink").symlink_to(outside)
    (trash / "files/dangling").symlink_to(Path(tmp, "nowhere"))
    (trash / "files/file").write_text("x")
    for name in ("dirlink", "dangling", "file", "folder"):
        (trash / "info" / (name + ".trashinfo")).write_text("x")
    assert space["empty_trash"](trash)
    assert not list((trash / "files").iterdir()) and not list((trash / "info").iterdir())
    assert (outside / "keep").read_text() == "x"
print("PASS sleep lock and trash")
