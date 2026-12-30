# Copyright 2026 Leon Boussen. All Rights Reserved.
# Prints the python.exe of the installed tracker, or nothing. For the batch files; Unreal and Python look it up themselves.
$app = Join-Path "$env:LOCALAPPDATA" 'MangoMotion\install.json'
$where = $env:MANGOMOTION_HOME
if (-not $where) { try { $where = ([IO.File]::ReadAllText($app) | ConvertFrom-Json).home } catch { } }
if ($where) {
    $py = Join-Path $where.Replace('/', '\') 'venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $py) { $py; exit 0 }
}
exit 1
