#!/bin/bash
# Fill a freshly installed WinDoesNot test VM (user maxt) with data shaped like a real developer/gamer home, for the
# finder -> package -> installer move test. Runs as root in the guest. Synthetic data only, nothing personal.
set -euo pipefail
U=maxt; H=/home/$U
as() { runuser -u "$U" -- "$@"; }
mkdir -p "$H"/{Schreibtisch,Dokumente,Bilder,Downloads,Musik,Videos}
echo "Notiz vom Schreibtisch" > "$H/Schreibtisch/notiz.txt"
head -c 50M /dev/urandom > "$H/Dokumente/gross.bin"
printf 'Hallo\n' > "$H/Dokumente/Brief mit Leerzeichen ä.txt"
ln -sf "Brief mit Leerzeichen ä.txt" "$H/Dokumente/link-zum-brief"
head -c 5M /dev/urandom > "$H/Bilder/foto.jpg"
mkdir -p "$H/Backups/alt"; head -c 20M /dev/urandom > "$H/Backups/alt/sicherung.tar"
# Firefox and Thunderbird profiles (profiles.ini as the programs write it)
mkdir -p "$H/.mozilla/firefox/abcd.default-release"
printf '[Profile0]\nName=default-release\nIsRelative=1\nPath=abcd.default-release\nDefault=1\n\n[General]\nStartWithLastProfile=1\n' > "$H/.mozilla/firefox/profiles.ini"
head -c 2M /dev/urandom > "$H/.mozilla/firefox/abcd.default-release/places.sqlite"
echo '{"logins":[]}' > "$H/.mozilla/firefox/abcd.default-release/logins.json"
mkdir -p "$H/.thunderbird/efgh.default-esr"
printf '[Profile0]\nName=default-esr\nIsRelative=1\nPath=efgh.default-esr\nDefault=1\n' > "$H/.thunderbird/profiles.ini"
printf 'user_pref("mail.identity.id1.useremail", "test@example.org");\n' > "$H/.thunderbird/efgh.default-esr/prefs.js"
# FileZilla, SSH, git, runtimes
mkdir -p "$H/.config/filezilla"
printf '<?xml version="1.0"?>\n<FileZilla3><Servers><Server><Host>ftp.example.org</Host><Name>Testserver</Name></Server></Servers></FileZilla3>\n' > "$H/.config/filezilla/sitemanager.xml"
mkdir -p "$H/.ssh"; as ssh-keygen -q -t ed25519 -N '' -C test@vm -f "$H/.ssh/id_ed25519" 2>/dev/null || true
chmod 700 "$H/.ssh"
printf '[user]\n\tname = Max Test\n' > "$H/.gitconfig"
mkdir -p "$H/.local/bin"; printf '#!/bin/sh\necho mein-skript\n' > "$H/.local/bin/mein-skript"; chmod +x "$H/.local/bin/mein-skript"
mkdir -p "$H/.local/share/uv/python/cpython-3.11.9-linux-x86_64-gnu/bin"
# A git project with a sub-repo and an ignored VM folder holding a 1.1 GiB disk image
P="$H/Projekte/demo"; mkdir -p "$P/src" "$P/vm/win-test" "$P/node_modules/x"
echo 'print(1)' > "$P/src/main.py"; printf 'vm/\nnode_modules/\n' > "$P/.gitignore"
as git -C "$P" init -q 2>/dev/null || git -C "$P" init -q
fallocate -l 1100M "$P/vm/win-test/disk.qcow2"
mkdir -p "$P/sub" && git -C "$P/sub" init -q && echo sub > "$P/sub/README"
# Wine prefix (games), an unreadable file, a socket
mkdir -p "$H/.wine/drive_c/Spiele/Spiel"; head -c 10M /dev/urandom > "$H/.wine/drive_c/Spiele/Spiel/data.pak"
echo geheim > "$H/Dokumente/unlesbar.txt"
chown -R "$U:$U" "$H"
chown root:root "$H/Dokumente/unlesbar.txt"; chmod 600 "$H/Dokumente/unlesbar.txt"
# Wi-Fi connection (system), a Flatpak-like app dir, a Docker-like volume
cat > /etc/NetworkManager/system-connections/Test-WLAN.nmconnection <<'EOF'
[connection]
id=Test-WLAN
type=wifi
[wifi]
ssid=Test-WLAN
[wifi-security]
key-mgmt=wpa-psk
psk=nur-ein-test-123
EOF
chmod 600 /etc/NetworkManager/system-connections/Test-WLAN.nmconnection
mkdir -p /var/lib/flatpak/app/org.example.Demo
echo "populated $(date +%T)"
