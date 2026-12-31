#!/usr/bin/env python3
"""Configure the chosen bootloader and Btrfs snapshots in an install target."""
import argparse
import ast
import configparser
from contextlib import contextmanager
import io
import shlex
import shutil
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = Path('/usr/share/windoesnot')
sys.path.insert(0, str(Path(__file__).resolve().parent / 'software'))
from repository import install_packages
sys.path.insert(0, str(Path(__file__).resolve().parent))
import grub_boot_count
import recovery_entries

GRUB_BOOT_COUNTER = False
BOOT_PACKAGES = {
    'grub': ['grub', 'os-prober'],
    'refind': ['refind'],
    'systemd-boot': ['systemd-boot-manager'],
    'limine': ['limine', 'limine-mkinitcpio-hook'],
}
BTRFS_PACKAGES = {
    'grub': ['snapper', 'snap-pac', 'grub-btrfs', 'inotify-tools'],
    'refind': ['snapper', 'snap-pac', 'refind-btrfs'],
    'systemd-boot': ['snapper', 'snap-pac'],
    'limine': ['snapper', 'snap-pac', 'limine-snapper-sync', 'inotify-tools'],
}
# prepare.py imports this union to resolve every loader's complete offline closure.
BOOT_EXTRA_PACKAGES = sorted({name for packages in (*BOOT_PACKAGES.values(), *BTRFS_PACKAGES.values()) for name in packages})
SNAPPER_DEFAULTS = (
    'NUMBER_CLEANUP=yes', 'NUMBER_LIMIT=20', 'NUMBER_LIMIT_IMPORTANT=5', 'NUMBER_MIN_AGE=1800',
    'EMPTY_PRE_POST_CLEANUP=yes', 'EMPTY_PRE_POST_MIN_AGE=1800',
    'TIMELINE_CREATE=yes', 'TIMELINE_CLEANUP=yes', 'TIMELINE_LIMIT_HOURLY=0',
    'TIMELINE_LIMIT_DAILY=5', 'TIMELINE_LIMIT_WEEKLY=0', 'TIMELINE_LIMIT_MONTHLY=0',
    'TIMELINE_LIMIT_QUARTERLY=0', 'TIMELINE_LIMIT_YEARLY=0',
)


def selected_packages(bootloader, filesystem):
    if bootloader not in BOOT_PACKAGES:
        raise ValueError('Unsupported bootloader')
    return list(BOOT_PACKAGES[bootloader]) + (BTRFS_PACKAGES[bootloader] if filesystem == 'btrfs' else [])


def write_target(root, relative, text, mode=0o644):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


def set_shell_value(path, key, value):
    text = path.read_text()
    pattern = r'(?m)^\s*' + re.escape(key) + r'=.*$'
    line = key + '=' + shlex.quote(value)
    path.write_text(re.sub(pattern, lambda match: line, text) if re.search(pattern, text)
                    else text.rstrip() + '\n' + line + '\n')


def enable_snapshot_hook(root, hook, remove=()):
    write_target(root, 'etc/mkinitcpio.conf.d/20-windoesnot-snapshots.conf',
        '# Keep existing hooks; add the snapshot hook exactly once.\n'
        '_wdn_hooks=()\n'
        'for _wdn_hook in "${HOOKS[@]}"; do\n'
        f'    case "$_wdn_hook" in {"|".join((*remove, hook))}) ;; *) _wdn_hooks+=("$_wdn_hook");; esac\n'
        'done\n'
        'HOOKS=("${_wdn_hooks[@]}" ' + hook + ')\n'
        'unset _wdn_hooks _wdn_hook\n')
    # Our vendor kernel presets set ALL_config=/etc/mkinitcpio.conf, disabling
    # implicit conf.d loading. Explicit sourcing works for both preset variants;
    # the drop-in is idempotent when mkinitcpio also loads it a second time.
    path = root / 'etc/mkinitcpio.conf'
    text = path.read_text()
    source = 'source /etc/mkinitcpio.conf.d/20-windoesnot-snapshots.conf'
    if source not in text.splitlines():
        path.write_text(text.rstrip() + '\n# WinDoesNot snapshot startup support\n' + source + '\n')


