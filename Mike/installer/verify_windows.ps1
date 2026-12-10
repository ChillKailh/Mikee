<#
.SYNOPSIS
    One-click локальная приёмка Mike на Windows 11 (бэкап БД -> тесты -> GPU/Ollama benchmark -> Evaluation -> валидация матрицы требований).
.DESCRIPTION
    Запускается из корня репозитория Mikee на ПК пользователя (Windows 11 + RTX 4050).
    Никогда не скачивает и не удаляет модели Ollama автоматически и не модифицирует ветку main.
#>
[CmdletBinding()]
param(
    [switch]$SkipBenchmark,
    [switch]$SkipEval,
    [switch]$AllowNonWorkBranch,
    [string]$ReportPath = "windows_acceptance_report.md"
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    Write-Host "=== Mike Windows 11 Acceptance Kit ===" -ForegroundColor Cyan
    Write-Host "Репозиторий: $RepoRoot"

    $branch = (git rev-parse --abbrev-ref HEAD 2>$null).Trim()
    if (-not $AllowNonWorkBranch -and $branch -ne "mikee-unification-work") {
        throw "Ожидается ветка 'mikee-unification-work', текущая ветка: '$branch'. Используйте -AllowNonWorkBranch при необходимости."
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "Python не найден в PATH. Установите Python 3.11+ и добавьте в PATH."
    }

    Write-Host "[1/4] Резервное копирование пользовательских БД и настроек..." -ForegroundColor Yellow
    & python "Mike\installer\mike_setup.py" --backup
    if ($LASTEXITCODE -ne 0) {
        throw "Резервное копирование завершилось с кодом $LASTEXITCODE."
    }

    Write-Host "[2/4] Запуск полной приёмки Windows 11 (run_checks + local_doctor)..." -ForegroundColor Yellow
    $runnerArgs = @("Mike\tests\windows_acceptance_runner.py", "--out", $ReportPath)
    if (-not $SkipBenchmark) { $runnerArgs += "--benchmark" }
    if (-not $SkipEval) { $runnerArgs += "--eval" }

    & python @runnerArgs
    $runnerExit = $LASTEXITCODE
    Write-Host "Код возврата windows_acceptance_runner.py: $runnerExit"

    $jsonReport = [System.IO.Path]::ChangeExtension($ReportPath, ".json")
    if (-not (Test-Path $jsonReport)) {
        throw "Не найден JSON-отчёт приёмки: $jsonReport"
    }

    Write-Host "[3/4] Строгая fail-closed проверка отчёта и обновление docs/MIkee-requirements.md..." -ForegroundColor Yellow
    & python "Mike\tests\apply_acceptance_report.py" $jsonReport
    $applyExit = $LASTEXITCODE

    Write-Host "[4/4] Итог:" -ForegroundColor Green
    Write-Host "  Markdown-отчёт : $ReportPath"
    Write-Host "  JSON-отчёт     : $jsonReport"
    Write-Host "  Статус apply   : $applyExit (0 = матрица требований обновлена)"

    if ($runnerExit -ne 0 -or $applyExit -ne 0) {
        exit 1
    }
}
finally {
    Pop-Location
}
