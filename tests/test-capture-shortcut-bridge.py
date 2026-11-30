#!/usr/bin/env python3
"""Screenshot automation sends its VM shortcut through the Lua bridge."""
from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'tools/capture-screenshots.py').read_text()
tree = ast.parse(source)
press = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'press')
body = ast.get_source_segment(source, press)
assert 'windoesnot-hyprctl dispatch global' in body
assert "hyprctl dispatch 'hl.dsp.global" not in body
print('PASS: screenshot shortcut uses the Lua bridge')