def configure_grub_overlay(root):
    # grub-btrfs's packaged run_latehook is for BusyBox. Our image uses systemd;
    # run after the initrd has mounted /sysroot, before switch-root (same ordering
    # as CachyOS's sd-btrfs-overlayfs). Only immutable Snapper roots get an overlay.
    write_target(root, 'usr/lib/windoesnot/snapshot-overlay', r'''#!/usr/bin/bash
set -euo pipefail
[[ $(findmnt --mountpoint /sysroot -n -o FSTYPE) == btrfs ]] || exit 0
[[ $(findmnt --mountpoint /sysroot -n -o SOURCE) == *'/.snapshots/'*'/snapshot]' ]] || exit 0
[[ $(btrfs property get -t subvol /sysroot ro) == ro=true ]] || exit 0
mkdir -p /run/windoesnot-snapshot
mount -t tmpfs -o mode=0700 tmpfs /run/windoesnot-snapshot
mkdir /run/windoesnot-snapshot/upper /run/windoesnot-snapshot/work
mount -t overlay overlay -o lowerdir=/sysroot,upperdir=/run/windoesnot-snapshot/upper,workdir=/run/windoesnot-snapshot/work /sysroot
# The root is already writable as overlay. Do not let the real-root remount
# service apply the original Btrfs-only options to this overlay filesystem.
# This edits only the RAM upper layer; the original snapshot stays immutable.
if [[ -f /sysroot/etc/fstab ]]; then
    while IFS= read -r _line || [[ -n $_line ]]; do
        read -r _source _target _options <<< "$_line"
        if [[ $_target == / ]]; then
            printf '# WinDoesNot snapshot preview: %s\n' "$_line"
        else
            printf '%s\n' "$_line"
        fi
    done < /sysroot/etc/fstab > /run/windoesnot-snapshot/fstab
    cp /run/windoesnot-snapshot/fstab /sysroot/etc/fstab
fi
printf 'overlay\n' > /run/windoesnot-snapshot-boot
''', 0o755)
    write_target(root, 'usr/lib/systemd/system/windoesnot-snapshot-overlay.service', '''[Unit]
Description=Temporary writable layer for a read-only WinDoesNot snapshot
DefaultDependencies=no
After=initrd-fs.target
Before=initrd.target
ConditionPathExists=/etc/initrd-release

[Service]
Type=oneshot
ExecStart=/usr/lib/windoesnot/snapshot-overlay
RemainAfterExit=yes
''')
    write_target(root, 'usr/lib/initcpio/install/windoesnot-snapshot-overlay', '''#!/usr/bin/bash
build() {
    add_module btrfs
    add_module overlay
    map add_binary bash btrfs findmnt mount mkdir cp
    add_file /usr/lib/windoesnot/snapshot-overlay /usr/lib/windoesnot/snapshot-overlay 755
    add_systemd_unit windoesnot-snapshot-overlay.service || return 1
    add_symlink /usr/lib/systemd/system/initrd.target.wants/windoesnot-snapshot-overlay.service /usr/lib/systemd/system/windoesnot-snapshot-overlay.service
}
help() { echo 'Temporary overlay for read-only WinDoesNot snapshots (systemd initrd).'; }
''', 0o755)
    enable_snapshot_hook(root, 'windoesnot-snapshot-overlay', ('grub-btrfs-overlayfs',))



def configure_refind_theme(root):
    theme_src = BASE / 'iso/bootloader-themes/refind'
    theme_dst = root / 'boot/EFI/refind/themes/windoesnot'
    if theme_src.is_dir():
        import shutil
        shutil.copytree(theme_src, theme_dst, dirs_exist_ok=True)
        main = root / 'boot/EFI/refind/refind.conf'
        text = main.read_text()
        # Our theme decides these; rEFInd would add the stock refind.conf's tool
        # row to ours (seven tools, some twice, VM 19.12.2026).
        import re
        text = re.sub(r'^(\s*)(showtools|hideui|big_icon_size|small_icon_size|banner|selection_big|selection_small|font|icons_dir)\b',
                      r'\1#windoesnot-theme# \2', text, flags=re.M)
        include_line = 'include themes/windoesnot/theme.conf\n'
        if include_line not in text:
            text = text.rstrip() + '\n' + include_line
        main.write_text(text)


