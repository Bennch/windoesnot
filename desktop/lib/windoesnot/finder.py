#!/usr/bin/env python3
"""Finder: looks through a Linux system (or a mounted old one) for everything worth taking along.

It only reads. The result is a manifest (schema 2, kind "finder") with findings grouped and sorted by importance.
The user confirms or removes findings; `copy` then takes exactly the confirmed ones to the new home.

Findings know what they are: personal files, accounts (browser/mail profiles, passwords, keys), settings, programs and
data of programs, and things that can simply be rebuilt (caches, node_modules, downloaded models). Rebuildable things
are listed so their size is visible, but they are not ticked.
"""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import time

SCHEMA = 2

GROUPS = (
    ('personal', 'Persönliche Dateien', 'Personal files'),
    ('accounts', 'Browser, Mail und Konten', 'Browsers, mail and accounts'),
    ('secrets', 'Passwörter und Schlüssel', 'Passwords and keys'),
    ('chat', 'Chats und Kommunikation', 'Chats and communication'),
    ('dev', 'Entwicklung', 'Development'),
    ('vm', 'Virtuelle Maschinen und Container', 'Virtual machines and containers'),
    ('games', 'Spiele', 'Games'),
    ('settings', 'Einstellungen und Programme', 'Settings and programs'),
    ('rebuildable', 'Lässt sich neu laden oder bauen', 'Can be downloaded or rebuilt'),
)

