#!/usr/bin/env python3
"""Generate an isolated archiso profile; never mutate upstream or host config."""
import argparse
import hashlib
import json
import os
import tempfile
import shlex
import re
from pathlib import Path
import shutil
import subprocess
import sys
import yaml
from live_boot_menu import efi_recovery, grub_modes, grub_recovery, syslinux_modes, syslinux_recovery
import importlib.util
_device_spec = importlib.util.spec_from_file_location("device_manager_source", Path(__file__).with_name("prepare-device-manager.py"))
_device_module = importlib.util.module_from_spec(_device_spec)
_device_spec.loader.exec_module(_device_module)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'iso'))
from boot_splash import KERNEL_PARAMS, add_hook, quiet_commandline, stage as stage_boot_splash
DROP = set((ROOT / 'iso/packages-remove.txt').read_text().split())
BUILD_ONLY = {line.strip() for line in (ROOT / 'iso/packages-build-only.txt').read_text().splitlines() if line.strip() and not line.startswith('#')}

def write(path, text, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if executable:
        path.chmod(0o755)

def insert_post_user_jobs(execution):
    """Run optional app and migration work only after Calamares creates the user."""
    anchor = max(execution.index('shellprocess'), execution.index('users')) + 1
    execution[anchor:anchor] = ['windoesnotapps_install', 'windoesnotlivedata', 'windoesnotmigrate_install', 'windoesnotfinish', 'windoesnotbootreuse@finish']

def stage_store(pin, target, package='windoesnot-store', version_file='Cargo.toml'):
    """Stage a native Rust application from its exact pinned commit.

    The archive and PKGBUILD come only from git objects of that commit, so
    uncommitted changes in store/ never reach an image, and the archive hash
    replaces the upstream PKGBUILD's SKIP.
    """
    repo = ROOT / pin.get('path', 'store')
    commit = pin['commit']
    def show(name):
        return subprocess.check_output(['git', '-C', str(repo), 'show', f'{commit}:{name}'], text=True)
    if subprocess.run(['git', '-C', str(repo), 'cat-file', '-e', f'{commit}^{{commit}}']).returncode:
        raise SystemExit(f'Store pin not found in {repo}: {commit}')
    version = re.search(r'^version = "([^"]+)"', show(version_file), re.M).group(1)
    pkgbuild = show('PKGBUILD')
    if f'pkgver={version}' not in pkgbuild:
        raise SystemExit(f'Store PKGBUILD does not match Cargo version {version}')
    target.mkdir(parents=True)
    archive = target / f'{package}-{version}.tar.gz'
    subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar.gz', f'--prefix={package}-{version}/',
                    '-o', str(archive), commit], check=True)
    # The image chroot has no network: vendor the locked crates here, as a
    # reproducible archive (sorted, fixed mtime/owner, gzip without timestamp).
    vendor = target / f'{package}-{version}-vendor.tar.gz'
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        subprocess.run(['tar', '-xzf', str(archive), '-C', str(temp)], check=True)
        source = temp / f'{package}-{version}'
        # cargo prints the source-replacement config it needs; git dependencies need it too.
        vendor_config = subprocess.run(['cargo', 'vendor', '--locked', '--versioned-dirs', str(temp / 'vendor')],
                                       cwd=source, check=True, capture_output=True, text=True).stdout
        # Keep the directory relative; the PKGBUILD points it at its own unpacked copy.
        vendor_config = re.sub(r'(?m)^directory = ".*"$', 'directory = "vendor"', vendor_config)
        subprocess.run(f"tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C {shlex.quote(str(temp))} -cf - vendor"
                       f" | gzip -n > {shlex.quote(str(vendor))}", shell=True, check=True)
    git_sources = 'git+' in vendor_config
    config_file = target / f'{package}-{version}-cargo-config.toml'
    files = [archive, vendor]
    if git_sources:
        config_file.write_text(vendor_config)
        files.append(config_file)
    digests = [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]
    pkgbuild = re.sub(r'^source=.*$', 'source=(' + ' '.join(f'"{path.name}"' for path in files) + ')', pkgbuild, count=1, flags=re.M)
    pkgbuild = re.sub(r"^sha256sums=.*$", 'sha256sums=(' + ' '.join(f"'{d}'" for d in digests) + ')', pkgbuild, count=1, flags=re.M)
    if git_sources:
        # crates.io plus git sources: use the config cargo generated, pointing at the unpacked vendor directory.
        offline_prepare = (
            'prepare() {\n'
            '  cd "$pkgname-$pkgver"\n'
            '  mkdir -p .cargo\n'
            f'  sed "s#directory = \\"vendor\\"#directory = \\"$srcdir/vendor\\"#" "$srcdir/{config_file.name}" > .cargo/config.toml\n'
            '}\n')
    else:
        offline_prepare = (
            'prepare() {\n'
            '  cd "$pkgname-$pkgver"\n'
            '  mkdir -p .cargo\n'
            '  printf \'[source.crates-io]\\nreplace-with = "vendored-sources"\\n[source.vendored-sources]\\ndirectory = "%s"\\n\' "$srcdir/vendor" > .cargo/config.toml\n'
            '}\n')
    pkgbuild, count = re.subn(r'^prepare\(\) \{\n.*?^\}\n', lambda _: offline_prepare, pkgbuild, count=1, flags=re.M | re.S)
    if count != 1:
        raise SystemExit('Store PKGBUILD has no prepare() to replace')
    # Same flags for build and check, so the tests reuse the build; the remap
    # keeps build directory paths out of the binaries.
    remap = 'RUSTFLAGS="${RUSTFLAGS:-} --remap-path-prefix=$srcdir=/usr/src/debug/$pkgname"'
    for step in ('build', 'test'):
        old = f'cargo {step} --release --locked'
        if pkgbuild.count(old) != 1:
            raise SystemExit(f'Store PKGBUILD lacks: {old}')
        pkgbuild = pkgbuild.replace(old, f'{remap} cargo {step} --release --frozen')
    write(target / 'PKGBUILD', pkgbuild)
    if package in ('windoesnot-store', 'windoesnot-network'):   # packages with an install script
        write(target / f'{package}.install', show(f'{package}.install'))
    return {'version': version, 'commit': commit, 'archive_sha256': digests[0], 'vendor_sha256': digests[1]}

