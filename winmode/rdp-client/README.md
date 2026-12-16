# windoesnot-rdp

The window client for Windows mode. Each Windows app window becomes a native
Wayland window of its own. The client takes FreeRDP's arguments on standard
input and serves `org.windoesnot.RemoteApp` on the session bus. The agent
(`winmode/winmode/rdp.py`, `agent.py`) drives it through that bus.

## Origin

This is Wild OS's `wildos-rdp`:

- Source: `packages/wildos-rdp` in github.com/wildorigins/wildos
- Commit: 2cc5da5, 2026-12-15
- Licence: GPL-3.0-or-later, see `../LICENSE.wildos`

We moved from `sdl-freerdp3` to it. SDL never told Windows the size Hyprland
gave a window. As a result, Windows apps stayed at their own size inside
their tile, drew a second title bar and lagged when dragged.

## Changes for WinDoesNot

- **Names.**
  - Binary: `windoesnot-rdp`, installed in `/usr/libexec/windoesnot/`.
  - Bus: `org.windoesnot.RemoteApp`.
  - Guest program: `windoesnot-guest.exe`.
  - Environment variables: `WINDOESNOT_RDP_*`.
  - State file: `~/.local/state/windoesnot/`.
- **Window app ids.** These are `windows.<app>` (the desktop entry
  `windows.<app>.desktop`), or `windows.<program>` for windows no app claims.
  This matches the Hyprland rules for `^windows\..*` (no hyprbars, fit to
  screen).
- **Tiling (`railwindow.cpp`).** Wild OS lets Windows decide the size, and
  KWin follows. Hyprland decides the size of a tiled window instead.
  - A tiled window is one Hyprland marks as tiled (xdg-shell tiled states,
    read through `QtWaylandClient` private API) or maximised. Its size is the
    compositor's: Windows is sent that size (`followCompositor`), and the
    window never takes Windows' size. Hyprland does not send a tile's size
    again, so a window resized to Windows' size sat small in its tile.
  - Hyprland reports tiled windows as maximised. Under Hyprland that never
    reaches Windows (`maximisedHere`). Before, Windows held every tile
    maximised, restored it when it was dragged and maximised it again.
  - An app with a fixed size keeps it: the client asks once per size.
  - Space that Windows' picture does not cover is filled with a solid colour,
    not left with stale pixels.
- **Maximise (`maximiseOnDesktop`).** The app's own maximise button (or a
  double click on its title bar) maximises the window on the desktop, like
  the button on Linux windows: full screen in a tile, the work area when
  floating (`~/.config/hypr/toggle-maximize.sh`). Windows keeps the app
  restored at the window's size. The same button puts it back.
- **Places (`hyprland.cpp`).** KWin's place script tells the client where
  each window is; Hyprland tells a Wayland client nothing. The client reads
  Hyprland's event socket and window list (`j/clients`) and moves each
  window in Windows to the same place, so clicks land in the right window.
  A place counts once it is the same twice in a row, so a window being
  dragged is not sent halfway.
  Each window carries its own `xdg-toplevel-tag` (`windoesnot-rdp-<pid>-<n>`),
  which Hyprland lists as `xdgTag`, so two windows of one app with the
  same title are told apart. A size sent to Windows for a tile goes with
  the tile's place, never with Windows' old place for it.
- **Several windows.** Windows hands a click to the window it has in front
  at that place, and an app it keeps larger than its tile (its smallest
  size) lies over its neighbour there. Every press raises that window in
  Windows and waits 60 ms for the activation to reach the input channel;
  the press and what follows go after it. Focus also holds the first
  mouse, wheel and keyboard input for 60 ms, since focus can reach the
  client before the click after a workspace switch; held input goes out
  when the window loses focus. Pointer entry alone does not raise a
  window in Windows (with focus not following the mouse, keys would go to
  the window under the pointer). A new window in Windows resets the
  frontmost id.
- **Minimise.** The app's own minimise button moves the window to
  `special:minimized`, as the desktop's does; a window minimised on the
  desktop (taskbar, show desktop) is minimised in Windows and restored
  when it comes back.
- **Moves from the title bar.** When a local move ends, Windows gets the
  window's place and then the button release, also when Windows ended its
  loop itself (as FreeRDP's clients do). After a run of sizes the window is
  given one more size, a pixel less and back, a second later: Notepad,
  moved by its title bar before, otherwise kept its content laid out for
  the first size of the run. The same after a single size (a window put
  back into a larger tile after the client reconnected). A loading window
  handed to a tiled app keeps the tile's size even while an old Windows
  resize answer is in flight.
- **Notepad tab drag.** The short-lived full-monitor `DataExchangeHost.exe`
  window is a Windows drag target. The client asks for a full-screen window's
  program before showing it and keeps this overlay invisible.
- **Screens at other scales.** Windows draws every window at the session's
  scale; on a second screen at another scale (1.0 next to 1.25) the
  picture is scaled to it, and Windows' damage is converted at the
  session's scale, not the screen's.
- **Menus.** A popup whose first picture is still empty (Windows 11 menus)
  is checked again until something is drawn, so its see-through shadow and
  corners are not black.
- **No loading window.** Wild OS's loading window is never shown: an app's
  window appears when Windows draws it, as a Linux app's does, and a long
  wait (Windows still starting) has the desktop's own card. The hidden
  placeholder still ties the first window to its launch (app id, icon,
  cancel, timeout).
- **Limits.** Hyprland does not keep a tile at a window's smallest size.
  An app in a smaller tile is shown cut off, as a Linux app would be.
- **Start-up.** `WaylandExtras` is set up right after the application. Set up
  later, from the loading window's first expose, its roundtrip ran that
  expose again and the client hung on its own static initialisation.
- **Scale.** Under Hyprland the scale the agent asks for (`/scale-desktop`,
  the monitor's exact scale) is used. A window just shown still has
  Wayland's whole-number scale (2 for 1.25), and connecting with that drew
  every app far too large.
- **Keyboard layout.** It is read from Hyprland (`input:kb_layout` and
  `input:kb_variant`) before kxkbrc and `/etc/default/keyboard`.
- **Style.** Light/dark mode and the accent colour come from the desktop's
  `~/.config/quickshell/default/settings.txt`, not from kdeglobals or wildosrc.
- **KWin-only parts.** These are the place script, the work-area script and
  the `kde-output-device-v2` outputs. They stay in the code. Without KWin the
  client sizes and places windows itself. The KWin script is not installed.
  `protocols/kde-output-device-v2.xml` (MIT-CMU, from plasma-wayland-protocols)
  is vendored so the build needs no KDE development packages.
- **Monitor scale.** Without KWin's output description, every monitor gets
  the session's scale. The agent takes that scale from Hyprland's focused
  monitor. Monitors with different scales are not handled exactly yet
  (untested).

## Build

The `windoesnot-winmode` package builds the client inside the image, against
the image's own Qt and FreeRDP (`../PKGBUILD.in`). The client uses Qt's
private API (`Qt6::GuiPrivate`, `Qt6::WaylandClientPrivate`), so a Qt update
needs a rebuild of that package.

To build by hand:

    cmake -G Ninja -S winmode/rdp-client -B build/rdp -D CMAKE_BUILD_TYPE=Release
    cmake --build build/rdp && ctest --test-dir build/rdp
