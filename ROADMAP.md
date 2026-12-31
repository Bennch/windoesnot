# WinDoesNot roadmap (single source of truth)

State: branch `claude/bold-carson-44sqx9`, 2026-12-31. Verified against the code in this tree, not against the older audit documents (several of those are stale, see "Known structural debt").
Origin tags: **C** = CachyOS Christmas/New-Year 2026 release post, **W** = WildOS comparison, **A** = AnduinOS (`anduinos-2`, `AnduinOS-Packages`), **L** = `docs/LAPTOP-AUDIT.md`, **O** = own idea or audit.

## Kurzfassung (Deutsch)

- Diese Datei ist die einzige Quelle für "was fehlt noch". Sie führt die drei Recherchen (CachyOS, WildOS, AnduinOS) mit dem zusammen, was im Repository wirklich vorhanden ist. Jede Zeile wurde im Code geprüft, nicht aus den Docs übernommen.
- **Fertig und im Code vorhanden:** vier Bootloader, Installer-Modi (löschen, neben Windows, manuell), Boot-Zähler für systemd-boot und GRUB, Wiederherstellungs-Bildschirm mit Rettungswerkzeugen, Snapper-Wiederherstellungspunkte, restic-Dateisicherung, Update-Kanäle (stable/testing) mit Signatur, Sicherheitszentrale (Schutzstufen, Fingerabdruck, DNS, Firewall), Secure-Boot-Assistent (sbctl, nur systemd-boot), die Laptop-Lücken 1-10 (außer Hybrid-Grafik-Umschaltung), Windows-Modus, Gaming-Session, EAC-Prüfung, Paketinventar und Source-Offer-Generator, VM-Testmatrix.
- **Wichtigste offene Punkte:** (1) Nichts davon lief je auf echter Hardware oder in der VM-Matrix; zuerst `tools/vm-test/run-matrix.py` und die Secure-Boot-OVMF-Tests laufen lassen. (2) LUKS im Installer sichtbar machen und erklären, Rettungs-/Wiederherstellungsfunktionen mit LUKS. (3) Secure Boot für GRUB/rEFInd/Limine (heute nur systemd-boot). (4) Source Offer rechtlich prüfen und in den Release-Ablauf einbauen. (5) Gleichstand der Bootloader: Limine und rEFInd können technisch keinen Boot-Zähler.
- **Zurückgestellt (deine Entscheidung):** weitere Sprachen (es, fr, ru, pt-BR), MOK/shim-Weg, BitLocker-Tests (niedrigste Priorität).
- **Offene Entscheidungen** stehen mit meiner Empfehlung im Abschnitt "Open decisions". **Strukturschulden** (riesige Dateien, vierfach gepflegte Paketlisten, Docs-Whitelist in `.gitignore`, rote Tests ohne Werkzeuge) im Abschnitt "Known structural debt".
- Veraltete Aussagen in den älteren Docs (z. B. `docs/SECURE-BOOT-PLAN.md`, `docs/LAPTOP-AUDIT.md`, `docs/WORKSTATION-TEST-PLAN.md`) sind unten unter "Known structural debt" aufgelistet.

## Legend

**DONE** = verified in code, with the file that proves it (tests exist unless noted; "offline" = unit-tested only, never run on a real boot or machine, see "Needs real hardware"). **PARTIAL** = exists, the gap is named. **OPEN** = not in the repo. **DEFERRED** = maintainer decision to postpone. **NOT-PLANNED** = decided against or technically impossible, with the reason.

