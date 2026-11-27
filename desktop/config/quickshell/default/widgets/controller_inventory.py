"""Discover Linux joystick devices without opening or modifying them."""
from pathlib import Path
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controller_actions import is_physical, supports_rumble


def usb_label(device):
    """Vendor + product from the USB descriptor strings, or None.

    Clone pads often reuse Microsoft/Sony IDs, so the kernel name (e.g. "Microsoft
    X-Box 360 pad") can be wrong, while the strings the device reports are right.
    """
    try:
        path = device.resolve()
    except OSError:
        return None
    for candidate in [path] + list(path.parents)[:6]:
        product_file = candidate / 'product'
        if not product_file.is_file():
            continue
        try:
            product = product_file.read_text(encoding='utf-8', errors='replace').strip()
            manufacturer = (candidate / 'manufacturer').read_text(encoding='utf-8', errors='replace').strip()
        except OSError:
            manufacturer = ''
        if not product:
            return None
        if manufacturer and manufacturer.lower() not in product.lower():
            return manufacturer + ' ' + product
        return product
    return None


def battery_percent(device):
    """Battery level of wireless pads exposed through power_supply, else None."""
    for pattern in ('device/power_supply/*/capacity', 'power_supply/*/capacity'):
        for path in device.glob(pattern):
            try:
                return max(0, min(100, int(path.read_text().strip())))
            except (OSError, ValueError):
                continue
    return None


def list_controllers(sys_class_input=Path('/sys/class/input')):
    """Return currently registered joystick devices, tolerating hot unplug races."""
    controllers = []
    try:
        entries = sorted(sys_class_input.iterdir(), key=lambda p: p.name)
    except OSError:
        return controllers
    for entry in entries:
        if not re.fullmatch(r'js[0-9]+', entry.name):
            continue
        try:
            device = entry / 'device'
            node = '/dev/input/' + entry.name
            # Virtual pads can outlive the USB pad that feeds them. Show only
            # physical devices so the tray reflects actual connections.
            if not is_physical(node, sys_class_input):
                continue
            device_path = device.resolve(strict=True)
            name = (device / 'name').read_text(encoding='utf-8', errors='replace').strip()
            if not name:
                continue
            try:
                bustype = (device / 'id' / 'bustype').read_text(encoding='ascii').strip().lower()
            except OSError:
                bustype = ''
            transport = {'0003': 'usb', '0005': 'bluetooth'}.get(bustype, 'other')
            if transport == 'usb':
                name = usb_label(device) or name
            rumble = supports_rumble(node, sys_class_input)
            battery = battery_percent(device)
            if device.resolve(strict=True) != device_path:
                continue
            controllers.append({'name': name, 'node': node, 'transport': transport,
                                'rumble': rumble, 'battery': battery})
        except OSError:
            # A device may disappear between enumeration and reading its name.
            continue
    return controllers


if __name__ == '__main__':
    print(json.dumps({'controllers': list_controllers()}, ensure_ascii=False))