def stage_audio(pin, target, package='windoesnot-audio'):
    """Stage the CMake/Qt audio app from its exact pinned commit.

    Unlike stage_store(), there is no cargo-vendor offline step: all
    dependencies are system Qt6/KDE packages already in PKGBUILD's
    depends/makedepends, resolved by pacman during the chroot build, not
    bundled source crates.
    """
    repo = ROOT / pin.get('path', 'audio')
    commit = pin['commit']
    def show(name):
        return subprocess.check_output(['git', '-C', str(repo), 'show', f'{commit}:{name}'], text=True)
    if subprocess.run(['git', '-C', str(repo), 'cat-file', '-e', f'{commit}^{{commit}}']).returncode:
        raise SystemExit(f'Audio pin not found in {repo}: {commit}')
    version = re.search(r'^project\(\w+ VERSION ([\d.]+)', show('CMakeLists.txt'), re.M).group(1)
    pkgbuild = show('PKGBUILD')
    if f'pkgver={version}' not in pkgbuild:
        raise SystemExit(f'Audio PKGBUILD does not match CMakeLists.txt version {version}')
    target.mkdir(parents=True)
    archive = target / f'{package}-{version}.tar.gz'
    subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar.gz', f'--prefix={package}-{version}/',
                    '-o', str(archive), commit], check=True)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    pkgbuild = re.sub(r'^source=.*$', f'source=("{archive.name}")', pkgbuild, count=1, flags=re.M)
    pkgbuild = re.sub(r'^sha256sums=.*$', f"sha256sums=('{digest}')", pkgbuild, count=1, flags=re.M)
    write(target / 'PKGBUILD', pkgbuild)
    return {'version': version, 'commit': commit, 'archive_sha256': digest}

def stage_controller(pin, target, package='windoesnot-controller'):
    """Stage the C daemon + Vala/GTK4 controller app from its exact pinned commit (system packages only, no vendoring)."""
    repo = ROOT / pin.get('path', 'controller')
    commit = pin['commit']
    def show(name):
        return subprocess.check_output(['git', '-C', str(repo), 'show', f'{commit}:{name}'], text=True)
    if subprocess.run(['git', '-C', str(repo), 'cat-file', '-e', f'{commit}^{{commit}}']).returncode:
        raise SystemExit(f'Controller pin not found in {repo}: {commit}')
    version = show('VERSION').strip()
    pkgbuild = show('PKGBUILD')
    if f'pkgver={version}' not in pkgbuild:
        raise SystemExit(f'Controller PKGBUILD does not match VERSION {version}')
    target.mkdir(parents=True)
    archive = target / f'{package}-{version}.tar.gz'
    subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar.gz', f'--prefix={package}-{version}/',
                    '-o', str(archive), commit], check=True)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    pkgbuild = re.sub(r'^source=.*$', f'source=("{archive.name}")', pkgbuild, count=1, flags=re.M)
    pkgbuild = re.sub(r'^sha256sums=.*$', f"sha256sums=('{digest}')", pkgbuild, count=1, flags=re.M)
    write(target / 'PKGBUILD', pkgbuild)
    return {'version': version, 'commit': commit, 'archive_sha256': digest}

