# Installs a private Python, the tracker's packages and the model files inside the project folder.
# Nothing is written to the registry, PATH or Program Files. Every download is HTTPS and checked against a known SHA-256.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Gpu = $args -contains 'gpu'; $Build = $args -contains 'build'
$PythonVersion = '3.12.15'
$UvVersion = '0.13.10'
$UvSha = '297b3881fe1adfb922becc2c1613202abb41dc83ea5ff43d472aa087ca1f8683'

$Root = Split-Path -Parent $PSScriptRoot
$Tools = Join-Path $Root '.tools'
$Tracker = Join-Path $Root 'tracker'
$Uv = Join-Path $Tools 'uv\uv.exe'
$Venv = Join-Path $Tracker '.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$Steps = 5 + 2 * [int]$Build
$script:Step = 0

function Write-Step($Text) { $script:Step++; Write-Host ''; Write-Host "[$script:Step/$Steps] $Text" -ForegroundColor Cyan }
function Stop-Setup($Problem, $Fix) {
    Write-Host ''; Write-Host "Setup stopped: $Problem" -ForegroundColor Red
    Write-Host "What to do: $Fix" -ForegroundColor Yellow
    Write-Host 'You can run setup.bat again at any time. It continues where it stopped.'
    exit 1
}
function Test-Sha($Path, $Sha) { (Test-Path -LiteralPath $Path) -and ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $Sha) }
function Get-Checked($Url, $Path, $Sha, $Label) {
    if (Test-Sha $Path $Sha) { Write-Host "  $Label is already there"; return }
    $part = "$Path.part"
    foreach ($try in 1..3) {
        Write-Host "  Downloading $Label"
        & curl.exe --fail --location --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 3 --connect-timeout 20 --continue-at - --progress-bar --output $part $Url
        $code = $LASTEXITCODE
        if (Test-Sha $part $Sha) { Move-Item -LiteralPath $part -Destination $Path -Force; return }
        # an interrupted download is continued; a complete file with the wrong content is thrown away
        if ($code -eq 0 -or $code -in 22, 33, 36) { Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue }
    }
    if ($code -eq 0) { Stop-Setup "$Label arrived damaged or was changed on the way (its checksum is wrong)." 'Try another network. If it keeps happening, tell the person who gave you this project.' }
    Stop-Setup "$Label could not be downloaded (curl error $code)." 'Check the internet connection, and whether a company firewall or VPN blocks downloads.'
}
function Test-Python { try { $v = & $Py -c "import sys; print('%d.%d' % sys.version_info[:2])"; return ($LASTEXITCODE -eq 0 -and $v -eq '3.12') } catch { return $false } }

trap {
    $m = $_.Exception.Message
    if ($_.Exception -is [UnauthorizedAccessException] -or $m -match 'denied|being used') { Stop-Setup "Windows did not allow a file to be changed. ($m)" 'Close Unreal Editor and every VidMocap window, and make sure the project is in a folder that you may write to.' }
    Stop-Setup $m 'Read the message above. Running setup.bat again is safe.'
}

Write-Host 'VidMocap setup' -ForegroundColor Green
Write-Host "Folder: $Root"
if ($bad = $args | Where-Object { $_ -notin 'gpu', 'build' }) { Stop-Setup "Unknown option: $bad" 'Use setup.bat, setup.bat gpu or setup.bat build.' }

Write-Step 'Checking this PC'
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
if ($arch -ne 'AMD64') { Stop-Setup "This PC has an $arch processor; the tracker needs 64-bit Intel or AMD Windows." 'Use another PC.' }
if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue)) { Stop-Setup 'This Windows version is too old (curl.exe is missing).' 'Install the Windows updates (Windows 10 version 1803 or later).' }
if (-not (Test-Path -LiteralPath (Join-Path $Tracker 'requirements.lock'))) { Stop-Setup 'The tracker folder is incomplete.' 'Unpack the whole zip first (right-click > Extract All), then run setup.bat from the unpacked folder.' }
if ($Root.Length -gt 110) { Stop-Setup 'The folder path is too long for Windows.' 'Move the project to a short path such as D:\VidMocap.' }
if ($Root -match '[^\x20-\x7E]') { Stop-Setup 'The folder path has letters with accents or other special characters; the tracking library cannot open its files there.' 'Move the project to a simple path such as D:\VidMocap.' }
New-Item -ItemType Directory -Force -Path $Tools, (Join-Path $Tools 'tmp'), (Join-Path $Tracker 'models') | Out-Null
$need = 3 + 5 * [int]$Gpu + 7 * [int]$Build
if (Test-Path -LiteralPath $Py) { $need = 1 }
$free = [math]::Round((New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Root))).AvailableFreeSpace / 1GB, 1)
if ($free -lt $need) { Stop-Setup "Only $free GB is free on this drive; setup needs about $need GB." 'Free some space, or move the project to another drive.' }
Write-Host "  OK, $free GB free"

