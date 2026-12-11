@echo off
setlocal DisableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if not defined CLASSNOTE_PYTHON set "CLASSNOTE_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%CLASSNOTE_PYTHON%" (
 echo Set CLASSNOTE_PYTHON to an existing Python 3.12 x64 environment.
 exit /b 1
)
"%CLASSNOTE_PYTHON%" -B "%~dp0packaging\build.py" %*
exit /b %errorlevel%
