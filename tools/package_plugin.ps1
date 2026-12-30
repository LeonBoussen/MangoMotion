# Makes the packages of the plugin in dist\ (called by package_plugin.bat):
#   MangoMotion-<version>-UE5.8.zip         drop-in folder with compiled code: unpack it in YourProject\Plugins
#   MangoMotion-<version>-UE5.8-Source.zip  without compiled code, for Epic's store
# It works on a copy of the files that git knows, so other files in the folder cannot slip in. New files must be added to git first;
# -AllowUntracked takes them along, for a trial. -SourceOnly does not need Unreal. -Pdb keeps the debug symbols.
# -Strict compiles every file on its own, which finds missing includes; slower.
param([string]$OutDir, [switch]$SourceOnly, [switch]$Pdb, [switch]$Strict, [switch]$AllowUntracked)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$OutDir = if ($OutDir) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir) } else { Join-Path $Root 'dist' }
$Rel = 'Plugins/MangoMotion'
$GameLibs = '^Intermediate\\Build\\Win64\\.*\\?UnrealGame\\.*\.(lib|precompiled|obj)$'
$Utf8 = New-Object Text.UTF8Encoding $false
$Work = Join-Path $Root "_scratch\package\$PID"
$Src = Join-Path $Work 'src\MangoMotion'; $Built = Join-Path $Work 'b'; $Bin = Join-Path $Work 'bin\MangoMotion'

