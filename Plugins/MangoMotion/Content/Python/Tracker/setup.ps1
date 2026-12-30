# Copyright 2026 Leon Boussen. All Rights Reserved.
# Installs the Mango Motion tracker: a private Python, its packages and the model files, all inside one folder that you pick.
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 -Dir D:\MangoMotion [-Gpu] [-Python C:\...\python.exe] [-Json]
# Without -Dir it repairs or updates the existing installation. -Gpu adds the optional NVIDIA extras; an installation keeps them.
# -Python: use your own Python 3.12 (64-bit) and its pip, so that no program is downloaded; an installation keeps this choice too.
# -Json: stdout has one JSON object per line, for the Unreal plugin (docs/PLUGIN.md in the repository).
# Nothing is written to the registry, PATH, Program Files or this folder. Every download is HTTPS and checked against a known SHA-256.
param([string]$Dir, [switch]$Gpu, [string]$Python, [switch]$Json, [Parameter(ValueFromRemainingArguments)]$Rest)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$PythonVersion = '3.12.15'
$UvVersion = '0.13.10'
$UvSha = '297b3881fe1adfb922becc2c1613202abb41dc83ea5ff43d472aa087ca1f8683'
$Fake = [bool]$env:MANGOMOTION_SETUP_FAKE   # for tests: every step, but small stand-ins instead of downloads; a number is their time in ms

$Tracker = $PSScriptRoot
$AppData = Join-Path "$env:LOCALAPPDATA" 'MangoMotion'
$Utf8 = New-Object Text.UTF8Encoding $false
$Inv = [Globalization.CultureInfo]::InvariantCulture
$Steps = 5; $script:Step = 0; $script:Progress = -1.0; $script:Done = 0.0; $script:Size = 0.0; $script:Total = 1.0; $script:Lock = $null

