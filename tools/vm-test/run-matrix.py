#!/usr/bin/env python3
"""Installation acceptance matrix: expand tests/cases/install.json, run every case in its own QEMU VM, write evidence.

    tools/vm-test/run-matrix.py --iso out/windoesnot.iso --jobs 2          # everything that can run
    tools/vm-test/run-matrix.py --iso out/windoesnot.iso --smoke           # the smoke subset
    tools/vm-test/run-matrix.py --list                                     # cases, no ISO needed
    tools/vm-test/run-matrix.py --dry-run --case uefi-grub-btrfs-en        # plan + QEMU argv, starts nothing
    tools/vm-test/run-matrix.py clean-disks --run-id 20261230-101500       # delete the disks of one earlier run

Needs /dev/kvm (refuses without it unless --allow-emulation). Evidence per run: test-results/<run-id>/<case>/
{serial.log, serial-install.log, screens/, evidence.json}, plus summary.json and junit.xml in test-results/<run-id>/.
Everything that decides what is started (case expansion, validation, QEMU command lines, driver choice, judging the
guest's facts, the report writers) is a pure function; the offline test is tests/test-vm-matrix.py. The schema of the
case file is documented in tools/vm-test/README.md.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import dataclasses
import fnmatch
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
CASES_FILE = ROOT / 'tests/cases/install.json'
RESULTS = ROOT / 'test-results'
MARKER = '.run-matrix-owner'
PASSPHRASE = 'Test12345'  # same throw-away secret the installer drivers type (ocr-install.py PASSWORD)

AXES = {
    'firmware': ('bios', 'uefi', 'uefi-secureboot'),
    'bootloader': ('grub', 'limine', 'refind', 'systemd-boot'),
    'filesystem': ('btrfs', 'ext4'),
    'encryption': ('none', 'luks2'),
    'mode': ('erase', 'alongside', 'separate-esp', 'manual', 'shared-esp'),
    'language': ('de', 'en'),
    'network': ('offline', 'online', 'wifi'),
}
WINDOWS_MODES = ('alongside', 'separate-esp', 'shared-esp')
OUTCOMES = ('installed', 'installer-refuses')
PRIORITIES = ('smoke', 'full')
SCALARS = {'disk_gb': int, 'memory_mb': int, 'cpus': int, 'timeout_min': int, 'tpm': bool, 'manual': bool,
           'report_only': bool}
CASE_KEYS = {'id', 'title', 'priority', 'outcome', 'expect', 'expect_when', 'expect_remove', *AXES, *SCALARS}
# Check names and the case properties they need (None = always valid).
CHECKS = {
    'sddm_login': None,
    'root_fs': None,
    'subvolumes': {'filesystem': ('btrfs',)},
    'snapshot_present': {'filesystem': ('btrfs',)},
    'bootloader_entry': None,
    'recovery_entry': {'firmware': ('uefi', 'uefi-secureboot')},
    'luks_active': {'encryption': ('luks2',)},
    'windows_boot_entry': {'mode': WINDOWS_MODES},
    'windows_partition_intact': {'mode': WINDOWS_MODES},
    'journal_clean': None,
    'network_up': {'network': ('online', 'wifi')},
    'secureboot_state': {'firmware': ('uefi-secureboot',)},
}
RECOVERY_TITLES = {'en': 'WinDoesNot Recovery', 'de': 'WinDoesNot Wiederherstellung'}  # iso/recovery_entries.py TITLES
# Driver exit codes (tools/vm-test/ocr-install.py)
DRIVER_UNSUPPORTED, DRIVER_REFUSED = 4, 5


class MatrixError(Exception):
    """Bad case file, bad arguments or unusable host. Message is for the person running the matrix."""


class InfraError(Exception):
    """The test machinery failed (QEMU died, qemu-img failed), not the product. Only these are retried."""


# ---------------------------------------------------------------- case file: expansion and validation

def _matches(when: dict, case: dict) -> bool:
    for key, wanted in when.items():
        wanted = wanted if isinstance(wanted, list) else [wanted]
        if case.get(key) not in wanted:
            return False
    return True


def _finish(case: dict, defaults: dict) -> dict:
    """Merge defaults, resolve expect_when, drop expect_remove. The result has a plain `expect` list of dicts."""
    merged = {**copy.deepcopy({k: v for k, v in defaults.items() if k not in ('expect', 'expect_when')}), **case}
    expect = copy.deepcopy(case['expect']) if 'expect' in case else copy.deepcopy(defaults.get('expect', []))
    when = case['expect_when'] if 'expect_when' in case else defaults.get('expect_when', [])
    for rule in when:
        if _matches(rule['when'], merged):
            expect += copy.deepcopy(rule['checks'])
    expect = [{'check': item} if isinstance(item, str) else dict(item) for item in expect]
    removed = set(case.get('expect_remove', []))
    merged['expect'] = [item for item in expect if item.get('check') not in removed]
    merged.pop('expect_when', None)
    merged.pop('expect_remove', None)
    return merged


def expand(data: dict) -> list[dict]:
    """Case file (parsed JSON) -> list of fully resolved cases, explicit cases first, then matrix blocks in order."""
    defaults = data.get('defaults', {})
    cases = [_finish(case, defaults) for case in data.get('cases', [])]
    for block in data.get('matrix', []):
        names = list(block['axes'])
        for values in itertools.product(*(block['axes'][name] for name in names)):
            point = dict(zip(names, values))
            if any(all(point.get(k) == v for k, v in skip.items() if k != 'reason') for skip in block.get('skip', [])):
                continue
            case = {**block.get('base', {}), **point}
            case['id'] = block['id'].format(**point)
            case['title'] = block.get('title', case['id']).format(**point)
            for rule in block.get('priority_for', []):
                if all(point.get(k) == v for k, v in rule['match'].items()):
                    case['priority'] = rule['priority']
            cases.append(_finish(case, defaults))
    return cases


def validate_case(case: dict) -> list[str]:
    """Reasons a case cannot work; an empty list means it is valid."""
    name, problems = case.get('id', '<no id>'), []

    def bad(text):
        problems.append(f'{name}: {text}')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', str(case.get('id', ''))):
        bad('id must be lowercase letters, digits and hyphens')
    for key in case:
        if key not in CASE_KEYS and key != 'expect':
            bad(f'unknown key "{key}"')
    for axis, allowed in AXES.items():
        if case.get(axis) not in allowed:
            bad(f'{axis} "{case.get(axis)}" is not one of {", ".join(allowed)}')
    for key, kind in SCALARS.items():
        if not isinstance(case.get(key), kind) or (kind is int and isinstance(case.get(key), bool)):
            bad(f'{key} must be {kind.__name__}')
    if case.get('priority') not in PRIORITIES:
        bad(f'priority must be one of {", ".join(PRIORITIES)}')
    if case.get('outcome') not in OUTCOMES:
        bad(f'outcome must be one of {", ".join(OUTCOMES)}')
    if problems:
        return problems
    if case['firmware'] == 'bios' and case['bootloader'] != 'grub':
        bad(f'{case["bootloader"]} needs UEFI; BIOS only allows grub')
    if case['mode'] in WINDOWS_MODES and case['firmware'] == 'bios':
        bad(f'mode {case["mode"]} uses a Windows fixture that boots by UEFI; use firmware uefi')
    if case['encryption'] == 'luks2' and case['mode'] in ('manual', 'shared-esp'):
        bad(f'luks2 with mode {case["mode"]} is not automatable (the manual partition dialog has its own encrypt box)')
    if case['network'] == 'wifi' and not case['manual']:
        bad('network wifi needs mac80211_hwsim and an access point in the live session; mark the case manual')
    if case['disk_gb'] < 4:
        bad('disk_gb below 4 cannot even hold the partition table of a test')
    if case['memory_mb'] < 2048 or case['cpus'] < 1:
        bad('memory_mb must be at least 2048 and cpus at least 1')
    if case['outcome'] == 'installer-refuses' and case['expect']:
        bad('outcome installer-refuses has nothing to check after the installer: expect must be empty')
    for item in case['expect']:
        check = item.get('check')
        if check not in CHECKS:
            bad(f'unknown check "{check}" (known: {", ".join(sorted(CHECKS))})')
            continue
        for key, allowed in (CHECKS[check] or {}).items():
            if case[key] not in allowed:
                bad(f'check {check} only makes sense for {key} in {", ".join(allowed)}, not {case[key]}')
        if check == 'journal_clean' and not item.get('units'):
            bad('check journal_clean needs "units": [...]')
    return problems


def validate_cases(cases: list[dict]) -> None:
    problems, seen = [], set()
    for case in cases:
        if case.get('id') in seen:
            problems.append(f'{case.get("id")}: duplicate case id')
        seen.add(case.get('id'))
        problems += validate_case(case)
    if problems:
        raise MatrixError('Invalid case file:\n  ' + '\n  '.join(problems))


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise MatrixError(f'Cannot read case file {path}: {exc}')
    if data.get('schema_version') != 1:
        raise MatrixError(f'{path}: schema_version must be 1')
    cases = expand(data)
    validate_cases(cases)
    return cases


def select(cases: list[dict], patterns: list[str] | None, smoke: bool) -> list[dict]:
    chosen = [c for c in cases if not smoke or c['priority'] == 'smoke']
    if patterns:
        chosen = [c for c in chosen if any(fnmatch.fnmatchcase(c['id'], p) for p in patterns)]
        unknown = [p for p in patterns if not any(fnmatch.fnmatchcase(c['id'], p) for c in cases)]
        if unknown:
            raise MatrixError('No case matches: ' + ', '.join(unknown))
    return chosen


# ---------------------------------------------------------------- planning: disks, firmware, QEMU, driver

FIRMWARE_DIRS = ('/usr/share/edk2/x64', '/usr/share/edk2/ovmf', '/usr/share/OVMF', '/usr/share/edk2-ovmf/x64',
                 '/usr/share/ovmf', '/usr/share/qemu')
FIRMWARE_PAIRS = {
    False: [('OVMF_CODE.4m.fd', ('OVMF_VARS.4m.fd',)), ('OVMF_CODE_4M.fd', ('OVMF_VARS_4M.fd',)),
            ('OVMF_CODE.fd', ('OVMF_VARS.fd',))],
    True: [('OVMF_CODE.secboot.4m.fd', ('OVMF_VARS.ms.4m.fd', 'OVMF_VARS.secboot.4m.fd', 'OVMF_VARS.4m.fd')),
           ('OVMF_CODE_4M.secboot.fd', ('OVMF_VARS_4M.ms.fd', 'OVMF_VARS_4M.fd')),
           ('OVMF_CODE.secboot.fd', ('OVMF_VARS.secboot.fd', 'OVMF_VARS.fd'))],
}


@dataclasses.dataclass(frozen=True)
class Firmware:
    code: str
    vars_template: str
    secure: bool


def find_firmware(secure: bool, exists=os.path.isfile, dirs=FIRMWARE_DIRS) -> Firmware | None:
    """First OVMF code/vars pair of the same flavour (4m with 4m); secure=True needs the secboot code file."""
    for directory in dirs:
        for code, variables in FIRMWARE_PAIRS[secure]:
            if exists(f'{directory}/{code}'):
                for name in variables:
                    if exists(f'{directory}/{name}'):
                        return Firmware(f'{directory}/{code}', f'{directory}/{name}', secure)
    return None


@dataclasses.dataclass(frozen=True)
class Paths:
    """Where one case keeps things. run_dir = test-results/<run>/<case>; vm_dir = vm/<vmname> (vmctl looks there)."""
    run_dir: str
    vm_dir: str
    vm_name: str

    def disk(self, index: int) -> str: return f'{self.run_dir}/disks/disk{index}.qcow2'
    @property
    def vars_file(self) -> str: return f'{self.run_dir}/disks/OVMF_VARS.fd'
    def serial(self, phase: str) -> str: return f'{self.run_dir}/' + ('serial.log' if phase == 'boot' else f'serial-{phase}.log')
    @property
    def screens(self) -> str: return f'{self.run_dir}/screens'
    @property
    def qmp(self) -> str: return f'{self.vm_dir}/qmp.sock'
    @property
    def agent(self) -> str: return f'{self.vm_dir}/guest-agent.sock'
    @property
    def pidfile(self) -> str: return f'{self.vm_dir}/qemu.pid'
    @property
    def tpm_dir(self) -> str: return f'{self.vm_dir}/tpm'
    @property
    def tpm_sock(self) -> str: return f'{self.vm_dir}/tpm/swtpm.sock'


def vm_name_for(run_id: str, case_id: str) -> str:
    """Short and vmctl-safe (letters, digits, hyphen): the unix socket path must stay under 108 bytes."""
    return 'mx-' + hashlib.sha1(f'{run_id}/{case_id}'.encode()).hexdigest()[:8]


def make_paths(root: Path, results: Path, run_id: str, case_id: str) -> Paths:
    name = vm_name_for(run_id, case_id)
    return Paths(str(results / run_id / case_id), str(root / 'vm' / name), name)


def plan_disks(case: dict, paths: Paths, golden: str | None) -> list[dict]:
    """Disks in guest order; `target` is the one the installer writes to and the one booted afterwards.

    Windows modes: alongside shrinks the Windows disk itself (one disk); separate-esp and shared-esp add a blank
    target disk first (the installer is expected to offer it first) and the Windows overlay second.
    """
    def blank(index): return {'index': index, 'kind': 'blank', 'path': paths.disk(index), 'size_gb': case['disk_gb']}

    def overlay(index): return {'index': index, 'kind': 'overlay', 'path': paths.disk(index), 'backing': golden}
    if case['mode'] == 'alongside':
        return [{**overlay(0), 'target': True}]
    if case['mode'] in ('separate-esp', 'shared-esp'):
        return [{**blank(0), 'target': True}, {**overlay(1), 'target': False}]
    return [{**blank(0), 'target': True}]


def qemu_img_argv(disk: dict) -> list[str]:
    if disk['kind'] == 'overlay':
        return ['qemu-img', 'create', '-f', 'qcow2', '-b', disk['backing'], '-F', 'qcow2', disk['path']]
    return ['qemu-img', 'create', '-f', 'qcow2', disk['path'], f'{disk["size_gb"]}G']


def swtpm_argv(paths: Paths) -> list[str]:
    return ['swtpm', 'socket', '--tpm2', '--tpmstate', f'dir={paths.tpm_dir}', '--ctrl', f'type=unixio,path={paths.tpm_sock}',
            '--flags', 'not-need-init']


def qemu_argv(case: dict, paths: Paths, disks: list[dict], firmware: Firmware | None, phase: str, iso: str | None,
              kvm: bool) -> list[str]:
    """The QEMU command line of one phase ('install' boots the ISO, 'boot' the installed disk). Pure: no I/O."""
    uefi = case['firmware'] != 'bios'
    secure = case['firmware'] == 'uefi-secureboot'
    if uefi and firmware is None:
        raise MatrixError(f'{case["id"]}: no OVMF firmware given for {case["firmware"]}')
    # kvm-asyncpf flags: same reason as build-and-run.sh (guest hung waiting for a page the swapping host had returned).
    accel = (['-accel', 'kvm', '-cpu', 'host,kvm-asyncpf=off,kvm-asyncpf-int=off'] if kvm
             else ['-accel', 'tcg,thread=multi', '-cpu', 'max'])
    argv = ['qemu-system-x86_64', '-name', f'wdn-matrix-{case["id"]}', '-machine', 'q35,smm=on' if secure else 'q35',
            *accel, '-m', str(case['memory_mb']), '-smp', str(case['cpus'])]
    if uefi:
        argv += ['-drive', f'if=pflash,format=raw,readonly=on,file={firmware.code}',
                 '-drive', f'if=pflash,format=raw,file={paths.vars_file}']
        if secure:
            argv += ['-global', 'driver=cfi.pflash01,property=secure,value=on']
    for disk in disks:
        argv += ['-drive', f'file={disk["path"]},if=none,id=disk{disk["index"]},format=qcow2',
                 '-device', f'virtio-blk-pci,drive=disk{disk["index"]},bootindex={1 if phase == "install" else (0 if disk["target"] else 1 + disk["index"])}']
    if phase == 'install':
        if not iso:
            raise MatrixError(f'{case["id"]}: install phase needs an ISO')
        argv += ['-device', 'ahci,id=ahci', '-drive', f'file={iso},if=none,id=cd0,media=cdrom,readonly=on,format=raw',
                 '-device', 'ide-cd,drive=cd0,bus=ahci.0,bootindex=0']
    argv += ['-device', 'virtio-vga', '-display', 'none', '-device', 'qemu-xhci', '-device', 'usb-tablet',
             '-device', 'virtio-rng-pci',
             '-device', 'virtio-serial-pci', '-chardev', f'socket,path={paths.agent},server=on,wait=off,id=guest0',
             '-device', 'virtserialport,chardev=guest0,name=org.qemu.guest_agent.0',
             '-serial', f'file:{paths.serial(phase)}',
             '-qmp', f'unix:{paths.qmp},server=on,wait=off', '-pidfile', paths.pidfile, '-monitor', 'none']
    if case['tpm']:
        argv += ['-chardev', f'socket,id=chrtpm,path={paths.tpm_sock}', '-tpmdev', 'emulator,id=tpm0,chardev=chrtpm',
                 '-device', 'tpm-tis,tpmdev=tpm0']
    if case['network'] == 'offline':
        argv += ['-nic', 'none']
    else:
        argv += ['-netdev', 'user,id=net0', '-device', 'virtio-net-pci,netdev=net0']
    return argv


def driver_plan(case: dict, vm_name: str, venv_python: str | None = None) -> dict:
    """How the existing installer drivers are called for a case: {'argv', 'env', 'unsupported'}.

    ocr-install.py (reads the screen, language independent, takes the axes as options) is the driver. The old
    coordinate scripts drive-install-{en,de}.sh stay available as WDN_DRIVER=legacy for the one combination they
    can express (erase disk, Btrfs, no encryption); they are the proven path for GRUB/EN, rEFInd/EN, Limine/EN and
    systemd-boot/DE on a 1280x800 screen.
    """
    env = {'WDN_CASE_VM': vm_name, 'WDN_CASE_LANGUAGE': case['language'], 'WDN_CASE_BOOTLOADER': case['bootloader'],
           'WDN_CASE_MODE': case['mode'], 'WDN_CASE_FILESYSTEM': case['filesystem'],
           'WDN_CASE_ENCRYPTION': case['encryption']}
    plan = {'argv': [], 'env': env, 'unsupported': None}
    if case['mode'] in ('manual', 'shared-esp'):
        plan['unsupported'] = f'mode {case["mode"]}: manual partitioning is not driven by any installer driver yet'
        return plan
    if os.environ.get('WDN_DRIVER') == 'legacy':
        legacy = {('en', 'grub'): ['drive-install-en.sh', vm_name, 'grub'], ('en', 'refind'): ['drive-install-en.sh', vm_name, 'refind'],
                  ('en', 'limine'): ['drive-install-en.sh', vm_name, 'limine-uefi'],
                  ('de', 'systemd-boot'): ['drive-install-de.sh', vm_name, '536']}.get((case['language'], case['bootloader']))
        if not legacy or case['mode'] != 'erase' or case['filesystem'] != 'btrfs' or case['encryption'] != 'none':
            plan['unsupported'] = 'legacy coordinate driver cannot express this case; unset WDN_DRIVER to use ocr-install.py'
        else:
            plan['argv'] = ['bash', str(ROOT / 'tools/vm-test' / legacy[0]), *legacy[1:]]
        return plan
    labels = {'grub': 'GRUB', 'limine': 'Limine', 'refind': 'rEFInd', 'systemd-boot': 'systemd-boot'}
    argv = [venv_python or str(ROOT / 'build/host-tools/ocr-venv/bin/python'), str(ROOT / 'tools/vm-test/ocr-install.py'),
            vm_name, '--lang', case['language'], '--loader', labels[case['bootloader']],
            '--mode', 'alongside' if case['mode'] == 'alongside' else 'erase', '--filesystem', case['filesystem'],
            '--timeout', str(case['timeout_min'] * 60 // 2)]
    if case['encryption'] == 'luks2':
        argv.append('--encrypt')
    if case['outcome'] == 'installer-refuses':
        argv.append('--expect-refusal')
    plan['argv'] = argv
    return plan


def case_plan(case: dict, paths: Paths, firmware: Firmware | None, iso: str | None, kvm: bool, golden: str | None,
              screenshot_interval: int = 30) -> dict:
    disks = plan_disks(case, paths, golden)
    return {
        'id': case['id'], 'priority': case['priority'], 'disks': disks,
        'qemu_img': [qemu_img_argv(d) for d in disks],
        'swtpm': swtpm_argv(paths) if case['tpm'] else None,
        'install': qemu_argv(case, paths, disks, firmware, 'install', iso, kvm),
        'boot': qemu_argv(case, paths, disks, firmware, 'boot', None, kvm) if case['outcome'] == 'installed' else None,
        'driver': driver_plan(case, paths.vm_name), 'screenshot_interval': screenshot_interval,
        'needs_windows_golden': case['mode'] in WINDOWS_MODES,
    }


def require_kvm(kvm_ok: bool, allow_emulation: bool) -> tuple[bool, str | None]:
    """(use_kvm, warning). Without /dev/kvm the matrix refuses to start unless emulation is explicitly allowed."""
    if kvm_ok:
        return True, None
    if allow_emulation:
        return False, ('WARNING: /dev/kvm is not usable. Running with software emulation (TCG): results are UNRELIABLE '
                       '(timeouts, installer races) and everything is very slow. Do not treat a failure as a product bug.')
    raise MatrixError('/dev/kvm is not usable here. The matrix needs KVM; run it on a KVM host. '
                      '(--allow-emulation forces slow software emulation, results are unreliable.)')


# ---------------------------------------------------------------- judging the guest's facts

def _entries_of(case: dict, probe: dict) -> list[str]:
    return list(probe.get('boot_entries', {}).get(case['bootloader'], []))


def _check_one(case: dict, probe: dict, item: dict) -> tuple[bool, str]:
    name = item['check']
    entries = _entries_of(case, probe)
    if name == 'sddm_login':
        return bool(probe.get('sddm_active') and probe.get('graphical_target')), \
            f'sddm active={probe.get("sddm_active")}, graphical.target active={probe.get("graphical_target")}'
    if name == 'root_fs':
        want = item.get('fstype', case['filesystem'])
        return probe.get('root_fstype') == want, f'root is {probe.get("root_fstype")!r}, expected {want!r}'
    if name == 'subvolumes':
        have = {s.split('/')[0] for s in probe.get('subvolumes', [])}
        missing = [n for n in item.get('names', ['@', '@home']) if n not in have]
        return not missing, 'missing subvolumes: ' + ', '.join(missing) if missing else 'all present'
    if name == 'snapshot_present':
        count, need = len(probe.get('snapshots', [])), item.get('min', 1)
        return count >= need, f'{count} snapshot(s), need {need}'
    if name == 'bootloader_entry':
        needle = item.get('contains')
        hits = [e for e in entries if not needle or needle.lower() in e.lower()]
        return bool(hits), f'{case["bootloader"]} entries: {entries!r}' + (f' (looking for "{needle}")' if needle else '')
    if name == 'recovery_entry':
        wanted = RECOVERY_TITLES[case['language']].lower()
        hits = [e for e in entries if wanted in e.lower() or 'recovery' in e.lower() or 'wiederherstellung' in e.lower()]
        return bool(hits), f'looking for "{RECOVERY_TITLES[case["language"]]}" in {case["bootloader"]} entries {entries!r}'
    if name == 'luks_active':
        return bool(probe.get('luks_devices')), f'crypt devices: {probe.get("luks_devices")!r}'
    if name == 'windows_boot_entry':
        pool = [probe.get('efibootmgr', '')] + [e for lst in probe.get('boot_entries', {}).values() for e in lst]
        hit = any('windows' in text.lower() for text in pool)
        return hit, 'Windows entry found (firmware list or bootloader menu)' if hit else 'no "Windows" entry in efibootmgr or the bootloader menus'
    if name == 'windows_partition_intact':
        return bool(probe.get('ntfs_partitions')), f'NTFS partitions: {probe.get("ntfs_partitions")!r}'
    if name == 'journal_clean':
        bad = {u: probe.get('journal_errors', {}).get(u, ['(no probe data)']) for u in item['units']
               if probe.get('journal_errors', {}).get(u, ['(no probe data)'])}
        return not bad, 'no errors in ' + ', '.join(item['units']) if not bad else 'errors: ' + json.dumps(bad)[:600]
    if name == 'network_up':
        return bool(probe.get('network_up')), f'network_up={probe.get("network_up")}'
    if name == 'secureboot_state':
        return bool(probe.get('secure_boot')), f'bootctl reports Secure Boot: {probe.get("secure_boot")!r}'
    return False, f'check {name} has no implementation'


def evaluate_checks(case: dict, probe: dict) -> list[dict]:
    return [{'name': item['check'], 'ok': ok, 'detail': detail}
            for item in case['expect'] for ok, detail in [_check_one(case, probe, item)]]


def journal_units(case: dict) -> list[str]:
    return sorted({u for item in case['expect'] if item['check'] == 'journal_clean' for u in item['units']})


def decide(case: dict, checks: list[dict]) -> tuple[str, str]:
    """(status, reason) from the checks. report_only cases never fail: they are `observed`."""
    failed = [c['name'] for c in checks if not c['ok']]
    if case['report_only']:
        return 'observed', ('report-only; failed: ' + ', '.join(failed)) if failed else 'report-only; all checks held'
    return ('failed', 'failed checks: ' + ', '.join(failed)) if failed else ('passed', '')


# ---------------------------------------------------------------- reports

def summarize(results: list[dict], run_id: str, mode: str) -> dict:
    counts: dict[str, int] = {}
    for result in results:
        counts[result['status']] = counts.get(result['status'], 0) + 1
    return {'run_id': run_id, 'execution': mode, 'total': len(results), 'counts': counts,
            'ok': not counts.get('failed') and not counts.get('error'), 'cases': results}


def write_summary(path: Path, summary: dict) -> None:
    Path(path).write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def junit_xml(summary: dict) -> str:
    counts = summary['counts']
    suite = ET.Element('testsuite', name='windoesnot-install-matrix', tests=str(summary['total']),
                       failures=str(counts.get('failed', 0)), errors=str(counts.get('error', 0)),
                       skipped=str(counts.get('skipped', 0) + counts.get('manual', 0)),
                       time=f'{sum(r.get("seconds", 0) for r in summary["cases"]):.1f}')
    for result in summary['cases']:
        case = ET.SubElement(suite, 'testcase', classname='install', name=result['id'], time=f'{result.get("seconds", 0):.1f}')
        status, reason = result['status'], result.get('reason', '')
        if status == 'failed':
            ET.SubElement(case, 'failure', message=reason).text = json.dumps(result.get('checks', []), indent=1)
        elif status == 'error':
            ET.SubElement(case, 'error', message=reason)
        elif status in ('skipped', 'manual'):
            ET.SubElement(case, 'skipped', message=(status + ': ' + reason).strip(': '))
        elif status == 'observed':
            ET.SubElement(case, 'system-out').text = reason
    ET.indent(suite)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(suite, encoding='unicode') + '\n'


def write_junit(path: Path, summary: dict) -> None:
    Path(path).write_text(junit_xml(summary), encoding='utf-8')


# ---------------------------------------------------------------- run directory safety

def new_run_dir(results: Path, run_id: str) -> Path:
    if not re.fullmatch(r'[A-Za-z0-9._-]+', run_id) or run_id in ('.', '..'):
        raise MatrixError(f'Invalid run id "{run_id}"')
    run_dir = Path(results) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    marker = run_dir / MARKER
    if not marker.exists():
        marker.write_text(json.dumps({'run_id': run_id, 'created_by': 'run-matrix.py'}) + '\n')
    return run_dir


def clean_disks(results: Path, run_id: str) -> list[str]:
    """Delete the disk files of one run. Only regular files in <results>/<run-id>/<case>/disks/, and only when the run
    directory carries this tool's marker for exactly that run id. Symlinks and anything outside are never touched."""
    if not re.fullmatch(r'[A-Za-z0-9._-]+', run_id) or run_id in ('.', '..'):
        raise MatrixError(f'Invalid run id "{run_id}"')
    run_dir = Path(results) / run_id
    try:
        owner = json.loads((run_dir / MARKER).read_text())
    except (OSError, ValueError):
        raise MatrixError(f'{run_dir} was not created by run-matrix.py (no {MARKER}); refusing to delete anything')
    if owner.get('run_id') != run_id:
        raise MatrixError(f'{run_dir}: marker belongs to another run; refusing to delete anything')
    base, removed = run_dir.resolve(), []
    for disks in sorted(run_dir.glob('*/disks')):
        if disks.is_symlink() or not disks.is_dir() or base not in disks.resolve().parents:
            continue
        for entry in sorted(disks.iterdir()):
            if entry.is_symlink() or not entry.is_file() or base not in entry.resolve().parents:
                continue
            entry.unlink()
            removed.append(str(entry))
        try:
            disks.rmdir()
        except OSError:
            pass
    return removed


