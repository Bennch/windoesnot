#!/usr/bin/env python3
"""Bluetooth rows use one colour rule: accent = on (connected button, default-device marker), grey = off (connect button, marker ring).
Before, the connected device had a grey button and an accent marker, the others the reverse, which read as swapped states."""
from pathlib import Path

source = (Path(__file__).resolve().parents[1] / 'desktop/config/quickshell/default/widgets/BluetoothPanel.qml').read_text()
disconnect = source[source.index('// Disconnect button for connected device'):source.index('// Connect button for paired but disconnected device')]
connect = source[source.index('// Connect button for paired but disconnected device'):source.index('// Pair button for available')]
assert 'bluetoothPanel.accentColor' in disconnect and '#4a4a4a' not in disconnect, 'connected = on = accent'
assert '#4a4a4a' in connect and 'bluetoothPanel.accentColor' not in connect, 'not connected = off = grey'
print('PASS: Bluetooth buttons follow one colour rule (accent = on, grey = off)')
