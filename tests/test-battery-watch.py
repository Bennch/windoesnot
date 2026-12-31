#!/usr/bin/env python3
"""windoesnot-battery-watch: level logic, hysteresis, countdown, no-battery exit, settings. No real system touched."""
import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('bw', str(ROOT / 'desktop/bin/windoesnot-battery-watch'))
spec = importlib.util.spec_from_loader('bw', loader)
bw = importlib.util.module_from_spec(spec); loader.exec_module(bw)
CFG = dict(bw.DEFAULTS)


def stream(samples, cfg=CFG, countdown=True, step=20):
    """Feed (pct, state) samples through evaluate(); returns the list of action lists."""
    state, out, now = bw.new_state(), [], 1000.0
    for pct, battery_state in samples:
        state, actions = bw.evaluate(state, pct, battery_state, cfg, now, countdown)
        out.append(actions)
        now += step
    return out


def flat(result):
    return [a for actions in result for a in actions]


class Levels(unittest.TestCase):
    def test_levels_fire_once_each_on_the_way_down(self):
        result = flat(stream([(p, 'discharging') for p in (30, 21, 20, 19, 12, 10, 9, 6, 5, 4)]))
        self.assertEqual([a for a in result if a[0] == 'notify'], [('notify', 'low'), ('notify', 'verylow'), ('notify', 'critical')])

    def test_no_repeat_until_above_again(self):
        down = [(p, 'discharging') for p in (21, 19, 18, 19, 18)]  # wobble around 20 %: hysteresis keeps it quiet
        self.assertEqual(flat(stream(down)).count(('notify', 'low')), 1)
        up_and_down = down + [(30, 'charging'), (22, 'discharging'), (19, 'discharging')]
        self.assertEqual(flat(stream(up_and_down)).count(('notify', 'low')), 2)

    def test_only_while_discharging(self):
        self.assertEqual(flat(stream([(4, 'charging'), (4, 'fully-charged'), (4, 'pending-charge'), (4, 'unknown')])), [])

    def test_jump_fires_only_the_most_severe(self):
        result = flat(stream([(40, 'discharging'), (8, 'discharging'), (7, 'discharging')]))
        self.assertEqual(result, [('notify', 'verylow')])

    def test_critical_countdown_acts_after_60_seconds(self):
        result = stream([(5, 'discharging')] + [(5, 'discharging')] * 4, step=20)
        flat_actions = flat(result)
        self.assertEqual(flat_actions[0], ('notify', 'critical'))
        self.assertEqual([a[1] for a in flat_actions if a[0] == 'countdown'], [40, 20])
        self.assertEqual(flat_actions.count(('act',)), 1)
        self.assertEqual(flat_actions[-1], ('act',))

    def test_unplugging_again_after_a_short_charge_counts_down_again(self):
        result = flat(stream([(5, 'discharging'), (5, 'charging'), (4, 'discharging'), (4, 'discharging')], step=100))
        self.assertEqual(result.count(('notify', 'critical')), 2)
        self.assertEqual(result[-1], ('act',))

    def test_charger_cancels_countdown_and_no_act(self):
        result = flat(stream([(5, 'discharging'), (5, 'discharging'), (5, 'charging'), (5, 'discharging'), (5, 'discharging'), (5, 'discharging'), (5, 'discharging')]))
        self.assertIn(('cancelled',), result)
        # still at 5 %: the level is not repeated, but nothing may have acted before the cancel
        self.assertLess(result.index(('cancelled',)), len(result))
        self.assertNotIn(('act',), result[:result.index(('cancelled',))])

    def test_without_policy_critical_is_only_a_notification(self):
        result = flat(stream([(5, 'discharging')] * 6, countdown=False))
        self.assertEqual(result, [('notify', 'critical')])

    def test_full_notice_optional_and_once(self):
        self.assertEqual(flat(stream([(100, 'fully-charged')] * 3)), [])
        cfg = dict(CFG, full=True)
        self.assertEqual(flat(stream([(100, 'fully-charged')] * 3, cfg)), [('full',)])
        self.assertEqual(flat(stream([(100, 'fully-charged'), (90, 'discharging'), (100, 'fully-charged')], cfg)), [('full',), ('full',)])


