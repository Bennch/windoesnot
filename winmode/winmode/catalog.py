"""Curated Windows application catalog and SYSTEM-side commands."""

import json
import os
import re
from urllib.parse import urlsplit

from . import install, setup

DATA = os.environ.get("WINDOESNOT_CATALOG", "/usr/share/windoesnot/winmode/catalog.json")
SOURCE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "catalog.json")
INDEX_DATA = "/usr/share/windoesnot/winmode/winget-index.json"
INDEX_REFRESHED = "/var/lib/windoesnot/winmode/winget-index.json"
INDEX_SOURCE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "winget-index.json")


def winget_known(package_id):
    """Only exact IDs from the shipped source index may reach PowerShell."""
    if not isinstance(package_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}", package_id):
        return False
    # The weekly refresh (winget_index.REFRESHED, root-owned) wins over the ISO snapshot.
    path = next((p for p in (INDEX_REFRESHED, INDEX_DATA) if os.path.isfile(p)), INDEX_SOURCE)
    try:
        with open(path, encoding="utf-8") as f:
            return any(row.get("id") == package_id for row in json.load(f))
    except (OSError, ValueError, TypeError):
        return False


def load(path=None):
    with open(path or (DATA if os.path.isfile(DATA) else SOURCE), encoding="utf-8") as f:
        rows = json.load(f)
    if not isinstance(rows, list) or len({x.get("id") for x in rows}) != len(rows):
        raise ValueError("invalid catalog")
    for row in rows:
        if row.get("source") == "odt":
            sources = row.get("sources")
            if (not isinstance(sources, list) or not sources or len(set(sources)) != len(sources)
                    or any(source not in ("odt", "img") for source in sources)
                    or ("img" in sources) != bool(row.get("img"))
                    or not isinstance(row.get("version"), str)):
                raise ValueError("invalid Office sources")
            if row.get("img") and row["img"] != row.get("product"):
                raise ValueError("invalid Office image")
        if (row.get("source") == "odt" and row.get("product") not in setup.CATALOG_OFFICE_PRODUCTS) or (
                row.get("source") == "winget" and not isinstance(row.get("wingetId"), str)):
            raise ValueError("invalid catalog item")
        if row.get("source") == "download":
            url = row.get("url", "")
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or not re.fullmatch(r"[a-z0-9.-]+", parsed.hostname)
                    or row.get("installer") not in (*install.SILENT_TYPES, "metaquotes")
                    or (row.get("installer") == "metaquotes" and not row.get("installed_exe"))
                    or (row.get("installed_exe") and not re.fullmatch(r"[A-Za-z]:\\[^\r\n]+\.exe", row["installed_exe"]))
                    or (row.get("sha256") and not re.fullmatch(r"[a-fA-F0-9]{64}", row["sha256"]))):
                raise ValueError("invalid download source")
        elif row.get("source") not in ("odt", "winget"):
            raise ValueError("unknown catalog source")
    return rows


def get(item_id):
    return next((x for x in load() if x["id"] == item_id), None)


def office_xml(product, language, remove=False, source_path=None):
    if product not in setup.CATALOG_OFFICE_PRODUCTS:
        raise ValueError("unknown Office product")
    if not remove:
        return setup.office_config(product, language, source_path=source_path)
    return ("<Configuration>\n  <Remove>\n"
            f'    <Product ID="{product}"/>\n'
            "  </Remove>\n  <Display Level=\"None\" AcceptEULA=\"TRUE\"/>\n</Configuration>\n")


def winget_script(package_id, action, machine=True):
    if action not in ("install", "uninstall"):
        raise ValueError("bad action")
    if not any(x.get("wingetId") == package_id for x in load()) and not winget_known(package_id):
        raise ValueError("unknown package")
    command = (f"@('{action}','--id',{install.ps_quote(package_id)},'-e','--silent'"
               + ",'--source','winget'"
               + (",'--scope','machine'" if machine and action == "install" else "")
               + ",'--accept-source-agreements','--disable-interactivity'"
               + (",'--accept-package-agreements'" if action == "install" else "") + ")")
    return ("$ErrorActionPreference='Stop'; " + ensure_winget_script() +
            f"$wingetArgs={command}; & $exe @wingetArgs 2>&1 | Out-String; exit $LASTEXITCODE")


