# Windows mode backend source

This tree ports Wild OS commit `36397e8b3c305128c9d60a7c8ac6ea0df0955305`
under its GPLv3 licence. The ISO installs it as the package `windoesnot-winmode` (built from `winmode/PKGBUILD.in`, guest agent compiled with mono in the image).
`desktop/bin/windoesnot-winmode` is the JSON entry point; `--demo` keeps the
simulated backend for UI work.

The intended package layout is:

| Source | Installed location |
|---|---|
| `winmode/winmode/*.py` | `/usr/lib/windoesnot/winmode/` |
| `winmode/bin/winmoded` | `/usr/libexec/windoesnot/winmoded` |
| `winmode/data/templates/`, `compat/`, `mimeapps.list` | `/usr/share/windoesnot/winmode/` |
| `winmode/guest/*.ps1` and built `windoesnot-guest.exe` | `/usr/share/windoesnot/winmode/guest/` |
| `winmode/data/session/*` | systemd user and session D-Bus service directories |
| `winmode/data/system/*` | systemd system and system D-Bus service directories |
| `winmode/data/org.windoesnot.WindowsMode1.conf` | system D-Bus policy directory |
| `winmode/data/org.windoesnot.winmode.policy` | Polkit actions directory |

The entry points use `/usr/lib/windoesnot` after installation; the
`WINDOESNOT_WINMODE_LIB` override is available for tests. Package construction
must also provide the guest executable from
`make -C winmode guest` and the Python GI/Secret, Pillow, libvirt/QEMU,
FreeRDP SDL, xorriso and Windows media dependencies. The source Makefile's
`check` target runs offline; it does not start libvirt or Windows.

SDL FreeRDP lacks Wild's per-window D-Bus API. The first RemoteApp gets
`windows.<id>` as its Wayland app_id. Later apps opened in that RDP session
cannot yet receive separate classes. The real guest, install, multi-app
behaviour, and service packaging must be validated before an ISO release.
