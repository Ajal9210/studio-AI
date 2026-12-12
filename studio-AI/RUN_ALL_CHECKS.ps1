$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $Root

try {
    Write-Host "=== 1. Synthetic E2E & Payment Verifiers ===" -ForegroundColor Cyan
    $env:PYTHONDONTWRITEBYTECODE = "1"
    python tools/synthetic_e2e_verify.py

    Write-Host "=== 2. Premiere CEP Extension JS Check ===" -ForegroundColor Cyan
    if (Get-Command node -ErrorAction SilentlyContinue) {
        node --check premiere-extension/main.js
        node --check premiere-extension/CSInterface.js
    } else {
        Write-Warning "Node.js topilmadi; CEP sintaksis tekshiruvi o'tkazib yuborildi."
    }

    Write-Host "=== 3. Desktop Dev Checks (ruff / mypy / pytest) ===" -ForegroundColor Cyan
    if (Test-Path ".venv\Scripts\python.exe") {
        & cmd /c DEV_CHECKS.cmd
    } else {
        Write-Warning ".venv topilmadi. Avval python -m venv .venv && pip install -r requirements.txt bajaring."
    }

    Write-Host "=== 4. Cloud FastAPI Tests ===" -ForegroundColor Cyan
    if (Get-Command pytest -ErrorAction SilentlyContinue) {
        pytest cloud/tests/test_cloud_api.py -q
    } else {
        Write-Warning "pytest topilmadi; cloud/tests/test_cloud_api.py o'tkazib yuborildi."
    }

    Write-Host "=== 5. Docker Compose Validation ===" -ForegroundColor Cyan
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        if (Test-Path ".env") {
            docker compose config --quiet
            Write-Host "Docker Compose konfiguratsiyasi to'g'ri." -ForegroundColor Green
        } else {
            Write-Warning ".env topilmadi. Avval 'python installer/generate_secrets.py --write' bajaring."
        }
    } else {
        Write-Warning "Docker topilmadi; compose tekshiruvi o'tkazib yuborildi."
    }

    Write-Host "Barcha mavjud Studio AI 1.0 tekshiruvlari yakunlandi." -ForegroundColor Green
} finally {
    Pop-Location
}
