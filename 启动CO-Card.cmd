@echo off
cd /d "%~dp0"
title CO Card
if not exist "runtime\python\python.exe" goto system
set "PY=%~dp0runtime\python\python.exe"
set "PYTHONDONTWRITEBYTECODE="
if not exist "p6\tests" goto prepare
if not exist "p5\tests" goto prepare
if not exist "p7\tests" goto prepare
goto run
:prepare
"%PY%" -u prepare_data.py
if errorlevel 1 goto fail
:run
"%PY%" -u server.py
if errorlevel 1 goto fail
exit /b 0
:system
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if errorlevel 1 pause
exit /b
:fail
pause