## 1. Installer

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Install modes: erase disk, alongside Windows/Linux, manual | DONE | `iso/installation.py`, `tests/test-install-modes.py`, `tests/test-sfdisk-logical-gap.py` | C |
| Four bootloaders (GRUB, systemd-boot, rEFInd, Limine), BIOS = GRUB only | DONE | `iso/installation.py` `BOOT_PACKAGES`, `tests/test-install-modes.py` | C |
| Reuse an existing Linux boot menu next to Windows | DONE | `iso/modules/windoesnotbootreuse/main.py`, `iso/boot_environment.py` | O |
| Alongside a small or shared ESP, NTFS shrink | DONE | `tests/test-small-esp-switch.py`, `tests/test-prepare-boot-partition.py`, `ntfsprogs` in `iso/packages-extra.txt` (offline only) | C |
| Btrfs default with snapshots; ext4 on BIOS | DONE | `tools/prepare-profile.py`, `tools/patch-calamares-bios-fs.py`, CHANGELOG 0.2.1 | C |
| Filesystem choice in the simple flows (xfs, f2fs, ext4) | NOT-PLANNED | Snapshots and restore points need Btrfs; other filesystems stay in manual partitioning (`CHANGELOG.md` 0.2.1) | C |
| Warn before installing without Btrfs (no restore points) | DONE | `tools/patch-calamares-snapshot-warning.py` | O |
| LUKS2 encryption | PARTIAL | Only the upstream Calamares checkbox; not explained or advertised on our page, never run (`docs/ENCRYPTION-AUDIT.md` §1, §7); matrix cases exist in `tests/cases/install.json` | C, A |
| TPM2 auto-unlock for LUKS | OPEN | No `systemd-cryptenroll` anywhere; matrix case `uefi-grub-btrfs-luks2-tpm` only reserves the slot | A |
| Swap, zram, hibernation | PARTIAL | Hibernation opt-in works offline (`desktop/lib/windoesnot/hibernate.py`); installer still creates no swap; zram is assumed from the CachyOS base, nothing of ours configures it (no `zram-generator` reference) | A, L |
| Installer notice when Secure Boot is on | DONE | `iso/modules/windoesnotboot/BootSelectionWidget.cpp:125` (C++ not built in CI: `WINDOESNOT_SKIP_CPP_TESTS=1`) | C, A |
| Installer-time automatic Secure Boot setup | OPEN | Wizard runs only after install from Settings (`desktop/lib/windoesnot/secureboot.py`); see Open decisions | C, A |
| Offline and online installation, app selection | DONE | `iso/software/catalog.json`, `iso/software/components.json`, `iso/modules/windoesnotapps/` | C |
| Moving from Windows / Linux / remove old OS | DONE | `desktop/lib/windoesnot/migrate.py`, `remove_old_os.py`, `tests/test-migrate*.py` | W |
| Languages English and German (installer, live, SDDM, boot menus) | DONE | `iso/live-language.py`, `iso/boot-language/`, `tests/test-iso-languages.py` | A |
| Automated install acceptance matrix (18 cases) | PARTIAL | `tests/cases/install.json`, `tools/vm-test/run-matrix.py`, `tests/test-vm-matrix.py`; runner never executed end to end, OCR labels are guesses (`docs/WORKSTATION-TEST-PLAN.md`) | A |
| Installer help for unattended/scripted install | OPEN | Nothing like AnduinOS' declarative installer plan; low value for the audience | A |

## 2. Rescue and recovery

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| systemd-boot boot counting (3 tries, then recovery/LTS) | DONE | `desktop/lib/windoesnot/boot_entry_migration.py`, `desktop/bin/windoesnot-boot-health`, `tests/test-boot-counting.py` | C |
| GRUB boot counting, UEFI and BIOS (fresh installs) | DONE | `iso/grub_boot_count.py`, `tests/test-rescue-grub-counter.py` (offline; `save_env` and LTS menu id unverified) | A |
| GRUB counter for already installed systems | OPEN | "Installed only for fresh installs" (`docs/RESCUE-AUDIT.md` §1) | A |
| Boot counting for Limine and rEFInd | NOT-PLANNED | Neither loader can count or write state at boot (`docs/RESCUE-AUDIT.md` §1); see Open decisions | A |
| Recovery screen: restore points, go back, try again, disk check, report | DONE | `desktop/lib/windoesnot/recovery_env.py`, `desktop/config/quickshell/recovery/shell.qml`, `tests/test-recovery-env.py` (QML never rendered) | C, A |
| Snapshot boot from the live ISO | DONE | `desktop/lib/windoesnot/recovery.py`, `tools/live_boot_menu.py`, `tests/test-live-recovery-entries.py` | C |
| Recovery for ext4 installs | PARTIAL | Boot counting and recovery entry work; restore points, try-again and disk check are Btrfs only (`recovery.block_devices()`) | A |
| Boot diagnosis (read-only) | DONE | `desktop/lib/windoesnot/rescue.py` `diagnose`, `tests/test-rescue-diagnose.py` | A |
| Repair boot (chroot, bootloader reinstall, efibootmgr) | PARTIAL | UEFI only, `rescue.py` `repair_boot`, `tests/test-rescue-chroot.py`; BIOS repair and separate /boot not handled | A |
| Reset password, rescue files, emergency terminal | DONE | `rescue.py`, `desktop/bin/windoesnot-recovery-terminal`, `tests/test-rescue-files.py` | A |
| Safe mode button | OPEN | `can.safe_mode` is hard-coded `False` (`recovery_env.py:124`) | A |
| LUKS in rescue and recovery (unlock, list, repair) | OPEN | No LUKS handling in `rescue.py`; `recovery.py` refuses permanent rollback on LUKS (`recovery.py:453`) | A |
| Installed "WinDoesNot Recovery" entry opens our screen | PARTIAL | Entry boots the CachyOS recovery UKI, not the Quickshell screen (`iso/recovery_entries.py`, `docs/RESCUE-AUDIT.md` §3) | C |
| Boot fallback notice after an LTS login | DONE | `desktop/bin/windoesnot-boot-fallback-notice` | O |
| Guided repair of Secure Boot trust (re-enrol, resign) from rescue | OPEN | AnduinOS rescue offers MOK re-enrol; ours has no Secure Boot step | A |

