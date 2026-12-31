# Settings map and search audit

Stand: Audit von `Settings.qml`, `settings/*Category.qml`, `i18n/{de,en}.js` und `settings/SearchIndex.js`.
Mentales Modell: Windows 11 Einstellungen. Reine Analyse; verschoben wurde nichts (siehe "Vorschläge").

## 1. Wie Seiten registriert sind

* `Settings.qml` hat eine feste Navigation (ListModel, ca. Zeile 2751): `desktop, monitors, background, appearance, alignment, input, accessibility, power, apps, winmode, maintenance, backups, security, updates, info`. Jede Seite ist ein eigener `Loader` (`<name>Loader`) plus Eintrag in `loaders`-Map (Suche springt per `currentCategory`) und Header-Key `header.<page>`.
* Label: `nav.<page>` (de/en). Verwaiste Nav-Keys (nirgends im QML benutzt): `nav.about` ("Telemetrie & Datenschutz"), `nav.help`, `nav.kernel`, `nav.colors`. Die Seite `info` heißt in der Navigation nur "Info", der Datenschutz-Bericht ist darin versteckt.
* Unterseiten mit Tabs: `maintenance` = `SystemCategory` mit 4 Tabs (Konto | Wartung | Kernel & Leistung | Diagnose). Die Suche kennt nur die Seite, nicht den Tab.
* `winmode` erscheint nur, wenn aktiviert, und ist nicht im Suchindex.
* Suche: `settings/Search.js` sucht über Seiten-Label + alle Texte, die `tools/build-settings-search-index.py` pro Seite einsammelt (i18n-Keys und feste Texte aus den in `PAGES` genannten Dateien). Treffer führen auf die Seite, nicht auf die Karte. Aliasmechanismus: `SYNONYMS` (pro i18n-Key) und `EXTRA_KEYS` (Keys, die der Scanner nicht findet, z. B. dynamisch gebaute).

## 2. Seiten und Karten (Ist) mit Windows-Entsprechung

| Seite (nav) | Karten / Abschnitte | Windows-11-Pendant |
|---|---|---|
| Desktop | Symbolgröße, Raster, Beschriftung, Papierkorb | Personalisierung (Desktopsymbole) |
| Monitore | Anordnung, Auflösung/Hz/Rotation/Skalierung, VRR, Primärmonitor, Profile, Cursor ausrichten | System > Anzeige |
| Hintergrund | Hintergrundbild je Monitor, Anmeldebildschirm (SDDM), Bootloader-Theme | Personalisierung > Hintergrund / Sperrbildschirm |
| Aussehen | Theme-Presets, hell/dunkel, Fenster-Modus (Tiling/Floating), Glas, GTK/Cursor/Icon-Theme, Titelleiste, Schriften, Farben, **Startknopf** | Personalisierung (Farben, Designs, Schriftarten) |
| Taskleiste & Startmenü | Ausrichtung, Icons, Wetter, Systembereich, Startmenü-Sidebar, **Benachrichtigungen** | Personalisierung > Taskleiste/Start; Benachrichtigungen gehören zu System |
| Eingabe, Sprache & Zeit | Sprache, Datum/Zeit/Zeitzone/NTP, Kalender/Feiertage, Maus, Tastatur, Touchpad, Gamepad, **Drucker**, Hardware-Uhr (RTC), Zeitzone erkennen | Zeit & Sprache + Bluetooth & Geräte |
| Barrierefreiheit | Lupe, Bildschirmtastatur, Farbfilter, Zeiger/Textgröße, Animationen | Barrierefreiheit |
| Akku & Energie | Akku, Energieprofil, Inaktivität & Sperre, Deckel/Ein-Aus-Taste, Akku-Warnungen, Ruhezustand, (Panel) Helligkeit, Nachtlicht | System > Netz- und Energiesparmodus (+ Anzeige für Helligkeit/Nachtlicht) |
| Apps | Optionale Tray-Werkzeuge, Standard-Apps, Icon-Überschreibungen, Dateimanager, Flatpak-Rechte, Freigegebene Ordner, Web-App, Terminal-Shell, VM-Zwischenablage | Apps > Standard-Apps / Installierte Apps |
| Windows-Modus | Windows-Programme, Prefix, Kompatibilität | (keine Entsprechung) |
| Wartung & Kernel (Tabs) | Konto: Passwort, Profilbild, **Fingerabdruck**, Konten, Systemexport. Wartung: Geräteinfo, Leichtmodus, pacnew, Paket-/Cache-Reparatur, Dienste. Kernel: Kernel-Auswahl, Scheduler, EAC, **Hybrid-GPU**. Diagnose: Checks mit "Öffnen"-Buttons | Konten + System > Info + Windows Update > erweitert |
| Backups | Dateien sichern, Systemstände/Wiederherstellungspunkte (Plan, Aufbewahrung) | System > Wiederherstellung / Windows-Sicherung |
| Sicherheit | Ampel + Zeilen (Firewall, Updates, Backups, Wiederherstellung, Verschlüsselung, Secure Boot, Bildschirmsperre, Passwort, Fingerabdruck, DNS), **Schutzstufe (Hardening)** | Datenschutz & Sicherheit > Windows-Sicherheit |
| Updates | System-/Programm-Updates, WinDoesNot-Version, AUR, Testing-Kanal, Arch-News | Windows Update |
| Info | Über, Hilfe & Kurzbefehle, Datenschutz-Bericht, **Verbindungsprüfung** | System > Info + Datenschutz |

