# How WinDoesNot differs from stock CachyOS

Status: written from reading this repository (state of the working tree at the time of writing), not from memory
and not from a running image. Tags: **[code]** = read in our tree, **[assumed]** = follows from how the base
normally behaves but was not checked against a built image, **[untested]** = not run. The CachyOS side is described
only as far as our code references it; the live ISO profile and Calamares are fetched at the commits pinned in
`sources.json` and are not stored here (`upstream/` is not part of this tree). Section 11 shows how to check each
claim yourself.

## 1. Short version

- Base: the CachyOS live ISO profile and CachyOS' Calamares fork, pinned in `sources.json` and modified when the profile is generated (`tools/prepare-profile.py`). Kernels, repositories, `cachyos-settings`, `chwd` and the recovery image are CachyOS' own. **[code]**
- Desktop: KDE Plasma and its apps are removed; Hyprland with our Quickshell shell, a Windows-like start menu, taskbar and settings app replaces them. **[code]**
- Installer: same Calamares, plus our own modules (boot choices, app selection, Windows migration, system detection), patches to the generated copy, German translations, and btrfs-only defaults with a FAT `/boot` for all four bootloaders. **[code]**
- Own packages: `windoesnot-*`, built from this repository and from pinned forks. **[code]**
- Not changed on purpose: kernel, CPU-optimised repositories, mirror ranking, performance tuning in `cachyos-settings`. **[code]**/**[assumed]**

## 2. Packages added

`iso/packages-extra.txt` (203 lines) is merged into the profile package list after the removals, so a name in both lists stays installed (`prepare-profile.py:204-206`: `packages -= DROP`, then `|= extra`). **[code]** Grouped by purpose (some names appear in the list for the image build, see `iso/packages-build-only.txt` for what is removed again):

| Purpose | Packages |
|---|---|
| Compositor and shell | `hyprland`, `quickshell`, `swaybg`, `hyprpicker`, `hyprlock`, `hypridle`, `hyprsunset`, `hyprshot`, `squeekboard`, `xdg-desktop-portal-hyprland`, `xdg-desktop-portal-gtk`, `gtk4-layer-shell`, `swaync`, `cava` |
| Terminals and shells | `ghostty`, `ghostty-terminfo`, `foot`, `bash`, `fish`, `zsh`, `qtermwidget` |
| Files and everyday apps | `nautilus`, `nautilus-python`, `sushi`, `gnome-text-editor`, `gnome-calculator`, `gnome-system-monitor`, `gnome-disk-utility`, `gnome-logs`, `gnome-power-manager`, `papers`, `localsend`, `fastfetch`, `fd`, `imagemagick` |
| Qt/KDE libraries for our shell and apps | `qt6-5compat`, `qt6-svg`, `qt6-multimedia`, `qt6-multimedia-ffmpeg`, `qt6-virtualkeyboard`, `qt6-imageformats`, `qt6-wayland`, `qt6-declarative`, `qt6-tools`, `qt6-base`, `qt6-graphs`, `qt6-shadertools`, `syntax-highlighting`, `kcolorscheme`, `kirigami`, `kirigami-addons`, `kiconthemes`, `kconfigwidgets`, `qqc2-desktop-style`, `breeze-icons` |
| GTK/theming | `gtk4`, `libadwaita`, `adw-gtk-theme`, `papirus-icon-theme`, `ttf-jetbrains-mono-nerd`, `ttf-nerd-fonts-symbols`, `noto-fonts-emoji` |
| Login, boot splash | `sddm`, `plymouth`, `xorg-server`, `xorg-xauth`, `xorg-xrandr`, `xorg-xsetroot` (SDDM runs on X11 in the live image, see section 5) |
| Network, Bluetooth, sharing | `bluez`, `bluez-utils`, `bluez-obex`, `blueman`, `nm-connection-editor`, `network-manager-applet`, `samba`, `cifs-utils`, `avahi`, `nss-mdns`, `gvfs-smb`, `gvfs-dnssd`, `gvfs-wsdd`, `gvfs-mtp`, `ufw`, `cups`, `cups-filters` |
| Audio and effects (for our Audio app) | `pavucontrol`, `pipewire-pulse`, `pipewire-audio`, `lilv`, `lsp-plugins-lv2`, `calf`, `ladspa`, `zita-convolver`, `rnnoise`, `libebur128`, `soundtouch`, `libbs2b`, `speexdsp`, `webrtc-audio-processing`, `libmysofa`, `libsndfile`, `gsl`, `tbb`, `nlohmann-json` |
| Media | `gst-plugins-good`, `gst-plugins-ugly`, `gst-libav`, `gst-plugin-dav1d`, `wf-recorder`, `grim`, `slurp` |
| Clipboard, desktop plumbing | `wl-clipboard`, `wl-clip-persist`, `cliphist`, `xclip`, `wtype`, `python-xlib`, `libnotify`, `libsecret`, `polkit`, `polkit-gnome`, `accountsservice`, `xdg-user-dirs`, `upower`, `power-profiles-daemon`, `ddcutil`, `dbus`, `jq` |
| VM guest integration | `spice-vdagent`, `open-vm-tools` |
| Hardware and drivers | `chwd`, `pciutils`, `usbutils`, `hwdata`, `libdisplay-info`, `vulkan-tools`, `vulkan-headers`, `ocl-icd`, `spirv-tools`, `fwupd`, `efibootmgr` |
| Recovery and backup | `cachyos-recovery`, `kexec-tools`, `restic`, `ntfsprogs`, `libisoburn` |
| Package tooling and store | `flatpak`, `appstream`, `archlinux-appstream-data`, `pacman-contrib`, `cachyos-rate-mirrors` |
| Windows mode | `libvirt`, `qemu-base`, `qemu-img`, `qemu-system-x86`, `qemu-hw-display-virtio-gpu`, `qemu-hw-display-virtio-gpu-pci`, `qemu-hw-usb-host`, `swtpm`, `edk2-ovmf`, `virt-firmware`, `freerdp` |
| Python helpers | `python-gobject`, `python-cairo`, `python-evdev`, `python-requests`, `python-cryptography`, `python-websockets`, `python-yaml`, `python-pillow` |
| Browser language packs | `firefox-i18n-de`, `firefox-i18n-en-us` |
| Build dependencies kept in the image | `cmake`, `ninja`, `make`, `pkgconf`, `binutils`, `wayland-protocols`, `librsvg`, `json-c`, `boost`, `extra-cmake-modules`, `fakeroot`, `zstd`, `mold`, `intltool`, `gettext`, `cjson`, `libgee`, `json-glib`, `libpst` (the hyprland plugins and the embedded terminal are compiled in the image against the exact Hyprland and Qt versions, see README "Building") |

The group assignment is ours; the list itself is `iso/packages-extra.txt`. The bootloader packages (`grub`, `os-prober`, `refind`, `systemd-boot-manager`, `limine`, `limine-mkinitcpio-hook`, `snapper`, `snap-pac`, `grub-btrfs`, `refind-btrfs`, `limine-snapper-sync`, `inotify-tools`) come from `iso/installation.py` (`BOOT_PACKAGES`, `BTRFS_PACKAGES`) and are added to the offline closure. **[code]** Build-only packages (`rust`, `clang`, `mono`, `vala`, `meson`, `nasm`, …) are installed for the image build and removed again by the `tools/build-image-*.sh` scripts (`iso/packages-build-only.txt`). **[code]**

## 3. Packages removed

`iso/packages-remove.txt` (46 lines) is subtracted from the upstream `packages_desktop.x86_64` of the CachyOS live profile. `-zfs` packages and `zfs-utils` are dropped as well (`prepare-profile.py:207`). **[code]**

| Group | Packages |
|---|---|
| KDE Plasma desktop and apps | `plasma-desktop`, `plasma-workspace`, `plasma-login-manager`, `plasma-nm`, `plasma-pa`, `plasma-integration`, `plasma-thunderbolt`, `kde-gtk-config`, `kscreen`, `kinfocenter`, `bluedevil`, `polkit-kde-agent`, `breeze-gtk`, `cachyos-kde-settings`, `dolphin`, `kate`, `kcalc`, `konsole`, `spectacle`, `partitionmanager` |
| CachyOS shell and installer extras | `cachyos-fish-config`, `cachyos-hello`, `cachyos-cli-installer-new`, `cachyos-installer-libs`, `cachy-chroot`, `alacritty`, `imwheel` |
| Rescue and network tools of the live image | `clonezilla`, `partimage`, `partclone`, `ddrescue`, `testdisk`, `gpart`, `darkhttpd`, `cloud-init`, `ndisc6`, `wvdial`, `xl2tpd`, `lynx`, `irssi`, `mc`, `nmap`, `tcpdump` |
| Build-time only | `intltool`, `extra-cmake-modules`, `libpst` |

`intltool`, `extra-cmake-modules` and `libpst` are in both lists, so they stay (the extra list wins). **[code]** Whether removing a package leaves dependants broken is checked by `tools/check-profile.py` at build time and not re-checked here. **[assumed]**

Also stripped from the live image by `prepare-profile.py`: the Plasma login config, `display-manager.service` link, sshd and systemd-networkd autostart links and the time-wait-sync unit, so the live session starts only our own desktop and never waits for NTP. **[code]**

## 4. Defaults changed

| Area | Change | Where |
|---|---|---|
| Kernel command line | quiet boot: `quiet loglevel=3 systemd.show_status=error rd.systemd.show_status=error udev.log_level=3 rd.udev.log_level=3` (plus `splash` for the loaders that accept it; GRUB also gets `nowatchdog nvme_load=YES`) | `iso/boot_splash.py:8`, `prepare-profile.py:397-401` **[code]** |
| Hardening (sysctl) | Three levels shipped as `/usr/share/windoesnot/hardening/{standard,strict,maximum}.conf`; installed as `/etc/sysctl.d/99-windoesnot-hardening.conf` **only when the user picks a level** in Settings > Security. No level is applied by the installer; "default" means the CachyOS and kernel defaults. Performance keys stay with `cachyos-settings` | `desktop/lib/windoesnot/hardening.py`; no reference in `iso/*.sh` **[code]** |
| Firewall | Installed systems get our nftables firewall (`windoesnot-firewall`, table `inet windoesnot`) enabled and `ufw` disabled; if that helper is absent the code falls back to enabling `ufw` with only 5353/udp opened. In the live image `ufw` is disabled | `iso/finalize-install.sh:50-66`, `iso/customize-image.sh:104` **[code]** |
| NetworkManager | Drop-in `91-windoesnot-dns.conf`: `dns=systemd-resolved`, installed once on installed systems only; plus `mdns=0` default for new connection profiles | `iso/config/NetworkManager/conf.d/`, `iso/configure-dns.sh` **[code]** |
| systemd-resolved | Enabled on installed systems; `/etc/resolv.conf` linked to the stub; `MulticastDNS=no` (Avahi is the only mDNS responder); DNS over TLS per connection from our Network app | `iso/configure-dns.sh`, `iso/configure-mdns.sh`, `iso/config/resolved.conf.d/` **[code]** |
| Services | See section 7 | |
| SDDM | Live image: `/etc/sddm.conf.d/windoesnot.conf` with theme `windoesnot`, X11 greeter, autologin session `windoesnot.desktop`; installed system: the stray upstream `[Autologin]` section is removed, last session and user are preset; drop-ins pass the system locale to the greeter and apply lite mode. Two themes are shipped: `windoesnot` (based on thyx) and `silentsddm` | `prepare-profile.py:278`, `iso/finalize-install.sh`, `desktop/share/systemd/system/sddm.service.d/`, `desktop/share/sddm/themes/` **[code]** |
| Plymouth and boot errors | Our `windoesnot` plymouth theme, a `windoesnot-boot-errors` initramfs hook (error console opens automatically or with Esc), `mkinitcpio` source file with the systemd-based hooks | `iso/boot-splash/`, `iso/boot_splash.py`, `prepare-profile.py:291,389` **[code]** |
| Boot counting and fallback | Boot health service blesses a counted boot after a stable login; pacman hooks guard the boot entries; recovery boot entries for all four loaders | `desktop/share/systemd/system/windoesnot-boot-health.service`, `desktop/share/libalpm/hooks/`, `iso/recovery_entries.py` **[code]** |
| Bootloader themes | GRUB theme `windoesnot`; rEFInd theme (icons, fonts, selection graphics); Limine background; systemd-boot has no theme | `desktop/share/grub/themes/`, `iso/bootloader-themes/` **[code]** |
| Bootloader German translations | systemd-boot, rEFInd and Limine are rebuilt with reviewed German/English text arrays (GRUB uses its own gettext catalogs); the language follows `/etc/locale.conf` | `iso/boot-language/`, `tools/patch-boot-language.py`, package `windoesnot-boot-language` **[code]** |
| Btrfs layout | Installer offers Btrfs only (BIOS: ext4), compression `zstd:1` instead of `zstd`, extra subvolumes `@winmode` and `@libvirt`; snapper with limited timeline (5 daily, 20 numbered) and restore-point boot entries per loader | `prepare-profile.py:351-365,397-401`, `iso/installation.py` **[code]** |
| Partition layout | `/boot` is the 1024 MB FAT ESP for every loader (kernels on FAT) | `prepare-profile.py:351` **[code]** |
| Hostname | `<first name>-windoesnot` (upstream suggests `cachyos-<cpu>`); live hostname `windoesnot-live` | `prepare-profile.py:368,243` **[code]** |
| Passwordless admin | Only the live account (`liveuser`); the installer removes the wheel NOPASSWD rule and writes an ordinary `%wheel` rule | `prepare-profile.py:263`, `iso/finalize-install.sh` **[code]** |
| Flatpak | Flathub as system remote from the first start, plus a timer that fetches its catalogue when online | `iso/flatpak/` **[code]** |
| Welcome requirements | Calamares no longer requires an internet connection for the offline install; RAM 3 GB, storage 30 GB | `prepare-profile.py:404` **[code]** |
| Boot menu names | Live ISO boot entries renamed to WinDoesNot with explicit installer modes for UEFI GRUB and BIOS syslinux; BIOS GRUB, language variants | `tools/live_boot_menu.py` **[code]** |
| Image identity | `iso_name`, publisher, application name, version suffix with the live language; zstd level 8 squashfs instead of upstream's xz | `prepare-profile.py:426-428` **[code]** |

## 5. Installer (Calamares)

- Based on `cachyos-calamares` at the pinned commit. Our own modules live in `iso/modules/` and are copied into a build copy only: `windoesnotprepare`, `windoesnotsystem`, `windoesnotboot` (boot-menu choice page), `windoesnotbootreuse` (re-use an existing Windows boot menu, four stages), `windoesnotapps` / `windoesnotapps_install` (app selection from `iso/software/catalog.json`), `windoesnotmigrate`, `windoesnotmigrate_guard`, `windoesnotmigrate_install` (Windows migration), `windoesnotlivedata`, `windoesnotfinish`. **[code]**
- Sequence changes: `zfs`, `zfshostid`, `packages@offline` and `shellprocess@before` removed; our jobs inserted before `initcpiocfg`, `partition`, `unpackfs` and `bootloader`; `welcome` replaced by `welcomeq`; the last page `finished` replaced by our result page with restart button. **[code]**
- Patches applied to the generated copy (never to upstream), each in `tools/`: `patch-calamares-bootloader.py`, `-devices.py` (internal disks listed and preselected before USB), `-kpmcore.py` (filesystem names with kpmcore 26.12), `-bios-fs.py` (no Btrfs root on BIOS), `-snapshot-warning.py` (warn once when the root is not Btrfs), plus `-partition.py` (an obvious "install alongside" choice) and `-language.py` (reviewed German catalog overrides). **[code]** The last two are applied by `tools/build-calamares.sh:8-9`, not by `prepare-profile.py`. **[code]**
- Branding: `windoesnot` replaces `cachyos` (logo, colours, slideshow, welcome QML, German overrides in `iso/calamares/de-overrides.json`). **[code]**
- Settings: single-entry filesystem list (no filesystem box), `bootloader.conf` with `efiBootLoader: grub`, `installEFIFallback: true`, `efiBootloaderId: WinDoesNot`, our kernel parameters; users module adds the `dstx` system group for the gamepad daemon; `locale` without GeoIP; displaymanager `sddm`; systemd units enabled by `services-systemd`. **[code]**
- Online mode installs the exact ISO package snapshot (`mode: online` configs under `iso/calamares/online/` of the profile) instead of a rolling partial upgrade. **[code]**
- Live ISO profile patches: `packages_desktop.x86_64` filtered as in sections 2 and 3, other `packages_*.x86_64` deleted, `profiledef.sh` rewritten, `customize_airootfs.sh` replaced by `iso/customize-image.sh`, upstream `pacman.conf` mirrorlist lines replaced by a fixed mirror (build dependency resolution only). **[code]**

## 6. Own packages

Built from `packaging/PKGBUILD.in` and from pinned forks (`sources.json`). The split package `windoesnot` yields four packages: `windoesnot-desktop`, `windoesnot-tools`, `windoesnot-plugins` (hyprbars, hyprdrag, built against the image's Hyprland) and `windoesnot-components`. **[code]** Separate packages, each with its own build script or PKGBUILD:

| Package | Source |
|---|---|
| `windoesnot-quickshell` | `packaging/quickshell/` (Quickshell 0.3.2 unmodified source built in the image) |
| `windoesnot-nautilus` | `packaging/nautilus/` (Nautilus 51.1 with 13 patch files: This PC view, sidebar, start page, screenshots, network locations) |
| `windoesnot-boot-language` | `packaging/boot-language/` (translated systemd-boot, rEFInd, Limine) |
| `windoesnot-winmode` | `winmode/` (Wild OS port) |
| `windoesnot-store`, `-device-manager`, `-bluetooth`, `-network`, `-audio`, `-graphics`, `-controller` | pinned repositories in `sources.json` (forks of BigLinux driver manager, Overskride, adw-network, Easy Effects, LACT, DSTX) |
| snappy-switcher (patched, vendored) | `desktop/vendor/snappy-switcher/`, `desktop/patches/` |

Licenses and origins: [THIRD-PARTY.md](../THIRD-PARTY.md). Source locations for a release: the generated `SOURCE-OFFER.md`. **[code]** The package names above were taken from the build scripts' references; the exact `pkgname` of each is in its build script or PKGBUILD. **[assumed]**

## 7. Services enabled

| Where | Enabled | Disabled |
|---|---|---|
| Live image (`iso/customize-image.sh`) | `getty@tty1` (autologin liveuser, our session), `windoesnot-live-language`, `windoesnot-old-gpu`, `windoesnot-super-tap@liveuser`, `windoesnot-flathub-appstream.timer`, `dstx-daemon`, `dstx-dbus`, libvirt sockets (`virtqemud`, `virtnetworkd`, `virtstoraged`, `virtnodedevd`, `virtlogd`), `vmtoolsd`, `vmware-vmblock-fuse`, `serial-getty@ttyS0`, `windoesnot-recovery-scan` (enabled by `prepare-profile.py`) | `sddm`, systemd-networkd (+socket, wait-online), `systemd-time-wait-sync`, `ufw` |
| Installed system (Calamares `services-systemd` + `iso/finalize-install.sh`) | `NetworkManager`, `bluetooth`, `systemd-timesyncd`, `fstrim.timer`, `vmtoolsd`, `vmware-vmblock-fuse`, `windoesnot-flathub-appstream.timer`, `sddm`, `getty@tty1`, `windoesnot-boot-health`, `windoesnot-super-tap@<user>`, `windoesnot-firewall` (or `ufw`), `avahi-daemon`, `systemd-resolved`, `windoesnot-old-gpu` stays enabled, default target `graphical`; plus per bootloader `grub-btrfsd`, `limine-snapper-sync`, `refind-btrfs`, `windoesnot-sdboot-snapshots.path` | `windoesnot-live-language`, `pacman-init`, `serial-getty@ttyS0`, systemd-networkd, `systemd-time-wait-sync`, `ufw` when our firewall is present |

All **[code]**; which of these a given install actually ends up with was not observed. **[untested]**

## 8. What we ship in the desktop

- **Hyprland configuration:** `desktop/config/hypr/` (`hyprland.lua`, scripts). Session files `windoesnot.desktop` and `windoesnot-gaming.desktop` in `desktop/share/wayland-sessions/`. **[code]**
- **Quickshell shell:** `desktop/config/quickshell/default/` (taskbar, start menu, search, settings app, widgets, i18n in German and English, snap layouts, overview). **[code]**
- **Compositor extensions:** `hyprbars` (title bars) and `hyprdrag` as plugins, `snappy-switcher` as Alt+Tab, `hyprdesk` for desktop icons, `swaync` notifications. **[code]**
- **Helper programs:** `desktop/bin/windoesnot-*` (67 files in `desktop/bin/`: settings, migrate, capture, backup, update, recovery, accessibility, …) and `desktop/lib/windoesnot/*.py` (hardening, snapshots, recovery, security status, backup, update channel, EAC check, fingerprint, …). **[code]**
- **Apps:** Store, Device Manager, Bluetooth, Network, Audio, Graphics, Controller, Does assistant, Files (patched Nautilus), Windows mode, Finder. **[code]**
- **Branding and themes:** Win11-style icon theme, wallpapers, SDDM themes, GRUB/rEFInd/Limine themes, Plymouth theme, Calamares branding. **[code]**
- **pacman hooks:** boot guard, boot-language rebuild, plugin rebuild after Hyprland updates, snapshot copy for systemd-boot, quiet GRUB, boot entries (`desktop/share/libalpm/hooks/`). **[code]**

## 9. Update channel

`UPDATE-CHANNEL.md`: a signed WinDoesNot repository supplies the four desktop packages and the apps exactly as on the ISO. CachyOS and Arch packages keep coming from their own repositories; a full system upgrade is required so plugins and libraries stay compatible. The channel needs a one-time setup and, per the status table in the README, was checked as an upgrade in a UEFI VM. **[code]** (docs), the public repository availability is outside this tree.

## 10. What stays 100% CachyOS

- **Kernels** `linux-cachyos` and `linux-cachyos-lts` (both required by `tools/check-profile.py` and copied by `unpackfs`), their headers and modules; we apply no kernel patches or configs. **[code]**
- **Repositories, keyring and mirrors** (CPU-level repositories are chosen at install time by `windoesnotsystem`; ranking via `cachyos-rate-mirrors`). **[code]**
- **`cachyos-settings`** (sysctl, udev, zram and scheduler tuning) and the rest of the CachyOS base package set not listed in section 3. **[assumed]** (not in our lists, comes with the upstream profile)
- **`chwd`** hardware detection and driver profiles (we only wrap it in `iso/system_setup.py`). **[code]**
- **`cachyos-recovery`** image (we only add boot entries for it, `iso/recovery_entries.py`). **[code]**
- **Pacman and the AUR flow** (the Store uses them; AUR is off by default). **[code]**
- **Calamares core** and its other modules (partition, users, locale, unpackfs, bootloader, …) except for the patches in section 5. **[code]**

## 11. How to check this yourself

```sh
# Added and removed packages
cat iso/packages-extra.txt iso/packages-remove.txt iso/packages-build-only.txt
comm -12 <(sort -u iso/packages-extra.txt) <(sort -u iso/packages-remove.txt)    # names in both lists

# The merged list of a built profile (after tools/prepare-profile.py or ./build-and-run.sh --build-only)
sort build/*/profile/packages.x86_64 | head
diff <(sort build/*/profile/packages.x86_64) <(sort upstream/cachyos-live-iso/archiso/packages_desktop.x86_64)

# On an installed system: what did we add compared to the pinned CachyOS base?
pacman -Qqe | grep -v '^windoesnot-'            # explicit packages
pacman -Qq | grep '^windoesnot-'                 # our own packages
pacman -Qi windoesnot-desktop                    # version, license, files via pacman -Ql

# Which repository does a package come from?
pacman -Si <package> | grep -E 'Repository|Licenses'

# Defaults we change
git grep -n 'systemctl enable' iso/customize-image.sh iso/finalize-install.sh
ls /etc/NetworkManager/conf.d /etc/sysctl.d /etc/sddm.conf.d /etc/systemd/resolved.conf.d
cat /etc/sysctl.d/99-windoesnot-hardening.conf 2>/dev/null || echo 'no hardening level selected'

# Installer patches
git grep -n 'patch-calamares' tools/prepare-profile.py
ls tools/patch-calamares-*.py iso/modules
python3 tools/check-profile.py <profile dir>

# Pinned upstreams
python3 -c "import json; [print(k, v.get('commit') or v.get('version')) for k, v in json.load(open('sources.json')).items()]"
```