# (id, group, title de, title en, detail de, detail en, importance, secrets, selected, [home-relative paths])
# Paths are relative to the home folder; "!/abs" means absolute inside the old system.
CATALOG = (
    # Browsers: the profile holds bookmarks, extensions, sessions and (Firefox family) saved logins.
    ('firefox', 'accounts', 'Firefox', 'Firefox', 'Profil mit Lesezeichen, Erweiterungen, gespeicherten Logins und Sitzungen.', 'Profile with bookmarks, extensions, saved logins and sessions.', 90, True, True,
     ['.mozilla/firefox', '.var/app/org.mozilla.firefox/.mozilla/firefox']),
    ('librewolf', 'accounts', 'LibreWolf', 'LibreWolf', 'Profil mit Lesezeichen und Logins.', 'Profile with bookmarks and logins.', 85, True, True, ['.librewolf', '.var/app/io.gitlab.librewolf-community/.librewolf']),
    ('floorp', 'accounts', 'Floorp', 'Floorp', 'Profil mit Lesezeichen und Logins.', 'Profile with bookmarks and logins.', 85, True, True, ['.floorp']),
    ('zen', 'accounts', 'Zen Browser', 'Zen Browser', 'Profil mit Lesezeichen und Logins.', 'Profile with bookmarks and logins.', 85, True, True, ['.zen']),
    ('chromium', 'accounts', 'Chromium', 'Chromium', 'Profil. Gespeicherte Passwörter sind mit dem Schlüsselbund verschlüsselt und kommen nur mit ihm (oder per Browser-Sync) mit.', 'Profile. Saved passwords are encrypted with the keyring and only come along with it (or via browser sync).', 80, True, True, ['.config/chromium']),
    ('chrome', 'accounts', 'Google Chrome', 'Google Chrome', 'Profil. Gespeicherte Passwörter sind mit dem Schlüsselbund verschlüsselt; am besten per Chrome-Sync mitnehmen.', 'Profile. Saved passwords are encrypted with the keyring; best taken along via Chrome sync.', 80, True, True, ['.config/google-chrome']),
    ('brave', 'accounts', 'Brave', 'Brave', 'Profil. Gespeicherte Passwörter sind mit dem Schlüsselbund verschlüsselt; Brave-Sync verwenden.', 'Profile. Saved passwords are encrypted with the keyring; use Brave sync.', 80, True, True, ['.config/BraveSoftware']),
    ('vivaldi', 'accounts', 'Vivaldi', 'Vivaldi', 'Profil, Passwörter mit Schlüsselbund verschlüsselt.', 'Profile, passwords encrypted with the keyring.', 78, True, True, ['.config/vivaldi']),
    ('edge', 'accounts', 'Microsoft Edge', 'Microsoft Edge', 'Profil, Passwörter mit Schlüsselbund verschlüsselt.', 'Profile, passwords encrypted with the keyring.', 75, True, True, ['.config/microsoft-edge']),
    ('opera', 'accounts', 'Opera', 'Opera', 'Profil, Passwörter mit Schlüsselbund verschlüsselt.', 'Profile, passwords encrypted with the keyring.', 70, True, True, ['.config/opera']),
    # Mail and calendar
    ('thunderbird', 'accounts', 'Thunderbird', 'Thunderbird', 'Konten, Mails, Adressbuch, Kalender und Filter; eingeloggt wie bisher.', 'Accounts, mail, address book, calendars and filters; stays logged in.', 95, True, True,
     ['.thunderbird', '.var/app/org.mozilla.Thunderbird/.thunderbird', '.var/app/org.mozilla.thunderbird_esr/.thunderbird']),
    ('evolution', 'accounts', 'Evolution', 'Evolution', 'Konten, Mails und Kalender.', 'Accounts, mail and calendars.', 85, True, True, ['.local/share/evolution', '.config/evolution']),
    ('kmail', 'accounts', 'KMail / Akonadi', 'KMail / Akonadi', 'Konten, Mails und Adressbuch.', 'Accounts, mail and address book.', 80, True, True, ['.local/share/kmail2', '.local/share/akonadi', '.config/akonadi']),
    ('geary', 'accounts', 'Geary', 'Geary', 'Konten und Mails.', 'Accounts and mail.', 70, True, True, ['.local/share/geary', '.config/geary']),
    # FTP and remote desktop: saved servers and logins that otherwise have to be exported by hand.
    ('ftp', 'accounts', 'FTP-Programme (FileZilla, gFTP, lftp)', 'FTP programs (FileZilla, gFTP, lftp)', 'Gespeicherte Server, Zugangsdaten und Lesezeichen; kein manueller Export nötig.', 'Saved servers, logins and bookmarks; no manual export needed.', 82, True, True,
     ['.config/filezilla', '.filezilla', '.var/app/org.filezillaproject.Filezilla/config/filezilla', '.gftp', '.config/gftp', '.config/lftp', '.local/share/lftp']),
    ('remote-desktop', 'accounts', 'Fernzugriff (Remmina)', 'Remote access (Remmina)', 'Gespeicherte Verbindungen zu anderen Rechnern (RDP, VNC, SSH).', 'Saved connections to other computers (RDP, VNC, SSH).', 78, True, True,
     ['.local/share/remmina', '.config/remmina', '.var/app/org.remmina.Remmina']),
    # Passwords and keys
    ('ssh', 'secrets', 'SSH-Schlüssel', 'SSH keys', 'Private Schlüssel und bekannte Server (~/.ssh).', 'Private keys and known servers (~/.ssh).', 98, True, True, ['.ssh']),
    ('gnupg', 'secrets', 'GPG-Schlüssel', 'GPG keys', 'Signier- und Verschlüsselungsschlüssel (~/.gnupg).', 'Signing and encryption keys (~/.gnupg).', 98, True, True, ['.gnupg']),
    ('pass', 'secrets', 'pass-Passwortspeicher', 'pass password store', 'Mit GPG verschlüsselte Passwörter (~/.password-store).', 'GPG-encrypted passwords (~/.password-store).', 95, True, True, ['.password-store']),
    ('keyring', 'secrets', 'Schlüsselbund (GNOME)', 'Keyring (GNOME)', 'Gespeicherte WLAN-, Mail- und Browser-Passwörter. Wird mit dem Anmeldepasswort entsperrt.', 'Saved Wi-Fi, mail and browser passwords. Unlocked by the login password.', 92, True, True, ['.local/share/keyrings']),
    ('kwallet', 'secrets', 'KDE-Wallet', 'KDE Wallet', 'Gespeicherte Passwörter der KDE-Programme.', 'Saved passwords of KDE programs.', 90, True, True, ['.local/share/kwalletd']),
    ('bitwarden', 'secrets', 'Bitwarden (Desktop)', 'Bitwarden (desktop)', 'Lokale Einstellungen; die Passwörter liegen in der Bitwarden-Cloud.', 'Local settings; the passwords live in the Bitwarden cloud.', 60, True, True, ['.config/Bitwarden']),
    ('rbw', 'secrets', 'rbw (Bitwarden-CLI)', 'rbw (Bitwarden CLI)', 'Anmeldedaten für die Bitwarden-Kommandozeile.', 'Login data for the Bitwarden command line.', 55, True, True, ['.config/rbw']),
    ('cloud-cli', 'secrets', 'Cloud-Zugänge (aws, gcloud, kube, rclone)', 'Cloud access (aws, gcloud, kube, rclone)', 'Zugangsdaten und Konfigurationen der Cloud-Werkzeuge.', 'Credentials and configuration of the cloud tools.', 75, True, True, ['.aws', '.config/gcloud', '.kube', '.config/rclone', '.azure']),
    ('vpn', 'secrets', 'VPN-Konfigurationen', 'VPN configurations', 'WireGuard-, OpenVPN- und Tailscale-Daten im Home.', 'WireGuard, OpenVPN and Tailscale data in the home folder.', 70, True, True, ['.config/openvpn', '.config/wireguard', '.config/Mullvad VPN']),
    # Chat
    ('discord', 'chat', 'Discord', 'Discord', 'Anmeldung und Einstellungen (Nachrichten liegen im Konto).', 'Login and settings (messages live in the account).', 55, True, True, ['.config/discord', '.config/vesktop', '.var/app/com.discordapp.Discord']),
    ('signal', 'chat', 'Signal', 'Signal', 'Daten und Chats. Ohne diese Dateien musst du das Gerät neu koppeln.', 'Data and chats. Without these files the device has to be linked again.', 85, True, True, ['.config/Signal', '.var/app/org.signal.Signal']),
    ('telegram', 'chat', 'Telegram', 'Telegram', 'Anmeldung und lokale Daten.', 'Login and local data.', 55, True, True, ['.local/share/TelegramDesktop', '.var/app/org.telegram.desktop']),
    ('element', 'chat', 'Element (Matrix)', 'Element (Matrix)', 'Anmeldung und Schlüssel für verschlüsselte Räume.', 'Login and keys for encrypted rooms.', 75, True, True, ['.config/Element', '.var/app/im.riot.Riot']),
    ('slack', 'chat', 'Slack', 'Slack', 'Anmeldung.', 'Login.', 40, True, True, ['.config/Slack']),
    ('zoom', 'chat', 'Zoom', 'Zoom', 'Einstellungen und Anmeldung.', 'Settings and login.', 35, True, True, ['.zoom', '.config/zoomus.conf']),
    # Development
    ('git', 'dev', 'Git-Einstellungen', 'Git settings', 'Name, E-Mail, Aliase und Zugangsdaten (~/.gitconfig, ~/.config/git).', 'Name, email, aliases and credentials (~/.gitconfig, ~/.config/git).', 88, True, True, ['.gitconfig', '.config/git', '.git-credentials', '.config/gh']),
    ('vscode', 'dev', 'VS Code', 'VS Code', 'Einstellungen, Tastenkürzel und Erweiterungsliste (ohne Cache).', 'Settings, shortcuts and extension list (without cache).', 70, False, True, ['.config/Code/User', '.vscode/extensions']),
    ('cursor', 'dev', 'Cursor', 'Cursor', 'Einstellungen und Erweiterungen.', 'Settings and extensions.', 65, False, True, ['.config/Cursor/User', '.cursor']),
    ('jetbrains', 'dev', 'JetBrains-IDEs', 'JetBrains IDEs', 'Einstellungen und Lizenzen der IDEs.', 'Settings and licences of the IDEs.', 65, False, True, ['.config/JetBrains']),
    ('neovim', 'dev', 'Neovim', 'Neovim', 'Konfiguration und Plugins.', 'Configuration and plugins.', 60, False, True, ['.config/nvim', '.local/share/nvim']),
    ('local-programs', 'settings', 'Eigene Programme und Skripte', 'Own programs and scripts', 'Was du selbst in ~/.local/bin und ~/.local/lib abgelegt hast (Skripte, AppImages, pip-Pakete).', 'What you put into ~/.local/bin and ~/.local/lib yourself (scripts, AppImages, pip packages).', 72, False, True, ['.local/bin', '.local/lib', '.local/opt']),
    ('shell', 'settings', 'Shell-Einstellungen', 'Shell settings', 'bash, zsh, fish: Aliase, Verlauf und Prompt.', 'bash, zsh, fish: aliases, history and prompt.', 70, False, True, ['.bashrc', '.bash_profile', '.profile', '.bash_history', '.zshrc', '.zsh_history', '.zprofile', '.config/fish', '.config/starship.toml']),
    # Runtimes installed per user (version managers): handy to keep, but everything can be installed again.
    ('runtimes', 'dev', 'Laufzeitumgebungen (Python, Node, Rust, Go ...)', 'Runtimes (Python, Node, Rust, Go ...)', 'Selbst installierte Versionen und globale Pakete aus nvm, pyenv, rustup, uv, Bun, conda & Co. Lassen sich neu installieren; mitnehmen spart Zeit.', 'Versions and global packages you installed with nvm, pyenv, rustup, uv, Bun, conda and others. They can be installed again; taking them saves time.', 45, False, True,
     ['.nvm', '.local/share/fnm', '.volta', '.pyenv', '.local/share/uv', '.local/share/pipx', '.rustup', '.cargo/bin', '.asdf', '.local/share/mise', '.sdkman', '.deno', '.bun', '.rbenv', '.jdks', '.local/share/pnpm', 'go/bin', 'miniconda3', 'anaconda3', 'miniforge3', '.conda']),
    ('ollama', 'rebuildable', 'Ollama-Modelle', 'Ollama models', 'Heruntergeladene KI-Modelle; lassen sich neu laden.', 'Downloaded AI models; can be downloaded again.', 10, False, False, ['.ollama']),
    ('lmstudio', 'rebuildable', 'LM-Studio-Modelle', 'LM Studio models', 'Heruntergeladene KI-Modelle; lassen sich neu laden.', 'Downloaded AI models; can be downloaded again.', 10, False, False, ['.lmstudio', '.cache/lm-studio']),
    # Virtual machines
    ('vmware', 'vm', 'VMware-Maschinen', 'VMware machines', 'Deine virtuellen Maschinen (~/vmware).', 'Your virtual machines (~/vmware).', 80, False, True, ['vmware', '.vmware']),
    ('virtualbox', 'vm', 'VirtualBox-Maschinen', 'VirtualBox machines', 'Deine virtuellen Maschinen.', 'Your virtual machines.', 80, False, True, ['VirtualBox VMs', '.config/VirtualBox']),
    ('boxes', 'vm', 'GNOME Boxes', 'GNOME Boxes', 'Deine virtuellen Maschinen.', 'Your virtual machines.', 75, False, True, ['.local/share/gnome-boxes']),
    ('docker-user', 'vm', 'Docker (Benutzer)', 'Docker (user)', 'Einstellungen und Rootless-Daten von Docker im Home.', 'Docker settings and rootless data in the home folder.', 50, False, True, ['.docker', '.local/share/docker']),
    ('podman-user', 'vm', 'Podman (Benutzer)', 'Podman (user)', 'Container und Images von Podman im Home.', 'Podman containers and images in the home folder.', 50, False, True, ['.local/share/containers']),
    # Games
    ('steam-saves', 'games', 'Steam: Spielstände und Einstellungen', 'Steam: saves and settings', 'Anmeldung, Cloud-unabhängige Spielstände und Steam-Einstellungen (ohne die Spiele selbst).', 'Login, saves not in the cloud and Steam settings (without the games themselves).', 70, True, True,
     ['.local/share/Steam/userdata', '.local/share/Steam/config', '.steam/registry.vdf']),
    ('steam-games', 'games', 'Steam: installierte Spiele', 'Steam: installed games', 'Die Spiele selbst, mit Mods und Einstellungen im Spielordner. Spart das erneute Herunterladen; Steam kann sie aber auch neu laden.', 'The games themselves, with mods and settings in the game folder. Saves downloading them again; Steam can also download them anew.', 20, False, False,
     ['.local/share/Steam/steamapps', '.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps']),
    ('steam-flatpak', 'games', 'Steam (Flatpak): Spielstände und Einstellungen', 'Steam (Flatpak): saves and settings', 'Anmeldung, Spielstände und Einstellungen der Flatpak-Version von Steam.', 'Login, saves and settings of the Flatpak version of Steam.', 68, True, True,
     ['.var/app/com.valvesoftware.Steam/.local/share/Steam/userdata', '.var/app/com.valvesoftware.Steam/.local/share/Steam/config']),
    ('heroic-games', 'games', 'Heroic: installierte Spiele', 'Heroic: installed games', 'Spiele aus Epic, GOG und Amazon, die Heroic installiert hat. Lassen sich neu laden.', 'Games from Epic, GOG and Amazon installed by Heroic. Can be downloaded again.', 20, False, False, ['Games/Heroic']),
    ('bottles', 'games', 'Bottles', 'Bottles', 'Windows-Programme und Spiele in Bottles, mit ihren Daten.', 'Windows programs and games in Bottles, with their data.', 60, False, True, ['.local/share/bottles', '.var/app/com.usebottles.bottles/data/bottles']),
    ('lutris', 'games', 'Lutris', 'Lutris', 'Bibliothek und Einstellungen.', 'Library and settings.', 50, False, True, ['.config/lutris', '.local/share/lutris']),
    ('heroic', 'games', 'Heroic Games Launcher', 'Heroic Games Launcher', 'Anmeldung und Einstellungen (Epic, GOG).', 'Login and settings (Epic, GOG).', 50, True, True, ['.config/heroic', '.var/app/com.heroicgameslauncher.hgl/config/heroic']),
    ('wine', 'games', 'Wine-Präfixe', 'Wine prefixes', 'Windows-Programme und ihre Daten unter Wine.', 'Windows programs and their data under Wine.', 60, False, True, ['.wine', 'Games', '.local/share/wineprefixes']),
    ('minecraft', 'games', 'Minecraft', 'Minecraft', 'Welten und Einstellungen.', 'Worlds and settings.', 65, False, True, ['.minecraft', '.local/share/PrismLauncher', '.local/share/multimc']),
    # Rebuildable
    ('cache', 'rebuildable', 'Zwischenspeicher (.cache)', 'Caches (.cache)', 'Wird von den Programmen neu aufgebaut.', 'Rebuilt by the programs.', 5, False, False, ['.cache']),
    ('trash', 'rebuildable', 'Papierkorb', 'Trash', 'Gelöschte Dateien des alten Systems.', 'Deleted files of the old system.', 3, False, False, ['.local/share/Trash']),
    ('pkg-caches', 'rebuildable', 'Paket-Caches (npm, cargo, pip, go)', 'Package caches (npm, cargo, pip, go)', 'Heruntergeladene Pakete der Entwicklerwerkzeuge.', 'Downloaded packages of developer tools.', 5, False, False, ['.npm', '.cargo/registry', '.cargo/git', '.gradle/caches', '.m2/repository', 'go/pkg']),
)

# Where programs keep user-visible data that is not in the catalogue: the "everything else" findings.
SWEEP_DIRS = (('.config', 'Einstellungen weiterer Programme', 'Settings of other programs', 'Alles in ~/.config, was oben nicht einzeln steht.', 'Everything in ~/.config that is not listed separately above.', 60),
              ('.local/share', 'Daten weiterer Programme', 'Data of other programs', 'Alles in ~/.local/share, was oben nicht einzeln steht.', 'Everything in ~/.local/share that is not listed separately above.', 55),
              ('.var/app', 'Flatpak-Apps (Daten)', 'Flatpak apps (data)', 'Einstellungen und Daten der Flatpak-Programme.', 'Settings and data of Flatpak programs.', 55))

