@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%run_learn_from_reviews.ps1" %*
exit /b %ERRORLEVEL%
