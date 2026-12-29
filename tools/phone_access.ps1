# Adds or removes ONE Windows Firewall rule so that phones on your own network can reach the VidMocap tracker.
# Called by allow_phones.bat and remove_phone_access.bat. -Show only prints what would happen.
param([ValidateSet('Add', 'Remove')][string]$Action = 'Add', [switch]$Show)
$ErrorActionPreference = 'Stop'
$Name = 'VidMocap-Phones'; $Port = 8443
$Tracker = Join-Path (Split-Path -Parent $PSScriptRoot) 'tracker'
$remove = "Get-NetFirewallRule -Name '$Name' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"
if ($Action -eq 'Add') {
    $py = Join-Path $Tracker '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $py)) { Write-Host 'Run setup.bat first: the tracker is not installed yet.'; exit 1 }
    # .venv\Scripts\python.exe only starts the real interpreter; the firewall looks at that one
    Push-Location -LiteralPath $Tracker
    try { $exe = & $py -c "from vidmocap.cli_doctor import host_exe; print(host_exe())" } finally { Pop-Location }
    if ($LASTEXITCODE -or -not $exe -or -not (Test-Path -LiteralPath $exe) -or (Split-Path -Leaf $exe) -ne 'python.exe') { Write-Host 'The tracker does not start. Run setup.bat again.'; exit 1 }
    Write-Host 'Phones can only send video to this PC if Windows Firewall lets them in.'
    Write-Host 'This adds one rule, and nothing else:'
    Write-Host "  program  $exe"
    Write-Host "  port     TCP $Port, incoming"
    Write-Host '  who      only devices on the same local network'
    Write-Host '  when     only while Windows marks your network as Private (home or work), never on public Wi-Fi'
    Write-Host 'Undo it at any time with tools\remove_phone_access.bat.'
    $q = $exe.Replace("'", "''")
    $code = "`$ErrorActionPreference = 'Stop'; try { $remove; New-NetFirewallRule -Name '$Name' -DisplayName 'VidMocap phones' " +
        "-Description 'Lets phones on the local network send video to the VidMocap tracker. Undo: tools\remove_phone_access.bat' " +
        "-Direction Inbound -Action Allow -Program '$q' -Protocol TCP -LocalPort $Port -Profile Private -RemoteAddress LocalSubnet | Out-Null; exit 0 } catch { exit 1 }"
} else {
    Write-Host 'This removes the firewall rule "VidMocap phones". Phones can then no longer connect.'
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
