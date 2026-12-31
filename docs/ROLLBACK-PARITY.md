# Rollback and recovery parity of the four boot loaders

Goal: whatever the user picked at installation (systemd-boot, GRUB, Limine, rEFInd), the rescue options are the same as far as
technically possible. This file lists what exists per loader, what this change adds, and what stays impossible and why.
Nothing here was run on real hardware; every item that needs a real boot is marked *(VM)* and collected in section 6.

Cell values: **HAVE** = shipped before this change. **NEW** = added by this change. **IMPOSSIBLE** = cannot be built, with the reason.
Rules that apply to every NEW item: nothing is armed on an existing installation by a package update (installer finish step, or an explicit
Settings action only); `/etc/windoesnot/boot-recovery.disabled` is honoured everywhere; an unrecognised layout means do nothing and say why;
the systemd-boot counter is unchanged.

## 1. The matrix

| | systemd-boot | GRUB | Limine | rEFInd |
|---|---|---|---|---|
| **Automatic fallback after N=3 failed boots** | HAVE: native `+3` entry counter, `systemd-bless-boot`. | UEFI + BIOS: HAVE (grubenv counter, new installs only). | **NEW** (software, section 2). Only for failures after local filesystems are mounted; IMPOSSIBLE before userspace runs (a static config cannot change itself, nothing of ours has run). | **NEW** (same helper). Same limit. |
| **Fallback target** | recovery image, then LTS (sort-keys). | recovery image (UEFI) or LTS (BIOS). | **NEW**: LTS kernel, escalating to the recovery image if LTS also failed. | **NEW**: same as Limine. |
| **Recovery entry, UEFI** | HAVE (`linux-cachyos-recovery.conf`, UKI on the ESP). | HAVE (`45_windoesnot_recovery`, chainloads the UKI). | HAVE (`limine_apply` renames or adds `/WinDoesNot Recovery`). | HAVE (`windoesnot-recovery.conf` stanza). |
| **Recovery entry, BIOS** | IMPOSSIBLE: the loader is UEFI-only here (installer refuses BIOS). | IMPOSSIBLE: the CachyOS recovery image is an EFI binary (UKI). The LTS kernel entry is the BIOS substitute (HAVE). A text-mode "rescue.target" entry would need kernel command line and root options of the installed system that `grub-mkconfig` drop-ins cannot reliably derive for Btrfs/LVM/LUKS, so it was not built. | IMPOSSIBLE: UEFI-only here. | IMPOSSIBLE: UEFI-only here. |
| **Restore-point (snapshot) boot entries** | HAVE: `sdboot_snapshots.py`, newest 3, `ro` + RAM overlay, **kernel and initramfs copied to the ESP** per snapshot (`windoesnot-restore/`). | HAVE: grub-btrfs submenu "WinDoesNot restore points", `ro` + overlay hook, **kernel read from the snapshot's own /boot on Btrfs**. | HAVE: `limine-snapper-sync`, 3 entries, overlay hook; boot files handled by the upstream tool *(VM)*. | HAVE: `refind-btrfs`, 3 **writable** copies (rEFInd cannot boot a read-only subvolume this way); **kernel is the current one on the ESP**, so an old snapshot after a kernel update has no matching modules. IMPOSSIBLE to improve from our side: refind-btrfs does not copy kernels. |
| **LTS fallback entry in the menu** | HAVE (`windoesnot-3-lts`, uncounted). | HAVE (10_linux "Advanced options" submenu). | HAVE (limine-entry-tool lists every installed kernel). | HAVE (`windoesnot-linux.conf`, one stanza per installed kernel). |
| **Boot once into recovery from the running system** | **NEW**: `bootctl set-oneshot linux-cachyos-recovery.conf`. | **NEW**: `grub-reboot windoesnot-recovery` (id read from `grub.cfg`); BIOS: LTS kernel instead, labelled as such. Needs a writable grubenv (not on every Btrfs/RAID layout; error is reported). | **NEW**: firmware entry for the recovery UKI (`efibootmgr --create-only`, BootOrder untouched) + `BootNext`. Limine itself has no one-shot, the UKI is directly bootable by the firmware. | **NEW**: same as Limine. |
| **Reaching the boot menu** | Loader default: key during the timeout (loader.conf `timeout`, installer does not set one). | Loader default: Esc (UEFI) / Shift (BIOS) when hidden; `GRUB_TIMEOUT` of the image. | Loader default: `timeout:` in `limine.conf` (5 s), any key. | Loader default: `timeout` in `refind.conf`, graphical menu with the WinDoesNot tool row (firmware setup, restart, shut down). |
| **Theming** | IMPOSSIBLE: systemd-boot has no theme engine (text menu, only the entry titles are branded by `bootnames`). | HAVE (`GRUB_THEME`, toggle in Settings). | HAVE (wallpaper + colours, toggle in Settings). | HAVE (`themes/windoesnot`, toggle in Settings). |

