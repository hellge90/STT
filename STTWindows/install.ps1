# STT Dictation installer for Windows 10/11. Started by Install.bat; no admin rights needed.
$ErrorActionPreference = "Stop"
$Src  = $PSScriptRoot                                             # the unzipped download
$Dir  = Join-Path $env:LOCALAPPDATA "Programs\STTDictation"        # where it is installed
$Data = Join-Path $env:LOCALAPPDATA "STTDictation"                 # log and state
$Venv = Join-Path $Dir ".venv"
$PyW  = Join-Path $Venv "Scripts\pythonw.exe"
$Py   = Join-Path $Venv "Scripts\python.exe"

function Say($t)  { Write-Host "`n==> $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "`n$t" -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
trap { Fail "Something went wrong: $_" }  # show the error instead of closing the window

# A click in a console window selects text, which freezes the install until a key is pressed: turn that off
try {
    $k = Add-Type -Name Con -Namespace Stt -PassThru -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int n);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);
"@
    $h = $k::GetStdHandle(-10); $m = [uint32]0
    if ($k::GetConsoleMode($h, [ref]$m)) { [void]$k::SetConsoleMode($h, ($m -band (-bnot 0x40)) -bor 0x80) }
} catch {}

# 1. Python 3.12 -------------------------------------------------------------
Say "1/5 Python 3.12"
function Find-Python {
    $c = @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe")
    foreach ($p in $c) { if (Test-Path $p) { return $p } }
    try { $p = & py -3.12 -c "import sys; print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } } catch {}
    return $null
}
$Base = Find-Python
if (-not $Base -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host "Installing Python 3.12 (just for this user)..."
    try { winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements } catch {}
    $Base = Find-Python
}
if (-not $Base) {
    # No winget (normal on a fresh Windows 10), or it failed: use the installer from python.org
    Write-Host "Downloading Python 3.12 from python.org and installing it (just for this user)..."
    $Setup = Join-Path $env:TEMP "stt-python-3.12.10-amd64.exe"
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = "SilentlyContinue"  # the progress bar makes the download many times slower
        Invoke-WebRequest "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" -OutFile $Setup -UseBasicParsing
        $sig = Get-AuthenticodeSignature $Setup
        if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Python Software Foundation") { throw "the downloaded file is not signed by Python" }
        $p = Start-Process $Setup -ArgumentList "/quiet InstallAllUsers=0 PrependPath=0 Include_test=0" -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw "the Python installer returned error $($p.ExitCode)" }
    } catch { Write-Host "$_" -ForegroundColor Yellow }
    Remove-Item $Setup -Force -ErrorAction SilentlyContinue
    $Base = Find-Python
}
if (-not $Base) { Fail "Python did not install. Install Python 3.12 (64-bit) from https://www.python.org/downloads/release/python-31210/ and run Install.bat again." }
Write-Host "Using $Base"

# Copy the program to its own folder, so the download can be deleted afterwards ---
function Stop-Stt {
    # only pythonw: the number in the file could belong to another program by now
    $f = Join-Path $Data "stt.pid"
    if (Test-Path $f) { Get-Process -Id ([int](Get-Content $f)) -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "python*" } | Stop-Process -Force -ErrorAction SilentlyContinue }
    Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "STT Dictation" } | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep 1
}
Stop-Stt
New-Item -ItemType Directory -Path $Dir -Force | Out-Null
if ($Src -ne $Dir) {
    foreach ($f in "stt_windows.py", "settings_window.py", "presets.py", "report.py", "stt.ico", "Uninstall.bat", "README.md", "how-it-works.png") {
        Copy-Item (Join-Path $Src $f) $Dir -Force
        Unblock-File (Join-Path $Dir $f)
    }
    if (-not (Test-Path (Join-Path $Dir "settings.ini"))) { Copy-Item (Join-Path $Src "settings.ini") $Dir }  # keep your settings when updating
}

# 2. Packages ------------------------------------------------------------------
Say "2/5 Speech recognition packages (a few minutes the first time)"
if (-not (Test-Path $Py)) { & $Base -m venv $Venv }
& $Py -m pip install -q --upgrade pip
& $Py -m pip install -q faster-whisper sounddevice numpy "msvc-runtime==14.51.36231"
if ($LASTEXITCODE -ne 0) { Fail "Installing packages failed. Check the internet connection and try again." }
# msvc-runtime = Microsoft's Visual C++ files, which a fresh Windows lacks. Python must be told where they are.
$DllDir = "import os,sys; os.add_dll_directory(os.path.join(sys.prefix,'Scripts')); "
& $Py -c ($DllDir + "import faster_whisper, sounddevice")
if ($LASTEXITCODE -ne 0) { Fail "The speech recognition packages were installed but don't start. The error is shown above." }
$Gpu = $false
try { $name = & nvidia-smi --query-gpu=name --format=csv,noheader 2>$null; if ($LASTEXITCODE -eq 0 -and $name) { $Gpu = $true } } catch {}
if ($Gpu) {
    Write-Host "NVIDIA GPU found: $($name | Select-Object -First 1). Installing GPU libraries..."
    & $Py -m pip install -q nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
} else {
    Write-Host "No NVIDIA GPU found: it will run on the processor with a smaller model (a bit slower)." -ForegroundColor Yellow
}

# 3. Model -----------------------------------------------------------------------
function Get-Setting($name) {
    $line = Get-Content (Join-Path $Dir "settings.ini") | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -First 1
    $value = if ($line) { ($line -split '=', 2)[1].Trim() }
    if ($value) { $value } else { "auto" }
}
# presets.py looks at the PC's specs, unless you picked a model yourself
$Model = & $Py -c ($DllDir + "sys.path.insert(0, sys.argv[1]); import presets; print(presets.model_to_download(*sys.argv[2:]))") $Dir (Get-Setting "model") (Get-Setting "device") (Get-Setting "language") (Get-Setting "languages") | Select-Object -Last 1
if ($LASTEXITCODE -ne 0 -or -not $Model) { Fail "Could not pick a speech model. The error is shown above." }
Say "3/5 Downloading Whisper model '$Model' (once; up to 1.6 GB)"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$ModelPath = & $Py -c ($DllDir + "from faster_whisper.utils import download_model; print(download_model('$Model'))") | Select-Object -Last 1
if ($LASTEXITCODE -ne 0) { Fail "Model download failed. Check the internet connection and try again." }

# 4. Shortcuts: start with Windows + Start menu --------------------------------
Say "4/5 Start with Windows, Start menu and Settings -> Apps"
$Shell = New-Object -ComObject WScript.Shell
$Programs = [Environment]::GetFolderPath("Programs")
Remove-Item (Join-Path $Programs "STT Dictation - *.lnk") -Force -ErrorAction SilentlyContinue  # from older versions
function New-Link($path, $script, $text) {
    $s = $Shell.CreateShortcut($path)
    $s.TargetPath = $PyW
    $s.Arguments = "`"$(Join-Path $Dir $script)`""
    $s.WorkingDirectory = $Dir
    $s.IconLocation = Join-Path $Dir "stt.ico"
    $s.Description = $text
    $s.Save()
}
New-Link (Join-Path ([Environment]::GetFolderPath("Startup")) "STT Dictation.lnk") "stt_windows.py" "Voice typing in the background"
New-Link (Join-Path $Programs "STT Dictation.lnk") "settings_window.py" "Voice typing: status, hotkey and settings"

