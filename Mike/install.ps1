# Установка Mike на компьютер с Windows 10/11.
# Запуск: правый клик по файлу -> «Выполнить с помощью PowerShell»
#   или в терминале:  powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$app = Join-Path $root "mike"
Write-Host "=== Установка Mike ===" -ForegroundColor Cyan

# 1. Python
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { Write-Host "Нужен Python 3.11+ с python.org (галочка «Add to PATH»)." -ForegroundColor Red; exit 1 }
Write-Host "Python: $(python --version)"

# 2. Библиотеки
Write-Host "Ставлю библиотеки (несколько минут)..."
python -m pip install --upgrade pip | Out-Null
python -m pip install -r (Join-Path $app "requirements.txt")
$gpu = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($gpu) {
    Write-Host "Найдена видеокарта NVIDIA - ставлю библиотеки CUDA для Whisper (необязательно, ~1 ГБ)..."
    python -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
}

# 3. Claude Code (мозг Mike)
$claude = Join-Path $env:USERPROFILE ".local\bin\claude.exe"
if (-not (Test-Path $claude)) {
    Write-Host "Ставлю Claude Code..."
    Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression
    Write-Host "Войдите в аккаунт Claude: в терминале выполните  claude  и следуйте подсказкам." -ForegroundColor Yellow
}

# 4. Ярлыки: рабочий стол и меню «Пуск»
$pythonw = Join-Path (Split-Path (Get-Command python).Source) "pythonw.exe"
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs'))) {
    $s = $ws.CreateShortcut((Join-Path $dir 'Mike.lnk'))
    $s.TargetPath = $pythonw
    $s.Arguments = "`"$app\mike.py`" --show"
    $s.WorkingDirectory = $app
    $s.IconLocation = "C:\Windows\System32\shell32.dll,138"
    $s.Description = "Голосовой ассистент Mike"
    $s.Save()
}
Write-Host "Ярлыки «Mike» созданы на рабочем столе и в меню «Пуск»."

# 5. Автозапуск
python -c "import sys; sys.path.insert(0, r'$app'); import settings; settings.save({'AUTOSTART': True})"
Write-Host "Автозапуск включён (отключается в настройках Mike)."

Write-Host ""
Write-Host "Готово! Голос «Джарвис» (Fish Audio): положите ключ API в mike\fish_api_key.txt," -ForegroundColor Green
Write-Host "иначе Mike будет говорить запасным офлайн-голосом. Запуск: ярлык «Mike»." -ForegroundColor Green
