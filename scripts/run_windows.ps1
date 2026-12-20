# G-HADRON 動作確認 GUI の起動 (Windows 10 / 11, 64bit)
param([string]$Ip = "192.168.144.240", [switch]$Check, [switch]$NoVideo)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Confirm-Step([string]$Text) { return (Read-Host "$Text [y/N]") -match '^[yY]' }

# --- uv (Python と依存パッケージの管理) ---
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv (the Python environment manager) was not found."
    if (-not (Confirm-Step "Install it from the official site (https://astral.sh/uv)?")) { exit 1 }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

# OS ごとに環境を分け、フォルダを Mac / Ubuntu と共有しても壊れないようにする
$env:UV_PROJECT_ENVIRONMENT = ".venv-windows"
uv sync --frozen --no-dev
if ($LASTEXITCODE -ne 0) { Write-Host "Could not install the dependencies."; exit 1 }
$python = Join-Path (Get-Location) ".venv-windows\Scripts\python.exe"

& $python -m ghadron_gui.check --ip $Ip
$rc = $LASTEXITCODE
if ($Check) { exit $rc }
if ($rc -eq 2) {
    Write-Host "Run network_windows.bat to set the PC IP address."
    if (-not (Confirm-Step "Open the GUI anyway?")) { exit $rc }
}
$guiArgs = @("-m", "ghadron_gui.app", "--ip", $Ip)
if ($NoVideo) { $guiArgs += "--no-video" }
& $python @guiArgs
exit $LASTEXITCODE