def configure_limine_theme(root):
    import shutil
    theme_src = BASE / 'iso/bootloader-themes/limine/background.png'
    if not theme_src.is_file():
        return
    for efi_dirname in ('limine', 'LIMINE'):
        efi_dir = root / 'boot/EFI' / efi_dirname
        if efi_dir.is_dir():
            break
    else:
        return
    shutil.copy2(theme_src, efi_dir / 'background.png')
    wallpaper_path = 'boot():/EFI/' + efi_dirname + '/background.png'
    config = root / 'boot/limine.conf'
    text = config.read_text()
    theme_lines = (
        'wallpaper: ' + wallpaper_path + '\n'
        'interface_branding_color: fe6f2d\n'
        'interface_help_color: f4f1eb\n'
        'term_background: 80141414\n'
        'term_foreground: f4f1eb\n'
        'term_foreground_bright: fe6f2d\n'
    )
    if 'wallpaper:' not in text:
        config.write_text(theme_lines + text)


def configure_refind_entries(root):
    directory = root / 'boot/EFI/refind'
    main = directory / 'refind.conf'
    # refind-btrfs needs manual source stanzas; Calamares normally uses auto-scan.
    options = None
    for line in (root / 'boot/refind_linux.conf').read_text().splitlines():
        fields = shlex.split(line, comments=True)
        if len(fields) >= 2:
            options = ' '.join(word for word in fields[1].split() if not word.startswith('initrd='))
            break
    if options is None:
        raise RuntimeError('No rEFInd kernel options available for snapshot source entries')
    entries = []
    for kernel in sorted((root / 'boot').glob('vmlinuz-*')):
        name = kernel.name.removeprefix('vmlinuz-')
        initrd = root / ('boot/initramfs-' + name + '.img')
        if not re.fullmatch(r'[A-Za-z0-9_+.-]+', name) or not initrd.is_file():
            continue
        entries.append('menuentry "WinDoesNot (' + name + ')" {\n'
                       '    loader /' + kernel.name + '\n'
                       '    initrd /' + initrd.name + '\n'
                       '    options ' + json.dumps(options) + '\n}\n')
    if not entries:
        raise RuntimeError('No kernel/initramfs pair for rEFInd snapshot source entries')
    (directory / 'windoesnot-linux.conf').write_text('\n'.join(entries))
    text = main.read_text()
    if not re.search(r'(?m)^\s*include\s+windoesnot-linux\.conf\s*$', text):
        main.write_text(text.rstrip() + '\ninclude windoesnot-linux.conf\n')


def configure_refind_snapshots(root):
    configure_refind_entries(root)
    # Leave the immutable originals alone. Keep just three writable boot copies.
    config = root / 'etc/refind-btrfs.conf'
    text = config.read_text()
    text = re.sub(r'(?m)^selection_count\s*=.*$', 'selection_count = 3', text)
    text = re.sub(r'(?m)^modify_read_only_flag\s*=.*$', 'modify_read_only_flag = false', text)
    config.write_text(text)


