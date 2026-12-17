"""Runtimes a Windows program needs (compat.runtime_needs) and the guest
script that installs them (guest/runtimes.ps1)."""
import json
import os
import re
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from winmode import compat  # noqa: E402

GUEST = os.path.join(os.path.dirname(__file__), "..", "guest", "runtimes.ps1")


def tiny_pe(imports=(), machine=0x8664, clr=None, extra=b""):
    """A minimal PE32+ file: one section holding an import table naming
    `imports`, and optionally a .NET header whose metadata names `clr`."""
    sect_rva, sect_raw = 0x1000, 0x200
    body = bytearray(0x400)
    # import descriptors at 0, names after them
    names_at = 20 * (len(imports) + 1)
    pos = names_at
    for i, dll in enumerate(imports):
        struct.pack_into("<I", body, i * 20 + 12, sect_rva + pos)
        body[pos:pos + len(dll)] = dll.encode()
        pos += len(dll) + 1
    cor_rva = 0
    if clr:
        cor_off = 0x200
        meta_off = 0x260
        cor_rva = sect_rva + cor_off
        struct.pack_into("<II", body, cor_off + 8, sect_rva + meta_off, 0x40)
        ver = clr.encode() + b"\0"
        body[meta_off:meta_off + 4] = b"BSJB"
        struct.pack_into("<I", body, meta_off + 12, len(ver))
        body[meta_off + 16:meta_off + 16 + len(ver)] = ver
    head = bytearray(0x200)
    head[0:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    head[0x40:0x44] = b"PE\0\0"
    opt_size = 112 + 16 * 8
    struct.pack_into("<HH", head, 0x44, machine, 1)
    struct.pack_into("<H", head, 0x54, opt_size)
    opt = 0x58
    struct.pack_into("<H", head, opt, 0x20B)
    struct.pack_into("<I", head, opt + 108, 16)
    dirs = opt + 112
    if imports:
        struct.pack_into("<II", head, dirs + 8, sect_rva, names_at)
    if cor_rva:
        struct.pack_into("<II", head, dirs + 14 * 8, cor_rva, 72)
    sec = opt + opt_size
    head[sec:sec + 5] = b".text"
    struct.pack_into("<IIII", head, sec + 8, len(body), sect_rva, len(body), sect_raw)
    return bytes(head) + bytes(body) + extra


class RuntimeNeeds(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def exe(self, data, name="app.exe"):
        path = os.path.join(self.dir.name, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_visual_cpp_by_import(self):
        path = self.exe(tiny_pe(["KERNEL32.dll", "VCRUNTIME140.dll", "MSVCP140.dll"]))
        self.assertEqual(compat.runtime_needs(path), ["vc-x64"])

    def test_32_bit_and_older_years(self):
        path = self.exe(tiny_pe(["msvcr120.dll", "msvcr100.dll"], machine=0x14C))
        self.assertEqual(compat.runtime_needs(path), ["vc2013-x86", "vc2010-x86"])

    def test_oldest_years_and_directx(self):
        path = self.exe(tiny_pe(["MSVCR80.dll", "msvcr90.dll", "d3dx9_43.dll", "XINPUT1_3.dll"], machine=0x14C))
        self.assertEqual(compat.runtime_needs(path), ["vc2005-x86", "vc2008-x86", "directx"])

    def test_installed_program_bytes_use_same_import_check(self):
        data = tiny_pe(["VCRUNTIME140.dll", "d3dx9_43.dll"], clr="v2.0.50727")
        self.assertEqual(compat.runtime_needs_data(data), ["vc-x64", "directx", "netfx3"])
        self.assertEqual(compat.runtime_needs_data(data, beside=["vcruntime140.dll", "d3dx9_43.dll"],
                                                   appconfig='<supportedRuntime version="v4.0"/>'), [])

    def test_java_wrapper(self):
        path = self.exe(tiny_pe(["kernel32.dll"], extra=b"...launch4j..."))
        self.assertEqual(compat.runtime_needs(path), ["java"])
        os.mkdir(os.path.join(self.dir.name, "jre"))
        self.assertEqual(compat.runtime_needs(path), [])

    def test_dll_carried_beside_needs_nothing(self):
        path = self.exe(tiny_pe(["vcruntime140.dll"]))
        open(os.path.join(self.dir.name, "vcruntime140.dll"), "wb").close()
        self.assertEqual(compat.runtime_needs(path), [])

    def test_runtimeconfig_beside(self):
        path = self.exe(tiny_pe(["kernel32.dll"]))
        with open(os.path.join(self.dir.name, "app.runtimeconfig.json"), "w") as f:
            json.dump({"runtimeOptions": {"tfm": "net8.0", "frameworks": [
                {"name": "Microsoft.NETCore.App", "version": "8.0.0"},
                {"name": "Microsoft.WindowsDesktop.App", "version": "8.0.0"}]}}, f)
        self.assertEqual(compat.runtime_needs(path), ["dotnet-desktop-8-x64"])

    def test_single_file_carries_its_config(self):
        blob = b'{"runtimeOptions":{"tfm":"net9.0","framework":{"name":"Microsoft.NETCore.App","version":"9.0.0"}}}'
        path = self.exe(tiny_pe(["kernel32.dll"], extra=blob))
        self.assertEqual(compat.runtime_needs(path), ["dotnet-9-x64"])

    def test_self_contained_needs_nothing(self):
        blob = b'{"runtimeOptions":{"tfm":"net8.0","includedFrameworks":[{"name":"Microsoft.NETCore.App","version":"8.0.1"}]}}'
        path = self.exe(tiny_pe(["kernel32.dll"], extra=blob))
        self.assertEqual(compat.runtime_needs(path), [])

    def test_old_dotnet_needs_framework_35(self):
        path = self.exe(tiny_pe(["mscoree.dll"], machine=0x14C, clr="v2.0.50727"))
        with open(path, "rb") as f:
            self.assertEqual(compat.clr_version(f.read()), "v2.0.50727")
        self.assertEqual(compat.runtime_needs(path), ["netfx3"])

    def test_old_dotnet_allowed_on_4_needs_nothing(self):
        path = self.exe(tiny_pe(["mscoree.dll"], clr="v2.0.50727"))
        with open(path + ".config", "w") as f:
            f.write('<configuration><startup><supportedRuntime version="v4.0"/></startup></configuration>')
        self.assertEqual(compat.runtime_needs(path), [])

    def test_dotnet_framework_4_is_built_in(self):
        path = self.exe(tiny_pe(["mscoree.dll"], clr="v4.0.30319"))
        self.assertEqual(compat.runtime_needs(path), [])

    def test_not_a_program(self):
        self.assertEqual(compat.runtime_needs(self.exe(b"hello", "x.exe")), [])


class GuestScript(unittest.TestCase):
    def setUp(self):
        with open(GUEST, encoding="utf-8") as f:
            self.script = f.read()

    def test_versioned_for_upkeep(self):
        self.assertRegex(self.script, r"(?m)^\$version = '[^']+'")

    def test_defaults_without_arguments(self):
        for name in ("vc-x64", "vc-x86", "dotnet-desktop-8-x64", "netfx3"):
            self.assertIn(f"'{name}'", self.script)

    def test_official_sources_only(self):
        urls = re.findall(r"https://[^\s\"']+", self.script)
        self.assertTrue(urls)
        for url in urls:
            self.assertTrue(url.startswith(("https://aka.ms/", "https://download.microsoft.com/")), url)

    def test_every_name_compat_can_ask_for_is_handled(self):
        for name in ("vc-x64", "vc2013-x86", "vc2005-x64", "directx", "java", "netfx3", "dotnet-desktop-9-x64", "dotnet-8-x86"):
            handled = any(re.match(p, name) for p in (r"^vc-(x64|x86)$", r"^vc(2005|2008|2010|2012|2013)-(x64|x86)$", r"^directx$", r"^java$",
                                                      r"^netfx3$", r"^dotnet-(desktop-)?(\d+)-(x64|x86|arm64)$"))
            self.assertTrue(handled, name)
            self.assertIn(name.split("-")[0].rstrip("0123456789") if name.startswith("vc") else name.split("-")[0],
                          self.script)


if __name__ == "__main__":
    unittest.main()
