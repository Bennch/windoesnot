#!/usr/bin/env python3
"""Encrypted DNS wiring: NetworkManager hands DNS to systemd-resolved on installed systems only."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
dropin = (ROOT / 'iso/config/NetworkManager/conf.d/91-windoesnot-dns.conf').read_text()
assert '[main]' in dropin and 'dns=systemd-resolved' in dropin

finalize = (ROOT / 'iso/finalize-install.sh').read_text()
customize = (ROOT / 'iso/customize-image.sh').read_text()
mdns = (ROOT / 'iso/configure-mdns.sh').read_text()
# The live image must keep its resolver: neither its build script nor the shared mDNS helper may touch DNS.
assert 'configure-dns.sh' not in customize and '91-windoesnot-dns' not in mdns
assert 'configure-dns.sh' in finalize
assert finalize.index('configure-mdns.sh') < finalize.index('configure-dns.sh')

with tempfile.TemporaryDirectory(prefix='windoesnot-dns-') as temp:
    root = Path(temp)
    (root / 'etc').mkdir()
    (root / 'etc/resolv.conf').write_text('nameserver 10.0.2.3\n')  # the copy Calamares puts into the target
    helper = ROOT / 'iso/configure-dns.sh'
    subprocess.run(['bash', str(helper), str(root)], check=True, timeout=60)
    deployed = root / 'etc/NetworkManager/conf.d/91-windoesnot-dns.conf'
    link = root / 'etc/resolv.conf'
    assert deployed.read_text() == dropin
    assert link.is_symlink() and str(link.readlink()) == '/run/systemd/resolve/stub-resolv.conf'
    assert (root / 'etc/systemd/system/sysinit.target.wants/systemd-resolved.service').is_symlink()
    # A second run keeps local edits and an existing resolved link.
    deployed.write_text('[main]\ndns=default\n')
    subprocess.run(['bash', str(helper), str(root)], check=True, timeout=60)
    assert deployed.read_text() == '[main]\ndns=default\n'
    assert str(link.readlink()) == '/run/systemd/resolve/stub-resolv.conf'
    # A link to resolved's other file (not the stub) is also left alone.
    link.unlink()
    link.symlink_to('../run/systemd/resolve/resolv.conf')
    subprocess.run(['bash', str(helper), str(root)], check=True, timeout=60)
    assert str(link.readlink()) == '../run/systemd/resolve/resolv.conf'

print('encrypted DNS wiring: installed systems only, idempotent, local edits kept')
