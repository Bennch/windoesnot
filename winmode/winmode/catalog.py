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
        if (row.get("source") == "odt" and row.get("product") not in setup.CATALOG_OFFICE_PRODUCTS) or (
                row.get("source") == "winget" and not isinstance(row.get("wingetId"), str)):
            raise ValueError("invalid catalog item")
    return rows


def get(item_id):
    return next((x for x in load() if x["id"] == item_id), None)


def office_xml(product, language, remove=False):
    if product not in setup.CATALOG_OFFICE_PRODUCTS:
        raise ValueError("unknown Office product")
    if not remove:
        return setup.office_config(product, language)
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


def status_script():
    return ("$ids=(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Office\\ClickToRun\\Configuration' "
            "-ErrorAction SilentlyContinue).ProductReleaseIds; "
            "$app=Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | Sort-Object Version -Descending | Select-Object -First 1; "
            "$list=''; if ($app) { $exe=Join-Path $app.InstallLocation 'winget.exe'; "
            "$list=(& $exe list --accept-source-agreements 2>&1 | Out-String) }; "
            "@{office=$ids;winget=$list} | ConvertTo-Json -Compress")