# Never worth taking: machine-bound or regenerated.
NEVER = ('.config/pulse', '.config/pipewire', '.local/share/recently-used.xbel', '.config/dconf/user.lock', '.ICEauthority', '.Xauthority',
         '.local/state', '.dbus', '.config/session', '.xsession-errors', '.local/share/gvfs-metadata', '.config/Code/Cache', '.config/Code/CachedData',
         '.config/Code/logs', '.config/discord/Cache')
# Foreign desktops: their settings do not apply to Hyprland, but nothing is lost by keeping them.
FOREIGN_DESKTOP = ('.config/kde', '.config/plasma', '.config/kwin', '.config/dolphin', '.local/share/plasma', '.config/gnome', '.config/dconf')

REBUILDABLE_DIRS = ('node_modules', 'target', '.venv', 'venv', '__pycache__', '.gradle', '.next', '.nuxt', 'dist-newstyle', '.tox', '.mypy_cache', '.pytest_cache', '.terraform')
PROJECT_DEPTH = 4
IGNORED_BIG = 1 << 30
PERSONAL_NAMES = {'Documents': ('Dokumente', 'Documents'), 'Dokumente': ('Dokumente', 'Documents'), 'Pictures': ('Bilder', 'Pictures'), 'Bilder': ('Bilder', 'Pictures'),
                  'Music': ('Musik', 'Music'), 'Musik': ('Musik', 'Music'), 'Videos': ('Videos', 'Videos'), 'Desktop': ('Schreibtisch', 'Desktop'), 'Schreibtisch': ('Schreibtisch', 'Desktop'),
                  'Downloads': ('Downloads', 'Downloads'), 'Templates': ('Vorlagen', 'Templates'), 'Vorlagen': ('Vorlagen', 'Templates'), 'Public': ('Öffentlich', 'Public'), 'Öffentlich': ('Öffentlich', 'Public')}


def disk_size(info):
    """Size to plan with: the file size, except for big mostly-empty (sparse) files such as VM disks, where the used part counts."""
    allocated = getattr(info, 'st_blocks', 0) * 512
    if info.st_size > (1 << 30) and allocated < info.st_size // 8:
        return allocated
    return info.st_size


def measure(path, skip=()):
    """Logical size of a path. Does not follow symlinks, never raises, skips the given absolute prefixes."""
    skip = tuple(skip)
    total = files = 0
    flags = set()
    stack = [str(path)]
    while stack:
        current = stack.pop()
        if skip and current in skip:
            continue
        try:
            info = os.lstat(current)
        except OSError:
            flags.add('unreadable')
            continue
        if stat.S_ISREG(info.st_mode):
            total += disk_size(info)
            files += 1
        elif stat.S_ISDIR(info.st_mode):
            try:
                with os.scandir(current) as entries:
                    stack.extend(entry.path for entry in entries)
            except OSError:
                flags.add('unreadable')
        elif not stat.S_ISLNK(info.st_mode):
            flags.add('special')
    return total, files, sorted(flags)


def under(path, others):
    path = str(path)
    return any(path == o or path.startswith(o.rstrip('/') + '/') for o in others)


VM_IMAGE_SUFFIXES = ('.qcow2', '.vmdk', '.vdi', '.vhd', '.vhdx', '.img', '.raw')


def vm_children(path):
    try:
        return sorted(e.path for e in os.scandir(path) if not e.is_symlink())
    except OSError:
        return []


def vm_machines(path):
    """Subfolders of an ignored folder that hold VM disk images (>= 1 GiB in total): (folder, bytes, files) per machine."""
    machines = []
    for child in vm_children(path):
        if not os.path.isdir(child):
            continue
        images = 0
        for base, dirs, files in os.walk(child, followlinks=False):
            if base.count(os.sep) - child.count(os.sep) >= 2:
                dirs[:] = []
            for name in files:
                if name.lower().endswith(VM_IMAGE_SUFFIXES) or name.lower().endswith('.vmx'):
                    try:
                        images += os.lstat(os.path.join(base, name)).st_blocks * 512
                    except OSError:
                        pass
        if images >= 1 << 30:
            size, files, _ = measure(child)
            machines.append((child, size, files))
    return machines


def find_projects(home, claimed):
    """Folders with a .git folder (up to a few levels down) are projects; their rebuildable subfolders are collected."""
    projects, rebuildable, ignored = [], [], []
    home = str(home)
    def walk(directory, depth):
        if depth > PROJECT_DEPTH or under(directory, claimed):
            return
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        names = {entry.name for entry in entries}
        if '.git' in names and directory != home:
            projects.append(directory)
            collect(directory)
            ignored_big(directory, entries)
            return
        for entry in entries:
            if entry.is_dir(follow_symlinks=False) and not entry.name.startswith('.') and entry.name not in REBUILDABLE_DIRS:
                walk(entry.path, depth + 1)
    def ignored_big(project, entries):
        """Big top-level folders that Git ignores are usually build output, but they can also be local data: shown, not ticked."""
        for entry in entries:
            if not entry.is_dir(follow_symlinks=False) or entry.name == '.git' or entry.name in REBUILDABLE_DIRS:
                continue
            try:
                ignored_by_git = subprocess.run(['git', '-c', 'safe.directory=*', '-C', project, 'check-ignore', '-q', '--', entry.name], capture_output=True, timeout=10).returncode == 0
            except (OSError, subprocess.SubprocessError):
                continue
            if not ignored_by_git:
                continue
            if os.path.isdir(os.path.join(entry.path, '.git')):
                # A repository of its own inside a project (sub-repo): a project, never "ignored build output".
                projects.append(entry.path)
                collect(entry.path)
            elif measure(entry.path)[0] >= IGNORED_BIG:
                ignored.append(entry.path)

    def collect(project):
        for base, dirs, _files in os.walk(project, followlinks=False):
            keep = []
            for name in dirs:
                full = os.path.join(base, name)
                if name in REBUILDABLE_DIRS:
                    rebuildable.append(full)
                elif name != '.git':
                    keep.append(name)
            dirs[:] = keep
    walk(home, 0)
    return projects, rebuildable, ignored


def user_dirs(home):
    result = {}
    try:
        for line in (home / '.config/user-dirs.dirs').read_text(errors='replace').splitlines():
            if line.startswith('XDG_') and '=' in line:
                key, value = line.split('=', 1)
                value = value.strip().strip('"').replace('$HOME', str(home))
                result[key] = Path(value)
    except OSError:
        pass
    return result


def finding(ident, group, title, detail, paths, size, files, importance, secrets=False, selected=True, warnings=(), note=None):
    item = {'id': ident, 'group': group, 'title': {'de': title[0], 'en': title[1]}, 'detail': {'de': detail[0], 'en': detail[1]},
            'paths': paths, 'bytes': size, 'files': files, 'importance': importance, 'secrets': secrets, 'selected': selected,
            'warnings': list(warnings)}
    if note:
        item['note'] = note
    return item


