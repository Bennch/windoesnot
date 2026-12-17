# Port from Wild OS 36397e8 (GPLv3); WinDoesNot names and paths adapted.
"""What a Windows program is, and where it should run (brief section 7).

identify() reads a program without running it: SHA-256, the names in its
version information, its Authenticode signer when osslsigncode can check
the signature, and for .msix packages the manifest. lookup() finds it in the
compatibility database (/usr/share/windoesnot/compat/*.json, format below), and
decide() turns that into what wild-run does.

Database format (format 1):
  {"format": 1, "entries": [{
      "id": "teams", "name": "Microsoft Teams",
      "match": {"sha256": [...], "signer": [...], "product": [...], "words": [...]},
      "engine": "windows-mode" | "native" | "unsupported",
      "alternative": {"storeId": "...", "webApp": "https://...", "text": "..."},
      "reason": "shown when unsupported",
      "calls": true}]}
signer and product match whole names, case aside; words match anywhere in
the file name, product, company, description or signer. The most specific
match wins: SHA-256, then signer with product, then product, then signer,
then words.
"""

import glob
import hashlib
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import zipfile
import xml.etree.ElementTree as ET

DB_DIR = os.environ.get("WINDOESNOT_COMPAT_DIR", "/usr/share/windoesnot/compat")
ENGINES = ("windows-mode", "native", "unsupported")


