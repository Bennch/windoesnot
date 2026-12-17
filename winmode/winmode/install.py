"""Conservative silent-install commands and guest PowerShell construction."""

import re

SILENT_ARGS = {
    "inno": ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"],
    "nsis": ["/S"],
    "burn": ["/quiet", "/norestart"],
    "installshield": ["/s", '/v"/qn"'],
    "squirrel": ["--silent"],
    "advanced": ["/exenoui", "/qn"],
}
SILENT_TYPES = set(SILENT_ARGS) | {"msi", "msix"}


def wait_for(path):
    """PowerShell that waits up to 30 s for a file on the redirected drive,
    which Windows mounts a moment after the session starts."""
    # Even Test-Path says "access denied" while the drive comes up.
    return (f"for ($w=0; $w -lt 30; $w++) {{ try {{ if (Test-Path -LiteralPath {ps_quote(path)} -ErrorAction Stop) {{ break }} }} "
            "catch { }; Start-Sleep -Seconds 1 }; ")


def result(code, detail=""):
    if code in (0, 3010, 1641):
        return {"ok": True, "restart": code in (3010, 1641), "code": code}
    return {"ok": False, "restart": False, "code": code,
            "error": detail.strip()[-500:] or f"Installer exited with code {code}."}


def ps_quote(value):
    return "'" + value.replace("'", "''") + "'"


def machine_script(path, kind):
    """Runs after the session has copied the file to local Windows storage."""
    if kind not in SILENT_TYPES - {"squirrel", "msix"}:
        raise ValueError("unsupported machine installer")
    p = ps_quote(path)
    if kind == "msi":
        # Not $args: that is PowerShell's own variable, and msiexec started
        # without arguments sat on its hidden help box for ever (17.12.2026).
        return ("$ErrorActionPreference='Stop'; $log='C:\\ProgramData\\WinDoesNot\\logs'; "
                "New-Item -ItemType Directory -Force $log | Out-Null; "
                "$logfile=Join-Path $log ('install-'+[guid]::NewGuid().ToString()+'.log'); "
                f"$file={p}; "
                "$msiArgs='/i \"' + $file + '\" /qn /norestart /L*v \"' + $logfile + '\"'; "
                "$p=Start-Process msiexec.exe -ArgumentList $msiArgs -Wait -PassThru; exit $p.ExitCode")
    args = ",".join(ps_quote(a) for a in SILENT_ARGS[kind])
    return ("$ErrorActionPreference='Stop'; "
            f"$p=Start-Process -FilePath {p} -ArgumentList @({args}) -Wait -PassThru; exit $p.ExitCode")


def user_script(path, kind, elevate=False):
    """In the person's session. With elevate the installer starts with
    their administrator token (-Verb RunAs); quiet_elevation_script makes
    that ask nothing while it lasts."""
    if kind == "msix":
        return f"$ErrorActionPreference='Stop'; {wait_for(path)}Add-AppxPackage -Path {ps_quote(path)}; exit 0"
    if kind not in ("inno", "nsis", "squirrel"):
        raise ValueError("unsupported user installer")
    args = ",".join(ps_quote(a) for a in SILENT_ARGS[kind])
    verb = " -Verb RunAs" if elevate else ""
    return ("$ErrorActionPreference='Stop'; " + wait_for(path) +
            f"$p=Start-Process -FilePath {ps_quote(path)} -ArgumentList @({args}){verb} -Wait -PassThru; exit $p.ExitCode")


# Inno Setup and NSIS installers mostly raise themselves to administrator
# from an ordinary manifest, which a silent run in the session can't do (the
# Inno Setup 6 installer ended with code 1 in Windows mode, 17.12.2026). Run
# as SYSTEM instead, a per-user installer (VS Code's, Inno's "lowest") would
# land in SYSTEM's profile. So the installer runs in the person's session
# with their administrator token, and only for that time Windows raises an
# administrator without asking (ConsentPromptBehaviorAdmin 0); the previous
# value is kept in a marker and put back afterwards, also by the next call
# when a run was cut short.
CONSENT_KEY = r"HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
CONSENT_MARKER = r"C:\ProgramData\WinDoesNot\consent-before-install.txt"


