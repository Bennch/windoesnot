#!/usr/bin/env python3
"""Drive the Settings window of an installed, logged-in test VM with real clicks and check the effect.

  build/host-tools/ocr-venv/bin/python -I tools/vm-test/ui.py VM ACTION...

Actions run in order:
  open:CATEGORY   open Settings on that page          close        close all panels and windows
  read            print the screen's text             click:TEXT   click a text (lowest match)
  toggle:TEXT     click the switch in TEXT's row      xy:X,Y       click a position (1280x800)
  scroll:N        wheel at the page, negative = down  type:TEXT    type        key:NAME  press a key
  sh:COMMAND      run COMMAND as root in the guest (`u` runs as the session user) and print its output
  wait:SECONDS
"""
import importlib.util
import logging
import sys
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location('ocr_install', Path(__file__).with_name('ocr-install.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
logging.getLogger('RapidOCR').disabled = True


def switch_row(screen, x, y):
    """Centre of the switch in the column x, at or below a label: it sits in the middle of rows with descriptions."""
    from PIL import Image
    screen.read()
    image = Image.open(screen.out / f'{screen.shot:03d}.png').convert('RGB')
    run = []
    for row in range(y - 14, min(y + 70, image.height)):
        if sum(abs(a - b) for a, b in zip(image.getpixel((x, row)), image.getpixel((x - 48, row)))) > 60:
            run.append(row)
        elif len(run) >= 18:
            break
        else:
            run = []
    if len(run) < 18:
        print('NO SWITCH at', x, y)
        sys.exit(1)
    return (run[0] + run[-1]) // 2


def main():
    screen = base.Screen(sys.argv[1], 'maxt')
    ipc = 'cd /; u qs ipc -c default call '

    def sh(command):
        result = screen.ctl('exec', '/usr/bin/bash', '-c', command)
        return (result.stdout + result.stderr).strip()

    def spot(text):
        lines = screen.read()
        found = base.button(lines, [text]) or base.find(lines, text)
        if not found:
            print('NOT FOUND:', text, '| on screen:', ' | '.join(t for t, _, _ in lines)[:900])
            sys.exit(1)
        return found

    def click(x, y, wait=2.0):
        screen.ctl('hmp', 'mouse_set 4')
        screen.click(x, y, wait)

    for action in sys.argv[2:]:
        name, _, value = action.partition(':')
        if name == 'open':
            state = sh(ipc + 'windoesnot-panels state')
            if '"settings":true' not in state:
                sh(ipc + 'windoesnot-panels closeAll; ' + ipc + 'windoesnot-panels toggle settings')
                time.sleep(2)
            print('open', value, sh(ipc + 'windoesnot-settings setCategory ' + value))
            time.sleep(2)
        elif name == 'close':
            sh(ipc + 'windoesnot-panels closeAll')
        elif name == 'read':
            print(' | '.join(f'{t}@{x},{y}' for t, x, y in screen.read()))
        elif name == 'click':
            click(*spot(value))
        elif name == 'toggle':
            # The switches sit at a fixed distance right of the window's sidebar heading.
            y = spot(value)[1]
            head = base.find(screen.read(), 'Einstellungen', exact=True) or base.find(screen.read(), 'Settings', exact=True)
            x = (head[0] if head else 277) + 728
            click(x, switch_row(screen, x, y))
        elif name == 'xy':
            click(*map(int, value.split(',')))
        elif name == 'scroll':
            head = base.find(screen.read(), 'Einstellungen', exact=True) or (277, 107)
            screen.ctl('hmp', 'mouse_set 4')
            screen.ctl('wheel', value, str(head[0] + 500), '600')
            time.sleep(1)
        elif name == 'type':
            screen.ctl('type', value)
            time.sleep(1)
        elif name == 'key':
            screen.ctl('hmp', 'sendkey ' + value)
            time.sleep(1)
        elif name == 'sh':
            print('$', value, '\n' + sh(value))
        elif name == 'wait':
            time.sleep(float(value))
        else:
            sys.exit('unknown action ' + action)
    print('SHOT', screen.out / f'{screen.shot:03d}.png')


if __name__ == '__main__':
    main()
