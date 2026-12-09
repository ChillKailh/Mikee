# Сборка Windows-приложения Mike и установщика Mike-Setup.exe
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    python -m pip install --upgrade pyinstaller
    python -m PyInstaller --noconfirm --clean installer/mike.spec
    $iscc = Get-Command iscc -ErrorAction SilentlyContinue
    if (-not $iscc -and (Test-Path "C:\Program Files (x86)\Inno Setup 6\ISCC.exe")) {
        $iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    }
    if ($iscc) {
        & $iscc installer/mike_installer.iss
        Write-Host "Установщик собран: Mike/dist/installer/Mike-Setup.exe"
    } else {
        Write-Warning "Inno Setup (ISCC.exe) не найден. Собран каталог dist/Mike/Mike.exe."
    }
} finally {
    Pop-Location
}