def scan_home(root, home, user, progress=None):
    """Findings for one home folder. `root` is the (mounted) old system, `home` the absolute path inside it."""
    root = Path(root)
    base = (root / str(home).lstrip('/')).resolve()
    findings, claimed = [], []
    def report(text):
        if progress:
            progress(text)
    # Projects first: their rebuildable subfolders are carved out of whatever contains them.
    report('projects')
    skip_everywhere = [str(base / p) for p in NEVER]
    projects, rebuildable, ignored = find_projects(base, [str(base / p) for entry in CATALOG for p in entry[9]])
    for entry in CATALOG:
        ident, group, de, en, dde, den, importance, secrets, selected, paths = entry
        report(ident)
        present = []
        for rel in paths:
            full = base / rel
            if full.exists() and not full.is_symlink() or full.is_symlink():
                present.append(rel)
        if not present:
            continue
        total = files = 0
        flags = set()
        for rel in present:
            size, count, f = measure(base / rel, skip=skip_everywhere + rebuildable + ignored)
            total, files = total + size, files + count
            flags.update(f)
            claimed.append(str(base / rel))
        findings.append(finding(ident, group, (de, en), (dde, den), present, total, files, importance, secrets, selected, flags))
    if rebuildable:
        size = sum(measure(p)[0] for p in rebuildable)
        rel = [str(Path(p).relative_to(base)) for p in rebuildable]
        findings.append(finding('build-folders', 'rebuildable', ('Build- und Paketordner der Projekte (node_modules, target, .venv ...)', 'Build and package folders of projects (node_modules, target, .venv ...)'),
                                ('Entstehen beim Bauen neu.', 'Created again when building.'), rel, size, 0, 4, False, False))
    # VM folders inside ignored folders (e.g. a project's vm/ with one folder per machine): each machine on its own, not one big lump.
    lumps, ignored_all = [], list(ignored)
    for path in ignored:
        machines = vm_machines(path)
        if not machines:
            lumps.append(path); continue
        project = Path(path).parent.name
        for machine, size, files in machines:
            rel = str(Path(machine).relative_to(base))
            findings.append(finding('vm-dir:' + rel, 'vm', ('VM: %s (%s)' % (Path(machine).name, project), 'VM: %s (%s)' % (Path(machine).name, project)),
                                    ('Platten-Abbilder einer virtuellen Maschine in ' + rel + '. Nimm nur mit, was du noch brauchst.',
                                     'Disk images of a virtual machine in ' + rel + '. Only take what you still need.'),
                                    [rel], size, files, 11, False, False))
        rest = [c for c in vm_children(path) if c not in {m for m, _, _ in machines}]
        lumps.extend(rest)
    ignored = lumps
    if ignored:
        size = sum(measure(p)[0] for p in ignored)
        rel = [str(Path(p).relative_to(base)) for p in ignored]
        findings.append(finding('ignored-big', 'rebuildable', ('Große, von Git ignorierte Ordner in Projekten', 'Large folders ignored by Git in projects'),
                                ('Meist Build-Ausgaben, VM-Abbilder oder Zwischenstände. Prüfe die Liste, bevor du etwas mitnimmst.', 'Mostly build output, VM images or intermediate results. Check the list before taking anything.'), rel, size, 0, 12, False, False))
    # Personal folders: XDG folders first, then every other top-level folder of the home.
    dirs = user_dirs(base)
    xdg = {p for p in dirs.values() if p != base}
    try:
        top = sorted(os.scandir(base), key=lambda e: e.name)
    except OSError:
        top = []
    project_roots = {str(Path(p).relative_to(base)).split('/')[0] for p in projects}
    for entry in top:
        name = entry.name
        full = Path(entry.path)
        if name.startswith('.') or under(full, claimed) or entry.is_symlink():
            continue
        if not entry.is_dir(follow_symlinks=False):
            # Loose files in the home: collected below.
            continue
        report(name)
        size, files, flags = measure(full, skip=skip_everywhere + rebuildable + ignored_all)
        label = PERSONAL_NAMES.get(name)
        is_project_dir = name in project_roots
        if label:
            title, detail, importance = label, ('Deine Dateien in ' + name + '.', 'Your files in ' + name + '.'), 100 if name in ('Documents', 'Dokumente', 'Pictures', 'Bilder') else 90
        elif is_project_dir:
            title, detail, importance = (name, name), ('Ordner mit Git-Projekten (ohne Build-Ordner).', 'Folder with Git projects (without build folders).'), 85
        else:
            title, detail, importance = (name, name), ('Eigener Ordner im Home.', 'Own folder in the home folder.'), 75
        findings.append(finding('dir:' + name, 'dev' if is_project_dir and not label else 'personal', title, detail, [name], size, files, importance, False, True, flags))
        claimed.append(str(full))
    loose = []
    for entry in top:
        if (entry.is_file(follow_symlinks=False) or entry.is_symlink()) and not entry.name.startswith('.') and not under(entry.path, claimed):
            loose.append(entry.name)
    if loose:
        size = sum(os.lstat(base / n).st_size for n in loose)
        findings.append(finding('loose-files', 'personal', ('Einzelne Dateien im Home', 'Single files in the home folder'), ('Dateien, die direkt im Home liegen.', 'Files that lie directly in the home folder.'), loose, size, len(loose), 70))
    def unclaimed(path):
        """Paths below `path` that no catalogue entry owns; folders that contain a claimed path are opened up."""
        relative = str(Path(path).relative_to(base))
        if under(path, claimed) or under(path, skip_everywhere) or any(relative == n or relative.startswith(n + '/') for n in NEVER):
            return []
        if any(c.startswith(path.rstrip('/') + '/') for c in claimed):
            try:
                return [x for child in sorted(os.scandir(path), key=lambda e: e.name) for x in unclaimed(child.path)]
            except OSError:
                return []
        return [path]
    # Everything else in the program folders.
    for rel, de, en, dde, den, importance in SWEEP_DIRS:
        folder = base / rel
        if not folder.is_dir():
            continue
        report(rel)
        rest, size, files = [], 0, 0
        try:
            children = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            continue
        for child in children:
            for full in unclaimed(child.path):
                s, f, _flags = measure(full, skip=skip_everywhere)
                rest.append(str(Path(full).relative_to(base)))
                size, files = size + s, files + f
        if rest:
            note = 'foreign-desktop' if any(r.startswith(FOREIGN_DESKTOP) for r in rest) else None
            findings.append(finding('sweep:' + rel, 'settings', (de, en), (dde, den), rest, size, files, importance, True, True, (), note))
            claimed.append(str(folder))
    # Hidden files in the home itself (dotfiles not named above).
    dots = []
    for e in top:
        if e.name.startswith('.') and e.name not in ('.config', '.local', '.cache', '.var') and e.name not in NEVER and not e.name.endswith(('.lock', '-errors')):
            dots += [str(Path(x).relative_to(base)) for x in unclaimed(e.path)]
    if dots:
        size = files = 0
        for name in dots:
            s, f, _ = measure(base / name, skip=skip_everywhere)
            size, files = size + s, files + f
        findings.append(finding('dotfiles', 'settings', ('Weitere versteckte Dateien und Ordner', 'Other hidden files and folders'), ('Punktdateien im Home, die oben nicht einzeln stehen.', 'Dot files in the home folder that are not listed separately above.'), dots, size, files, 50, True, True))
    return findings


SYSTEM_TITLES = {
    'docker': ('Docker: Images, Container und Volumes', 'Docker images, containers and volumes'),
    'opt': ('Programme in /opt', 'Programs in /opt'),
    'usr-local': ('Programme in /usr/local', 'Programs in /usr/local'),
    'srv': ('Serverdaten in /srv', 'Server data in /srv'),
    'libvirt': ('Virtuelle Maschinen (libvirt)', 'Virtual machines (libvirt)'),
    'libvirt-config': ('VM-Definitionen (libvirt)', 'Virtual machine definitions (libvirt)'),
    'podman': ('Container (Podman)', 'Containers (Podman)'),
}


def docker_size(text):
    m = re.match(r'([0-9.]+)\s*([kMGT]?B)', text or '')
    if not m:
        return 0
    return int(float(m.group(1)) * {'B': 1, 'kB': 1e3, 'MB': 1e6, 'GB': 1e9, 'TB': 1e12}[m.group(2)])


def docker_split(root, result):
    """On the running system Docker can tell sizes without root: volumes (the data) become one finding each, images and
    build cache (downloadable again) stay one unticked finding. Only for the system the finder runs on."""
    docker = next((item for item in result if item['id'] == 'sys:docker'), None)
    if docker is None or str(root) != '/' or not shutil.which('docker'):
        return
    try:
        run = subprocess.run(['docker', 'system', 'df', '-v', '--format', '{{json .}}'], capture_output=True, text=True, timeout=60)
        data = json.loads(run.stdout) if run.returncode == 0 else None
        info = subprocess.run(['docker', 'info', '--format', '{{.DockerRootDir}}'], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        return
    if not data or info != docker['paths'][0]:
        return
    volumes = []
    for volume in data.get('Volumes') or []:
        name, mount = volume.get('Name', ''), volume.get('Mountpoint', '')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name) or mount != info + '/volumes/' + name + '/_data':
            continue
        volumes.append(name)
        result.append(finding('sys:docker-volume:' + name, 'vm', ('Docker-Volume: ' + name, 'Docker volume: ' + name),
                              ('Daten eines Containers (' + info + '/volumes/' + name + '). Kommt an dieselbe Stelle; Docker findet es nach der Installation wieder.',
                               'Data of a container (' + info + '/volumes/' + name + '). Goes to the same place; Docker finds it again after installing.'),
                              [info + '/volumes/' + name], docker_size(volume.get('Size')), 0, 69, False, True, ['needs_admin'], note='absolute'))
    rest = sum(docker_size(i.get('Size')) for i in data.get('Images') or []) + sum(docker_size(c.get('Size')) for c in data.get('Containers') or [])
    rest += sum(docker_size(c.get('Size')) for c in data.get('BuildCache') or [])
    docker.update(group='rebuildable', selected=False, bytes=rest,
                  title={'de': 'Docker-Images, Container und Build-Cache', 'en': 'Docker images, containers and build cache'},
                  detail={'de': 'Lässt sich mit docker pull und docker build neu laden. Die Volumes mit deinen Daten stehen einzeln bei den VMs und Containern.',
                          'en': 'Can be downloaded again with docker pull and docker build. The volumes with your data are listed one by one under VMs and containers.'})
    docker['exclude'] = [info.lstrip('/') + '/volumes/' + name for name in volumes]
    docker['contents'] = [_entry(i.get('Repository', '') + ':' + i.get('Tag', ''), '', docker_size(i.get('Size')), 'app')
                          for i in (data.get('Images') or [])[:CONTENT_LIMIT]]
    docker['contents_total'] = len(data.get('Images') or [])