### Bootloader parity (what each loader gets)

| Capability | systemd-boot | GRUB | rEFInd | Limine |
|---|---|---|---|---|
| Boot counting to recovery/LTS | DONE | DONE (fresh installs) | NOT-PLANNED | NOT-PLANNED |
| Branded recovery entry (UEFI) | DONE `iso/recovery_entries.py` | DONE | DONE | DONE |
| Restore-point boot entries | DONE `desktop/lib/windoesnot/sdboot_snapshots.py` | DONE `grub-btrfs` | DONE `refind-btrfs` | DONE `limine-snapper-sync` |
| Secure Boot wizard | DONE | OPEN | OPEN | OPEN |
| German boot-menu text | DONE `iso/boot-language/` | DONE (gettext) | DONE | DONE |
| Own theme | NOT-PLANNED (loader has none) | DONE | DONE | PARTIAL (background only) |
| Reuse existing boot menu | DONE | DONE | DONE | OPEN |

## 3. Snapshots and backups

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Btrfs root snapshots (snapper, snap-pac on every pacman run) | DONE | `iso/installation.py` (`BTRFS_PACKAGES`, `create-config`), `tests/test-snapshots.py` | C, A |
| Restore points as boot entries in all four loaders | DONE | `desktop/lib/windoesnot/snapshots.py`, `sdboot_snapshots.py`, `tests/test-sdboot-snapshots.py` | C |
| Snapshot of `@home` | OPEN | Not snapshotted by design today (rollback leaves home alone); AnduinOS offers `@home` snapshots; see Open decisions | A |
| File backup with restic or rsync, retention, restore | DONE | `desktop/lib/windoesnot/filebackup.py`, `tests/test-filebackup-restic.py` | C |
| Backup to disk or network share | DONE | `FileBackupCard.qml`, `tools/install-backup-system.py` | O |
| Cloud/remote restic backends (S3, SFTP) | OPEN | Only disk and share targets in `filebackup.py` | O |
| Export the system state for support | DONE | `desktop/lib/windoesnot/snapshot_export.py`, `desktop/bin/windoesnot-export-system` | A |
| Rollback on LUKS | PARTIAL | Refused on purpose (`recovery.py:453`) | A |
| Offline updater (apply updates from a USB medium) | NOT-PLANNED | Pacman-based; the offline installer covers the first install only. Revisit only on demand | A |

## 4. Updates and channels

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Signed component repository (stable) and release key | DONE | `UPDATE-CHANNEL.md`, `packaging/release-key/`, `tools/publish-repository-r2.py` | O |
| Stable/testing channel switch | DONE | `desktop/lib/windoesnot/update_channel.py`, `tests/test-update-channel.py` | A |
| Update gate: upgrade from older baseline in VMs before release | DONE | `tools/update_gate_runner.py`, `tests/test-update-gate*.py` (VM runs need KVM) | O |
| Update canary on a schedule | DONE | `tools/update-canary.py`, `tools/vm-test/update-canary.timer` | O |
| Updates page: pending packages, Arch news, reboot hints, chwd hint | DONE | `UpdateCategory.qml`, `tests/test-updates-chwd-hint.py` | C |
| Kernel manager, CachyOS kernels, nvidia per kernel, scx | DONE | `KernelCategory.qml`, `desktop/lib/windoesnot/system_tools.py` | C |
| LTS fallback kernel always installed | DONE | `windoesnot-3-lts` entry (`docs/RESCUE-AUDIT.md` §1) | C |
| Firmware updates (fwupd) | DONE | `system_tools.py` `firmware_status()`, `fwupd` in `iso/packages-extra.txt` | L |
| `.pacnew` handling | DONE | `desktop/lib/windoesnot/pacnew.py`, `tests/test-pacnew.py` | O |
| AUR updater, isolated AUR builds | DONE | `desktop/bin/windoesnot-aur-isolated-install`, `tests/test-aur-updater.py` | O |
| Release-to-release system upgrade app | NOT-PLANNED | Rolling release; AnduinOS needs it for its Ubuntu releases only | A |
| Release notes shown after update | PARTIAL | `packaging/changelog.json` feeds `CHANGELOG.md`; no in-app "what's new" page checked | O |

