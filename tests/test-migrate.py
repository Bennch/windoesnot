#!/usr/bin/env python3
"""Read-only migration contract, no root or block device needed."""
import importlib.util
import json
from pathlib import Path
import tempfile
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('migrate', ROOT / 'desktop/lib/windoesnot/migrate.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / 'windows'; home = Path(tmp) / 'home'
    (root / 'Users/Ada/Pictures').mkdir(parents=True)
    (root / 'Users/Public/Documents').mkdir(parents=True)
    (root / 'Users/Ada/Pictures/photo.txt').write_bytes(b'photo')
    (root / 'Users/Ada/OneDrive').mkdir()
    firefox = root / 'Users/Ada/AppData/Roaming/Mozilla/Firefox/Profiles/demo'
    firefox.mkdir(parents=True)
    (firefox / 'prefs.js').write_text('test')
    (firefox.parent.parent / 'profiles.ini').write_text('[Profile0]')
    (root / 'hiberfil.sys').touch()
    home.mkdir()
    manifest = m.scan_tree(root, '/dev/test', locale='de_DE.UTF-8')
    assert [p['name'] for p in manifest['profiles']] == ['Ada']
    assert manifest['profiles'][0]['items'][0]['bytes'] == 5
    assert any(item['kind'] == 'Firefox' for item in manifest['profiles'][0]['items'])
    assert 'onedrive_files_may_be_online_only' in manifest['profiles'][0]['warnings']
    assert 'hibernation_possible' not in manifest['warnings']  # hiberfil alone is no NTFS state proof
    assert 'hibernation_possible' in m.scan_tree(root, '/dev/test', ntfs_unclean=True)['warnings']
    for code, pending in ((0, False), (14, True), (15, True), (13, False), (16, False)):
        with patch.object(m, 'command', return_value=Mock(returncode=code)) as probe:
            assert m.ntfs_needs_recovery('/dev/test') is pending
            probe.assert_called_once_with(['ntfs-3g.probe', '--readwrite', '/dev/test'])
    with patch.object(m, 'partitions', return_value=[{'device': '/dev/test', 'filesystem': 'ntfs'}]), patch.object(m, 'mount_readonly'), patch.object(m, 'command', return_value=Mock(returncode=15, stderr='')) as commands, patch.object(m, 'scan_tree', return_value={'warnings': []}) as scan:
        m.scan_device('/dev/test')
        assert scan.call_args.kwargs['ntfs_unclean'] is True
        assert commands.call_args_list[0].args[0] == ['ntfs-3g.probe', '--readwrite', '/dev/test']
    assert m.copy_manifest(manifest, home, source_root=root, dry_run=True)['bytes'] == 5
    m.copy_manifest(manifest, home, source_root=root)
    assert (home / 'Bilder/photo.txt').read_bytes() == b'photo'
    assert not m.copy_manifest(manifest, home, source_root=root)['errors']
    (home / 'Bilder/photo.txt').write_bytes(b'local')  # Same size, different contents.
    conflict = m.copy_manifest(manifest, home, source_root=root)
    assert any('different contents' in error['error'] for error in conflict['errors'])
    assert (home / 'Bilder/photo.txt').read_bytes() == b'local'
    assert (root / 'Users/Ada/Pictures/photo.txt').read_bytes() == b'photo'
    (home / 'Bilder/photo.txt').write_bytes(b'photo')
    forged = json.loads(json.dumps(manifest)); forged['profiles'][0]['items'][0]['source'] = '../secret'
    try: m.copy_manifest(forged, home, source_root=root)
    except ValueError: pass
    else: raise AssertionError('forged source accepted')
    (root / 'Users/Ada/Pictures/link').symlink_to('/etc/passwd')
    linked = m.copy_manifest(manifest, home, source_root=root)
    assert any('link' in error['path'] for error in linked['errors'])
    assert not (home / 'Bilder/link').exists()
    if shutil.which('mkntfs') and shutil.which('blkid'):
        image = Path(tmp) / 'test.ntfs'
        image.write_bytes(bytes(16 * 1024 * 1024))
        subprocess.run(['mkntfs', '-F', '-Q', '-L', 'MIGRATE-TEST', str(image)], check=True, capture_output=True)
        assert 'TYPE="ntfs"' in subprocess.check_output(['blkid', '-p', str(image)], text=True)
    mounted = []
    def fake_mount(argv, **kwargs):
        mounted.append(argv)
        return Mock(returncode=1 if argv[0] == 'mount' else 0, stderr='fallback needed')
    with patch.object(m, 'command', fake_mount):
        m.mount_readonly('/dev/test', Path(tmp) / 'mount')
    assert [call[0] for call in mounted] == ['mount', 'ntfs-3g']
    for call in mounted:
        options = call[call.index('-o') + 1].split(',')
        assert 'ro' in options and 'remove_hiberfile' not in options
    (root / 'Users/Ada/Pictures/link').unlink()
    (home / 'Bilder').rename(home / 'Bilder-old')
    (home / 'Bilder').symlink_to(home / 'Bilder-old')
    try: m.copy_manifest(manifest, home, source_root=root)
    except ValueError: pass
    else: raise AssertionError('redirected target accepted')
    with patch.object(m, 'subprocess') as proc:
        proc.check_output.return_value = json.dumps({'blockdevices':[{'path':'/dev/sda','type':'disk','children':[{'path':'/dev/sda1','type':'part','fstype':'BitLocker','size':1}]}]})
        assert m.partitions()[0]['filesystem'] == 'bitlocker'
    with patch.object(m.subprocess, 'run', return_value=Mock(returncode=0, stderr='')) as crypt:
        assert m.unlock_bitlocker('/dev/test', '123456-123456-123456-123456-123456-123456-123456-123456', 'migrate_test') == '/dev/mapper/migrate_test'
        argv = crypt.call_args.args[0]
        assert argv[:4] == ['cryptsetup', 'open', '--readonly', '--type']
        assert '--key-file' in argv and '-' in argv
        assert not any('123456' in part for part in argv)
    with patch.object(m.subprocess, 'run', return_value=Mock(returncode=2, stderr='wrong key')):
        try: m.unlock_bitlocker('/dev/test', 'password', 'migrate_test')
        except RuntimeError as error: assert 'wrong key' in str(error)
        else: raise AssertionError('cryptsetup failure accepted')
    for invalid in ('1234', 'foo\nbar', '12345-6123456-' + '123456-' * 6 + '123456'):
        try: m.unlock_bitlocker('/dev/test', invalid, 'migrate_test')
        except ValueError: pass
        else: raise AssertionError('invalid secret accepted')
    bitlocker_device = [{'device': '/dev/locked', 'filesystem': 'bitlocker'}]
    with patch.object(m, 'partitions', return_value=bitlocker_device):
        locked_plan = m.scan_device('/dev/locked')
        assert locked_plan['warnings'] == ['bitlocker_locked'] and locked_plan['profiles'] == []
        with patch.object(m.subprocess, 'run', return_value=Mock(returncode=2, stderr='wrong key')), patch.object(m, 'command', return_value=Mock(returncode=0)):
            try: m.scan_device('/dev/locked', secret='wrong-password')
            except RuntimeError as error: assert 'wrong key' in str(error)
            else: raise AssertionError('bad BitLocker password accepted')
        recovery = '-'.join(['123456'] * 8)
        with patch.object(m.subprocess, 'run', return_value=Mock(returncode=0, stderr='')) as crypt, patch.object(m, 'mount_readonly') as mounted_ok, patch.object(m, 'scan_tree', return_value={'profiles': []}), patch.object(m, 'command', return_value=Mock(returncode=0)):
            assert m.scan_device('/dev/locked', secret=recovery) == {'profiles': []}
            assert crypt.call_args.kwargs['input'] == recovery + '\n'
            assert mounted_ok.call_args.args[0].startswith('/dev/mapper/')
    with patch.object(m, 'command', return_value=Mock(returncode=1, stderr='Windows is hibernated')):
        try: m.mount_readonly('/dev/test', Path(tmp) / 'mount')
        except RuntimeError as error: assert 'Fast Startup' not in str(error)
        else: raise AssertionError('hibernation mount failure accepted')
    def hibernated_mount(argv, **kwargs):
        return Mock(returncode=14 if argv[0] == 'ntfs-3g.probe' else 1, stderr='hibernated')
    with patch.object(m, 'command', side_effect=hibernated_mount):
        try: m.mount_readonly('/dev/test', Path(tmp) / 'mount')
        except RuntimeError as error: assert 'Fast Startup or hibernation' in str(error)
        else: raise AssertionError('hibernation mount failure accepted')
    (home / 'Bilder').unlink()
    (root / 'Users/Ada/Pictures/Grüße.txt').write_text('äöü')
    long_name = 'ü' * 100 + '.txt'
    (root / 'Users/Ada/Pictures' / long_name).write_text('long')
    nested = root / 'Users/Ada/Pictures' / ('deep' * 30) / ('more' * 30)
    nested.mkdir(parents=True)
    (nested / 'deep.txt').write_text('nested')
    manifest = m.scan_tree(root, '/dev/test', locale='de')
    events = []
    original_command = m.command
    def flaky(argv, **kwargs):
        if argv[0] == 'rsync' and argv[-2].endswith('Grüße.txt'):
            return Mock(returncode=23, stderr='simulated per-file failure')
        return original_command(argv, **kwargs)
    with patch.object(m, 'command', flaky):
        result = m.copy_manifest(manifest, home, source_root=root, progress=events.append)
    assert len(result['errors']) == 1 and 'Grüße.txt' in result['errors'][0]['path']
    # A failed/aborted copy must leave the Windows source byte-for-byte available.
    assert (root / 'Users/Ada/Pictures/Grüße.txt').read_text() == 'äöü'
    assert (root / 'Users/Ada/Pictures/photo.txt').read_bytes() == b'photo'
    assert (home / 'Bilder' / long_name).read_text() == 'long'
    assert (home / 'Bilder' / nested.relative_to(root / 'Users/Ada/Pictures') / 'deep.txt').read_text() == 'nested'
    assert events[0]['event'] == 'start' and events[-1]['event'] == 'done'
    assert any(event['event'] == 'file_error' for event in events)
    # Simulate a file that becomes unreadable after the read-only scan.
    real_warning_flags = m.warning_flags
    unreadable_file = root / 'Users/Ada/Pictures/Grüße.txt'
    with patch.object(m, 'warning_flags', side_effect=lambda path: ['unreadable'] if Path(path) == unreadable_file else real_warning_flags(path)):
        unreadable = m.copy_manifest(manifest, home, source_root=root)
    assert any(error['path'].endswith('Grüße.txt') and 'unreadable' in error['error'] for error in unreadable['errors'])
    assert unreadable_file.read_text() == 'äöü'
    outside = Path(tmp) / 'outside.txt'; outside.write_text('untouched')
    (home / 'Bilder/photo.txt').unlink()
    (home / 'Bilder/photo.txt').symlink_to(outside)
    redirected = m.copy_manifest(manifest, home, source_root=root)
    assert any('target file is redirected' == error['error'] for error in redirected['errors'])
    assert outside.read_text() == 'untouched'
    (home / 'Bilder/photo.txt').unlink()
    firefox_root = firefox.parent.parent
    (firefox_root / 'profiles.ini').write_text('[General]\nStartWithLastProfile=1\n\n[Profile0]\nName=Windows\nIsRelative=1\nPath=Profiles/demo\n')
    for name in ('places.sqlite', 'logins.json', 'key4.db'):
        (firefox / name).write_text('windows-' + name)
    existing = home / '.mozilla/firefox'
    (existing / 'Profiles/native').mkdir(parents=True)
    (existing / 'Profiles/native/places.sqlite').write_text('native-history')
    (existing / 'profiles.ini').write_text('[General]\nStartWithLastProfile=1\n\n[Profile0]\nName=Native\nIsRelative=1\nPath=Profiles/native\nDefault=1\n')
    firefox_manifest = m.scan_tree(root, '/dev/test')
    for item in firefox_manifest['profiles'][0]['items']:
        item['selected'] = item['kind'] == 'Firefox'
    migrated = m.copy_manifest(firefox_manifest, home, source_root=root)
    assert migrated['errors'] == []
    assert (existing / 'Profiles/native/places.sqlite').read_text() == 'native-history'
    assert (existing / 'Profiles/demo-windows/logins.json').read_text() == 'windows-logins.json'
    assert (existing / 'Profiles/demo-windows/key4.db').read_text() == 'windows-key4.db'
    assert (existing / 'Profiles/demo-windows').stat().st_mode & 0o077 == 0
    assert (existing / 'Profiles/demo-windows/logins.json').stat().st_mode & 0o077 == 0
    merged = (existing / 'profiles.ini').read_text()
    assert 'Default=1' in merged and 'Path=Profiles/demo-windows' in merged
    m.copy_manifest(firefox_manifest, home, source_root=root)
    assert (existing / 'profiles.ini').read_text().count('Name=Windows (Windows)') == 1
    (firefox / 'parent.lock').touch()
    locked = m.copy_manifest(firefox_manifest, home, source_root=root)
    assert any('locked' in error['error'] for error in locked['errors'])
    (firefox / 'parent.lock').unlink()
    flatpak_home = Path(tmp) / 'flatpak-home'; flatpak_home.mkdir()
    (flatpak_home / '.var/app/org.mozilla.firefox').mkdir(parents=True)
    assert m.firefox_target(flatpak_home) == flatpak_home / '.mozilla/firefox'
    wlan = root / 'WinDoesNotHandoff/wlan'; wlan.mkdir(parents=True)
    def export(name, auth, key):
        (wlan / name).write_text('<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1"><name>Windows profile label</name><SSIDConfig><SSID><name>Test WLAN</name></SSID><nonBroadcast>true</nonBroadcast></SSIDConfig><MSM><security><authEncryption><authentication>' + auth + '</authentication><encryption>AES</encryption></authEncryption><sharedKey><protected>false</protected><keyMaterial>' + key + '</keyMaterial></sharedKey></security></MSM></WLANProfile>')
    export('WLAN-Test.xml', 'WPA2PSK', 'secret-passphrase')
    nm = Path(tmp) / 'system-connections'
    imported = m.import_wlan(wlan, nm)
    assert imported == {'imported': 1, 'errors': []}
    connection = next(nm.iterdir())
    assert connection.stat().st_mode & 0o777 == 0o600
    assert 'key-mgmt=wpa-psk' in connection.read_text()
    assert 'ssid=Test WLAN' in connection.read_text() and 'hidden=true' in connection.read_text()
    assert 'Windows profile label' not in connection.read_text()
    hex_dir = Path(tmp) / 'hex-wlan'; hex_dir.mkdir()
    (hex_dir / 'WLAN-hex.xml').write_text((wlan / 'WLAN-Test.xml').read_text().replace('<name>Test WLAN</name></SSID>', '<hex>5465737420574C414E</hex></SSID>'))
    hex_target = Path(tmp) / 'hex-target'
    assert m.import_wlan(hex_dir, hex_target)['imported'] == 1
    assert 'ssid=Test WLAN' in next(hex_target.iterdir()).read_text()
    no_ssid = Path(tmp) / 'missing-ssid'; no_ssid.mkdir()
    (no_ssid / 'WLAN-no-ssid.xml').write_text((wlan / 'WLAN-Test.xml').read_text().replace('<SSIDConfig><SSID><name>Test WLAN</name></SSID><nonBroadcast>true</nonBroadcast></SSIDConfig>', ''))
    assert m.import_wlan(no_ssid, Path(tmp) / 'missing-ssid-target')['errors']
    export('WLAN-Unknown.xml', 'WPA2ENT', 'never-print-this')
    rejected = m.import_wlan(wlan, nm)
    assert rejected['imported'] == 0 and len(rejected['errors']) == 2
    assert 'never-print-this' not in str(rejected)
    sae_dir = Path(tmp) / 'sae'; sae_dir.mkdir()
    (sae_dir / 'WLAN-SAE.xml').write_text((wlan / 'WLAN-Test.xml').read_text().replace('WPA2PSK', 'WPA3SAE').replace('Test WLAN', 'SAE WLAN'))
    sae_result = m.import_wlan(sae_dir, Path(tmp) / 'sae-target')
    assert sae_result['imported'] == 1 and 'key-mgmt=sae' in next((Path(tmp) / 'sae-target').iterdir()).read_text()
    handoff_root = Path(tmp) / 'handoff-windows'
    shutil.copytree(ROOT / 'tests/fixtures/migrate-handoff', handoff_root)
    (handoff_root / 'Users/Ada/Pictures').mkdir(parents=True)
    (handoff_root / 'Users/Ada/Documents').mkdir(parents=True)
    (handoff_root / 'Users/Ada/Pictures/photo.txt').write_text('handoff-photo')
    handoff_home = Path(tmp) / 'handoff-home'; handoff_home.mkdir()
    chosen = m.scan_tree(handoff_root, '/dev/test', locale='en')
    assert chosen['handoff']['windows_version'] == 'Windows 11 24H2'
    assert {item['kind']: item['selected'] for item in chosen['profiles'][0]['items']} == {'Documents': False, 'Pictures': True}
    network_target = Path(tmp) / 'handoff-nm'
    done = m.copy_manifest(chosen, handoff_home, source_root=handoff_root, nm_dir=network_target)
    assert done['errors'] == [] and done['wlan_imported'] == 1
    assert (handoff_home / 'Pictures/photo.txt').read_text() == 'handoff-photo'
    assert next(network_target.iterdir()).stat().st_mode & 0o777 == 0o600
    (handoff_root / 'WinDoesNotHandoff/manifest.json').write_text('{bad json')
    invalid_handoff = m.scan_tree(handoff_root, '/dev/test')
    assert 'handoff_invalid' in invalid_handoff['warnings'] and invalid_handoff['handoff'] is None
    browser_root = Path(tmp) / 'browser-windows'
    (browser_root / 'Users/Ada/AppData/Local/Google/Chrome/User Data').mkdir(parents=True)
    (browser_root / 'Users/Ada/AppData/Local/Microsoft/Edge/User Data').mkdir(parents=True)
    (browser_root / 'Users/Ada/AppData/Local/Google/Chrome/User Data/Login Data').write_text('do-not-copy')
    browser_plan = m.scan_tree(browser_root)
    assert browser_plan['profiles'][0]['browsers'] == ['Edge', 'Chrome']
    assert 'chromium_passwords_windows_export_only' in browser_plan['profiles'][0]['warnings']
    assert browser_plan['profiles'][0]['items'] == []
    target_root = Path(tmp) / 'installed'; (target_root / 'etc').mkdir(parents=True)
    (target_root / 'etc/windoesnot-image-build').touch()
    (target_root / 'home/ada').mkdir(parents=True)
    values = {'windoesnotMigrateManifest': json.dumps(chosen), 'username': 'ada', 'rootMountPoint': str(target_root)}
    warnings_logged = []
    storage = SimpleNamespace(value=lambda key: values.get(key), insert=lambda key, value: values.__setitem__(key, value))
    fake_calamares = SimpleNamespace(globalstorage=storage, utils=SimpleNamespace(warning=warnings_logged.append), job=SimpleNamespace(setprogress=lambda _: None))
    with patch.dict(sys.modules, {'libcalamares': fake_calamares, 'migrate': m}):
        job_spec = importlib.util.spec_from_file_location('migrate_job', ROOT / 'iso/modules/windoesnotmigrate_install/main.py')
        job = importlib.util.module_from_spec(job_spec); job_spec.loader.exec_module(job)
        for failure in (ValueError('Windows partition is no longer available'), OSError('Not enough free space')):
            with patch.object(job.migrate, 'copy_manifest', side_effect=failure):
                assert job.run() is None
                assert str(failure) in values['windoesnotMigrateWarning']
                assert values['windoesnotMigrateSecret'] == ''
                assert values['windoesnotMigrateCompleted'] is False
    assert len(warnings_logged) == 2
    for locale, expected in (('de_DE', 'Das Outlook-Postfach konnte nicht übernommen werden.'),
                             ('en_US', 'The Outlook mailbox could not be imported.')):
        values['locale'] = locale
        with patch.dict(sys.modules, {'libcalamares': fake_calamares, 'migrate': m}):
            with patch.object(job.migrate, 'copy_manifest', return_value={
                'errors': [], 'warnings': [{'path': 'broken.pst', 'code': 'pst_failed', 'error': 'readpst failed'}]}):
                assert job.run() is None
                assert values['windoesnotMigrateWarning'].endswith(expected)
    with patch.dict(sys.modules, {'libcalamares': fake_calamares, 'migrate': m}):
        with patch.object(job.migrate, 'copy_manifest', return_value={'errors': [{'path': 'Users/Ada/Pictures/photo.txt', 'error': 'rsync code 23'}]}):
            assert job.run() is None
            assert 'photo.txt' in values['windoesnotMigrateWarning'] and 'rsync code 23' in values['windoesnotMigrateWarning']
            assert values['windoesnotMigrateCompleted'] is False
    # Envelope-only handoffs use stdin and clean both secrets on success and error.
    envelope_plan = {'profiles': [], 'handoff': {'chromium_envelope': True}}
    values.update(windoesnotMigrateManifest=json.dumps(envelope_plan), windoesnotMigrateSecret='bit-secret',
                  windoesnotMigrateEnvelopeSecret='envelope-secret', locale='de_DE')
    def fake_run(args, **kwargs):
        assert 'bit-secret' not in args and 'envelope-secret' not in args
        assert kwargs['input'] == 'bit-secret\nenvelope-secret\n'
        return SimpleNamespace(returncode=0, stderr='', stdout=json.dumps({'event': 'summary', 'errors': [], 'password_csv': ['fixture.csv']}))
    with patch.dict(sys.modules, {'libcalamares': fake_calamares, 'migrate': m}):
        with patch.object(job.subprocess, 'run', side_effect=fake_run):
            assert job.run() is None
    assert 'CSV' in values['windoesnotMigrateWarning'] and values['windoesnotMigrateCompleted']
    assert values['windoesnotMigrateSecret'] == values['windoesnotMigrateEnvelopeSecret'] == ''
    values['windoesnotMigrateEnvelopeSecret'] = 'envelope-secret'
    with patch.dict(sys.modules, {'libcalamares': fake_calamares, 'migrate': m}):
        with patch.object(job.subprocess, 'run', side_effect=OSError('copy failed')):
            assert job.run() is None
    assert values['windoesnotMigrateEnvelopeSecret'] == '' and not values['windoesnotMigrateCompleted']
    # Exercise the Calamares job with the real importer and a synthetic source.
    # No block device, real Windows profile, or WLAN credentials are involved.
    source = Path(tmp) / 'calamares-windows'
    (source / 'Users/Ada/Documents').mkdir(parents=True)
    (source / 'Users/Ada/Documents/Grüße.txt').write_bytes(b'synthetic data\x00\xff')
    plan = m.scan_tree(source, '/dev/synthetic', locale='de_DE.UTF-8')
    values.update(windoesnotMigrateManifest=json.dumps(plan), windoesnotMigrateWarning='')
    real_copy = m.copy_manifest
    def copy_from_fixture(manifest, home, **kwargs):
        return real_copy(manifest, home, source_root=source, **kwargs)
    with patch.dict(sys.modules, {'libcalamares': fake_calamares, 'migrate': m}):
        with patch.object(m, 'copy_manifest', side_effect=copy_from_fixture):
            assert job.run() is None
    assert values['windoesnotMigrateCompleted'] is True
    report = json.loads((target_root / 'var/lib/windoesnot/migration-report.json').read_text())
    assert report['success'] and report['files'] >= 1
    assert report['source_device'] == '/dev/synthetic' and not report['identity_persistent']
    assert (target_root / 'home/ada/Dokumente/Grüße.txt').read_bytes() == b'synthetic data\x00\xff'
    assert (source / 'Users/Ada/Documents/Grüße.txt').read_bytes() == b'synthetic data\x00\xff'
    values['windoesnotMigrateManifest'] = ''
    assert job.run() is None and values['windoesnotMigrateCompleted'] is False
    with patch.object(m.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
        try: m.copy_manifest(manifest, home, source_root=root)
        except OSError as error: assert 'Not enough free space' in str(error)
        else: raise AssertionError('insufficient space accepted')
    with patch.object(m, 'command', side_effect=FileNotFoundError('Windows disk disappeared')):
        try: m.copy_manifest(manifest, home, source_root=root)
        except FileNotFoundError as error: assert 'disappeared' in str(error)
        else: raise AssertionError('vanished disk accepted')
    # German installed account: the Windows Desktop must land in the real XDG folder (Schreibtisch).
    de_root, de_home = Path(tmp) / 'de-windows', Path(tmp) / 'de-home'
    (de_root / 'Users/Ada/Desktop/Projekt').mkdir(parents=True)
    (de_root / 'Users/Ada/Desktop/Notizen.txt').write_text('desktop-note')
    (de_root / 'Users/Ada/Desktop/Projekt/Plan.md').write_text('plan')
    (de_home / '.config').mkdir(parents=True); (de_home / 'Schreibtisch').mkdir()
    (de_home / '.config/user-dirs.dirs').write_text('XDG_DESKTOP_DIR="$HOME/Schreibtisch"\nXDG_DOCUMENTS_DIR="$HOME/Dokumente"\n')
    de_manifest = m.scan_tree(de_root, device='/dev/de', filesystem='ntfs', locale='de_DE.UTF-8')
    de_result = m.copy_manifest(de_manifest, de_home, source_root=de_root)
    assert not de_result['errors'], de_result['errors']
    assert (de_home / 'Schreibtisch/Notizen.txt').read_text() == 'desktop-note'
    assert (de_home / 'Schreibtisch/Projekt/Plan.md').read_text() == 'plan'
    assert not (de_home / 'Desktop').exists()
    assert m.target_name('Desktop', 'de_DE.UTF-8') == 'Schreibtisch' and m.target_name('Desktop', 'en_US.UTF-8') == 'Desktop'
    assert m.target_name('Desktop', 'de', Path(tmp) / 'no-home') == 'Schreibtisch'
print('PASS migrate')

with tempfile.TemporaryDirectory() as tmp:
    windows, home = Path(tmp) / 'windows', Path(tmp) / 'home'
    profile = windows / 'Users/Ada'
    filezilla = profile / 'AppData/Roaming/FileZilla'
    filezilla.mkdir(parents=True)
    (filezilla / 'sitemanager.xml').write_text('<FileZilla3><Servers><Server><Name>Production</Name></Server></Servers></FileZilla3>')
    (filezilla / 'filezilla.xml').write_text('<FileZilla3/>')
    winscp = profile / 'AppData/Roaming/WinSCP.ini'
    winscp.write_text('[Sessions\\Main%20server]\nHostName=example.org\n')
    ssh = profile / '.ssh'
    ssh.mkdir()
    (ssh / 'id_ed25519').write_text('private-key')
    (ssh / 'id_ed25519.pub').write_text('public-key')
    (ssh / 'config').write_text('Host example\n')
    (ssh / 'known_hosts.old').write_text('old-host')
    (ssh / 'redirect.pub').symlink_to('/etc/passwd')
    home.mkdir()
    (home / '.ssh').mkdir()
    (home / '.ssh/id_ed25519').write_text('native-key')
    plan = m.scan_tree(windows)
    found = {item['kind']: item for item in plan['profiles'][0]['items']}
    assert set(found) == {'FileZilla', 'WinSCP', 'SSH'}
    assert found['FileZilla']['contents'] == [{'name': 'Production', 'kind': 'server'}]
    assert found['WinSCP']['contents'] == [{'name': 'Main server', 'kind': 'session'}]
    assert found['SSH']['contents'] == [{'name': 'id_ed25519.pub', 'kind': 'key'}]
    assert all(item['selected'] for item in found.values())
    handoff = windows / 'WinDoesNotHandoff'
    handoff.mkdir()
    (handoff / 'manifest.json').write_text(json.dumps({'schema': 1, 'locale': 'en_US.UTF-8',
        'windows_version': '11', 'profiles': {'Ada': ['FileZilla', 'SSH']}}))
    handoff_plan = m.scan_tree(windows)
    handoff_found = {item['kind']: item for item in handoff_plan['profiles'][0]['items']}
    assert handoff_found['FileZilla']['selected'] and handoff_found['SSH']['selected']
    assert not handoff_found['WinSCP']['selected']
    assert m.copy_manifest(plan, home, source_root=windows, dry_run=True)['folders'] == 3
    result = m.copy_manifest(plan, home, source_root=windows)
    assert any(error['path'].endswith('redirect.pub') for error in result['errors'])
    assert (home / '.config/filezilla/sitemanager.xml').read_text() == (filezilla / 'sitemanager.xml').read_text()
    assert (home / '.config/filezilla/sitemanager.xml').stat().st_mode & 0o777 == 0o600
    assert (home / 'Umzug-Windows/WinSCP.ini').read_text() == winscp.read_text()
    assert (home / 'Umzug-Windows/WinSCP.ini').stat().st_mode & 0o777 == 0o600
    assert (home / '.ssh/id_ed25519').read_text() == 'native-key'
    assert (home / '.ssh/windows-id_ed25519').read_text() == 'private-key'
    assert (home / '.ssh/id_ed25519.pub').read_text() == 'public-key'
    assert (home / '.ssh/windows-id_ed25519').stat().st_mode & 0o777 == 0o600
    assert (home / '.ssh/id_ed25519.pub').stat().st_mode & 0o777 == 0o644
    assert (home / '.ssh').stat().st_mode & 0o777 == 0o700
    assert not (home / '.ssh/known_hosts.old').exists()
    m.copy_manifest(plan, home, source_root=windows)
    assert not (home / '.ssh/windows-2-id_ed25519').exists()
    (ssh / 'id_ed25519').write_text('new-windows-key')
    m.copy_manifest(plan, home, source_root=windows)
    assert (home / '.ssh/windows-2-id_ed25519').read_text() == 'new-windows-key'
    forged = json.loads(json.dumps(plan))
    found_forged = next(item for item in forged['profiles'][0]['items'] if item['kind'] == 'SSH')
    found_forged['source'] = 'Users/Ada/Documents'
    try: m.copy_manifest(forged, home, source_root=windows)
    except ValueError: pass
    else: raise AssertionError('forged SSH source accepted')
    (home / 'Umzug-Windows/WinSCP.ini').write_text('native-reference')
    clash = m.copy_manifest(plan, home, source_root=windows)
    assert any('different contents' in error['error'] for error in clash['errors'])
    assert (home / 'Umzug-Windows/WinSCP.ini').read_text() == 'native-reference'
    linked_home = Path(tmp) / 'linked-home'
    linked_home.mkdir()
    (linked_home / '.ssh').symlink_to(home / '.ssh')
    only_ssh = json.loads(json.dumps(plan))
    for item in only_ssh['profiles'][0]['items']:
        item['selected'] = item['kind'] == 'SSH'
    try: m.copy_manifest(only_ssh, linked_home, source_root=windows)
    except ValueError: pass
    else: raise AssertionError('redirected SSH target accepted')
    (filezilla / 'sitemanager.xml').unlink()
    (filezilla / 'sitemanager.xml').symlink_to('/etc/passwd')
    assert m.scan_tree(windows)['profiles'][0]['items'][0]['contents'] == []
print('PASS migrate remote')
