#!/usr/bin/env python3
"""Render tray icons and verify contrast, theme changes and icon fallback."""
import os
import subprocess
import tempfile
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parents[1]
source = root / 'desktop/config/quickshell/default'
with tempfile.TemporaryDirectory(prefix='wdn-tray-icon-') as tmp:
    base = Path(tmp)
    for name, color in [('dark', (0, 0, 0, 255)), ('white', (255, 255, 255, 255)),
                        ('normal', (230, 110, 40, 255))]:
        Image.new('RGBA', (40, 40), color).save(base / (name + '.png'))
    output = base / 'result.png'
    qml = '''import QtQuick
import "%s" as Shell
Item {
    id: root
    width: 200; height: 40
    Component.onCompleted: console.log("SOFTWARE_RENDERER " + (GraphicsInfo.api === GraphicsInfo.Software))
    Shell.TrayIconImage { x: 0; iconSize: 40; source: "file://%s/dark.png"; darkBar: true }
    Shell.TrayIconImage { x: 40; iconSize: 40; source: "file://%s/white.png"; darkBar: false }
    Shell.TrayIconImage { x: 80; iconSize: 40; source: "file://%s/normal.png"; darkBar: true }
    Shell.TrayIconImage { x: 120; iconSize: 40; source: "image://icon/white?path=%s"; darkBar: false }
    Shell.TrayIconImage { id: switching; x: 160; iconSize: 40; source: "file://%s/dark.png"; darkBar: false }
    Timer { interval: 400; running: true; onTriggered: switching.darkBar = true }
    Timer { interval: 1200; running: true; onTriggered: root.grabToImage(function(result) {
        if (!result.saveToFile("%s")) console.error("Failed to save test image")
        Qt.quit()
    }) }
}''' % (source.as_uri(), base, base, base, base, base, output)
    (base / 'test.qml').write_text(qml)
    def render(**extra):
        env = {**os.environ, 'QT_QPA_PLATFORMTHEME': 'basic', **extra}
        env.pop('QT_QUICK_BACKEND', None) if 'QT_QUICK_BACKEND' not in extra else None
        output.unlink(missing_ok=True)
        result = subprocess.run(['qmlscene6', '--apptype', 'gui', str(base / 'test.qml')],
                                env=env, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=20)
        if result.returncode or not output.exists():
            raise RuntimeError('Rendering failed: ' + result.stdout)
        return Image.open(output).convert('RGBA'), 'SOFTWARE_RENDERER true' in result.stdout

    # Lite Mode runs Qt Quick's software renderer (QT_QUICK_BACKEND=software), which cannot run the contrast shader:
    # the icons must stay visible (opaque) there, with their own colours.
    soft, _ = render(QT_QUICK_BACKEND='software')
    for x in (20, 60, 100, 140, 180):
        assert soft.getpixel((x, 20))[3] >= 250, ('icon invisible in the software renderer', x, soft.getpixel((x, 20)))
    assert all(abs(soft.getpixel((100, 20))[i] - (230, 110, 40)[i]) < 10 for i in range(3)), soft.getpixel((100, 20))

    pixels, is_software = render()
    if is_software or os.environ.get('QT_QPA_PLATFORM') == 'offscreen':
        # The offscreen test platform of the offline suite (and the software renderer) does not run the contrast shader: only the visibility can be
        # checked there. The contrast itself is asserted below on a real display / GPU backend.
        for x in (20, 60, 100, 140, 180):
            assert pixels.getpixel((x, 20))[3] >= 250, ('icon invisible', x, pixels.getpixel((x, 20)))
        print('PASS: tray icons visible in the software renderer (contrast needs a GPU backend, skipped here)')
        raise SystemExit(0)
    dark, white, normal, fallback, switched = [pixels.getpixel((x, 20)) for x in (20, 60, 100, 140, 180)]
    assert dark[0] >= 180 and dark[3] >= 250, dark
    assert white[0] <= 100 and white[3] >= 250, white
    assert all(abs(normal[i] - (230, 110, 40)[i]) < 10 for i in range(3)), normal
    assert fallback[0] <= 100 and fallback[3] >= 250, fallback
    assert switched[0] >= 180 and switched[3] >= 250, switched
print('PASS: tray icon contrast, fallback and live theme switch')
