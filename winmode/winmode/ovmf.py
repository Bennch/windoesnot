"""UEFI firmware with Secure Boot and Microsoft's keys already enrolled.

Windows 11 asks for Secure Boot, and the domain template says so (secure-boot and enrolled-keys, which libvirt
matches against the firmware descriptors in /usr/share/qemu/firmware). Fedora ships a descriptor for exactly that.
Arch and CachyOS ship edk2-ovmf with an empty variable store and a descriptor without enrolled-keys, so libvirt
answered "Unable to find 'efi' firmware that is compatible with the current configuration" and Windows mode could
not even create the virtual machine.

ensure() makes the missing piece once: it enrols Microsoft's keys into a copy of the empty variable store with
virt-fw-vars (the same keys Fedora's store holds) and adds a descriptor for it in /etc/qemu/firmware, which libvirt
reads before the packaged ones. Nothing of edk2-ovmf is changed. The copy is made again when edk2-ovmf is updated.
"""

import fnmatch
import glob
import json
import os
import subprocess

from . import config

FIRMWARE_DIRS = ("/etc/qemu/firmware", "/usr/share/qemu/firmware")
DESCRIPTOR_DIR = "/etc/qemu/firmware"
DESCRIPTOR_NAME = "45-windoesnot-ovmf-x86_64-secure-enrolled-4m.json"
VARS_NAME = "OVMF_VARS.microsoft-keys.fd"
MACHINE = "pc-q35-10.0"


def load(dirs=FIRMWARE_DIRS):
    """Every descriptor as libvirt sees it: a file in an earlier directory hides one of the same name later."""
    found = {}
    for directory in dirs:
        for path in sorted(glob.glob(os.path.join(directory, "*.json"))):
            name = os.path.basename(path)
            if name in found:
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    found[name] = (path, json.load(f))
            except (OSError, ValueError):
                # An empty file in /etc masks the packaged descriptor of the same name (QEMU's firmware.json says
                # so); an unreadable one hides it just the same, it is not a reason to fall back to the packaged one.
                found[name] = None
    return [found[name] for name in sorted(found) if found[name]]


def fits(descriptor, features):
    """x86_64 UEFI on flash for the q35 machine, with all of these features."""
    try:
        if "uefi" not in descriptor["interface-types"] or descriptor["mapping"]["device"] != "flash":
            return False
        if not set(features) <= set(descriptor["features"]):
            return False
        return any(t["architecture"] == "x86_64" and any(fnmatch.fnmatch(MACHINE, m) for m in t["machines"])
                   for t in descriptor["targets"])
    except (KeyError, TypeError):
        return False


def template_of(descriptor):
    return descriptor["mapping"]["nvram-template"]["filename"]


def ensure(state_dir=None, dirs=FIRMWARE_DIRS, descriptor_dir=DESCRIPTOR_DIR, run=subprocess.run):
    """Returns "" when libvirt can find Secure Boot firmware with the keys enrolled, otherwise says why not."""
    state_dir = state_dir or config.STATE_DIR
    wanted = ("secure-boot", "enrolled-keys")
    descriptors = load(dirs)
    ours = os.path.join(descriptor_dir, DESCRIPTOR_NAME)
    base = next((d for _, d in descriptors if fits(d, ("secure-boot",)) and "enrolled-keys" not in d["features"]), None)
    others = [d for path, d in descriptors if fits(d, wanted) and os.path.abspath(path) != os.path.abspath(ours)]
    if others:
        return ""
    if base is None:
        return "No UEFI firmware with Secure Boot is installed (edk2-ovmf)."
    template = template_of(base)
    store = os.path.join(state_dir, VARS_NAME)
    try:
        current = os.path.getmtime(store) >= os.path.getmtime(template)
    except OSError:
        current = False
    if not current:
        os.makedirs(state_dir, exist_ok=True)
        try:
            p = run(["virt-fw-vars", "-i", template, "-o", store + ".new", "--enroll-redhat", "--secure-boot"],
                    capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as error:
            return f"virt-fw-vars (package virt-firmware) is needed for Secure Boot: {error}"
        if p.returncode != 0:
            return f"virt-fw-vars failed: {(p.stderr or p.stdout).strip()[-300:]}"
        os.chmod(store + ".new", 0o644)
        os.replace(store + ".new", store)
    descriptor = json.loads(json.dumps(base))
    descriptor["description"] = "x64 UEFI with Secure Boot, SMM and Microsoft's keys enrolled (WinDoesNot)"
    descriptor["features"] = sorted(set(descriptor["features"]) | {"enrolled-keys"})
    descriptor["mapping"]["nvram-template"] = {"filename": store, "format": "raw"}
    text = json.dumps(descriptor, indent=2) + "\n"
    try:
        with open(ours, encoding="utf-8") as f:
            if f.read() == text:
                return ""
    except OSError:
        pass
    os.makedirs(descriptor_dir, exist_ok=True)
    with open(ours + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(ours + ".new", 0o644)
    os.replace(ours + ".new", ours)
    return ""