def quiet_elevation_script(on):
    # A marker cut off by a hard stop held only NUL bytes (17.12.2026):
    # anything that isn't a number puts back Windows' default, 5.
    restore = (f"if (Test-Path '{CONSENT_MARKER}') {{ "
               f"$t=((Get-Content -Raw '{CONSENT_MARKER}') -replace '[^0-9]',''); "
               "if ($t -match '^[0-5]$') { $old=[int]$t } else { $old=5 }; "
               f"Set-ItemProperty -Path '{CONSENT_KEY}' -Name ConsentPromptBehaviorAdmin -Type DWord "
               f"-Value $old; Remove-Item -Force '{CONSENT_MARKER}' }}; ")
    if not on:
        return "$ErrorActionPreference='Stop'; " + restore + "exit 0"
    return ("$ErrorActionPreference='Stop'; "
            "New-Item -ItemType Directory -Force 'C:\\ProgramData\\WinDoesNot' | Out-Null; "
            f"if (-not (Test-Path '{CONSENT_MARKER}')) {{ "
            f"$v=(Get-ItemProperty -Path '{CONSENT_KEY}' -ErrorAction SilentlyContinue).ConsentPromptBehaviorAdmin; "
            f"if ($null -eq $v) {{ $v=5 }}; Set-Content -Path '{CONSENT_MARKER}' -Value $v }}; "
            f"Set-ItemProperty -Path '{CONSENT_KEY}' -Name ConsentPromptBehaviorAdmin -Type DWord -Value 0; exit 0")


def stage_script(source, target):
    """Copies an installer from the redirected drive to local storage.
    Right after the session starts Windows hasn't mounted that drive yet
    (InitializeDefaultDrives failed and Copy-Item said access denied for
    7-Zip's MSI, 17.12.2026): wait for it and try a few times."""
    return ("$ErrorActionPreference='Stop'; "
            f"$src={ps_quote(source)}; $dst={ps_quote(target)}; "
            "New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null; "
            "for ($i=0; $i -lt 30; $i++) { "
            "try { Copy-Item -LiteralPath $src -Destination $dst -Force; exit 0 } "
            "catch { if ($i -eq 29) { throw }; Start-Sleep -Seconds 1 } }")


def portable_name(info):
    raw = info.get("product") or info.get("description") or re.sub(r"\.exe$", "", info.get("file", ""), flags=re.I)
    name = re.sub(r"[^\w .-]", "", raw, flags=re.UNICODE).strip(" .")
    return name[:80] or "Windows program"


def portable_script(path, name, whole_folder):
    """Copy only an explicitly selected sidecar folder; make a normal .lnk."""
    p, n = ps_quote(path), ps_quote(name)
    source = ("$source=Split-Path -Parent $exe; "
              "Get-ChildItem -LiteralPath $source -Force | Where-Object { "
              "-not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } | "
              "Copy-Item -Destination $dest -Recurse -Force; " if whole_folder else
              "Copy-Item -LiteralPath $exe -Destination $dest -Force; ")
    return ("$ErrorActionPreference='Stop'; " + wait_for(path) +
            f"$exe={p}; $name={n}; "
            "$base=Join-Path $env:LOCALAPPDATA 'Programs\\WinDoesNot'; "
            "$dest=Join-Path $base $name; New-Item -ItemType Directory -Force $dest | Out-Null; "
            + source +
            "$target=Join-Path $dest (Split-Path -Leaf $exe); "
            "$menu=Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs'; "
            "$link=Join-Path $menu ($name+'.lnk'); "
            "$shell=New-Object -ComObject WScript.Shell; $shortcut=$shell.CreateShortcut($link); "
            "$shortcut.TargetPath=$target; $shortcut.WorkingDirectory=$dest; $shortcut.Save(); "
            "Start-Process -FilePath $target; exit 0")


def portable_folder(path, home, shared_roots):
    """A dedicated app directory may travel with its EXE; broad user roots may not."""
    import os
    parent = os.path.realpath(os.path.dirname(path))
    banned = [home, *shared_roots]
    if any(parent == os.path.realpath(x) for x in banned if x):
        return False
    return os.path.basename(parent).lower() not in ("downloads", "desktop", "schreibtisch", "home")