def load_db(directory=None):
    entries = []
    for path in sorted(glob.glob(os.path.join(directory or DB_DIR, "*.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("format") != 1:
            continue
        for e in data.get("entries", []):
            if isinstance(e, dict) and e.get("engine") in ENGINES and isinstance(e.get("match"), dict):
                entries.append(e)
    return entries


def _rva_to_offset(sections, rva):
    for va, size, raw in sections:
        if va <= rva < va + size:
            return rva - va + raw
    return None


def version_info(data):
    """The StringFileInfo names from a PE file's version resource:
    ProductName, CompanyName, FileDescription, ProductVersion."""
    try:
        if data[:2] != b"MZ":
            return None
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            return None
        nsec = struct.unpack_from("<H", data, pe + 6)[0]
        opt_size = struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        dirs = opt + (96 if magic == 0x10B else 112)
        res_rva = struct.unpack_from("<I", data, dirs + 2 * 8)[0]
        sections = []
        for i in range(nsec):
            s = opt + opt_size + i * 40
            vsize, va, rawsize, raw = struct.unpack_from("<IIII", data, s + 8)
            sections.append((va, max(vsize, rawsize), raw))
        base = _rva_to_offset(sections, res_rva)
        if base is None:
            return {}

        def entries(off):
            named, ids = struct.unpack_from("<HH", data, off + 12)
            for i in range(named + ids):
                name, target = struct.unpack_from("<II", data, off + 16 + i * 8)
                yield name, target

        for name, target in entries(base):
            if name == 16 and target & 0x80000000:
                lvl2 = base + (target & 0x7FFFFFFF)
                for _, t2 in entries(lvl2):
                    lvl3 = base + (t2 & 0x7FFFFFFF)
                    for _, t3 in entries(lvl3):
                        rva, size = struct.unpack_from("<II", data, base + t3)
                        off = _rva_to_offset(sections, rva)
                        if off is not None:
                            return _strings(data[off:off + size])
        return {}
    except (struct.error, IndexError):
        return None


def _strings(block):
    """Name and value pairs from a VS_VERSIONINFO block. The layout is a tree
    of UTF-16 keys padded to 4 bytes; reading every key followed by its
    value text is enough for the StringFileInfo entries."""
    text = block.decode("utf-16-le", "ignore")
    out = {}
    for key in ("ProductName", "CompanyName", "FileDescription", "ProductVersion", "FileVersion", "OriginalFilename"):
        m = re.search(key + r"\x00+([^\x00]+)", text)
        if m:
            out[key] = m.group(1).strip()
    return out


def msix_info(path):
    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("AppxManifest.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError):
        return {}
    out = {}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "Identity":
            out["CompanyName"] = re.sub(r"^CN=([^,]+).*$", r"\1", el.get("Publisher", ""))
            out["ProductVersion"] = el.get("Version", "")
        elif tag == "DisplayName" and el.text and "ProductName" not in out:
            out["ProductName"] = el.text.strip()
    return out


def signer(path):
    """The Authenticode signer, only when the signature checks out against
    the trusted certificate authorities (as App Bridge does)."""
    tool = shutil.which("osslsigncode")
    if not tool:
        return None
    args = [tool, "verify", "-in", path]
    if os.path.exists("/etc/ssl/certs/ca-certificates.crt"):
        args += ["-CAfile", "/etc/ssl/certs/ca-certificates.crt"]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0 or "Signature verification: ok" not in p.stdout:
        return None
    start = p.stdout.find("Signer's certificate:")
    m = re.search(r"Subject:.*?/CN=([^/\n]+)", p.stdout[max(start, 0):])
    return re.sub(r"\\(?=.)", "", m.group(1).strip()) if m else None


def installer_type(data, names, filename):
    """Use PE sections and vendor markers, never a generic 'setup' filename
    alone to choose a silent command line."""
    lower = filename.lower()
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "msi", False
    if lower.endswith((".msix", ".appx", ".msixbundle", ".appxbundle")):
        return "msix", False
    if data[:2] != b"MZ":
        return None, False
    try:
        pe = struct.unpack_from("<I", data, 0x3c)[0]
        count = struct.unpack_from("<H", data, pe + 6)[0]
        opt = pe + 24
        size = struct.unpack_from("<H", data, pe + 20)[0]
        sections = [bytes(data[opt + size + i * 40:opt + size + i * 40 + 8]).rstrip(b"\0").lower()
                    for i in range(min(count, 96))]
        # A PE overlay may hold the installer payload. Sample both ends without
        # converting a multi-gigabyte download to bytes.
        sample = bytes(data[:min(len(data), 2 * 1024 * 1024)])
        if len(data) > 2 * 1024 * 1024:
            sample += bytes(data[-2 * 1024 * 1024:])
        marker = sample.lower()
        if b".wixburn" in sections:
            return "burn", False
        if b"inno setup" in marker or b"inno setup".decode().encode("utf-16-le") in marker:
            return "inno", False
        if (b"nullsoft install system" in marker or b"nsis error" in marker
                or "nullsoft install system".encode("utf-16-le") in marker):
            return "nsis", False
        if b"advanced installer" in marker and b"installer" in marker:
            return "advanced", False
        if b"installshield" in marker and (b"setup launcher" in marker or b"installshield setup" in marker):
            return "installshield", False
        desc = " ".join(str(names.get(k, "")) for k in ("ProductName", "FileDescription", "OriginalFilename")).lower()
        if lower == "update.exe" and ("squirrel" in desc or b"squirrel" in marker):
            return "squirrel", False
        # Squirrel's Setup.exe stub (GitHub Desktop, Discord, Slack ...)
        # keeps its strings in UTF-16 and unpacks to SquirrelTemp; Velopack,
        # its successor, takes the same --silent (17.12.2026: GitHub Desktop
        # went unrecognised and opened its window).
        if any(m.encode("utf-16-le") in marker for m in ("squirreltemp", "squirrel_temp", "squirrelsetup.log")):
            return "squirrel", False
        if b"velopack" in marker or "velopack".encode("utf-16-le") in marker:
            return "squirrel", False
        if b"7-zip sfx" in marker or b"7zs.sfx" in marker:
            return "7zip-sfx", False
        subsystem = struct.unpack_from("<H", data, opt + 68)[0]
        portable = (subsystem == 2 and bool(names.get("ProductName") or names.get("FileDescription"))
                    and not re.search(r"\b(setup|install|installer|uninstall|update)\b", lower + " " + desc))
        return None, bool(portable)
    except (struct.error, IndexError):
        return None, False


def requires_admin(data):
    """A manifest's explicit elevation request chooses the machine path."""
    sample = bytes(data[:min(len(data), 2 * 1024 * 1024)])
    if len(data) > 2 * 1024 * 1024:
        sample += bytes(data[-2 * 1024 * 1024:])
    return (b"requireadministrator" in sample.lower() or
            "requireAdministrator".encode("utf-16-le") in sample)


# The Visual C++ runtimes a program imports, by the year of their redistributable.
VC_DLLS = {
    "vcruntime140.dll": "vc", "vcruntime140_1.dll": "vc", "msvcp140.dll": "vc", "msvcp140_1.dll": "vc",
    "msvcp140_2.dll": "vc", "concrt140.dll": "vc", "vccorlib140.dll": "vc", "mfc140.dll": "vc", "mfc140u.dll": "vc",
    "msvcr120.dll": "vc2013", "msvcp120.dll": "vc2013", "mfc120u.dll": "vc2013",
    "msvcr110.dll": "vc2012", "msvcp110.dll": "vc2012",
    "msvcr100.dll": "vc2010", "msvcp100.dll": "vc2010", "mfc100u.dll": "vc2010",
    "msvcr90.dll": "vc2008", "msvcp90.dll": "vc2008", "mfc90u.dll": "vc2008",
    "msvcr80.dll": "vc2005", "msvcp80.dll": "vc2005", "mfc80u.dll": "vc2005",
}
# DirectX 9-11 extras Windows doesn't bring (the June 2010 redistributable).
DIRECTX_DLL = re.compile(r"(d3dx9_\d+|d3dx10(_\d+)?|d3dx11_\d+|d3dcompiler_(3\d|4[0-3])|xinput1_[123]|xaudio2_[0-7]|x3daudio1_\d|xapofx1_\d)\.dll")
MACHINES = {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}
# A .NET runtimeconfig: the shared frameworks it runs on (framework-dependent
# apps, single-file ones too, which carry it inside the .exe).
FRAMEWORK = re.compile(rb'"name"\s*:\s*"Microsoft\.(WindowsDesktop|NETCore|AspNetCore)\.App"\s*,\s*"version"\s*:\s*"(\d+)\.')


def _pe(data):
    """Machine, sections, data directories of a PE file, or None."""
    if data[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return None
    machine, nsec = struct.unpack_from("<HH", data, pe + 4)
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    dirs = opt + (96 if magic == 0x10B else 112)
    count = struct.unpack_from("<I", data, dirs - 4)[0]
    directories = [struct.unpack_from("<II", data, dirs + i * 8) for i in range(min(count, 16))]
    sections = []
    for i in range(nsec):
        s = opt + opt_size + i * 40
        vsize, va, rawsize, raw = struct.unpack_from("<IIII", data, s + 8)
        sections.append((va, max(vsize, rawsize), raw))
    return MACHINES.get(machine, "x64"), sections, directories


def _cstring(data, off, limit=260):
    end = data.find(b"\0", off, off + limit)
    return bytes(data[off:end if end >= 0 else off + limit]).decode("ascii", "replace")


def imported_dlls(data):
    """The DLL names a PE file imports, lower case."""
    pe = _pe(data)
    if not pe or len(pe[2]) < 2:
        return []
    _, sections, dirs = pe
    off = _rva_to_offset(sections, dirs[1][0]) if dirs[1][0] else None
    names = []
    while off is not None and off + 20 <= len(data) and len(names) < 512:
        name_rva = struct.unpack_from("<I", data, off + 12)[0]
        if not name_rva:
            break
        name_off = _rva_to_offset(sections, name_rva)
        if name_off is not None:
            names.append(_cstring(data, name_off).lower())
        off += 20
    return names


def clr_version(data):
    """The runtime a .NET assembly was built for ("v2.0.50727",
    "v4.0.30319"), or "" for native code."""
    pe = _pe(data)
    if not pe or len(pe[2]) < 15 or not pe[2][14][0]:
        return ""
    _, sections, dirs = pe
    cor = _rva_to_offset(sections, dirs[14][0])
    if cor is None:
        return ""
    meta = _rva_to_offset(sections, struct.unpack_from("<I", data, cor + 8)[0])
    if meta is None or data[meta:meta + 4] != b"BSJB":
        return ""
    length = struct.unpack_from("<I", data, meta + 12)[0]
    return _cstring(data, meta + 16, min(length, 64))


def runtime_needs(path):
    """The runtimes (guest/runtimes.ps1 names) a Windows program needs to
    start: the Visual C++ redistributable it imports unless it carries the
    DLL itself, the .NET it runs on unless it brings its own, .NET Framework
    3.5 for a program built for .NET 2.0-3.5 that does not allow 4.x."""
    try:
        with open(path, "rb") as f:
            try:
                data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            except ValueError:
                return []
            pe = _pe(data)
            if not pe:
                return []
            arch = pe[0]
            folder = os.path.dirname(path)
            beside = {n.lower() for n in os.listdir(folder)} if folder and os.path.isdir(folder) else set()
            needs = []
            for dll in imported_dlls(data):
                year = VC_DLLS.get(dll)
                if year and dll not in beside:
                    name = f"{year}-{'x64' if arch == 'arm64' else arch}"
                    if name not in needs:
                        needs.append(name)
                elif DIRECTX_DLL.fullmatch(dll) and dll not in beside and "directx" not in needs:
                    needs.append("directx")
            stem = os.path.splitext(path)[0]
            config = stem + ".runtimeconfig.json"
            blob = b""
            if os.path.isfile(config):
                with open(config, "rb") as c:
                    blob = c.read(65536)
            elif len(data) > 64 and data.find(b'"runtimeOptions"') >= 0:
                start = data.find(b'"runtimeOptions"')
                blob = bytes(data[max(0, start - 16):start + 4096])
            if blob and b'"includedFrameworks"' not in blob:
                for kind, major in FRAMEWORK.findall(blob):
                    name = ("dotnet-desktop-" if kind == b"WindowsDesktop" else "dotnet-") + f"{int(major)}-{arch}"
                    if name not in needs:
                        needs.append(name)
            # A Java program in an .exe wrapper that looks for an installed
            # Java (launch4j, WinRun4J, exe4j), unless it carries its own.
            if (data.find(b"launch4j") >= 0 or data.find(b"WinRun4J") >= 0 or data.find(b"exe4j") >= 0) \
                    and not {"jre", "runtime", "jdk"} & beside:
                needs.append("java")
            # The Desktop Runtime brings the .NET Runtime of its version along.
            needs = [n for n in needs if not (n.startswith("dotnet-") and not n.startswith("dotnet-desktop-")
                                              and "dotnet-desktop-" + n[len("dotnet-"):] in needs)]
            version = clr_version(data)
            if version.startswith(("v2.", "v1.")):
                allowed = ""
                if os.path.isfile(path + ".config"):
                    with open(path + ".config", encoding="utf-8", errors="replace") as c:
                        allowed = c.read(65536)
                if 'version="v4' not in allowed:
                    needs.append("netfx3")
            return needs
    except (OSError, struct.error, IndexError, ValueError):
        return []


def identify(path, check_signature=True):
    # Mapped rather than read: an installer can be gigabytes, and reading
    # it all into memory first kept App Bridge waiting on a slow PC until it
    # gave up and said Windows mode wasn't set up.
    with open(path, "rb") as f:
        try:
            data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        except ValueError:
            data = b""
    info = {"file": os.path.basename(path), "sha256": hashlib.sha256(data).hexdigest(), "kind": "unknown"}
    lower = path.lower()
    if lower.endswith((".msix", ".appx", ".msixbundle", ".appxbundle")):
        info["kind"] = "msix"
        names = msix_info(path)
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        info["kind"] = "msi"
        names = {}
    else:
        names = version_info(data)
        info["kind"] = "exe" if names is not None else "not-windows"
        names = names or {}
    info["product"] = names.get("ProductName", "")
    info["company"] = names.get("CompanyName", "")
    info["description"] = names.get("FileDescription", "")
    info["version"] = names.get("ProductVersion", "")
    info["signer"] = signer(path) if check_signature and info["kind"] in ("exe", "msi") else None
    info["installer"], info["portable"] = installer_type(data, names, info["file"])
    info["requires_admin"] = requires_admin(data) if info["kind"] == "exe" else False
    return info


def lookup(info, entries):
    def norm(s):
        return (s or "").strip().lower()

    hay = "\n".join(norm(info.get(k)) for k in ("file", "product", "company", "description", "signer"))
    best, best_score = None, 0
    for e in entries:
        m = e["match"]
        score = 0
        if info.get("sha256") and info["sha256"].lower() in [norm(x) for x in m.get("sha256", [])]:
            score = 50
        else:
            signer_ok = bool(info.get("signer")) and norm(info["signer"]) in [norm(x) for x in m.get("signer", [])]
            product_ok = bool(info.get("product")) and norm(info["product"]) in [norm(x) for x in m.get("product", [])]
            if signer_ok and product_ok:
                score = 40
            elif product_ok:
                score = 30
            elif signer_ok:
                score = 20
            elif any(norm(w) and norm(w) in hay for w in m.get("words", [])):
                score = 10
        if score > best_score:
            best, best_score = e, score
    return best


def decide(info, entry, host):
    """What wild-run does with a program. host: {"memory": bytes, "edition":
    "home"|"pro"|None, "installed": bool, "state": the agent's state}.

    action is one of:
      not-windows   it isn't a Windows program at all
      native        offer the WinDoesNot version first, Windows mode second
      unsupported   explain why (reason)
      home          Windows 11 Home: upgrade to Pro, or the native
                    alternative and Office on the web (board 9.2)
      cannot        this PC can't have Windows mode (too little memory)
      setup         Windows mode first needs setting up (board 9.1)
      windows-mode  run it in Windows mode

    windows is what Windows mode could do with it, whatever action is
    recommended: home, cannot, setup or windows-mode.
    """
    out = {"engine": entry["engine"] if entry else "windows-mode", "entry": entry.get("id") if entry else None,
           "name": (entry or {}).get("name") or info.get("product") or info.get("file"),
           "alternative": (entry or {}).get("alternative"), "reason": (entry or {}).get("reason"),
           "calls": bool((entry or {}).get("calls"))}
    # What Windows mode itself could do with it, whatever is recommended. A
    # program with a WinDoesNot version still offers Windows mode as the second
    # choice, and that choice used to read as "set up Windows mode first" on
    # PCs where it was set up and running.
    if host.get("edition") == "home":
        windows = "home"
    # WinDoesNot gives Windows 4 GB at least (system.py set_memory); a 6 GB
    # PC (about 5.7 GiB usable) runs it. Wild OS asked for 8 GB here.
    elif host.get("memory", 0) and host["memory"] < 5.5 * 1024 ** 3:
        windows = "cannot"
    elif not host.get("installed") or host.get("state") not in ("ready", "", "unknown"):
        # A state that couldn't be read (Windows mode busy on a slow PC)
        # is not "not set up": Windows mode itself says if it can't run it.
        windows = "setup"
    else:
        windows = "windows-mode"
    out["windows"] = windows
    if info.get("kind") == "not-windows":
        out["action"] = "not-windows"
    elif out["engine"] in ("native", "unsupported"):
        out["action"] = out["engine"]
    else:
        out["action"] = windows
    if windows == "cannot" and not out.get("reason"):
        out["reason"] = "Windows mode needs at least 6 GB of memory, and this PC has less."
    return out
