# WinDoesNot login screen

Based on [thyx](https://github.com/rccyx/thyx) by rccyx (MIT, `LICENSE`), commit `68a0d7d9617a`.
Changes: WinDoesNot wordmark (`img/`), absolute background paths in `src/effects/Background.qml`,
WinDoesNot palettes and presets. Removed: install scripts, Nix files and the other backgrounds.

- `theme.conf` = default (Cinder, animated). A variant is selected by copying
  `presets/<name>.conf` to `theme.conf.user` (SDDM reads it on top of `theme.conf`).
- Presets: `cinder` (video), `cinder-still`, `fire`, `glut-dunkel`.
- `backgrounds/cinder.mp4`: video by [Graphicfresh Studio](https://www.pexels.com/@graphicfresh-studio-2147859311/)
  (Pexels license); `cinder-still.jpg` is a frame of it.
- `fonts/`: Plus Jakarta Sans (SIL Open Font License, `fonts/OFL.txt`), installed system-wide by the package.
- `Xsetup`: applies the configured keyboard layout before the greeter starts (WinDoesNot).

## Login functions (audit and options)

SDDM only reports `loginFailed()` (no reason) and `sddm.login(user, password, session)`; everything
else is theme work. Strings are German/English via `src/ui/SystemLocale.qml` (follows `/etc/locale.conf`).
Both layouts are covered (the form layout and `Layout="dusk"`). Console lines for the VM test
(`sddm-greeter-qt6 --test-mode --theme <dir>`) start with `[sddm-theme]` (login failed, session changed, layout changed, user selected).

| Function | Before | Now |
|---|---|---|
| Wrong password feedback | none (`onLoginFailed` was empty) | message "Wrong password or login failed. Please try again.", shake, field cleared, focus kept, message hidden when typing starts |
| Busy state | none | button label "Logging in…", button/fields disabled, no double submit |
| Enter submits | yes | yes (also on the button and in the dusk layout) |
| Show/hide password | no | "Show/Hide" toggle in the field (`ShowPasswordToggle`) |
| Caps Lock warning | no | message line via `keyboard.capsLock` (`CapsLockWarning`) |
| Keyboard layout | dusk only (cycle button, no indicator) | indicator + switcher in both layouts when more than one layout exists (`ShowLayoutSwitcher`) |
| User selection | hidden combo only, no way to switch in the form layout | avatar chips + "Other user…" when `userModel.count > 1` (`ShowUserList`); single user stays clean |
| Session chooser | yes, last session remembered by SDDM | plus preselects WinDoesNot/Hyprland when SDDM has no remembered session (`DefaultSession`, regexp) and `ShowSessionChooser` |
| Power | shutdown/restart/sleep | each only if `sddm.canPowerOff/canReboot/canSuspend`; hibernate only if `sddm.canHibernate` exists (`ShowPowerButtons`) |
| Clock and date | yes (form layout, dusk) | unchanged |
| On-screen keyboard | not applicable: this theme does not enable `qtvirtualkeyboard` | unchanged |
| Tab order / focus ring | partly | username, password, show/hide, login, layout, session; new buttons have a focus ring in the accent colour |
| Fingerprint hint | `AutoFingerprintOnLoad` only | `FingerprintHint="true"` shows "Touch the fingerprint reader or enter your password" and allows an empty password submit (starts PAM/pam_fprintd). Written by the `fingerprint-pam-set` action when login fingerprint is on, kept across theme switches |

Keys (all in `theme.conf`, default on, `"false"` switches a feature off): `ShowPasswordToggle`, `CapsLockWarning`,
`ShowLayoutSwitcher`, `ShowUserList`, `ShowSessionChooser`, `ShowPowerButtons`, `DefaultSession`
(regexp, default `windoesnot|hyprland`), `ErrorTextColor` (failure message; default accent), `FingerprintHint` (default off).
Caveat: SDDM reports session index 0 both for "nothing remembered" and "first session chosen last time"; only then `DefaultSession` applies.
