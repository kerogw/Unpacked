@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Discord Data Viewer - re-import
cd /d "%~dp0"
rem Rebuilds the database from a data package. Usage:
rem   reingest.bat                      (uses the package found last time / newest on Desktop or Downloads)
rem   reingest.bat "D:\path\package.zip"
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo   Run start.bat once first.
  pause
  exit /b 1
)
"%VPY%" -X utf8 -m app.ingest --force %*
pause
endlocal