Nicht in den Einstellungen, sondern in Panels/Tools: Netzwerk/WLAN/VPN/Flugmodus (`NetworkPanel`, `windoesnot-airplane`), Bluetooth, Ton/Lautstärke. Die Diagnose-Seite verlinkt darauf.

## 3. Falsch oder unglücklich platziert (12)

| # | Feature | Ist | Wo sucht ein Windows-Nutzer | Vorschlag | Aufwand |
|---|---|---|---|---|---|
| 1 | Hybrid-GPU-Karte | Wartung & Kernel > Kernel | System > Anzeige > Grafik | Monitore-Seite, Abschnitt "Grafik" | S–M (Karte ist eigene Datei) |
| 2 | Verbindungsprüfung / Captive Portal | Info (Telemetrie & Datenschutz) | Netzwerk & Internet | neue Seite "Netzwerk" oder Sicherheit > Datenschutz | S |
| 3 | Drucker | Eingabe, Sprache & Zeit | Bluetooth & Geräte > Drucker | eigene "Geräte"-Gruppe (Maus, Tastatur, Touchpad, Gamepad, Drucker) | M |
| 4 | Benachrichtigungen | unten auf Taskleiste & Startmenü | System > Benachrichtigungen | eigene Karte unter Akku/"System" oder eigene Seite | S |
| 5 | Helligkeit & Nachtlicht | Panel von Akku & Energie | System > Anzeige | Monitore-Seite | M (Panel-Aufruf aus Power) |
| 6 | Bildschirmsperre / Inaktivität | Akku & Energie | Personalisierung > Sperrbildschirm / Konto > Anmeldeoptionen | Link von Konto/Hintergrund (Sicherheit verlinkt schon) | S |
| 7 | Fingerabdruck | Wartung & Kernel > Konto | Konten > Anmeldeoptionen | Passt grob; Link von Sicherheit existiert; Tab "Konto" besser als eigene Seite "Konten" | M |
| 8 | Konto-Tab unter "Wartung & Kernel" | Tab 1 von 4 | Konten (Hauptpunkt) | eigene Seite "Konten" | M (Tabs trennen, Loader + nav) |
| 9 | Easy Anti-Cheat, Scheduler | Kernel-Tab | Spiele | Seite "Spiele" (EAC, Scheduler, Hybrid-GPU, Gamepad) | M–L |
| 10 | Systemexport | Konto-Tab | System > Wiederherstellung / Backups | Backups-Seite | S |
| 11 | Startknopf | Aussehen | Personalisierung > Start | Taskleiste & Startmenü | S |
| 12 | Geräteinfo ("Dein Gerät") | Wartung-Tab | System > Info | Info-Seite | M |

Nicht falsch, aber erwähnt: Secure Boot und Schutzstufe unter Sicherheit entsprechen Windows "Gerätesicherheit"; Secure-Boot-Voraussetzung für EAC steht zusätzlich im Kernel-Tab (Dublette, Hinweis genügt).

## 4. Dubletten und Verwaiste

