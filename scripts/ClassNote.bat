@echo off
setlocal DisableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
for %%I in ("%~dp0..") do set "APP_ROOT=%%~fI"
if not exist "%APP_ROOT%\.venv\Scripts\pythonw.exe" exit /b 1
start "" "%APP_ROOT%\.venv\Scripts\pythonw.exe" -B "%~dp0gui.py" %*
exit /b %errorlevel%
