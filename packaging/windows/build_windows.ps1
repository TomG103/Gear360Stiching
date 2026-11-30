$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$Version = "1.0.0"

Set-Location $RepoRoot

$env:OPENGEAR360_ONEFILE = "1"
pyinstaller --noconfirm --clean (Join-Path $RepoRoot "packaging\pyinstaller\opengear360.spec")

$SrcExe = Join-Path $RepoRoot "dist\OpenGear360.exe"
$OutExe = Join-Path $RepoRoot "dist\OpenGear360-$Version-windows-x86_64.exe"
if (Test-Path $OutExe) { Remove-Item $OutExe -Force }
Move-Item $SrcExe $OutExe
Write-Host "Windows executable created: $OutExe"