* Akku-Tray-Schalter ("Akkustand, Energieprofil und Helligkeit ...") sowohl auf Akku & Energie als auch unter Apps > Optionale Werkzeuge. Genauso Drucker- und Wetter-Tray-Schalter (Apps) vs. Drucker (Eingabe) / Wetter (Taskleiste).
* Zeiger: Mauszeiger-Theme (Aussehen) vs. Zeigergröße (Barrierefreiheit).
* "Bilder"/"Eigenes Bild auswählen" (Startknopf) taucht in Aussehen und im Hintergrund-Umfeld auf.
* Sicherheitszeilen `backups` und `restore_points` führen beide auf Backups.
* Verwaiste Nav-Keys: `nav.about`, `nav.help`, `nav.kernel`, `nav.colors`; Sicherheitszeilen `encryption`, `secure_boot`, `hardening` haben keinen "Öffnen"-Link (kein Ziel vorhanden, Secure Boot/Hardening werden auf der Seite selbst bedient, Verschlüsselung hat keine Einstellung).
* Vor dem Audit fehlten diese Dateien im Suchindex (Seiten durchsuchbar nur teilweise): ThemePresets, NotificationSettings, FileManagerSettings, FlatpakPermissions, SharedFolders, CustomWebApp, DiagnoseCategory, ExportSystem, FileBackupCard; Sicherheit kannte Fingerabdruck/DNS/Schutzstufe nicht. Behoben. Weiter offen: WinModeCategory (Seite nur bei aktiviertem Modus erreichbar).

## 5. Suchaudit (de + en, Top 3 Treffer, Seite genügt)

Ausgewertet mit einem Node-Harness, der `Search.js` + `SearchIndex.js` ausführt, 77 Suchwörter x 2 Sprachen.

Vorher falsch/leer: Batterie, Energiesparen, Sperrbildschirm, Bildschirmsperre (nur Sicherheit, nicht Energie), DNS, Bildschirm (fand Sperre statt Monitore), Dunkelmodus, Standard-Apps, Benachrichtigungen/notifications, Hardening, Scanner, Festplatte, Spiele, Netzwerk/WLAN-Familie (Bluetooth, VPN, Hotspot, Flugmodus, airplane mode, Proxy), Ton/Sound/Lautstärke, Fingerabdruck in Sicherheit. Alle mit Aliasen behoben (`SYNONYMS`/`EXTRA_KEYS`).

Bewusst nicht gelöst (Funktion existiert nicht in den Einstellungen):
* Autostart: kein Einstellungspunkt (nur Backup-Texte). Feature fehlt.
* Proxy: kein Einstellungspunkt. Feature fehlt.
* Netzwerk/WLAN/VPN/Hotspot/Flugmodus/Bluetooth/Ton: Suche führt nun auf Wartung > Diagnose (dort "Netzwerk/Bluetooth/Ton öffnen"), ein echtes Ziel gäbe eine Seite "Netzwerk & Geräte".
* "Windows" findet Apps/Eingabe statt Windows-Modus (Seite nicht indiziert).
* "Speicher" (de) findet zuerst "Speichern"-Buttons, weil das Wort ein Präfix ist.

## 6. Vorschläge (nicht umgesetzt), nach Nutzen

1. Seite "Konten" aus dem Konto-Tab herauslösen (Passwort, Fingerabdruck, Bildschirmsperre-Link, Profilbild): M.
2. Hybrid-GPU + Helligkeit + Nachtlicht in Monitore (Windows: Anzeige): M.
3. Drucker (+ Gamepad) in "Geräte"/Bluetooth & Geräte; Seite "Eingabe, Sprache & Zeit" bleibt schlanker: M.
4. Seite "Netzwerk & Internet" mit Verbindungsprüfung, Link auf Netzwerk-/Bluetooth-/Flugmodus-Panel: M.
5. Seite "Spiele": EAC, Scheduler, Hybrid-GPU, Gamepad: M–L.
6. Suche tiefer: Treffer mit Tab/Karten-Anker (heute nur Seite; Tab-Index von Wartung & Kernel ist bei Settings.qml `setSection` schon vorhanden): M.
7. Verwaiste `nav.*`-Keys löschen oder Info-Seite in "Info & Datenschutz" umbenennen: S.
