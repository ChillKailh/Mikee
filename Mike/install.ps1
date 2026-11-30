# Установка Mike на компьютер с Windows 10/11.
# Запуск: правый клик -> «Выполнить с помощью PowerShell»
#   или: powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$app = Join-Path $root "mike"
Write-Host "=== Установка Mike (локальный Ollama) ===" -ForegroundColor Cyan

# 1. Python
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "Нужен Python 3.13 с python.org и включённым Add Python to PATH." -ForegroundColor Red
    exit 1
}
$pythonVersion = python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0) { throw "Не удалось определить версию Python." }
$versionParts = $pythonVersion.Split('.')
if ([int]$versionParts[0] -ne 3 -or [int]$versionParts[1] -ne 13) {
    Write-Host "Для этого набора зависимостей Mike требуется проверенная версия Python 3.13.x." -ForegroundColor Red
    exit 1
}
Write-Host "Python: $(python --version)"

# 2. Ollama — локальный движок всех моделей Mike
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
    Write-Host "Ollama не найдена. Установите её с https://ollama.com/download/windows, затем запустите этот установщик снова." -ForegroundColor Yellow
    exit 1
}
$ollamaVersion = ollama --version 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "Ollama найдена, но не запускается. Проверьте установку и повторите." -ForegroundColor Red
    exit 1
}
Write-Host $ollamaVersion
$models = @("qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "qwen3.5:9b-q4_K_M")
$modelSizesGB = @{
    "qwen3.5:2b-q4_K_M" = 2.0
    "qwen3.5:4b-q4_K_M" = 3.5
    "qwen3.5:9b-q4_K_M" = 7.0
}
$installed = ollama list 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "Ollama не отвечает. Запустите Ollama и повторите установку." -ForegroundColor Red
    exit 1
}
$installedText = $installed -join [Environment]::NewLine
$missingModels = @()
foreach ($model in $models) {
    $pattern = "(?m)^\s*" + [regex]::Escape($model) + "\s"
    if ($installedText -match $pattern) {
        Write-Host "Модель уже установлена: $model" -ForegroundColor DarkGray
    } else {
        $missingModels += $model
    }
}
# Модели Ollama могут храниться не на диске Mike: учитываем OLLAMA_MODELS,
# а если он не задан — стандартную папку профиля пользователя.
$modelRoot = if ($env:OLLAMA_MODELS) {
    [Environment]::ExpandEnvironmentVariables($env:OLLAMA_MODELS.Trim().Trim('"'))
} else {
    Join-Path $env:USERPROFILE ".ollama\models"
}
if (-not [System.IO.Path]::IsPathRooted($modelRoot)) {
    throw "Путь OLLAMA_MODELS должен быть абсолютным: $modelRoot"
}
$modelRoot = [System.IO.Path]::GetFullPath($modelRoot)
if (Test-Path -LiteralPath $modelRoot -PathType Leaf) {
    throw "OLLAMA_MODELS должен указывать на папку, а не на файл: $modelRoot"
}
$storageRoot = $modelRoot
while (-not (Test-Path -LiteralPath $storageRoot)) {
    $parent = Split-Path -Parent $storageRoot
    if (-not $parent -or $parent -eq $storageRoot) {
        throw "Не удалось определить диск хранилища Ollama: $modelRoot"
    }
    $storageRoot = $parent
}
$volumeRoot = [System.IO.Path]::GetPathRoot($storageRoot)
if (-not $volumeRoot) {
    throw "Не удалось определить том хранилища Ollama: $storageRoot"
}
$driveInfo = [System.IO.DriveInfo]::new($volumeRoot)
if (-not $driveInfo.IsReady) {
    throw "Том хранилища Ollama недоступен: $volumeRoot"
}
$freeGB = [math]::Floor($driveInfo.AvailableFreeSpace / 1GB)
$requiredGB = 0
if ($missingModels.Count -gt 0) {
    $requiredGB = 3
    foreach ($model in $missingModels) {
        $requiredGB += $modelSizesGB[$model]
    }
    $requiredGB = [math]::Ceiling($requiredGB)
}
if ($freeGB -lt $requiredGB) {
    Write-Host "В хранилище Ollama ($modelRoot) доступно $freeGB ГБ, а для недостающих моделей и запаса рекомендуется $requiredGB ГБ. Освободите место и повторите." -ForegroundColor Red
    exit 1
}
Write-Host "Свободно на диске моделей Ollama ($storageRoot): $freeGB ГБ"
foreach ($model in $missingModels) {
    Write-Host "Загружаю $model. Модель 9B занимает несколько гигабайт; при нехватке VRAM Ollama может использовать CPU." -ForegroundColor Cyan
    ollama pull $model
    if ($LASTEXITCODE -ne 0) { throw "Не удалось загрузить модель $model" }
}

