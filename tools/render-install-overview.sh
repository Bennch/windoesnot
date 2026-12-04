#!/usr/bin/env bash
# Render the installer's "What gets installed?" dialog (Qt widget only, no Calamares) to PNG files on the host.
# Usage: tools/render-install-overview.sh [outdir]   -> outdir/{page,dialog,dialog-packages}-{de,en}-{dark,light}.png
# The package list is a fixture (WINDOESNOT_PACKAGE_LIST), never the host's own packages.
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
out=${1:-$(mktemp -d)}; mkdir -p "$out"
src="$project/iso/modules/windoesnotapps"
work=$(mktemp -d); trap 'rm -rf -- "$work"' EXIT
python3 - "$project" "$work/packages.txt" <<'PY'
import json, sys
from pathlib import Path
project, target = Path(sys.argv[1]), sys.argv[2]
names = set((project / 'iso/packages-extra.txt').read_text().split())
for component in json.loads((project / 'iso/software/components.json').read_text())['components']:
    names.update(component['packages'])
names.update({'linux-cachyos', 'base', 'pacman', 'systemd', 'glibc', 'bash', 'coreutils', 'networkmanager', 'firefox', 'cups'})
Path(target).write_text(''.join(f'{name} 1.0-1\n' for name in sorted(names)))
PY
cat > "$work/main.cpp" <<'CPP'
#include <QApplication>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QTimer>
#include "AppSelectionWidget.h"
int main(int argc, char** argv) {
    QApplication app(argc, argv);   // argv: catalog de|en dark|light outprefix
    AppSelectionWidget w(argv[1]);
    const bool german = QString(argv[2]) == "de";
    w.setGerman(german); w.setDarkMode(QString(argv[3]) == "dark"); w.resize(900, 560); w.show();
    const QString prefix = argv[4];
    QTimer::singleShot(300, [&] {
        w.grab().save(prefix + "-page.png");
        QTimer::singleShot(400, [&] {
            auto* dialog = QApplication::activeModalWidget();
            dialog->grab().save(prefix + "-dialog.png");
            dialog->findChild<QPushButton*>("showAllPackages")->click();
            QTimer::singleShot(300, [dialog, prefix] { dialog->grab().save(prefix + "-dialog-packages.png"); dialog->close(); });
        });
        w.showInstallOverview();
        QApplication::quit();
    });
    return app.exec();
}
CPP
g++ -std=c++17 -fPIC -I"$src" $(pkg-config --cflags Qt6Widgets) "$work/main.cpp" "$src/AppSelectionWidget.cpp" -o "$work/render" $(pkg-config --libs Qt6Widgets)
for lang in de en; do for theme in dark light; do
    WINDOESNOT_PACKAGE_LIST="$work/packages.txt" QT_QPA_PLATFORM=offscreen "$work/render" "$project/iso/software/catalog.json" $lang $theme "$out/$lang-$theme"
done; done
echo "$out"