def configure_snapshots(bootloader, root):
    if not (root / 'etc/snapper/configs/root').exists():
        subprocess.run(['snapper', '--no-dbus', '-c', 'root', 'create-config', '/'], check=True)
    subprocess.run(['snapper', '--no-dbus', '-c', 'root', 'set-config', *SNAPPER_DEFAULTS], check=True)
    # Keep custom sections and descriptions; pre-number metadata links post points
    # (whose descriptions contain only package names) to their transaction.
    config_path = root / 'etc/snap-pac.ini'
    config = configparser.ConfigParser(interpolation=None)
    if config_path.exists():
        config.read_string(config_path.read_text())
    if not config.has_section('root'):
        config.add_section('root')
    config['root']['snapshot'] = 'True'
    config['root']['cleanup_algorithm'] = 'number'
    userdata = ast.literal_eval(config['root'].get('userdata', '[]'))
    if not isinstance(userdata, list) or any(not isinstance(item, str) for item in userdata):
        raise ValueError('Invalid snap-pac userdata configuration')
    if 'windoesnot.package-change=yes' not in userdata:
        userdata.append('windoesnot.package-change=yes')
    config['root']['userdata'] = json.dumps(userdata)
    config['root'].setdefault('important_packages', json.dumps(['linux-cachyos', 'linux-cachyos-lts', 'linux-cachyos-bore', 'linux-cachyos-rt-bore', 'linux-cachyos-eevdf', 'linux-cachyos-bmq', 'linux-cachyos-server', 'pacman', 'systemd']))
    stream = io.StringIO(); config.write(stream); config_path.write_text(stream.getvalue())
    subprocess.run(['systemctl', 'enable', 'snapper-timeline.timer', 'snapper-cleanup.timer'], check=True, timeout=30)
    if bootloader == 'grub':
        configure_grub_overlay(root)
        config = root / 'etc/default/grub-btrfs/config'
        set_shell_value(config, 'GRUB_BTRFS_SUBMENUNAME', 'WinDoesNot restore points')
        set_shell_value(config, 'GRUB_BTRFS_SNAPSHOT_KERNEL_PARAMETERS', 'ro')
        # grub-btrfsd regenerates grub.cfg on every snapshot: keep the start quiet there as well.
        set_shell_value(config, 'GRUB_BTRFS_MKCONFIG', '/usr/lib/windoesnot/grub_quiet.py mkconfig')
        subprocess.run(['systemctl', 'enable', 'grub-btrfsd.service'], check=True, timeout=30)
        subprocess.run(['mkinitcpio', '-P'], check=True)
    elif bootloader == 'limine':
        set_shell_value(root / 'etc/limine-snapper-sync.conf', 'TARGET_OS_NAME', 'WinDoesNot')
        set_shell_value(root / 'etc/limine-snapper-sync.conf', 'MAX_SNAPSHOT_ENTRIES', '3')
        enable_snapshot_hook(root, 'sd-btrfs-overlayfs')
        subprocess.run(['systemctl', 'enable', 'limine-snapper-sync.service'], check=True, timeout=30)
        subprocess.run(['mkinitcpio', '-P'], check=True)
    elif bootloader == 'refind':
        configure_refind_snapshots(root)
        subprocess.run(['systemctl', 'enable', 'refind-btrfs.service'], check=True, timeout=30)
    elif bootloader == 'systemd-boot':
        # systemd-boot has no snapshot support: the snapshot needs the overlay hook in its initramfs, and
        # sdboot_snapshots.py (pacman hooks + path unit shipped by windoesnot-tools) copies kernel and
        # initramfs of the newest restore points to the ESP and writes their boot entries.
        configure_grub_overlay(root)
        write_target(root, 'etc/windoesnot/sdboot-snapshots.conf', '# Presence enables /usr/lib/windoesnot/sdboot_snapshots.py (max 3 restore points on the ESP).\n')
        subprocess.run(['systemctl', 'enable', 'windoesnot-sdboot-snapshots.path'], check=True, timeout=30)
        subprocess.run(['mkinitcpio', '-P'], check=True, timeout=900)



def configure_battery_policy(root):
    """NEW installs only: record the `auto` critical-battery policy and put it into UPower.conf. No swap exists after the
    installation (hibernation is opt-in in Settings > Power), so auto resolves to PowerOff here; enabling hibernation later
    switches it to Hibernate. Existing systems get no such file and keep UPower's own behaviour until the user chooses.
    Never stops the installation."""
    try:
        import importlib.util
        source = next(path for path in (BASE / 'desktop/lib/windoesnot/hibernate.py', Path('/usr/lib/windoesnot/hibernate.py')) if path.is_file())
        spec = importlib.util.spec_from_file_location('hibernate', source)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        conf = root / 'etc/UPower/UPower.conf'
        if conf.is_file():
            conf.write_text(module.upower_conf_with(conf.read_text(), module.critical_action('auto', False)))
            write_target(root, 'etc/windoesnot/battery-critical', 'auto\n')
    except Exception as error:
        print('Critical battery policy not configured:', error, file=sys.stderr)


def validate_choice(bootloader, firmware, mode):
    if bootloader not in BOOT_PACKAGES or mode not in ('offline', 'online'):
        raise ValueError('Missing or unsupported bootloader / installation mode')
    if firmware not in ('efi', 'bios'):
        raise ValueError('Unsupported firmware type')
    if firmware != 'efi' and bootloader in ('refind', 'systemd-boot', 'limine'):
        raise ValueError('This bootloader requires UEFI. Choose GRUB on BIOS.')