# ---------------------------------------------------------------- QMP and guest access (host side, run only on a KVM host)

def qmp(sock_path: str, command: str, arguments: dict | None = None, timeout: float = 15):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(timeout)
        conn.connect(sock_path)
        stream = conn.makefile('rwb', buffering=0)
        json.loads(stream.readline())
        for payload in ({'execute': 'qmp_capabilities'}, {'execute': command, **({'arguments': arguments} if arguments else {})}):
            stream.write(json.dumps(payload).encode() + b'\n')
            while True:
                line = stream.readline()
                if not line:
                    raise OSError('QMP closed')
                reply = json.loads(line)
                if 'error' in reply:
                    raise OSError(str(reply['error']))
                if 'return' in reply:
                    break
        return reply['return']


def sendkey_names(text: str) -> list[str]:
    """QEMU sendkey names for ASCII letters, digits, space and hyphen (what vmctl type supports) plus Enter."""
    keys = []
    for ch in text:
        if ch == ' ':
            keys.append('spc')
        elif ch == '-':
            keys.append('minus')
        elif ch.isascii() and ch.isalnum():
            keys.append(('shift-' if ch.isupper() else '') + ch.lower())
        else:
            raise MatrixError('sendkey supports ASCII letters, digits, space and hyphen only')
    return keys + ['ret']