class Config(unittest.TestCase):
    def test_sanitize_enforces_order_and_types(self):
        self.assertEqual(bw.sanitize({'low': 10, 'verylow': 12}), bw.DEFAULTS)
        self.assertEqual(bw.sanitize({'low': '30'})['low'], 20)
        self.assertEqual(bw.sanitize({'low': 30, 'verylow': 12, 'critical': 4})['low'], 30)
        self.assertIs(bw.sanitize({'enabled': 'no'})['enabled'], True)
        self.assertEqual(bw.sanitize(None), bw.DEFAULTS)

    def test_set_value_validates(self):
        self.assertEqual(bw.set_value(dict(CFG), 'low', '30')['low'], 30)
        self.assertIs(bw.set_value(dict(CFG), 'full', 'true')['full'], True)
        for key, value in (('low', '9'), ('verylow', '25'), ('bogus', '1'), ('critical', '99')):
            with self.assertRaises(ValueError):
                bw.set_value(dict(CFG), key, value)

    def test_roundtrip_and_broken_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'sub/battery-watch.json'
            self.assertEqual(bw.load_config(path), bw.DEFAULTS)
            bw.save_config(dict(CFG, low=25), path)
            self.assertEqual(bw.load_config(path)['low'], 25)
            path.write_text('{nope')
            self.assertEqual(bw.load_config(path), bw.DEFAULTS)

    def test_effective_action(self):
        conf = '[UPower]\nCriticalPowerAction=Hibernate\n'
        self.assertEqual(bw.effective_action(conf, True), 'hibernate')
        self.assertEqual(bw.effective_action(conf, False), 'poweroff')   # never suspend
        self.assertEqual(bw.effective_action('CriticalPowerAction=HybridSleep', True), 'hybrid-sleep')
        self.assertEqual(bw.effective_action('', True), 'poweroff')
        self.assertEqual(bw.effective_action('CriticalPowerAction=PowerOff', True), 'poweroff')


UPOWER_OUT = 'native-path: BAT0\n  present: yes\n  state: {state}\n  percentage: {pct}%\n'


class Runner:
    def __init__(self, readings, battery=True, hibernate='yes'):
        self.readings, self.battery, self.hibernate, self.calls = list(readings), battery, hibernate, []

    def __call__(self, argv, timeout=5):
        self.calls.append(argv)
        if argv[:2] == ['upower', '-e']:
            return 0, '/org/freedesktop/UPower/devices/battery_BAT0\n' if self.battery else '/org/freedesktop/UPower/devices/line_power_AC\n'
        if argv[:2] == ['upower', '-i']:
            pct, state = self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]
            return 0, UPOWER_OUT.format(pct=pct, state=state)
        if argv[:2] == ['systemctl', 'can-hibernate']:
            return 0, self.hibernate + '\n'
        return 0, ''


class Loop(unittest.TestCase):
    def test_no_battery_exits_zero_without_notifying(self):
        runner = Runner([], battery=False)
        sent = []
        self.assertEqual(bw.watch(runner=runner, send=lambda *a, **k: sent.append(a), ticks=3, sleep=lambda s: None), 0)
        self.assertEqual(sent, [])
        self.assertEqual([c[0] for c in runner.calls], ['upower'])

    def test_read_battery_parsing(self):
        self.assertEqual(bw.read_battery(Runner([(55.5, 'discharging')])), (55.5, 'discharging'))
        self.assertIsNone(bw.read_battery(lambda argv, timeout=5: (1, '')))
        self.assertIsNone(bw.read_battery(lambda argv, timeout=5: (0, 'present: no\n')))

    def test_loop_sends_and_acts_with_injected_callables(self):
        clock = iter(range(0, 10000, 30))
        sent, acted = [], []
        def send(title, body, urgency='normal', replace_id=None, icon='', timeout_ms=0):
            sent.append((title, urgency, replace_id)); return 77
        runner = Runner([(19, 'discharging'), (5, 'discharging'), (5, 'discharging'), (5, 'discharging')])
        saved = bw.UPOWER_CONF
        bw.UPOWER_CONF = Path('/nonexistent/UPower.conf')   # hermetic: runners may ship a real UPower.conf
        try:
            bw.watch(cfg_loader=lambda: dict(CFG), runner=runner, send=send, act=acted.append, clock=lambda: next(clock),
                     sleep=lambda s: None, ticks=4, managed=True)
        finally:
            bw.UPOWER_CONF = saved
        self.assertEqual(acted, ['poweroff'])   # no UPower.conf in the test sandbox -> poweroff, never suspend
        self.assertTrue(sent[0][0].startswith(('Battery low', 'Akku niedrig')))
        self.assertEqual(sent[0][1], 'normal')
        critical = [s for s in sent if s[1] == 'critical']
        self.assertTrue(critical and critical[-1][2] == 77)   # countdown ticks replace the same notification

    def test_disabled_does_nothing(self):
        sent = []
        bw.watch(cfg_loader=lambda: dict(CFG, enabled=False), runner=Runner([(1, 'discharging')]), send=lambda *a, **k: sent.append(a),
                 sleep=lambda s: None, ticks=3)
        self.assertEqual(sent, [])

    def test_sender_uses_argv_and_returns_id(self):
        calls = []
        def runner(argv, timeout=5):
            calls.append(argv); return 0, '42\n'
        self.assertEqual(bw.make_sender(runner)('T', 'B', 'critical', 41), 42)
        self.assertEqual(calls[0][0], 'notify-send')
        self.assertIn('-r', calls[0]); self.assertEqual(calls[0][-2:], ['T', 'B'])


class Wiring(unittest.TestCase):
    def test_autostart_and_tool_present(self):
        self.assertIn('"windoesnot-battery-watch"', (ROOT / 'desktop/config/hypr/lua/reference.lua').read_text())
        self.assertTrue((ROOT / 'desktop/bin/windoesnot-battery-watch').stat().st_mode & 0o111)


if __name__ == '__main__':
    unittest.main()
