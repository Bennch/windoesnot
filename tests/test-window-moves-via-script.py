#!/usr/bin/env python3
"""Hiding and restoring windows from the taskbar, its menus, the preview cards and the store button goes through hide_windows.sh, never through
hand-built `windoesnot-hyprctl dispatch movetoworkspace... && ...` chains: those built "movetoworkspace undefined,..." for a workspace without a
number, stopped at the first lost dispatch and left windows hidden (Firefox on the main monitor)."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'desktop/config/quickshell/default'
for name in ('shell.qml', 'TaskbarPreview.qml'):
    source = (root / name).read_text()
    for number, line in enumerate(source.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith('//'):
            continue
        assert not re.search(r'dispatch movetoworkspace(silent)? (special:minimized|e\+0|"? ?\+? ?(target|targetWorkspace|tw|\w*restoreWorkspace))', stripped), f'{name}:{number}: {stripped}'
        assert 'special:minimized,address:' not in stripped or 'minimize' in stripped.lower() and 'hide_windows' in stripped, f'{name}:{number}: {stripped}'
shell = (root / 'shell.qml').read_text()
for needed in ('function minimizeCommand(windows)', 'function restoreCommand(windows)', 'function runCommand(command, owner)', '"restore", "--focus"'):
    assert needed in shell, needed
assert shell.count('desktopShell.minimizeCommand(') >= 4 and shell.count('desktopShell.restoreCommand(') >= 4
assert shell.count('desktopShell.windowScript([])') == 1                                  # taskbar menu: hide everything = the toggle
preview = (root / 'TaskbarPreview.qml').read_text()
assert preview.count('hide_windows.sh') >= 2 and 'restore --focus "$1"' in preview and 'minimize "$1"' in preview
print('PASS: every hide and restore of windows from the shell goes through hide_windows.sh')