## 5. Security

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Security Center overview (traffic lights) | DONE | `desktop/lib/windoesnot/security_status.py`, `SecurityCenterCategory.qml`, `tests/test-security-status.py` | W |
| Hardening levels standard/strict/maximum | DONE | `desktop/lib/windoesnot/hardening.py`, `tests/test-hardening.py` (none applied by default) | W |
| Firewall (nftables profiles, ufw fallback) | DONE | `iso/finalize-install.sh:50-66`, `desktop/lib/windoesnot/system_tools.py` `firewall_helper`; helper lives in the `windoesnot-network` repo | W |
| Encrypted DNS (DoT via systemd-resolved) | DONE | `iso/configure-dns.sh`, `tests/test-dns-config.py`; DNS page in `windoesnot-network` (`sources.json` pin) | A |
| Fingerprint login (sudo, lock, SDDM) | DONE | `desktop/lib/windoesnot/fingerprint.py`, `tests/test-fingerprint.py` (needs a reader) | A, L |
| Screen lock on idle, lid, suspend | DONE | `desktop/share/windoesnot/idle/hypridle.conf`, `tests/test-idle-config.py` | L |
| Secure Boot status and plain-language explanation | DONE | `security_status.py` `check_secure_boot` | C |
| Secure Boot wizard with own keys (sbctl), systemd-boot | DONE | `desktop/lib/windoesnot/secureboot.py`, `tests/test-secureboot.py` (offline; `sbctl` in `iso/packages-extra.txt:177`) | C, A |
| Secure Boot for GRUB, rEFInd, Limine | OPEN | `unsupported-loader:<name>` (`secureboot.py:228`); phases 2 in `docs/SECURE-BOOT-PLAN.md` §7 | A |
| Unified kernel images (UKI) for all kernels | OPEN | Phase 2; today `sdboot_snapshots.py` writes type-1 entries | A |
| Restore-point boot under Secure Boot (signed kexec copies) | DONE | `secureboot.py` `sign_restore_copy`, `restore_signing_active` (offline) | C |
| EAC readiness check (kernel, lockdown, setup mode) | DONE | `desktop/lib/windoesnot/eac_check.py`, `tests/test-eac-check.py`; `eac-setup` itself comes from CachyOS | C |
| MOK/shim anchor and the Secure-Boot-capable live ISO | DEFERRED | `enroll-mok` returns "not implemented" (`secureboot.py:238`); maintainer postponed | A |
| BitLocker test after key enrolment | DEFERRED | Lowest priority; case `uefi-grub-btrfs-luks2-bitlocker-tpm-bootorder` exists in `tests/cases/install.json` | A |
| NVIDIA DKMS under kernel lockdown | OPEN | Untested; `docs/SECURE-BOOT-PLAN.md` §5 | C |
| App permissions (Flatpak) | DONE | `FlatpakPermissions.qml`, `tests/test-app-permissions.py` | W |
| Vulnerability reporting policy | DONE | `SECURITY.md` | O |
| Hardware security key (YubiKey/U2F login, manager app) | OPEN | No `pam_u2f` or yubikey package anywhere | A |
| Privacy indicators (camera, microphone in use) | OPEN | `docs/LAPTOP-AUDIT.md` rows 59, 61 | L |
| Parental controls / kiosk mode | NOT-PLANNED | Outside the "Windows switcher" scope; revisit on user demand | A |

