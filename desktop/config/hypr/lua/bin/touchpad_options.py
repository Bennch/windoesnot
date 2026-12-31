"""Extra touchpad options of Settings > Input (click method, middle button, tap-and-drag, drag lock, scroll speed, pointer speed).

Pure functions, used by hypr_state.update(). Every option is optional in the payload and is only written to the state when it
differs from Hyprland's own default; at its default it is removed again. A user who never touches these options therefore
gets no new key in state.lua and exactly the behaviour of before.

Option names (Lua API: the hyprctl key with ':' and '-' turned into '.' and '_', see hypr_bridge.keyword):
  verified in this repo (already used): input.touchpad.natural_scroll, disable_while_typing, tap_to_click
  taken from the Hyprland wiki (input:touchpad:), not verifiable offline: clickfinger_behavior, middle_button_emulation,
  tap_and_drag, drag_lock (int: 0 off, 1 on), scroll_factor
Pointer speed has no touchpad category in Hyprland: it is stored as state['touchpad']['sensitivity'] and applied per device
by touchpad.lua (hl.device with the device name taken from /proc/bus/input/devices).
"""

# payload key -> (state option, default, kind)
OPTIONS = {
    'touchpad_click_method': ('input.touchpad.clickfinger_behavior', False, 'click_method'),
    'touchpad_middle_emulation': ('input.touchpad.middle_button_emulation', False, 'bool'),
    'touchpad_tap_and_drag': ('input.touchpad.tap_and_drag', True, 'bool'),
    'touchpad_drag_lock': ('input.touchpad.drag_lock', 0, 'drag_lock'),
    'touchpad_scroll_factor': ('input.touchpad.scroll_factor', 1.0, 'scroll'),
}
CLICK_METHODS = ('areas', 'clickfinger')
SCROLL_RANGE = (0.1, 10.0)
SPEED_RANGE = (-1.0, 1.0)


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(f'Value outside {low}..{high}')
    return float(value)


def convert(kind, value):
    """Payload value -> value stored in the state option. Raises ValueError for anything invalid."""
    if kind == 'bool':
        if not isinstance(value, bool):
            raise ValueError('Expected a boolean')
        return value
    if kind == 'click_method':
        if value not in CLICK_METHODS:
            raise ValueError('Unknown click method')
        return value == 'clickfinger'
    if kind == 'drag_lock':
        if not isinstance(value, bool):
            raise ValueError('Expected a boolean')
        return 1 if value else 0
    if kind == 'scroll':
        return round(_number(value, *SCROLL_RANGE), 2)
    raise ValueError('Unknown option kind')


def apply(state, values):
    """Apply the optional touchpad keys of an 'input' payload to state (in place); returns state."""
    options = state['options']
    for key, (option, default, kind) in OPTIONS.items():
        if key not in values:
            continue
        converted = convert(kind, values[key])
        if converted == default:
            options.pop(option, None)
        else:
            options[option] = converted
    if 'touchpad_speed' in values:
        speed = values['touchpad_speed']
        if speed is None:
            state.pop('touchpad', None)
        else:
            state['touchpad'] = {'sensitivity': round(_number(speed, *SPEED_RANGE), 2)}
    return state
