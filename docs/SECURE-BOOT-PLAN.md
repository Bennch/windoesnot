# Secure Boot plan

Status: planning document from reading code. Phase 0/1 are implemented since (see section 10 and `desktop/lib/windoesnot/secureboot.py`); statements below that say nothing signs or enrols describe the state before that work. Nothing here was run in a VM or on hardware, and no Secure Boot
firmware has ever booted a WinDoesNot image. Every statement is tagged:
**[code]** = read in our tree, **[assumed]** = follows from how the tool or firmware normally behaves (from upstream
documentation and general knowledge, not checked here), **[untested]** = needs the test plan in section 8.
Package behaviour of CachyOS packages (section 3) is **[assumed]** throughout: those packages are not part of this repository.

## 1. Summary

- Today WinDoesNot does not support Secure Boot. README.md and CONTRIBUTING.md say "not tested"; `docs/HARDWARE.md` has an untested column. **[code]**
- What exists is detection only: the installed system shows the state in Settings > Security (`desktop/lib/windoesnot/security_status.py`), the CachyOS anti-cheat check reads it (`eac_check.py`), the boot-menu reuse code refuses to touch a Windows boot menu while it is on (`iso/boot_environment.py:175`), and the live-session snapshot boot has an error message that guesses Secure Boot blocks kexec (`recovery.py:310`). Nothing signs anything, nothing enrols keys, and no tool of ours calls `sbctl`, `sbsign` or `mokutil`. **[code]**
- Recommended: **option (a), own keys with sbctl, per machine, enrolled from the installed system**, delivered in phases (section 7). Option (d) (detect and explain) is phase 0 and is cheap. Option (b) is a possible later addition for users who cannot enter firmware setup mode. Option (c) is out of reach for a one-person project.
- The biggest unknowns are NVIDIA prebuilt modules under kernel lockdown, the BitLocker recovery prompt after a key change, and whether our kexec snapshot boot still works. All three need a test before anything is promised to users.

## 2. What already exists in the repository