function Write-Event($Data) {
    $t = [regex]::Replace((ConvertTo-Json -Compress $Data), '[^\x20-\x7E]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
    [Console]::Out.WriteLine($t); [Console]::Out.Flush()
}
function Write-Line($Text, $Color = 'Gray') { if (-not $Json) { Write-Host $Text -ForegroundColor $Color } }
# Progress counts megabytes: $Size is what the current step weighs, $Part how much of it is done
function Set-Progress([double]$Part) {
    $v = [math]::Floor(1000 * [math]::Min(1.0, ($script:Done + $script:Size * [math]::Max(0.0, [math]::Min(1.0, $Part))) / $script:Total)) / 1000
    if ($v -le $script:Progress) { return }
    $script:Progress = $v
    if ($Json) { [Console]::Out.WriteLine('{"event":"progress","value":' + $v.ToString($Inv) + '}'); [Console]::Out.Flush() }
}
function Start-Step($Text, [double]$Size) {
    $script:Done += $script:Size; $script:Size = $Size; $script:Step++
    if ($Json) { Write-Event ([ordered]@{ event = 'step'; index = $script:Step; count = $Steps; message = $Text }) }
    else { Write-Host ''; Write-Host "[$script:Step/$Steps] $Text" -ForegroundColor Cyan }
    Set-Progress 0
}
function Stop-Setup($Problem, $Fix) {
    if ($script:Lock) { $script:Lock.Dispose() }
    if ($Json) { Write-Event ([ordered]@{ event = 'error'; message = $Problem; fix = $Fix }) }
    else {
        Write-Host ''; Write-Host "Setup stopped: $Problem" -ForegroundColor Red
        Write-Host "What to do: $Fix" -ForegroundColor Yellow
        Write-Host 'You can run the setup again at any time. It continues where it stopped.'
    }
    exit 1
}
trap {
    $m = $_.Exception.Message
    if ($_.Exception -is [UnauthorizedAccessException] -or $m -match 'denied|being used') { Stop-Setup "Windows did not allow a file to be changed. ($m)" 'Close every window that uses the tracker (camera studio, tracking), and pick a folder that you may write to, such as D:\MangoMotion.' }
    Stop-Setup $m 'Running the setup again is safe. If it keeps happening, report this message.'
}
function Write-JsonFile($Path, $Data) {
    [IO.File]::WriteAllText("$Path.tmp", (ConvertTo-Json -Compress $Data), $Utf8)
    Move-Item -LiteralPath "$Path.tmp" -Destination $Path -Force
}
function Read-JsonFile($Path) { try { [IO.File]::ReadAllText($Path) | ConvertFrom-Json } catch { $null } }
function Get-Size($Paths) {   # megabytes in files and folders
    $n = 0
    foreach ($p in $Paths) {
        try {
            if ([IO.File]::Exists($p)) { $n += ([IO.FileInfo]$p).Length }
            elseif ([IO.Directory]::Exists($p)) { foreach ($f in ([IO.DirectoryInfo]$p).EnumerateFiles('*', 'AllDirectories')) { $n += $f.Length } }
        } catch { }   # files come and go while we look
    }
    $n / 1MB
}

# Runs a program and returns its exit code. For people it draws its own progress; with -Json its output goes to setup.log and the
# growth of $Watch towards $Expect megabytes is the progress, between $From and $To of this step.
function Invoke-Tool($Exe, [string[]]$Arguments, $Watch, [double]$Expect = 1, [double]$From = 0, [double]$To = 1) {
    if (-not $Json) {
        $ErrorActionPreference = 'Continue'
        & $Exe @Arguments | Out-Host
        $code = $LASTEXITCODE
    } else {
        $line = ($Arguments | ForEach-Object { if ($_ -match '[\s"]') { '"' + $_ + '"' } else { $_ } }) -join ' '
        $p = Start-Process -FilePath $Exe -ArgumentList $line -WorkingDirectory $Tracker -NoNewWindow -PassThru -RedirectStandardOutput "$Log.out" -RedirectStandardError "$Log.err"
        [void]$p.Handle   # otherwise the exit code is lost
        try { [IO.File]::WriteAllText($ChildFile, "$($p.Id) $($p.StartTime.Ticks)") } catch { }   # it may be done already
        while (-not $p.WaitForExit(700)) { if ($Watch) { Set-Progress ($From + ($To - $From) * [math]::Min(0.97, (Get-Size $Watch) / $Expect)) } }
        $p.WaitForExit(); $code = $p.ExitCode
        Remove-Item -LiteralPath $ChildFile -Force -ErrorAction SilentlyContinue
        $script:Output = @("$Log.out", "$Log.err" | ForEach-Object { [IO.File]::ReadAllText($_) }) -join "`n"
        [IO.File]::AppendAllText($Log, "> $Exe $line`r`n$script:Output`r`nexit code $code`r`n")
        Remove-Item -LiteralPath "$Log.out", "$Log.err" -Force -ErrorAction SilentlyContinue
    }
    if (-not $code) { Set-Progress $To }
    $code
}
function Get-Reason { if ($Json) { " Details are in $Log" } else { ' Look at the lines above.' } }
function Test-Sha($Path, $Sha) { (Test-Path -LiteralPath $Path) -and ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $Sha) }
function Get-Checked($Url, $Path, $Sha, $Label, [double]$Size, $From, $To) {
    if ($Fake) { [IO.File]::WriteAllText($Path, 'stand-in'); Start-Sleep -Milliseconds ([math]::Max(100, ($env:MANGOMOTION_SETUP_FAKE -as [int]))); Set-Progress $To; return }
    if (Test-Sha $Path $Sha) { Write-Line "  $Label is already there"; Set-Progress $To; return }
    $part = "$Path.part"
    foreach ($try in 1..3) {
        Write-Line "  Downloading $Label"
        $bar = if ($Json) { '--silent', '--show-error' } else { , '--progress-bar' }
        $code = Invoke-Tool $Curl (@('--fail', '--location', '--proto', '=https', '--proto-redir', '=https', '--tlsv1.2', '--retry', '3', '--connect-timeout', '20',
            '--speed-limit', '1000', '--speed-time', '60', '--continue-at', '-') + $bar + @('--output', $part, $Url)) $part $Size $From $To
        if (Test-Sha $part $Sha) { Move-Item -LiteralPath $part -Destination $Path -Force; return }
        # an interrupted download is continued; a complete file with the wrong content is thrown away
        if ($code -eq 0 -or $code -in 22, 33, 36) { Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue }
    }
    if ($code -eq 0) { Stop-Setup "$Label arrived damaged or was changed on the way (its checksum is wrong)." 'Try another network. If it keeps happening, report it: the file may have changed at its source.' }
    if ($code -eq 23) { Stop-Setup "$Label could not be saved." 'Is the drive full? Free some space and run the setup again.' }
    Stop-Setup "$Label could not be downloaded (curl error $code)." 'Check the internet connection, and whether a company firewall or VPN blocks downloads. Then run the setup again.'
}
function Get-PythonInfo($Exe) {   # version, 32/64 bits and folder of a Python, or nothing when it does not start
    if (-not (Test-Path -LiteralPath $Exe)) { return }
    $ErrorActionPreference = 'SilentlyContinue'
    try { $v = @(& $Exe -I -c "import sys; print('%d.%d.%d' % sys.version_info[:3]); print(sys.maxsize.bit_length() + 1); print(sys.base_prefix)" 2>$null) } catch { return }
    if ($LASTEXITCODE -eq 0 -and $v.Count -ge 3) { [pscustomobject]@{ Version = $v[0]; Bits = $v[1]; Base = $v[2].TrimEnd('\') } }
}
function Test-Python {   # an environment that was copied from another folder or PC does not count
    if ($Fake) { return $false }
    $i = Get-PythonInfo $Py
    if (-not $i) { return $false }
    if ($Own) { return $i.Base -eq $Own.Base -and $i.Version -eq $Own.Version }
    $i.Version -eq $PythonVersion -and "$($i.Base)\".StartsWith("$Root\python\", 'OrdinalIgnoreCase')
}

# --- which folder?
Write-Line 'Mango Motion setup' Green
if ($Rest) { Stop-Setup "Unknown option: $Rest" 'Use -Dir FOLDER, -Gpu, -Python FILE and -Json.' }
if (-not $env:LOCALAPPDATA) { Stop-Setup 'Windows did not say where your personal settings are (LOCALAPPDATA is empty).' 'Start the setup from your own Windows account.' }
if (-not $Dir) { $Dir = if ($env:MANGOMOTION_HOME) { $env:MANGOMOTION_HOME } else { (Read-JsonFile (Join-Path $AppData 'install.json')).home } }
if (-not $Dir) { Stop-Setup 'No folder was given.' 'Add -Dir with the folder for the tracker, for example -Dir D:\MangoMotion' }
$Dir = $Dir.Trim().Trim('"').Replace('/', '\')
if ($Dir -notmatch '^[A-Za-z]:(\\|$)') { Stop-Setup "This is not a folder on a drive of this PC: $Dir" 'Give the whole path, for example D:\MangoMotion. A network folder does not work.' }
try { $Root = [IO.Path]::GetFullPath("$Dir\").TrimEnd('\') } catch { Stop-Setup "This is not a valid folder: $Dir" 'Use a simple path such as D:\MangoMotion.' }
$drive = New-Object IO.DriveInfo $Root.Substring(0, 1)
if (-not $drive.IsReady) { Stop-Setup "Drive $($drive.Name) is not available." 'Connect the drive, or choose a folder on another drive.' }

function Test-Ours($Path) {   # empty, or an installation (also a half finished one)
    if (-not (Test-Path -LiteralPath $Path)) { return $true }
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) { return $false }
    $has = @(Get-ChildItem -Force -LiteralPath $Path | Select-Object -ExpandProperty Name)
    if (-not $has -or $has -contains 'mangomotion-setup.json') { return $true }
    if ($has -contains 'ready.json' -and (Read-JsonFile "$Path\ready.json").lock) { return $true }
    # models that somebody put there beforehand
    $known = (Read-JsonFile (Join-Path $Tracker 'models.json')).models.file
    ($has.Count -eq 1) -and ($has[0] -eq 'models') -and -not (Get-ChildItem -Force -LiteralPath "$Path\models" | Where-Object { $_.Name -notin $known })
}
if ($Root.Length -le 2 -or -not (Test-Ours $Root)) {
    $Root = "$Root\MangoMotion"
    if (-not (Test-Ours $Root)) { Stop-Setup "There are already other files in $Root." 'Choose an empty or new folder, so that nothing gets mixed up.' }
}
$plugin = [IO.Path]::GetFullPath((Join-Path $Tracker '..\..\..'))
if ("$Root\".StartsWith("$plugin\", 'OrdinalIgnoreCase')) { Stop-Setup 'The tracker cannot be installed inside the plugin folder.' 'Choose a folder outside your Unreal project, such as D:\MangoMotion.' }
Write-Line "Folder: $Root"

$Tools = Join-Path $Root 'tools'; $Models = Join-Path $Root 'models'; $Venv = Join-Path $Root 'venv'
$Uv = Join-Path $Tools 'uv\uv.exe'; $Py = Join-Path $Venv 'Scripts\python.exe'; $Curl = Join-Path $env:SystemRoot 'System32\curl.exe'
$Log = Join-Path $Tools 'setup.log'; $ChildFile = Join-Path $Tools 'child.txt'; $Marker = Join-Path $Root 'mangomotion-setup.json'; $Ready = Join-Path $Root 'ready.json'
# a repair that does not ask for the NVIDIA extras or the own Python keeps what is there
$before = Read-JsonFile $Marker
$Gpu = $Gpu -or (Read-JsonFile $Ready).gpu -or $before.gpu
$asked = [bool]$Python
if (-not $asked -and $before.python -and (Test-Path -LiteralPath $before.python)) { $Python = $before.python }
$LockFile = Join-Path $Tracker $(if ($Gpu) { 'requirements_gpu.lock' } else { 'requirements.lock' })
if (-not (Test-Path -LiteralPath $LockFile) -or -not (Test-Path -LiteralPath (Join-Path $Tracker 'models.json'))) { Stop-Setup 'The Tracker folder of the plugin is incomplete.' 'Copy the whole MangoMotion plugin folder again.' }
$list = @((Read-JsonFile (Join-Path $Tracker 'models.json')).models | Where-Object { $Gpu -or -not $_.gpu })
$PythonMB = 60; $PackagesMB = if ($Gpu) { 3050 } else { 750 }; $ModelsMB = ($list | Measure-Object size -Sum).Sum / 1MB; $CheckMB = 30
$script:Total = 5 + $PythonMB + $PackagesMB + $ModelsMB + $CheckMB

Start-Step 'Checking this PC' 5
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
if ($arch -ne 'AMD64') { Stop-Setup "This PC has an $arch processor; the tracker needs 64-bit Intel or AMD Windows." 'Use another PC.' }
if (-not (Test-Path -LiteralPath $Curl)) { Stop-Setup 'This Windows version is too old (curl.exe is missing).' 'Install the Windows updates (Windows 10 version 1803 or later).' }
if ($Root.Length -gt 110) { Stop-Setup 'The path of this folder is too long for Windows.' 'Choose a short path such as D:\MangoMotion.' }
if ($Root -match '[^\x20-\x7E]') { Stop-Setup 'The path of this folder has letters with accents or other special characters; the tracking library cannot open its files there.' 'Choose a simple path such as D:\MangoMotion.' }
$Own = $null
if ($Python) {
    $Python = $Python.Trim().Trim('"')
    $Own = Get-PythonInfo $Python
    if (-not $Own) { Stop-Setup "This Python does not start: $Python" 'Choose the python.exe of Python 3.12 (64-bit), from python.org.' }
    if ($Own.Version -notlike '3.12.*' -or $Own.Bits -ne '64') { Stop-Setup "This is Python $($Own.Version), $($Own.Bits)-bit; the tracker needs Python 3.12, 64-bit." 'Install Python 3.12 (64-bit) from python.org and choose its python.exe. Other versions may stay installed.' }
}
$need = if (Test-Path -LiteralPath $Ready) { 1 } elseif ($Gpu) { 8 } else { 3 }
$free = [math]::Round($drive.AvailableFreeSpace / 1GB, 1)
if ($free -lt $need) { Stop-Setup "Only $free GB is free on drive $($drive.Name); the setup needs about $need GB." 'Free some space, or choose a folder on another drive.' }
New-Item -ItemType Directory -Force -Path $Root, $Tools, $Models, $AppData | Out-Null
try { $script:Lock = [IO.File]::Open((Join-Path $Tools 'setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
catch [IO.IOException] { Stop-Setup 'Another setup is already working in this folder.' 'Wait until it is done, or close it, and try again.' }
if (Test-Path -LiteralPath $ChildFile) {   # a killed setup can leave its download running
    $id, $ticks = [IO.File]::ReadAllText($ChildFile).Split(' ')
    $old = if ($id -match '^\d+$') { Get-Process -Id $id -ErrorAction SilentlyContinue }
    if ($old -and "$($old.StartTime.Ticks)" -eq $ticks) { $old.Kill(); [void]$old.WaitForExit(10000) }
    Remove-Item -LiteralPath $ChildFile -Force
}
Write-JsonFile $Marker ([ordered]@{ schema = 1; gpu = [bool]$Gpu; python = $Python })
[IO.File]::WriteAllText($Log, "Mango Motion setup $(Get-Date -Format s)`r`n")
Write-Line "  OK, $free GB free"

# keep everything, also temporary files, on this drive and away from other Python installs
$OldTemp = $env:TEMP
$Temp = Join-Path $Tools 'tmp'; $Cache = Join-Path $Tools 'cache'
New-Item -ItemType Directory -Force -Path $Temp | Out-Null
$env:TEMP = $env:TMP = $Temp
$OwnCache = $Own -or -not $env:UV_CACHE_DIR
Get-ChildItem Env: | Where-Object { $_.Name -like 'PIP_*' -or ($_.Name -like 'UV_*' -and $_.Name -notin 'UV_CACHE_DIR', 'UV_HTTP_TIMEOUT', 'UV_NATIVE_TLS', 'UV_SYSTEM_CERTS') } | ForEach-Object { Remove-Item "Env:$($_.Name)" }
foreach ($n in 'PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV') { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
if ($OwnCache) { $env:UV_CACHE_DIR = $Cache }
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Root 'python'
$env:UV_NO_CONFIG = '1'
$env:UV_PYTHON_INSTALL_BIN = '0'; $env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:PIP_CONFIG_FILE = 'nul'; $env:PIP_CACHE_DIR = $Cache; $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'; $env:PIP_NO_INPUT = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'; $env:MANGOMOTION_HOME = $Root

Start-Step 'Python' $PythonMB
if (Test-Python) { Write-Line '  Python is already there' }
elseif ($Own) {
    Remove-Item -LiteralPath $Ready -Force -ErrorAction SilentlyContinue
    if (Invoke-Tool $Python @('-I', '-m', 'venv', '--clear', $Venv)) { Stop-Setup 'The Python environment could not be made.' "Close every window that uses the tracker. If a virus scanner reports python.exe in this folder, allow it. Then run the setup again.$(Get-Reason)" }
}
if (-not $Own -and ($Fake -or -not ((Test-Path -LiteralPath $Uv) -and (Test-Path -LiteralPath "$Uv.$UvVersion")))) {
    $zip = Join-Path $Tools 'uv.zip'
    Get-Checked "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip" $zip $UvSha 'the uv installer (20 MB)' 20 0 0.3
    if (-not $Fake) {
        Expand-Archive -LiteralPath $zip -DestinationPath (Split-Path $Uv) -Force
        New-Item -ItemType File -Path "$Uv.$UvVersion" -Force | Out-Null
    }
    Remove-Item -LiteralPath $zip
}
if (-not $Own -and -not $Fake -and -not (Test-Python)) {
    Remove-Item -LiteralPath $Ready -Force -ErrorAction SilentlyContinue
    if (Invoke-Tool $Uv @('python', 'install', $PythonVersion, '--managed-python') $env:UV_PYTHON_INSTALL_DIR 120 0.3 0.9) { Stop-Setup 'Python could not be downloaded.' "Check the internet connection and run the setup again.$(Get-Reason)" }
    # --clear also replaces an environment that was copied from another folder or PC
    if ((Invoke-Tool $Uv @('venv', $Venv, '--python', $PythonVersion, '--managed-python', '--clear', '--quiet') $null 1 0.9 1) -or -not (Test-Python)) { Stop-Setup 'The Python environment could not be made.' "Close every window that uses the tracker. If a virus scanner reports python.exe in this folder, allow it. Then run the setup again.$(Get-Reason)" }
}

Start-Step "Packages$(if ($Gpu) { ' with NVIDIA extras' })" $PackagesMB
$sha = (Get-FileHash -LiteralPath $LockFile -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Read-JsonFile $Ready).lock -ne $sha) { Remove-Item -LiteralPath $Ready -Force -ErrorAction SilentlyContinue }   # from here on the old state is gone
if (-not $Fake) {
    $safe = '--require-hashes', '--only-binary', ':all:', '-r', $LockFile
    $code = if ($Own) { Invoke-Tool $Py (@('-I', '-m', 'pip', 'install', '--index-url', 'https://pypi.org/simple') + $safe) ($Cache, $Temp, "$Venv\Lib") ($PackagesMB * 1.6) }
    else { Invoke-Tool $Uv (@('pip', 'install', '--python', $Py) + $safe) $(if ($OwnCache) { $Cache }) $PackagesMB }
    if ($code) {
        if ($Json -and $script:Output -match 'os error (5|32)\b|WinError (5|32)\b') { Stop-Setup 'Some packages are in use.' "Close every tracking and camera studio window, then run the setup again.$(Get-Reason)" }
        if ($Json -and $script:Output -match 'os error 112\b|No space left') { Stop-Setup 'The drive is full.' 'Free some space and run the setup again.' }
        Stop-Setup 'The packages could not be installed.' "Usually the internet connection dropped, or the tracker is still running: close it and run the setup again.$(Get-Reason)"
    }
}

Start-Step 'Models' $ModelsMB
$at = 0.0
foreach ($m in $list) {
    $mb = $m.size / 1MB; $to = $at + $mb / $ModelsMB
    Get-Checked $m.url (Join-Path $Models $m.file) $m.sha256 "$($m.file) ($([math]::Round($mb)) MB)" $mb $at $to
    $at = $to
}
if ($OwnCache) { Remove-Item -LiteralPath $Cache -Recurse -Force -ErrorAction SilentlyContinue }
$env:TEMP = $env:TMP = $OldTemp
Remove-Item -LiteralPath $Temp -Recurse -Force -ErrorAction SilentlyContinue

Start-Step 'Final check' $CheckMB
Write-JsonFile $Ready ([ordered]@{ schema = 1; lock = $sha; gpu = [bool]$Gpu })
$bad = @()
if (-not $Fake) {
    $report = "$Log.doctor"
    Push-Location -LiteralPath $Tracker
    try { $code = Invoke-Tool $Py @('-B', '-m', 'mangomotion', 'doctor', '--report', $report) } finally { Pop-Location }
    $checks = (Read-JsonFile $report).checks
    Remove-Item -LiteralPath $report -Force -ErrorAction SilentlyContinue
    if ($code -or -not $checks) { Remove-Item -LiteralPath $Ready -Force; Stop-Setup 'The tracker is installed but does not start.' "Run the setup again. If a virus scanner blocks files in this folder, allow them.$(Get-Reason)" }
    $bad = @($checks | Where-Object { $_.level -eq 'error' })
    $fatal = $bad | Where-Object { $_.id -in 'python', 'packages', 'models', 'home' } | Select-Object -First 1
    if ($fatal) { Remove-Item -LiteralPath $Ready -Force; Stop-Setup $fatal.message $fatal.fix }
}
Write-JsonFile (Join-Path $AppData 'install.json') ([ordered]@{ schema = 1; home = $Root.Replace('\', '/') })
$script:Lock.Dispose()
$script:Done = $script:Total; Set-Progress 1
if ($Json) { Write-Event ([ordered]@{ event = 'done'; home = $Root.Replace('\', '/') }); exit 0 }
Write-Host ''
if ($bad) { Write-Host 'The setup is done, but the check found problems. See "To fix" above.' -ForegroundColor Yellow; exit 2 }
Write-Host 'The tracker is ready.' -ForegroundColor Green
exit 0
