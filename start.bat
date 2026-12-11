@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Unpacked
cd /d "%~dp0"

rem Double-click this file to start Unpacked. It opens in your web browser.
rem   start.bat                      start Unpacked (pick or import your package on the page that opens)
rem   start.bat "D:\package.zip"     import that package in this window first, then start

echo.
echo   Unpacked - your Discord data, on this computer only.
echo.

rem ---- Python: the copy that comes with the download first, then an installed Python 3.10+
set "PY="
if exist "%~dp0runtime\python.exe" set "PY=%~dp0runtime\python.exe"
if defined PY goto :have_python
for /f "delims=" %%i in ('py -3 -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else sys.exit(1)" 2^>nul') do set "PY=%%i"
if defined PY goto :have_python
for /f "delims=" %%i in ('python -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else sys.exit(1)" 2^>nul') do set "PY=%%i"
if defined PY goto :have_python

echo   Unpacked needs Python 3.10 or newer, and it was not found on this computer.
echo   (The Windows download from the Releases page has Python inside, so it needs nothing else.)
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
if "%~1"=="" goto :serve
"%PY%" -X utf8 -m app.ingest "%~1" --force
if not errorlevel 1 goto :serve
echo.
echo   The import did not finish. See the messages above.
pause
exit /b 1

:serve
"%PY%" -X utf8 -m app.server
if errorlevel 1 pause
endlocal
