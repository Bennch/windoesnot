#!/usr/bin/env python3
"""The image builds its own Quickshell against its own Qt (packaging/quickshell): exact source tarball with the checksum Arch uses, the package
replaces quickshell, generic CPU flags, the build hook runs in the image build, build-only dependencies are listed and removed afterwards."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pkgbuild = (ROOT / 'packaging/quickshell/PKGBUILD').read_text()
tarball = ROOT / 'packaging/quickshell/quickshell-0.3.2.tar.gz'
assert "provides=(\"quickshell=$pkgver\")" in pkgbuild and 'conflicts=(quickshell)' in pkgbuild
sha = re.search(r"sha256sums=\('([0-9a-f]{64})'\)", pkgbuild).group(1)
assert hashlib.sha256(tarball.read_bytes()).hexdigest() == sha, 'tarball does not match the PKGBUILD checksum'
assert sha == 'f14115a73c9fff6aa6399f924b632e88c3ce2cead2657f814a7825341f35baad', "differs from Arch's checksum for quickshell 0.3.2"
assert 'CRASH_REPORTER=Off' in pkgbuild and "DISTRIBUTOR='WinDoesNot'" in pkgbuild and 'INSTALL_QML_PREFIX=lib/qt6/qml' in pkgbuild
assert 'replaces=(quickshell)' in pkgbuild, 'existing installations must swap to the package on update'
assert "'windoesnot-quickshell'" in (ROOT / 'tools/build-repository.py').read_text().split('optional=')[1].split('\n')[0]
gate = (ROOT / 'tools/update_gate_runner.py').read_text()
assert "set(metadata) - expected - {'windoesnot-quickshell', 'windoesnot-nautilus'}" in gate
assert 'qt-mismatch warnings' in (ROOT / 'tools/vm-test/checks.sh').read_text()
assert 'windoesnot-quickshell' in (ROOT / 'docs/RELEASE-PROCEDURE.md').read_text()
script = (ROOT / 'tools/build-image-quickshell.sh').read_text()
assert '-march=x86-64 -mtune=generic' in script and '--ask=4' in script
assert "grep -qi 'built against'" in script, 'the build must fail when Quickshell still warns about a Qt mismatch'
custom = (ROOT / 'iso/customize-image.sh').read_text()
assert custom.index('build-image-nautilus.sh') < custom.index('build-image-quickshell.sh') < custom.index('build-image-packages.sh')
build_only = {line.strip() for line in (ROOT / 'iso/packages-build-only.txt').read_text().splitlines() if line.strip() and not line.startswith('#')}
assert 'cli11' in build_only
# Runtime dependencies of other installed packages cannot be removed after the build.
for name in ('qt6-shadertools', 'spirv-tools', 'vulkan-headers'):
    assert name not in build_only, name
extra = (ROOT / 'iso/packages-extra.txt').read_text().split()
assert all(token.isascii() and not token.startswith('#') and token.replace('-', '').replace('+', '').replace('.', '').replace('_', '').isalnum() for token in extra), 'packages-extra.txt is split on whitespace: no comments, only package names'
for name in ('cmake', 'ninja', 'wayland-protocols', 'qt6-shadertools', 'spirv-tools', 'vulkan-headers'):
    assert name in extra, name
print('PASS: the image builds Quickshell against its own Qt (exact tarball, replaces quickshell, mismatch warning fails the build)')
