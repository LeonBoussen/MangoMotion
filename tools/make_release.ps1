# Makes a zip for teammates: project settings, compiled plugin, tracker source, setup. They need Unreal 5.8 and setup.bat.
#   powershell -ExecutionPolicy Bypass -File tools\make_release.ps1 [-Version 0.2] [-OutDir DIR]
# Only what is listed here goes in, so new files are left out until somebody adds them on purpose.
# -IncludeEpicContent adds MocapStudio\Content (Epic's Manny/Quinn and a MetaHuman). Only for people who accepted Epic's
#  licence themselves, never for a public download: see THIRD_PARTY.md.
param([string]$Version = (Get-Date -Format 'yyyy.MM.dd'), [string]$OutDir, [switch]$IncludeEpicContent, [switch]$AllowStale)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $Root '_scratch\release' }
$OutDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir)
if ($Version -notmatch '^[\w.-]+$') { throw 'The version may only have letters, digits, dots and dashes.' }
$Name = "VidMocap-$Version"
$Stage = Join-Path $OutDir "stage-$PID\$Name"
$Zip = Join-Path $OutDir "$Name.zip"

# --- is the compiled plugin there and up to date?
$bins = 'MocapStudio\Binaries\Win64', 'MocapStudio\Plugins\VidMocap\Binaries\Win64'
$dlls = foreach ($b in $bins) {
    $m = Get-Content -Raw -LiteralPath (Join-Path $Root "$b\UnrealEditor.modules") | ConvertFrom-Json
    foreach ($p in $m.Modules.PSObject.Properties) { Get-Item -LiteralPath (Join-Path $Root "$b\$($p.Value)") }
}
# a build only refreshes the module that changed, so compare each module with its own source folder
$newer = @(foreach ($d in $dlls | Where-Object { $_.FullName -like '*\Plugins\*' }) {
    $module = $d.BaseName -replace '^UnrealEditor-', '' -replace '-\d{4}$', ''
    Get-ChildItem -Recurse -File -LiteralPath (Join-Path $Root "MocapStudio\Plugins\VidMocap\Source\$module") | Where-Object { $_.LastWriteTime -gt $d.LastWriteTime }
})
if ($newer) {
    $t = "The compiled plugin is older than its source ($($newer.Count) files, for example $($newer[0].Name)). Run tools\build.bat first."
    if ($AllowStale) { Write-Warning $t } else { throw "$t Use -AllowStale to go on anyway." }
}
if ($dlls.Name -match 'VidMocap.*-\d{4}\.dll') { throw 'The plugin was built while Unreal was open. Close Unreal and run tools\build.bat.' }

# --- copy
function Add-File($Rel) {
    $to = Join-Path $Stage $Rel
    New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
    Copy-Item -LiteralPath (Join-Path $Root $Rel) -Destination $to
}
function Add-Tree($Rel, [string[]]$Ext) {
    Get-ChildItem -Recurse -File -LiteralPath (Join-Path $Root $Rel) | ForEach-Object {
        $r = $_.FullName.Substring($Root.Length + 1)
        if ($r -match '\\(__pycache__|\.pytest_cache|Intermediate|Saved|DerivedDataCache|\.venv)\\') { return }
        if ($Ext -and $_.Extension -notin $Ext) { return }
        Add-File $r
    }
}
'README.md', 'LICENSE', 'THIRD_PARTY.md', 'docs\GUIDE.md', 'docs\AI.md', 'docs\design_plan.md', 'setup.bat', 'start_editor.bat', 'start_studio.bat', 'docs\PROTOCOL.md', 'docs\MULTICAM.md',
'tools\setup.ps1', 'tools\find_unreal.ps1', 'tools\allow_phones.bat', 'tools\remove_phone_access.bat', 'tools\phone_access.ps1',
'tools\build.bat', 'tools\fetch_toolchain.py', 'tools\update_locks.bat', 'tools\make_release.ps1',
'MocapStudio\MocapStudio.uproject', 'MocapStudio\Plugins\VidMocap\VidMocap.uplugin',
'tracker\README.md', 'tracker\pytest.ini', 'tracker\models.json',
'tracker\requirements.txt', 'tracker\requirements.lock', 'tracker\requirements-gpu.txt', 'tracker\requirements-gpu.lock' | ForEach-Object { Add-File $_ }
Add-Tree 'tracker\vidmocap' @('.py', '.html', '.css', '.js', '.json', '.svg', '.webmanifest', '.txt', '.md')
Add-Tree 'tracker\tests' @('.py')
Add-Tree 'MocapStudio\Config' @('.ini')
Add-Tree 'MocapStudio\Source' @('.cs', '.cpp', '.h')
Add-Tree 'MocapStudio\Plugins\VidMocap\Source' @('.cs', '.cpp', '.h')
Add-Tree 'MocapStudio\Plugins\VidMocap\Resources' @('.json', '.png', '.svg')
Add-Tree 'MocapStudio\Plugins\VidMocap\Content' @('.py', '.uasset')
Add-Tree 'docs\images' @('.png', '.gif')
Remove-Item -LiteralPath (Join-Path $Stage 'MocapStudio\Config\UserGame.ini') -ErrorAction SilentlyContinue   # personal settings
foreach ($b in $bins) { Add-File "$b\UnrealEditor.modules" }
foreach ($d in $dlls) { Add-File $d.FullName.Substring($Root.Length + 1) }   # no .pdb: large, and full of local paths
if (Test-Path -LiteralPath (Join-Path $Root 'MocapStudio\Binaries\Win64\MocapStudioEditor.target')) { Add-File 'MocapStudio\Binaries\Win64\MocapStudioEditor.target' }