# keep everything, also temporary files, on the project's drive and away from other Python installs
$OldTemp = $env:TEMP
$env:TEMP = $env:TMP = Join-Path $Tools 'tmp'
$OwnCache = -not $env:UV_CACHE_DIR
if ($OwnCache) { $env:UV_CACHE_DIR = Join-Path $Tools 'cache' }
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Tools 'python'
$env:UV_NO_CONFIG = '1'
$env:UV_PYTHON_INSTALL_BIN = '0'; $env:UV_PYTHON_INSTALL_REGISTRY = '0'
foreach ($n in 'PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV', 'UV_INDEX_URL', 'UV_DEFAULT_INDEX', 'UV_EXTRA_INDEX_URL', 'UV_INSECURE_HOST') { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }

Write-Step 'Private Python'
if (-not ((Test-Path -LiteralPath $Uv) -and (Test-Path -LiteralPath "$Uv.$UvVersion"))) {
    $zip = Join-Path $Tools 'uv.zip'
    Get-Checked "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip" $zip $UvSha 'the uv installer (20 MB)'
    Expand-Archive -LiteralPath $zip -DestinationPath (Split-Path $Uv) -Force
    New-Item -ItemType File -Path "$Uv.$UvVersion" -Force | Out-Null
    Remove-Item -LiteralPath $zip
}
if (Test-Python) { Write-Host '  Python is already there' }
else {
    & $Uv python install $PythonVersion --managed-python
    if ($LASTEXITCODE) { Stop-Setup 'Python could not be downloaded.' 'Check the internet connection and run setup.bat again.' }
    # --clear also replaces an environment that was copied from another folder or PC
    & $Uv venv $Venv --python $PythonVersion --managed-python --clear --quiet
    if ($LASTEXITCODE -or -not (Test-Python)) { Stop-Setup 'The Python environment could not be made.' 'Close all VidMocap windows. If a virus scanner reports python.exe in this folder, allow it. Then run setup.bat again.' }
}

Write-Step 'Packages (about 250 MB the first time)'
$lock = if ($Gpu) { 'requirements-gpu.lock' } else { 'requirements.lock' }
& $Uv pip install --python $Py --require-hashes --only-binary ':all:' -r (Join-Path $Tracker $lock)
if ($LASTEXITCODE) { Stop-Setup 'The packages could not be installed.' 'Look at the lines above. Usually the internet connection dropped, or VidMocap is still running: close it and run setup.bat again.' }

Write-Step 'Model files (50 MB)'
foreach ($m in (Get-Content -Raw -LiteralPath (Join-Path $Tracker 'models.json') | ConvertFrom-Json).models) {
    if ($m.gpu -and -not $Gpu) { continue }
    Get-Checked $m.url (Join-Path $Tracker "models\$($m.file)") $m.sha256 "$($m.file) ($([math]::Round($m.size / 1MB)) MB)"
}

if ($Build) {
    Write-Step 'C++ compiler for the Unreal plugin (about 2 GB, can take 15 minutes)'
    & $Py (Join-Path $Root 'tools\fetch_toolchain.py')
    if ($LASTEXITCODE) { Stop-Setup 'The compiler could not be installed.' 'Look at the lines above and run setup.bat build again.' }
    Write-Step 'Compiling the Unreal plugin (a few minutes)'
    & (Join-Path $Root 'tools\build.bat')
    if ($LASTEXITCODE) { Stop-Setup 'The plugin could not be compiled.' 'Is Unreal Engine 5.8 installed, and is the Unreal editor closed? Look at the lines above and run setup.bat build again.' }
}

if ($OwnCache) { Remove-Item -LiteralPath $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue }
Remove-Item -LiteralPath (Join-Path $Tools 'tmp') -Recurse -Force -ErrorAction SilentlyContinue

Write-Step 'Checking the result'
$env:TEMP = $env:TMP = $OldTemp
Push-Location -LiteralPath $Tracker
try { $json = & $Py -m vidmocap doctor } finally { Pop-Location }
$errors = @()
try { $errors = @(($json | Select-Object -Last 1 | ConvertFrom-Json).checks | Where-Object { $_.level -eq 'error' }) } catch { Stop-Setup 'The final check did not run.' 'Look at the lines above and run setup.bat again.' }
Write-Host ''
if ($errors) { Write-Host 'Setup is done, but the check found problems. See "To fix" above.' -ForegroundColor Yellow; exit 2 }
if (Test-Path -LiteralPath (Join-Path $Root 'MocapStudio\Plugins\VidMocap\Binaries\Win64\UnrealEditor-VidMocap.dll')) { Write-Host 'Setup is done. Start VidMocap with start_editor.bat.' -ForegroundColor Green }
else { Write-Host 'The tracker is ready: start_studio.bat works now. For Unreal, the plugin still has to be compiled: run setup.bat build' -ForegroundColor Yellow }
exit 0