function Get-Git([string[]]$Arguments) {
    $r = & git -C $Root -c core.quotepath=off @Arguments
    if ($LASTEXITCODE) { throw 'git does not work here; packages are made from a git clone' }
    @($r | Where-Object { $_ })
}
function Copy-To($From, $To) { [void][IO.Directory]::CreateDirectory((Split-Path $To)); Copy-Item -LiteralPath $From -Destination $To }
function Set-EngineVersion($File) {
    $t = [regex]::Replace([IO.File]::ReadAllText($File), '(?m)^\s*"EngineVersion"\s*:.*\r?\n', '')
    [IO.File]::WriteAllText($File, [regex]::Replace($t, '(?m)^(\s*)("VersionName"\s*:.*?,)[ \t]*(\r?)$', "`$1`$2`$3`n`$1`"EngineVersion`": `"5.8.0`",`$3"), $Utf8)
}
function Test-Package($Dir, [string[]]$More) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check_package.ps1') -Dir $Dir -Tracked $List @More | Out-Host
    if ($LASTEXITCODE) { throw 'The package has the problems above. No zip was made.' }
}
function New-Zip($Dir, $Zip) {
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
    [void][IO.Directory]::CreateDirectory($OutDir)
    $z = [IO.Compression.ZipFile]::Open("$Zip.part", 'Create')
    try {
        foreach ($f in Get-ChildItem -Recurse -File -LiteralPath $Dir | Sort-Object FullName) {
            [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $f.FullName, 'MangoMotion/' + $f.FullName.Substring($Dir.Length + 1).Replace('\', '/'), 'Optimal')
        }
        $count = @(Get-ChildItem -Recurse -File -LiteralPath $Dir).Count
    } finally { $z.Dispose() }
    Move-Item -LiteralPath "$Zip.part" -Destination $Zip -Force
    $sha = (Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash.ToLower()
    [IO.File]::WriteAllText("$Zip.sha256", "$sha *$(Split-Path -Leaf $Zip)`n", $Utf8)
    Write-Host ("{0}`n  {1} files, {2:N1} MB, SHA-256 {3}" -f $Zip, $count, ((Get-Item -LiteralPath $Zip).Length / 1MB), $sha) -ForegroundColor Green
}

try {
    # --- a clean copy
    $tracked = Get-Git 'ls-files', '--', $Rel
    $new = Get-Git 'ls-files', '--others', '--exclude-standard', '--', $Rel
    $gone = @($tracked | Where-Object { -not (Test-Path -LiteralPath (Join-Path $Root $_)) })
    if (($new -or $gone) -and -not $AllowUntracked) { throw "Commit these changes first (or use -AllowUntracked for a trial):`n  $((@($new) + $gone) -join "`n  ")" }
    if (Get-Git 'status', '--porcelain', '--', $Rel) { Write-Warning 'The plugin has changes that are not committed; they are in this package.' }
    $names = @(@($tracked) + $new | Where-Object { $_ -notin $gone } | ForEach-Object { $_.Substring($Rel.Length + 1) })
    foreach ($n in $names) { Copy-To (Join-Path $Root "$Rel/$n") (Join-Path $Src $n) }
    $version = (Get-Content -Raw -LiteralPath (Join-Path $Src 'MangoMotion.uplugin') | ConvertFrom-Json).VersionName
    if ($version -notmatch '^[\w.-]+$') { throw "VersionName in MangoMotion.uplugin is not usable: '$version'" }
    Set-EngineVersion (Join-Path $Src 'MangoMotion.uplugin')
    [IO.File]::WriteAllText((Join-Path $Src 'README.txt'), [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'package_readme.txt')).Replace('@VERSION@', $version), $Utf8)
    $List = Join-Path $Work 'tracked.txt'
    [IO.File]::WriteAllLines($List, [string[]]($names + 'README.txt', 'LICENSE', 'THIRD_PARTY.md'))
    $Name = Join-Path $OutDir "MangoMotion-$version-UE5.8"
    Write-Host "Mango Motion $version, $($names.Count) files"

    # the store refuses test code
    $tests = Join-Path $Src 'Source\MangoMotionEditor\Private\MangoMotionTests.cpp'; $keep = [IO.File]::ReadAllBytes($tests); Remove-Item -LiteralPath $tests
    Test-Package $Src '-Store'
    New-Zip $Src "$Name-Source.zip"
    [IO.File]::WriteAllBytes($tests, $keep)
    if ($SourceOnly) { return }

    # --- compile. BuildPlugin makes its own empty project around the copy
    $ue = & (Join-Path $PSScriptRoot 'find_unreal.ps1')
    if (-not $ue) { throw 'Unreal Engine 5.8 was not found. Set MANGOMOTION_UE to its folder.' }
    foreach ($n in 'LICENSE', 'THIRD_PARTY.md') { Copy-To (Join-Path $Root $n) (Join-Path $Src $n) }
    if (-not $env:UE_SDKS_ROOT -and (Test-Path -LiteralPath (Join-Path $Root 'toolchain\AutoSDK'))) { $env:UE_SDKS_ROOT = Join-Path $Root 'toolchain\AutoSDK' }
    [Environment]::SetEnvironmentVariable('UE-LocalDataCachePath', (Join-Path $Root '_ddc'))
    $uat = 'BuildPlugin', "-Plugin=$Src\MangoMotion.uplugin", "-Package=$Built", '-TargetPlatforms=Win64', '-Rocket', '-NoP4'
    if ($Strict) { $uat += '-StrictIncludes' }
    foreach ($try in 1..6) {
        & (Join-Path $ue 'Engine\Build\BatchFiles\RunUAT.bat') @uat | Tee-Object -Variable log | Out-Host
        $code = $LASTEXITCODE
        if (-not $code) { break }
        # only one Unreal build can run on a PC, and BuildPlugin does not wait for the other one
        if ($try -eq 6 -or -not ("$log" -match 'A conflicting instance of')) { throw 'BuildPlugin failed, see above.' }
        Write-Warning 'Another Unreal build is running. Trying again in 30 seconds.'; Start-Sleep 30
    }
    foreach ($f in Get-ChildItem -Recurse -File -LiteralPath $Built) {
        $r = $f.FullName.Substring($Built.Length + 1)
        if ($r -match '^(HostProject|Saved)\\' -or ($r -match '^Intermediate\\' -and $r -notmatch $GameLibs) -or ($f.Extension -eq '.pdb' -and -not $Pdb)) { continue }
        Copy-To $f.FullName (Join-Path $Bin $r)
    }
    # "Installed" makes Unreal use the compiled libraries, so that a project without C++ can package a game without Visual Studio
    $u = Join-Path $Bin 'MangoMotion.uplugin'; Copy-Item -LiteralPath (Join-Path $Src 'MangoMotion.uplugin') -Destination $u -Force
    [IO.File]::WriteAllText($u, [IO.File]::ReadAllText($u).Replace('"Installed": false', '"Installed": true'), $Utf8)
    foreach ($n in $names) { if (-not (Test-Path -LiteralPath (Join-Path $Bin $n))) { throw "BuildPlugin left out $n. Add it to Config\FilterPlugin.ini." } }
    Test-Package $Bin $(if ($Pdb) { '-Pdb' })
    New-Zip $Bin "$Name.zip"
} catch { Write-Host "Packaging stopped: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
finally { if (Test-Path -LiteralPath $Work) { Remove-Item -Recurse -Force -LiteralPath $Work -ErrorAction SilentlyContinue } }
