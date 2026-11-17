@echo off
setlocal
cd /d "%~dp0"
set "PY=%CD%\.venv\Scripts\python.exe"
set "RUFF=%CD%\.venv\Scripts\ruff.exe"
set "MYPY=%CD%\.venv\Scripts\mypy.exe"
if not exist "%PY%" (
  echo Python environment not found. Run: tools\uv\uv.exe sync --frozen --group dev
  exit /b 2
)
if not exist "%RUFF%" (
  echo Ruff not found. Run: tools\uv\uv.exe sync --frozen --group dev
  exit /b 2
)
echo [1/4] Ruff checks
"%RUFF%" check src tests backend || exit /b 1
echo [2/4] Python compile check
"%PY%" -m compileall -q src backend tests tools\sync_validation || exit /b 1
echo [3/4] Full synthetic regression suite
set "PYTHONDONTWRITEBYTECODE=1"
"%PY%" -m pytest -q --disable-warnings --maxfail=1 || exit /b 1
if exist "%MYPY%" (
  echo [4/4] Strict typing checks
  "%MYPY%" --strict src\wedding_editor\licensing backend\licensing src\wedding_editor\updater backend\updates || exit /b 1
  "%MYPY%" --strict src\wedding_editor\orchestration || exit /b 1
) else (
  echo [4/4] mypy not installed; strict typing check skipped.
)
echo ALL AVAILABLE SYNTHETIC CHECKS PASSED
echo NOTE: This does not replace Windows installer, Premiere Pro, Media Encoder or real-workstation acceptance.
endlocal
