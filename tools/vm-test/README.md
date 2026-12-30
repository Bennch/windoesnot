# VM-Prüfung einer ISO (headless, GL)

Skripte, mit denen eine frisch gebaute ISO in einer Wegwerf-VM installiert und geprüft wird.
Alle Skripte laufen auf dem Entwicklungsrechner, die VM wird mit `build-and-run.sh` gestartet.

1. VM starten (GL, ohne Fenster): `./build-and-run.sh --run-only <iso> --fresh-vm --headless --graphics gl --vm-name fin --memory 4096 --cpus 2 [--language de]`
2. `tools/vmctl.py --vm-name <voller Ordnername> push tools/vm-test/guest-env.sh /tmp/guest-env.sh`
3. Installer durchfahren: `tools/vm-test/drive-install-de.sh <VM> 536` (systemd-boot, DE) oder `drive-install-en.sh <VM> 0` (GRUB, EN). Koordinaten gelten für 1280x800.
4. Installierte Platte booten: `./build-and-run.sh --boot-installed --headless --graphics gl --vm-name <VM> --memory 4096 --cpus 2`, anmelden (Benutzer `maxt`, Passwort `Test12345`, nur Wegwerf-VM).
5. Prüfungen: `tools/vmctl.py --vm-name <VM> push tools/vm-test/checks.sh /tmp/checks.sh` und `exec /usr/bin/bash /tmp/checks.sh`.
6. Szenen für Screenshots: `tools/vm-test/capture-scenes.sh <VM> maxt <Ausgabeordner>`.

Wichtig: Klicks in headless VMs kommen nur an, wenn vorher `vmctl hmp "mouse_set 4"` (USB-Tablet) gesetzt wurde. Mit GL
geht QEMU-`screendump` nicht; Bilder entstehen im Gast per `grim` (`shot.sh`). Nach jeder Installation das Quickshell-Log
auf Warnungen prüfen: `qs log -c default | grep -E "WARN|ERROR"` (so wurden mehrere stille Fehler gefunden).

## CPU-Kompatibilität (alte Prozessoren)

Die ISO mit der ältesten Ziel-CPU starten und alle gelieferten Programme prüfen:

1. `WINDOESNOT_VM_CPU=Conroe ./build-and-run.sh --run-only <iso> --fresh-vm --headless --graphics soft --vm-name cpu --memory 4096 --cpus 2 --language de` (Conroe: nur SSSE3, entspricht Pentium T4500 / Core 2).
2. `tools/vmctl.py --vm-name <voller Ordnername> push tools/vm-test/cpu-compat.sh /tmp/cpu-compat.sh`, im Gast per `exec /usr/bin/bash -c 'nohup /usr/bin/bash /tmp/cpu-compat.sh > /tmp/cc.out 2>&1 &'` starten (exec hat ein 30-s-Limit), danach `/tmp/cc.out` lesen. Erwartet: `CPU-COMPAT: OK`, `invalid-opcode traps: 0`.
3. Die ISO einer älteren Stufe schlägt hier fehl (Gegenprobe, dass der Test den Fehler findet).

`WINDOESNOT_VM_RES=1920x1080` startet die VM direkt in dieser Auflösung (für Screenshots).

## Popup-Platzierung

`tools/verify-popup-placement.py` im Gast als Benutzer der grafischen Sitzung ausführen (Umgebung wie in `checks.sh`:
`XDG_RUNTIME_DIR`, `WAYLAND_DISPLAY`, `HYPRLAND_INSTANCE_SIGNATURE`). Es öffnet jedes Panel über `qs ipc -c default call windoesnot-panels toggle <name>`
und prüft Sprünge, Bündigkeit zur Taskleiste und Monitorgrenzen.


## Installations-Matrix (`run-matrix.py`)

Ein deklaratives Fallfile (`tests/cases/install.json`), ein Runner (`tools/vm-test/run-matrix.py`) und ein Offline-Test
(`tests/test-vm-matrix.py`). Der Runner erweitert das Fallfile zu Einzelfällen, prüft unmögliche Kombinationen, startet pro
Fall eine eigene QEMU-VM, fährt den Installer mit den vorhandenen Treibern, bootet die installierte Platte, sammelt Fakten im
Gast (`matrix-probe.py`) und bewertet sie gegen die Erwartungen des Falls.

### Auf einem KVM-Rechner starten

