#!/usr/bin/env python3
"""Popups that belong to the taskbar open on the primary monitor from the start (window rule monitor=__primary__). Without it Hyprland maps a
new window on the monitor that has the pointer and the shell moves it afterwards: sharing from another monitor flashed the panel there.
The music panel hangs from the top edge: no compositor rounding (square top), its blur shape is rounded at the bottom only."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'desktop/config'
reference = (root / 'hypr/lua/reference.lua').read_text()

def rule(title):
    match = re.search(r'\{\["match"\]=\{\["title"\]="\^\(quickshell-%s\)\$"\}[^{}]*(?:\{[^{}]*\}[^{}]*)*\}' % re.escape(title), reference)
    assert match, title
    return match.group(0)

for title in ('tbgmenu', 'powersubmenu', 'powermenu', 'calendar', 'audio', 'bluetooth', 'battery', 'controller', 'graphics', 'network', 'nearby',
              'weather', 'docker', 'ollama', 'mediaplayer', 'startmenu', 'settings', 'volume-osd'):
    assert '["monitor"]="__primary__"' in rule(title), title + ' must open on the primary monitor'
assert '["rounding"]=0' in rule('mediaplayer'), 'music panel: no rounding on the top edge'
media = (root / 'quickshell/default/MediaPlayerWindow.qml').read_text()
assert 'GlassRegion { window: mediaPlayerWindow; radius: 0; bottomRadius: mediaPlayerWindow.borderRadius }' in media
assert 'import Quickshell.Wayland' in media
print('PASS: taskbar popups open on the primary monitor, the music panel is square at the top')
