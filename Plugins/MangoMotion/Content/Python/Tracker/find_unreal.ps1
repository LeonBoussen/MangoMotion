# Copyright 2026 Leon Boussen. All Rights Reserved.
# Prints the folder of Unreal Engine 5.8, or nothing. Used by start_editor.bat, build.bat and doctor.
param([string]$Version = '5.8')
$found = New-Object Collections.Generic.List[string]
if ($env:MANGOMOTION_UE) { $found.Add($env:MANGOMOTION_UE) }  # your own choice always wins
foreach ($k in "HKLM:\SOFTWARE\EpicGames\Unreal Engine\$Version", "HKLM:\SOFTWARE\WOW6432Node\EpicGames\Unreal Engine\$Version") {
    $p = (Get-ItemProperty -Path $k -ErrorAction SilentlyContinue).InstalledDirectory; if ($p) { $found.Add($p) }
}
try {
    $list = Get-Content -Raw -LiteralPath "$env:ProgramData\Epic\UnrealEngineLauncher\LauncherInstalled.dat" -ErrorAction Stop | ConvertFrom-Json
    $list.InstallationList | Where-Object { $_.AppName -eq "UE_$Version" } | ForEach-Object { $found.Add($_.InstallLocation) }
} catch { }
$builds = Get-ItemProperty -Path 'HKCU:\SOFTWARE\Epic Games\Unreal Engine\Builds' -ErrorAction SilentlyContinue
if ($builds) { $builds.PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' } | ForEach-Object { $found.Add([string]$_.Value) } }
foreach ($d in [IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Fixed' -and $_.IsReady }) {
    foreach ($p in 'Program Files\Epic Games', 'Epic Games') { $found.Add((Join-Path $d.Name "$p\UE_$Version")) }
}
foreach ($p in $found) {
    if (-not $p) { continue }
    try {
        $p = [IO.Path]::GetFullPath($p).TrimEnd('\')
        $v = Get-Content -Raw -LiteralPath "$p\Engine\Build\Build.version" -ErrorAction Stop | ConvertFrom-Json
        if ("$($v.MajorVersion).$($v.MinorVersion)" -eq $Version -and (Test-Path -LiteralPath "$p\Engine\Binaries\Win64\UnrealEditor.exe")) { $p; exit 0 }
    } catch { }
}
exit 1