# 3. Python-библиотеки
Write-Host "Устанавливаю библиотеки Mike..."
python -m pip install --upgrade pip | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Не удалось обновить pip." }
python -m pip install -r (Join-Path $app "requirements.lock")
if ($LASTEXITCODE -ne 0) { throw "Не удалось установить зависимости из requirements.lock." }
$gpu = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($gpu) {
    Write-Host "Найдена NVIDIA — ставлю библиотеки CUDA для Whisper (необязательно, около 1 ГБ)..."
    python -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "CUDA-библиотеки не установлены; Mike продолжит работать на CPU." -ForegroundColor Yellow
    }
}

# 4. Ярлыки: рабочий стол и меню «Пуск»
$pythonExe = (Get-Command python).Source
$pythonw = Join-Path (Split-Path $pythonExe) "pythonw.exe"
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    $pythonw = $pythonExe
    Write-Host "pythonw.exe не найден; ярлыки будут открывать консоль Python." -ForegroundColor Yellow
}
$startPrograms = Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs'
$shortcutDirs = @([Environment]::GetFolderPath('Desktop'))
try {
    if (-not (Test-Path -LiteralPath $startPrograms -PathType Container)) {
        New-Item -ItemType Directory -Path $startPrograms -Force -ErrorAction Stop | Out-Null
    }
    $shortcutDirs += $startPrograms
} catch {
    Write-Host ("Меню «Пуск» недоступно: " + $_.Exception.Message) -ForegroundColor Yellow
}
$createdShortcuts = 0
try {
    $ws = New-Object -ComObject WScript.Shell -ErrorAction Stop
    foreach ($dir in $shortcutDirs) {
        if (-not $dir -or -not (Test-Path -LiteralPath $dir -PathType Container)) {
            Write-Host ("Папка ярлыков недоступна: " + $dir) -ForegroundColor Yellow
            continue
        }
        try {
            $shortcut = $ws.CreateShortcut((Join-Path $dir 'Mike.lnk'))
            $shortcut.TargetPath = $pythonw
            $shortcut.Arguments = '"' + $app + '\mike.py" --show'
            $shortcut.WorkingDirectory = $app
            $shortcut.IconLocation = "C:\Windows\System32\shell32.dll,138"
            $shortcut.Description = "Голосовой ассистент Mike"
            $shortcut.Save()
            $createdShortcuts += 1
        } catch {
            Write-Host ("Не удалось создать ярлык в " + $dir + ": " + $_.Exception.Message) -ForegroundColor Yellow
        }
    }
} catch {
    Write-Host ("Создание ярлыков недоступно: " + $_.Exception.Message) -ForegroundColor Yellow
}
if ($createdShortcuts -eq 0) {
    Write-Host ("Ярлыки не созданы. Mike установлен; команда запуска: python " + $app + "\mike.py") -ForegroundColor Yellow
} else {
    Write-Host ("Создано ярлыков: " + $createdShortcuts + ".")
}

# 5. Автозапуск
$env:MIKE_INSTALL_APP = $app
python -c "import os,sys; sys.path.insert(0, os.environ['MIKE_INSTALL_APP']); import settings; settings.save({'AUTOSTART': True})"
$autostartExitCode = $LASTEXITCODE
Remove-Item Env:\MIKE_INSTALL_APP -ErrorAction SilentlyContinue
if ($autostartExitCode -ne 0) {
    throw ("Не удалось включить автозапуск Mike (код Python: " + $autostartExitCode + "). Приложение установлено; автозапуск можно включить в настройках.")
}
Write-Host "Автозапуск включён (отключается в настройках Mike)."

Write-Host ""
Write-Host "Готово! Основной ИИ Mike работает через локальные модели Ollama." -ForegroundColor Green
Write-Host "Веб-поиск, Fish Audio и подключённые MCP могут использовать внешние сервисы." -ForegroundColor Yellow
Write-Host "Голос Fish Audio: ключ API в mike\fish_api_key.txt; без него работает офлайн-голос Piper." -ForegroundColor Green
Write-Host "Запуск: ярлык «Mike». Веб-поиск и подключение MCP описаны в README.md." -ForegroundColor Green
