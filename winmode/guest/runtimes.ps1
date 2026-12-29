# WinDoesNot Windows mode: the runtimes Windows programs expect but Windows
# does not bring. Without arguments (setup, and upkeep in a Windows set up
# before this existed) it installs what most programs need: Visual C++
# 2015-2022 for 64 and 32 bit, the .NET 8 Desktop Runtime and .NET Framework
# 3.5. With -Need it installs exactly the ones named, as found in a program
# about to be opened (compat.runtime_needs on the host). Each is skipped when
# it is there already. Runs elevated (setup, or SYSTEM through the guest agent).
#
# Names: vc-x64, vc-x86 (2015-2022), vc2013/2012/2010/2008/2005-x64/x86,
# netfx3, directx (the DirectX 9-11 extras of June 2010), java (a JRE for
# programs wrapped in an .exe by launch4j and the like),
# dotnet-desktop-<major>-<arch>, dotnet-<major>-<arch>.
param([string]$Need = '')
$version = '4'
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$dir = 'C:\ProgramData\WinDoesNot\Runtimes'
New-Item -ItemType Directory -Force $dir | Out-Null

$wanted = if ($Need) { $Need -split '[,\s]+' | Where-Object { $_ } } else {
    @('vc-x64', 'vc-x86', 'dotnet-desktop-8-x64', 'netfx3')
}

function Fetch($url, $name) {
    $file = Join-Path $dir $name
    try { Import-Module BitsTransfer -ErrorAction Stop; Start-BitsTransfer -Source $url -Destination $file -ErrorAction Stop }
    catch { Invoke-WebRequest -UseBasicParsing $url -OutFile $file }
    return $file
}

function Run($file, $arguments) {
    $p = Start-Process $file -ArgumentList $arguments -Wait -PassThru
    Remove-Item $file -Force -ErrorAction SilentlyContinue
    # 3010: installed, a restart finishes it; 1638: a newer one is there.
    if ($p.ExitCode -notin 0, 3010, 1638) { throw "$([IO.Path]::GetFileName($file)) exit code $($p.ExitCode)" }
}

