# OpenView Chess setup: installs the Python packages, downloads Stockfish 19 into engine\
# and puts an "OpenView Chess" shortcut on the desktop.
#   Run setup.bat (double-click), or:  powershell -ExecutionPolicy Bypass -File setup.ps1 [-NoShortcut]
param([switch]$NoShortcut)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }

# ---- Python -----------------------------------------------------------------
Step "Looking for Python 3.10 or newer"
$python = $null
foreach ($candidate in @('py', 'python', 'python3')) {
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $pyArgs = @()
    if ($candidate -eq 'py') { $pyArgs = @('-3') }
    try {
        $exe = & $cmd.Source @pyArgs -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
    } catch { $exe = '' }
    if ($exe -and (Test-Path $exe.Trim())) { $python = $exe.Trim(); break }
}
if (-not $python) {
    Write-Host "Python 3.10+ was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run setup again." -ForegroundColor Red
    exit 1
}
Write-Host "Using $python"

# ---- packages ---------------------------------------------------------------
Step "Installing the app's Python packages"
& $python -m pip install --disable-pip-version-check -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Write-Host "pip failed (see above)." -ForegroundColor Red; exit 1 }

# ---- Stockfish ----------------------------------------------------------------
$engine = Join-Path $root 'engine\stockfish.exe'
if (Test-Path $engine) {
    Step "Stockfish is already in engine\"
} else {
    Step "Downloading Stockfish 19 (about 80 MB) from the official release"
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x86-64' }
    $name = "stockfish-windows-$arch-universal"
    $url = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/$name.zip"
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("openview-sf-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp | Out-Null
    try {
        $zip = Join-Path $tmp 'stockfish.zip'
        $ProgressPreference = 'SilentlyContinue'      # the progress bar makes the download crawl
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $tmp
        $exe = Get-ChildItem -Path $tmp -Recurse -Filter "$name.exe" | Select-Object -First 1
        if (-not $exe) { throw "the download did not contain $name.exe" }
        Copy-Item $exe.FullName $engine
        $licence = Get-ChildItem -Path $tmp -Recurse -Filter 'Copying.txt' | Select-Object -First 1
        if ($licence) { Copy-Item $licence.FullName (Join-Path $root 'engine\STOCKFISH-LICENSE.txt') -Force }
        Write-Host "Saved engine\stockfish.exe"
    } finally {
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }
}

# ---- launcher + shortcut ------------------------------------------------------
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { $pythonw = $python }
# Start OpenView.bat runs the app with the same Python the packages went into.
[IO.File]::WriteAllText((Join-Path $root '.pythonw'), $pythonw)
if (-not $NoShortcut) {
    Step "Creating the desktop shortcut"
    $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'OpenView Chess.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $s = $shell.CreateShortcut($lnk)
    $s.TargetPath = $pythonw
    $s.Arguments = '"' + (Join-Path $root 'OpenView.py') + '"'
    $s.WorkingDirectory = $root
    $s.IconLocation = (Join-Path $root 'openview.ico') + ',0'
    $s.Description = 'OpenView Chess'
    $s.Save()
    Write-Host "Created $lnk"
}

$books = @(Get-ChildItem -Path (Join-Path $root 'books') -Filter '*.ovbook' -ErrorAction SilentlyContinue)
Step "Done"
if ($books.Count -eq 0) {
    Write-Host "No books yet: copy .ovbook files into the books folder before you start studying." -ForegroundColor Yellow
}
Write-Host "Start the app with the desktop shortcut, or Start OpenView.bat."