## 6. Laptop (docs/LAPTOP-AUDIT.md)

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Gap 1 idle dim, lock, screen off, suspend, lock before sleep | DONE | `desktop/bin/windoesnot-idle`, `desktop/lib/windoesnot/idle_config.py` (offline) | L |
| Gap 2 low and critical battery alerts | DONE | `desktop/bin/windoesnot-battery-watch`, `tests/test-battery-watch.py` | L |
| Gap 3 lid, power button, docked policy | DONE | `desktop/share/windoesnot/logind/50-windoesnot-lid.conf`, `tests/test-power-policy.py`; internal panel is not disabled with an external monitor | L |
| Gap 4 hibernation (opt-in swapfile, resume) | DONE | `desktop/lib/windoesnot/hibernate.py`, `tests/test-hibernate.py` (offline) | L |
| Gap 5 touchpad options (speed, click method, scroll) | DONE | `tests/test-touchpad-options.py`; pinch and 4-finger gestures not found | L |
| Gap 6 hybrid graphics | PARTIAL | Read-only card and `prime-run` hint (`desktop/lib/windoesnot/hybrid_gpu.py`); no mode switch, no per-app dGPU choice | L |
| Gap 7 Fn keys with OSD (backlight, touchpad toggle, rfkill) | DONE | `desktop/lib/windoesnot/fnkeys.py`, `tests/test-fnkeys.py` | L |
| Gap 8 Win+P display modes | DONE | `desktop/lib/windoesnot/display_mode.py`, `tests/test-display-mode.py` | L |
| Gap 9 airplane mode, captive portal | DONE | `desktop/lib/windoesnot/airplane.py`, `desktop/bin/windoesnot-captive-portal`, `iso/configure-connectivity.sh` | L |
| Gap 10 time-zone detect, dual-boot RTC | DONE | `desktop/lib/windoesnot/timezone_geo.py`, `rtc.py`, `tests/test-rtc.py` | L |
| Charge limit (start/stop thresholds) | OPEN | No `charge_control_end_threshold` code | L |
| Auto power profile on AC/battery | OPEN | Not found | L |
| thermald / intel-lpmd | OPEN | Not in package lists | L |
| Auto-rotate, tablet mode, ambient light sensor | OPEN | `iio-sensor-proxy` not in lists | L |
| Night light schedule and temperature | PARTIAL | Fixed toggle only (`BatteryPanel.qml`, `hyprsunset`) | L |
| Saved networks, hotspot (network app) | DONE | `windoesnot-network` repo: `src/ui/hotspot_page/`, `src/ui/wifi_page/` (read-only clone) | L |
| VPN client (OpenVPN/WireGuard plugins, UI) | OPEN | No NM VPN plugin packages in `iso/packages-extra.txt` | L |
| Scanner support (SANE) | PARTIAL | `simple-scan` only as optional catalog entry (`iso/software/catalog.json`) | L |
| Thunderbolt authorisation (bolt) | OPEN | `plasma-thunderbolt` removed, no replacement | L |
| First-run laptop questions in the welcome app | OPEN | `SetupWelcome.qml` has no battery/touchpad/lid page | L |
| Hardware compatibility matrix filled | OPEN | `docs/HARDWARE.md` is an empty template | L |

## 7. Gaming

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Steam, Lutris, Heroic, ProtonUp-Qt as optional apps | DONE | `iso/software/catalog.json` | C, W |
| Gaming session (gamescope + Steam Big Picture, switch back to desktop) | DONE | `desktop/bin/windoesnot-gaming-session` | W |
| EAC support (kernel, lockdown, signing) | PARTIAL | Read-only check only (`desktop/lib/windoesnot/eac_check.py`); setup is delegated to CachyOS `eac-setup` | C |
| Controller app (map buttons, Xbox emulation) | DONE | `windoesnot-controller` repo, `sources.json`, `tests/test-controller-package.py` | W |
| `gamemode`, `mangohud` | OPEN | Not in catalog or package lists | W |
| Xbox wireless adapter driver (xone) | OPEN | Not found; AnduinOS ships one | A |
| Variable refresh rate per monitor | DONE | CHANGELOG 0.2.0, `MonitorsCategory.qml` | W |
| GPU drivers via chwd, legacy NVIDIA, old GPUs | DONE | `iso/system_setup.py`, `desktop/lib/windoesnot/old-gpu-setup`, `hwcheck.py` | C |
| Windows mode for Windows-only programs | DONE | `winmode/`, `windows/`, `winmode/tests/` (needs KVM) | W |

## 8. Accessibility

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Magnifier, colour filters, high contrast, cursor and text size, reduced motion | DONE | `desktop/bin/windoesnot-accessibility`, `AccessibilityCategory.qml`, `tests/test-accessibility.py` | W |
| On-screen keyboard | DONE | `squeekboard`, `windoesnot-accessibility keyboard` | L |
| Screen reader (Orca) | OPEN | Not in any package list or settings page | A |
| Sticky, slow and bounce keys | OPEN | Not found (`docs/LAPTOP-AUDIT.md` row 44) | L |
| Voice typing (local Whisper) | NOT-PLANNED | Heavy model download and extension work; AnduinOS needs custom GNOME code. Revisit when a small local model is wanted | A |
| Input methods (fcitx, ibus) and compose key | PARTIAL | Optional catalog entry only; no settings page | A |

