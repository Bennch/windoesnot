"""Curated Windows application catalog and SYSTEM-side commands."""

import json
import os

from . import install, setup

DATA = os.environ.get("WINDOESNOT_CATALOG", "/usr/share/windoesnot/winmode/catalog.json")
SOURCE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "catalog.json")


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
    if not any(x.get("wingetId") == package_id for x in load()):
        raise ValueError("unknown package")
    command = (f"@('{action}','--id',{install.ps_quote(package_id)},'-e','--silent'"
               + (",'--scope','machine'" if machine and action == "install" else "")
               + ",'--accept-source-agreements','--disable-interactivity'"
               + (",'--accept-package-agreements'" if action == "install" else "") + ")")
    return ("$ErrorActionPreference='Stop'; "
            "$app=Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | Sort-Object Version -Descending | Select-Object -First 1; "
            "if (-not $app) { throw 'App Installer is missing' }; "
            "$exe=Join-Path $app.InstallLocation 'winget.exe'; "
            f"$wingetArgs={command}; & $exe @wingetArgs 2>&1 | Out-String; exit $LASTEXITCODE")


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
    return ("$ids=(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Office\\ClickToRun\\Configuration' "
            "-ErrorAction SilentlyContinue).ProductReleaseIds; "
            "$app=Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | Sort-Object Version -Descending | Select-Object -First 1; "
            "$list=''; if ($app) { $exe=Join-Path $app.InstallLocation 'winget.exe'; "
            "$list=(& $exe list --accept-source-agreements 2>&1 | Out-String) }; "
            "@{office=$ids;winget=$list} | ConvertTo-Json -Compress")