def ensure_winget_script():
    """Install the current App Installer on an old Windows 10, only when winget.exe is absent.

    Repair-WinGetPackageManager needs PowerShell 7, which Windows doesn't have; provisioning
    Microsoft's published bundle with its dependencies works from the guest agent (SYSTEM)."""
    find = ("$app=Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | "
            "Where-Object { Test-Path (Join-Path $_.InstallLocation 'winget.exe') } | "
            "Sort-Object Version -Descending | Select-Object -First 1; ")
    return (find +
            "if (-not $app) { "
            "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; "
            "$d=Join-Path $env:ProgramData 'WinDoesNot\\winget'; New-Item -ItemType Directory -Force $d | Out-Null; "
            "$base='https://github.com/microsoft/winget-cli/releases/latest/download/'; "
            "$bundle=Join-Path $d 'Microsoft.DesktopAppInstaller_8wekyb3d8bbwe.msixbundle'; "
            "$zip=Join-Path $d 'DesktopAppInstaller_Dependencies.zip'; "
            "foreach($f in $bundle,$zip){ Invoke-WebRequest -UseBasicParsing ($base + (Split-Path $f -Leaf)) -OutFile $f }; "
            "Expand-Archive -Force $zip (Join-Path $d 'deps'); "
            "$deps=@(Get-ChildItem (Join-Path $d 'deps\\x64') -Filter *.appx | ForEach-Object FullName); "
            "Add-AppxProvisionedPackage -Online -PackagePath $bundle -DependencyPackagePath $deps -SkipLicense | Out-Null; "
            "Remove-Item -LiteralPath $d -Recurse -Force; "
            + find + "}; "
            "if (-not $app) { throw 'winget is missing after App Installer repair' }; "
            "$exe=Join-Path $app.InstallLocation 'winget.exe'; ")


def download_script(item_id):
    """Fetch one curated manufacturer's installer inside Windows and remove it."""
    row = get(item_id)
    if not row or row.get("source") != "download":
        raise ValueError("unknown download")
    suffix = ".msi" if row["installer"] == "msi" else ".exe"
    path = rf"C:\ProgramData\WinDoesNot\Downloads\{item_id}{suffix}"
    digest = row.get("sha256", "")
    if row["installer"] == "metaquotes":
        launch = (f"$p=Start-Process -FilePath {install.ps_quote(path)} -ArgumentList '/auto' -Wait -PassThru; "
                  f"if (-not (Test-Path -LiteralPath {install.ps_quote(row['installed_exe'])})) "
                  "{ throw 'MetaTrader terminal missing after setup' }; $code=0; ")
    elif row["installer"] == "msi":
        launch = (f"$msiArgs='/i \"{path}\" /qn /norestart'; "
                  "$p=Start-Process msiexec.exe -ArgumentList $msiArgs -Wait -PassThru; $code=$p.ExitCode; ")
    else:
        args = ",".join(install.ps_quote(arg) for arg in install.SILENT_ARGS[row["installer"]])
        launch = (f"$p=Start-Process -FilePath {install.ps_quote(path)} -ArgumentList @({args}) "
                  "-Wait -PassThru; $code=$p.ExitCode; ")
    return ("$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; "
            f"$url={install.ps_quote(row['url'])}; $file={install.ps_quote(path)}; "
            "New-Item -ItemType Directory -Force (Split-Path $file) | Out-Null; "
            "try { "
            "try { Import-Module BitsTransfer -ErrorAction Stop; Start-BitsTransfer -Source $url -Destination $file -ErrorAction Stop } "
            "catch { Remove-Item $file -Force -ErrorAction SilentlyContinue; Invoke-WebRequest -UseBasicParsing $url -OutFile $file -ErrorAction Stop }; "
            "if ((Get-Item $file).Length -lt 100000) { throw 'download too small' }; "
            + (f"if ((Get-FileHash $file -Algorithm SHA256).Hash -ne '{digest.upper()}') {{ throw 'SHA-256 mismatch' }}; " if digest else "")
            + "if ((Get-AuthenticodeSignature $file).Status -ne 'Valid') { throw 'installer signature invalid' }; "
            + launch + " } catch { Write-Output $_.Exception.Message; $code=1 } "
            "finally { Remove-Item $file -Force -ErrorAction SilentlyContinue }; exit $code")


def download_uninstall_script(item_id):
    row = get(item_id)
    if not row or row.get("source") != "download":
        raise ValueError("unknown download")
    name = install.ps_quote(row["name"])
    return ("$ErrorActionPreference='Stop'; "
            "$app=Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | Sort-Object Version -Descending | Select-Object -First 1; "
            "if (-not $app) { throw 'App Installer is missing' }; "
            "$exe=Join-Path $app.InstallLocation 'winget.exe'; "
            f"& $exe uninstall --name {name} --exact --source winget --silent --disable-interactivity 2>&1 | Out-String; exit $LASTEXITCODE")


