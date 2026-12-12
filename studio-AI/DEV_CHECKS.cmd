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
echo [1/4] Ruff checks
"%RUFF%" check src tests backend cloud/app cloud/tests || exit /b 1
echo [2/4] Python compile check
"%PY%" -m compileall -q src backend cloud || exit /b 1
echo [3/4] Synthetic ecosystem harness
"%PY%" tools\synthetic_e2e_verify.py || exit /b 1
echo [4/4] Safety and full Studio AI regression tests (synthetic only)
"%PY%" -m pytest -q tests\unit\test_safe_io.py tests\unit\test_policy.py tests\unit\test_manifest.py tests\unit\test_models.py tests\unit\test_creative_profiles.py tests\unit\test_automation.py tests\unit\test_licensing.py tests\unit\test_creative_memory_and_preservation.py tests\unit\test_updater_install_and_rollback.py tests\unit\test_desktop_ecosystem_wiring.py tests\unit\test_eight_profiles_e2e.py tests\unit\test_render_transitions_and_loudnorm.py tests\unit\test_v3_pipeline_and_orchestration.py tests\unit\test_gui_services_extra.py tests\unit\test_gui_window.py || exit /b 1
echo ALL CHECKS PASSED
endlocal
