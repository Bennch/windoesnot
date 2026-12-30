#!/usr/bin/env python3
"""Static regression checks for the login functions of both SDDM greeter themes (QML cannot run offline).

For each theme: wrong-password feedback, busy state, Caps Lock, user/session models, guarded power buttons,
fingerprint hint, [sddm-theme] console lines, and German + English text for every string key.
Visual check afterwards: sddm-greeter-qt6 --test-mode --theme <dir>.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEMES = ROOT / 'desktop/share/sddm/themes'
WDN = THEMES / 'windoesnot'
SIL = THEMES / 'silentsddm'


def read(*parts):
    return Path(*parts).read_text(encoding='utf-8')


def qml_text(directory):
    return '\n'.join(p.read_text(encoding='utf-8') for p in sorted(Path(directory).rglob('*.qml')))


def table_keys(text, name):
    """Keys of the JS object literal `name: ({...})`/`const name = {...}` that holds the strings."""
    match = re.search(r'(?:const\s+' + name + r'\s*=\s*|readonly property var ' + name + r':\s*\()\{(.*?)\}\)?\n', text, re.S)
    assert match, name
    return set(re.findall(r'(\w+):\s*"', match.group(1)))


class WinDoesNotTheme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = qml_text(WDN / 'src')
        cls.main = read(WDN, 'src/Main.qml')
        cls.locale = read(WDN, 'src/ui/SystemLocale.qml')
        cls.conf = read(WDN, 'theme.conf')

    def test_failure_feedback(self):
        self.assertIn('function onLoginFailed()', self.main)
        self.assertIn('handleLoginFailed', self.main)
        self.assertRegex(self.main, r'loginError = true')
        self.assertRegex(self.main, r'password\.text = ""')           # field cleared
        self.assertIn('passwordInput.shake()', self.main)            # shake animation
        self.assertIn('duskLayout.shake()', self.main)
        self.assertIn('forceActiveFocus', self.main)                  # focus stays in the password field
        self.assertRegex(self.main, r'onTextChanged[^\n]*loginError = false|function onTextChanged\(\) \{[^}]*loginError = false')
        self.assertIn('systemLocale.text("loginFailed")', self.main)

    def test_busy_state_blocks_double_submit(self):
        button = read(WDN, 'src/components/buttons/LoginButton.qml')
        self.assertIn('root.loginBusy', button)
        self.assertRegex(button, r'if \(!canLogin \|\| root\.loginBusy\)')
        self.assertIn('"loggingIn"', button)
        self.assertIn('Keys.onReturnPressed', button)                 # Enter submits
        self.assertIn('root.loginBusy = true', self.main)             # dusk layout too

    def test_password_toggle_and_caps_lock(self):
        field = read(WDN, 'src/components/inputs/PasswordField.qml')
        self.assertIn('revealed', field)
        self.assertIn('ShowPasswordToggle', field)
        self.assertIn('keyboard.capsLock', self.main)
        self.assertIn('CapsLockWarning', self.main)
        self.assertIn('systemLocale.text("capsLock")', self.main)

    def test_layout_user_session_models(self):
        layout = read(WDN, 'src/components/buttons/LayoutButton.qml')
        self.assertIn('keyboard.layouts', layout)
        self.assertIn('keyboard.currentLayout', layout)
        self.assertIn('[sddm-theme] layout changed', layout)
        picker = read(WDN, 'src/components/inputs/UserPicker.qml')
        self.assertIn('userModel', picker)
        self.assertIn('userModel.count > 1', picker)                  # single-user case stays clean
        self.assertIn('otherUser', picker)
        env = read(WDN, 'src/components/buttons/EnvironmentButton.qml')
        self.assertIn('sessionModel', env)
        self.assertIn('[sddm-theme] session changed', env)
        self.assertIn('preferredSessionIndex', env)
        self.assertRegex(self.main, r'windoesnot\|hyprland')

    def test_power_buttons_are_guarded(self):
        power = read(WDN, 'src/layouts/SystemButtonsLayout.qml')
        for name in ('canPowerOff', 'canReboot', 'canSuspend', 'canHibernate'):
            self.assertRegex(power, r'typeof sddm\.' + name + r' !== "undefined" && sddm\.' + name)
        self.assertIn('typeof sddm.hibernate === "function"', read(WDN, 'src/components/buttons/SystemButton.qml'))
        for name in ('canSuspend', 'canHibernate', 'canReboot', 'canPowerOff'):  # dusk menu
            self.assertRegex(self.main, r'typeof sddm\.' + name + r' !== "undefined" && sddm\.' + name)

    def test_fingerprint_hint(self):
        self.assertIn('cfg.FingerprintHint === "true"', self.main)
        self.assertIn('systemLocale.text("fingerprintHint")', self.main)
        button = read(WDN, 'src/components/buttons/LoginButton.qml')
        self.assertRegex(button, r'p\.length > 0 \|\| root\.fingerprintHint')   # empty password allowed
        self.assertIn('sddm.login(userName, pwd, environmentIndex)', button)
        self.assertIn('!duskPassword.text && !root.fingerprintHint', self.main)
        self.assertRegex(self.conf, r'(?m)^FingerprintHint=false')

    def test_console_logging(self):
        for marker in ('login failed', 'session changed', 'layout changed'):
            self.assertIn('[sddm-theme] ' + marker, self.src)

    def test_strings_german_and_english(self):
        de, en = table_keys(self.locale, 'de'), table_keys(self.locale, 'en')
        self.assertEqual(de, en)
        used = set(re.findall(r'(?:systemLocale|SystemLocale)\.text\("(\w+)"\)', self.src))
        used |= set(re.findall(r'\bsystemLocale\.text\("(\w+)"\)', self.src))
        self.assertFalse(used - en, used - en)
        for key in ('loginFailed', 'loggingIn', 'showPassword', 'hidePassword', 'capsLock', 'fingerprintHint',
                    'otherUser', 'keyboardLayout', 'hibernate', 'enterUser'):
            self.assertIn(key, en)
        self.assertIn('Wrong password or login failed. Please try again.', self.locale)
        self.assertIn('Falsches Passwort', self.locale)

    def test_switches_default_on_in_config(self):
        for key in ('ShowPasswordToggle', 'CapsLockWarning', 'ShowLayoutSwitcher', 'ShowUserList',
                    'ShowSessionChooser', 'ShowPowerButtons'):
            self.assertRegex(self.conf, r'(?m)^' + key + r'="true"')
            self.assertIn(key, self.src)
            self.assertIn(key, read(WDN, 'README.md'))
        self.assertIn('FingerprintHint', read(WDN, 'README.md'))

    def test_no_new_hardcoded_colours_in_new_components(self):
        for name in ('src/components/buttons/LayoutButton.qml', 'src/components/inputs/UserPicker.qml'):
            self.assertNotRegex(read(WDN, name), r'"#[0-9a-fA-F]{3,8}"')


class SilentTheme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = qml_text(SIL / 'components') + read(SIL, 'Main.qml')
        cls.login = read(SIL, 'components/LoginScreen.qml')
        cls.strings = read(SIL, 'components/Strings.qml')
        cls.config = read(SIL, 'components/Config.qml')

    def test_failure_feedback(self):
        self.assertIn('function onLoginFailed()', self.login)
        self.assertIn('loginMessage.warn(Strings.t("loginFailed"), "error")', self.login)
        self.assertIn('password.text = ""', self.login)
        self.assertIn('password.shake()', self.login)
        self.assertIn('password.input.forceActiveFocus()', self.login)
        self.assertRegex(self.login, r'function onTextChanged\(\) \{[^}]*loginMessage\.failure[^}]*loginMessage\.clear\(\)')

    def test_busy_state_blocks_double_submit(self):
        self.assertIn('safeStateChange("authenticating")', self.login)
        self.assertRegex(self.login, r'if \(state === "authenticating"\)\s*return;')
        self.assertIn('Strings.t("loggingIn")', read(SIL, 'components/Spinner.qml'))

    def test_password_toggle(self):
        inp = read(SIL, 'components/Input.qml')
        self.assertIn('revealed', inp)
        self.assertIn('Config.showPasswordToggle', inp)
        self.assertIn('function shake()', inp)
        for icon in ('eye.svg', 'eye-off.svg'):
            self.assertTrue((SIL / 'icons' / icon).is_file())

    def test_caps_lock_uses_keyboard_state(self):
        main = read(SIL, 'Main.qml')
        self.assertIn('keyboard.capsLock', main)
        self.assertIn('onCapsLockChanged', main)
        self.assertIn('Config.capsLockWarning', self.login)
        for path in (SIL / 'components').glob('*.qml'):  # the key-press toggle is only a fallback
            for match in re.finditer(r'root\.capsLockOn = !root\.capsLockOn', path.read_text()):
                before = path.read_text()[:match.start()].rsplit('\n', 2)[-2]
                self.assertIn('typeof keyboard', before, path.name)

    def test_user_session_layout(self):
        self.assertIn('userModel', self.login)
        self.assertIn('canPickOtherUser', self.login)
        self.assertIn('userModel.count > 1', self.login)
        self.assertIn('Strings.t("otherUser")', self.login)
        self.assertIn('Config.preferredSessionIndex', read(SIL, 'components/SessionSelector.qml'))
        self.assertIn('sessionModel', read(SIL, 'components/SessionSelector.qml'))
        menu = read(SIL, 'components/MenuArea.qml')
        self.assertIn('[sddm-theme] session changed', menu)
        self.assertIn('[sddm-theme] layout changed', menu)
        self.assertIn('keyboard.layouts', menu)
        self.assertIn('QtQuick.VirtualKeyboard', menu)              # on-screen keyboard toggle exists
        self.assertIn('loginScreen.showKeyboard = !loginScreen.showKeyboard', menu)

    def test_power_buttons_are_guarded(self):
        power = read(SIL, 'components/PowerMenu.qml')
        for name in ('canPowerOff', 'canReboot', 'canSuspend', 'canHibernate'):
            self.assertRegex(power, r'typeof sddm\.' + name + r' !== "undefined" && sddm\.' + name)
        self.assertIn('visible: selector.canHibernate', power)
        self.assertIn('visible: selector.canPowerOff', power)
        self.assertIn('typeof sddm.hibernate === "function"', power)

    def test_fingerprint_hint(self):
        self.assertIn('config.stringValue("FingerprintHint") === "true"', self.config)
        self.assertIn('Config.fingerprintHint ? Strings.t("fingerprintHint")', self.login)
        self.assertIn('sddm.login(user, password.text, sessionIndex)', self.login)  # empty password reaches PAM

    def test_clock_on_login_screen(self):
        self.assertIn('LoginClock {', self.login)
        self.assertIn('Config.showLoginClock', read(SIL, 'components/LoginClock.qml'))

    def test_console_logging(self):
        for marker in ('login failed', 'session changed', 'layout changed'):
            self.assertIn('[sddm-theme] ' + marker, self.src)

    def test_strings_german_and_english(self):
        de, en = table_keys(self.strings, 'de'), table_keys(self.strings, 'en')
        self.assertEqual(de, en)
        used = set(re.findall(r'Strings\.t\("(\w+)"\)', self.src))
        self.assertFalse(used - en, used - en)
        for key in ('loginFailed', 'loggingIn', 'showPassword', 'hidePassword', 'capsLock', 'fingerprintHint',
                    'otherUser', 'hibernate', 'enterUser'):
            self.assertIn(key, en)
        self.assertIn('Wrong password or login failed. Please try again.', self.strings)
        self.assertIn('Falsches Passwort', self.strings)
        self.assertIn('Strings Strings.qml', read(SIL, 'components/qmldir'))
        self.assertIn('Strings components/Strings.qml', read(SIL, 'qmldir'))

    def test_switches_default_on_and_documented(self):
        conf = read(SIL, 'configs/default.conf')
        readme = read(SIL, 'README.md')
        for key in ('show-password-toggle', 'capslock-warning', 'shake-on-failure', 'show-other-user',
                    'show-hibernate', 'show-login-clock'):
            self.assertRegex(conf, r'(?m)^' + key + r' = true')
            self.assertIn("config['" + key + "'] === \"false\" ? false : true", self.config)
            self.assertIn(key, readme)
        self.assertIn('FingerprintHint', readme)


if __name__ == '__main__':
    unittest.main()