@contextmanager
def defer_limine_deployment(root):
    # limine-mkinitcpio-hook deploys Limine in a pacman post-transaction hook.
    # Calamares has not yet installed/configured the bootloader at this stage.
    # A higher-priority /dev/null hook suppresses that premature deployment;
    # Calamares' bootloader job performs it after preparation.
    hook = root / 'etc/pacman.d/hooks/80-limine-efi-deploy.hook'
    if hook.exists() or hook.is_symlink():
        raise RuntimeError('Unexpected Limine deployment hook override in installation target')
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.symlink_to('/dev/null')
    try:
        yield
    finally:
        hook.unlink()


def boot_language_matches_limine(root):
    manifest = json.loads((root / 'usr/lib/windoesnot/boot-language/manifest.json').read_text())
    installed = subprocess.check_output(['pacman', '-Q', 'limine'], text=True).strip().split()[1]
    upstream = installed.rsplit('-', 1)[0].split(':')[-1]
    return upstream == manifest['loaders']['limine']['version']


def configure_bootnames(root, base):
    source = base / 'iso/bootnames'
    for name, destination in (
        ('95-windoesnot.install', 'etc/kernel/install.d/95-windoesnot.install'),
        ('zz-windoesnot-bootnames.hook', 'etc/pacman.d/hooks/zz-windoesnot-bootnames.hook'),
    ):
        target = root / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, target)
        if name.endswith('.install'):
            target.chmod(0o755)
    config = root / 'etc/sdboot-manage.conf.d/90-windoesnot.conf'
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('REMOVE_EXISTING="no"\nOVERWRITE_EXISTING="no"\n')


def prepare(bootloader, firmware, mode, base=BASE, root=Path('/')):
    validate_choice(bootloader, firmware, mode)
    if firmware == 'efi':
        fs = subprocess.check_output(['findmnt', '-n', '-o', 'FSTYPE', '--target', '/boot'], text=True).strip()
        if fs != 'vfat':
            raise RuntimeError('Mount the FAT EFI system partition at /boot before installing.')
    # unpackfs copies an uninitialized keyring, not the live tmpfs keyring.
    subprocess.run(['pacman-key', '--init'], check=True)
    subprocess.run(['pacman-key', '--populate', 'archlinux', 'cachyos', 'windoesnot'], check=True)
    filesystem = subprocess.check_output(['findmnt', '-n', '-o', 'FSTYPE', '--target', '/'], text=True).strip()
    packages = selected_packages(bootloader, filesystem)
    if bootloader == 'limine':
        with defer_limine_deployment(root):
            install_packages(packages, mode, base)
    else:
        install_packages(packages, mode, base)
    if bootloader == 'systemd-boot':
        configure_bootnames(root, base)
    record = root / 'var/lib/windoesnot/installation.json'
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({'schema_version': 1, 'mode': mode, 'bootloader': bootloader, 'firmware': firmware, 'filesystem': filesystem}, indent=2) + '\n')
    # The repository can advance beyond the separately built language package.
    # Never replace a newer native Limine binary with an older translated one.
    # Calamares can install the native loader until translations are rebuilt.
    if bootloader != 'limine' or boot_language_matches_limine(root):
        subprocess.run(['/usr/lib/windoesnot/boot_language.py', 'prepare'], check=True)
    else:
        print('Limine boot language version differs from the installed package; using native bootloader binaries', file=sys.stderr)


def apply_selected_locale(root, selected_locale):
    """Commit Calamares' choice before boot language files are generated."""
    locale_path = root / 'etc/locale.conf'
    if selected_locale:
        if not re.fullmatch(r'[A-Za-z]{2,3}_[A-Za-z]{2}\.UTF-8', selected_locale):
            raise ValueError('Invalid selected locale')
        locale_path.write_text('LANG=' + selected_locale + '\n')
    if locale_path.is_file():
        locale_text = locale_path.read_text()
        language = re.search(r'(?m)^LANG=(.*)$', locale_text)
        if language:
            values = shlex.split(language[1])
            if len(values) == 1 and re.fullmatch(r'[A-Za-z0-9_.@-]+', values[0]):
                for key in ('LC_MESSAGES', 'LC_TIME'):
                    locale_text = re.sub(r'(?m)^' + key + r'=.*\n?', '', locale_text)
                    locale_text = locale_text.rstrip() + '\n' + key + '=' + values[0] + '\n'
                locale_path.write_text(locale_text)
                greeter = root / 'etc/sddm.conf.d/windoesnot.conf'
                if greeter.is_file():
                    greeter.write_text(re.sub(r'(?m)^GreeterEnvironment=.*$', 'GreeterEnvironment=LANG=' + values[0], greeter.read_text()))


