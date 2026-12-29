@echo off
setlocal
set "VENV_PY=%~dp0tools\forge-cli\.venv\Scripts\python.exe"
if exist "%VENV_PY%" (
    "%VENV_PY%" "%~dp0tools\forge-cli\forge.py" %*
) else (
    python "%~dp0tools\forge-cli\forge.py" %*
)
exit /b %ERRORLEVEL%