function Has-Vc($arch) {
    $key = if ($arch -eq 'x86') { 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\X86' }
           else { 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64' }
    $v = Get-ItemProperty $key -ErrorAction SilentlyContinue
    return [bool]($v -and $v.Installed -eq 1)
}

function Has-OldVc($year, $arch) {
    if ($year -in '2005', '2008') {
        # These live side by side in WinSxS, not in System32.
        $crt = @{ '2005' = 'vc80.crt'; '2008' = 'vc90.crt' }[$year]
        $prefix = if ($arch -eq 'x86') { 'x86' } else { 'amd64' }
        return [bool](Get-ChildItem "$env:WINDIR\WinSxS" -Directory -Filter "${prefix}_microsoft.${crt}_*" -ErrorAction SilentlyContinue)
    }
    $dll = @{ '2013' = 'msvcr120.dll'; '2012' = 'msvcr110.dll'; '2010' = 'msvcr100.dll' }[$year]
    $sys = if ($arch -eq 'x86') { "$env:WINDIR\SysWOW64" } else { "$env:WINDIR\System32" }
    return Test-Path (Join-Path $sys $dll)
}

function Has-Dotnet($kind, $major, $arch) {
    $root = if ($arch -eq 'x86') { "${env:ProgramFiles(x86)}\dotnet" } else { "$env:ProgramFiles\dotnet" }
    $shared = if ($kind -eq 'desktop') { 'Microsoft.WindowsDesktop.App' } else { 'Microsoft.NETCore.App' }
    return [bool](Get-ChildItem (Join-Path $root "shared\$shared") -Directory -Filter "$major.*" -ErrorAction SilentlyContinue)
}

function Winget($id) {
    $app = Get-AppxPackage -AllUsers Microsoft.DesktopAppInstaller | Where-Object { Test-Path (Join-Path $_.InstallLocation 'winget.exe') } |
        Sort-Object Version -Descending | Select-Object -First 1
    if (-not $app) { throw 'winget is missing' }
    & (Join-Path $app.InstallLocation 'winget.exe') install --id $id --exact --source winget --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Null
    if ($LASTEXITCODE -notin 0, -1978335189) { throw "winget $id exit code $LASTEXITCODE" }
}

$done = @(); $failed = @()
foreach ($name in $wanted) {
    try {
        if ($name -match '^vc-(x64|x86)$') {
            $arch = $Matches[1]
            if (Has-Vc $arch) { continue }
            Run (Fetch "https://aka.ms/vs/17/release/vc_redist.$arch.exe" "vc_redist.$arch.exe") '/install /quiet /norestart'
        } elseif ($name -eq 'java') {
            if (Get-Command java.exe -ErrorAction SilentlyContinue) { continue }
            if (Get-ChildItem "$env:ProgramFiles\Eclipse Adoptium", "$env:ProgramFiles\Java" -Filter java.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1) { continue }
            Winget 'EclipseAdoptium.Temurin.21.JRE'
        } elseif ($name -eq 'directx') {
            if (Test-Path "$env:WINDIR\SysWOW64\d3dx9_43.dll") { continue }
            # winget's package fails as SYSTEM (E_INVALIDARG): Microsoft's
            # own redistributable, unpacked and run without a window.
            $file = Fetch 'https://download.microsoft.com/download/8/4/A/84A35BF1-DAFE-4AE8-82AF-AD2AE20B6B14/directx_Jun2010_redist.exe' 'directx_redist.exe'
            $unpack = Join-Path $dir 'directx'
            Run $file "/Q /T:`"$unpack`""
            Run (Join-Path $unpack 'DXSETUP.exe') '/silent'
            Remove-Item $unpack -Recurse -Force -ErrorAction SilentlyContinue
        } elseif ($name -match '^vc(2005|2008|2010|2012|2013)-(x64|x86)$') {
            $year = $Matches[1]; $arch = $Matches[2]
            if (Has-OldVc $year $arch) { continue }
            Winget "Microsoft.VCRedist.$year.$arch"
        } elseif ($name -eq 'netfx3') {
            if ((Get-WindowsOptionalFeature -Online -FeatureName NetFx3).State -eq 'Enabled') { continue }
            # From the Windows disc when it is still in the drive (setup),
            # else from Windows Update.
            $sxs = Get-PSDrive -PSProvider FileSystem | ForEach-Object { Join-Path $_.Root 'sources\sxs' } |
                Where-Object { Test-Path (Join-Path $_ '*netfx3*') } | Select-Object -First 1
            if ($sxs) {
                try { Enable-WindowsOptionalFeature -Online -FeatureName NetFx3 -All -Source $sxs -LimitAccess -NoRestart -ErrorAction Stop | Out-Null }
                catch {
                    # The drive may have a CAB from another Windows build (or
                    # a disc with shortened Joliet names). Let Microsoft fetch
                    # the matching Feature-on-Demand payload in that case.
                    Enable-WindowsOptionalFeature -Online -FeatureName NetFx3 -All -NoRestart -ErrorAction Stop | Out-Null
                }
            } else { Enable-WindowsOptionalFeature -Online -FeatureName NetFx3 -All -NoRestart -ErrorAction Stop | Out-Null }
        } elseif ($name -match '^dotnet-(desktop-)?(\d+)-(x64|x86|arm64)$') {
            $kind = if ($Matches[1]) { 'desktop' } else { 'core' }
            $major = $Matches[2]; $arch = $Matches[3]
            if (Has-Dotnet $kind $major $arch) { continue }
            $file = if ($kind -eq 'desktop') { "windowsdesktop-runtime-win-$arch.exe" } else { "dotnet-runtime-win-$arch.exe" }
            Run (Fetch "https://aka.ms/dotnet/$major.0/$file" $file) '/install /quiet /norestart'
        } else {
            throw "unknown runtime $name"
        }
        $done += $name
    } catch {
        $failed += "$name ($($_.Exception.Message))"
    }
}
if ($failed) { Write-Output ('failed: ' + ($failed -join '; ')); exit 1 }
if ($done) { Write-Output ('installed: ' + ($done -join ',')) } else { Write-Output 'present' }