def vmctl(vm_name: str, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / 'tools/vmctl.py'), '--vm-name', vm_name, *args],
                          capture_output=True, text=True, timeout=timeout)


class Machine:
    """One QEMU process (plus swtpm) with a screenshot thread. Context manager; always cleaned up."""

    def __init__(self, argv, paths: Paths, phase: str, swtpm: list[str] | None, interval: int):
        self.argv, self.paths, self.phase, self.swtpm, self.interval = argv, paths, phase, swtpm, interval
        self.procs: list[subprocess.Popen] = []
        self.stop_shots = threading.Event()
        self.thread = None

    def __enter__(self):
        Path(self.paths.vm_dir).mkdir(parents=True, exist_ok=True)
        Path(self.paths.screens).mkdir(parents=True, exist_ok=True)
        if self.swtpm:
            Path(self.paths.tpm_dir).mkdir(parents=True, exist_ok=True)
            self.procs.append(subprocess.Popen(self.swtpm, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            self._wait_socket(self.paths.tpm_sock, self.procs[-1])
        log = open(Path(self.paths.run_dir) / f'qemu-{self.phase}.log', 'wb')
        self.procs.append(subprocess.Popen(self.argv, stdout=log, stderr=subprocess.STDOUT))
        self._wait_socket(self.paths.qmp, self.procs[-1])
        self.thread = threading.Thread(target=self._shots, daemon=True)
        self.thread.start()
        return self

    def _wait_socket(self, path, proc, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            if os.path.exists(path):
                return
            if proc.poll() is not None:
                raise InfraError(f'{proc.args[0]} exited with {proc.returncode} before creating {path}')
            time.sleep(0.3)
        raise InfraError(f'{path} did not appear within {seconds}s')

    def alive(self) -> bool:
        return self.procs[-1].poll() is None

    def _shots(self):
        n = 0
        while not self.stop_shots.wait(self.interval):
            n += 1
            try:
                qmp(self.paths.qmp, 'screendump', {'filename': f'{self.paths.screens}/{self.phase}-{n:03d}.png', 'format': 'png'})
            except (OSError, ValueError):
                pass

    def screenshot(self, label: str):
        try:
            qmp(self.paths.qmp, 'screendump', {'filename': f'{self.paths.screens}/{self.phase}-{label}.png', 'format': 'png'})
        except (OSError, ValueError):
            pass

    def __exit__(self, *exc):
        self.stop_shots.set()
        if self.alive():
            try:
                qmp(self.paths.qmp, 'quit', timeout=5)
            except (OSError, ValueError):
                pass
        for proc in reversed(self.procs):
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    pass
        return False


def wait_agent(vm_name: str, seconds: int, machine: Machine) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if not machine.alive():
            return False
        try:
            if vmctl(vm_name, 'exec', '/usr/bin/true', timeout=40).returncode == 0:
                return True
        except subprocess.TimeoutExpired:
            pass
        time.sleep(5)
    return False


def collect_probe(vm_name: str, units: list[str], seconds: int, machine: Machine) -> dict:
    vmctl(vm_name, 'push', str(ROOT / 'tools/vm-test/matrix-probe.py'), '/tmp/matrix-probe.py')
    end = time.time() + seconds
    while time.time() < end:  # sddm may start after the agent; wait for the graphical target first
        if vmctl(vm_name, 'exec', '/usr/bin/systemctl', 'is-active', '--quiet', 'graphical.target').returncode == 0:
            break
        time.sleep(5)
    cmd = 'nohup python3 /tmp/matrix-probe.py ' + ' '.join(shlex.quote(u) for u in units) + \
          ' > /tmp/probe.tmp 2>/tmp/probe.err && mv /tmp/probe.tmp /tmp/probe.json &'
    vmctl(vm_name, 'exec', '/usr/bin/bash', '-c', cmd)
    while time.time() < end:
        if vmctl(vm_name, 'exec', '/usr/bin/test', '-f', '/tmp/probe.json').returncode == 0:
            vmctl(vm_name, 'pull', '/tmp/probe.json', 'probe.json')
            return json.loads((ROOT / 'vm' / vm_name / 'probe.json').read_text())
        time.sleep(3)
    raise TimeoutError('guest probe produced no result')


def run_case_once(case: dict, plan: dict, paths: Paths, firmware: Firmware | None, scale: float, keep_disks: bool) -> dict:
    run_dir, started, result = Path(paths.run_dir), time.time(), {'id': case['id'], 'checks': []}
    (run_dir / 'disks').mkdir(parents=True, exist_ok=True)
    try:
        for argv in plan['qemu_img']:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
            if done.returncode:
                raise InfraError('qemu-img failed: ' + done.stderr.strip()[:300])
        if firmware:
            shutil.copyfile(firmware.vars_template, paths.vars_file)
        with Machine(plan['install'], paths, 'install', plan['swtpm'], plan['screenshot_interval']) as vm:
            driver = plan['driver']
            env = {**os.environ, **driver['env']}
            try:
                done = subprocess.run(driver['argv'], cwd=ROOT, env=env, capture_output=True, text=True,
                                      timeout=int(case['timeout_min'] * 60 * scale))
                code, output = done.returncode, done.stdout + done.stderr
            except subprocess.TimeoutExpired as exc:
                code, output = 3, f'driver timed out\n{exc.stdout or ""}'
            (run_dir / 'driver.log').write_text(output if isinstance(output, str) else output.decode(errors='replace'))
            result['driver_exit'] = code
            vm.screenshot('final')
            if not vm.alive() and code not in (0, DRIVER_REFUSED):
                raise InfraError('QEMU exited during the installation')
        if code == DRIVER_UNSUPPORTED:
            return {**result, 'status': 'skipped', 'reason': 'driver cannot express this case yet (see driver.log)'}
        if case['outcome'] == 'installer-refuses':
            ok = code == DRIVER_REFUSED
            return {**result, 'status': 'passed' if ok else 'failed', 'reason': '' if ok else f'installer did not refuse (driver exit {code})'}
        if code != 0:
            return {**result, 'status': 'failed', 'reason': f'installer driver exit {code} (see driver.log)'}
        with Machine(plan['boot'], paths, 'boot', plan['swtpm'], plan['screenshot_interval']) as vm:
            if case['encryption'] == 'luks2':
                time.sleep(int(45 * scale))  # the initramfs prompt; typed blind, the screenshots show whether it worked
                for key in sendkey_names(PASSPHRASE):
                    qmp(paths.qmp, 'human-monitor-command', {'command-line': f'sendkey {key} 10'})
                    time.sleep(0.05)
            if not wait_agent(paths.vm_name, int(600 * scale), vm):
                vm.screenshot('no-agent')
                return {**result, 'status': 'failed', 'reason': 'installed system did not come up (no guest agent within the timeout)'}
            try:
                probe = collect_probe(paths.vm_name, journal_units(case), int(300 * scale), vm)
            except (TimeoutError, ValueError, subprocess.TimeoutExpired) as exc:
                vm.screenshot('no-probe')
                return {**result, 'status': 'failed', 'reason': f'guest probe failed: {exc}'}
            vm.screenshot('final')
        checks = evaluate_checks(case, probe)
        status, reason = decide(case, checks)
        (run_dir / 'probe.json').write_text(json.dumps(probe, indent=2) + '\n')
        return {**result, 'status': status, 'reason': reason, 'checks': checks}
    finally:
        result['seconds'] = round(time.time() - started, 1)
        shutil.rmtree(paths.vm_dir, ignore_errors=True)
        if not keep_disks:
            clean_case_disks(run_dir)


def clean_case_disks(run_dir: Path) -> None:
    disks = run_dir / 'disks'
    if disks.is_dir() and not disks.is_symlink():
        for entry in disks.iterdir():
            if entry.is_file() and not entry.is_symlink():
                entry.unlink()
        try:
            disks.rmdir()
        except OSError:
            pass


def run_case(case: dict, ctx: dict) -> dict:
    """One case with the retry rule: a second attempt only after an InfraError, never after a product failure."""
    run_id, results = ctx['run_id'], ctx['results']
    paths = make_paths(ROOT, results, run_id, case['id'])
    started = time.time()
    if case['manual']:
        return {'id': case['id'], 'status': 'manual', 'reason': 'needs a human or special lab set-up; see tools/vm-test/README.md', 'seconds': 0}
    firmware = None
    if case['firmware'] != 'bios':
        firmware = find_firmware(case['firmware'] == 'uefi-secureboot', dirs=ctx['firmware_dirs'])
        if firmware is None:
            return {'id': case['id'], 'status': 'skipped', 'reason': f'no OVMF firmware for {case["firmware"]} on this host', 'seconds': 0}
    if case['mode'] in WINDOWS_MODES and not (ctx['golden'] and os.path.isfile(ctx['golden'])):
        return {'id': case['id'], 'status': 'skipped', 'reason': 'no Windows golden image (set WDN_WINDOWS_GOLDEN or --windows-golden)', 'seconds': 0}
    if case['tpm'] and not shutil.which('swtpm'):
        return {'id': case['id'], 'status': 'skipped', 'reason': 'swtpm is not installed', 'seconds': 0}
    if len(paths.agent) > 100:
        raise MatrixError(f'Socket path too long ({len(paths.agent)} bytes): {paths.agent}. Check out the repository in a shorter path.')
    plan = case_plan(case, paths, firmware, ctx['iso'], ctx['kvm'], ctx['golden'], ctx['screenshot_interval'])
    if plan['driver']['unsupported']:
        return {'id': case['id'], 'status': 'skipped', 'reason': plan['driver']['unsupported'], 'seconds': 0}
    attempts, last = 0, None
    for attempts in (1, 2):
        try:
            result = run_case_once(case, plan, paths, firmware, ctx['scale'], ctx['keep_disks'])
            break
        except InfraError as exc:
            last = str(exc)
            log(f'{case["id"]}: infrastructure failure on attempt {attempts}: {last}')
            result = {'id': case['id'], 'status': 'error', 'reason': f'infrastructure: {last}'}
    result['attempts'] = attempts
    result.setdefault('seconds', round(time.time() - started, 1))
    result.update({'title': case['title'], 'priority': case['priority']})
    (Path(paths.run_dir) / 'evidence.json').write_text(json.dumps({**result, 'case': case, 'plan': {
        'install': plan['install'], 'boot': plan['boot'], 'driver': plan['driver']['argv']}}, indent=2) + '\n')
    return result


_log_lock = threading.Lock()


def log(text: str) -> None:
    with _log_lock:
        print(text, flush=True)


# ---------------------------------------------------------------- command line

def format_plan(plan: dict, case: dict) -> str:
    lines = [f'== {case["id"]}  [{case["priority"]}{", manual" if case["manual"] else ""}]  {case["title"]}',
             f'   firmware={case["firmware"]} bootloader={case["bootloader"]} fs={case["filesystem"]} enc={case["encryption"]} '
             f'mode={case["mode"]} lang={case["language"]} net={case["network"]} disk={case["disk_gb"]}G tpm={case["tpm"]}']
    for argv in plan['qemu_img']:
        lines.append('   disk:    ' + shlex.join(argv))
    if plan['swtpm']:
        lines.append('   swtpm:   ' + shlex.join(plan['swtpm']))
    lines.append('   install: ' + shlex.join(plan['install']))
    if plan['boot']:
        lines.append('   boot:    ' + shlex.join(plan['boot']))
    driver = plan['driver']
    lines.append('   driver:  ' + (f'SKIPPED ({driver["unsupported"]})' if driver['unsupported'] else shlex.join(driver['argv'])))
    lines.append('   checks:  ' + ', '.join(item['check'] for item in case['expect']) if case['expect'] else '   checks:  (outcome only)')
    return '\n'.join(lines)


def dry_run(cases: list[dict], args, kvm_ok: bool) -> str:
    out = [f'Dry run, nothing is started. {len(cases)} case(s). KVM available here: {"yes" if kvm_ok else "no (a real run would refuse without --allow-emulation)"}']
    for case in cases:
        paths = make_paths(ROOT, Path(args.results_dir), args.run_id, case['id'])
        firmware = find_firmware(case['firmware'] == 'uefi-secureboot') if case['firmware'] != 'bios' else None
        note = ''
        if case['firmware'] != 'bios' and firmware is None:
            firmware = Firmware('<OVMF_CODE not found on this host>', '<OVMF_VARS>', case['firmware'] == 'uefi-secureboot')
            note = '   note:    no OVMF firmware found on this host, placeholders shown\n'
        plan = case_plan(case, paths, firmware, args.iso or '<ISO>', kvm_ok or not args.allow_emulation, args.windows_golden or '<WINDOWS_GOLDEN>')
        out.append(note + format_plan(plan, case))
        if len(paths.agent) > 100:
            out.append(f'   WARNING: socket path is {len(paths.agent)} bytes (limit 107); a real run needs a shorter checkout path')
    return '\n'.join(out)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', nargs='?', choices=('run', 'clean-disks'), default='run')
    parser.add_argument('--cases', default=str(CASES_FILE), help='case file (default tests/cases/install.json)')
    parser.add_argument('--iso', help='ISO to install (required for a real run)')
    parser.add_argument('--jobs', type=int, default=1, help='cases in parallel (each needs memory_mb RAM)')
    parser.add_argument('--case', action='append', help='case id or glob, repeatable')
    parser.add_argument('--smoke', action='store_true', help='only priority smoke')
    parser.add_argument('--list', action='store_true', help='list cases and exit')
    parser.add_argument('--dry-run', action='store_true', help='print the plan and QEMU command lines, start nothing')
    parser.add_argument('--keep-disks', action='store_true', help='keep the qcow2 disks after each case')
    parser.add_argument('--allow-emulation', action='store_true', help='run without /dev/kvm (slow, unreliable)')
    parser.add_argument('--windows-golden', default=os.environ.get('WDN_WINDOWS_GOLDEN'), help='qcow2 base image with Windows')
    parser.add_argument('--results-dir', default=str(RESULTS))
    parser.add_argument('--run-id', default=None, help='default: timestamp; for clean-disks the run to clean')
    parser.add_argument('--screenshot-interval', type=int, default=30, help='seconds between screenshots')
    args = parser.parse_args(argv)
    if args.command == 'clean-disks' and not args.run_id:
        parser.error('clean-disks needs --run-id')
    args.run_id = args.run_id or time.strftime('%Y%m%d-%H%M%S')
    if args.jobs < 1:
        parser.error('--jobs must be at least 1')
    return args


def list_cases(cases: list[dict]) -> str:
    rows = [f'{"id":46} {"prio":5} {"firmware":15} {"loader":13} {"fs":5} {"enc":5} {"mode":12} {"lang":4} {"net":7} flags']
    for c in cases:
        flags = ','.join(f for f, on in (('manual', c['manual']), ('report-only', c['report_only']), ('tpm', c['tpm']),
                                         ('refuses', c['outcome'] == 'installer-refuses')) if on)
        rows.append(f'{c["id"]:46} {c["priority"]:5} {c["firmware"]:15} {c["bootloader"]:13} {c["filesystem"]:5} {c["encryption"]:5} '
                    f'{c["mode"]:12} {c["language"]:4} {c["network"]:7} {flags}')
    smoke = sum(c['priority'] == 'smoke' for c in cases)
    rows.append(f'{len(cases)} cases, {smoke} smoke')
    return '\n'.join(rows)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        if args.command == 'clean-disks':
            removed = clean_disks(Path(args.results_dir), args.run_id)
            print(f'Removed {len(removed)} disk file(s) of run {args.run_id}')
            return 0
        cases = select(load_cases(Path(args.cases)), args.case, args.smoke)
        if args.list:
            print(list_cases(cases))
            return 0
        kvm_ok = os.access('/dev/kvm', os.R_OK | os.W_OK)
        if args.dry_run:
            print(dry_run(cases, args, kvm_ok))
            return 0
        if not args.iso or not Path(args.iso).is_file():
            raise MatrixError('--iso <path to the ISO> is required for a real run')
        kvm, warning = require_kvm(kvm_ok, args.allow_emulation)
        if warning:
            print('!' * 78 + f'\n{warning}\n' + '!' * 78, flush=True)
        run_dir = new_run_dir(Path(args.results_dir), args.run_id)
        ctx = {'run_id': args.run_id, 'results': Path(args.results_dir), 'iso': str(Path(args.iso).resolve()), 'kvm': kvm,
               'golden': args.windows_golden, 'scale': 1 if kvm else 4, 'keep_disks': args.keep_disks,
               'screenshot_interval': args.screenshot_interval, 'firmware_dirs': FIRMWARE_DIRS}
        log(f'Run {args.run_id}: {len(cases)} case(s), {args.jobs} job(s), evidence in {run_dir}')
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = {pool.submit(run_case, case, ctx): case for case in cases}
            for future in concurrent.futures.as_completed(futures):
                case = futures[future]
                try:
                    result = future.result()
                except MatrixError:
                    raise
                except Exception as exc:  # a bug in the harness must not lose the other cases' results
                    result = {'id': case['id'], 'status': 'error', 'reason': f'harness bug: {exc!r}', 'seconds': 0}
                log(f'{result["status"].upper():8} {result["id"]} {result.get("reason", "")}')
                results.append(result)
        results.sort(key=lambda r: [c['id'] for c in cases].index(r['id']))
        summary = summarize(results, args.run_id, 'kvm' if kvm else 'emulation (unreliable)')
        write_summary(run_dir / 'summary.json', summary)
        write_junit(run_dir / 'junit.xml', summary)
        log(f'Summary: {summary["counts"]}; {run_dir}/summary.json, junit.xml')
        return 0 if summary['ok'] else 1
    except MatrixError as exc:
        print(f'run-matrix: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