# Entry in Settings -> Apps -> Installed apps (per user, so no admin rights needed)
function Get-Bytes($path) {
    [long](Get-ChildItem $path -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
}
$Bytes = Get-Bytes $Dir
if ($ModelPath -and (Test-Path $ModelPath.Trim())) { $Bytes += Get-Bytes (Split-Path (Split-Path $ModelPath.Trim())) }
$Key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\STTDictation"
New-Item -Path $Key -Force | Out-Null
$Values = @{
    DisplayName     = "STT Dictation"
    DisplayVersion  = "1.3"
    DisplayIcon     = (Join-Path $Dir "stt.ico")
    Publisher       = "STT Dictation"
    Comments        = "Press a hotkey, talk, press it again: your words are typed"
    InstallLocation = $Dir
    InstallDate     = (Get-Date -Format "yyyyMMdd")
    UninstallString = "`"$env:ComSpec`" /c `"`"$(Join-Path $Dir 'Uninstall.bat')`"`""
}
foreach ($name in $Values.Keys) { New-ItemProperty -Path $Key -Name $name -Value $Values[$name] -PropertyType String -Force | Out-Null }
New-ItemProperty -Path $Key -Name EstimatedSize -Value ([int]($Bytes / 1KB)) -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $Key -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $Key -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null

# 5. Start it now ------------------------------------------------------------------
Say "5/5 Starting STT Dictation"
Start-Process -FilePath $PyW -ArgumentList "`"$(Join-Path $Dir 'settings_window.py')`"" -WorkingDirectory $Dir
Write-Host "`nDone! The STT Dictation window opens now: when it says Ready, press the hotkey and talk." -ForegroundColor Green
Write-Host "Everything is in that window: hotkey, language, silence timer, uninstall."
Write-Host "To open it later: press the Windows key and type  stt"
Write-Host "It starts by itself with Windows. You can delete the folder you unzipped."
Write-Host "`nThis window closes by itself in 15 seconds."
Start-Sleep 15
