#!/usr/bin/env python3
"""Measure how bright the pixels of one window are, as the compositor draws them right now.

Used by BackdropContrast.qml: a glass panel is blurred by Hyprland, so QML cannot see what lies behind it. The
region of the window is read back (grim, already shrunk to a few dozen pixels) and the brightness distribution is
printed as one JSON line. Values are the encoded (sRGB) luma 0..1; p50 is the typical pixel behind the text.

  backdrop-probe.py WINDOW_TITLE
"""
import json
import subprocess
import sys
import time

TARGET_WIDTH = 32          # pixels across; plenty for a median, nearly free to read back


def finish(**fields):
    print(json.dumps(fields))
    return 0 if fields.get('ok') else 1


def hyprctl(*args):
    return json.loads(subprocess.run(['/usr/bin/hyprctl', *args, '-j'], capture_output=True, text=True, timeout=5).stdout)


def main(title):
    started = time.perf_counter()
    try:
        client = next((c for c in hyprctl('clients') if c['title'] == title and c.get('mapped', True)), None)
        if client is None:
            return finish(ok=False, error='no-window')
        monitor = next(m for m in hyprctl('monitors') if m['id'] == client['monitor'])
        x, y = client['at']
        w, h = client['size']
        # The region must lie on its monitor (logical pixels; width/height swap when the monitor is rotated).
        scale = monitor.get('scale') or 1
        mw, mh = monitor['width'] / scale, monitor['height'] / scale
        if monitor.get('transform', 0) % 2:
            mw, mh = mh, mw
        x0, y0 = max(x, monitor['x']), max(y, monitor['y'])
        x1, y1 = min(x + w, monitor['x'] + mw), min(y + h, monitor['y'] + mh)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return finish(ok=False, error='off-screen')
        factor = min(1.0, TARGET_WIDTH / (x1 - x0))
        raw = subprocess.run(['grim', '-g', f'{int(x0)},{int(y0)} {int(x1 - x0)}x{int(y1 - y0)}', '-s', f'{factor:.4f}',
                              '-t', 'ppm', '-'], capture_output=True, timeout=5).stdout
        header = raw.split(b'\n', 3)
        width, height = (int(v) for v in header[1].split())
        pixels = header[3]
        luma = sorted((0.2126 * pixels[i] + 0.7152 * pixels[i + 1] + 0.0722 * pixels[i + 2]) / 255
                      for i in range(0, width * height * 3, 3))
        n = len(luma)
        return finish(ok=True, p25=round(luma[n // 4], 4), p50=round(luma[n // 2], 4), p75=round(luma[n * 3 // 4], 4),
                      samples=n, ms=round((time.perf_counter() - started) * 1000))
    except Exception as error:  # a failed measurement must never break the panel
        return finish(ok=False, error=repr(error))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]) if len(sys.argv) > 1 else finish(ok=False, error='usage'))
