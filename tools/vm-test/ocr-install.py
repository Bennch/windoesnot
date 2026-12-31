#!/usr/bin/env python3
"""Drive the installer in a running live test VM by reading the screen (OCR), not by fixed click positions.

Idea after CachyOS-Live-ISO testcases (wait for text, then act). Run with the OCR venv:
  build/host-tools/ocr-venv/bin/python tools/vm-test/ocr-install.py VM --lang de [--loader systemd-boot]
Exit 0: the installer reports it is done. Every dialog is logged; screenshots land in vm/VM/ocr/.

Extra axes used by tools/vm-test/run-matrix.py (added for the matrix; the labels are UNVERIFIED until the first run on a
KVM host, a label that cannot be found ends with exit 4, never with a guess):
  --mode erase|alongside   partition choice (manual partitioning is not automated: the matrix reports it as skipped)
  --filesystem btrfs|ext4  btrfs is the installer default and needs no click
  --encrypt                tick the encrypt box and type the passphrase
  --expect-refusal         end with exit 5 when the installer says the machine does not meet the requirements
Exit codes: 0 installed, 1 installer failed, 2 stuck, 3 timeout, 4 axis not expressible, 5 installer refused.
"""
import argparse
import difflib
import shutil
import subprocess
import sys
import time
from pathlib import Path

from rapidocr import RapidOCR

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = 'Test12345'
TEXT = {
    'de': dict(icon='installier', next=['Weiter'], install=['Jetzt installieren', 'Installieren'], erase='Festplatte löschen', alongside='Parallel dazu',
               ok=['OK'], failed=['fehlgeschlagen'], done=['Alle Schritte', 'wurde auf Ihrem', 'wurde auf deinem', 'Jetzt neu starten', 'abgeschlossen'],
               users='Vor- und Nachname', fields=['Dein vollständiger Name', 'Passwort', 'Passwort wiederholen'], summary='bersicht', partitions='Speichermedium', boot='Bootmenü', boot_heading='Computer starten',
               encrypt='verschlüsseln', passphrase=['Passphrase', 'Passwort'], passphrase_again=['bestätigen', 'wiederholen'], filesystem='Dateisystem',
               refuse=['Mindestanforderungen', 'nicht erfüllt']),
    'en': dict(icon='Install', next=['Next'], install=['Install now', 'Install'], erase='Erase disk', alongside='Install alongside',
               ok=['OK'], failed=['Installation Failed'], done=['All done', 'has been installed', 'Restart now'],
               users='What is your name', fields=['Your Full Name', 'Password', 'Repeat Password'], summary='This is an overview', partitions='Select storage', boot='Boot menu', boot_heading='computer start',
               encrypt='Encrypt', passphrase=['Passphrase'], passphrase_again=['Confirm', 'Repeat'], filesystem='File system',
               refuse=['minimum requirements', 'does not meet']),
}


class Screen:
    def __init__(self, vm, user='liveuser'):
        self.vm, self.user, self.ocr, self.shot = vm, user, RapidOCR(), 0
        self.out = ROOT / 'vm' / vm / 'ocr'
        self.out.mkdir(parents=True, exist_ok=True)

    def ctl(self, *args, check=False):
        return subprocess.run([sys.executable, str(ROOT / 'tools/vmctl.py'), '--vm-name', self.vm, *args],
                              capture_output=True, text=True, timeout=120, check=check)

    def read(self):
        """[(text, x, y)] of what is on the live desktop now."""
        self.ctl('exec', '/usr/bin/bash', '-c', f'runuser -u {self.user} -- env XDG_RUNTIME_DIR=/run/user/1000 '
                 'WAYLAND_DISPLAY=wayland-1 grim /tmp/ocr.png')
        self.ctl('pull', '/tmp/ocr.png', 'ocr.png')
        self.shot += 1
        path = self.out / f'{self.shot:03d}.png'
        shutil.move(ROOT / 'vm' / self.vm / 'ocr.png', path)
        result = self.ocr(str(path))
        if result.txts is None:
            return []
        return [(text, int(sum(p[0] for p in box) / 4), int(sum(p[1] for p in box) / 4))
                for text, box in zip(result.txts, result.boxes)]

    def click(self, x, y, wait=3.0):
        self.ctl('hmp', 'mouse_set 4')
        self.ctl('click', str(x), str(y), '1280', '800')
        time.sleep(wait)