Unchanged inconsistency worth knowing: the Settings page still says (`backups.bootSystemd`) that systemd-boot restore points cannot be
started from the boot menu, although `sdboot_snapshots.py` now writes exactly such entries. Left as is here.

## 2. Software fallback for Limine and rEFInd (`desktop/lib/windoesnot/boot_fallback.py`)

### 2.1 Why not "arm on every clean shutdown"

The first idea was: on every clean shutdown or reboot, point the loader default at recovery/LTS ("armed"); the stable login sets it back.
That cannot work: after every normal shutdown the next boot would go to the fallback. The default must only change after boots that
did *not* reach a stable login. Only the boot itself can know that, so the helper counts **at the start of every boot** and arms
itself for the **next** one. The shutdown unit and the "after every kernel update" arming were dropped for that reason.

### 2.2 Design

State file `/var/lib/windoesnot/boot-fallback.json` (exists only after the installer or the Settings button opted in) with
`count`, `limit` (3), `armed`, `escalate`, the value we wrote, and the original value. Nothing happens without it.

| Event | Who | What |
|---|---|---|
| Every boot, early (`windoesnot-boot-fallback.service`, after `local-fs.target`, before `sysinit.target`) | `boot_fallback.py boot-start` | `count += 1`. Same kernel boot id is never counted twice. If the previous boot had armed the fallback, this boot is the fallback boot (or the user picked another entry): restore the normal default, `count = 0` then `1`, `escalate = (target was LTS)`. When `count >= 3` and not armed: write the fallback default **for the next boot**. Below 3 nothing is written to the ESP, only the state file on the root filesystem. |
| Stable graphical login (45 s, existing `windoesnot-boot-health`) | `boot_fallback.py bless`, called from the health service **only when the state file exists** | `count = 0`, `escalate = false`, restore the default if armed (a slow third boot that still logs in repairs itself). |
| Boot menu regenerated (`windoesnot-boot-fallback.path`, pacman hook `zzzzz-windoesnot-boot-fallback.hook`) | `boot_fallback.py refresh` | Only while armed: re-resolve the fallback entry (indexes shift in Limine); if none is left restore the default and record why. Disarmed: does nothing. |
| Opt-out file appears | any command | restore an armed default, count nothing. |

Counting matches the other loaders: boots 1, 2, 3 without a blessing, boot 4 lands in the fallback (GRUB: 0→1→2→3, menu at 3; systemd-boot:
`+3`, `+2`, `+1`, skipped). After the fallback boot the count restarts. Every 3rd boot is a fallback boot while the normal entry stays broken
(first LTS, then the recovery image, then LTS again after a blessing). N=3 is feasible because the counter lives in a file and the loader is
only touched when it matters; N=1 is not needed.

Fallback target: **LTS first** (it runs our services, so it disarms itself), the recovery image only after an LTS round failed or when no LTS
entry exists. The recovery UKI cannot run our helper, so while it is the armed default it stays the default until a normal entry is booted
once; that is the same stickiness systemd-boot has for an exhausted entry.