def unique_words(text):
    """Keep the first occurrence of every whitespace-separated word, in order."""
    seen = set()
    words = []
    for word in text.split():
        if word not in seen:
            seen.add(word)
            words.append(word)
    return ' '.join(words)


def dedupe_kernel_options(root):
    """Remove repeated kernel parameters from /etc/kernel/cmdline and the options of boot entries.

    The CachyOS Calamares bootloader job reuses one parameter list for every kernel it configures and appends
    the root parameters again for each one, so a two-kernel image ended up with "splash rw rootflags=... root=..."
    twice on every entry (found 2026-12-07). Identical repeated words carry no meaning for the kernel.
    """
    root = Path(root)
    changed = []
    cmdline = root / 'etc/kernel/cmdline'
    files = [cmdline] if cmdline.is_file() else []
    files += sorted((root / 'boot/loader/entries').glob('*.conf'))
    for path in files:
        try:
            text = path.read_text()
        except OSError:
            continue
        if path == cmdline:
            fresh = unique_words(text)
            fresh = fresh + '\n' if text.endswith('\n') else fresh
        else:
            fresh = re.sub(r'(?m)^(options[ \t]+)(.*)$', lambda m: m[1] + unique_words(m[2]), text)
        if fresh != text:
            path.write_text(fresh)
            changed.append(path.name)
    return changed


def remove_versioned_boot_entries(root):
    """Keep one boot entry per kernel: the one sdboot-manage writes (linux-*.conf).

    Calamares' bootloader job runs `kernel-install add`, which creates a versioned entry
    (<machine-id>-<kernel version>.conf) with its own copy of kernel and initramfs under
    /boot/<machine-id>/<version>/. Package updates never refresh those copies, and `default @saved` keeps
    selecting them: after the first kernel update the old kernel boots without its modules and systemd drops
    to the rescue shell (reproduced 2026-11-17). Entries and copies of this installation's machine id are
    removed only when sdboot-manage's own entry exists and its kernel and initramfs are on the ESP.
    """
    root = Path(root)
    try:
        machine_id = (root / 'etc/machine-id').read_text().strip()
    except OSError:
        return []
    if not re.fullmatch(r'[0-9a-f]{32}', machine_id):
        return []
    entries = root / 'boot/loader/entries'
    generic = sorted(entries.glob('linux-*.conf'))
    if not generic:
        return []
    for entry in generic:
        text = entry.read_text()
        for key in ('linux', 'initrd'):
            found = re.search(r'(?m)^' + key + r'\s+(\S+)', text)
            if not found or not (root / 'boot' / found[1].lstrip('/')).is_file():
                return []
    removed = []
    for entry in sorted(entries.glob(machine_id + '-*.conf')):
        entry.unlink()
        removed.append(entry.name)
    copies = root / 'boot' / machine_id
    if copies.is_dir() and not copies.is_symlink():
        shutil.rmtree(copies)
        removed.append(machine_id + '/')
    return removed


RECOVERY_INSTALLER = 'usr/share/libalpm/scripts/cachyos-recovery-installer'
RECOVERY_IMAGE = 'usr/lib/cachyos-recovery/cachyos-recovery.efi'
RECOVERY_UKI = 'EFI/Linux/cachyos-recovery.efi'
RECOVERY_ADDON = 'EFI/Linux/cachyos-recovery.efi.extra.d/root.addon.efi'
RECOVERY_ESP_LINE = 'esp="$(SYSTEMD_RELAX_ESP_CHECKS=1 bootctl --print-esp-path 2>/dev/null)"'


def recovery_destination(root):
    """Use our FAT /boot, including the XBOOTLDR layout with a foreign ESP at /boot/efi."""
    boot = root / 'boot'
    if not os.path.ismount(boot):
        return None
    return boot, os.path.ismount(boot / 'efi')


