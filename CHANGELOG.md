# Changelog

Generated from `packaging/changelog.json` (newest first). Releases with downloads: https://github.com/Bennch/windoesnot/releases






## 0.2.2-1 (not released yet)

- The lock button in the start menu locks instead of signing out. Super+L works again on installed systems.
- The screen is locked before the computer goes to sleep.
- Shutting down asks first. When the disk is full, the system tells you.
- Emptying the trash asks first and never follows links inside it.
- After five wrong passwords the account is locked for two minutes only.
- Desktop updates are applied completely or not at all.
- Printing is enabled. Waiting jobs are printed even when the printer's network name no longer resolves.
- Network: the app shows the real result of a connection, Ethernet can be switched on again, WireGuard profiles survive editing and the Ethernet page is translated.
- Backups: folders with similar names are no longer mixed up, incomplete runs do not count as success, and nothing is written to the system disk when the target is not mounted. The backup drive is mounted when you open the page.
- Moving: a failed mailbox is named, data behind links comes along and imported profiles stay private.
- Settings: system language, time zone and time sync no longer give up while the password prompt is open.
- Windows mode: Windows 10 gets the winget source and its tools, memory can be changed without shutting down, starting and saving are more robust, missing CPU features and unsuitable ISOs are reported.
- Store: queued AUR actions run in the order you confirmed.
- Small things: renaming selects the name without its extension, long Settings entries wrap, the weather icon is visible in light mode and the duplicate Screenshots bookmark is gone.
- Critical notifications are readable in light mode, the VPN page is translated and Windows 10 in Windows mode gets OpenGL.
- Does and weather: the heading and paperclip are visible in light mode, texts follow the language at once and the weather icons no longer sit in grey boxes.
- Printing: a queue moved to another device is never sent back to the old one. Backups: incomplete backup points are marked as such when restoring.
- Installer: every bootloader choice now shows a picture of its boot menu.
- Files: the window no longer hangs on the first start after boot (“application not responding”).
- Fixed: corner radius above 20, the font fields, the empty-trash dialog icon, password prompts in the chosen language, the time zone field after cancelling, the Settings window on small screens.
- Monitors: new display settings must be confirmed, otherwise the old ones return after 15 seconds. Network: without a cable it says so.
- Settings: the grouped sidebar is now the default. The classic layout remains selectable under Appearance; search finds more settings.
- Security: three selectable protection levels and a page for encrypted DNS. Fingerprint sign-in can be set up; it has not yet been tested with a reader.
- Secure Boot: Security Center explains its status and guides setup with your own keys on systemd-boot. The installer warns when Secure Boot is on. Setup has not yet been tested on real firmware.
- Battery & power: idle, screen lock, lid and power button settings, low-battery warnings and optional hibernation are here. Lid, battery and hibernation still need a laptop test.
- Touchpad: adjust speed, clicks and scrolling. Function keys show feedback, and Super+Shift+P offers display modes. The touchpad and laptop keys have not yet been tested on real hardware.
- Network and time: airplane mode, a prompt for Wi-Fi sign-in pages, time zone detection on request and help when the Windows clock differs. Radio and Wi-Fi features still need a laptop test.
- Hybrid graphics: Settings shows which GPU draws the desktop and whether the other sleeps, with a command for individual apps. Not yet tested on a hybrid-GPU laptop.
- Recovery: boot diagnosis, boot repair on UEFI systems, password reset, file rescue and an emergency terminal have been added. The recovery screen has not yet been tested in a real session.
- Boot menu: new GRUB installs count failed starts for fallback to recovery or LTS. Limine and rEFInd can fall back to LTS after the system has started; early boot failures are not covered. Not yet tested through a real failed boot.
- Restore points appear in the systemd-boot menu; a running system can boot into recovery once. That boot path has not yet been tested.
- Sign-in screen: feedback for failed attempts, password visibility, keyboard layout and user selection have been improved; not yet tested at a real sign-in.

## 0.2.1-1 (2026-12-26)