def office_script(remove=False):
    cmd = "remove" if remove else "configure"
    return ("$ErrorActionPreference='Stop'; $d='C:\\ProgramData\\WinDoesNot\\odt'; "
            "New-Item -ItemType Directory -Force $d | Out-Null; "
            "$setup=Join-Path $d 'setup.exe'; "
            "if (-not (Test-Path $setup)) { Invoke-WebRequest -UseBasicParsing "
            "'https://officecdn.microsoft.com/pr/wsus/setup.exe' -OutFile $setup }; "
            "$sig=Get-AuthenticodeSignature $setup; "
            "if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike '*O=Microsoft Corporation*') "
            "{ throw 'ODT signature invalid' }; "
            f"$p=Start-Process $setup -ArgumentList '/configure', (Join-Path $d '{cmd}.xml') "
            "-WorkingDirectory $d -Wait -PassThru; exit $p.ExitCode")


IMAGE_CDN = "https://officecdn.microsoft.com/db/492350f6-3a01-4f97-b9c0-c7c6ddf67d60/media"


def image_language(language):
    requested = language.lower()
    return requested if requested in setup.OFFICE_LANGUAGES else "en-us"


def office_image_script(product, language):
    if product not in setup.CATALOG_OFFICE_PRODUCTS:
        raise ValueError("unknown Office product")
    url = f"{IMAGE_CDN}/{image_language(language)}/{product}.img"
    return ("$ErrorActionPreference='Stop'; $d='C:\\ProgramData\\WinDoesNot\\Office'; "
            "New-Item -ItemType Directory -Force $d | Out-Null; "
            f"$image=Join-Path $d '{product}.img'; $url='{url}'; $mounted=$false; $result=0; "
            "try { "
            "Import-Module BitsTransfer -ErrorAction SilentlyContinue; "
            "try { Start-BitsTransfer -Source $url -Destination $image -ErrorAction Stop } "
            "catch { Remove-Item $image -Force -ErrorAction SilentlyContinue; "
            "Invoke-WebRequest -UseBasicParsing $url -OutFile $image -ErrorAction Stop }; "
            "$disk=Mount-DiskImage -ImagePath $image -PassThru -ErrorAction Stop; $mounted=$true; "
            "$volume=$disk | Get-Volume | Where-Object DriveLetter | Select-Object -First 1; "
            "if (-not $volume) { throw 'Office image has no drive letter' }; "
            "$root=$volume.DriveLetter + ':\\'; $setup=Join-Path $root 'setup.exe'; "
            "if (-not (Test-Path $setup)) { throw 'Office image has no setup.exe' }; "
            "$template=Join-Path $d 'configure-image-template.xml'; "
            "$config=Join-Path $d 'configure-image.xml'; "
            "$xml=(Get-Content -Raw $template).Replace('__SOURCE_PATH__',$root); "
            "Set-Content -Path $config -Value $xml -Encoding UTF8; "
            "$p=Start-Process $setup -ArgumentList '/configure', $config -WorkingDirectory $root -Wait -PassThru; "
            "if ($p.ExitCode -ne 0) { throw ('Office setup exit code: ' + $p.ExitCode) } "
            "} catch { Write-Output $_.Exception.Message; $result=1 } "
            "finally { if ($mounted) { try { Dismount-DiskImage -ImagePath $image -ErrorAction Stop } "
            "catch { Write-Output $_.Exception.Message; $result=1 } }; "
            "Remove-Item $image -Force -ErrorAction SilentlyContinue; "
            "Remove-Item (Join-Path $d 'configure-image.xml') -Force -ErrorAction SilentlyContinue }; "
            "exit $result")


def status_script():
    direct = "".join(f"if (Test-Path -LiteralPath {install.ps_quote(row['installed_exe'])}) "
                     f"{{ $direct += {install.ps_quote(row['id'])} }}; "
                     for row in load() if row.get("source") == "download" and row.get("installed_exe"))
    return ("$ids=(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Office\\ClickToRun\\Configuration' "
            "-ErrorAction SilentlyContinue).ProductReleaseIds; "
            "$direct=@(); " + direct +
            "$app=Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | Sort-Object Version -Descending | Select-Object -First 1; "
            "$list=''; if ($app) { $exe=Join-Path $app.InstallLocation 'winget.exe'; "
            "if (Test-Path $exe) { $list=(& $exe list --source winget --accept-source-agreements 2>&1 | Out-String) } }; "
            "@{office=$ids;winget=$list;direct=$direct} | ConvertTo-Json -Compress")
