# Laptop readiness audit

> Update: gaps 1-10 below have been implemented since this audit was written (idle/lock, battery alerts, lid and power button, hibernation, touchpad, Fn keys, display modes, hybrid GPU info, airplane mode, captive portal, RTC). Rows marked MISSING in section 2 are historical; see ROADMAP.md for the current status.

Status: audit from reading code, nothing was run on a laptop. Branch state: `claude/bold-carson-44sqx9` (with the fingerprint and SDDM work).
Evidence tags: **[code]** = read in this repo (file:line), **[assumed]** = follows from upstream defaults of CachyOS/systemd/UPower/libinput/Hyprland but not verified here, **[nothing found]** = searched the repo and found no trace, **[unknown]** = test on a laptop.
Classes: **HAVE** (works by design), **PARTIAL**, **MISSING**, **NEEDS-HW** (cannot be judged from code). Rows marked **(+)** are additions to the maintainer's checklist.

Limits of this audit: the installed system also contains the CachyOS base package set, which is not in this repo (`iso/packages-extra.txt` only lists what we add on top; `iso/packages-remove.txt` what we remove). Whether `brightnessctl`, `playerctl`, `sof-firmware`, `alsa-ucm-conf`, `intel-ucode`/`amd-ucode`, `thermald`, `bolt`, `iio-sensor-proxy` or `zram-generator` are present therefore comes from the base and is **[unknown]** until `pacman -Q` is run on an installed system. The first command of the test plan checks all of them.

## 1. Summary

85 checklist rows classified (rows tagged "(assumed)" are counted under the class they are assumed to be): **HAVE 24, PARTIAL 12, MISSING 38, NEEDS-HW 11**. The system has the pieces for a basic laptop (battery tray and popup, power profiles, brightness incl. DDC, Wi-Fi/Bluetooth panels, fingerprint, monitor hotplug profiles, printing), but the *policy* layer is missing: idle/lock/lid/sleep/hibernate/low-battery behaviour is left to upstream defaults, and the Fn row and touchpad are only half covered. Nothing here was run on a laptop; the README also lists other laptops as untested (`README.md:100`).

### Top 10 gaps for a Windows switcher on a laptop (ranked by user impact)