- The start menu no longer flickers when it opens, and icons are not reloaded every time (also fixes a rare shell crash when scrolling the start menu).
- Moving from Linux: the move app shows everything by name (profiles with accounts, VMs, Wi-Fi, FTP servers, projects, runtimes, games) and looks like the Windows move app. It is also a separate download for the old Linux.
- Moving from Linux: the program list comes along; the installer reinstalls explicitly installed packages and Flatpak apps after the first start. Docker volumes and single VMs can be chosen one by one.
- Moving from Linux: one unreadable file no longer fails the whole finding, it is skipped and named. Running programs such as Firefox are reported before copying.
- Moving from Windows: FileZilla servers, WinSCP sessions and SSH keys come along.
- Files: connect network drives under This PC, like on Windows (NAS, smb://, sftp://).
- Windows mode: a clear message when the software TPM does not start.
- Store: 50 more popular Windows programs on the “For Windows” page. They are marked “Recommended, not tested yet” until we have checked their installation.
- Store: The winget list is refreshed weekly straight from Microsoft, so new programs show up without a WinDoesNot update. The Store fetches missing icons from winget.
- Store: Placeholders show where apps will appear while the page loads, so it no longer jumps. With nothing running, the bottom bar says “No activity right now”.
- Network: The sidebar no longer flashes entries on start that vanish right away.
- Installer: “Erase disk” creates Btrfs again. Since kpmcore 26.12 it silently installed ext4 while showing btrfs, without system snapshots or rollback. Older BIOS machines keep ext4, because GRUB cannot load kernels from Btrfs there.
- Store: On a fresh install, repository packages are no longer listed as AUR.
- Installer: When the system is not installed with Btrfs (manual partitioning, another file system, older BIOS machines), the installer warns beforehand that system states will be missing.
- Settings > Backups: Without Btrfs the “System states” section is gone and a short note explains why. File backup stays.
- Installer: “Erase disk” and “Install alongside” no longer ask for a file system (UEFI: Btrfs, BIOS: ext4). Other file systems remain available through manual partitioning.
- Windows mode: On Btrfs the Windows disk could collect checksum errors, so Windows crashed during setup and stayed at the password screen. The disk is now created without copy-on-write, and existing disks are attached safely.
- New installations: the Windows disk lives in its own subvolume; system states neither copy nor roll it back.
- Windows mode: A stuck setup is detected, explained and retried. No more stops on the Windows language page, and restarting the PC during setup no longer hangs.

## 0.2.0-1 (2026-12-22)

- Monitors: variable refresh rate (VRR) per monitor with Off, Fullscreen only and On. It ships as Fullscreen only, so 144 Hz monitors no longer flicker on the desktop.
- Windows mode is more reliable: apps open right after Windows starts, Windows reconnects cleanly after WinDoesNot restarts, windows appear only once Windows has drawn them, and setup no longer stops at 97 %.
- Windows mode: the clipboard is shared by default, memory and performance can be changed any time (they apply at Windows' next start), and Windows mode speaks the desktop language.
- Shared folders can be added right in Settings, the password is asked only once.
- Our own apps share one icon family, the taskbar has its own Store icon. Weather and volume popups open where they stay; the wheel on the top bar always changes the system volume.
- The graphics app (LACT) works with the new libdisplay-info 0.4.
- Adaptive glass: panels open at the opacity they measured last and fade slowly; a dead band ignores measuring noise, all panels share one backdrop value, Lite Mode switches without a fade. Switch in Settings > Appearance.
- Readability: opacity follows the backdrop now also in search, start menu, taskbar menus, tray, power menu, audio, network, Bluetooth, battery and graphics.
- The desktop context menu has the glass blur like the other windows. On narrow monitors the taskbar keeps a gap to the tray.
- First login: only one taskbar appears (two could lie on top of each other before).
- Installer and move: a foreign EFI file BOOTX64.EFI is kept, a separate target disk is allowed, the recovery image goes to its own /boot with a preflight check, the hibernation hint only appears when NTFS reports it, Finder keeps loose symlinks and backs up shell files under Umzug-<user>/original.
- Install alongside a small Windows/Linux ESP: own FAT /boot, ESP at /boot/efi; ntfsprogs in the image so NTFS can be shrunk.
- Kernel: no repeated kernel parameters, German error texts; controller services are enabled on first install.
- Windows mode: reconnects when Windows sends no complete hello after a reconnect (up to four times); window count leaves out Windows' own shell windows; shutdown without a dialog saves Windows instead of leaving it running; app windows float at their own size and Windows moves them itself (Windows' own title bar, no double bar).
- Windows mode: programs open as their own windows (native client); a warning before shutting down, restarting or signing out while work is still open in Windows.
- Windows mode: runtimes come along automatically. Setup installs Visual C++ 2015–2022 (64 and 32 bit), .NET 8 Desktop and .NET Framework 3.5; opening a program detects missing Visual C++, .NET, DirectX and Java runtimes and installs them, only from Microsoft sources or winget.
- Store: a "For Windows" page with curated Windows programs (Office 2016 to 2024 and 365, Creative Cloud, SketchUp, StarMoney …), real icons, found by search and shown greyed out before setup; Office from the Deployment Tool or the installation image.
- Store: in immediate mode the queue button disappears; a hint offers to switch the queue off.
- Taskbar: a printer icon while a print job waits, with the queue per printer and cancel.
- Settings: the licence confirmation for Windows mode sits right above Set up.
- Windows mode: besides Windows 11 Pro there are Windows 11 Tiny and Tiny Core (leaner, without extras), Windows 10 Pro and a Windows 11 Enterprise LTSC evaluation (about 90 days, no key).
- Windows mode: "Keep running" keeps Windows running with no program open. Internet can be turned off per Windows program, and the program list in Settings has a search.
- Windows mode: camera and microphone for Windows apps, with the choice Ask, Allow or Never.
- Installer: Windows mode can be ticked among the Windows programs. It is set up after the first sign-in, then the chosen Windows programs are added.
- New slogan: “Everything you're used to. Just better.” (terminal greeting, website).
- Settings: the sections of a page (Maintenance & Kernel, Info, Backups, performance in Windows mode) and the tabs in the audio widget are one segmented switch with a sliding highlight.
- Backups: “Back up files | System states” at the top; only the chosen part is shown.
- Windows mode: “Recent problems” in Settings (what went wrong lately, details to open and copy, clear the list); the status names the installed version (e.g. LTSC).
- Windows mode LTSC: without a product key Setup stopped at “Select image”; it now installs unattended.
- Start menu: programs from Windows mode carry a small Windows tile on their icon.
- Store: the Windows programs search finds all ~17,400 winget packages (ours tested first), with a details page (publisher, version, licence, description, links) and installation in Windows mode.
- Store: pick several apps at once and install or remove them together (tick on the tile or Ctrl+click, bar at the bottom).

## 0.1.0-35 (2026-12-07)

- Settings > Kernel: 20 kernels to choose from like the CachyOS Kernel Manager (standard, LTS, BORE, hardened, RC, LTO, Arch linux and linux-lts with the matching NVIDIA module). Install, update and remove; the running and the last kernel are protected and the boot menu follows automatically (rEFInd).
- Sound: the volume panel has a Sound tab (equalizer, bass, noise reduction and more through WinDoesNot Audio, with lsp-plugins and calf). Switch and presets also in the media window and through the Sound chip in the top bar. The service runs without a window and starts again after login.
- Media window: Radio tab with music streams (Chilltrax and the cliamp channels first), genres, search and favourites from the free station directory radio-browser.info. The radio shows up as a normal player: top bar, volume wheel and media keys work. A second click on the station on air pauses it.
- Does (AI chat): regenerate the last answer, edit a sent message, search and rename chats, export a chat as Markdown, own system prompt, attachments (files and images by button, drag and drop or Ctrl+V).
- Does and the terminal look like the start menu and the other widgets (glass, thin edge, rounded top, flat bottom).
- Marked text in an answer is copied exactly; right-click offers Copy and Copy whole message.
- Security: the chat's API keys are no longer on command lines (environment and a private configuration file); long chats are saved and sent through stdin.
- Desktop icons: Hide (one icon or the selection, Super+Shift+key shows them again), launchers can be renamed, Open is always the first entry.
- Settings: the search highlights matches subtly; the installer's page 'What gets installed?' explains the base system in plain groups.
- Controller: the gamepad app now ships in the image (its service runs from the first boot); mapping wizard for no-name pads (Xbox, PlayStation or Nintendo template with that maker's button names); the app opens tiled like the other apps.
- Nautilus 51.1-23: Copy as Path (Ctrl+Shift+C).
- rEFInd menu: logo in the banner, readable font, tidier tools row.
- Cleanup: foreign distributor logos removed; Audio, Graphics, Bluetooth and Network show only their own links in About, no foreign donation pages.
- Monitors: WinDoesNot remembers the arrangement, rotation, primary monitor and desktop icons for each combination of connected monitors. Plug the old combination back in and the old setup returns; a new combination (a TV, for example) gets a fresh setup with the connected monitor as primary. Monitors are told apart by connector and model, not just by connector name.
- Monitors: Settings > Monitors lets you view, create, rename, delete and apply profiles by hand. The login screen (SDDM) follows the last used profile, even when the monitors are connected differently.
- File manager and desktop: launchers (.desktop) open with a double-click in Nautilus. Icons can be dragged from the desktop into a Nautilus window (or another program); images and links dragged from a browser land on the desktop (an image is saved, a link becomes a shortcut). Nautilus 51.1-24: text and web addresses from a browser create a file, an address becomes a shortcut that opens it in the browser.
- Windows mode: the runtime packages (libvirt, QEMU, swtpm, OVMF, FreeRDP) are now in the image, so the windoesnot-winmode package builds there.
- Settings > Kernel: the Version column also shows the newest version of kernels that are not installed, taken from the freshly checked package list rather than the last system update. File manager: launchers show their real name and icon in Nautilus (without the .desktop ending) and dropping text or a web link into a folder creates a file. The Fortnite and Easy Anti-Cheat guide now has the technical details and credits the CachyOS team.
- Windows mode: now sets up on CachyOS and other Arch-based systems, with virtual networking, Secure Boot firmware with Microsoft keys and a display Windows Setup can use; it also works when the system language is German. The package list now includes virt-firmware and qemu-hw-display-virtio-gpu-pci.
- Installer: "Install alongside" now also works next to Windows and Linux with a small EFI partition (100 to 260 MiB, the size Windows creates). WinDoesNot creates its own boot partition and leaves the existing EFI partition untouched; Windows still starts from the boot menu. This makes moving your data from Windows work on ordinary PCs.
- Installer: Windows partitions can be shrunk again (the ntfsresize tool was missing from the image, so "Install alongside" was never offered next to Windows).
- Store: the WinDoesNot apps are shown as their own row on the home page.
- Kernel: repeated kernel parameters on the boot line are removed during installation; error messages under Settings > Kernel appear in the system language.

## 0.1.0-34 (2026-12-01)

- Task Manager: app history, startup, users, details and services; disks, network, GPU and battery in Performance, plus guarded process and service actions.
- CachyOS recovery image on the ESP after UEFI installations.
- The live session finds restore points on disks and can start one read-only (boot menu entry, list in Settings > Backups).
- Easy Anti-Cheat: new section in Settings > Kernel.
- Store: the AUR review also checks the install script.
- gvfs-mtp, dav1d support and ghostty terminfo in the image.
- Reusing the ESP needs 480 MiB free.
- Task Manager (Ctrl+Shift+Esc, Ctrl+Alt+Delete).
- Capture overlay for screenshots (region, window, screen) and screen recordings: Print, Super+Shift+S, Super+Shift+R.
- File backup: optional encrypted, deduplicating restic engine next to rsync.
- New page Settings > Security: firewall, updates, backups, restore points, encryption, Secure Boot, lock screen and password at a glance.
- Update channels: stable (default) and testing, switchable in Settings > Updates.
- Restore points: permanent rollback and undo of a restore; boot entry for systemd-boot, GRUB, Limine and rEFInd.
- Space bar previews a file in Files (sushi).
- GTK apps draw text again on emulated graphics cards (QEMU, VMware).
- Bluetooth: the default device connects after login even when it keeps no pairing key (some speakers).
- Controllers in the taskbar: icon and popup for connected gamepads with battery level, rumble test and disconnect.
- Menus, Settings and taskbar windows are frosted glass: a softly blurred, translucent background.
- Settings: the search is active when the window opens, switches and colour fields sit on the right everywhere.
- Search: folders show their folder icon again.
- Settings > Appearance: glass opacity and glass blur can be set. In the light theme windows are more opaque and weak grey text is darker, so everything stays readable.
- Browsers follow the appearance mode live: Firefox, Chrome, Chromium, Brave, Edge and Vivaldi (Flatpak too) switch with light/dark without a restart. The profile is set to System and pinned values are removed. Switchable in Settings > Appearance.
- Pinned apps also start when their command no longer exists (for example Chrome as a Flatpak): they start through their desktop entry.
- Settings > Monitors: the tiles show each monitor's wallpaper, with stronger surfaces in the light theme. Picking a monitor on the Background page no longer flickers.
- Settings > Maintenance & Kernel > Account: all user accounts are listed and other accounts can be deleted (with confirmation and the administrator password, personal files optionally). Your own, a signed-in and the last administrator account are protected.
- Desktop: Delete, F2, Enter, Ctrl+A and Esc act on the selected icons of every monitor. They were lost when the pointer was on another monitor or after a right-click menu with "New".
- Desktop: the right-click menu closes with a click on the desktop or Esc; "New" still opens a submenu, without stalling. Icons stay where you drop them and only step aside when almost completely covered.
- Desktop: hiding and showing the trash again keeps its position; there is only one, on the main monitor.
- Menus: hovering an entry uses the same accent colour on the taskbar and on the desktop. The taskbar menu no longer flickers.
- Bluetooth: one colour rule for all rows. Orange means on (Disconnect, default device), grey means off.
- Volume display without a frame around the pill; the weather, battery and nearby-share popups line up with the taskbar again after their content changes.
- Taskbar icons stay visible in Lite Mode (old graphics cards).
- Installation with systemd-boot: the new system starts straight into WinDoesNot instead of the recovery menu on its first boot.
- Glass menus and panels: the blurred background now follows their exact shape (no square corners behind the rounded ones).
- File properties window without a second set of window buttons.
- Desktop: "Share with a nearby device" also works for folders (as a ZIP, up to 2 GB).
- "Show desktop" (button at the far right) also hides windows whose workspace has no number (for example on the main monitor) and brings them back.
- "Share with a nearby device" in the desktop menu now really puts the chosen files into the "Share nearby" panel.
- Taskbar windows (share, calendar, battery and others) open on the main monitor right away and no longer flash on the monitor that has the pointer.
- The music panel at the top edge is square at the top and rounded only at the bottom.
- Hiding and restoring windows (taskbar, app menu, preview, start orb, store button) goes through one shared, checked script: it repeats lost steps and copes with workspaces that have no number. The "Show desktop" entry in the orb menu never started the script because of an error in its call.
- Start orb, "System": opens the WinDoesNot overview (wordmark and info boxes) instead of the stock fastfetch with the CachyOS logo.
- In a terminal a plain "fastfetch" now also shows the WinDoesNot overview (wordmark, slogan, info boxes) instead of the CachyOS output; accent colour and language follow the settings.
- Files: command bar (New with folder, empty file and shell script; cut, copy, paste, rename, trash, view), a search button in the header and register-style tabs: always visible, with a folder icon, the plus right next to the last tab and a smooth width change. Drag the sidebar edge to make it wider or narrower; the width is remembered.
- Task Manager: programs are named after their window, right-click menus in every list appear exactly at the click and stay while the list refreshes, its own fixed-size window, clearer confirmation for services.
- Security: missing disk encryption is a warning and no longer a red error right after installation.
- Installer: new category "Windows programs" (Office, Adobe Creative Cloud, Acrobat and more) as a wish list for the later Windows mode.
- Tray: "Open Bluetooth" starts the Bluetooth app instead of the small window.
- Start-up recovery (UEFI with systemd-boot): if starting fails repeatedly, recovery starts with a choice of earlier versions. Can be switched off with /etc/windoesnot/boot-recovery.disabled.
- Tray: the Bluetooth, Network, Firewall and Audio apps closed after 8 seconds when opened from the tray menu; they now stay open.
- Settings > Apps: the default apps show program names in your language.
- Login screen (Settings > Background): three themes (Cinder with an animation switch, Dusk, Silent). Clicking a theme shows its options: theme background, same as the desktop wallpaper, or your own image (no password prompt). The Cinder preview is animated.
- Tray: the Windows mode entry can be hidden like the other widgets (Settings > Apps). New icons for Windows mode and the controller.
- Print key: when the capture overlay does not appear (for example because a game fills the graphics memory), it saves a plain screenshot after 8 seconds.
- Store: opens faster; right-clicking an app shows its info and buttons without a long wait.

## 0.1.0-33 (2026-11-20)

- Take along: a new program that looks through a Linux system for profiles, passwords, keys, settings, projects, Docker and virtual machines; you confirm what comes along step by step.
- Transfer packages: put your data on an external disk or a NAS (SMB); the installer finds the package and restores it after checking checksums.
- The Linux move in the installer keeps folder permissions and sparse files, skips sockets and caches instead of stopping, and can leave large folders behind.
- Games in the installer: emulators for Dolphin, PCSX2, DuckStation, RPCS3, shadPS4, PPSSPP, Azahar, melonDS, mGBA, Cemu, Eden, Flycast, xemu, Snes9x, N64 and many older consoles; AnyPS5 as a link.
- Store: removing a program shows what else would be removed and by default keeps its dependencies (a removal once took Flatpak along); a command that outputs nothing for a while says it waits for the authentication.
- rEFInd installations start the standard kernel first, LTS stays in the menu.
- GRUB no longer prints the “Loading Linux” lines while starting.
- Snapping and Settings: calls to the window manager have a time limit; a second click on Update shows the open dialog.

## 0.1.0-32 (2026-11-19)

- Updates check package dependencies and protect boot entries when kernels change.
- The Store explains system update problems more clearly.
- New firewall in the Network app: open ports live with explanations, a profile per network (Home, Public, Trust only), rules and templates. It replaces ufw on update automatically; if you switch it off, it stays off.
- New Diagnosis under Settings, Maintenance & Kernel: quick checks (sound, Bluetooth, network, disk space, graphics, firewall and more), errors since boot and a report without personal data to copy or save.
- Share folders in the network: right-click in the file manager, own dialog, access from Windows and Mac (Samba). Guests read-only and only on request.
- Calendar with holidays for Germany, Austria, Switzerland, the US, the UK and France, week numbers and a selectable first day of the week. Everything can be switched off in Settings.
- Notifications: position and on-screen display are adjustable; the notification centre stays at the top centre.
- Settings: Flatpak app permissions as clear tables, every page scrolls all the way down, new card Export my system.
- Store: Update WinDoesNot only below the list of updates, shown when there are some.
- The network icon shows the cable symbol on a wired connection; Open Network in the right-click menu opens the Network app, plus Open Firewall.
- New search: files and folders first (sorted by name, your folders and recency), apps with abbreviations like “vsc”, a calculator with percentages and units (5 km in mi), type filters with Tab or /pdf, /images, “Search the web” and “Run in terminal”. The search learns which apps you start often.
- Emoji and special characters: all emoji with German and English names plus a tab with special characters (quotes, dashes, maths, currencies, arrows, accents). Enter types the character straight into the text field.
- Web apps get their own window without browser bars and the website's icon; create your own under Settings, Apps. Netflix, Prime Video and Disney+ stay in the browser (copy protection).
- Looks: save your own looks with a name (light/dark, accent colour, corner radius, wallpaper).
- Desktop right-click on files and folders in file manager order: Open, open and copy file path, Send to (nearby device, network share), Cut, Copy, Delete, Rename, Properties.
- Installer: ten runtimes to install later (Python, Node.js, Java, .NET, C/C++, PHP, Go, Rust, Ruby, Kotlin).
- Search: apps are found by German and English names and keywords (“screenshot” finds Screenshot/Bildschirmfoto); every app has an icon; files show the icon of their type.
- Store: the Install button locks with a spinner while an app is queued or installing; names and icons appear correctly right after the first start; optimized builds for your processor no longer count as updates, and installing one app does not download hundreds of them.
- Start menu: Show desktop works again; Disk Management, Event Viewer and Power Statistics ship with the system; Papers opens PDF files.
- Windows in floating mode: snapping reacts to every pointer motion, the preview follows the pointer and leaves a little more time to let go; windows then jump into place faster.
- New layout menu on the maximize button like in Windows 11: six arrangements with individually clickable zones that light up in the accent colour. It also works for apps with their own title bar such as Steam, Discord and Zoom.
- Steam, Discord and Zoom: can be dragged by their own bar again, minimize and maximize work (including toggling back), a click on the Steam tray icon opens Steam.
- Edges: dragging a side edge changes only the width, the bottom edge only the height, the corners both; the arrows stay visible while hovering. Windows snapped side by side follow the shared edge immediately.
- Settings, Updates: the Update button now opens the Store on the updates page even when it is already running; before, nothing happened.
- All GTK programs (Store, Network, Bluetooth and more) show a single close button in the window bar instead of two.
- Start menu: search also finds programs by their English or German name and keywords ("screenshot" finds Bildschirmfoto).
- Weather widget: choosing the taskbar places it at the far left next to the desktop switcher; the layout menu via Super+Z also opens when no window has focus.
- Fixed: updates and installs aborted on systems with GRUB, rEFInd or Limine (Limine is now offered on UEFI only); the holiday and week number switches did not respond; Performance mode was not offered; the Nearby window was cut off at the top; Does now says when it is not set up yet; the Network app has a single close button.

## 0.1.0-31 (2026-11-17)

- Moving from Windows: several Windows accounts no longer end up in one folder; each further account gets its own subfolder. The page shows which system the data comes from.
- Moving: Thunderbird profiles, Windows Live Mail and Outlook mailboxes (PST) come along as e-mail. Saved browser passwords can be protected with their own password and saved as a file for the browser import.
- New: Linux to Linux. Home, Wi-Fi connections and the package list of another Linux on the disk can come along when you install alongside.
- New: Remove old system under Settings, Maintenance. After the move, the assistant removes Windows and gives the space to your system. It shows exactly what disappears first and asks for confirmation.
- The installer now says up front that the move only works with Install alongside. The first start has an optional donation card.
- New: keyboard shortcut overview and a guided welcome checklist for the first start.
- New: app permissions for Flatpak programs in the settings. You see what an app may access.
- New: media format check and help for Windows programs (with Bottles).
- New: Looks under Settings, Appearance. Six ready-made combinations of light or dark, accent colour, corner radius and background, with a way back to your own settings.
- The exporter for Windows 7 and 8.1 now has three steps with a sidebar and matches the look of the large Windows app.
- Shortcut overview with key caps. The welcome checklist ticks Wi-Fi, updates and shortcuts by itself.
- Optimized package builds for your processor no longer count as hundreds of updates. The Performance power plan stays visible even when your device does not offer it.

## 0.1.0-30 (2026-11-15)

- Updates from older versions: fixed a file conflict on the Ghostty launcher shim so pacman -Syu runs through cleanly.

## 0.1.0-29 (2026-11-14)

- Installation with the systemd-boot menu no longer aborts. If the German translation does not match the version, the standard English menu stays.
- Old computers: if an old NVIDIA card is detected, the nouveau driver is no longer blocked and the desktop starts in Lite Mode with software drawing, fewer effects and a light terminal. Settings, Maintenance: Lite Mode can be switched on and off.
- Less background load: Bluetooth, notifications, network and volume no longer poll constantly but react to events. If a service hangs, processes no longer pile up. This helps most on weak PCs.
- Wallpaper: a new renderer replaces hyprpaper and also works without 3D acceleration, for example in virtual machines. If it does not start, it is started again.
- File manager: right-click scripts and programs, Run as administrator.
- Settings, Maintenance: the new Your device card shows processor, memory and graphics and recommends Lite Mode on older devices. Nothing is sent.
- Settings, Maintenance: new configuration files (.pacnew) are shown with a comparison. Nothing is changed automatically. The Desktop state card shows configuration errors and loaded window extensions.
- Sharing: the window shows your own IP address and the addresses of devices found.
- Start menu: technical programs are hidden and can be shown with a switch.
- Installer: German texts consistently use the informal du, and Größe instead of Grösse.
- The desktop icons restart automatically after a start error.
- The pacman warning about DownloadUser is gone.
- Older machines: All bundled apps (Store, Network, Bluetooth, Audio, Graphics, Device Manager) now run on any 64-bit processor. Before, they crashed on computers whose processor is older than the build machine's.
- Desktop icons appear reliably on slow machines; startup now waits longer for the icon layer.
- Faster startup: the icon mapping is only rebuilt when the list of installed apps changes.
- The weather window appears at its place above the taskbar right away instead of gliding in from the middle of the screen.
- Older machines: Lite mode now also switches itself on once for machines with less than 3 GB of memory or a processor without SSE4.1. It can be switched off in Settings.
- Legacy NVIDIA cards: after installation the desktop starts with the free nouveau driver. The blue error screen for graphics driver problems now explains in German and English what to do.
- Installer: “Install alongside” preselects the only shrinkable partition and shows its hint clearly. On disks with extended partitions (MBR) the new partition is created correctly.
- Installer: Windows data migration works with “Install alongside” and leaves the Windows data untouched. With erase, replace or manual partitioning it is stopped before partitioning.
- Installer: files from the live session (Desktop, Documents, Downloads, Pictures, Music, Videos) are carried over to the new user account.
- Installer: on old computers the installer window renders without graphics glitches, and system files are copied with lighter compression.
- Screenshots: after a capture a notification appears at the top right, a click opens the picture. It is also on the clipboard.
- Terminal in lite mode: the pinned taskbar launcher works again, and the window groups under the Ghostty icon.
- Remote support: the windoesnot-remote-support command allows help from afar on request, only after explicit confirmation.

## 0.1.0-28 (2026-11-12)

- At first start you set resolution, zoom and pointer speed. A new display setting is reverted after 12 seconds unless you keep it.
- Snap windows: dragging a title bar shows a preview. The maximize button opens the layout picker.
- Alt-Tab shows previews of each window.
- New full-screen task view: all windows at a glance.
- Window mode: existing windows float when you switch, and you can switch in both directions.
- Battery and power: the popup shows brightness, power profile and night light and fits its content. The taskbar shows the battery level, and desktop PCs without a battery show a bolt symbol.
- Brightness also works with several external monitors.
- If the system language is missing, it is detected. Setup asks for your password and shows progress.
- File sharing: drag files onto the sharing icon and the window opens with a drop zone. History is its own tab, and a green light shows that receiving is on.
- If the firewall blocks LocalSend, open the ports with one click.
- System settings: kernel selection and sections are clearer. The Wi-Fi password dialog closes after a successful connection.
- Installer and boot: choosing the mirror server no longer causes a boot error.
- If the desktop shell crashes in its first seconds, it starts again automatically.

## 0.1.0-27 (2026-11-09)

- Printers are detected automatically. Maintenance shows a printer card with the printer status.
- The firewall is on. Network name discovery (mDNS) stays allowed, so printers and other devices can be found.
- New account page in Settings: change your password and set a profile picture.
- New default apps in the software catalog: image viewer, calendar and contacts.
- Settings has fewer pages. Account and info are combined.
- VMware guests use software rendering. The screen no longer stays black.
- Maintenance shows the firmware version of your computer.
- Installer and boot: a boot error in the time service is fixed. Startup no longer waits for time synchronization.

## 0.1.0-26 (2026-11-09)

- System updates stay possible: the window bars (Hyprland plugins) and the embedded terminal no longer depend on a fixed Hyprland, Qt or C++ library version. They are rebuilt automatically after an update. The WinDoesNot update channel is set up from the start.
- A guard in the Store warns when a system update outruns our window bars. You can wait or update anyway.
- There is an English and a German ISO. The start menu, installer, login screen and boot menus follow the chosen language. The kernel parameter windoesnot.lang=en or de changes the language at boot.
- The taskbar comes back when you unplug and replug the main monitor's cable. New in the desktop and taskbar context menus: "Restart interface".
- The desktop context menus no longer have a scrollbar. "New" opens its own menu next to it, and the menus follow light/dark, accent colour and corner radius from the settings.
- New in the installer: icon for the GTA 2 guide.
- New boot themes for rEFInd, Limine and GRUB with the WinDoesNot logo, a background and a clearly visible selection. You can switch them on and off in Settings > Background. The switch also detects GRUB after installation.
- Windows migration: files from the Windows desktop land in the right folder, sizes are shown in KiB, there is a note about passwords, and the false warning triangle is gone.
- Web apps start as their own windows without a browser bar and with their own icon.
- The ArtCraft apps (Launcher, PdfCraft, PhotoCraft, VectorCraft, FilmCraft, Alpha) can be selected and are downloaded after installation.
- The terminal greets you with a banner and system info. You can turn it off in Settings > Apps > Shell.
- Desktop: copy, cut and paste (Ctrl+C, Ctrl+X, Ctrl+V and menu) and dropping files from the file manager. Icons no longer jump when you minimize.
- The Alt+Tab switcher is now version 4.5.0 and appears on the main monitor. The accent colour applies immediately.
- The workspace overview is updated and follows accent colour and corner radius immediately.
- The interface starts on the main monitor without jumping over from another monitor.
- Installer: the launcher is removed after installation, the live ISO boot menu is easy to read, and the version is shown in the banner.
- New icon for the Graphics app.
- If the wallpaper service hyprpaper crashes without 3D acceleration, a fallback now takes over.

## 0.1.0-25 (2026-11-07)

- The installer has a new page "About WinDoesNot", and the logo on the welcome page is smaller.
- More apps in the installer, including Google Chrome, Sublime Text and AI tools. They are installed after setup, once you are online. Web apps such as Netflix or YouTube are created as their own launchers.
- The standard folders (Documents, Pictures and so on) follow the system language, also when you change it later.
- Flatpak with Flathub is prepared, plus an additional icon theme so the Store shows more app icons.
- The Store lists apps from the installer that are still waiting to be installed.
- The audio widget has a mixer: volume and mute for each application, switchable with the output devices. The volume icon now matches the one in the taskbar.
- The graphics icon in the taskbar shows temperature, load, fan, power and memory of the graphics card with one click, with a switch for the graphics service. A double-click still opens the graphics settings.
- In the Start button's context menu, "Installed apps" now opens the WinDoesNot Store directly on the Installed page.

## 0.1.0-24 (2026-11-06)

- New app “Graphics” (based on LACT): control and monitor AMD, NVIDIA and Intel graphics cards, with fans, power limit, clocks and temperatures. It follows the WinDoesNot look and takes language, light/dark and accent colour from Settings.
- The taskbar has a graphics icon (double-click opens the Graphics app; show or hide it under Settings → Apps). App icons in the tray keep their own right-click menus; the Audio app menu opens from the existing volume icon. The volume icon now shows the volume.
- Store: updates are sorted by source and topic (programs, system & drivers, tools, libraries); the home page has a quick search with results while typing, plus popular and trending apps from Flathub. The details page shows screenshots, a formatted description and more information, and says when a system update is required.
- Store: Flatpak is preferred for new installs when available. A progress bar with expandable logs, optional immediate actions and refreshed installation states make package management clearer.
- The Start menu refreshes newly installed apps when opened and shows full names for long app labels in tooltips.
- Network, Bluetooth and Audio share the WinDoesNot look with the logo. Bluetooth starts with the device list, the Wi-Fi page is no longer hidden when an Ethernet port exists, and Audio follows language, light/dark and accent colour from Settings and opens on “Players”.
- The shared clipboard with virtual machines now also works in QEMU, in both directions.

## 0.1.0-23 (2026-10-31)

- Settings has a full-text search (Ctrl+F). It finds settings in any language, jumps to the switch and highlights it.
- Settings are regrouped: “Taskbar & start menu”, “Input, language & time”, and window radius and gaps now sit under “Appearance”.
- The About page shows the installed version instead of a fixed number.
- The weather and start menu settings are translated and also appear in English.
- Fixed: GTK 3 programs reported errors because of the Nautilus color rules.
- Already in 0.1.0-22 but not listed there: weather only with a location, instant terminal shell choice, and reworked Store, Bluetooth and Network windows.

## 0.1.0-22 (2026-10-31)

- Apps without their own icon show a matching stand-in icon instead of a placeholder image.
- The right-click menu of an app in the start menu closes with any click inside the menu.
- Selected folders and files in Nautilus follow the accent color from Settings. Changing the color closes open Nautilus windows.
- The audio mixer in the taskbar opens WinDoesNot Audio, with bundled EasyEffects presets.
- Battery and power: brightness via DDC/CI as well, and an eye-care (night light) mode.
- Images and PDFs open in dedicated viewers. Nautilus has a sidebar with the usual folders and follows the system language.
- New login screen “Silent”: shows your current wallpaper from the main monitor.

## 0.1.0-21 (2026-10-29)

- New Windows-like keyboard shortcuts: lock, show desktop, Task Manager and Settings are directly accessible.
- Settings now includes a dedicated battery/power page and a more consistent, consolidated navigation.
- Tray and taskbar context menus are anchored to their respective icons and close reliably when clicking outside.
- Nautilus now uses the WinDoesNot accent color in the file manager as well.
- The native Hyprland plugins hyprbars and hyprdrag are ported to the current Hyprland API.

## 0.1.0-19 (2026-10-24)

- The desktop packages include the public WinDoesNot release key for setting up signed package updates. The update channel needs a one-time setup.
- The update page now calls directly configured desktop files a “local desktop installation”.

## 0.1.0-18 (2026-10-24)

- During installation WinDoesNot detects your processor and enables the matching optimized CachyOS packages (x86-64-v3, v4 or Zen 4/5).
- Graphics drivers for NVIDIA, AMD, Intel and virtual machines are set up automatically, even offline, including 32-bit drivers for games.
- The fastest download servers are chosen automatically: during an online installation, otherwise on the first internet connection.
- After the first login a notification shows what was detected and set up.
- Store: choose the installation source (repositories, Flathub, AUR) and review AUR packages before building.
- New settings pages “Kernel and performance” (switch kernels, sched-ext) and “Maintenance” (mirrors, cache, keyring, drivers).
- Restore points before and after every program change; with GRUB, Limine and rEFInd an earlier state can be started from the boot menu.
- Five bundled wallpapers, selectable right in Settings.

## 0.1.0-17 (2026-10-23)

- Updates in plain language: one button for everything, grouped into WinDoesNot, programs and system, with restart hints.
- “Update now” opens the Store with all updates and important Arch notices right away.
- Backups are now called restore points and explain what is and is not saved.
- Does sits pinned right above the taskbar and closes normally again after detaching.
- The login screen shows the correct keyboard layout; the live system shows the boot logo.

## 0.1.0-16 (2026-10-23)

- The AI assistant is now called Does and has its own icon.
- A detached Does window opens again after it was closed.
- The settings update page shows real data: WinDoesNot changes, system updates, Arch news and whether a restart is needed.
- Backups: the password prompt appears inside the settings; listing snapshots no longer asks for a password.
- AUR can be toggled consistently from the Store and desktop settings; updates and search results follow the preference.

## 0.1.0-15 (2026-10-23)

- The terminal in the AI panel loads again.
- New users get the right icons from their first login.
- No Hyprland splash text in the background and no Hyprland update notice after upgrades.

## 0.1.0-14 (2026-10-22)

- The WinDoesNot Store has a fixed taskbar button (can be turned off in the settings).
- Programs installed during a session get their taskbar icon right away.
