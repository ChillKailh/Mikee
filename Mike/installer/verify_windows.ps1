<#
.SYNOPSIS
    One-click local acceptance runner for Mike on Windows 11.
.DESCRIPTION
    Runs from the Mikee repository root on Windows 11:
    1) Verifies branch (mikee-unification-work) and Python availability.
    2) Backs up user SQLite databases and settings (mike_setup.py --backup).
    3) Runs windows_acceptance_runner.py (--benchmark --eval).
    4) Runs fail-closed apply_acceptance_report.py to update docs/MIkee-requirements.md.
    Never auto-downloads or deletes Ollama models and never modifies main.
#>
[CmdletBinding()]
param(
    [switch]$SkipBenchmark,
    [switch]$SkipEval,
    [switch]$AllowNonWorkBranch,
    [switch]$Apply,
    [string]$ReportPath = "windows_acceptance_report.md"
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    Write-Host "=== Mike Windows 11 Acceptance Kit ===" -ForegroundColor Cyan
    Write-Host "Repository: $RepoRoot"

    $branch = (git rev-parse --abbrev-ref HEAD 2>$null).Trim()
    if (-not $AllowNonWorkBranch -and $branch -ne "mikee-unification-work") {
        throw "Expected branch 'mikee-unification-work', current branch is '$branch'. Pass -AllowNonWorkBranch to override."
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "Python was not found in PATH. Install Python 3.11+ and add it to PATH."
    }

    Write-Host "[1/4] Backing up user databases and settings..." -ForegroundColor Yellow
    & python "Mike\installer\mike_setup.py" --backup
    if ($LASTEXITCODE -ne 0) {
        throw "User data backup failed with exit code $LASTEXITCODE."
    }

    Write-Host "[2/4] Running full Windows 11 acceptance suite (run_checks + local_doctor)..." -ForegroundColor Yellow
    $runnerArgs = @("Mike\tests\windows_acceptance_runner.py", "--out", $ReportPath)
    if (-not $SkipBenchmark) { $runnerArgs += "--benchmark" }
    if (-not $SkipEval) { $runnerArgs += "--eval" }

    & python @runnerArgs
    $runnerExit = $LASTEXITCODE
    Write-Host "windows_acceptance_runner.py exit code: $runnerExit"

    $jsonReport = [System.IO.Path]::ChangeExtension($ReportPath, ".json")
    if (-not (Test-Path $jsonReport)) {
        throw "Acceptance JSON report not found: $jsonReport"
    }

    Write-Host "[3/4] Validating report (fail-closed) and updating docs/MIkee-requirements.md..." -ForegroundColor Yellow
    $applyArgs = @("Mike\tests\apply_acceptance_report.py", $jsonReport)
    if ($Apply) { $applyArgs += "--apply" }
    & python @applyArgs
    $applyExit = $LASTEXITCODE

    Write-Host "[4/4] Summary:" -ForegroundColor Green
    Write-Host "  Markdown report : $ReportPath"
    Write-Host "  JSON report     : $jsonReport"
    Write-Host "  Apply exit code : $applyExit (0 means requirements matrix updated)"

    if ($runnerExit -ne 0 -or $applyExit -ne 0) {
        exit 1
    }
}
finally {
    Pop-Location
}
