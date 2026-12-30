# Checks an unpacked plugin package before anybody else gets it. Prints every problem; exit code 1 when there are any.
#   check_package.ps1 -Dir FOLDER [-Store] [-Tracked LIST.txt]
# -Store adds the rules of Epic's store, Fab. -Tracked names a file with the relative paths that git knows; other files are refused.
param([Parameter(Mandatory)][string]$Dir, [switch]$Store, [string]$Tracked, [switch]$Pdb)
$ErrorActionPreference = 'Stop'
$Dir = [IO.Path]::GetFullPath($Dir).TrimEnd('\')
$bad = New-Object Collections.Generic.List[string]
$known = if ($Tracked) { New-Object 'Collections.Generic.HashSet[string]' ([string[]][IO.File]::ReadAllLines($Tracked)), ([StringComparer]::OrdinalIgnoreCase) }
$copyright = 'Copyright 2026 Leon Boussen. All Rights Reserved.'
$secrets = [ordered]@{
    'a private key' = 'BEGIN [A-Z ]*PRIVATE KEY-----\s+M'; 'a token' = 'SecurityToken=\w|sk-[A-Za-z0-9_-]{20}|gh[pousr]_\w{20}|github_pat_\w{20}|AKIA[0-9A-Z]{16}'
    'a path of a user' = '(?i)[A-Z]:[\\/]+Users[\\/]+(?!Public\b|name\b|you\b)[\w.-]+[\\/]'
}
$forbidden = '.pem', '.key', '.pfx', '.crt', '.env', '.webm', '.mp4', '.ogv', '.task', '.onnx', '.uasset', '.umap', '.pyc', '.exe', '.msi', '.log', '.zip'
if (-not $Pdb) { $forbidden += '.pdb' }

if ((Split-Path -Leaf $Dir) -cne 'MangoMotion') { $bad.Add('The folder must be called MangoMotion') }
$files = @(Get-ChildItem -Recurse -File -Force -LiteralPath $Dir)
foreach ($f in $files) {
    $rel = $f.FullName.Substring($Dir.Length + 1).Replace('\', '/')
    $game = $rel -match '^Intermediate/Build/Win64/.*UnrealGame/.*\.(lib|precompiled|obj)$' -and -not $Store   # what Unreal links when somebody packages a game
    $binary = $game -or $rel -like 'Binaries/*'
    if ("MangoMotion/$rel".Length -ge 170) { $bad.Add("$rel - the path is 170 characters or longer") }
    if ($f.Extension -in $forbidden -or $f.Name -like '*.vmtake.json' -or ($f.Extension -eq '.dll' -and -not $binary)) { $bad.Add("$rel - this kind of file does not belong in the package") }
    if (-not $game -and $rel -match '(^|/)(Intermediate|Saved|DerivedDataCache|__pycache__|tests|\.\w+)(/|$)') { $bad.Add("$rel - this folder or file does not belong in the package") }
    if (-not $binary) {
        if ($rel -match '[^A-Za-z0-9_./]') { $bad.Add("$rel - names may only have letters, digits, underscores and dots") }
        if ($known -and -not $known.Contains($rel)) { $bad.Add("$rel - git does not know this file") }
        if ($f.Extension -eq '.py' -and $rel -notlike 'Content/Python/*') { $bad.Add("$rel - Python files belong below Content/Python") }
        if ($f.Extension -in '.py', '.ps1', '.cs', '.cpp', '.h') {
            $first = [IO.File]::ReadLines($f.FullName) | Select-Object -First 1
            $mark = if ($f.Extension -in '.py', '.ps1') { '# ' } else { '// ' }
            if ("$first".TrimEnd() -cne "$mark$copyright") { $bad.Add("$rel - the first line must be: $mark$copyright") }
        }
    }
    $text = [Text.Encoding]::GetEncoding(28591).GetString([IO.File]::ReadAllBytes($f.FullName)).Replace("`0", '')   # without zeros UTF-16 text is found too
    foreach ($k in $secrets.Keys) { if ($text -match $secrets[$k]) { $bad.Add("$rel - contains $k") } }
}
$need = 'MangoMotion.uplugin', 'Config/FilterPlugin.ini', 'Source/MangoMotion/MangoMotion.Build.cs', 'Source/MangoMotionEditor/MangoMotionEditor.Build.cs', 'Content/Python/init_unreal.py',
    'Content/Python/Tracker/setup.ps1', 'Content/Python/Tracker/models.json', 'Content/Python/Tracker/requirements.lock', 'Content/Python/Tracker/requirements_gpu.lock', 'Content/Python/Tracker/mangomotion/__main__.py'
if ($Store) {
    foreach ($n in 'Binaries', 'Intermediate') { if (Test-Path -LiteralPath (Join-Path $Dir $n)) { $bad.Add("$n - not in the store package") } }
    foreach ($f in $files | Where-Object { $_.Name -match '^(LICENSE|THIRD_PARTY)' }) { $bad.Add("$($f.Name) - Fab does not accept licence files in a plugin") }
} else { $need += 'LICENSE', 'THIRD_PARTY.md', 'README.txt', 'Binaries/Win64/UnrealEditor.modules', 'Binaries/Win64/UnrealEditor-MangoMotion.dll', 'Binaries/Win64/UnrealEditor-MangoMotionEditor.dll' }
foreach ($n in $need) { if (-not (Test-Path -LiteralPath (Join-Path $Dir $n))) { $bad.Add("$n - missing") } }
try {
    $u = Get-Content -Raw -LiteralPath (Join-Path $Dir 'MangoMotion.uplugin') | ConvertFrom-Json
    if ($u.EngineVersion -ne '5.8.0') { $bad.Add('MangoMotion.uplugin - EngineVersion must be 5.8.0') }
    if (-not $u.VersionName) { $bad.Add('MangoMotion.uplugin - VersionName is empty') }
} catch { $bad.Add('MangoMotion.uplugin - not valid JSON') }
$bad | ForEach-Object { Write-Host "  $_" }
exit [int]($bad.Count -gt 0)