## 9. Internationalisation

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| English and German everywhere (shell, installer, SDDM, boot menus) | DONE | `desktop/config/quickshell/default/i18n/`, `tools/check-i18n-keys.py` | A |
| Spanish, French, Russian, Brazilian Portuguese | DEFERRED | Maintainer postponed; the live-language boot parameter accepts only `de`/`en` (`iso/live-language.py`) | A |
| Language packs installed on demand (Firefox, locales) | PARTIAL | `tools/install-language-support.py`, `firefox-i18n-de/en-us` fixed in `iso/packages-extra.txt` | A |
| CJK and right-to-left layout checks | OPEN | No test or font set for them | A |

## 10. Store and apps

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| WinDoesNot Store (pacman, Flatpak, AUR off by default) | DONE | `windoesnot-store` repo pinned in `sources.json` (read-only clone at `/home/user/windoesnot-store`) | W |
| Flathub preconfigured | DONE | `iso/flatpak/`, `tests/test-flatpak-remote.py` | W |
| "For Windows" page, winget catalog refreshed weekly | DONE | `tools/winget-index.py`, `tests/test_winget_index.py` | W |
| Own app suite (Network, Bluetooth, Audio, Graphics, Device Manager, Files, Task Manager) | DONE | `sources.json`, `desktop/lib/windoesnot/taskmgr.py` | W |
| Welcome app / first-run checklist | DONE | `desktop/config/quickshell/default/SetupWelcome.qml` | W |
| Default apps and file associations | DONE | `tests/test-default-apps.py` | A |
| Media codecs | DONE | `gst-plugins-good/ugly`, `gst-libav` in `iso/packages-extra.txt` | A |
| Torrent client, camera app | OPEN | No catalog entry | A |
| Finder / search, desktop icons, taskbar | DONE | `desktop/lib/windoesnot/finder.py`, `tests/test-finder*.py` | W |

## 11. Networking and sharing

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Network app with Wi-Fi, Ethernet, hotspot, DNS, firewall | DONE | `windoesnot-network` repo (read-only clone `/home/user/network`) | W |
| mDNS policy, Samba usershares, share dialog | DONE | `iso/configure-mdns.sh`, `desktop/bin/windoesnot-share`, `tests/test-mdns-config.py` | W |
| Nearby share (LocalSend), remote support | DONE | `desktop/bin/windoesnot-nearby`, `windoesnot-remote-support` | W |
| Network drives under "This PC" | DONE | CHANGELOG 0.2.1 | W |
| Printing | DONE | `cups` in `iso/packages-extra.txt`, `tests/test-printer-panel.py` | L |

## 12. Branding and documentation

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| "Differences from CachyOS" document | DONE | `docs/DIFFERENCES-FROM-CACHYOS.md` (linked from both READMEs; package count stale) | A |
| README in English and German | DONE | `README.md`, `README.de.md` | O |
| This roadmap | DONE | `ROADMAP.md`, linked from both READMEs | O |
| User-facing help pages | PARTIAL | `HelpCategory.qml` and the website (separate repo); not reviewed here | O |
| Branding sync across installer, SDDM, bootloaders | DONE | `tools/sync-branding.py`, `tests/test-branding.py` | O |
| Public hardware reports | OPEN | `docs/HARDWARE.md` empty; issue template exists (`.github/ISSUE_TEMPLATE/hardware_test.yml`) | O |
| Docs assistant / searchable help | NOT-PLANNED | AnduinOS runs a hosted assistant; ours is local-only by principle (`Does` panel is optional) | A |

## 13. CI, testing and release

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Offline test suite on every push | DONE | `.github/workflows/tests.yml`, `tools/run-offline-tests.py` (259 test files) | O |
| VM install matrix with Windows golden image | PARTIAL | `tools/vm-test/run-matrix.py`, `--windows-golden`; golden image not built, runner untested | A |
| Secure Boot OVMF cases in the matrix | PARTIAL | Firmware kind `uefi-secureboot` in `run-matrix.py:45`, two cases; needs `secboot` OVMF files | A |
| BitLocker / TPM case | DEFERRED | See section 5 | A |
| ISO build without sudo | DONE | `build-and-run.sh`, `tools/prepare-rootless.sh` | O |
| ISO freshness and package checks | DONE | `tools/check-iso-freshness.py`, `tools/check-profile.py` | O |
| Reproducible ISO build | NOT-PLANNED | Sources are pinned (`sources.json`) but rolling Arch packages make bit-identical ISOs unrealistic; document instead | A |
| Package inventory (`PACKAGES-*.txt`) generator | DONE | `tools/make-package-inventory.py`, `tests/test-package-inventory.py` | A |
| Source offer generator and template | PARTIAL | `docs/SOURCE-OFFER.template.md` renders, but no release script calls it (no hit in `tools/prepare-release.py`, `preflight-release.py`) | A |
| Signed ISO checksums / ISO signature | PARTIAL | `tools/preflight-release.py` checks; publishing signed checksums next to the ISO not verified | O |
| Release preflight | DONE | `tools/preflight-release.py`, `tools/prepare-release.py` | O |
| Real-hardware CI | OPEN | None; all hardware results are manual | A |