# --- settings that must not travel along
$utf8 = New-Object Text.UTF8Encoding $false
$ini = Join-Path $Stage 'MocapStudio\Config\DefaultEngine.ini'
$text = [IO.File]::ReadAllText($ini)
$text = [regex]::Replace($text, '(?ms)^\[/Script/AndroidFileServerEditor\.AndroidFileServerRuntimeSettings\].*?(?=^\[|\z)', '')   # holds a token; Unreal makes a new one
[IO.File]::WriteAllText($ini, $text, $utf8)
if ($IncludeEpicContent) { Add-Tree 'MocapStudio\Content' @('.uasset', '.umap') }
else {
    # without the project's own character the plugin falls back to the MetaHuman body that comes with Unreal 5.8
    $ini = Join-Path $Stage 'MocapStudio\Config\DefaultGame.ini'
    [IO.File]::WriteAllText($ini, [regex]::Replace([IO.File]::ReadAllText($ini), '(?m)^\w+=/Game/.*\r?\n?', ''), $utf8)
}

# --- last look before it leaves the building
$bad = @(Get-ChildItem -Recurse -File -LiteralPath $Stage | Where-Object { $_.Extension -in '.pem', '.key', '.pfx', '.crt', '.env', '.webm', '.mp4', '.ogv', '.pdb', '.task', '.onnx' -or $_.Name -like '*.vmtake.json' })
$me = [regex]::Escape($env:USERPROFILE), [regex]::Escape($env:USERPROFILE.Replace('\', '/')), 'BEGIN [A-Z ]*PRIVATE KEY-----\s+M', 'SecurityToken=\w', 'sk-[A-Za-z0-9]{20}', 'ghp_\w{20}'
foreach ($f in Get-ChildItem -Recurse -File -LiteralPath $Stage) {
    $t = [Text.Encoding]::GetEncoding(28591).GetString([IO.File]::ReadAllBytes($f.FullName))
    if ($me | Where-Object { $t -match $_ }) { $bad += $f }
}
if ($bad) { Remove-Item -Recurse -Force -LiteralPath (Split-Path $Stage); throw "These files must not be in a release: $($bad.Name -join ', ')" }

# --- zip
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
if (Test-Path -LiteralPath $Zip) { Remove-Item -LiteralPath $Zip }
$z = [IO.Compression.ZipFile]::Open($Zip, 'Create')
try {
    $base = (Split-Path $Stage).Length + 1
    foreach ($f in Get-ChildItem -Recurse -File -LiteralPath $Stage | Sort-Object FullName) {
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $f.FullName, $f.FullName.Substring($base).Replace('\', '/'), 'Optimal')
    }
} finally { $z.Dispose() }
$count = @(Get-ChildItem -Recurse -File -LiteralPath $Stage).Count
Remove-Item -Recurse -Force -LiteralPath (Split-Path $Stage)
$sha = (Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$Zip.sha256", "$sha *$Name.zip`n", $utf8)
Write-Host "$Zip"
Write-Host ("{0} files, {1:N1} MB, SHA-256 {2}" -f $count, ((Get-Item -LiteralPath $Zip).Length / 1MB), $sha)
if ($IncludeEpicContent) { Write-Warning 'Contains Epic content: share only with teammates who have accepted the Unreal Engine licence.' }
