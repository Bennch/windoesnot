#!/usr/bin/env python3
"""Read-only hybrid graphics detector (laptops with an integrated and a discrete GPU). Prints JSON; changes nothing.

    python3 -I /usr/lib/windoesnot/hybrid_gpu.py

Sources: `lspci -nnk` (names, ids, kernel driver), /sys/bus/pci/devices/<slot>/ (boot_vga, power/runtime_status,
power/control, mem_info_vram_total) and /sys/class/drm (which card has a connected screen), plus the environment
variable AQ_DRM_DEVICES, which tells Hyprland (Aquamarine) which GPUs to use and in which order. Every path and the
program lookup are parameters so the tests can feed fixtures.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

GPU_CLASSES = ('0300', '0302', '0380')
VENDORS = {'8086': 'intel', '1002': 'amd', '10de': 'nvidia'}
NVIDIA_ENV = '__NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia'
LSPCI_HEAD = re.compile(r'^(?P<slot>[0-9a-fA-F:.]+)\s+(?P<cls>[^\[\n]*)\[(?P<classid>[0-9a-f]{4})\]:\s+(?P<name>.*?)\s+\[(?P<vendor>[0-9a-f]{4}):(?P<device>[0-9a-f]{4})\]')


def run(argv, timeout=10):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ''
    return done.stdout if done.returncode == 0 else ''


def parse_lspci(text):
    """`lspci -nnk` -> [{'slot', 'class', 'name', 'vendor_id', 'device_id', 'driver'}] for display devices only."""
    gpus, current = [], None
    for line in text.splitlines():
        if line and not line[0].isspace():
            current = None
            match = LSPCI_HEAD.match(line)
            if match and match['classid'] in GPU_CLASSES:
                slot = match['slot'] if match['slot'].count(':') > 1 else '0000:' + match['slot']
                current = {'slot': slot.lower(), 'class': match['classid'], 'name': match['name'].strip(),
                           'vendor_id': match['vendor'], 'device_id': match['device'], 'driver': ''}
                gpus.append(current)
        elif current is not None:
            stripped = line.strip()
            if stripped.startswith('Kernel driver in use:'):
                current['driver'] = stripped.split(':', 1)[1].strip()
    return gpus


def read(path, default=''):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def card_slots(drm_root):
    """{'card0': '0000:00:02.0'} and {'card0': ['eDP-1']} (connected outputs) from /sys/class/drm."""
    slots, outputs = {}, {}
    drm = Path(drm_root)
    if not drm.is_dir():
        return slots, outputs
    for card in sorted(drm.iterdir()):
        if re.fullmatch(r'card\d+', card.name):
            try:
                slots[card.name] = (card / 'device').resolve().name
            except OSError:
                continue
    for entry in sorted(drm.iterdir()):
        match = re.fullmatch(r'(card\d+)-(.+)', entry.name)
        if match and read(entry / 'status') == 'connected':
            outputs.setdefault(match.group(1), []).append(match.group(2))
    return slots, outputs


def slot_of_device_path(path, slots):
    """/dev/dri/card1 or /dev/dri/by-path/pci-0000:01:00.0-card -> PCI slot, or ''."""
    name = os.path.basename(path.rstrip('/'))
    match = re.match(r'pci-([0-9a-fA-F:.]+)-', name)
    if match:
        return match.group(1).lower()
    return slots.get(name, '')


def classify(gpus):
    """kind: integrated | discrete | unknown. NVIDIA is discrete, Intel integrated, AMD by the other GPU (or by VRAM size)."""
    for gpu in gpus:
        others = [g for g in gpus if g is not gpu]
        if gpu['vendor'] == 'nvidia':
            gpu['kind'] = 'discrete'
        elif gpu['vendor'] == 'intel':
            gpu['kind'] = 'integrated'
        elif gpu['vendor'] == 'amd':
            if not others:
                gpu['kind'] = 'unknown'
            elif any(o['vendor'] == 'nvidia' for o in others):
                gpu['kind'] = 'integrated'
            elif any(o['vendor'] == 'intel' for o in others):
                gpu['kind'] = 'discrete'
            else:
                amd = [g for g in gpus if g['vendor'] == 'amd']
                vram = {g['slot']: g.get('vram', 0) for g in amd}
                if len(set(vram.values())) > 1:
                    gpu['kind'] = 'discrete' if vram[gpu['slot']] == max(vram.values()) else 'integrated'
                else:
                    gpu['kind'] = 'unknown'
        else:
            gpu['kind'] = 'unknown'


def offload_advice(dgpu, tools):
    """The command to start an app on the discrete GPU and the package that provides it."""
    if dgpu is None:
        return {'command': '', 'package': '', 'installable': False, 'alternative': ''}
    if dgpu['vendor'] == 'nvidia' and dgpu['driver'] != 'nouveau':
        # NVIDIA driver: PRIME render offload through environment variables; nvidia-prime ships `prime-run` that sets them.
        return {'command': 'prime-run <app>' if tools['prime_run'] else NVIDIA_ENV + ' <app>',
                'package': 'nvidia-prime', 'installable': not tools['prime_run'],
                'alternative': NVIDIA_ENV + ' <app>'}
    # Mesa drivers (AMD, Intel Arc, nouveau): DRI_PRIME picks the other GPU; no extra package.
    return {'command': 'DRI_PRIME=1 <app>', 'package': '', 'installable': False, 'alternative': ''}


def detect(lspci_text=None, sysfs='/sys/bus/pci/devices', drm='/sys/class/drm', env=None, which=shutil.which, unit_dirs=('/usr/lib/systemd/system', '/etc/systemd/system')):
    env = os.environ if env is None else env
    lspci_text = run(['lspci', '-nnk']) if lspci_text is None else lspci_text
    gpus = parse_lspci(lspci_text)
    slots, outputs = card_slots(drm)
    slot_cards = {slot: card for card, slot in slots.items()}
    for gpu in gpus:
        base = Path(sysfs) / gpu['slot']
        gpu['vendor'] = VENDORS.get(gpu['vendor_id'], 'other')
        gpu['boot_vga'] = read(base / 'boot_vga') == '1'
        gpu['runtime_status'] = read(base / 'power/runtime_status')
        gpu['runtime_control'] = read(base / 'power/control')
        try:
            gpu['vram'] = int(read(base / 'mem_info_vram_total', '0'))
        except ValueError:
            gpu['vram'] = 0
        gpu['outputs'] = outputs.get(slot_cards.get(gpu['slot'], ''), [])
    classify(gpus)
    integrated = [g for g in gpus if g['kind'] == 'integrated']
    discrete = [g for g in gpus if g['kind'] == 'discrete']
    hybrid = len(gpus) >= 2 and bool(integrated) and bool(discrete)
    # which GPU draws the desktop: AQ_DRM_DEVICES (first entry) wins, else the GPU the firmware booted on
    desktop, source = None, 'unknown'
    # a by-path name contains colons itself, so split only on the colon that starts the next /dev path
    configured = [p for p in re.split(r':(?=/)', env.get('AQ_DRM_DEVICES', '')) if p]
    if configured:
        slot = slot_of_device_path(configured[0], slots)
        match = [g for g in gpus if g['slot'] == slot]
        if match:
            desktop, source = match[0], 'AQ_DRM_DEVICES'
    if desktop is None:
        boot = [g for g in gpus if g['boot_vga']]
        if len(boot) == 1:
            desktop, source = boot[0], 'boot_vga'
    dgpu = discrete[0] if discrete else None
    tools = {'prime_run': bool(which('prime-run')), 'supergfxctl': bool(which('supergfxctl')),
             'switcheroo': bool(which('switcherooctl')) or any((Path(d) / 'switcheroo-control.service').exists() for d in unit_dirs)}
    sleeps = None
    if dgpu is not None and dgpu['runtime_status'] in ('suspended', 'active', 'suspending', 'resuming'):
        sleeps = dgpu['runtime_status'] == 'suspended'
    return {
        'gpus': [{k: g[k] for k in ('slot', 'vendor', 'name', 'kind', 'driver', 'boot_vga', 'runtime_status', 'runtime_control', 'outputs')} for g in gpus],
        'hybrid': hybrid,
        'desktopGpu': desktop['slot'] if desktop else '',
        'desktopSource': source,
        'desktopOnDiscrete': bool(desktop and desktop['kind'] == 'discrete'),
        'dgpuSleeps': sleeps,
        'dgpuSlot': dgpu['slot'] if dgpu else '',
        'tools': tools,
        'offload': offload_advice(dgpu, tools) if hybrid else offload_advice(None, tools),
    }


if __name__ == '__main__':
    if len(sys.argv) != 1:
        print('Usage: hybrid_gpu.py', file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(detect()))