Voraussetzungen: `/dev/kvm` (ohne den Runner bricht ab; `--allow-emulation` erzwingt langsame, unzuverlässige Emulation), `qemu-system-x86_64`,
`qemu-img`, OVMF (`edk2-ovmf`, für Secure Boot die `secboot`-Variante), optional `swtpm`, die OCR-Umgebung von `ocr-install.py`
(`build/host-tools/ocr-venv`) und ein kurzer Checkout-Pfad (Unix-Socket-Pfade sind auf 107 Byte begrenzt).

```sh
tools/vm-test/run-matrix.py --list                       # alle Fälle, kein ISO nötig
tools/vm-test/run-matrix.py --dry-run --case 'uefi-*-luks2'   # Plan und QEMU-Befehle, startet nichts
tools/vm-test/run-matrix.py --iso out/windoesnot.iso --smoke --jobs 2
tools/vm-test/run-matrix.py --iso out/windoesnot.iso --jobs 2 --windows-golden ~/golden/win11.qcow2
tools/vm-test/run-matrix.py clean-disks --run-id <run-id>     # Platten eines früheren Laufs löschen
```

Optionen: `--case <id|glob>` (wiederholbar), `--smoke`, `--jobs N` (jeder Fall braucht `memory_mb` RAM), `--keep-disks`,
`--screenshot-interval S`, `--results-dir`, `--run-id`. Ergebnis: `test-results/<run-id>/summary.json`, `junit.xml` und je Fall
`<case>/{serial-install.log, serial.log, screens/, driver.log, probe.json, evidence.json}`. Exit 0 = kein Fall `failed`/`error`.
Statuswerte: `passed`, `failed`, `error` (Infrastruktur, einmal automatisch wiederholt; Produktfehler werden nie wiederholt),
`skipped` (z. B. kein Windows-Image, Treiber kann den Fall nicht), `manual` (nur von Hand), `observed` (`report_only`, nie rot).
`clean-disks` löscht nur reguläre Dateien in `<results>/<run-id>/<case>/disks/` und nur in einem Lauf-Ordner, den der Runner selbst angelegt hat
(Marker `.run-matrix-owner`); Symlinks und alles außerhalb bleiben.

### Fallfile (Schema)

```jsonc
{
  "schema_version": 1,
  "defaults": { ... },            // Werte für jeden Fall, siehe unten
  "windows_fixture": { "env": "WDN_WINDOWS_GOLDEN", "note": "..." },
  "cases":  [ { "id": "...", ... } ],            // einzelne Fälle
  "matrix": [ { "id": "uefi-{bootloader}-{filesystem}-en", "title": "...",
                "axes": { "bootloader": [...], "filesystem": [...] },   // kartesisches Produkt
                "base": { ... },                                       // feste Werte für alle erzeugten Fälle
                "skip": [ { "bootloader": "grub", "reason": "..." } ],  // Kombinationen weglassen
                "priority_for": [ { "match": { ... }, "priority": "smoke" } ] } ]
}
```

| Feld | Werte |
|---|---|
| `firmware` | `bios`, `uefi`, `uefi-secureboot` (OVMF-secboot-Code, `smm=on`; fehlt die Firmware auf dem Host, wird der Fall übersprungen) |
| `bootloader` | `grub`, `limine`, `refind`, `systemd-boot` (BIOS erlaubt nur `grub`) |
| `filesystem` | `btrfs`, `ext4` |
| `encryption` | `none`, `luks2` (Passphrase wie `PASSWORD` in `ocr-install.py`, wird im initramfs blind per QMP getippt) |
| `mode` | `erase` (Platte löschen), `alongside` (neben Windows, gemeinsame ESP, eine Platte), `separate-esp` (Windows auf eigener Platte, Ziel ist eine zweite leere Platte), `manual` (manuelle Partitionierung), `shared-esp` (manuell, ESP von Windows wiederverwenden) |
| `language` | `de`, `en` |
| `network` | `offline` (`-nic none`), `online` (User-NAT), `wifi` (nur mit `manual: true`) |
| `disk_gb`, `memory_mb`, `cpus`, `timeout_min` | Größe der Zielplatte, VM-Ressourcen, Zeitlimit des Falls (Faktor 4 bei Emulation) |
| `tpm` | `true`: swtpm-TPM 2.0 (`tpm-tis`) an der VM; es wird nur bereitgestellt, nichts damit entsperrt |
| `priority` | `smoke` (Schnelltest, etwa 6 Fälle) oder `full` |
| `manual` | wird nie automatisch ausgeführt, nur gelistet (Status `manual`) |
| `report_only` | Ergebnis wird aufgezeichnet, kann den Lauf nicht rot machen (Secure Boot: wir liefern kein signiertes Boot-Material) |
| `outcome` | `installed` (Standard) oder `installer-refuses` (z. B. 8-GB-Platte; Treiber muss Exit 5 liefern, danach keine Prüfungen) |
| `expect`, `expect_when`, `expect_remove` | Prüfungen. `expect` ersetzt die Standardliste, `expect_when` (`{"when": {axis: wert-oder-liste}, "checks": [...]}`) fügt bedingte hinzu, `expect_remove` streicht Namen |