| Area | What the code does | Evidence |
|---|---|---|
| Secure Boot state, installer side | `secure_boot()` reads the `SecureBoot-*` efivar; `probe()` returns `unavailable: ['Secure Boot']` and stops, so the Windows boot-menu reuse is never offered with Secure Boot on | `iso/boot_environment.py:91,175` **[code]** |
| Shim awareness | The boot-menu probe accepts a `shimx64.efi` entry only when a `grubx64.efi` and a GRUB stub config sit next to it (a foreign distribution's layout). It says nothing about our own installs | `iso/boot_environment.py:211` **[code]** |
| Secure Boot state, installed system | `check_secure_boot()` reports `on`, `off`, `setup` (setup mode) or `unknown`; warn state for off and setup | `desktop/lib/windoesnot/security_status.py:159` **[code]** |
| EAC prerequisite check | `check_secure_boot()` is OK only in setup mode, and "enabled" counts as not-ok before `eac-setup` ran. The kernel check expects `linux-cachyos-eac`, `lockdown=integrity` and `module.sig_enforce=1` on the command line | `desktop/lib/windoesnot/eac_check.py:57,118`; `KernelCategory.qml:79` **[code]** |
| `eac-setup` | Called from Settings in a terminal (`sudo eac-setup`, `sudo eac-setup boot`). The tool itself is not in `iso/packages-extra.txt` or `packages-remove.txt`; it comes with a CachyOS package that we neither add nor remove | `KernelCategory.qml:111`; grep over `iso/*.txt` **[code]** |
| kexec | `kexec-tools` is in `iso/packages-extra.txt`. `recovery.py` tries `kexec -s -l` (kexec_file_load) first, then `kexec -l`, and maps failure to a "does Secure Boot block kexec?" message | `iso/packages-extra.txt:175`; `recovery.py:306-311` **[code]** |
| Loader messages under Secure Boot | The German Limine translation contains Limine's own Secure Boot messages ("no hash is associated", "failed to set UEFI secure boot state"): Limine enforces hashes for files and config when Secure Boot is on | `iso/boot-language/limine-de.json:113-181,623` **[code]** |
| Windows mode (VM) | `winmode/winmode/ovmf.py` builds OVMF vars with Secure Boot and keys enrolled via `virt-fw-vars --enroll-redhat --secure-boot`, for the *guest*. A useful reference for the test plan, unrelated to booting WinDoesNot itself | `winmode/winmode/ovmf.py:85` **[code]** |
| Installer | `iso/installation.py` installs `grub os-prober` / `refind` / `systemd-boot-manager` / `limine limine-mkinitcpio-hook`. No signing package, no `sbctl`, no UKI generation of our own. `iso/recovery_entries.py` adds boot entries for the CachyOS recovery UKI `EFI/Linux/cachyos-recovery.efi` | `iso/installation.py:24-29`; `iso/recovery_entries.py:1-25` **[code]** |
| Layout | `/boot` is the FAT ESP (1024 MB) for every bootloader, kernel and initramfs on it, unencrypted (see `docs/ENCRYPTION-AUDIT.md` section 2) | **[code]** |
| `sbctl`, `shim`, `mokutil`, `sbsign`, `ukify` | Not referenced anywhere in code, packages or tests (grep) | **[code]** |

## 3. What the CachyOS packages assume

Named in the task: `cachyos-eac-signing-key`, `systemd-boot-cachyos-signed`, `sbctl-batch-sign`, `eac-setup`. None of them is in this repository, so the following is **[assumed]** from the CachyOS wiki and package names and has to be checked against the package file lists (`pacman -Fl`, `pacman -Qip`) and PKGBUILDs before any design depends on it:

- `eac-setup` is the CachyOS script for the Easy Anti-Cheat prerequisites. Our check shows what it needs: UEFI, TPM 2.0, IOMMU table, **Secure Boot in setup mode** (it creates and enrols keys itself), systemd-boot or Limine as boot manager (`boot_manager` row), the `linux-cachyos-eac` kernel, and a boot with `lockdown=integrity module.sig_enforce=1`. **[code]** for the checks, **[assumed]** for what the script does with them (sbctl key creation, signing, enrolment).
- `sbctl-batch-sign` and `cachyos-eac-signing-key` are assumed to be the signing side of that flow: sign the EAC kernel and boot files in one pass, and ship the *public* certificate used for signing the EAC kernel's modules. Whether the key pair is per machine or CachyOS-wide is not known here; **if CachyOS signs kernels with its own key, that key is not in the firmware `db` of a user's machine and Secure Boot would reject it unless the user enrols it.**
- `systemd-boot-cachyos-signed` is assumed to provide a systemd-boot binary signed by CachyOS, to be re-signed or replaced by a local signature.

Consequences for us: (1) a user who runs `eac-setup` has already done option (a) by hand, and our own flow must not fight it (same key store, `/var/lib/sbctl` **[assumed]**, same hook). (2) Two flows signing the same files is harmless; two flows creating different key sets is not, because the second `sbctl enroll-keys` needs setup mode again. Our wizard must detect an existing `sbctl status` "installed" key set and reuse it. (3) The EAC kernel switches to `module.sig_enforce=1`, which is the case that breaks unsigned third-party modules (section 5). **[assumed]**

## 4. The options

### (a) Own keys with sbctl

Generate a key set on the machine (`sbctl create-keys`), enrol it into the firmware together with Microsoft's keys (`sbctl enroll-keys -m`, keeps Windows and most option ROMs bootable), sign bootloader, kernel(s) and, ideally, a unified kernel image with `sbctl sign -s`, and let the `sbctl` pacman hook re-sign on every update. Requires the firmware to be in **setup mode** (user clears the platform key in firmware setup) for the enrolment. All of this is **[assumed]** upstream sbctl behaviour.

- Effort: medium. A Settings wizard ("Enable Secure Boot") that checks `sbctl status`, runs create/enrol/sign, shows the firmware steps, and a verify step. Installer change: install `sbctl` (about 1 package, in the Arch repos **[assumed]**) and add it to the offline closure (`BOOT_EXTRA_PACKAGES`).
- User experience: install with Secure Boot **off** (the live ISO cannot boot under Secure Boot anyway, see section 6), reboot, open Settings > Security, press the button, follow two firmware steps (enter setup, clear keys / enable setup mode), reboot, done. No MOK blue screen. For a Windows switcher the firmware step is the hard part: names differ per vendor ("Reset to setup mode", "Clear Secure Boot keys", "Custom mode").
- Security value: real only if the initramfs is covered. With the current layout (kernel plus initramfs as separate files on an unencrypted ESP) Secure Boot verifies the kernel but not the initramfs, so an attacker with disk access can still replace it. Closing that needs a **unified kernel image** (initramfs, kernel, command line in one signed PE) built by mkinitcpio `ukify`/preset. **[assumed]** This is a change of our boot layout (entries for snapshots, `recovery_entries.py`, Limine/rEFInd entry tools). Without it the honest wording is "protects the boot chain up to the kernel", not "protects against evil maid".
- BitLocker: see section 5.
- Feasibility per bootloader: see the table below.

### (b) shim + MOK (signed shim from the AUR)

A Microsoft-signed shim (package `shim-signed` in the AUR, repackaged from a distribution's shim **[assumed]**) is loaded by the firmware, shim loads a second stage signed with a key in the MOK list, the user enrols that key through MokManager (`mokutil --import`, reboot, blue screen, one-time password). The firmware `db` stays untouched.

- Who signs: the second stage (bootloader, kernel) must be signed with a key that is not the shim vendor's. It must be a **per-machine key generated at install time** (`sbsign`/`openssl`); a project-wide private key would be a skeleton key for every installation and must not exist. Signing is then the same pacman-hook problem as in (a), with `sbsign` instead of `sbctl`.
- Effort: high. Packages from the AUR (the build is offline-first; AUR packages would need to be built and shipped as ours, with THIRD-PARTY and source-offer implications), ESP layout with `shimx64.efi` as `BOOTX64.EFI` and our NVRAM entry, SBAT handling, MokManager UX. The existing probe code already knows the shim layout of *other* distributions (`boot_environment.py:211`), which is no help for ours.
- UX: works without touching firmware keys, which is the main attraction (no setup mode, **no change to PK/KEK/db**). The blue MokManager screen is unfriendly and appears at first reboot, in English, with a one-time password the user must type. A Windows switcher will find it alarming; needs screenshots in our help pages.
- BitLocker: no firmware key change, so the Windows side is expected to be unaffected **[assumed]**; must still be tested.
- Per bootloader: GRUB works with shim when GRUB is installed with the shim-lock verifier (Arch wiki pattern); systemd-boot works through shim for the kernel/UKI it loads; rEFInd has explicit shim support in `refind-install`; Limine's support for chain-loading from shim is **untested** and unknown to us. All **[assumed]**.
- Verdict: a fallback for hardware where the user cannot or will not enter setup mode. Not first.

### (c) Microsoft-signed shim submission

Submit our own shim to the shim-review process and then to Microsoft's signing service. Requirements, **[assumed]** from the public process (to be re-read on `github.com/rhboot/shim-review` before acting): a reproducible shim build, an EV code-signing certificate and a Microsoft partner account, a vendor certificate whose private key lives in an HSM or similar, SBAT metadata, a kernel with lockdown and the signed-module policy, a documented policy on second-stage signing, security contacts, and an approved review by volunteer reviewers, which takes months. The Microsoft UEFI CA 2011 and the 2011 KEK have limited remaining lifetime during 2026 and machines are being moved to 2023 CAs; whether a new shim signed only under the 2023 CA boots on older firmware must be checked, **[assumed]**, **[untested]**.

- Effort: very high and recurring (every shim, grub, kernel vulnerability revocation round is a new submission).
- Our own problem is deeper: our kernels and NVIDIA modules come from CachyOS, not from us. We would have to sign binaries we do not build and take responsibility for their vulnerabilities. This is why probably no one-person Arch-based derivative has done it.
- Verdict: out of reach. Do not plan for it.

### (d) Do nothing, but detect and explain

Show the state, tell the user plainly that WinDoesNot does not boot with Secure Boot on (live ISO) or is untested (installed system), and link to a help page for disabling it.

- Effort: low (mostly already done, see section 2). Missing: an explicit installer notice (the installer currently does not check the state; only the boot-menu reuse does), a README and help-page sentence, and a Settings > Security explanation that says "off is expected" instead of a warning.
- UX: Windows users with BitLocker must disable Secure Boot in firmware to boot our ISO; **turning Secure Boot off can itself trigger BitLocker recovery** (section 5). The help page has to say: have your recovery key ready.
- Verdict: phase 0, always needed as the fallback text.

### Comparison

| | (a) sbctl | (b) shim + MOK | (c) MS shim | (d) detect only |
|---|---|---|---|---|
| Effort | medium | high | very high | low |
| Firmware keys change | yes (PK/KEK/db) | no | no | no |
| Works without setup mode | no | yes | yes | n/a |
| Needs project key custody | no (per machine) | no (per machine) | yes (HSM) | no |
| First-boot UX | firmware steps | MokManager screen | none | none |
| Live ISO boots under Secure Boot | no | no (our ISO is not shim-signed) | yes, if shim-reviewed | no |
| Realistic for us | yes | later | no | yes |

## 5. Cross-cutting impact

**BitLocker and dual boot.** Windows with TPM-bound BitLocker normally seals to PCR 7 (Secure Boot state and the certificates used for verification) in the default configuration, **[assumed]**. Consequences:

- Turning Secure Boot off or on, clearing the platform key, and enrolling new `db` entries all change PCR 7, so Windows can ask for the **48-digit recovery key** at its next boot. After entering it Windows reseals. This is **expected, not damage**, but a Windows switcher who lost the key is locked out of Windows. **[assumed]**, whether it happens for `sbctl enroll-keys -m` specifically (Microsoft keys kept, one extra `db` entry) is **[untested]**, and firmware differs.
- Option (b) leaves the firmware key databases alone, so Windows should not notice. **[assumed]**, **[untested]**.
- Required UI wording before any key change: "Make sure you know your BitLocker recovery key (account.microsoft.com/recoverykey) before you continue". The installer already mentions BitLocker for shrinking (`windoesnotboot/BootSelectionWidget.cpp:216` per ENCRYPTION-AUDIT). **[code]**
- Test: Windows VM with swtpm and BitLocker (`tools/vm-test/winvm/` exists for Windows VMs **[code]**, whether it can host BitLocker with a vTPM is **[untested]**), then enrol keys from a Linux install on the same OVMF vars and see whether Windows prompts.

**DKMS and NVIDIA modules.** `iso/packages-extra.txt` lists no NVIDIA or DKMS packages; the driver is chosen at install time by chwd (`iso/modules/windoesnotsystem/main.py` and `iso/system_setup.py` run `chwd --autoconfigure`). **[code]** The profile names our code knows are `nvidia-open-dkms`, `nvidia-open-dkms.prime` and `nouveau`. **[code]** The name `nvidia-open-dkms` suggests that chwd may install a DKMS-built module on some paths, whereas the CachyOS NVIDIA packages are described as prebuilt per kernel (`linux-cachyos-nvidia-open` style). Which of the two a given install gets is **not established here**; read the chwd profile and the package it pulls in before the test. **[assumed]**

With Secure Boot on, the Arch/CachyOS kernel is expected to enter lockdown (`integrity`), which refuses unsigned or badly signed modules. **[assumed]** A prebuilt module signed with the kernel's build-time key loads (the matching public key is in the kernel). A DKMS module is built on the user's machine and is signed with nothing by default, so it will not load and the desktop falls back to nouveau or software rendering, unless DKMS is configured to sign with a key the kernel trusts (an sbctl key in `db` may be accepted through the platform keyring, `CONFIG_INTEGRITY_PLATFORM_KEYRING`; `dkms` `sign_tool` / `mok_signing_key` settings). **[assumed]**, **[untested]** The EAC flow's `module.sig_enforce=1` is the strict variant of the same rule (`eac_check.py:118`). **[code]** This must be tested on real NVIDIA hardware, for the open and proprietary variants, before Secure Boot is announced. The same applies to any DKMS module a user adds later (VirtualBox, v4l2loopback): the wizard needs a documented signing hook.

**kexec (`recovery.py`, live-session snapshot boot).** Under Secure Boot the kernel lockdown disables the classic `kexec_load` **[assumed]**; `kexec_file_load` (`kexec -s`) is allowed only for a kernel image whose signature verifies against a trusted keyring **[assumed]**. Our code already tries `-s` first (`recovery.py:306`). Consequence for option (a): a snapshot's kernel is a copy of the kernel file as it was at that time, signed by our key if signed at install, so it should load; kernels that were never signed (old snapshots from before Secure Boot was enabled) will not, and the user-visible message "does Secure Boot block kexec?" is then correct. The permanent rollback path is unaffected (it does not use kexec). Test it (section 8, step 7). The live session itself would use the ISO's kernel, which is not signed by anyone the firmware trusts (section 6).

**Recovery entries and the CachyOS recovery UKI.** `recovery_entries.py` points boot entries at `EFI/Linux/cachyos-recovery.efi`, a CachyOS-built UKI we cannot rebuild **[code]**. Under (a) we must sign it with our key (the signature changes the file; the package hook must re-sign after each update of the recovery package, and the add-on `root.addon.efi` in `cachyos-recovery.efi.extra.d` must be signed too, **[assumed]**). Under Secure Boot without that step, the recovery entry will be refused by the firmware.

**Per bootloader (installed system).**

| Bootloader | Signing under (a) | Notes | State |
|---|---|---|---|
| systemd-boot | sign `systemd-bootx64.efi` and `BOOTX64.EFI` copy, kernels or UKIs | Best fit: UKIs in `EFI/Linux/` are auto-discovered; `bootctl` can install signed; unsigned initramfs problem solved by UKIs. Snapshot entries are written by `sdboot_snapshots.py` as type-1 entries with separate kernel and initramfs copies, which would have to be signed or turned into UKIs | **[assumed]**, **[untested]** |
| GRUB | sign `grubx64.efi` (installed without the shim-lock verifier for the sbctl path), kernel | GRUB reads kernel and initramfs itself; kernel verified when GRUB's `shim_lock`/ verification is on, initramfs is not. Core image needs all modules built in; our themes and `grub-btrfs` snapshot menu need testing | **[assumed]**, **[untested]** |
| rEFInd | sign `refind_x64.efi`, **each driver in `drivers_x64`** (btrfs), kernel | `refind-install` has options for local keys; `refind-btrfs` snapshot stanzas point at kernel copies | **[assumed]**, **[untested]** |
| Limine | sign `BOOTX64.EFI`, then `limine enroll-config` so the config hash is baked into the binary; wallpaper and fonts need hashes or are skipped (our own translated messages show exactly that, `limine-de.json:113,117,181`) | Limine enforces hashes strictly. `limine-snapper-sync` rewrites the config on every snapshot, which changes the hash and needs re-enrolment on every change | **[code]** for the messages, rest **[assumed]**, probably the hardest of the four |

## 6. The live ISO

The live ISO is the CachyOS live image with our changes, built by archiso (`tools/prepare-profile.py`). Its boot files and kernel are not signed by a key in any retail firmware's `db`; the CachyOS project documentation tells users to disable Secure Boot for the live image **[assumed]**. For us this means: the first boot of WinDoesNot always needs Secure Boot **off**, whichever option we pick, unless we do (c). That is why the recommended flow in (a) is install first, enrol later.

Making the ISO itself bootable under Secure Boot (shim + MOK with a fixed ISO key) means shipping a project-wide private key for signing releases (an ISO key, held by the maintainer offline); the key would only be able to boot the live medium, and the user would have to enrol it. **Maintainer decision** (section 9).

## 7. Recommended path

**Phase 0: detect and explain (days).**
- Installer: show a notice when `secure_boot()` is true at installation time (live session cannot normally be here). When the *installed* system runs with it off, Settings > Security says "Secure Boot is off. That is the supported state today."
- README/help: one paragraph on disabling Secure Boot, BitLocker recovery key warning.
- No signing code.

**Phase 1: sbctl on systemd-boot, opt in, from Settings (weeks).**
- Add `sbctl` to the installed system (and to the offline closure). No key is created at install time.
- Settings > Security wizard: checks `sbctl status`, reuses an existing key set (e.g. from `eac-setup`), explains setup mode and BitLocker, runs `sbctl create-keys`, `enroll-keys -m`, `sign -s` for bootloader, kernels and recovery UKI, verifies with `sbctl verify` and the efivar state, and offers "undo" instructions (clear keys in firmware).
- Pacman hook coverage: the standard `sbctl` hook plus a hook for the recovery UKI.
- Scope: systemd-boot only; GRUB, rEFInd, Limine show "not supported yet" in the wizard. systemd-boot is the best fit (UKI support, simple binary).
- Gate: NVIDIA, snapshot kexec and BitLocker tests in section 8 pass or are documented as limits.

**Phase 2: UKI and the remaining loaders (months, only if phase 1 is used).**
- Build UKIs for every kernel (mkinitcpio preset/ukify), adapt `sdboot_snapshots.py` and `recovery_entries.py`.
- Add GRUB and rEFInd (driver signing), Limine last (config hash re-enrolment on every snapshot change).

**Phase 3 (optional): shim + MOK fallback, and a Secure-Boot-capable live ISO.** Only with a real user need, and with the key-custody decisions in section 9.

Not planned: (c).

## 8. QEMU test plan (OVMF Secure Boot variants)

Reference: `tools/vm-test/` (`README.md`, `winvm/`) and `build-and-run.sh`, which today starts OVMF with `OVMF_CODE.4m.fd` and a copy of `OVMF_VARS.4m.fd` (no Secure Boot) **[code]**. All steps **[untested]**. Names of the secboot files differ between distributions; on Arch `edk2-ovmf` provides `OVMF_CODE.secboot.4m.fd` **[assumed]**.

Setup common to all steps:
- Machine: q35 with SMM (`-machine q35,smm=on`), Secure Boot code image `OVMF_CODE.secboot.4m.fd` as read-only pflash with `-global driver=cfi.pflash01,property=secure,value=on`, a private copy of the variable store, `-device tpm-tis` backed by `swtpm` where noted.
- Two variable stores: **empty** (`OVMF_VARS.4m.fd`, Secure Boot not yet enforcing, platform key absent = setup mode) and **keys enrolled** (made with `virt-fw-vars --enroll-redhat --secure-boot`, the way `winmode/winmode/ovmf.py:85` does, or with Microsoft's keys if the installed `virt-firmware` offers them **[assumed]**).
- Add a `--secure-boot` switch to `build-and-run.sh` that selects these files, instead of a second script.

Steps:
1. **Baseline negative.** Boot the current ISO with the keys-enrolled store. Expected: firmware refuses the boot files. Documents the Phase 0 text.
2. **Install in the empty-keys VM** (Secure Boot code image but setup mode), systemd-boot, btrfs. Confirm `SetupMode`=1 via `efivar` or our Settings page.
3. **Run the Phase 1 wizard.** Expected: `sbctl status` installed and enrolled, `sbctl verify` clean, reboot with `SecureBoot`=1, desktop starts, Settings > Security shows "on".
4. **Update flow.** `pacman -S linux-cachyos` reinstall (or a kernel update) and check that the hook re-signs; boot again.
5. **Tamper test.** Replace the kernel on the ESP with an unsigned copy; expected: boot refused or the entry skipped. Then restore.
6. **GPU modules.** VM with a passthrough or at least check the prebuilt NVIDIA module package with `modinfo` for `sig_id`/`signer` and `dmesg` lockdown lines; on real hardware load the module with Secure Boot on and with `module.sig_enforce=1`. Record results in `docs/HARDWARE.md`.
7. **kexec.** In the installed system boot a restore point through `recovery.py` (snapshot boot) once with a signed and once with an old unsigned kernel; confirm the message in the second case.
8. **Recovery UKI.** Boot "WinDoesNot Recovery" before and after signing.
9. **Other loaders.** Repeat 2 to 5 per bootloader (GRUB, rEFInd, Limine) as they are added; Limine config-hash behaviour after a snapshot sync.
10. **BitLocker.** Windows VM with swtpm and BitLocker enabled on the same OVMF vars (next to the Linux install), enrol keys from Linux, boot Windows: does it ask for the recovery key? Repeat with Secure Boot toggled off and on, and with option (b) once it exists. Real hardware repeat with a disposable Windows installation.
11. **Undo.** Clear keys in OVMF setup, confirm the system still boots with Secure Boot off and the wizard shows the right state.

## 9. Decisions needed from the maintainer

1. Go for phase 0 (text only) now, and phase 1 (sbctl wizard, systemd-boot only) after it? Or keep Secure Boot out of 0.3?
2. Is "protects the boot chain up to the kernel" an acceptable claim for phase 1, or must UKIs (phase 2) come first before we mention it?
3. Per-machine keys only (recommended), or any project-held signing key (e.g. for an ISO that boots under Secure Boot)? A project key needs offline custody and a revocation plan.
4. May the wizard clear nothing itself and only guide the user into firmware setup mode (recommended), or should it use `fwupd`/vendor tools where available?
5. How do we treat `eac-setup` users: detect the existing key set and take it over, or refuse to touch a machine where `eac-setup` ran?
6. Is the AUR shim route (b) acceptable at all, given the source-offer and offline-build effort of shipping AUR packages?
7. Who owns the BitLocker test on real hardware (needs a spare Windows laptop and its recovery key)?