def program_inventory(mirror, root):
    """What the old system has installed on purpose, in the installer's format (pacman explicit/foreign, Debian manual, Flatpak)."""
    try:
        explicit, foreign = mirror.arch_packages(root)
        deb = mirror.deb_packages(root)
    except (OSError, ValueError):
        return None
    flatpak = set()
    for apps in [root / 'var/lib/flatpak/app'] + [home / '.local/share/flatpak/app' for home in (root / 'home').glob('*')]:
        try:
            if apps.is_dir() and not apps.is_symlink():
                flatpak.update(p.name for p in apps.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            continue
    if not (explicit or deb or flatpak):
        return None
    return {'arch_explicit': sorted(explicit), 'arch_foreign': sorted(foreign) if foreign is not None else None,
            'deb_manual': sorted(deb), 'flatpak': sorted(flatpak)}


def scan_system(root, progress=None):
    """Things outside the home folders: Docker, VMs, /opt ... (reuses the Linux-move catalogue when available)."""
    root = Path(root)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import mirror
    except ImportError:
        return []
    result = []
    for item in mirror.scan_locations(root):
        group = 'vm' if item['kind'] in ('vm', 'container') else 'settings'
        importance = 70 if item['id'] == 'docker' else 65
        title = SYSTEM_TITLES.get(item['id'], (item['label'], item['label']))
        result.append(finding('sys:' + item['id'], group, title, ('Liegt außerhalb des Homes: ' + item['path'] + '.', 'Lives outside the home folder: ' + item['path'] + '.'),
                              [item['path']], item['bytes'], 0, importance, False, item['selected'], item.get('warnings', []), note='absolute'))
    docker_split(root, result)
    inventory = program_inventory(mirror, root)
    if inventory:
        names = inventory['arch_explicit'] + inventory['deb_manual'] + inventory['flatpak']
        foreign = set(inventory['arch_foreign'] or [])
        item = finding('sys:programs', 'settings', ('Programmliste (wird neu installiert)', 'Program list (reinstalled)'),
                       ('Explizit installierte Programme und Flatpak-Apps. Der Installer installiert sie nach dem ersten Start neu; '
                        'Pakete aus dem AUR und Treiber werden nur aufgelistet.',
                        'Explicitly installed programs and Flatpak apps. The installer reinstalls them after the first start; '
                        'AUR packages and drivers are only listed.'),
                       [], 0, 0, 66, False, True, [], note='inventory')
        item['inventory'] = inventory
        entries = [_entry(n, 'AUR' if n in foreign else ('Flatpak' if n in inventory['flatpak'] else ''), None, 'app') for n in names]
        item['contents'] = entries[:CONTENT_LIMIT]; item['contents_total'] = len(entries)
        result.append(item)
    # Wi-Fi passwords and system network/VPN connections: restored to the same place on the new system.
    connections = root / 'etc/NetworkManager/system-connections'
    if connections.is_dir():
        total, files, flags = measure(connections)
        result.append(finding('sys:wlan', 'accounts', ('WLAN-Passwörter und Netzwerke', 'Wi-Fi passwords and networks'),
                              ('Gespeicherte WLANs, Kabel- und VPN-Verbindungen des Systems; das neue System verbindet sich wie gewohnt.', 'Saved Wi-Fi, wired and VPN connections of the system; the new system connects as before.'),
                              ['/etc/NetworkManager/system-connections'], total, files, 88, True, True, ['needs_admin'] if 'unreadable' in flags else [], note='absolute'))
    # /etc for reference: never written over the new system's /etc, but kept in the home to look things up.
    if (root / 'etc').is_dir():
        result.append(dict(finding('sys:etc-reference', 'settings', ('Systemeinstellungen zum Nachschlagen (/etc)', 'System settings for reference (/etc)'),
                                   ('Kopie von /etc des alten Systems, ohne Passwortdateien und Server-Schlüssel. Wird nicht eingespielt, sondern in ~/Umzug-<Name>/etc-alt abgelegt (Drucker, Mounts, Dienste nachsehen).',
                                    'Copy of the old system\'s /etc, without password files and host keys. Not applied, but kept in ~/Umzug-<name>/etc-alt (look up printers, mounts, services).'),
                                   ['/etc'], measure(root / 'etc')[0], 0, 40, False, True, [], note='absolute'),
                           restore='archive', exclude=ETC_REFERENCE_EXCLUDE))
    return result


# --- What is inside a finding, by name -------------------------------------------------------------------------------
# The user should recognise their things before anything is copied: VM names, browser and mail profiles with their
# accounts, keys, projects and games. Only reads; every reader is best effort and never fails the scan.
CONTENT_LIMIT = 40


def _ini_profiles(folder):
    """Profiles of a Firefox-family profiles.ini: (name, path, default)."""
    result, current = [], {}
    try:
        lines = (folder / 'profiles.ini').read_text(errors='replace').splitlines()
    except OSError:
        return result
    for line in lines + ['[end]']:
        line = line.strip()
        if line.startswith('['):
            if current.get('path'):
                result.append(current)
            current = {} if line.lower().startswith('[profile') else {'skip': True}
        elif '=' in line and not current.get('skip'):
            key, value = line.split('=', 1)
            current[key.strip().lower()] = value.strip()
    profiles = []
    for p in result:
        path = folder / p['path'] if p.get('isrelative', '1') == '1' else Path(p['path'])
        profiles.append((p.get('name') or path.name, path, p.get('default') == '1'))
    return profiles


def _mail_accounts(profile):
    """E-mail addresses configured in a Thunderbird profile (prefs.js)."""
    try:
        text = (profile / 'prefs.js').read_text(errors='replace')
    except OSError:
        return []
    found = re.findall(r'user_pref\("mail\.identity\.[^".]+\.useremail",\s*"([^"]+)"\)', text)
    return sorted(set(found), key=found.index)


def _vmx_name(path):
    try:
        for line in path.read_text(errors='replace').splitlines():
            if line.lower().startswith('displayname'):
                return line.split('=', 1)[1].strip().strip('"')
    except OSError:
        pass
    return path.stem


def L(de, en):
    """Detail texts of contents follow the desktop language (the GUI's tr() is not available in the library)."""
    lang = os.environ.get('WINDOESNOT_LANG') or os.environ.get('LANG', '')
    return de if lang.lower().startswith('de') else en


def _entry(name, detail='', size=None, kind=''):
    item = {'name': name, 'detail': detail, 'kind': kind}
    if size is not None:
        item['bytes'] = size
    return item


def contents(base, root, item):
    """Named entries of a finding. `base` is the old home, `root` the old system."""
    ident, out = item['id'], []
    def folders(path, kind='', with_size=True):
        try:
            children = sorted((c for c in os.scandir(path) if c.is_dir(follow_symlinks=False) and not c.name.startswith('.')), key=lambda c: c.name.lower())
        except OSError:
            return []
        return [_entry(c.name, '', measure(c.path)[0] if with_size else None, kind) for c in children]
    if ident in ('firefox', 'librewolf', 'floorp', 'zen', 'thunderbird'):
        seen = set()
        for rel in item['paths']:
            for name, path, default in _ini_profiles(base / rel):
                if not path.is_dir() or path.resolve() in seen:
                    continue
                seen.add(path.resolve())
                extra = []
                if ident == 'thunderbird':
                    extra = _mail_accounts(path)
                detail = ', '.join(extra) if extra else (L('Standardprofil', 'default profile') if default else '')
                size = measure(path)[0]
                if size < (64 << 10) and not extra:
                    continue  # an empty profile the program created once and never used: only noise
                out.append(_entry(name, detail, size, 'profile'))
    elif ident in ('chrome', 'chromium', 'brave', 'vivaldi', 'edge', 'opera'):
        for rel in item['paths']:
            for state in [base / rel / 'Local State'] + list((base / rel).glob('*/Local State')):
                try:
                    cache = json.loads(state.read_text(errors='replace')).get('profile', {}).get('info_cache', {})
                except (OSError, ValueError):
                    continue
                for key, info in cache.items():
                    out.append(_entry(info.get('name') or key, info.get('user_name') or '', None, 'profile'))
    elif ident == 'ftp':
        for rel in item['paths']:
            for name in ('sitemanager.xml', 'recentservers.xml', 'bookmarks'):
                try:
                    text = (base / rel / name).read_text(errors='replace')
                except OSError:
                    continue
                if name.endswith('.xml'):
                    for server in re.findall(r'<Server>(.*?)</Server>', text, re.S):
                        host = re.search(r'<Host>([^<]+)</Host>', server)
                        label = re.search(r'<Name>([^<]+)</Name>', server)
                        if host:
                            out.append(_entry(label.group(1) if label else host.group(1), host.group(1) + (' · zuletzt' if name.startswith('recent') else ''), None, 'server'))
                else:
                    out += [_entry(line.split()[0], ' '.join(line.split()[1:2]), None, 'server') for line in text.splitlines() if line.strip()]
    elif ident == 'remote-desktop':
        for rel in item['paths']:
            for conf in sorted((base / rel).rglob('*.remmina')):
                try:
                    text = conf.read_text(errors='replace')
                except OSError:
                    continue
                label = re.search(r'^name=(.*)$', text, re.M)
                server = re.search(r'^server=(.*)$', text, re.M)
                proto = re.search(r'^protocol=(.*)$', text, re.M)
                out.append(_entry(label.group(1) if label else conf.stem, ' · '.join(x.group(1) for x in (proto, server) if x), None, 'server'))
    elif ident == 'runtimes':
        managers = (('.nvm/versions/node', 'Node.js'), ('.local/share/fnm/node-versions', 'Node.js'), ('.volta/tools/image/node', 'Node.js'),
                    ('.pyenv/versions', 'Python'), ('.local/share/uv/python', 'Python'), ('.local/share/uv/tools', 'uv-Werkzeug'),
                    ('.local/share/pipx/venvs', 'pipx'), ('.rustup/toolchains', 'Rust'), ('.local/share/mise/installs', 'mise'),
                    ('.sdkman/candidates', 'SDKMAN'), ('.rbenv/versions', 'Ruby'), ('.jdks', 'Java'), ('miniconda3/envs', 'conda'),
                    ('anaconda3/envs', 'conda'), ('miniforge3/envs', 'conda'), ('.conda/envs', 'conda'))
        for rel, label in managers:
            for entry in folders(base / rel, 'runtime'):
                entry['detail'] = label
                out.append(entry)
        for rel, label in (('.cargo/bin', 'cargo install'), ('.bun/bin', 'Bun'), ('.deno/bin', 'Deno'), ('go/bin', 'go install')):
            try:
                names = sorted(n for n in os.listdir(base / rel) if not n.startswith('.'))
            except OSError:
                continue
            if names:
                out.append(_entry(label, ', '.join(names[:8]) + (' …' if len(names) > 8 else ''), measure(base / rel)[0], 'runtime'))
    elif ident == 'bottles':
        for rel in item['paths']:
            out += folders(base / rel / 'bottles', 'game')
    elif ident == 'sys:wlan':
        try:
            listing = subprocess.run(['nmcli', '-t', '-f', 'NAME,TYPE', 'connection', 'show'], capture_output=True, text=True, timeout=10).stdout if str(root) == '/' else ''
        except (OSError, subprocess.SubprocessError):
            listing = ''
        labels = {'802-11-wireless': L('WLAN', 'Wi-Fi'), '802-3-ethernet': L('Kabel', 'wired'), 'vpn': 'VPN', 'wireguard': 'WireGuard', 'gsm': L('Mobilfunk', 'mobile')}
        for line in listing.splitlines():
            name, _sep, kind = line.rpartition(':')
            if kind in labels:
                out.append(_entry(name.replace('\\:', ':'), labels[kind], None, 'network'))
    elif ident == 'ssh':
        for pub in sorted((base / '.ssh').glob('*.pub')):
            try:
                parts = pub.read_text(errors='replace').split()
            except OSError:
                continue
            out.append(_entry(pub.stem, parts[0] if parts else '', None, 'key'))
    elif ident == 'gnupg':
        try:
            listing = subprocess.run(['gpg', '--homedir', str(base / '.gnupg'), '--list-secret-keys', '--with-colons'], capture_output=True, text=True, timeout=10).stdout
            seen = set()
            for line in listing.splitlines():
                if line.startswith('uid:'):
                    uid = line.split(':')[9]
                    if uid not in seen:
                        seen.add(uid); out.append(_entry(uid, '', None, 'key'))
        except (OSError, subprocess.SubprocessError):
            pass
    elif ident == 'vmware':
        for rel in item['paths']:
            for vmx in sorted((base / rel).rglob('*.vmx')):
                out.append(_entry(_vmx_name(vmx), str(vmx.parent.relative_to(base)), measure(vmx.parent)[0], 'vm'))
    elif ident in ('sys:libvirt', 'sys:libvirt-config'):
        if ident == 'sys:libvirt-config':
            for xml in sorted((root / 'etc/libvirt/qemu').glob('*.xml')):
                out.append(_entry(xml.stem, 'libvirt', None, 'vm'))
        else:
            for disk in sorted((root / 'var/lib/libvirt/images').glob('*')):
                try:
                    out.append(_entry(disk.name, '', disk_size(disk.stat()), 'disk'))
                except OSError:
                    continue
    elif ident == 'steam-games':
        for rel in item['paths']:
            for acf in sorted((base / rel).glob('appmanifest_*.acf')):
                try:
                    text = acf.read_text(errors='replace')
                except OSError:
                    continue
                name = re.search(r'"name"\s+"([^"]+)"', text)
                folder = re.search(r'"installdir"\s+"([^"]+)"', text)
                size = measure(base / rel / 'common' / folder.group(1))[0] if folder else None
                out.append(_entry(name.group(1) if name else acf.stem, '', size, 'game'))
    elif ident in ('wine', 'lutris', 'heroic-games') or ident.startswith('dir:'):
        for rel in item['paths']:
            out += folders(base / rel, 'folder')
    elif ident.startswith('vm-dir:'):
        for path_base, dirs, files in os.walk(base / item['paths'][0], followlinks=False):
            for name in sorted(files):
                if name.lower().endswith(VM_IMAGE_SUFFIXES):
                    full = Path(path_base) / name
                    try:
                        out.append(_entry(name, str(full.relative_to(base)), os.lstat(full).st_blocks * 512, 'disk'))
                    except OSError:
                        pass
    elif ident == 'ignored-big':
        for rel in item['paths']:
            out.append(_entry(rel, '', measure(base / rel)[0], 'folder'))
    elif ident == 'sweep:.var/app':
        out = [_entry(Path(p).name, p, None, 'app') for p in item['paths']]
    elif ident in ('sweep:.config', 'sweep:.local/share', 'dotfiles'):
        out = [_entry(Path(p).name, '', None, 'settings') for p in item['paths']]
    out.sort(key=lambda e: -(e.get('bytes') or 0))
    return out


def add_contents(manifest, progress=None):
    root = Path(manifest['source_root'])
    base = (root / manifest['user']['home'].lstrip('/')).resolve()
    for item in manifest['findings']:
        if progress:
            progress('contents:' + item['id'])
        try:
            entries = contents(base, root, item)
        except Exception:  # best effort: a strange folder must never stop the scan
            entries = []
        if entries:
            item['contents'] = entries[:CONTENT_LIMIT]
            item['contents_total'] = len(entries)
    return manifest


# Never copied with the /etc reference: password hashes, host identity and keys that belong to the old machine only.
ETC_REFERENCE_EXCLUDE = ['etc/shadow', 'etc/shadow-', 'etc/gshadow', 'etc/gshadow-', 'etc/ssh/ssh_host_*', 'etc/machine-id',
                         'etc/pacman.d/gnupg', 'etc/NetworkManager/system-connections', 'etc/credstore*', 'etc/sudoers.d', 'etc/sudoers']


def archive_target(home, user):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', user) or user in ('.', '..'):
        raise ValueError('Invalid source user')
    return Path(home) / ('Umzug-' + user) / 'etc-alt'


def chown_tree(path, uid, gid):
    for base, dirs, files in os.walk(path):
        for name in dirs + files:
            os.lchown(os.path.join(base, name), uid, gid)
    os.lchown(path, uid, gid)


def users_of(root):
    found = []
    try:
        for line in (Path(root) / 'etc/passwd').read_text(errors='replace').splitlines():
            parts = line.split(':')
            if len(parts) == 7 and parts[2].isdigit() and 1000 <= int(parts[2]) < 60000 and parts[5].startswith('/home'):
                found.append({'name': parts[0], 'uid': int(parts[2]), 'gid': int(parts[3]), 'home': parts[5]})
    except OSError:
        pass
    return found


def scan(root='/', user=None, progress=None):
    root = Path(root)
    users = users_of(root)
    if user:
        users = [u for u in users if u['name'] == user]
    if not users:
        raise ValueError('No user found')
    chosen = users[0]
    findings = scan_home(root, chosen['home'], chosen['name'], progress) + scan_system(root, progress)
    order = {key: i for i, (key, _de, _en) in enumerate(GROUPS)}
    findings.sort(key=lambda f: (order.get(f['group'], 99), -f['importance'], -f['bytes']))
    manifest = {'schema': SCHEMA, 'kind': 'finder', 'source_root': str(root.resolve()), 'user': chosen, 'created': int(time.time()),
                'groups': [{'id': key, 'title': {'de': de, 'en': en}} for key, de, en in GROUPS], 'findings': findings}
    return add_contents(manifest, progress)


def selected_bytes(manifest):
    return sum(f['bytes'] for f in manifest['findings'] if f.get('selected'))


def safe_home_parent(home, rel):
    """Reject destination ancestors that would redirect a home-relative write."""
    if Path(rel).is_absolute() or '..' in Path(rel).parts:
        raise ValueError('Unsafe home path: ' + str(rel))
    if home.is_symlink() or not home.is_dir() or home.resolve() != home.absolute():
        raise ValueError('Unsafe target home')
    current = home
    for part in Path(rel).parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlink in target directory: ' + str(current))
    return home / rel


def backup_shell_settings(home, paths, source_user):
    """Keep the new system's existing shell files in the installer's archive layout."""
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', source_user) or source_user in ('.', '..'):
        raise ValueError('Invalid source user')
    archive = 'Umzug-' + source_user + '/original'
    safe_home_parent(home, archive + '/placeholder')
    owner = home.stat()
    def own(path):
        info = path.lstat()
        if (info.st_uid, info.st_gid) != (owner.st_uid, owner.st_gid):
            os.lchown(path, owner.st_uid, owner.st_gid)
    for rel in paths:
        target = safe_home_parent(home, rel)
        if not (target.exists() or target.is_symlink()):
            continue
        saved = safe_home_parent(home, archive + '/' + rel)
        if saved.exists() or saved.is_symlink():
            continue  # Preserve the first original across retries.
        saved.parent.mkdir(parents=True, exist_ok=True)
        parent = saved.parent
        while parent != home:
            own(parent)
            parent = parent.parent
        if target.is_symlink():
            os.symlink(os.readlink(target), saved)
        elif target.is_dir():
            shutil.copytree(target, saved, symlinks=True)
            for base, dirs, files in os.walk(saved, followlinks=False):
                for name in dirs + files:
                    own(Path(base) / name)
                own(Path(base))
        else:
            shutil.copy2(target, saved)
        own(saved)


def copy(manifest, target_home, target_root='/', progress=None):
    """Copy every selected finding. Home findings go to target_home, absolute ones to the same path below target_root."""
    root = Path(manifest['source_root'])
    user = manifest['user']
    source_home = (root / user['home'].lstrip('/')).resolve()
    target_home = Path(target_home)
    target_root = Path(target_root)
    selected = [f for f in manifest['findings'] if f.get('selected')]
    unselected_paths = [p for f in manifest['findings'] if not f.get('selected') and f.get('note') != 'absolute' for p in f['paths']]
    done, problems = [], []
    free = os.statvfs(target_home).f_bavail * os.statvfs(target_home).f_frsize
    need = sum(f['bytes'] for f in selected)
    if need > free:
        raise OSError('Not enough free space: %d needed, %d free' % (need, free))
    for item in selected:
        if progress:
            progress({'event': 'finding', 'id': item['id'], 'bytes': item['bytes']})
        if item.get('note') == 'inventory':
            # Copying straight to another system: no installer runs, so the list is kept for reference.
            destination = archive_target(target_home, user['name'])
            destination.mkdir(parents=True, exist_ok=True)
            (destination / 'programme.json').write_text(json.dumps(item.get('inventory', {}), ensure_ascii=False, indent=1))
            home_info = target_home.stat(); chown_tree(destination.parent, home_info.st_uid, home_info.st_gid)
            done.append(item['id'])
            continue
        absolute = item.get('note') == 'absolute'
        for rel in item['paths']:
            if rel.startswith('/') != absolute or '..' in Path(rel).parts:
                raise ValueError('Unsafe path in finding ' + item['id'])
        if absolute and item.get('restore') == 'archive':
            destination = archive_target(target_home, user['name'])
            destination.mkdir(parents=True, exist_ok=True)
            calls = [(['rsync', '-rlptS', '--no-specials', '--no-devices'] + ['--exclude=/' + e for e in item.get('exclude', [])] +
                      ['--', str(root) + '/etc', str(destination) + '/'], None)]
        elif absolute:
            calls = []
            for rel in item['paths']:
                source, destination = root / rel.lstrip('/'), target_root / rel.lstrip('/')
                destination.mkdir(parents=True, exist_ok=True)
                inside = [e[len(rel.lstrip('/')):].lstrip('/') for e in item.get('exclude', []) if e.startswith(rel.lstrip('/') + '/')]
                calls.append((['rsync', '-aHAXS', '--numeric-ids', '--no-specials', '--no-devices'] + ['--exclude=/' + e for e in inside] +
                              ['--', str(source) + '/', str(destination) + '/'], None))
        else:
            for rel in item['paths']:
                safe_home_parent(target_home, rel)
            if item['id'] == 'shell':
                backup_shell_settings(target_home, item['paths'], user['name'])
            # One call for every path of the finding: only inside one rsync run are hard links kept together.
            nested = [p for p in unselected_paths if any(p.startswith(rel + '/') for rel in item['paths'])]
            args = ['rsync', '-aHAXS', '--numeric-ids', '--no-specials', '--no-devices', '--relative']
            args += ['--exclude=/' + n for n in nested]
            args += ['--'] + ['./' + rel for rel in item['paths']] + [str(target_home) + '/']
            calls = [(args, source_home)]
        for args, cwd in calls:
            result = subprocess.run(args, cwd=cwd, capture_output=True)
            if result.returncode not in (0, 23, 24):
                problems.append({'id': item['id'], 'path': ','.join(item['paths'])[:200], 'error': result.stderr.decode(errors='replace')[-300:]})
        if absolute and item.get('restore') == 'archive':
            owner = target_home.stat()
            chown_tree(archive_target(target_home, user['name']).parent, owner.st_uid, owner.st_gid)
        done.append(item['id'])
    return {'copied': done, 'problems': problems}


# --- Transfer package ---------------------------------------------------------------------------------------------
# A package is a folder that can lie on any storage (external disk with any file system, SMB share, USB stick):
#   windoesnot-umzug.json   marker and index; only written when everything is complete ("complete": true)
#   data/<id>.tar           one tar per finding (keeps modes, owners, xattrs and ACLs even on exFAT/NTFS/SMB)
#   SHA256SUMS              checksums of the archives
# The installer looks for the marker; the Windows exporter can write the same layout later.
PACKAGE_MARKER = 'windoesnot-umzug.json'
PACKAGE_SCHEMA = 3


def sha256_file(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def skipped_files(stderr):
    """File names tar could not read ('tar: path: Cannot open: Permission denied' and the like), in order, without repeats."""
    names = []
    for line in stderr.splitlines():
        m = re.match(r'tar: (.+?): (?:Warning: )?(?:Cannot (?:open|stat|read|readlink|savedir)|File removed before we read it)', line)
        if m and m.group(1) not in names:
            names.append(m.group(1))
    return names


# Programs that keep writing their profile while they run: a copy taken meanwhile can be inconsistent (half-written databases).
RUNNING_CHECK = {'firefox': ('firefox', 'firefox-bin'), 'thunderbird': ('thunderbird', 'thunderbird-bin'),
                 'chrome': ('chrome',), 'chromium': ('chromium',), 'brave': ('brave',), 'vivaldi': ('vivaldi-bin',),
                 'evolution': ('evolution',), 'signal': ('signal-desktop',), 'telegram': ('telegram-deskto', 'Telegram'),
                 'steam': ('steam',), 'vscode': ('code',), 'libvirt-vms': ('qemu-system-x86',), 'vmware-vms': ('vmware-vmx',)}


def running_programs(findings, proc='/proc'):
    """Titles of selected findings whose program is running right now (only meaningful for the system the finder runs on)."""
    names = set()
    try:
        for entry in os.scandir(proc):
            if entry.name.isdigit():
                try:
                    names.add(Path(entry.path, 'comm').read_text().strip())
                except OSError:
                    continue
    except OSError:
        return []
    hits = []
    for item in findings:
        if item.get('selected') and any(n in names for n in RUNNING_CHECK.get(item['id'], ())):
            title = item['title']
            hits.append(title.get('de') if isinstance(title, dict) else str(title))
    return hits


def tar_base(args_extra):
    return ['tar', '--numeric-owner', '--xattrs', '--acls', *args_extra]


def export_package(manifest, destination, progress=None):
    """Write the selected findings as a transfer package below `destination`; returns the package folder."""
    root = Path(manifest['source_root'])
    user = manifest['user']
    source_home = (root / user['home'].lstrip('/')).resolve()
    package = Path(destination) / ('Umzug-%s-%s' % (user['name'], time.strftime('%Y%m%d-%H%M')))
    data = package / 'data'
    data.mkdir(parents=True)
    selected = [f for f in manifest['findings'] if f.get('selected')]
    unselected = [p for f in manifest['findings'] if not f.get('selected') and f.get('note') != 'absolute' for p in f['paths']]
    need = sum(f['bytes'] for f in selected)
    st = os.statvfs(package)
    if need > st.f_bavail * st.f_frsize:
        raise OSError('Not enough free space: %d needed, %d free' % (need, st.f_bavail * st.f_frsize))
    entries, problems, sums, skipped = [], [], [], []
    programs = None
    for item in selected:
        if progress:
            progress({'event': 'finding', 'id': item['id'], 'bytes': item['bytes']})
        if item.get('note') == 'inventory':
            programs = item.get('inventory')
            continue
        absolute = item.get('note') == 'absolute'
        names = []
        for rel in item['paths']:
            if rel.startswith('/') != absolute or '..' in Path(rel).parts:
                raise ValueError('Unsafe path in finding ' + item['id'])
            names.append(rel.lstrip('/'))
        archive = data / (item['id'].replace(':', '_').replace('/', '_') + '.tar')
        # Anchored and literal: an unselected folder is left out only at exactly that path.
        excludes = (['--anchored', '--wildcards'] + ['--exclude=' + p for p in item.get('exclude', [])]) if absolute else ['--anchored', '--no-wildcards'] + ['--exclude=' + p for p in unselected]
        base_dir = root if absolute else source_home
        # --ignore-failed-read: one unreadable file (a socket, a root-owned lock) is skipped and listed, not the whole finding lost.
        command = tar_base(['--create', '--format=posix', '--sparse', '--ignore-failed-read', '--file', str(archive),
                            '-C', str(base_dir), *excludes, '--', *names])
        result = subprocess.run(command, capture_output=True, env={**os.environ, 'LC_ALL': 'C'})
        stderr = result.stderr.decode(errors='replace')
        # 1 = a file changed while it was read (normal on a live system), anything else is a real problem.
        if result.returncode not in (0, 1) or not archive.is_file():
            problems.append({'id': item['id'], 'error': stderr[-300:]})
            continue
        unread = skipped_files(stderr)
        if unread:
            skipped.append({'id': item['id'], 'title': item['title'], 'files': unread[:200], 'count': len(unread)})
        digest = sha256_file(archive)
        sums.append('%s  data/%s' % (digest, archive.name))
        entries.append({'id': item['id'], 'group': item['group'], 'title': item['title'], 'archive': 'data/' + archive.name,
                        'kind': 'absolute' if absolute else 'home', 'paths': item['paths'], 'bytes': item['bytes'],
                        'archive_bytes': archive.stat().st_size, 'sha256': digest, 'secrets': bool(item.get('secrets')),
                        'restore': item.get('restore') or 'place'})
    (package / 'SHA256SUMS').write_text('\n'.join(sums) + '\n')
    index = {'schema': PACKAGE_SCHEMA, 'kind': 'package', 'complete': not problems, 'created': int(time.time()),
             'source': {'user': user, 'root': str(root)}, 'groups': manifest['groups'], 'findings': entries, 'problems': problems, 'skipped': skipped,
             'programs': programs}
    partial = package / (PACKAGE_MARKER + '.partial')
    partial.write_text(json.dumps(index, ensure_ascii=False, indent=1))
    os.replace(partial, package / PACKAGE_MARKER)
    return {'package': str(package), 'findings': [e['id'] for e in entries], 'problems': problems, 'skipped': skipped}


def read_package(package):
    index = json.loads((Path(package) / PACKAGE_MARKER).read_text())
    if index.get('schema') != PACKAGE_SCHEMA or index.get('kind') != 'package':
        raise ValueError('Not a transfer package')
    return index


def find_packages(roots):
    """Packages below the given mount points (one or two levels deep); incomplete ones are reported but flagged."""
    found = []
    for base in roots:
        base = Path(base)
        try:
            children = [c for c in sorted(base.iterdir()) if c.is_dir()]
            candidates = [base] + children
            for child in children:
                # The user may have picked a sub folder of the disk as the target.
                try:
                    candidates += [g for g in sorted(child.iterdir()) if g.is_dir()]
                except OSError:
                    continue
        except OSError:
            continue
        for candidate in candidates:
            if (candidate / PACKAGE_MARKER).is_file():
                try:
                    index = read_package(candidate)
                except (OSError, ValueError):
                    continue
                found.append({'path': str(candidate), 'complete': bool(index.get('complete')), 'user': index['source']['user']['name'],
                              'created': index.get('created'), 'bytes': sum(f['bytes'] for f in index['findings']),
                              'findings': len(index['findings'])})
    return found


def import_package(package, target_home, target_root='/', uid=None, gid=None, only=None, progress=None):
    """Verify the archives, then unpack them. Home findings go to target_home, absolute ones below target_root."""
    package = Path(package)
    index = read_package(package)
    # 'complete': False only means some findings failed while exporting (listed in 'problems'); the marker is written last, so an
    # interrupted export has none. Everything listed in 'findings' is there and checked below.
    chosen = [f for f in index['findings'] if only is None or f['id'] in only]
    for item in chosen:
        archive = package / item['archive']
        if Path(item['archive']).is_absolute() or '..' in Path(item['archive']).parts or sha256_file(archive) != item['sha256']:
            raise ValueError('Checksum mismatch: ' + item['id'])
    old = index['source']['user']
    done, problems = [], []
    for item in chosen:
        if progress:
            progress({'event': 'finding', 'id': item['id'], 'bytes': item['bytes']})
        archive_only = item.get('restore') == 'archive'
        if archive_only:
            target = archive_target(target_home, old['name'])
        else:
            target = Path(target_root) if item['kind'] == 'absolute' else Path(target_home)
        target.mkdir(parents=True, exist_ok=True)
        if item['kind'] == 'home':
            for rel in item['paths']:
                safe_home_parent(target, rel)
            if item['id'] == 'shell':
                backup_shell_settings(target, item['paths'], old['name'])
        result = subprocess.run(tar_base(['--extract', '--preserve-permissions', '--file', str(package / item['archive']), '-C', str(target)]), capture_output=True)
        if result.returncode:
            problems.append({'id': item['id'], 'error': result.stderr.decode(errors='replace')[-300:]})
            continue
        if archive_only:
            # Kept for reference only, owned by the new user, never applied to the new system.
            if uid is not None:
                chown_tree(target.parent, uid, gid)
        elif item['kind'] == 'home' and uid is not None:
            own_parents(target, item['paths'], uid, gid)
            for rel in item['paths']:
                remap_owner(target / rel, old['uid'], old['gid'], uid, gid)
        done.append(item['id'])
    return {'copied': done, 'problems': problems}


PACKAGE_FILESYSTEMS = ('exfat', 'ntfs', 'vfat', 'ext4', 'ext3', 'ext2', 'btrfs', 'xfs', 'f2fs', 'udf')
PACKAGE_MOUNT_BASE = Path('/run/windoesnot/packages')


def mount_for_packages(device, filesystem, name):
    """Mount a partition read-only below /run/windoesnot/packages (installer, runs as root); returns the mount point."""
    target = PACKAGE_MOUNT_BASE / name
    target.mkdir(parents=True, exist_ok=True)
    fstype = {'ntfs': 'ntfs3'}.get(filesystem, filesystem)
    result = subprocess.run(['mount', '-o', 'ro,nosuid,nodev,noexec', '-t', fstype, device, str(target)], capture_output=True, timeout=60)
    if result.returncode:
        try:
            target.rmdir()
        except OSError:
            pass
        return None
    return target


def discover_packages(blockdevices=None, mounter=mount_for_packages):
    """Complete transfer packages on all partitions: already mounted ones are searched in place, others are mounted read-only
    (and kept mounted when they hold a package, because the installer reads them later). Nothing is ever written."""
    if blockdevices is None:
        blockdevices = json.loads(subprocess.check_output(['lsblk', '--json', '-o', 'PATH,TYPE,FSTYPE,LABEL,MOUNTPOINTS'], text=True, timeout=20)).get('blockdevices', [])
    candidates = []
    def visit(node):
        if node.get('type') in ('part', 'disk', 'loop', 'rom') and (node.get('fstype') or '').lower() in PACKAGE_FILESYSTEMS:
            candidates.append(node)
        for child in node.get('children') or []:
            visit(child)
    for node in blockdevices:
        visit(node)
    found = []
    for node in candidates:
        mounts = [m for m in (node.get('mountpoints') or []) if m and m not in ('/', '/boot', '/efi', '/home') and not m.startswith(('/run/archiso', '/boot/', '/var'))]
        temporary = None
        if not mounts:
            if node.get('mountpoints') and any(node['mountpoints']):
                continue   # mounted as part of the running system
            name = Path(node['path']).name
            temporary = mounter(node['path'], (node.get('fstype') or '').lower(), name)
            if temporary is None:
                continue
            mounts = [str(temporary)]
        hits = find_packages(mounts)
        for hit in hits:
            hit.update({'device': node['path'], 'label': node.get('label') or '', 'filesystem': (node.get('fstype') or '').lower()})
        found.extend(hits)
        if temporary is not None and not hits:
            subprocess.run(['umount', str(temporary)], capture_output=True, timeout=30)
            try:
                Path(temporary).rmdir()
            except OSError:
                pass
    return found


def smb_parts(address):
    """'//host/share[/folder]' or 'smb://host/share[/folder]' -> (host, share, folder)."""
    text = address.strip()
    for prefix in ('smb://', 'cifs://', '//'):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
            break
    else:
        raise ValueError('The address must look like smb://host/share')
    parts = [p for p in text.split('/') if p]
    if len(parts) < 2 or any(part in ('.', '..') for part in parts) or not re.fullmatch(r'[A-Za-z0-9._-]{1,253}', parts[0]) or not re.fullmatch(r'[A-Za-z0-9._ $-]{1,80}', parts[1]):
        raise ValueError('The address must look like smb://host/share')
    return parts[0], parts[1], '/'.join(parts[2:])


def connect_smb(address, user=None, password=None, runner=subprocess.run):
    """Mount a network share read-only (installer, root) and return the transfer packages on it."""
    host, share, folder = smb_parts(address)
    if user is not None and not re.fullmatch(r'[A-Za-z0-9._@\\-]{1,80}', user):
        raise ValueError('Invalid user name')
    target = PACKAGE_MOUNT_BASE / ('smb-%s-%s' % (host, re.sub(r'[^A-Za-z0-9]', '_', share)))
    target.mkdir(parents=True, exist_ok=True)
    options = 'ro,nosuid,nodev,noexec' + (',username=' + user if user else ',guest')
    environment = dict(os.environ)
    if password:
        # mount.cifs reads PASSWD from the environment: the password never appears in a command line or file.
        environment['PASSWD'] = password
    try:
        result = runner(['mount', '-t', 'cifs', '//%s/%s' % (host, share), str(target), '-o', options], capture_output=True, timeout=60, env=environment)
    except subprocess.TimeoutExpired:
        # The server did not answer in time (found by the final test: a visible traceback although the share came up later):
        # release a half-finished mount and report a readable error instead of an exception.
        runner(['umount', '-l', str(target)], capture_output=True, timeout=30)
        try:
            target.rmdir()
        except OSError:
            pass
        raise OSError('The share did not answer in time. Check the address and the network and try again.')
    if result.returncode:
        try:
            target.rmdir()
        except OSError:
            pass
        raise OSError(result.stderr.decode(errors='replace').strip() or 'Could not connect to the share')
    base = target / folder if folder else target
    hits = find_packages([base])
    for hit in hits:
        hit.update({'device': '//%s/%s' % (host, share), 'label': share, 'filesystem': 'cifs'})
    if not hits:
        runner(['umount', str(target)], capture_output=True, timeout=30)
        try:
            target.rmdir()
        except OSError:
            pass
    return hits


def programs_location(index):
    programs = index.get('programs')
    if not programs:
        return []
    count = sum(len(programs.get(k) or []) for k in ('arch_explicit', 'deb_manual', 'flatpak'))
    return [{'id': 'sys:programs', 'kind': 'programs', 'path': '/sys:programs', 'bytes': 0, 'warnings': [], 'selected': True,
             'label': 'Programmliste: %d Programme nach dem ersten Start neu installieren' % count}]


def package_manifest(package):
    """The page's view of a package: one 'user' (kind linux so the existing page layout is used) and every finding as a ticked location."""
    index = read_package(package)
    user = index['source']['user']
    order = {g['id']: i for i, g in enumerate(index['groups'])}
    findings = sorted(index['findings'], key=lambda f: (order.get(f['group'], 99), -f['bytes']))
    title = lambda f: (f['title'].get('de') or f['title'].get('en') or f['id'])
    return {'schema': 1, 'kind': 'linux', 'package': str(Path(package)), 'system': 'Umzugspaket von ' + user['name'], 'device': str(package),
            'filesystem': 'package', 'users': [{'name': user['name'], 'uid': user['uid'], 'gid': user['gid'], 'home': user['home'],
                                                'bytes': 0, 'selected': True, 'warnings': [], 'folders': [], 'exclude': []}],
            'locations': [{'id': f['id'], 'kind': 'finding', 'path': '/' + f['id'], 'label': title(f) + (' (Zugangsdaten)' if f.get('secrets') else ''), 'bytes': f['bytes'],
                           'warnings': [], 'selected': f['group'] != 'rebuildable'} for f in findings] + programs_location(index),
            'packages': index.get('programs') or {}, 'services': [],
            'warnings': ['package_incomplete'] if not index.get('complete') else [],
            'missing': [p.get('id') for p in index.get('problems', [])]}


def own_parents(home, paths, uid, gid):
    """tar creates the folders above an extracted path as the extracting user (root in the installer): hand them to the new user."""
    home = Path(home)
    for rel in paths:
        current = home
        for part in Path(rel).parts[:-1]:
            current = current / part
            try:
                info = os.lstat(current)
                if stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and uid != 0:
                    os.lchown(current, uid, gid)
            except OSError:
                break


def remap_owner(path, old_uid, old_gid, uid, gid):
    """The new account may have another numeric id than the old one; things in the old home that belonged to root
    (a mount point, a file made with sudo) are the user's in the new home, otherwise they could not be changed."""
    owners, groups = {old_uid, 0}, {old_gid, 0}
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            info = os.lstat(current)
            if info.st_uid in owners or info.st_gid in groups:
                os.lchown(current, uid if info.st_uid in owners else -1, gid if info.st_gid in groups else -1)
            if stat.S_ISDIR(info.st_mode):
                stack.extend(entry.path for entry in os.scandir(current))
        except OSError:
            continue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    scan_parser = sub.add_parser('scan')
    scan_parser.add_argument('--root', default='/')
    scan_parser.add_argument('--user')
    scan_parser.add_argument('--output')
    copy_parser = sub.add_parser('copy')
    copy_parser.add_argument('manifest')
    copy_parser.add_argument('target_home')
    copy_parser.add_argument('--target-root', default='/')
    export_parser = sub.add_parser('export')
    export_parser.add_argument('manifest')
    export_parser.add_argument('destination')
    import_parser = sub.add_parser('import')
    import_parser.add_argument('package')
    import_parser.add_argument('target_home')
    import_parser.add_argument('--target-root', default='/')
    import_parser.add_argument('--uid', type=int)
    import_parser.add_argument('--gid', type=int)
    find_parser = sub.add_parser('find')
    find_parser.add_argument('roots', nargs='+')
    args = parser.parse_args()
    if args.action == 'find':
        print(json.dumps(find_packages(args.roots), ensure_ascii=False))
        return
    if args.action == 'import':
        print(json.dumps(import_package(args.package, args.target_home, args.target_root, args.uid, args.gid,
                                        progress=lambda e: print(json.dumps(e), flush=True)), ensure_ascii=False))
        return
    if args.action == 'export':
        manifest = json.loads(Path(args.manifest).read_text())
        if manifest.get('schema') != SCHEMA or manifest.get('kind') != 'finder':
            raise ValueError('Not a finder manifest')
        print(json.dumps(export_package(manifest, args.destination, lambda e: print(json.dumps(e), flush=True)), ensure_ascii=False))
        return
    if args.action == 'scan':
        manifest = scan(args.root, args.user)
        text = json.dumps(manifest, ensure_ascii=False, indent=1)
        if args.output:
            Path(args.output).write_text(text)
        else:
            print(text)
        return
    manifest = json.loads(Path(args.manifest).read_text())
    if manifest.get('schema') != SCHEMA or manifest.get('kind') != 'finder':
        raise ValueError('Not a finder manifest')
    print(json.dumps(copy(manifest, args.target_home, args.target_root, lambda e: print(json.dumps(e), flush=True)), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