def install_recovery(firmware, root=Path('/')):
    """Install the UKI on mounted /boot after a space check, leaving a small foreign ESP untouched."""
    installer = root / RECOVERY_INSTALLER
    image = root / RECOVERY_IMAGE
    if firmware != 'efi' or not installer.is_file() or not image.is_file():
        return False
    try:
        destination = recovery_destination(root)
        if destination is None:
            raise RuntimeError('/boot is not a mounted partition')
        boot, separate_esp = destination
        # The addon and FAT metadata need room too. Never start a large write on a full ESP.
        if shutil.disk_usage(boot).free < image.stat().st_size + 2 * 1024 * 1024:
            raise RuntimeError('not enough free space for the recovery image on /boot')
        command = [str(installer), 'install']
        if separate_esp:
            # This pinned upstream script asks bootctl for the ESP. Override that one
            # assignment so it generates both UKI and root.addon.efi on our XBOOTLDR
            # partition. If the package changes, skip safely until reviewed.
            script = installer.read_text()
            if script.count(RECOVERY_ESP_LINE) != 1:
                raise RuntimeError('recovery installer ESP selection changed')
            with tempfile.TemporaryDirectory(prefix='windoesnot-recovery-') as temporary:
                patched = Path(temporary) / 'installer'
                patched.write_text(script.replace(RECOVERY_ESP_LINE, 'esp=/boot'))
                command = ['/bin/bash', str(patched), 'install']
                result = subprocess.run(command, check=False, timeout=300)
        else:
            result = subprocess.run(command, check=False, timeout=300)
        return (result.returncode == 0 and (boot / RECOVERY_UKI).is_file()
                and (boot / RECOVERY_ADDON).is_file())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print('Recovery image not installed:', error, file=sys.stderr)
        return False


