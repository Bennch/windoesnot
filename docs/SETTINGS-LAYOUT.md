# Einstellungen: gruppierter Aufbau (Experiment)

Zusätzlicher, umschaltbarer Aufbau der Seitenleiste von Settings. Die Seiten und ihr Code bleiben unverändert; neu ist nur,
wie die Seitenleiste gegliedert ist: beschriftete Gruppen mit flachen Einträgen und Icons, ein Eintrag je Thema. Nur die
Gliederung ist Vorbild, das Aussehen (Akzentfarbe, Radius, Schriften) bleibt unser eigenes.

* **Standard bleibt "Klassisch".** Der klassische Aufbau ist exakt die bisherige Seitenleiste (`ListModel` in `Settings.qml`).
* Der gruppierte Aufbau ist rein additiv. Alle bisherigen Seiten-Ids (`maintenance`, `input`, ...) funktionieren weiter,
  auch für Sprünge aus anderen Seiten (Sicherheit, Diagnose, Suche, IPC `setCategory`): sie setzen `currentCategory`,
  die Seitenleiste zieht den passenden Eintrag nach.

## Aufbau (gruppiert)

Daten: `desktop/config/quickshell/default/settings/NavModel.qml` (JSON-Block, wird von
`tests/test-settings-nav-model.py` geprüft). Labels: `navgroup.*`, `navg.*` plus vorhandene `nav.*`/`system.*`-Keys (de + en).

| Gruppe | Eintrag | Öffnet (klassische Quelle) |
|---|---|---|
| Personalisierung | Aussehen | Seite `appearance` |
| | Hintergrund | Seite `background` |
| | Desktop | Seite `desktop` |
| | Taskleiste | Seite `alignment` (Taskleiste & Startmenü) |
| | Startmenü | Wrapper `nav_start`: Karte `StartOrbSettings` (klassisch: Aussehen > Startknopf) |
| | Benachrichtigungen | Wrapper `nav_notifications`: Karte `NotificationSettings` (klassisch: unten auf Taskleiste & Startmenü) |
| System | Monitore | Seite `monitors` |
| | Akku & Energie | Seite `power` |
| | Spiele & Grafik | Wrapper `nav_gaming`: Karte `HybridGpuCard` + Knopf zum Eintrag "Kernel & Leistung" (Scheduler, EAC) |
| | Apps | Seite `apps` |
| | Backups | Seite `backups` |
| | Windows-Modus | Seite `winmode` (nur sichtbar, wenn der Modus aktiv ist, wie klassisch) |
| Geräte & Netzwerk | Eingabe, Sprache & Zeit | Seite `input` (enthält weiterhin Drucker, RTC-Karte, Zeitzone) |
| | Drucker | Wrapper `nav_printers`: `PrinterCategory` |
| | Netzwerk & Internet | Wrapper `nav_network`: `ConnectivityCard` (klassisch: Info) + Knöpfe für Netzwerk-/Bluetooth-/Ton-Panel |
| | Barrierefreiheit | Seite `accessibility` |
| Konten & Sicherheit | Konto | Seite `maintenance`, Tab 0 (Konto) |
| | Sicherheit | Seite `security` |
| Wartung & Info | Wartung | Seite `maintenance`, Tab 1 |
| | Kernel & Leistung | Seite `maintenance`, Tab 2 |
| | Diagnose | Seite `maintenance`, Tab 3 |
| | Updates | Seite `updates` |
| | Info | Seite `info` |

Die Wrapper-Seiten sind in `settings/NavPages.qml` (eine kleine Datei, je Art ein `Component`) und stapeln nur vorhandene
Karten. Nichts wird aus den klassischen Seiten entfernt; die Karten erscheinen dort weiter.

Nicht umgesetzt (kein Gegenstück in den Einstellungen oder zu groß für dieses Experiment): Helligkeit/Nachtlicht
(Panel, keine Karte), Bildschirmsperre/Anmeldung als eigener Eintrag, Ton als eigene Seite, Link "Systemeinstellungen"
unten, Gamepad als Karte (steckt inline in `InputCategory.qml`), Systemexport-Karte unter Backups.

## Umschalten