## 14. Governance

| Item | Status | Evidence / gap | Src |
|---|---|---|---|
| Legal review of the source offer and third-party list | OPEN | Template and `THIRD-PARTY.md` exist; no review recorded; see Open decisions | A |
| Release key custody and rotation | PARTIAL | Public key in `packaging/release-key/`, `tools/create-release-key.sh`; custody/backup/rotation plan not written | O |
| Secure Boot key policy (per-machine only) | DONE | `docs/SECURE-BOOT-PLAN.md` §9, `secureboot.py` never overwrites existing key sets | A |
| Contribution and testing guide | DONE | `CONTRIBUTING.md`, `.github/ISSUE_TEMPLATE/` | O |

## Needs real hardware

Everything below was only tested offline (unit tests, golden files, `sh -n`); no real boot, no firmware, no device.

| What | Why it matters | Where |
|---|---|---|
| Whole VM install matrix (never run) | OCR labels are guesses; nothing proves the 18 cases | `tools/vm-test/run-matrix.py`, `tests/cases/install.json` |
| Secure Boot wizard on OVMF secboot, then real firmware | `sbctl` JSON shapes were recorded, not observed; kernel update re-signing, restore-point kexec | `secureboot.py`, `docs/WORKSTATION-TEST-PLAN.md` |
| GRUB boot counter on real layouts | `save_env` on RAID/LVM, LTS menu id | `iso/grub_boot_count.py` |
| Recovery screen and rescue tools in a live session | QML never rendered; chroot repair never run | `desktop/config/quickshell/recovery/shell.qml`, `rescue.py` |
| Hibernation resume end to end (UEFI, LUKS, Btrfs `@swap`) | Resume offsets, Secure Boot lockdown | `hibernate.py` |
| Idle, lid, battery alerts, Fn keys, touchpad, Win+P, airplane, captive portal | Written against recorded output | `docs/LAPTOP-AUDIT.md` §3 test plan |
| Fingerprint, SDDM themes in `--test-mode` | Needs a reader and a greeter | `fingerprint.py`, `desktop/share/sddm/themes/` |
| LUKS2 install and unlock on all loaders, German keymap | Never run | `docs/ENCRYPTION-AUDIT.md` §8 |
| Alongside a real Windows, BitLocker, shared ESP | Only synthetic fixtures | `iso/modules/windoesnotbootreuse/` |
| AMD graphics, NVIDIA under lockdown, other laptops | README says untested | `docs/HARDWARE.md` |
| Installed "WinDoesNot Recovery" UKI behaviour | Not verified what the CachyOS UKI offers | `iso/recovery_entries.py` |
| C++ installer widgets (Secure Boot notice, boot page) | CI skips C++; needs a Calamares rebuild | `iso/modules/windoesnotboot/` |
| Windows mode on a real KVM host | Needs license, KVM | `winmode/` |

## Open decisions (for the maintainer)

