@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-ilearner.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Failed to launch iLearner. See error details above.
    pause
    exit /b %ERRORLEVEL%
)
