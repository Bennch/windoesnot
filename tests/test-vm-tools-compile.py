#!/usr/bin/env python3
"""Every VM test tool must at least compile: the offline run never imports the OCR driver."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
files = sorted((ROOT / 'tools/vm-test').glob('*.py')) + [ROOT / 'tools/vmctl.py']
for path in files:
    compile(path.read_text(), str(path), 'exec')
print(f'PASS: {len(files)} VM test tools compile')
