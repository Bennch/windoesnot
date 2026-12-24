#!/usr/bin/env python3
"""One step on an installed test VM: print the screen's text, or click a text first.
  build/host-tools/ocr-venv/bin/python -I tools/vm-test/ocr-step.py VM [--click TEXT] [--type TEXT] [--key KEY] [--wait S]
"""
import argparse, importlib.util, sys, time
from pathlib import Path

spec = importlib.util.spec_from_file_location('ocr_install', Path(__file__).with_name('ocr-install.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

parser = argparse.ArgumentParser()
parser.add_argument('vm'); parser.add_argument('--click'); parser.add_argument('--type'); parser.add_argument('--key')
parser.add_argument('--wait', type=float, default=3); parser.add_argument('--user', default='maxt')
args = parser.parse_args()
screen = base.Screen(args.vm, args.user)
if args.click:
    lines = screen.read()
    spot = base.button(lines, [args.click]) or base.find(lines, args.click)
    if not spot:
        print('NOT FOUND:', args.click); sys.exit(1)
    screen.ctl('hmp', 'mouse_set 4'); screen.click(*spot, wait=args.wait)
if args.type:
    screen.ctl('type', args.type); time.sleep(args.wait)
if args.key:
    screen.ctl('hmp', 'sendkey ' + args.key); time.sleep(args.wait)
lines = screen.read()
print(' | '.join(f'{t}@{x},{y}' for t, x, y in lines))
print('SHOT', screen.out / f'{screen.shot:03d}.png')