Prüfungen (Name, Parameter): `sddm_login` (sddm und graphical.target aktiv), `root_fs` (`fstype`, Standard der Fall),
`subvolumes` (`names`), `snapshot_present` (`min`), `bootloader_entry` (`contains`), `recovery_entry` (Titel aus
`iso/recovery_entries.py`, je Sprache), `luks_active`, `windows_boot_entry` (efibootmgr oder Bootmenü), `windows_partition_intact`
(NTFS noch da), `journal_clean` (`units`, Pflicht: keine Fehler seit dem Boot), `network_up`, `secureboot_state` (nur Beobachtung).
Prüfungen, die zu den Achsen eines Falls nicht passen (z. B. `snapshot_present` bei ext4), lehnt die Validierung ab.

### Treiber

Der Installer wird über `ocr-install.py` gefahren (liest den Bildschirm per OCR, sprachunabhängig). Für die Matrix hat es die Optionen
`--mode erase|alongside`, `--filesystem btrfs|ext4`, `--encrypt`, `--expect-refusal` bekommen; die Beschriftungen dafür sind **noch nicht
auf echter Hardware geprüft**. Findet es ein Element nicht, endet es mit Exit 4 (Fall wird `skipped`, nicht geraten). Manuelle Partitionierung
(`manual`, `shared-esp`) treibt noch kein Skript. Die alten Koordinaten-Skripte `drive-install-en.sh` und `drive-install-de.sh` gelten
weiter für genau eine Kombination (Platte löschen, Btrfs, ohne Verschlüsselung; `WDN_DRIVER=legacy` wählt sie). Jeder Fall bekommt
`WDN_CASE_*`-Variablen (VM, Sprache, Bootloader, Modus, Dateisystem, Verschlüsselung) in die Umgebung.

### Windows-Golden-Image (optional)

Für `alongside`, `separate-esp`, `shared-esp` und das BitLocker-Szenario: einmal von Hand eine Windows-Evaluierungsversion in einer
UEFI-VM mit GPT und eigener ESP installieren (Tools und Image besorgt man selbst, der Runner lädt nichts herunter), herunterfahren und die qcow2 als
schreibgeschützte Basis ablegen, z. B. `chmod a-w win11.qcow2`. Jeder Fall legt daraus ein Copy-on-Write-Overlay an
(`qemu-img create -f qcow2 -b win11.qcow2 -F qcow2 disk0.qcow2`), die Basis bleibt unverändert. Pfad über `--windows-golden` oder `WDN_WINDOWS_GOLDEN`;
ohne Image werden diese Fälle `skipped`. Das Szenario BitLocker + TPM mit Boot-Reihenfolge (`uefi-grub-btrfs-luks2-bitlocker-tpm-bootorder`)
bleibt `manual`: die Windows-VM braucht dafür ein Image mit aktiviertem BitLocker und einen swtpm-Zustand, der mit dem Image zusammen aufgehoben wird.

### Einen Fall hinzufügen

1. In `tests/cases/install.json` unter `cases` einen Eintrag ergänzen (nur abweichende Felder, den Rest liefert `defaults`), oder bei einer
   Achsenkombination einen `matrix`-Block erweitern.
2. `tools/vm-test/run-matrix.py --list` (validiert, nennt jede Unmöglichkeit mit Fall-ID) und `--dry-run --case <id>` ansehen.
3. `python3 tests/test-vm-matrix.py`. Eine neue Prüfung gehört in `CHECKS` und `_check_one` in `run-matrix.py` (plus die Fakten in `matrix-probe.py`).
