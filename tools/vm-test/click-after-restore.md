# Pointer release after restoring a minimized window

Boot the release ISO in a disposable VM, then use `tools/vmctl.py` and its VM name
for all commands below. Never run these commands against the host compositor.

1. Push `tools/vm-test/pointer-events.qml` to `/tmp/pointer-events.qml` with
   `vmctl push`. Run it as the live desktop user with `XDG_RUNTIME_DIR` and
   `WAYLAND_DISPLAY` from that session. Set `QT_QPA_PLATFORM=wayland` and
   `WAYLAND_DEBUG=client`; redirect output to `/tmp/pointer-events.log`.
2. Use `vmctl hmp mouse_set 4` for the USB tablet, then `vmctl click` for the
   window's titlebar minimize button, its taskbar icon, and the window content.
   Repeat using the taskbar icon to minimize and restore.
3. In the guest, inspect `grep -E 'wl_pointer.*(enter|leave|button)' \
   /tmp/pointer-events.log`. The first content click after each restore must
   have exactly one `wl_pointer.button(..., 272, 1)` and one
   `wl_pointer.button(..., 272, 0)` in that order. `272` is left click.
4. Repeat with Firefox for the tab gesture, because the protocol probe cannot
   verify Firefox's own drag behavior.

The titlebar button's press is consumed by hyprbars and should produce no
client button event. Enter/leave events when the pointer crosses surfaces are
normal and are not additional clicks.
