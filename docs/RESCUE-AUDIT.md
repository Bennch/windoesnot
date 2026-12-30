# Rescue / recovery audit

State of the repository before and after the rescue work (branch `claude/bold-carson-44sqx9` + this change).
Status: **exists** = shipped and tested offline, **partial** = works for some setups only, **missing** = nothing in the repo.
Nothing here was run on real hardware; items that need a real boot are marked *(VM)*.

## 1. Automatic trigger after 3 failed boots

| Bootloader | Before | Now | How / limits |
|---|---|---|---|
| systemd-boot (UEFI) | **exists** | unchanged | `boot_entry_migration.arm_boot_count` renames `linux-cachyos.conf` to `linux-cachyos+3.conf` (fresh installs from `installation.finish`, existing installs from the package hook). systemd-boot decrements the counter; at `+0-N` the entry is skipped and the next sort-key wins: `windoesnot-2-recovery` (the CachyOS recovery UKI), then `windoesnot-3-lts` (uncounted LTS). `windoesnot-boot-health.service` (RequiredBy `boot-complete.target`) only succeeds after 45 s of a stable active Wayland login, so `systemd-bless-boot` blesses the entry. Opt-out `/etc/windoesnot/boot-recovery.disabled`. `windoesnot-boot-fallback-notice` tells the user after an LTS login. Tests: `test-boot-counting.py`. |
| GRUB UEFI | **missing** | **exists** *(VM)* | `iso/grub_boot_count.py` writes `/etc/grub.d/08_windoesnot_bootcount`; the generated GRUB code counts `windoesnot_boot_tries` 0→1→2→3 in grubenv (`save_env`). Menu reached with 3 → default becomes `windoesnot-recovery` (our branded entry from `recovery_entries.py`), else the LTS kernel; the counter restarts at 0. `windoesnot-boot-health` resets it to 0 after the stable login. Opt-out file is honoured when `grub.cfg` is generated (GRUB cannot read `/etc` at boot). Installed only for fresh installs (`installation.finish`); existing GRUB installs are not migrated. |
| GRUB BIOS | **missing** | **exists** *(VM)* | Same script; fallback is the LTS kernel (no recovery UKI on BIOS). The health service unit now runs on BIOS too when the drop-in exists (`ConditionPathExists=|` for EFI or the drop-in). |
| Limine | **missing** | **missing, not possible** | `limine.conf` has `timeout`, `default_entry`, entries and `comment` only: no variables, no counter, no conditional logic, nothing it writes back. A counter needs the bootloader to change state on a boot attempt. |
| rEFInd | **missing** | **missing, not possible** | `default_selection` (a title, `+` = previously booted) and `timeout` are static; rEFInd has no boot-attempt counter and no failure detection. `BootNext`/`BootOrder` through `efibootmgr` can only be set by a running OS, i.e. after a boot already succeeded far enough to run it, so they cannot detect failures before userspace (kernel/initramfs panics), which is the case boot counting exists for. A userspace-only counter would silently miss those and could hide the problem, so it was not built. |

GRUB caveats *(VM)*: `save_env` does not work on every layout (RAID/LVM, compressed Btrfs for the grubenv location); then the counter never reaches 3 and GRUB boots the normal default (fail-safe, no false positives). The LTS menu id (`gnulinux-advanced-<uuid>>gnulinux-linux-cachyos-lts-advanced-<uuid>`) follows 10_linux naming and is unverified; a wrong id makes GRUB boot entry 0.

## 2. The recovery screen (Quickshell `desktop/config/quickshell/recovery`)

Started in the **live** recovery session by `windoesnot-recovery-boot` (`qs -c recovery`), talking to `windoesnot-recovery-env` / `recovery_env.py` (JSON lines, root, only runs with `windoesnot.recovery=1` and `/etc/windoesnot-image-build`).