def norm(value):
    return ''.join(value.lower().split())


def find(lines, needle, exact=False):
    """The lowest match: buttons sit below headings that say the same word."""
    hits = [(x, y) for text, x, y in lines if (norm(text) == norm(needle) if exact else norm(needle) in norm(text))]
    return max(hits, key=lambda p: p[1]) if hits else None


def loader_label(lines, name):
    """The radio button's own label ("OLimine"), not a description that mentions the name."""
    return next(((x, y) for text, x, y in lines
                 if norm(text).endswith(norm(name)) and len(norm(text)) <= len(norm(name)) + 2), None)


def button(lines, names, below=0):
    """An exact label; below=680 limits it to the installer's bottom button row (the sidebar says the same words)."""
    lines = [line for line in lines if line[2] > below]
    for name in names:
        exact = find(lines, name, exact=True)
        if exact:
            return exact
        # Fuzzy: the pointer resting on a button hides letters ("Weiter" read as "Weer"). Short labels stay exact.
        hits = [(x, y) for text, x, y in lines
                if difflib.SequenceMatcher(None, norm(text), norm(name)).ratio() >= (0.75 if len(name) > 3 else 1)]
        if hits:
            return max(hits, key=lambda p: p[1])
    return None


def passphrase_field(rows, words):
    """The first passphrase field. "Confirm passphrase" also contains the word and must not count."""
    plain = [row for row in rows if not any(again.lower() in row[0].lower() for again in words['passphrase_again'])]
    return next((find(plain, w) for w in words['passphrase'] if find(plain, w)), None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('vm')
    parser.add_argument('--lang', choices=TEXT, default='de')
    parser.add_argument('--loader', help='boot menu entry to pick, e.g. rEFInd; default keeps the preselected one')
    parser.add_argument('--alongside', action='store_true', help='install next to the existing system instead of erasing')
    parser.add_argument('--timeout', type=int, default=1500)
    parser.add_argument('--mode', choices=('erase', 'alongside'), default='erase')
    parser.add_argument('--filesystem', choices=('btrfs', 'ext4'), default='btrfs')
    parser.add_argument('--encrypt', action='store_true')
    parser.add_argument('--expect-refusal', action='store_true')
    args = parser.parse_args()
    words, screen = TEXT[args.lang], Screen(args.vm)
    if args.alongside:
        words = {**words, 'erase': words['alongside']}
    end = time.time() + args.timeout
    subprocess.run(['timeout', '240', 'bash', '-c', f'until python3 tools/vmctl.py --vm-name {args.vm} exec /usr/bin/pgrep '
                    'Hyprland >/dev/null 2>&1; do sleep 4; done'], cwd=ROOT, check=True)
    time.sleep(20)
    erased = picked = named = started = False
    scrolled = 0
    options_done = not (args.filesystem != 'btrfs' or args.encrypt)
    last, same = None, 0
    while time.time() < end:
        lines = screen.read()
        joined = ' | '.join(t for t, _, _ in lines)
        running = 'Installer' in joined or 'Installationsprogramm' in joined or find(lines, words['next'][0], True)
        if any(find(lines, w) for w in words['failed']):
            print('FAILED:', joined[:600])
            return 1
        if args.expect_refusal and any(find(lines, w) for w in words['refuse']):
            print('REFUSED:', joined[:600])
            return 5
        ok = button(lines, words['ok'])
        if ok:
            print('DIALOG:', ' '.join(t for t, x, y in lines if ok[1] - 220 < y < ok[1])[:500])
            screen.click(*ok)
        elif started:
            # The confirmation can appear late: click it whenever it is still there.
            # x > 250: not the sidebar, whose "Install" reads much like the confirm button.
            confirm = button([line for line in lines if line[2] < 600 and line[1] > 250], words['install'][:1])
            if confirm:
                screen.click(*confirm, wait=10)
                continue
            if any(find(lines, w) for w in words['done']):
                print('DONE')
                return 0
            time.sleep(20)
            continue
        elif not running:
            icon = find(lines, words['icon'])
            if icon:
                # Desktop icon: two quick clicks just above its label.
                screen.click(icon[0], icon[1] - 40, 0.2)
                screen.click(icon[0], icon[1] - 40, 10)
            else:
                time.sleep(5)
        elif find(lines, words['partitions']) and not erased and find(lines, words['erase']):
            choice = find(lines, words['erase'] if args.mode == 'erase' else words['alongside'])
            if not choice:
                print('AXIS NOT FOUND: install mode', args.mode)
                return 4
            screen.click(*choice, wait=4)
            erased = True
        elif erased and not options_done and find(lines, words['partitions']):
            if args.encrypt:
                box, rows = find(lines, words['encrypt']), screen.read()
                first = passphrase_field(rows, words)
                if not box:
                    print('AXIS NOT FOUND: encrypt checkbox')
                    return 4
                if not first:
                    screen.click(*box, wait=2)
                    rows = screen.read()
                    first = passphrase_field(rows, words)
                again = next((find(rows, w) for w in words['passphrase_again'] if find(rows, w)), None)
                if not first or not again:
                    print('AXIS NOT FOUND: passphrase fields')
                    return 4
                for spot in (first, again):
                    screen.click(*spot, wait=0.5)
                    screen.ctl('type', PASSWORD)
            if args.filesystem != 'btrfs':
                combo = find(screen.read(), words['filesystem'])
                if not combo:
                    print('AXIS NOT FOUND: file system selector')
                    return 4
                screen.click(*combo, wait=1)
                entry = find(screen.read(), args.filesystem)
                if not entry:
                    print('AXIS NOT FOUND: file system', args.filesystem)
                    return 4
                screen.click(*entry, wait=1)
            options_done = True
        elif args.loader and not picked and not loader_label(lines, args.loader) and find(lines, words['boot_heading']):
            # The pictures make the list longer than the window: scroll until the wanted entry shows.
            if scrolled == 8:
                print('AXIS NOT FOUND: boot loader', args.loader)
                return 4
            screen.ctl('wheel', '-4', '700', '500')
            scrolled += 1
            time.sleep(2)
        elif args.loader and not picked and loader_label(lines, args.loader):
            screen.click(*loader_label(lines, args.loader), wait=2)
            picked = True
        elif find(lines, words['users']) and not named:
            # Each field is found by its placeholder text.
            for label, value in zip(words['fields'], ('Max Test', PASSWORD, PASSWORD)):
                spot = button(screen.read(), [label])
                if not spot:
                    print('FIELD MISSING:', label)
                    return 2
                screen.click(*spot, wait=0.5)
                screen.ctl('type', value)
                time.sleep(1)
            named = True
        elif find(lines, words['summary']) and button(lines, words['install'], 680):
            screen.click(*button(lines, words['install'], 680), wait=5)
            confirm = button(screen.read(), words['install'])
            if confirm:
                screen.click(*confirm, wait=10)
            started = True
            print('INSTALLING')
        else:
            nxt = button(lines, words['next'], 680)
            if nxt:
                screen.click(*nxt, wait=5)
            else:
                time.sleep(5)
        same = same + 1 if joined == last else 0
        last = joined
        if same >= 6 and not started:
            print('STUCK:', joined[:600])
            return 2
    print('TIMEOUT:', (last or '')[:600])
    return 3


if __name__ == '__main__':
    sys.exit(main())