* Einstellungen > Aussehen > ganz unten "Aufbau der Einstellungen": Klassisch / Gruppiert (experimentell).
* Nach dem Umschalten auf "Gruppiert" erscheint unten die Leiste "Neuen Aufbau behalten?" mit 15-Sekunden-Countdown.
  "Behalten" speichert, "Zurücksetzen" oder Ablauf der Zeit kehren zu klassisch zurück. Gespeichert wird erst bei "Behalten"
  (`settingsLayout=grouped` in `settings.txt`; Neustart während des Countdowns ergibt klassisch).
* CLI: `windoesnot-settings --layout grouped|classic|status`; IPC: `qs ipc call windoesnot-settings setLayout classic`.

## Zurücksetzen (drei Schichten)

1. **Bestätigungsleiste** (siehe oben): ohne Bestätigung nach 15 s automatisch klassisch.
2. **Immer verfügbar:** `windoesnot-settings --layout classic` (funktioniert ohne laufende Shell) oder von Hand
   `echo classic > ~/.config/windoesnot/settings-layout-override`. Diese Datei gewinnt gegen den gespeicherten Wert;
   sie wird beim Öffnen der Einstellungen gelesen. Wieder freigeben: Datei löschen oder `--layout grouped`.
3. **Laufzeit-Rückfall:** Lässt sich `NavModel.qml` nicht laden oder ist es inkonsistent (Seite fehlt, Eintrag ohne Ziel,
   verwaiste Seite, Tab ohne Eintrag) oder lädt `NavPages.qml` nicht, bleibt/wird der Aufbau klassisch; im Journal steht
   `[settings-nav] grouped layout disabled, using classic: ...`.

## Suche und Sprünge

* Treffer führen auf die Seite wie bisher. Im gruppierten Aufbau wird der Treffer dem passenden Eintrag zugeordnet und
  mit dessen Label angezeigt. Für Wartung & Kernel kennt der Suchindex den Tab (`tabs`-Feld in `SearchIndex.js`,
  additiv, vom Generator `tools/build-settings-search-index.py`): ein Treffer aus der Diagnose öffnet "Diagnose".
* Texte der Wrapper-Karten werden im Index weiter unter ihrer klassischen Seite geführt (z. B. Drucker unter "Eingabe, Sprache
  & Zeit"), Treffer landen also auf der klassischen Seite, die die Karte weiter enthält.
* Sicherheitszentrale (`pages`-Map), Diagnose-"Öffnen"-Knöpfe, Apps/Tray, `shell.qml`, IPC `setCategory`/`setSection`:
  alle setzen `currentCategory` auf klassische Ids und funktionieren in beiden Aufbauten unverändert.

## Experiment entfernen

1. `settings/NavModel.qml`, `settings/NavPages.qml`, `settings/SettingsLayoutCard.qml` und deren `qmldir`-Zeilen löschen.
2. In `AppearanceCategory.qml` die Zeile `SettingsLayoutCard` (und den Trenner davor) löschen.
3. In `SystemCategory.qml` den Block `applyNavTab`/`Connections` löschen.
4. In `Settings.qml` alles zwischen den Kommentaren "Experimental grouped sidebar", "---- Grouped layout" und dem
   zweiten `Repeater` der Seitenleiste sowie die Leiste `layoutConfirmBar`, `navPageLoader` und `settingsLayout` in
   Laden/Speichern entfernen; den Repeater der klassischen Liste wieder direkt am `ListModel` führen.
5. `Search.js`/Generator: das optionale `tab`/`tabs` entfernen (Index regenerieren), `windoesnot-settings --layout`
   und die Tests `test-settings-nav-*.py` löschen. Die Zeile in `.gitignore` entfernen.

## Nicht geprüft

Quickshell läuft in der Entwicklungsumgebung nicht: nichts davon wurde gerendert oder geklickt. Geprüft sind Syntax
(`qmllint`), das Datenmodell (`tests/test-settings-nav-model.py`), i18n, Suchindex, qmldir. In CI läuft
`tests/test-settings-nav-ui.py` (lädt `NavModel`, alle Wrapper und die Karte offscreen). Visuell zu prüfen: Gruppenköpfe und
Abstände der Seitenleiste (Scrollen bei 700 px Höhe), Aktiv-Markierung beim Tab-Wechsel innerhalb von "Wartung & Kernel"
(die Markierung bleibt auf dem Eintrag, der geöffnet wurde), Wechsel der Seite Wrapper <-> klassisch, Bestätigungsleiste
(Position, Countdown), Hell/Dunkel, Hybrid-GPU-Karte auf einem Gerät mit zwei GPUs, Drucker-Wrapper mit CUPS.
