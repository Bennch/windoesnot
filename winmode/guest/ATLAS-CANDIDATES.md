# Mögliche AtlasOS-Ergänzungen für den Windows-Gast

Quelle: [Atlas-OS/Atlas](https://github.com/Atlas-OS/Atlas), Commit
`a78dd0710cb927043967a0de9ed81b508bb177d7`, GPLv3. Diese Liste enthält
nur Verhaltensideen aus `docs/catalog/tweaks.md`; keine Atlas-Datei wurde
übernommen, und keiner der Punkte ist in `setup.ps1` oder `tune.ps1` eingebaut.
Jeder Kandidat braucht vor einer Übernahme einen eigenen Rückweg und einen Test
im Windows-Gast.

| Kandidat aus Atlas | Möglicher Nutzen | Rückweg / Prüfung |
|---|---|---|
| `disable-background-apps` | Store-Apps weniger im Hintergrund laufen lassen. | Schalter zum Wiederzulassen; Benachrichtigungen von Mail, Kalender und Phone Link prüfen. |
| `respect-power-modes-search` | Suchindexierung folgt dem Energiemodus. | Vorwert der Richtlinie sichern und wiederherstellen; Suche unter Akku prüfen. |
| `disable-tailored-experiences` | Personalisierte Tipps aus Diagnosedaten abwählen. | Windows-Datenschutzoption wieder einschalten; Editionen prüfen. |
| `advertising/disable-advertising-info` | Personalisierte Anzeigen-ID abwählen. | Vorwert wiederherstellen; App-Verhalten prüfen. |
| `disable-settings-tips` | Online-Tipps in Einstellungen abwählen. | Richtlinie entfernen bzw. Vorwert wiederherstellen. |
| `cloud/disable-suggest-ways-to-finish-setup` | Wiederkehrende Einrichtungsvorschläge reduzieren. | Vorwert wiederherstellen; Neustart/Update prüfen. |
| `visual-effects` | Animationen abschalten, während Schriften und Vorschaubilder bleiben. | Aktuelle Leistungsoptionen sichern und vollständig wiederherstellen; RemoteApp-Fenster prüfen. |

Ausgeschlossen: Änderungen an Defender, Windows Update oder Aktivierung,
Entfernen von Systemkomponenten, Abschalten von Fehlerberichten sowie irreversible
Medien- oder Paketänderungen. Die Atlas-Bezeichnungen sind Referenzen, keine
Empfehlung zur ungeprüften Übernahme der konkreten Registry-Werte.