def stage_winmode(target, package='windoesnot-winmode'):
    """Stage the Windows mode backend (winmode/ of this repository, committed state) as its own package; the guest agent is compiled with mono in the image."""
    if subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain', '--', 'winmode'], capture_output=True, text=True, check=True).stdout.strip():
        raise SystemExit('winmode/ has uncommitted changes; commit them first so the image builds exactly what is committed')
    info = json.loads((ROOT / 'packaging/version.json').read_text())
    version, release = info['version'], info['release']
    target.mkdir(parents=True)
    archive = target / f'{package}-{version}.tar.gz'
    subprocess.run(['git', '-C', str(ROOT), 'archive', '--format=tar.gz', f'--prefix={package}-{version}/', '-o', str(archive), 'HEAD:winmode'], check=True)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    template = (ROOT / 'winmode/PKGBUILD.in').read_text()
    write(target / 'PKGBUILD', template.replace('@VERSION@', version).replace('@RELEASE@', release).replace('@SHA256@', digest))
    return {'version': version, 'archive_sha256': digest}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--sources-root', type=Path, default=ROOT / 'upstream')
    parser.add_argument('--source-manifest', type=Path, default=ROOT / 'sources.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'build/profile')
    parser.add_argument('--language', choices=('en', 'de'), default='en')
    parser.add_argument('--version', default='0.1-dev')
    args = parser.parse_args()
    small_esp = os.environ.get('WINDOESNOT_SMALL_ESP', '0')
    if small_esp not in ('0', '1'):
        raise SystemExit('WINDOESNOT_SMALL_ESP must be 0 or 1')
    if small_esp == '1':
        raise SystemExit('WINDOESNOT_SMALL_ESP is not implemented; refusing to generate an unsafe profile')
    profile = args.output.resolve()
    if profile == ROOT or ROOT not in profile.parents or profile.name in ['desktop', 'upstream']:
        raise SystemExit('Profile output must be a dedicated directory below this project')
    if profile.exists():
        raise SystemExit(f'Output already exists: {profile}; use a new build directory')
    pins=json.loads(args.source_manifest.read_text())
    for name in ['cachyos-live-iso','cachyos-calamares']:
        actual=subprocess.check_output(['git','-C',str(args.sources_root/name),'rev-parse','HEAD'],text=True).strip()
        if actual != pins[name]['commit']:raise SystemExit(f'Upstream pin mismatch: {name}')
        if subprocess.check_output(['git','-C',str(args.sources_root/name),'status','--porcelain'],text=True).strip():raise SystemExit(f'Upstream worktree has local changes: {name}')
    upstream = args.sources_root / 'cachyos-live-iso/archiso'
    shutil.copytree(upstream, profile, symlinks=True)
    a = profile / 'airootfs'
    packages = {line.strip() for line in (upstream / 'packages_desktop.x86_64').read_text().splitlines() if line.strip() and not line.startswith('#')}
    packages -= DROP
    packages |= set((ROOT / 'iso/packages-extra.txt').read_text().split())
    packages |= BUILD_ONLY
    packages = {p for p in packages if '-zfs' not in p and p!='zfs-utils'}
    write(profile / 'packages.x86_64', '\n'.join(sorted(packages)) + '\n')
    # Profile selection is explicit; no upstream online/Plasma package choices.
    for p in profile.glob('packages_*.x86_64'):
        p.unlink()
    payload = a / 'usr/share/windoesnot'
    shutil.copytree(ROOT / 'desktop', payload / 'desktop', ignore=shutil.ignore_patterns('import-manifest.json', '.*', '__pycache__'))
    shutil.copytree(ROOT / 'tools', payload / 'tools', ignore=shutil.ignore_patterns('__pycache__','import-desktop.py','auto-bugfix-watch.sh','systemd'))
    shutil.copytree(ROOT / 'iso', payload / 'iso', ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(ROOT / 'packaging', payload / 'packaging')
    subprocess.run(['python3', str(ROOT / 'tools/prepare-boot-language.py'), '--output', str(payload / 'boot-language-build')], check=True)
    for name in ['LICENSE', 'THIRD-PARTY.md']:
        shutil.copy2(ROOT / name, payload / name)
    store =stage_store(pins['windoesnot-store'], payload / 'store')
    _device_module.stage(pins['windoesnot-device-manager'], payload / 'device-manager-build')
    for app in ('windoesnot-bluetooth', 'windoesnot-network'):
        stage_store(pins[app], payload / (app + '-build'), app)
    # LACT workspace: the version lives in the lact crate, not the workspace root.
    stage_store(pins['windoesnot-graphics'], payload / 'windoesnot-graphics-build', 'windoesnot-graphics', 'lact/Cargo.toml')
    stage_audio(pins['windoesnot-audio'], payload / 'windoesnot-audio-build')
    stage_controller(pins['windoesnot-controller'], payload / 'windoesnot-controller-build')
    stage_winmode(payload / 'windoesnot-winmode-build')
    shutil.copytree(args.sources_root/'cachyos-calamares',payload/'vendor/calamares',ignore=shutil.ignore_patterns('.git','__pycache__','build'))
    subprocess.run([sys.executable, str(ROOT/'tools/patch-calamares-bootloader.py'), str(payload/'vendor/calamares')], check=True)
    subprocess.run([sys.executable, str(ROOT/'tools/patch-calamares-devices.py'), str(payload/'vendor/calamares')], check=True)
    subprocess.run([sys.executable, str(ROOT/'tools/patch-calamares-kpmcore.py'), str(payload/'vendor/calamares')], check=True)
    subprocess.run([sys.executable, str(ROOT/'tools/patch-calamares-bios-fs.py'), str(payload/'vendor/calamares')], check=True)
    subprocess.run([sys.executable, str(ROOT/'tools/patch-calamares-snapshot-warning.py'), str(payload/'vendor/calamares')], check=True)
    # Keep the upstream checkout untouched; add our modules only to the generated build copy.
    shutil.copytree(ROOT / 'iso/modules', payload / 'vendor/calamares/src/modules', dirs_exist_ok=True)
    shutil.copy2(args.source_manifest, payload / 'sources.json')
    # Win11 assets already used by the shell; preserve their accompanying metadata.
    icon_source = ROOT / 'desktop/config/quickshell/default/img/Win11-dark'
    shutil.copytree(icon_source, a / 'usr/share/icons/Win11', dirs_exist_ok=True)
    write(a / 'etc/windoesnot-image-build', 'development\n')
    write(a / 'usr/lib/os-probes/55windoesnot-btrfs', (ROOT / 'iso/os-prober-btrfs').read_text(), True)
    write(a/'etc/hostname','windoesnot-live\n')
    # These live defaults also initialize the Calamares locale and keyboard choices.
    live_locale = 'de_DE.UTF-8' if args.language == 'de' else 'en_US.UTF-8'
    live_zone = 'Europe/Berlin' if args.language == 'de' else 'UTC'
    live_layout = 'de' if args.language == 'de' else 'us'
    write(a/'etc/windoesnot-live-language', args.language + '\n')
    write(a/'etc/locale.conf','LANG=' + live_locale + '\n')
    write(a/'etc/locale.gen','de_DE.UTF-8 UTF-8\nen_US.UTF-8 UTF-8\n')
    write(a/'etc/default/keyboard', 'XKBLAYOUT="' + live_layout + '"\n')
    write(a/'etc/vconsole.conf', 'KEYMAP=' + live_layout + '\n')
    live_localtime = a/'etc/localtime'
    if live_localtime.is_symlink() or live_localtime.is_file():
        live_localtime.unlink()
    live_localtime.symlink_to('/usr/share/zoneinfo/' + live_zone)
    write(a/'usr/lib/systemd/system/windoesnot-live-language.service', (ROOT/'iso/windoesnot-live-language.service').read_text())
    write(a/'usr/lib/systemd/system/windoesnot-recovery-scan.service', (ROOT/'iso/windoesnot-recovery-scan.service').read_text())
    wants=a/'etc/systemd/system/multi-user.target.wants'; wants.mkdir(parents=True,exist_ok=True)
    (wants/'windoesnot-recovery-scan.service').unlink(missing_ok=True)
    (wants/'windoesnot-recovery-scan.service').symlink_to('/usr/lib/systemd/system/windoesnot-recovery-scan.service')
    # Passwordless administration belongs only to the disposable live account.
    write(a/'etc/polkit-1/rules.d/49-nopasswd_global.rules', 'polkit.addRule(function(action, subject) {\n    if (subject.user === "liveuser" && subject.isInGroup("wheel")) {\n        return polkit.Result.YES;\n    }\n});\n')
    # Do not start any other graphical session in the live image; boot must never wait for NTP (offline, UTM/VMs).
    for name in ['etc/plasmalogin.conf', 'etc/plasmalogin.conf.d', 'etc/skel/.config', 'etc/skel/.local', 'etc/systemd/system/display-manager.service','etc/systemd/system/multi-user.target.wants/sshd.service','etc/systemd/system/multi-user.target.wants/systemd-networkd.service','etc/systemd/system/sockets.target.wants/systemd-networkd.socket','etc/systemd/system/sysinit.target.wants/systemd-time-wait-sync.service']:
        p=a/name
        if p.is_symlink() or p.is_file(): p.unlink()
        elif p.is_dir(): shutil.rmtree(p)
    write(a / 'etc/skel/.bash_profile', 'if [[ $(tty) == /dev/tty1 && -z ${WAYLAND_DISPLAY:-} && $(id -un) == liveuser ]]; then\n    mkdir -p "$HOME/.local/state/windoesnot"\n    windoesnot-session >"$HOME/.local/state/windoesnot/live-session.log" 2>&1\n    session_status=$?\n    if (( session_status != 0 )); then cat "$HOME/.local/state/windoesnot/live-session.log"; read -r -p "Desktop start failed. Press Enter to return to login."; fi\n    exit "$session_status"\nfi\n[[ -f ~/.bashrc ]] && . ~/.bashrc\n')
    write(a / 'etc/skel/.hushlogin', '')
    # Flathub as a system-wide Flatpak remote from the first start (flatpak adds remotes.d entries itself),
    # and a timer that fetches its catalogue once online, so the Store has icons for Flatpak apps.
    for name, target in [('flathub.flatpakrepo', 'etc/flatpak/remotes.d/flathub.flatpakrepo'),
                         ('windoesnot-flathub-appstream.service', 'usr/lib/systemd/system/windoesnot-flathub-appstream.service'),
                         ('windoesnot-flathub-appstream.timer', 'usr/lib/systemd/system/windoesnot-flathub-appstream.timer')]:
        write(a / target, (ROOT / 'iso/flatpak' / name).read_text())
    write(a / 'etc/systemd/system/getty@tty1.service.d/autologin.conf', '[Service]\nExecStart=\nExecStart=-/usr/bin/agetty --noreset --noclear --noissue --skip-login --autologin liveuser - ${TERM}\n')
    write(a / 'etc/sddm.conf.d/windoesnot.conf', '[General]\nDisplayServer=x11\nGreeterEnvironment=LANG=' + live_locale + '\n[X11]\nDisplayCommand=/usr/share/sddm/themes/windoesnot/Xsetup\n[Theme]\nCurrent=windoesnot\nCursorTheme=Adwaita\nCursorSize=24\n[Wayland]\nSessionDir=/usr/share/windoesnot/wayland-sessions\n[Autologin]\nSession=windoesnot.desktop\n')
    # Explicit mode selection keeps the same native ABI in both installation paths.
    launch=(ROOT / 'iso/windoesnot-installer').read_text()
    write(a / 'usr/local/bin/windoesnot-installer', launch, True)
    write(a / 'usr/local/bin/calamares-online.sh', launch, True)
    write(a / 'usr/share/applications/windoesnot-installer.desktop', '[Desktop Entry]\nType=Application\nName=Install WinDoesNot\nName[de]=WinDoesNot installieren\nExec=windoesnot-installer\nIcon=windoesnot\nTerminal=false\nCategories=System;\n')
    write(a / 'etc/skel/Desktop/windoesnot-installer.desktop', (a / 'usr/share/applications/windoesnot-installer.desktop').read_text(), True)
    write(a / 'usr/local/bin/windoesnot-migrate', (ROOT / 'desktop/bin/windoesnot-migrate').read_text(), True)
    write(a / 'usr/local/bin/windoesnot-finder', (ROOT / 'desktop/bin/windoesnot-finder').read_text(), True)
    write(a / 'usr/local/bin/windoesnot-launch-desktop', (ROOT / 'desktop/bin/windoesnot-launch-desktop').read_text(), True)
    write(a / "usr/local/bin/windoesnot-kino", (ROOT / "desktop/bin/windoesnot-kino").read_text(), True)
    write(a / 'etc/xdg/xdg-desktop-portal/hyprland-portals.conf', '[preferred]\ndefault=hyprland;gtk\norg.freedesktop.impl.portal.FileChooser=gtk\n')
    # Use supported distro hooks to generate installed initramfs without archiso hooks.
    write(a / 'etc/mkinitcpio-windoesnot.conf', add_hook('MODULES=()\nBINARIES=()\nFILES=()\nHOOKS=(base systemd autodetect microcode modconf kms keyboard sd-vconsole block filesystems fsck)\n'))
    stage_boot_splash(a, ROOT/'iso/boot-splash', ROOT/'desktop/config/quickshell/default/img/brand/windoesnot-logo-hell.png')
    live_hooks=a/'etc/mkinitcpio.conf.d/archiso.conf'
    live_hooks.write_text(add_hook(live_hooks.read_text().replace('modconf memdisk','modconf kms memdisk')))
    cal = payload / 'iso/calamares'; cal.mkdir(parents=True, exist_ok=True)
    (cal/'qml').symlink_to('/usr/share/calamares/qml',target_is_directory=True)
    modules = args.sources_root / 'cachyos-calamares/src/modules'
    settings = yaml.safe_load((args.sources_root / 'cachyos-calamares/settings_offline.conf').read_text())
    settings['branding']='windoesnot'
    branding=yaml.safe_load((args.sources_root/'cachyos-calamares/src/branding/cachyos/branding.desc').read_text())
    branding.update(componentName='windoesnot',sidebar='widget',slideshow='show.qml',slideshowAPI=2,windowSize='1000px,600px',
                    # Normal expansion resizes past the tiled/reserved area; scroll the summary instead.
                    windowExpanding='noexpand')
    branding['strings'].update(productName='WinDoesNot',shortProductName='WinDoesNot',version=args.version,shortVersion=args.version,versionedName=f'WinDoesNot {args.version}',shortVersionedName='WinDoesNot',bootloaderEntryName='WinDoesNot',homeUrl='',supportUrl='',knownIssuesUrl='',releaseNotesUrl='',donateUrl='')
    branding['images']={'productLogo':'windoesnot-icon-256.png', 'productIcon':'windoesnot-icon-256.png'}
    branding['style']={'SidebarBackground':'#202024','SidebarText':'#eeeeee','SidebarTextCurrent':'#ffffff','SidebarBackgroundCurrent':'#fe6f2d'}
    branding.pop('uploadServer',None)
    shutil.copytree(ROOT/'iso/branding',cal/'branding/windoesnot')
    brand = ROOT / 'desktop/config/quickshell/default/img/brand'
    for name in ['windoesnot-logo-hell.png', 'windoesnot-logo-dunkel.png', 'windoesnot-icon-256.png']:
        shutil.copy2(brand / name, cal / 'branding/windoesnot' / name)
    write(cal/'branding/windoesnot/branding.desc',yaml.safe_dump(branding,sort_keys=False))
    settings['instances'] = [{'id':'preparetarget','module':'shellprocess','config':'shellprocess-preparetarget.conf'},
                              {'id':'prepartition','module':'shellprocess','config':'shellprocess-prepartition.conf'}]
    settings['instances'] += [{'id':stage,'module':'windoesnotbootreuse','config':'windoesnotbootreuse-'+stage+'.conf'}
                              for stage in ['preflight','guard','install','finish']]
    settings['instances'].append({'id':'result','module':'windoesnotmigrate','config':'windoesnotmigrate-result.conf'})
    execution = next(x['exec'] for x in settings['sequence'] if 'exec' in x)
    execution[:] = [x for x in execution if x not in ['zfs','zfshostid','packages@offline','shellprocess@before']]
    (cal / 'modules').mkdir(exist_ok=True)
    needed = set(execution) | {'welcome','keyboard','locale','partition','users','summary'}
    execution.insert(execution.index('initcpiocfg'), 'shellprocess@preparetarget')
    execution.insert(execution.index('initcpiocfg'), 'windoesnotprepare')
    # CPU-level repositories, chwd drivers and mirrors; before initcpio so
    # driver modules land in the initramfs. Needs the keyring from windoesnotprepare.
    execution.insert(execution.index('initcpiocfg'), 'windoesnotsystem')
    execution.insert(execution.index('bootloader'), 'grubcfg')
    execution.insert(execution.index('partition'), 'windoesnotmigrate_guard')
    execution.insert(execution.index('partition'), 'shellprocess@prepartition')
    execution.insert(execution.index('partition'), 'windoesnotbootreuse@preflight')
    execution.insert(execution.index('unpackfs'), 'windoesnotbootreuse@guard')
    execution.insert(execution.index('bootloader'), 'windoesnotbootreuse@install')
    needed.add('grubcfg')
    pages = next(x['show'] for x in settings['sequence'] if 'show' in x)
    pages.insert(pages.index('partition'), 'windoesnotboot')
    pages.insert(pages.index('users'), 'windoesnotmigrate')
    pages.insert(pages.index('users'), 'windoesnotapps')
    final_pages = [x['show'] for x in settings['sequence'] if 'show' in x][-1]   # upstream: separate trailing block ['finished']
    final_pages[final_pages.index('finished')] = 'windoesnotmigrate@result'  # replaces finished: result page has restart button
    pages[pages.index('welcome')] = 'welcomeq'   # one start page: logo, short text, language (iso/branding/welcomeq.qml)
    # The finalizer has initialized the target keyring before offline app installation.
    insert_post_user_jobs(execution)
    for name in needed:
        p = modules / name / f'{name}.conf'
        if p.exists(): shutil.copy2(p, cal / 'modules' / p.name)
    def cfg(name, data): write(cal / 'modules' / name, yaml.safe_dump(data, sort_keys=False))
    write(cal / 'settings.conf', yaml.safe_dump(settings, sort_keys=False))
    partition=yaml.safe_load((modules/'partition/partition.conf').read_text())
    # Keep both kernels/initramfs on FAT. GRUB 2.16 in the tested target cannot
    # read these identical kernels reliably from Btrfs (premature end of file).
    partition.update(efiSystemPartition='/boot',efiSystemPartitionSize='1024M',availableFileSystemTypes=['btrfs'])  # one entry = no filesystem box; BIOS gets ext4 (patch-calamares-bios-fs.py), others only via manual partitioning
    partition.pop('bootloaderOverrides',None)
    cfg('partition.conf',partition)
    # Btrfs compression runs on the installing machine's CPU for every copied file. zstd level 3 (the
    # default for HDD/SSD) made a 2010 dual core copy at about 8 MB/s; level 1 is what NVMe already uses.
    mount_conf = cal / 'modules' / 'mount.conf'
    mount_text = mount_conf.read_text()
    light = mount_text.replace('hddOptions: [ compress=zstd ]', 'hddOptions: [ compress=zstd:1 ]').replace('ssdOptions: [ compress=zstd ]', 'ssdOptions: [ compress=zstd:1 ]')
    assert light != mount_text, 'mount.conf no longer has the zstd defaults to lighten'
    # Windows mode's disk in its own subvolume (as Wild OS does): system states neither keep nor roll it back.
    anchor = '    - mountPoint: /var/log\n      subvolume: /@log\n'
    assert anchor in light, 'mount.conf no longer lists the /var/log subvolume'
    light = light.replace(anchor, anchor + '    - mountPoint: /var/lib/windoesnot/winmode\n      subvolume: /@winmode\n'
                          '    - mountPoint: /var/lib/libvirt\n      subvolume: /@libvirt\n')
    mount_conf.write_text(light)
    users=yaml.safe_load((modules/'users/users.conf').read_text())
    # Upstream suggests "cachyos-${cpu}"; derive a branded name from the user's first name.
    users['hostname']['template']='${first}-windoesnot'
    # Gamepad access (windoesnot-controller): udev gives the device nodes to this group; created by the package's sysusers file
    users['defaultGroups'].append({'name': 'dstx', 'must_exist': False, 'system': True})
    cfg('users.conf',users)
    cfg('windoesnotboot.conf', {})
    for stage in ['preflight','guard','install','finish']:
        cfg('windoesnotbootreuse-'+stage+'.conf', {'stage':stage})
    cfg('windoesnotapps.conf', {'catalog':'/usr/share/windoesnot/iso/software/catalog.json', 'mode':'offline'})
    cfg('windoesnotmigrate.conf', {'mode':'offline'})
    cfg('windoesnotmigrate-result.conf', {'mode':'result'})
    for job in ['windoesnotprepare','windoesnotsystem','windoesnotapps_install','windoesnotlivedata','windoesnotmigrate_guard','windoesnotmigrate_install','windoesnotfinish']:
        cfg(job + '.conf', {'mode':'offline'})
    locale=yaml.safe_load((modules/'locale/locale.conf').read_text())
    locale['geoip']={'style':'none'}
    locale['useSystemTimezone']=True
    cfg('locale.conf',locale)
    cfg('displaymanager.conf', {'displaymanagers':['sddm'], 'sysconfigSetup':False, 'sddm':{'configuration_file':'/etc/sddm.conf'}})
    cfg('shellprocess-preparetarget.conf', {'dontChroot':False,'timeout':30,'script':['/usr/share/windoesnot/iso/prepare-target.sh']})
    cfg('shellprocess-prepartition.conf', {'dontChroot':True,'timeout':30,'script':['/usr/share/windoesnot/iso/pre-partition-cleanup.sh']})
    cfg('shellprocess.conf', {'dontChroot':False,'timeout':120,'script':[{'command':'/usr/share/windoesnot/iso/finalize-install.sh "${USER}"','timeout':120}]})
    cfg('services-systemd.conf', {'units':[{'name':n,'action':'enable','mandatory':False} for n in ['NetworkManager','bluetooth','systemd-timesyncd','fstrim.timer','vmtoolsd','vmware-vmblock-fuse','windoesnot-flathub-appstream.timer','sddm']]})
    cfg('initcpiocfg.conf', {'useSystemdHook':True,'source':'/etc/mkinitcpio-windoesnot.conf','hooks':{'append':['windoesnot-boot-errors'],'remove':['archiso','archiso_loop_mnt','archiso_pxe_common','archiso_pxe_nbd','archiso_pxe_http','archiso_pxe_nfs']}})
    cfg('initcpio.conf', {'kernel':'all','be_unsafe':False})
    unpack = yaml.safe_load((modules / 'unpackfs/unpackfs.conf').read_text())
    unpack['unpack'].append({'source':'/run/archiso/bootmnt/arch/boot/x86_64/vmlinuz-linux-cachyos-lts','sourcefs':'file','destination':'/boot/vmlinuz-linux-cachyos-lts'})
    cfg('unpackfs.conf', unpack)
    boot = yaml.safe_load((modules / 'bootloader/bootloader.conf').read_text())
    boot['efiBootLoaderVar']='windoesnotBootInstall'
    boot.update(efiBootLoader='grub',efiBootloaderId='WinDoesNot',installEFIFallback=True)
    boot['kernelParams']=[p for p in KERNEL_PARAMS if p!='splash']  # Upstream adds splash when Plymouth is present.
    boot.pop('limineSplashLogo',None)
    cfg('bootloader.conf', boot)
    grub = yaml.safe_load((modules / 'grubcfg/grubcfg.conf').read_text())
    grub['kernel_params']=[p for p in KERNEL_PARAMS if p!='splash']+['nowatchdog','nvme_load=YES']
    grub['defaults'].update(GRUB_THEME='/boot/grub/themes/windoesnot/theme.txt',GRUB_DISABLE_BOOTNEXT=True)
    cfg('grubcfg.conf',grub)
    welcome = yaml.safe_load((modules / 'welcome/welcome.conf').read_text()); welcome['requirements']['requiredStorage']=30;welcome['requirements']['requiredRam']=3
    welcome['requirements']['check']=[x for x in welcome['requirements']['check'] if x!='internet']
    welcome['requirements']['required']=[x for x in welcome['requirements']['required'] if x!='internet'];welcome['geoip']={'style':'none'}
    cfg('welcome.conf', welcome)
    cfg('welcomeq.conf', {**welcome, 'qmlSearch': 'both'})
    # Online downloads the exact ISO package snapshot; no rolling partial upgrade.
    online = cal / 'online'
    online.mkdir()
    (online / 'qml').symlink_to('/usr/share/calamares/qml',target_is_directory=True)
    (online / 'branding').symlink_to('../branding',target_is_directory=True)
    shutil.copytree(cal / 'modules', online / 'modules')
    write(online / 'settings.conf',yaml.safe_dump(settings,sort_keys=False))
    for job in ['windoesnotprepare','windoesnotsystem','windoesnotapps_install','windoesnotlivedata','windoesnotmigrate_guard','windoesnotmigrate_install','windoesnotfinish','windoesnotapps','windoesnotmigrate']:
        config=yaml.safe_load((online / 'modules' / (job+'.conf')).read_text())
        config['mode']='online'
        write(online / 'modules' / (job+'.conf'),yaml.safe_dump(config,sort_keys=False))
    welcome['requirements']['check']=list(dict.fromkeys(welcome['requirements']['check']+['internet']))
    welcome['requirements']['required']=list(dict.fromkeys(welcome['requirements']['required']+['internet']))
    write(online / 'modules/welcome.conf',yaml.safe_dump(welcome,sort_keys=False))
    write(online / 'modules/welcomeq.conf',yaml.safe_dump({**welcome, 'qmlSearch': 'both'},sort_keys=False))
    shutil.copy2(ROOT / 'iso/customize-image.sh', a / 'root/customize_airootfs.sh')
    # mkarchiso applies these modes even when copied from a normal user's checkout.
    p=profile/'profiledef.sh'; t=p.read_text().replace('iso_name="cachyos"','iso_name="windoesnot"').replace('COS_','WDN_').replace('iso_publisher="CachyOS <https://cachyos.org>"','iso_publisher="WinDoesNot"').replace('iso_application="CachyOS Live/Rescue DVD"','iso_application="WinDoesNot Hyprland Live and Offline Installer"').replace("airootfs_image_tool_options=('-comp' 'xz' '-Xbcj' 'x86' '-b' '1M' '-Xdict-size' '1M')", "airootfs_image_tool_options=('-comp' 'zstd' '-Xcompression-level' '8' '-b' '1M')")
    t=t.replace('iso_version="$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y.%m.%d)"', 'iso_version="$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y.%m.%d)-' + args.language + '"')
    t+='\nfile_permissions["/root/customize_airootfs.sh"]="0:0:755"\n'
    t+='file_permissions["/usr/lib/windoesnot/boot-error"]="0:0:755"\n'
    t+='file_permissions["/usr/lib/os-probes/55windoesnot-btrfs"]="0:0:755"\n'
    for f in [a/'usr/local/bin/windoesnot-installer',a/'etc/skel/Desktop/windoesnot-installer.desktop',payload/'iso/finalize-install.sh',payload/'iso/prepare-target.sh',payload/'iso/pre-partition-cleanup.sh',payload/'tools/build-components.sh']:
        t+=f'file_permissions["/{f.relative_to(a)}"]="0:0:755"\n'
    for f in payload.rglob('*'):
        if f.is_file() and f.stat().st_mode & 0o111:
            t+=f'file_permissions["/{f.relative_to(a)}"]="0:0:755"\n'
    p.write_text(t)
    # Build dependency resolution uses an independent DB, generic x86-64 repos.
    conf=(profile/'pacman.conf').read_text().replace('Include = /etc/pacman.d/mirrorlist','Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch')
    write(profile/'pacman.conf',conf)
    write(a/'etc/pacman.conf',conf)
    # Live pacman-init imports all keyrings; the installation target imports
    # this one explicitly after unpackfs copies the immutable image.
    key_source = ROOT / 'packaging/release-key/RELEASE-KEY.asc'
    fingerprint = (ROOT / 'packaging/release-key/RELEASE-KEY.fingerprint').read_text().strip()
    key_listing = subprocess.check_output(['gpg', '--batch', '--with-colons', '--show-keys', str(key_source)], text=True)
    primary = next(line.split(':')[9] for line in key_listing.splitlines() if line.startswith('fpr:'))
    if primary != fingerprint or fingerprint != 'ED9530A990C6D39EB7D4BA8F9BDCA578FBF1DDB0':
        raise SystemExit('WinDoesNot release key fingerprint mismatch')
    keyrings = a / 'usr/share/pacman/keyrings'
    keyrings.mkdir(parents=True, exist_ok=True)
    subprocess.run(['gpg', '--batch', '--yes', '--dearmor', '--output', str(keyrings / 'windoesnot.gpg'), str(key_source)], check=True)
    write(keyrings / 'windoesnot-trusted', fingerprint + ':4:\n')
    for f in (profile/'grub').rglob('*.cfg') if (profile/'grub').exists() else []:
        menu=f.read_text().replace('CachyOS','WinDoesNot').replace('CACHYOS_VERSION="GIT"',f'CACHYOS_VERSION="{args.version}"').replace('copytoram=auto','copytoram=n').replace('nvme_load=yes','nvme_load=yes console=tty0 console=ttyS0,115200n8')
        if args.language == 'de':
            for english,german in {'Welcome to WinDoesNot':'Willkommen bei WinDoesNot', 'Legacy Hardware (GPU nomodeset)':'Ältere Hardware (GPU nomodeset)', 'Run Memtest86+ (RAM test)':'Memtest86+ starten (RAM-Test)', 'UEFI Firmware Settings':'UEFI-Firmware-Einstellungen', 'System shutdown':'System ausschalten', 'System restart':'System neu starten', 'System shutting down...':'System wird ausgeschaltet...', 'System rebooting...':'System wird neu gestartet...'}.items():
                menu=menu.replace(english,german)
        f.write_text(menu)
    # Brand only the generated image, leaving upstream and the host bootloader alone.
    theme = profile / 'grub/themes/windoesnot'
    shutil.copytree(ROOT / 'desktop/share/grub/themes/windoesnot', theme)
    boot_cfg = profile / 'grub/grub.cfg'
    boot_cfg.write_text(grub_modes(boot_cfg.read_text(), args.language).replace('set gfxmode="auto"', 'set gfxmode="1280x800,1024x768,800x600,auto"').replace('    terminal_output gfxterm', '    terminal_output gfxterm\n    insmod png\n    insmod gfxmenu\n    if [ -f "(${root})/boot/grub/themes/windoesnot/theme.txt" ]; then\n        set theme="(${root})/boot/grub/themes/windoesnot/theme.txt"\n    fi'))
    # Upstream's grubcfg defaults are absent from the offline sequence: keep stable before LTS
    # and detect Windows via os-prober. GRUB 2.16 BootNext would list PXE/HTTP/shell entries.
    write(a / 'etc/default/grub.d/90-windoesnot.cfg', 'GRUB_DISTRIBUTOR="WinDoesNot"\nGRUB_THEME="/boot/grub/themes/windoesnot/theme.txt"\nGRUB_TOP_LEVEL="/boot/vmlinuz-linux-cachyos"\nGRUB_DISABLE_OS_PROBER=false\nGRUB_DISABLE_BOOTNEXT=true\n')
    # BIOS vesamenu needs a flattened 640x480 background. Render the supplied
    # PNG through an SVG layout; never stretch the wordmark with the screen.
    import base64
    png = base64.b64encode((brand / 'windoesnot-logo-hell.png').read_bytes()).decode()
    svg = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="640" height="480"><rect width="640" height="480" fill="#141414"/><image x="80" y="28" width="480" height="90" preserveAspectRatio="xMidYMid meet" xlink:href="data:image/png;base64,' + png + '"/></svg>'
    subprocess.run(['rsvg-convert', '-o', str(profile / 'syslinux/splash.png')], input=svg.encode(), check=True)
    for cfg_path in (profile / 'syslinux').glob('*.cfg'):
        menu = cfg_path.read_text().replace('CachyOS', 'WinDoesNot').replace('#9033ccff', '#fffe6f2d')
        if args.language == 'de':
            for english, german in {'Boot the WinDoesNot install medium on BIOS.':'WinDoesNot-Installationsmedium im BIOS-Modus starten.', 'Boot the WinDoesNot install medium on Bios in fallback mode':'WinDoesNot-Installationsmedium im BIOS-Ersatzmodus starten.', 'Boot the WinDoesNot install medium using':'WinDoesNot-Installationsmedium starten mit', 'Boot the WinDoesNot live medium using':'WinDoesNot-Live-System starten mit', 'It allows you to install WinDoesNot or perform system maintenance.':'Damit kannst du WinDoesNot installieren oder das System warten.', 'WinDoesNot default':'WinDoesNot Standard', 'WinDoesNot install medium':'WinDoesNot-Installationsmedium', 'Boot an existing operating system.':'Vorhandenes Betriebssystem starten.', 'Press TAB to edit the disk and partition number to boot.':'Mit TAB kannst du Laufwerk und Partition ändern.', 'Reboot computer.':'Computer neu starten.', 'Power off computer.':'Computer ausschalten.', "The computer's firmware must support APM.":'Die Firmware muss APM unterstützen.', 'Boot existing OS':'Vorhandenes Betriebssystem starten', 'Run Memtest86+ (RAM test)':'Memtest86+ starten (RAM-Test)', 'Hardware Information (HDT)':'Hardwareinformationen (HDT)', 'Reboot':'Neustarten', 'Power Off':'Ausschalten', 'Fallback':'Ersatzmodus'}.items():
                menu = menu.replace(english, german)
        cfg_path.write_text(menu)
    bios=profile/'syslinux/archiso_sys-linux.cfg'
    bios.write_text(syslinux_modes(bios.read_text(), args.language))
    bios=profile/'syslinux/archiso_sys.cfg'
    bios.write_text(bios.read_text().replace('DEFAULT arch64','DEFAULT wdn-offline'))
    for entry in (profile/'efiboot/loader/entries').glob('*.conf'):
        menu = entry.read_text().replace('CachyOS', 'WinDoesNot')
        if args.language == 'de':
            menu = menu.replace('Legacy Hardware Fallback', 'Ältere Hardware, Ersatzmodus').replace('UEFI Default', 'UEFI-Standard')
        entry.write_text(menu)
    # Boot entry that opens the list of restore points found on the disks (all three live boot menus).
    (profile/'grub/grub.cfg').write_text(grub_recovery((profile/'grub/grub.cfg').read_text(), args.language))
    (profile/'syslinux/archiso_sys-linux.cfg').write_text(syslinux_recovery((profile/'syslinux/archiso_sys-linux.cfg').read_text(), args.language))
    efi_recovery(profile/'efiboot/loader/entries', args.language)
    # The UEFI menu (systemd-boot entries) must be quiet too: real UEFI machines boot through it, not through GRUB.
    for directory,pattern,files in [('grub',r'^(\s*linux )(.*)$','*.cfg'),('syslinux',r'^(APPEND )(.*)$','*.cfg'),('efiboot/loader/entries',r'^(options )(.*)$','*.conf')]:
        for menu in (profile/directory).glob(files):
            menu.write_text(re.sub(pattern,lambda match:match.group(1)+quiet_commandline(match.group(2)),menu.read_text(),flags=re.M))
    report={'sources':pins,'store':store,'removed_packages':sorted(DROP),'added_packages':sorted((ROOT/'iso/packages-extra.txt').read_text().split()),'build_only_packages':sorted(BUILD_ONLY),'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'overlays':{},'boot_splash':{'kernel_parameters':KERNEL_PARAMS,'source_sha256':{str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in [ROOT/'iso/boot_splash.py',*sorted((ROOT/'iso/boot-splash').iterdir())] if path.is_file()}}}
    for f in (payload/'iso/calamares').rglob('*'):
        if f.is_file():report['overlays'][str(f.relative_to(a))]=hashlib.sha256(f.read_bytes()).hexdigest()
    write(profile/'PATCH-MANIFEST.json',json.dumps(report,indent=2)+'\n')
    subprocess.run(['python3',str(ROOT/'tools/check-profile.py'),str(profile)],check=True)
    print(profile)

if __name__=='__main__': main()