### 2.3 What is edited

* **Limine** `boot/limine.conf`: the global `default_entry: N` line (1-based index over **all** heading lines, directories included,
  as `installation.py` already assumes). N is recomputed from the parsed file every time and found again by title + path when restoring.
  Our own marker comment sits above the line. Entries are identified by `path:`/`kernel_path:` basename (`vmlinuz-linux-cachyos`,
  `-lts`, `cachyos-recovery.efi`), never by position; snapshot entries are ignored.
* **rEFInd** `boot/EFI/refind/refind.conf`: the single `default_selection` line becomes `default_selection "<title of the fallback entry>"`.
  The original line is restored byte for byte, including forms like `+`, `"+,Title"`, a number or a time window.

Both: temporary file in the same directory, `fsync`, `os.replace`; the previous file is kept as `/var/lib/windoesnot/boot-fallback/<name>.pre-arm`.

### 2.4 Refusals (nothing is written, the reason id is shown in Settings)

`opt-out`, `unsupported-loader`, `unknown-layout` (no entries, several `default_entry`/`default_selection`, `default_selection` in an included
file, a collapsed Limine directory before the target), `ambiguous-entries` (two candidates, or a rEFInd title that is a substring of
another non-snapshot title), `remember-last-entry` (Limine `remember_last_entry: yes` overrides `default_entry`), `secure-boot`
(Limine only), `no-lts-entry`, `no-recovery-entry`, `no-fallback-entry`, `no-health-service`, `live-session`, `write-failed`, `external-default`.

**Limine and Secure Boot:** `limine enroll-config` bakes a hash of `limine.conf` into the EFI binary; any edit then stops Limine from booting.
There is no reliable way to read that hash state, so the helper refuses when Secure Boot is on or cannot be read, and when
`/etc/default/limine` has `ENABLE_ENROLL_LIMINE_CONFIG` or `ENABLE_VERIFICATION` set. See `docs/SECURE-BOOT-PLAN.md`: the Secure Boot plan for Limine
needs re-enrolment on every config change anyway, so a Limine fallback under Secure Boot is a decision for that plan.
rEFInd is unaffected: its `refind.conf` is not hashed.

### 2.5 Failure modes

| Situation | Result |
|---|---|
| Kernel or initramfs panic, root not found: nothing of ours ever runs | **Not covered** (IMPOSSIBLE). The menu stays reachable; pick LTS by hand. Same for every loader without a native counter. |
| Failure after `local-fs.target` but before the login (display manager, GPU driver, black screen) | Covered: 3 counted boots, then the fallback. |
| Power loss while armed or while writing | Armed: next boot is the fallback boot (intended). Mid-write: `os.replace` is atomic on the same directory; a stale `.limine.conf.windoesnot-tmp` is harmless. State file and loader file can disagree for one boot; `boot-start` and `bless` restore from the state, and a default that is no longer ours is left alone (`external-default`). |
| Power loss while *not* armed | Nothing was changed, same as today. |
| Reboot loop (user forces resets) | At most every 3rd boot is a fallback boot; the machine always stays reachable. |
| User boots another entry from the menu while armed | Counted like any boot; the next `boot-start` restores the default (it treats every boot after arming as the fallback boot). |
| Kernel update changes entry titles or order | `refresh` (pacman hook and path unit) re-resolves while armed. Disarmed: nothing stored depends on titles; the entry is resolved again when arming. |
| `limine-update` / `limine-snapper-sync` rewrite `limine.conf` | If our marker line is gone, `bless`/`boot-start` find nothing to undo and leave the file alone (`external-default`); if the index shifted, `refresh` fixes it while armed. Snapshot sync during the armed boot itself is the open risk *(VM)*. |
| rEFInd `default_selection +` (last booted) | Original text is stored and restored; while armed an explicit title is used. Afterwards `+` follows whatever booted last, including the fallback, which is what `+` means. |
| `timeout` / menu hidden | We never touch them. rEFInd `timeout -1` and Limine `timeout: no` boot the default without a menu (fallback works unattended); `timeout 0` in rEFInd waits for a key, then the fallback entry is only highlighted. |
| ESP read-only or full | `write-failed` is recorded, boot continues normally; if restoring fails it is retried at the next blessing. |
| Boot from a snapshot or the live image | Skipped (command line `.snapshots`, `rd.live`, `windoesnot.recovery`, or `/etc/windoesnot-image-build`). |
| Opt-out file added later | Armed default is restored by the next `boot-start`/`refresh`; nothing is counted afterwards. |
| Helper crashes | Every command prints JSON and exits 0; units are `Type=oneshot`; a failed counter never fails the boot. |

