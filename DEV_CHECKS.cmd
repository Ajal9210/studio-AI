@echo off
setlocal
cd /d "%~dp0"
set "PY=%CD%\.venv\Scripts\python.exe"
set "RUFF=%CD%\.venv\Scripts\ruff.exe"
if not exist "%PY%" (
  echo Python environment not found. Run: tools\uv\uv.exe sync --frozen --group dev
  exit /b 2
)
if not exist "%RUFF%" (
  echo Ruff not found. Run: tools\uv\uv.exe sync --frozen --group dev
  exit /b 2
)
echo [1/3] Ruff checks
"%RUFF%" check src tests backend || exit /b 1
echo [2/3] Python compile check
"%PY%" -m compileall -q src backend || exit /b 1
echo [3/3] Safety and core regression tests (synthetic only)
"%PY%" -m pytest -q tests\unit\test_safe_io.py tests\unit\test_policy.py tests\unit\test_manifest.py tests\unit\test_models.py tests\unit\test_creative_profiles.py tests\unit\test_automation.py || exit /b 1
echo ALL CHECKS PASSED
endlocal