| Action | Before | Notes |
|---|---|---|
| Start the earlier version (`go-back`, recommended point, 20 s countdown) | exists | Btrfs/Snapper restore points only; rollback via `recovery.rollback`, then reboot. |
| Try again (`try-again`) | exists, **Btrfs only** | Re-arms an exhausted `+0-N` systemd-boot entry or one-shots the main entry (`bootctl set-oneshot`). |
| Choose another restore point | exists | Btrfs only. |
| Safe mode | missing | Button exists but `can.safe_mode` is `False`; the command refuses. |
| Check the disk (`check-disk`) | exists, **Btrfs only** | `btrfs scrub -r`; no result on ext4. |
| Report a problem (`report`) | exists | Writes fixed boot facts to `/run/windoesnot/recovery-report.json`. |
| Reboot / power off | exists | |
| Boot diagnosis, Repair boot, Reset password, Rescue files, Emergency terminal | **missing** | Added now, see section 4. |

Terminal-only fallback: `recovery.py menu` (list/boot/restore/undo restore points).

## 3. How the user reaches it, and ext4

- **Manual:** boot the live USB and pick *Start restore points from disk* (added to the live menus of GRUB UEFI, syslinux BIOS and systemd-boot by `tools/live_boot_menu.py`; test `test-live-recovery-entries.py`). From a running live desktop: launcher `windoesnot-recovery.desktop` (terminal menu).
- **Installed system:** every bootloader gets a branded *WinDoesNot Recovery* entry (`iso/recovery_entries.py`, UEFI only, needs `/boot` FAT with the CachyOS image `cachyos-recovery.efi`). That image is the CachyOS recovery UKI; it does **not** start our Quickshell screen (our helper refuses outside `windoesnot.recovery=1` live sessions). What that UKI offers is not verified here *(VM)*.
- **Automatic (systemd-boot / now GRUB):** lands in that recovery entry (or LTS), see section 1. There is no automatic jump into the Quickshell screen.
- **ext4 installs:** boot counting and the installed recovery entry are filesystem independent and work. The Quickshell actions that depend on Btrfs (restore points, try again, disk check) do not: `recovery.block_devices()` only returns Btrfs, so `info()` lists no restore points and `try-again` / `check-disk` fail with an error. The new rescue tools support ext4, Btrfs and XFS.

## 4. What was added (this change)

| Piece | Where | Tested by |
|---|---|---|
| GRUB boot counter (UEFI + BIOS), blessing | `iso/grub_boot_count.py`, `windoesnot-boot-health`, unit file, `installation.py` | `tests/test-rescue-grub-counter.py` (golden config, `sh -n`, opt-out, bless) |
| Boot diagnosis (read-only, ok/warn/bad) | `rescue.py` `diagnose` / `run_checks` | `tests/test-rescue-diagnose.py` |
| Repair boot (UEFI): chroot with bind mounts, bootloader reinstall, `efibootmgr` entry | `rescue.py` `repair_boot` | `tests/test-rescue-chroot.py` (argv, mount order, re-probe, cleanup after failure, refusals) |
| Reset password (stdin to `chpasswd` in chroot) | `rescue.py` `reset_password` | same, plus `test-rescue-files.py` validators |
| Rescue files (read-only source, confined destination, no symlinks) | `rescue.py` `rescue_files` | `tests/test-rescue-files.py` |
| Emergency terminal | `desktop/bin/windoesnot-recovery-terminal`, QML hides the screen while it runs | needs a real session |
| Screen pages and buttons (DE/EN) | `recovery/shell.qml`, `recovery_env.py` | cannot run here (no quickshell) *(VM)* |

Safety model: GUI unprivileged; fixed helper commands; device identity probed again right before the first read-write mount and before `efibootmgr --create` (a token from the diagnosis must match); inspection mounts are `ro,nodev,noexec,nosuid` plus `noload` / `norecovery` / `rescue=nologreplay`; no shell; timeouts; password only on stdin; chroot mounts are always unmounted (`umount -R`), also after errors.