## 3. Boot once into recovery (`rescue.boot_once_recovery`)

`system_tools.py boot-recovery-once` (polkit `org.windoesnot.system.boot-recovery-once`, `auth_admin_keep`) → `rescue.boot_once_recovery`.
Entry ids are read from the installed files (`loader/entries`, `grub.cfg`), not guessed. rEFInd and Limine: the firmware entry for
`\EFI\Linux\cachyos-recovery.efi` is created with `--create-only` (never in BootOrder) when missing, then `efibootmgr --bootnext`.
Not possible: LTS-once for Limine/rEFInd (the firmware can only start binaries, not kernel entries of a loader), any one-shot on BIOS except GRUB.
Settings: **Backups** page, system tab (and for installs without Btrfs, the top of the page), card `BootFallbackCard.qml`:
button "Start recovery at next boot", plus the fallback switch for Limine and rEFInd.

## 4. What stays IMPOSSIBLE

* Fallback for failures before userspace on Limine and rEFInd (no counter in the loader, static config).
* Recovery image on BIOS (EFI-only UKI); BIOS GRUB gets the LTS kernel entry.
* Theme for systemd-boot.
* Read-only snapshot boot and kernel copies for rEFInd (refind-btrfs design).
* LTS one-shot from the running system on Limine and rEFInd.
* Limine fallback under Secure Boot with an enrolled config hash (refused on purpose).
* Self-disarming from the recovery UKI (it is not our system).

## 5. Installation and opt-in

* New installs: `iso/installation.py` `finish()` calls `boot_fallback.configure()` for Limine/rEFInd on UEFI, the same place GRUB's counter is wired.
  Its dry run must succeed, otherwise it logs the refusal and writes nothing.
* Existing installs: the package ships units and hook but nothing enabled and no state file. Settings > Backups switches it on (`boot-fallback-set`,
  which also needs the health service to be enabled).
* Turn off: Settings switch, or `touch /etc/windoesnot/boot-recovery.disabled`.

## 6. Needs a real VM, per loader

* **Limine:** `default_entry` numbering (directories counted? collapsed directories?), `limine-snapper-sync` and `limine-update` leaving the marker and the global line alone, Limine v9 `path:` keys, boot of a fallback entry, `limine.conf` edit with `limine enroll-config` disabled.
* **rEFInd:** substring matching of `default_selection`, first-match when titles overlap with refind-btrfs stanzas, `+` behaviour, `windoesnot-boot-fallback.path` on FAT.
* **systemd-boot:** `bootctl set-oneshot` with the recovery entry id.
* **GRUB:** `grub-reboot` with the ids read from `grub.cfg` (UEFI recovery, LTS submenu path), writable grubenv on Btrfs.
* **Limine and rEFInd, firmware:** `efibootmgr --create-only` + `BootNext` start the recovery UKI directly, also with the add-on directory, also under Secure Boot (signed UKI).
* **All:** early `boot-start` ordering with `/boot` mounted, pacman hook ordering after the loader's own hooks, three failing boots end in the fallback, a blessed login restores the default.
