WinDoesNot Umzug für Linux / WinDoesNot Move for Linux
=======================================================

DEUTSCH

Die App sucht auf deinem jetzigen Linux, was mit zu WinDoesNot soll: persönliche Ordner, Firefox- und
Thunderbird-Profile, Passwörter und Schlüssel, WLANs, FTP-Server, Projekte, VMs, Spiele und Einstellungen.
Du siehst alles mit Namen, wählst aus und speicherst es als Umzugspaket auf einer NAS, einer externen
Platte oder in einem Ordner. Der WinDoesNot-Installer findet das Paket und spielt es zurück.

  Starten:          ./windoesnot-umzug
  Ins App-Menü:     ./windoesnot-umzug --install
  Wieder entfernen: ./windoesnot-umzug --uninstall

Die App liest dein System nur. Fehlen Pakete (Python mit GTK 4 und libadwaita, rsync), zeigt sie den
Befehl und installiert sie erst nach deiner Bestätigung. Für Dateien, die nur der Administrator lesen
darf (WLAN-Passwörter, Docker, VMs), fragt sie beim Speichern einmal nach deinem Passwort.
Läuft auf Ubuntu 24.04, Linux Mint 22, Fedora 40, Debian 13, Arch und neuer. Ältere Systeme: im
WinDoesNot-Installer „Daten übernehmen“ wählen, er findet dein altes System direkt.

ENGLISH

The app looks through your current Linux for what should come along to WinDoesNot: personal folders,
Firefox and Thunderbird profiles, passwords and keys, Wi-Fi networks, FTP servers, projects, VMs, games
and settings. You see everything by name, choose, and save it as a transfer package on a NAS, an external
disk or in a folder. The WinDoesNot installer finds the package and restores it.

  Start:            ./windoesnot-umzug
  Add to app menu:  ./windoesnot-umzug --install
  Remove again:     ./windoesnot-umzug --uninstall

The app only reads your system. If packages are missing (Python with GTK 4 and libadwaita, rsync), it
shows the command and installs them only after you confirm. For files only the administrator may read
(Wi-Fi passwords, Docker, VMs) it asks for your password once when saving.
Runs on Ubuntu 24.04, Linux Mint 22, Fedora 40, Debian 13, Arch and newer. Older systems: choose
"Take over data" in the WinDoesNot installer; it finds your old system directly.

https://windoesnot.me
