@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Discord Data Viewer
cd /d "%~dp0"

rem Double-click this file to open the Discord Data Viewer.
rem   start.bat                      the launcher window (pick a package, import it, open the viewer)
rem   start.bat --console            the old console version, no window
rem   start.bat "D:\package.zip"     console version with that package

echo.
echo   Discord Data Viewer - everything stays on this computer.
echo.

rem ---- find Python 3.10+ (the "py" launcher first; the plain "python" may be the Microsoft Store stub)
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=python"
)
if defined PY goto :have_python

echo   This program needs Python 3.10 or newer. Python is free, and it was not found on this computer.
echo.
where winget >nul 2>&1 || goto :manual_python
set "ANS="
set /p "ANS=  Install Python 3.12 now with Windows' package manager (winget)? [Y/n] "
if /i "%ANS%"=="n" goto :manual_python
if /i "%ANS%"=="no" goto :manual_python
winget install --id Python.Python.3.12 --exact --source winget --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto :manual_python
echo.
echo   Python is installed. Close this window and double-click start.bat again.
echo.
pause
exit /b 0

:manual_python
echo.
echo   Install Python from https://www.python.org/downloads/
echo   In the installer, tick "Add python.exe to PATH". Then double-click start.bat again.
echo.
pause
exit /b 1

:have_python
rem ---- private environment in .venv (created once; rebuilt if the folder came from another PC)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1 || (
    echo   Rebuilding the private Python environment ^(this folder was moved or copied^) ...
    rmdir /s /q ".venv"
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo   Setting up a private Python environment in .venv - only needed the first time ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo   Could not create the environment.
    pause
    exit /b 1
  )
)
set "VPY=%~dp0.venv\Scripts\python.exe"

rem ---- requirements (standard library only, so this is offline and instant)
"%VPY%" -m pip install --disable-pip-version-check --no-input --quiet --no-index -r requirements.txt >nul 2>&1

rem ---- the launcher window, unless a package path or --console was given
if not "%~1"=="" goto :console
"%VPY%" -c "import tkinter" >nul 2>&1 || goto :no_tk
start "" "%~dp0.venv\Scripts\pythonw.exe" -X utf8 -m app.launcher
exit /b 0

:no_tk
echo   This Python has no Tkinter, so the launcher window cannot open. Using the console version.
echo   ^(Reinstall Python from python.org with "tcl/tk and IDLE" ticked to get the window.^)
echo.

:console
set "ARGS=%*"
if /i "%~1"=="--console" set "ARGS="

rem ---- import the data package if it has not been imported yet (or a newer one is found)
"%VPY%" -X utf8 -m app.ingest --if-needed %ARGS%
if errorlevel 1 (
  echo.
  echo   The import did not finish. See the messages above.
  pause
  exit /b 1
)

rem ---- start the local web app and open the browser
"%VPY%" -X utf8 -m app.server
if errorlevel 1 pause
endlocal
