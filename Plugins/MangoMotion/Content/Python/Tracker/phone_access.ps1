# Copyright 2026 Leon Boussen. All Rights Reserved.
# Adds or removes ONE Windows Firewall rule so that phones on your own network can reach the Mango Motion tracker.
# Called by allow_phones.bat and remove_phone_access.bat. -Show only prints what would happen.
param([ValidateSet('Add', 'Remove')][string]$Action = 'Add', [switch]$Show)
$ErrorActionPreference = 'Stop'
$Name = 'MangoMotion-Phones'; $Port = 8443
$Undo = Join-Path $PSScriptRoot 'remove_phone_access.bat'
$remove = "Get-NetFirewallRule -Name '$Name' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"
if ($Action -eq 'Add') {
    $py = & (Join-Path $PSScriptRoot 'find_home.ps1')
    if (-not $py) { Write-Host 'Set up the tracker first: it is not installed yet.'; exit 1 }
    # venv\Scripts\python.exe only starts the real interpreter; the firewall looks at that one
    Push-Location -LiteralPath $PSScriptRoot
    try { $exe = & $py -B -c "from mangomotion.cli_doctor import host_exe; print(host_exe())" } finally { Pop-Location }
    if ($LASTEXITCODE -or -not $exe -or -not (Test-Path -LiteralPath $exe) -or (Split-Path -Leaf $exe) -ne 'python.exe') { Write-Host 'The tracker does not start. Run the setup again.'; exit 1 }
    Write-Host 'Phones can only send video to this PC if Windows Firewall lets them in.'
    Write-Host 'This adds one rule, and nothing else:'
    Write-Host "  program  $exe"
    Write-Host "  port     TCP $Port, incoming"
    Write-Host '  who      only devices on the same local network'
    Write-Host '  when     only while Windows marks your network as Private (home or work), never on public Wi-Fi'
    Write-Host "Undo it at any time with $Undo"
    $q = $exe.Replace("'", "''")
    $code = "`$ErrorActionPreference = 'Stop'; try { $remove; New-NetFirewallRule -Name '$Name' -DisplayName 'Mango Motion phones' " +
        "-Description 'Lets phones on the local network send video to the Mango Motion tracker. Undo: remove_phone_access.bat in the Tracker folder of the plugin' " +
        "-Direction Inbound -Action Allow -Program '$q' -Protocol TCP -LocalPort $Port -Profile Private -RemoteAddress LocalSubnet | Out-Null; exit 0 } catch { exit 1 }"
} else {
    Write-Host 'This removes the firewall rule "Mango Motion phones". Phones can then no longer connect.'
    $code = "`$ErrorActionPreference = 'Stop'; try { $remove; exit 0 } catch { exit 1 }"
}
if ($Show) { Write-Host ''; Write-Host $code; exit 0 }
Write-Host ''
if ((Read-Host 'Windows will ask for permission (administrator). Continue? [y/N]') -notmatch '^[yYjJ]') { Write-Host 'Nothing was changed.'; exit 0 }
$enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
try { $p = Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-NonInteractive', '-EncodedCommand', $enc }
catch { Write-Host 'Permission was not given. Nothing was changed.'; exit 1 }
if ($p.ExitCode) { Write-Host 'Windows refused the change. On a company PC, ask the administrator.'; exit 1 }
Write-Host 'Done.'
if ($Action -eq 'Add' -and (Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' })) {
    Write-Host ''
    Write-Host 'Note: Windows marks your current network as Public, so the rule does not apply yet.'
    Write-Host 'If this is your own home or office network: Settings > Network & internet > your network > Private network.'
}
exit 0
