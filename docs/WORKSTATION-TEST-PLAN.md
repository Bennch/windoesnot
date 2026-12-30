# Workstation test plan (branch `claude/bold-carson-44sqx9`)

Everything below was written and unit-tested **offline** in a container without KVM, quickshell or a real boot.
Nothing here has run on real hardware. Build the ISO, then work through the list; report failures per item.

## Build and baseline
- Build the ISO (`--language en` and `de`), boot it in a UEFI KVM VM, install once per bootloader.
- Run `python3 tools/run-offline-tests.py` with all tools installed (quickshell, qmllint, magick, rsvg-convert, gi). Red on a bare container: ~89 tests for missing tools only.
- `tools/vm-test/run-matrix.py --list`, then `--dry-run`, then the 6 smoke cases (`tests/cases/install.json`). The OCR labels for mode/filesystem/encrypt are guesses: exit 4 = label not found (skipped, fix the label). Use a short checkout path (Unix socket limit 107 bytes). Windows cases need `--windows-golden`.

## Settings > Akku & Energie (PowerCategory.qml, never rendered)
- Sections in order: Battery, Profile, Idle and lock, Lid and power button, Battery alerts (only with a battery), Hibernation.
- Idle: new user gets `~/.config/hypr/hypridle.conf` via `windoesnot-initialize --adopt-system`; existing user sees the "turn on recommended" button. Check `windoesnot-idle run` starts one hypridle only, dim/lock/screen-off/suspend timings (battery 3/5/6/15, AC 5/10/11/never), inhibitors (video), `loginctl lock-session` runs the lock, lock before suspend.
- Verify `hl.dsp.dpms` exists in this Hyprland (hypr_bridge.py `dpms`), `brightnessctl` is installed (not in package depends!).
- Lid/power button: fresh install copies `/usr/share/windoesnot/logind/50-windoesnot-lid.conf` to /etc; existing system shows systemd defaults. `power-policy-set` writes `/etc/systemd/logind.conf.d/60-windoesnot-user.conf` + HUP logind. "Ask me" uses `XF86PowerOff` -> `windoesnot-power-key`. Test lid with external monitor (internal panel intentionally NOT disabled yet).
- Battery alerts: `windoesnot-battery-watch` (20/10/5 %, countdown, cancel on charger, `upower -i` field names, swaync `notify-send -p/-r` replacement). Critical action only runs if `/etc/windoesnot/battery-critical` exists. UPower acts at 3 %.
- Hibernation (opt-in): enable on Btrfs (@swap subvolume at /swap, check snapshots/restore still work) and ext4, with and without LUKS; swapfile pri=0 next to zram; `systemctl can-hibernate`; resume end to end on UEFI (HibernateLocation EFI var, systemd initramfs hook). BIOS/non-systemd initramfs must only report the limitation. Does Secure Boot lockdown block hibernation?
- Power menu shows "Hibernate" only when available.

## Settings > Sicherheit
- Rows: secure_boot (now `info` when off: check overall traffic light), fingerprint, dns, screen_lock (no button yet), Schutzstufe card (standard/strict/maximum).
- Secure Boot wizard (SecurityCenterCategory.qml): needs OVMF **secboot** with empty var store (Setup Mode). Steps create-keys, enroll-keys (`--microsoft`), sign-all, verify; reboot with SB on; kernel update must be re-signed by `zz-sbctl.hook`; boot a restore point (kexec copies under `<ESP>/windoesnot-restore/`). Check real `sbctl status/verify --json` shapes (parsers were written against recorded shapes). Existing key sets (CachyOS eac-setup) must never be overwritten. NVIDIA DKMS under lockdown: untested. BitLocker: lowest priority.
- Installer notice when Secure Boot is on (BootSelectionWidget.cpp, C++ rebuild needed).

## Account, SDDM, DNS
- Fingerprint card (Konto): PAM edits for sudo/lock/login, `FingerprintHint` in SDDM theme.conf.user; needs a reader.
- SDDM themes `windoesnot` and `silentsddm`: `sddm-greeter-qt6 --test-mode` (wrong-password shake, caps lock, layout switch, user chips, power menu, hibernate entry). `test-sddm-silentsddm-theme.py` is red with qmllint on main too (15 vs 17 warnings).
- DNS: `iso/configure-dns.sh` runs only at finalize on the installed system (resolved stub link, NM dns=systemd-resolved). The DNS page lives in `windoesnot-network` branch `claude/dns-privacy-page` (not merged; `sources.json` pin not updated; known byte-order bug in `set_custom_ipv4_dns_for_connection`).

## Rescue (docs/RESCUE-AUDIT.md)
- GRUB boot counter (UEFI and BIOS): after 3 unblessed boots default becomes recovery/LTS; `windoesnot-boot-health` resets after login. Armed only by installation.finish; opt-out `/etc/windoesnot/boot-recovery.disabled`. Check `grub-editenv`/`save_env` on our layout and the LTS menu id (`gnulinux-advanced-...`). systemd-boot counting must be unchanged (`test-boot-counting.py`). Limine/rEFInd: no counter possible.
- Recovery screen "Rescue tools" (More options): diagnose, repair boot (chroot: bootctl/grub-install/efibootmgr), reset password, rescue files, emergency terminal (hides the screen). Note: the installed "WinDoesNot Recovery" entry is the CachyOS UKI, not our screen.

## Not done / decisions pending
- MOK/shim anchor and its explanation page (`enroll-mok` returns not-implemented); installer-time auto Secure Boot.
- Items 5-10 of docs/LAPTOP-AUDIT.md (touchpad, hybrid GPU, Fn keys/OSD, display mirroring, airplane mode, timezone/RTC).
- i18n beyond de/en (es, fr, ru, pt-BR) postponed.