| # | Gap | Why it hurts | Suggested fix | Effort |
|---|---|---|---|---|
| 1 | **No automatic screen lock, no lock on suspend/lid close.** No `hypridle.conf` anywhere in the repo (only the package is installed: `iso/software/components.json:21`, `iso/packages-extra.txt:7`); `security_status.py:169-179` reports "screen lock off". `Super+L` is the only way to lock; the power menu's Sleep runs plain `systemctl suspend` (`shell.qml:8066`). | A laptop that suspends in a café and resumes unlocked; also no screen-off or dim on idle, so the display drains the battery. | Ship `/etc/hypr/hypridle.conf`: `before_sleep_cmd = loginctl lock-session`, `lock_cmd` = our `lock.sh`, listeners dim at 2 min, screen off at 5 min, optional suspend at 15 min on battery. Expose timeouts in Settings > Power. | M |
| 2 | **No low/critical battery notification and no configured critical action.** Only a red glyph at <=15% (`BatteryTrayIcon.qml:17`). UPower's own default policy applies **[assumed]** and its default action (hybrid sleep / hibernate) needs swap, which we do not create (gap 4). | Laptop dies at 0% without warning and with unsaved work. | Small QML/py watcher on `UPower.displayDevice` (already imported in `shell.qml:7`) sending swaync notifications at 20/10/5%; set `/etc/UPower/UPower.conf` `CriticalPowerAction` to something that works without swap (PowerOff, or HybridSleep once swap exists). | S |
| 3 | **No lid-close, power-button or docked policy of ours.** No logind drop-in for laptops (only Windows mode's `InhibitDelayMaxSec`, `winmode/data/logind/50-windoesnot-winmode.conf`), no Hyprland `switch:` binds. logind defaults (suspend on lid, ignore when docked, power button = poweroff) **[assumed]**. With an external monitor and closed lid the internal panel is not disabled by Hyprland. | Lid closed on a dock: internal panel stays on as a hidden extra monitor, windows land on it; power button instantly shuts down. | Drop-in `logind.conf.d`: `HandlePowerKey=suspend`, `HandleLidSwitchExternalPower=suspend`, `HandleLidSwitchDocked=ignore`; Hyprland `bindl = ,switch:on:Lid Switch` to disable `eDP-1` when another monitor exists. | M |
| 4 | **No swap, so no hibernation** (`docs/ENCRYPTION-AUDIT.md` §2, §5: `initialSwapChoice: none`, `userSwapChoices: [none]`); no `resume=`/resume hook; no Hibernate entry in the shell's power menu. | Windows users expect Hibernate / "battery lasts overnight in sleep". No deep fallback when s2idle drains 3-5 %/h. | Installer: swap file/partition >= RAM (btrfs swapfile with `btrfs filesystem mkswapfile`), add `resume=` + `resume_offset=`, `resume` hook, Hibernate in power menu, `HandleLidSwitch=suspend-then-hibernate` option. Needs a LUKS-aware test. | L |
| 5 | **Touchpad: only 3 toggles** (natural scroll, disable while typing, tap to click: `InputCategory.qml` touchpad block, `hypr_state.py:72-74`). No pointer speed for touchpad, no click method (areas vs clickfinger), no palm/two-finger/middle-click options, no gesture settings. Global `input.force_no_accel=1` and `accel_profile=flat` (`reference.lua`, options block) apply to every device incl. touchpads **[code]**; whether this feels dead on a touchpad is **[unknown]**. | The most-used input device of a laptop; flat, non-accelerated touchpads feel wrong to Windows users. | Per-device `hl.device` block for touchpads: adaptive accel, `scroll_factor`, `clickfinger_behavior`, speed slider; keep flat for mice. Add 2 gestures (pinch zoom, 4-finger). | M |
| 6 | **Hybrid graphics: no mode switch, no PRIME offload helper, no dGPU power policy.** `chwd` installs drivers; Settings > Kernel manages nvidia-open per kernel (`system_tools.py:44`); LACT popup shows load (`gpu_status.py`). Nothing for supergfxctl/`prime-run`, no per-app "use dGPU" in the Store/menu. | Battery life on Intel/AMD+NVIDIA laptops is the classic Linux pain; also external-monitor-on-dGPU-port black screens. | Document and test `nvidia-prime`/`prime-run` and `nvidia` runtime PM (`NVreg_DynamicPowerManagement=0x02`, udev rule); consider `supergfxctl` integration later. Test matrix first. | L |
| 7 | **Function keys missing:** no `XF86RFKill`/`XF86WLAN`/`XF86Bluetooth` (airplane mode), `XF86Display` (and `Super+P` is the colour picker, `bindings.lua:17`), `XF86TouchpadToggle/On/Off`, `XF86KbdBrightnessUp/Down`, `XF86Sleep`, `XF86PowerOff`, `XF86Launch*`. Brightness keys exist (`bindings.lua:64-65`) but show **no OSD** **[nothing found]**. | Half the Fn row does nothing; user cannot tell whether brightness changed. | Add the binds (`rfkill toggle`, `brightnessctl -d '*kbd_backlight*'`, `hyprctl keyword device[...]:enabled`), airplane toggle tile, brightness OSD reusing the volume OSD window. Move colour picker, add `Super+P` project menu. | S |
| 8 | **No external-display modes: no Win+P** (mirror / extend / second only / PC only), no mirror option in Monitors settings (`MonitorsCategory.qml` has resolution, rate, rotation, scale, primary, VRR, profiles but no mirror). Per-combination profiles with hotplug **do exist** (`display_profiles.py`). | Presenting from a laptop is a top-3 laptop task; Windows users press Win+P. | Small popup like the snap overlay: `hyprctl keyword monitor name,preferred,auto,1,mirror,eDP-1` etc.; save as profile. | M |
| 9 | **Wi-Fi extras missing:** no airplane mode, no captive-portal detection/login (NM connectivity check not configured; `iso/config/NetworkManager/conf.d` has only DNS and mDNS), no saved-networks list/forget or hotspot in the panel **[nothing found in NetworkPanel.qml]** (fallback: `nm-connection-editor` is installed), no regulatory-domain setting. | Hotel/airport/university Wi-Fi shows "connected" but nothing loads; user cannot find "forget network". | Enable `[connectivity]` in an NM drop-in plus a notification action opening the portal in the browser; add saved-networks and hotspot rows; set `REGDOMAIN` via Settings language/region. | M |
| 10 | **No time-zone auto-detect and no dual-boot RTC handling.** Time zone is a manual list (`Settings.qml:662`); no geoclue/`automatic-timezoned` **[nothing found]**; no `set-local-rtc` logic **[nothing found]**. | Travelling laptop shows the wrong time; dual-boot with Windows (our target audience) shifts the clock by the UTC offset after every boot into the other OS. | Offer "set time zone automatically" (geoclue + `timedatectl`); installer/first-run option "Windows is on this PC: keep hardware clock in local time" (`timedatectl set-local-rtc 1` — or tell Windows to use UTC). | S-M |

Also important, just below the top 10: suspend/resume itself and Wi-Fi/Bluetooth/GPU after resume are **unknown until tested** (we ship nothing that configures them; `check_suspend()` in `windoesnot-diagnose:266` only greps the journal), no power-saving tuning beyond power-profiles-daemon's manual profile (no AC/battery auto switch, no thermald/intel-lpmd), no battery charge limit, no webcam app/privacy indicator, no first-run laptop questions in the welcome app.

## 2. Full table

Class column is what a Windows switcher would get today. "File:line" are in the repo root.

### Battery and power

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 1 | Battery percentage in tray | HAVE | `shell.qml:2165-2171` (`BatteryTrayIcon` fed by Quickshell `UPower.displayDevice`, tooltip with % at `shell.qml:2291`). Tray icon is optional (`showBatteryTray`, `PowerCategory.qml` toggle). |
| 2 | Time remaining | PARTIAL | Shown in the battery popup (`BatteryPanel.qml:316-318`) and Settings > Power (`PowerCategory.qml`, from `upower -i` via `system_tools.py:458-475`). Not in the tray tooltip. Quality depends on UPower estimates **[unknown]**. |
| 3 | Charging state | HAVE | `BatteryPanel.qml:311`, `PowerCategory.qml` `batteryStateLabel`, plug glyph `BatteryTrayIcon.qml:19`. |
| 4 | Low-battery notification (e.g. 20/10 %) | MISSING | **[nothing found]**: only a red glyph <=15 % (`BatteryTrayIcon.qml:17`). `grep` for low/critical in `desktop/` finds nothing related. |
| 5 | Critical-battery action | MISSING | Not configured by us (no `UPower.conf` drop-in). Upstream UPower default **[assumed]**; its hybrid-sleep/hibernate actions cannot work without swap (row 17). **[unknown]**: what UPower falls back to. |
| 6 | Battery health (capacity vs design) | PARTIAL | `battery_info()` reads `capacity` (`system_tools.py:471`) but no UI shows it (the test fixture has it, `PowerCategory.qml` does not display it). |
| 7 | Charge limit (start/stop thresholds; ThinkPad/ASUS/Dell/Framework) | MISSING | **[nothing found]**. Kernel exposes `charge_control_end_threshold` on ThinkPad (thinkpad_acpi), ASUS (asus-nb-wmi), Framework, some Dell/LG/Huawei **[assumed]**; needs a udev/systemd oneshot plus a Settings slider. |
| 8 | Power profiles (saver/balanced/performance) | HAVE | power-profiles-daemon in `iso/packages-extra.txt:13`; `PowerCategory.qml` and `BatteryPanel.qml` call `powerprofilesctl`; unsupported profiles are greyed (`PowerCategory.qml` `supported`). |
| 9 | Auto-switch profile on AC/battery | MISSING | **[nothing found]**; ppd has no such feature itself. Needs a small UPower-watcher. |
| 10 | intel-lpmd (hybrid Intel) / thermald | MISSING | **[nothing found]** in our lists. Presence in CachyOS base **[unknown]**. |
| 11 | TLP vs ppd conflict handling | HAVE (by absence) | We ship only ppd; TLP is not in our lists, so no conflict by design. If the user installs TLP the two will fight; no guard **[nothing found]**. |
| 12 | Battery saver at low charge | MISSING | Power-saver is manual only. |
| 13 | Battery in Task Manager | HAVE (+) | `CHANGELOG.md:95` (battery in Performance tab). |

### Suspend, hibernate, lid, idle

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 14 | Suspend from UI | HAVE | Power menu: `shell.qml:8066` (`systemctl suspend`); SDDM themes have Sleep (`PowerMenu.qml`, `SystemButtonsLayout.qml`). |
| 15 | s2idle vs deep, resume reliability | NEEDS-HW | Nothing in the repo sets `mem_sleep_default`, or any quirk; kernel/firmware decide. Diagnose reports "Failed to suspend/resume" from the journal (`windoesnot-diagnose:266-270`). Test `cat /sys/power/mem_sleep`. |
| 16 | Lock on resume / before sleep | MISSING | No `hypridle.conf` shipped; no `before_sleep_cmd`; lock only via `Super+L` (`bindings.lua:11` -> `hyprlock/lock.sh`). `security_status.py:169` reports "off". |
| 17 | Hibernation (swap >= RAM, `resume=`, resume hook) | MISSING | `docs/ENCRYPTION-AUDIT.md` §2 (`initialSwapChoice: none`), §5 point 5. Hibernate exists only in SDDM themes if `sddm.canHibernate` (`SystemButtonsLayout.qml:29`), which will be false without swap/resume. Not in the shell power menu (`shell.qml` shows sign out, sleep, shutdown, restart). |
| 18 | Suspend-then-hibernate | MISSING | Needs row 17. |
| 19 | Lid close action | MISSING | **[nothing found]** (no logind drop-in, no `switch:` bind). logind default **[assumed]**. |
| 20 | Lid closed with external monitor / docked | MISSING | logind default would ignore the lid when docked **[assumed]**; Hyprland keeps the internal panel enabled. `display_profiles.py:42` knows `eDP/LVDS/DSI` as the internal panel but only for primary choice. |
| 21 | Power button action | MISSING | logind default (poweroff) **[assumed]**; not configured. |
| 22 | Screen dim / screen off / suspend on idle (+) | MISSING | No hypridle config, no DPMS handling **[nothing found]**. |
| 23 | Wake sources, Wi-Fi/BT/GPU after resume | NEEDS-HW | No quirks or resume hooks in the repo. |
| 24 | Idle inhibit while playing video/presenting (+) | NEEDS-HW | Without hypridle there is no idle to inhibit; browsers use the Wayland idle-inhibit protocol **[assumed]**. Becomes relevant with row 22. |

### Display, input, keys

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 25 | Brightness keys | HAVE | `bindings.lua:64-65` (`brightnessctl -e4 -n2 set 5%+/-`, repeating, works when locked). `brightnessctl` is **not** in `iso/packages-extra.txt` or the PKGBUILD depends; must come from the base **[unknown]**. |
| 26 | Brightness slider | HAVE | `BatteryPanel.qml:129,218` (`brightnessctl -c backlight`). |
| 27 | External-monitor brightness (DDC) | HAVE | `ddcutil` in `iso/packages-extra.txt:10`, `BatteryPanel.qml` `ddcBuses` (all DDC monitors get the slider value). Needs `i2c-dev` and permissions **[unknown]**. |
| 28 | Brightness OSD | MISSING | Volume OSD exists (`reference.lua` rule `quickshell-volume-osd`), none for brightness **[nothing found]**. |
| 29 | Auto brightness / ambient light sensor | MISSING | **[nothing found]**; `iio-sensor-proxy` not in our lists. |
| 30 | Night light | PARTIAL | Toggle, fixed 4000 K via `hyprsunset` (`BatteryPanel.qml:256`, package `iso/packages-extra.txt:8`). No schedule, no temperature slider, no sunset auto. |
| 31 | Keyboard backlight keys | MISSING | No `XF86KbdBrightness*` bind **[nothing found]**. |
| 32 | Volume / mute / mic mute / media keys | HAVE | `bindings.lua:60-67` (`wpctl`, `playerctl`; `playerctl` not in our lists **[unknown]**). |
| 33 | Airplane / `XF86RFKill` / `XF86WLAN` / `XF86Bluetooth` | MISSING | No bind, no rfkill UI **[nothing found]** (Wi-Fi radio toggle only, `NetworkPanel.qml:106`). |
| 34 | Display switch key / Win+P (mirror, extend, second only, PC only) | MISSING | `Super+P` is the colour picker (`bindings.lua:17`); no `XF86Display`; no mirror setting (`MonitorsCategory.qml`). |
| 35 | Touchpad toggle key | MISSING | No `XF86TouchpadToggle/On/Off` bind. |
| 36 | Screenshot key | HAVE | `Print`, `Super+Print`, `Super+Shift+S/R` (`bindings.lua:26-29`). |
| 37 | `XF86Sleep`, `XF86PowerOff`, `XF86Calculator`, `XF86Mail`, `XF86Launch*` | MISSING | Not bound. Low impact. |
| 38 | Touchpad: tap to click, natural scroll, disable while typing | HAVE | `InputCategory.qml` touchpad block; applied via `hypr_state.py:72-74`. Defaults: natural scroll **off** (`reference.lua` `input.touchpad.natural_scroll=false`), which matches Windows. |
| 39 | Touchpad: two-finger scroll, palm rejection | HAVE (by libinput default) | **[assumed]**, no setting; not changeable. |
| 40 | Touchpad: pointer speed, accel profile | PARTIAL | A single global sensitivity and `flat`/`adaptive` choice (`InputCategory.qml:523-610`, `hypr_state.py:66`), default `flat` + `force_no_accel=1` for all pointing devices (`reference.lua`). No separate touchpad speed. |
| 41 | Touchpad: click method (areas/clickfinger), middle-click emulation, scroll speed, tap-and-drag | MISSING | No options **[nothing found]**. |
| 42 | Gestures | PARTIAL | One gesture, 3-finger horizontal = workspace (`reference.lua` `gestures`). No pinch, no 4-finger, no settings UI. Task view/Win-Tab only via keyboard. |
| 43 | Keyboard layout, AltGr, compose, IME | PARTIAL | Layout handling exists (`desktop/bin/windoesnot-layout`, watches monitor events). Compose key and IME (fcitx/ibus) **[nothing found]** in settings or packages; default `kb_options=""`. |
| 44 | Accessibility basics | PARTIAL | `windoesnot-accessibility`: cursor size, text scale, colour filter, magnifier (`Super+=`), on-screen keyboard, reduced motion. Sticky/slow/bounce keys **[nothing found]**. |
| 45 | HiDPI per-monitor scale | HAVE | `MonitorsCategory.qml:949`; per-monitor profiles. |
| 46 | Fractional scaling quality / first-boot auto scale | PARTIAL | Scale is a manual value; default `scale=1` for the fallback monitor (`desktop/defaults/hypr-state.json`). `xwayland.force_zero_scaling=true` (`reference.lua`) means X11 apps are not scaled and are small/blurry on HiDPI **[unknown on hardware]**. |

### Connectivity

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 47 | Wi-Fi connect UI | HAVE | `widgets/NetworkPanel.qml` (nmcli scan/connect/toggle), `nm-connection-editor` and applet installed (`iso/packages-extra.txt:49-50`). |
| 48 | Saved networks / forget | MISSING | **[nothing found]** in `NetworkPanel.qml`; use `nm-connection-editor`. |
| 49 | Hotspot | MISSING | **[nothing found]**; possible via NM but no UI. |
| 50 | Wi-Fi power saving, regulatory domain | NEEDS-HW | NM default power save; no `iw reg set` / `REGDOMAIN` setting **[nothing found]**. |
| 51 | Captive portal login | MISSING | No NM connectivity config (`iso/config/NetworkManager/conf.d/` has DNS and mDNS only) **[nothing found]**. |
| 52 | Airplane mode in quick settings | MISSING | See row 33. |
| 53 | Bluetooth UI, pairing | HAVE | `BluetoothPanel` window (`reference.lua` rule `quickshell-bluetooth`), `blueman`, `bluez`, `bluez-utils` (`iso/packages-extra.txt:46-48`); `windoesnot-bluetooth-default` reconnects at login. |
| 54 | Bluetooth audio codecs (A2DP/LDAC/aptX, headset profile) | NEEDS-HW | `pipewire-audio` present (`:123`); codec packages (`libldac`, `pipewire-bluetooth`) **[unknown]**. |
| 55 | VPN client for work | MISSING | No UI, no `networkmanager-openvpn`/`-wireguard` plugin in our lists **[nothing found]** (NM native WireGuard import via `nm-connection-editor` may work **[assumed]**). |
| 56 | Dock Ethernet, USB-C/DP alt mode, Thunderbolt authorisation (bolt) | NEEDS-HW | `bolt` not in our lists; `plasma-thunderbolt` is explicitly removed (`iso/packages-remove.txt`). No Thunderbolt prompt UI **[nothing found]**; DisplayLink (`evdi`) **[nothing found]**. |

### Audio, camera, biometrics, graphics

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 57 | Audio stack | HAVE | `pipewire-pulse`, `pipewire-audio`, `pavucontrol` (`iso/packages-extra.txt`); `sof-firmware`, `alsa-ucm-conf` not listed -> base **[unknown]**. Modern Intel/AMD laptops need them. |
| 58 | Headphone-jack auto switch, mic mute LED | NEEDS-HW | WirePlumber default **[assumed]**. |
| 59 | Mic privacy (hardware mute, indicator) | MISSING | No indicator **[nothing found]**; mic mute key works (row 32). |
| 60 | Speaker EQ / laptop tuning | PARTIAL | LV2 plugin packages are installed (`lsp-plugins-lv2`, `calf`, `iso/packages-extra.txt`) but no EQ UI or EasyEffects **[nothing found]**. |
| 61 | Webcam app, privacy indicator, v4l permissions | MISSING | No camera app (no `cheese`/Snapshot) and no camera-in-use indicator **[nothing found]**. Device access via logind `uaccess` **[assumed]**. |
| 62 | Fingerprint reader | HAVE | `fprintd` (`iso/packages-extra.txt:201`), `fingerprint.py` (enroll/verify, PAM for sudo, hyprlock, optional SDDM), UI in `AccountCategory.qml`, SDDM hint (`system_tools.py:906`). Reader support depends on libfprint **[NEEDS-HW]**. |
| 63 | Hybrid graphics (Intel/AMD + NVIDIA) | PARTIAL | `chwd` (`iso/packages-extra.txt:101`), nvidia-open per kernel (`system_tools.py:44`), legacy NVIDIA via nouveau (`desktop/lib/windoesnot/old-gpu-setup`, `hwcheck.py`), LACT popup (`gpu_status.py`). No PRIME offload helper, no mode switch, no dGPU runtime-PM policy, no "run on dGPU" menu entry **[nothing found]**. External monitor on dGPU port: NEEDS-HW. |
| 64 | Hardware compatibility matrix | PARTIAL (+) | `docs/HARDWARE.md` is an empty template; README says Secure Boot, AMD and other laptops are untested (`README.md:100`). One 2010 laptop in BIOS mode was tested. |

### Thermals, firmware, storage, 2-in-1

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 65 | thermald, fan control, CPU boost toggle, throttling notice | MISSING | **[nothing found]**. `scx` scheduler tooling exists (`system_tools.py:212,1383`) but is not thermal control. |
| 66 | Microcode | HAVE (assumed) | The initramfs HOOKS include `microcode` (ENCRYPTION-AUDIT §3); `intel-ucode`/`amd-ucode` come from the CachyOS base **[unknown]**. |
| 67 | fwupd / BIOS updates | HAVE | `fwupd` (`iso/packages-extra.txt:148`), `firmware_status()` and the `fwupdmgr update` action (`system_tools.py:448,1614`), Settings > Update. Needs UEFI and LVFS support for the model **[NEEDS-HW]**. |
| 68 | 2-in-1: auto-rotate | MISSING | `iio-sensor-proxy` not listed, no rotation daemon; rotation is manual (`MonitorsCategory.qml:866`). |
| 69 | On-screen keyboard | HAVE | `squeekboard` (`iso/packages-extra.txt:9`), `windoesnot-accessibility keyboard toggle`, `Super+Ctrl+O` (`bindings.lua:23`). No auto-show on touch focus **[unknown]**. |
| 70 | Touchscreen gestures, tablet mode | MISSING | Only the touchpad 3-finger gesture exists. |
| 71 | SSD TRIM | HAVE | `fstrim.timer` enabled in the installer (`tools/prepare-profile.py:388`). |
| 72 | NVMe power states / ASPM | NEEDS-HW | No parameters set; kernel defaults. |
| 73 | USB automount, SD card | HAVE (assumed) | `gvfs-*` and Nautilus in the list (`iso/packages-extra.txt`); `udisks2` from base **[unknown]**. Reader hardware NEEDS-HW. |
| 74 | zram / swap pressure (+) | NEEDS-HW | Task manager reads `zram*` (`taskmgr.py:625`) so zram is expected from the base **[assumed]**; not configured by us. |

### Travel, security, misc

| # | Item | Class | Evidence / what is missing |
|---|---|---|---|
| 75 | Time-zone auto-detect | MISSING | Manual list from `timedatectl` (`Settings.qml:662`); no geoclue **[nothing found]**. |
| 76 | Location services, Wi-Fi geolocation | MISSING | **[nothing found]**; weather widget location is separate. |
| 77 | Dual-boot RTC / clock (+) | MISSING | No `set-local-rtc` handling **[nothing found]**. Our users often keep Windows. |
| 78 | Disk encryption default and boot-time prompt | PARTIAL | LUKS2 offered by Calamares, off by default, never tested (`docs/ENCRYPTION-AUDIT.md` §1-3); passphrase prompt layout and keyboard layout match **[untested]**. TPM unlock and find-my-device are out of scope. |
| 79 | Screen-lock timeout, lock on lid close | MISSING | See rows 16, 19, 22. |
| 80 | Printing | HAVE | `cups`, `cups-filters`, `avahi`, `nss-mdns` (`iso/packages-extra.txt`), `PrinterPanel.qml`, `PrinterCategory.qml`. |
| 81 | Scanning (SANE) | MISSING | No `sane`/`simple-scan` **[nothing found]**. |
| 82 | First-run laptop questions in the welcome app | MISSING | `SetupWelcome.qml` shows pending apps and shortcuts only; no battery profile, touchpad direction, lid, night light, language of touchpad. |
| 83 | Secure Boot on laptops (+) | NEEDS-HW | Untested (`README.md:100`); `security_status.py` reports it. |
| 84 | Charging notifications / sounds on plug-unplug (+) | MISSING | **[nothing found]**. |
| 85 | Fast boot / resume time visibility (+) | NEEDS-HW | `systemd-analyze` in the test plan. |

## 3. "Laptop week" test plan

Goal: find out what a Windows switcher would hit within a week of real use. Keep a text file `laptop-week.md`; per day note what broke. Run on battery unless stated. Report with the hardware test form (`docs/HARDWARE.md`).

### Day 0: baseline (30 min, once)

```bash
mkdir -p ~/laptop-week && cd ~/laptop-week
{
 date; uname -a; cat /etc/os-release | head -3
 sudo dmidecode -s system-manufacturer -s system-product-name -s bios-version
 lscpu | grep -E 'Model name|Flags' | cut -c1-120
 lspci -nnk | grep -A3 -E 'VGA|3D|Network|Audio'
 cat /sys/power/mem_sleep; cat /sys/power/state
 pacman -Q brightnessctl playerctl sof-firmware alsa-ucm-conf intel-ucode amd-ucode thermald bolt iio-sensor-proxy zram-generator tlp power-profiles-daemon fprintd 2>&1
 swapon --show; cat /proc/cmdline; ls /sys/class/power_supply/ /sys/class/backlight/
 for f in /sys/class/power_supply/BAT*/charge_control_end_threshold; do echo "$f: $(cat $f 2>/dev/null)"; done
 upower -d
 systemd-analyze; systemd-analyze blame | head -15
 rfkill list; nmcli -f GENERAL.DEVICE,GENERAL.STATE device
 hyprctl monitors; hyprctl devices | grep -iA3 touchpad
 loginctl show-session $XDG_SESSION_ID -p Type -p Remote
 systemd-analyze cat-config systemd/logind.conf | grep -E '^Handle|^Idle'
} > baseline.txt 2>&1
```

### Daily scenarios (each day, tick off)

| Day | Scenario | What to check |
|---|---|---|
| 1 | Work all day unplugged from 100 %: browser, office, video call, music | Notes on battery %, time remaining accuracy (`upower -i $(upower -e \| grep BAT)`), fan noise, heat, power profile used. Low-battery warning appears at 20 %? Critical (5 %) action? (Run to critical once, on a day when losing data is fine.) |
| 2 | Plug/unplug AC 10 times | Tray state, profile change, notification, brightness change. |
| 3 | Suspend 20 times (lid, power menu, `systemctl suspend`) | See "Suspend loop" below; lock on resume? Wi-Fi, Bluetooth, audio, camera, touchpad, fingerprint after every resume. |
| 3 | Hibernate once (`systemctl hibernate`) | Expected to fail today (no swap). Record the error text. |
| 4 | Dock day: plug dock with 2 monitors + Ethernet + USB | Hotplug, scale per monitor, profile re-applied, windows return after undock, lid closed with externals (internal panel off?), resume with dock plugged, dock unplugged while suspended, then wake. |
| 4 | Presenting: projector/HDMI TV | Mirror (no Win+P today), audio output switch to HDMI and back. |
| 5 | Travel/Wi-Fi: roam between access points, hotel/captive portal, hotspot from a phone, VPN for work | Does Wi-Fi roam (`nmcli -f IN-USE,SSID,BSSID,SIGNAL dev wifi`), captive-portal page opens, VPN import works. |
| 5 | Keys: go through every Fn key | Table below. |
| 6 | Touchpad day: no mouse | Scroll, tap, drag, palm while typing, 3-finger swipe, pointer speed; note what you wished to change. |
| 7 | Calls and media: Bluetooth headset (A2DP and call profile), webcam, mic mute key, speakers vs headphones jack | Switching, latency, mic mute indicator. |
| 7 | Updates and firmware: `Settings > Update`, `fwupdmgr get-updates` | BIOS update path. |

Fn key checklist (note what happens and whether an OSD shows): volume up/down/mute, mic mute, brightness up/down, keyboard backlight, airplane/RF kill, display switch, touchpad toggle, sleep, calculator, screenshot, media keys. Use `wev` to see keycodes for ones that do nothing.

### Measurements

Idle battery drain per hour (screen at 40 %, Wi-Fi on, nothing running, 30 min):

```bash
BAT=$(ls -d /sys/class/power_supply/BAT* | head -1)
s=$(cat $BAT/energy_now 2>/dev/null || cat $BAT/charge_now); sleep 1800
e=$(cat $BAT/energy_now 2>/dev/null || cat $BAT/charge_now)
echo "drain per hour: $(( (s-e)*2 )) (µWh or µAh; divide by energy_full for %)"
# power draw right now in W (negative/positive depends on driver):
awk '{printf "%.2f W\n", $1/1000000}' $BAT/power_now
```

Do it three times: balanced, power-saver, screen off (`hyprctl dispatch dpms off`). Targets: < 5 %/h idle on modern hardware **[rule of thumb, not verified]**.

Suspend drain overnight: note `energy_now` before closing the lid at night and after opening in the morning. s2idle on Intel/AMD often drains 1-3 %/h; > 5 %/h is a bug. Also record which sleep type was used:

```bash
cat /sys/power/mem_sleep                 # [s2idle] deep  -> brackets show the active one
journalctl -b -u systemd-suspend.service -u systemd-logind --no-pager | tail -50
cat /sys/power/suspend_stats/* 2>/dev/null; cat /sys/kernel/debug/suspend_stats 2>/dev/null
sudo dmesg | grep -iE 'PM:|suspend|resume|s0ix|ACPI' | tail -60
# s2idle quality (Intel): sudo cat /sys/kernel/debug/pmc_core/package_cstate_show
```

Suspend loop (20 times) while logging failures:

```bash
for i in $(seq 1 20); do
  echo "run $i $(date +%T)" | tee -a ~/laptop-week/suspend.log
  sudo rtcwake -m mem -s 30 >> ~/laptop-week/suspend.log 2>&1   # wakes after 30 s
  sleep 20
  nmcli -t -f STATE general >> ~/laptop-week/suspend.log
  bluetoothctl show | grep Powered >> ~/laptop-week/suspend.log
  hyprctl monitors | grep -c Monitor >> ~/laptop-week/suspend.log
done
journalctl -b -g 'Failed to (suspend|resume)|Call Trace|firmware|iwlwifi|amdgpu|nvidia|btusb' --no-pager | tail -80
```

Also run this 10 times with the lid instead of rtcwake (wake with a key), once with an external monitor attached, once with a dock plugged in.

### Log collection

```bash
journalctl -b -p warning --no-pager > ~/laptop-week/warnings-$(date +%F).txt
journalctl -b -u NetworkManager -u wpa_supplicant -u iwd --no-pager | tail -300
journalctl -b -u bluetooth --no-pager | tail -200
journalctl -b -u upower -u power-profiles-daemon -u systemd-logind --no-pager | tail -300
journalctl -b -u fprintd -u sddm --no-pager | tail -100
journalctl -k -b -g 'amdgpu|i915|xe|nouveau|nvidia|iwlwifi|ath1|mt79|rtw|brcm|btusb|sof|snd_' --no-pager | tail -300
loginctl list-sessions; loginctl show-session $XDG_SESSION_ID
upower -d > ~/laptop-week/upower-$(date +%F-%H%M).txt
powerprofilesctl list; powerprofilesctl get
hyprctl monitors all; hyprctl devices; hyprctl binds | grep -i XF86
systemd-analyze blame | head -20; systemd-analyze critical-chain
nmcli -f ALL device show | head -60; rfkill list
# Settings > Diagnose: save the report (docs/HARDWARE.md step 5)
```

Powertop caveats: `sudo powertop` to see wake-ups and estimated draw is fine. **`powertop --auto-tune` is not a fix to ship**: it turns on runtime power management for USB (mice/keyboards/dongles drop out or lag), audio codec power-save (crackling), SATA link power management (can hang some SSD/HDD controllers) and it is not persistent. Use it only as an experiment, note exactly which toggle helped (`powertop --html=report.html`), and then set that one knob through udev/sysctl. Do not run it together with TLP.

Hot-plug test: plug/unplug HDMI/DP/USB-C 10 times with the lid open, 5 with the lid closed, while watching `hyprctl monitors all` and `journalctl -f`; check that windows return and the saved profile loads (`Settings > Monitors > Profiles`).

Wi-Fi roaming: walk between two access points of the same SSID while running `ping -i 0.5 <gateway>` and `watch -n1 'nmcli -f IN-USE,BSSID,SIGNAL dev wifi | head -5'`.

### Hardware matrix suggestion

| Priority | Class | Why |
|---|---|---|
| 1 | ThinkPad (Intel, e.g. T14/X1; and an AMD one such as T14 Gen 3) | Best Linux support; charge thresholds via thinkpad_acpi; TrackPoint; fingerprint reader; Fn row incl. mic mute LED. |
| 1 | Framework 13 (Intel and AMD) | Linux-friendly baseline; fwupd; charge limit; modular ports (USB-C DP alt mode). |
| 2 | Dell XPS 13/15 | s2idle vs deep (BIOS option), Intel + NVIDIA hybrid on 15/17, Thunderbolt dock, fwupd. |
| 2 | ASUS (Zenbook/Vivobook and a ROG/TUF with NVIDIA dGPU) | `asus-nb-wmi` charge limit, hybrid graphics, keyboard backlight keys; the typical gaming-laptop buyer. |
| 3 | Older MacBook (T2 or Intel) or any "MacBook-style" large glass touchpad (e.g. Dell XPS, Framework) | Palm rejection, click method, 3/4-finger gestures, scroll feel, speed with flat accel. |
| 3 | AMD (Ryzen 6000/7000 U/H) vs Intel hybrid (12th gen+, P/E cores) | s2idle behaviour, `amd_pstate`/`intel_pstate`, intel-lpmd, battery life gap. |
| 3 | 2-in-1 (Surface Go/Pro via linux-surface is out of scope; Lenovo Yoga) | Rotation sensor, tablet mode, pen, on-screen keyboard. |
| - | Budget Celeron/N-series with eMMC and 4 GB RAM | Light mode (`old-gpu-setup`), swap/zram behaviour; matches our current 2010 test hardware. |

For each machine record: suspend 20x pass/fail, resume time, idle drain, lid/dock, brightness/Fn keys, touchpad feel, Wi-Fi/Bluetooth after resume, hybrid GPU power, and add it to the table in `docs/HARDWARE.md`.

## 4. What was verified versus assumed

- **Verified in code (read the file):** every row marked with a file:line, `bindings.lua` (complete XF86 list: AudioRaise/Lower/Mute/MicMute, MonBrightnessUp/Down, AudioNext/Pause/Play/Prev only), `reference.lua` (input options, one 3-finger gesture, no `switch:` binds), `PowerCategory.qml`, `BatteryPanel.qml`, `BatteryTrayIcon.qml`, `system_tools.py` power/firmware paths, `iso/packages-extra.txt`, `iso/packages-remove.txt`, `finalize-install.sh` and `prepare-profile.py` service lists, `display_profiles.py`, `fingerprint.py`, `docs/ENCRYPTION-AUDIT.md`.
- **Searched and nothing found (repo-wide `grep`):** hypridle config, lid/logind handling (other than Windows mode), `hibernate`/`resume=`, `tlp`, `thermald`, `intel-lpmd`, `supergfxctl`, `iio-sensor`, `rfkill`, `airplane`, `geoclue`, `bolt`, `evdi`, charge thresholds, battery notifications, brightness OSD.
- **Assumed (upstream defaults, not checked):** logind lid/power-button defaults, UPower critical action, libinput two-finger scroll and palm rejection, WirePlumber jack switching, `uaccess` for cameras, the CachyOS base containing microcode, `udisks2` and `zram`.
- **Not judged:** everything that depends on laptop firmware, drivers or sensors (NEEDS-HW rows).

## 5. Implemented since this audit: gaps 6, 9, 10 (rows 33, 51, 52, 63, 75, 77) — all untested on a laptop

- **Airplane mode, radio keys (rows 33, 52):** `windoesnot-airplane` (`desktop/lib/windoesnot/airplane.py`, rfkill). `XF86RFKill` toggles airplane mode, `XF86WLAN`/`XF86Bluetooth`/`XF86WWAN` flip one radio; one replaced notification as feedback. Remembers which radios were on (`~/.local/state/windoesnot/airplane.json`) and brings back only those. Airplane tile in the network panel; the Wi-Fi tile (`nmcli radio wifi`) sees the same rfkill state. Needs write access to `/dev/rfkill` for the logged-in user (systemd's `uaccess` rule **[assumed]**). Some laptops already handle the key in the kernel/firmware, then the bind and the firmware may both act: check on a real laptop.
- **Captive portal (row 51):** `92-windoesnot-connectivity.conf` (Arch's `http://ping.archlinux.org/nm-check.txt`, 300 s) is installed on fresh installs only (`iso/configure-connectivity.sh` from `finalize-install.sh`). `windoesnot-captive-portal` (autostart) reacts to NetworkManager's own `portal` state: opens NM's check address once per connection and shows a notification. Settings > Telemetry & Privacy explains the request and switches the check off or on (`connectivity-set`).
- **Hybrid graphics (rows 63, gap 6):** read-only `hybrid_gpu.py` + card in Settings > Kernel (GPUs, which one draws the desktop, whether the dGPU sleeps, the exact `prime-run <app>` / `DRI_PRIME=1 <app>` command, install button for `nvidia-prime`). No MUX/GPU mode switch (see the maintainer decision in the hand-over).
- **Time zone and RTC (rows 75, 77):** opt-in "Detect my time zone" button (one HTTPS request only after the click; geoclue/`automatic-timezoned` is not in our repositories). "Windows and Linux disagree about the clock" card in Settings > Input, language & time: shown when Windows is in the firmware boot menu (`efibootmgr`), one-click `timedatectl set-local-rtc 1` (root action `rtc-local-set`, polkit `auth_admin_keep`) with undo, and the exact Windows registry command as the better fix. Fresh installs set `LOCAL` in `/etc/adjtime` only when `EFI/Microsoft/Boot/bootmgfw.efi` is on the ESP (`iso/configure-rtc.sh`); BIOS installs have no safe signal and stay UTC.