def finish(bootloader, firmware, mode, root=Path('/'), selected_locale=None):
    validate_choice(bootloader, firmware, mode)
    apply_selected_locale(root, selected_locale)
    if bootloader == 'systemd-boot':
        dedupe_kernel_options(root)
        subprocess.run(['sdboot-manage', 'gen'], check=True)
        dedupe_kernel_options(root)
        removed = remove_versioned_boot_entries(root)
        if removed:
            print('Removed versioned kernel-install boot entries: ' + ', '.join(removed), file=sys.stderr)
        subprocess.run(['/usr/bin/python3', str(BASE / 'iso/bootnames/bootnames.py'), 'sdboot'], check=True)
    elif bootloader == 'limine':
        config = root / 'boot/limine.conf'
        text = config.read_text().replace('/+CachyOS', '/+WinDoesNot')
        # The entry generator otherwise targets PRETTY_NAME=CachyOS and creates
        # a second group. default_entry=2 would then select a group, not a kernel.
        text = re.sub(r'^comment: machine-id=([^\n]+)\n/\+WinDoesNot\n', r'/+WinDoesNot\ncomment: machine-id=\1\n', text, flags=re.M)
        config.write_text(text)
        defaults = root / 'etc/default/limine'
        settings = defaults.read_text()
        settings = re.sub(r'^TARGET_OS_NAME=.*\n?', '', settings, flags=re.M)
        defaults.write_text(settings.rstrip() + '\nTARGET_OS_NAME="WinDoesNot"\n')
        configure_limine_theme(root)
    filesystem = subprocess.check_output(['findmnt', '-n', '-o', 'FSTYPE', '--target', '/'], text=True).strip()
    if bootloader == 'refind':
        configure_refind_theme(root)
        try:
            configure_refind_entries(root)
            main = root / 'boot/EFI/refind/refind.conf'
            text = main.read_text()
            # The closing parenthesis distinguishes this manual entry from LTS.
            text = re.sub(r'(?m)^[ \t]*default_selection[ \t]+[^\n]*\n?', '', text)
            main.write_text(text.rstrip() + '\ndefault_selection "WinDoesNot (linux-cachyos)"\n')
        except (OSError, RuntimeError) as error:
            # Without the manual entries rEFInd keeps its automatic list; that must never abort an installation.
            print('rEFInd default kernel entry not configured:', error, file=sys.stderr)
    if filesystem == 'btrfs':
        configure_snapshots(bootloader, root)
        (root / 'etc/windoesnot-image-build').unlink(missing_ok=True)
        subprocess.run(['snapper', '--no-dbus', '-c', 'root', 'create', '--description', 'WinDoesNot installation'], check=True)
    if filesystem == 'btrfs' and bootloader == 'systemd-boot':
        # The initial restore point exists now; its entry is an extra and must never stop the installation.
        subprocess.run(['/usr/bin/python3', '/usr/lib/windoesnot/sdboot_snapshots.py', 'sync'], check=False, timeout=300)
    if filesystem == 'btrfs' and bootloader == 'grub':
        subprocess.run(['grub-mkconfig', '-o', '/boot/grub/grub.cfg'], check=True)
    if bootloader == 'grub':
        # No 'Loading Linux ...' lines between the menu and the splash; a failure here must never stop the installation.
        subprocess.run(['/usr/lib/windoesnot/grub_quiet.py', 'filter'], check=False, timeout=30)
    if bootloader == 'limine':
        subprocess.run(['limine-update'], check=True)
    configure_battery_policy(root)
    install_recovery(firmware, root)
    # The live image needs the same JSON helper after installation. Keep this
    # independent of the installed package version during offline installs.
    helper = BASE / 'desktop/lib/windoesnot/recovery_env.py'
    if helper.is_file():
        target = root / 'usr/lib/windoesnot/recovery_env.py'
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(helper, target)
        target.chmod(0o755)
    locale_file = root / 'etc/locale.conf'
    found = re.search(r'(?m)^LANG=(\S*)', locale_file.read_text() if locale_file.is_file() else '')
    # The counter drop-in is written after the recovery entry so the fallback detection sees the image; both need a regenerated grub.cfg.
    recovery_changed = recovery_entries.configure(bootloader, firmware, root, selected_locale or (found[1] if found else None))
    # Off for 0.2.2: GRUB counts boots of the other system too, so three Windows starts in a row would pick the recovery
    # entry (grub_boot_count.py stays, with its tests, until a start of another system resets the counter).
    counter_changed = grub_boot_count.configure(bootloader, firmware, root) if GRUB_BOOT_COUNTER else []
    if (recovery_changed or counter_changed) and bootloader == 'grub':
        # The drop-in only takes effect in a regenerated grub.cfg; failures here must never stop the installation.
        try:
            subprocess.run(['grub-mkconfig', '-o', '/boot/grub/grub.cfg'], check=False, timeout=300)
            subprocess.run(['/usr/lib/windoesnot/grub_quiet.py', 'filter'], check=False, timeout=30)
        except (OSError, subprocess.SubprocessError) as error:
            print('GRUB recovery entry not regenerated:', error, file=sys.stderr)
    if bootloader == 'systemd-boot' and firmware == 'efi':
        # Only after the recovery entry exists. The counter function itself
        # checks the LTS escape route, ordering, health service and opt-out.
        try:
            sys.path.insert(0, str(root / 'usr/lib/windoesnot'))
            import boot_entry_migration
            print('Initial boot counting:', boot_entry_migration.arm_boot_count(root))
        except Exception as error:  # an optional counter must never fail the install
            print('Initial boot counting skipped:', error, file=sys.stderr)
    if bootloader in ('limine', 'refind') and firmware == 'efi':
        # Software fallback for the two loaders without a boot counter (boot_fallback.py). New installations only; the helper
        # checks the opt-out file, the layout and Limine's config hash/Secure Boot itself and then just says why it did nothing.
        try:
            sys.path.insert(0, str(root / 'usr/lib/windoesnot'))
            import boot_fallback
            print('Boot fallback:', boot_fallback.configure(bootloader, firmware, root) or 'not configured')
        except Exception as error:  # an optional fallback must never fail the install
            print('Boot fallback skipped:', error, file=sys.stderr)
    subprocess.run(['/usr/lib/windoesnot/boot_language.py', 'finish'], check=True)
    subprocess.run(['systemctl', 'enable', 'windoesnot-boot-language.path'], check=True, timeout=30)
    (root / 'var/lib/pacman/sync/windoesnot-apps.db').unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=['prepare', 'finish'])
    parser.add_argument('--bootloader', required=True, choices=list(BOOT_PACKAGES))
    parser.add_argument('--firmware', required=True, choices=['efi', 'bios'])
    parser.add_argument('--mode', required=True, choices=['online', 'offline'])
    parser.add_argument('--locale')
    args = parser.parse_args()
    if os.geteuid() != 0 or os.environ.get('WINDOESNOT_INSTALL_TARGET') != '1' or not Path('/etc/windoesnot-image-build').is_file():
        raise SystemExit('Calamares installation target only')
    if args.stage == 'prepare':
        prepare(args.bootloader, args.firmware, args.mode)
    else:
        finish(args.bootloader, args.firmware, args.mode, selected_locale=args.locale)


if __name__ == '__main__':
    main()
