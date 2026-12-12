@echo off
setlocal
cd /d "%~dp0"
set "OPENCODE_EXE=%APPDATA%\npm\node_modules\@opencode\cli\bin\opencode.exe"
if not exist "%OPENCODE_EXE%" (
  echo OpenCode CLI topilmadi: "%OPENCODE_EXE%"
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$k=[string]$env:OPENROUTER_API_KEY; if($k.Length -gt 0 -and [int][char]$k[0] -eq 22){$env:OPENROUTER_API_KEY=$k.Substring(1)}; Set-Location -LiteralPath '%~dp0'; & '%APPDATA%\npm\node_modules\@opencode\cli\bin\opencode.exe' --standalone"
endlocal