| # | Decision | Recommendation |
|---|---|---|
| 1 | Bootloader parity: Limine and rEFInd cannot count boot failures. | Keep honest: say so in the installer text, recommend systemd-boot or GRUB, and give Limine/rEFInd the same recovery entry and LTS fallback they already have. Do not build a userspace-only counter (it would hide kernel/initramfs failures). |
| 2 | LUKS visibility. | Show "Encrypt the disk" with one explanation sentence on our boot page now (default off); default-on for laptops only after the matrix passes on all four loaders. |
| 3 | `@home` snapshots. | Opt-in, Btrfs only, daily, 3 kept, excluded from system rollback; keep restic as the real backup. Not default (disk use, privacy). |
| 4 | Next Secure Boot loader after systemd-boot. | GRUB first (largest user base), then rEFInd; Limine last (config hash re-enrolment). Do this only after the sbctl wizard passed on real hardware. |
| 5 | MOK/shim path and Secure-Boot-capable live ISO (deferred). | Keep deferred; reopen only when users report they cannot enter firmware Setup Mode, and write a key-custody plan first. |
| 6 | Source offer: where published, who reviews it. | Get a legal read of `docs/SOURCE-OFFER.template.md`, attach the generated `SOURCE-OFFER.md` and `PACKAGES-*.txt` as release assets, and call the generator from `tools/prepare-release.py`. |
| 7 | Release key custody. | Offline key with a written backup and rotation note; publish the fingerprint in `UPDATE-CHANNEL.md` (already there). |
| 8 | Order of the next languages (deferred). | When unfrozen: Spanish, French, Brazilian Portuguese, Russian; first make `iso/live-language.py` and boot-language tooling data-driven so each language is a data change. |
| 9 | Gaming defaults. | Add `gamemode` and `mangohud` as optional catalog entries; do not install by default. |
| 10 | Real Windows golden image for the matrix. | Build one from a Windows 11 evaluation ISO once; store it outside git; BitLocker case stays last. |
| 11 | Voice typing and hosted docs assistant. | Skip both; privacy and size cost outweigh the value for the target audience. |
| 12 | ISO reproducibility. | Do not promise it; document pinned sources and the package inventory instead. |

## Known structural debt

| Item | Evidence | Suggested fix |
|---|---|---|
| Very large files | `desktop/config/quickshell/default/shell.qml` (9236 lines), `desktop/lib/windoesnot/system_tools.py` (1960), `desktop/config/hyprdesk/hyprdesk.py` (4933), `CopilotPanel.qml` (5311), `Settings.qml` (3214) | Split by feature, `system_tools.py` first (root actions mixed with status readers). |
| Package lists duplicated in four places | `iso/packages-extra.txt`, `packaging/PKGBUILD.in` `depends`, `iso/software/components.json` / `catalog.json`, `iso/installation.py` (`BOOT_PACKAGES`, `BTRFS_PACKAGES`) | One source file, generate the others; `tests/test-pkgbuild-depends.py` already checks part of it. |
| Docs hidden by a `.gitignore` whitelist | `.gitignore` ignores `/docs/*` and re-allows each file by name; a new doc silently stays untracked | Invert: track `docs/`, ignore only `docs/private/`. |
| Offline tests red without tools | ~89 tests fail on a bare container (quickshell, qmllint, magick, rsvg-convert, gi) per `docs/WORKSTATION-TEST-PLAN.md`; `tools/validate-desktop.py` failed in this container | Mark tool-dependent tests as skipped with a reason, keep one "all tools" CI job. |
| C++ installer code untested in CI | `WINDOESNOT_SKIP_CPP_TESTS=1` in `.github/workflows/tests.yml` | Add a Calamares-less compile check of the widgets. |
| Sub-repositories invisible here | `/store/`, `/network/` etc. are ignored and pinned in `sources.json`; the firewall helper and DNS page live there | Keep the pin table current; list what each sub-repo owns in `docs/`. |
| Stale statements in older docs | `docs/SECURE-BOOT-PLAN.md` §1-2 ("nothing signs anything") predates `secureboot.py`; `docs/LAPTOP-AUDIT.md` §2 still says MISSING for rows now implemented (idle, battery alerts, lid, hibernation, touchpad, Fn keys, Win+P); `docs/WORKSTATION-TEST-PLAN.md` says LAPTOP items 5-10 are not done, the DNS page is unmerged and `brightnessctl` is not a dependency (all fixed: `sources.json` pins, `packaging/PKGBUILD.in:43`); `docs/DIFFERENCES-FROM-CACHYOS.md` cites 194 lines in `iso/packages-extra.txt` (now 203) | Update or add a banner pointing here; this file wins on conflict. |
| Mixed documentation language | `tools/vm-test/README.md` is German, most other docs English | Translate when next edited. |

## How to update this file

1. Change a row's status only after checking the code or a test run; put the file path in the evidence column, never "see docs".
2. When a feature lands, flip its row in the same commit and move any hardware caveat to "Needs real hardware".
3. New idea: add a row with an origin tag, status OPEN, one line. Decisions go to "Open decisions" with a recommendation; remove them once decided and record the outcome in the row (DEFERRED or NOT-PLANNED with the reason).
4. Keep every row to one line. Older audits (`docs/*-AUDIT.md`, `docs/SECURE-BOOT-PLAN.md`) keep the detail; this file only holds status.
