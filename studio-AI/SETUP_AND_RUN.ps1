$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "===============================================" -ForegroundColor Cyan
Write-Host "  STUDIO AI - TAYYOR LOYIHA ISHGA TUSHIRUVCHI  " -ForegroundColor Cyan
Write-Host "===============================================" -ForegroundColor Cyan

$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
$UvExe = Join-Path $Root "tools\uv\uv.exe"

if (-not (Test-Path -LiteralPath $VenvPy)) {
    Write-Host "[1/3] Virtual muhit (.venv) yaratilmoqda..." -ForegroundColor Yellow
    if (Test-Path -LiteralPath $UvExe) {
        & $UvExe sync --group dev
    } else {
        $PyCmd = $null
        foreach ($cand in @("py -3.13", "py -3.12", "python")) {
            try {
                $parts = $cand.Split(" ")
                if ($parts.Length -eq 2) {
                    & $parts[0] $parts[1] --version | Out-Null
                } else {
                    & $parts[0] --version | Out-Null
                }
                $PyCmd = $cand
                break
            } catch {
            }
        }
        if (-not $PyCmd) {
            throw "Python 3.12 yoki 3.13 topilmadi. Avval Python o'rnating."
        }
        $parts = $PyCmd.Split(" ")
        if ($parts.Length -eq 2) {
            & $parts[0] $parts[1] -m venv .venv
        } else {
            & $parts[0] -m venv .venv
        }
        & $VenvPy -m pip install --upgrade pip
        & $VenvPy -m pip install -e ".[dev]"
    }
}

Write-Host "[2/3] Loyiha tekshirilmoqda (studio-ai doctor)..." -ForegroundColor Yellow
& $VenvPy -m wedding_editor doctor

Write-Host ""
$runTests = Read-Host "Barcha testlarni (pytest) ishga tushiramizmi? (ha/yoq)"
if ($runTests -match "^(ha|y|yes)$") {
    & $VenvPy -m pytest -q
}

Write-Host ""
$runGui = Read-Host "Grafik oynani (Studio AI GUI) ochamizmi? (ha/yoq)"
if ($runGui -match "^(ha|y|yes)$") {
    & $VenvPy -m wedding_editor gui
}
