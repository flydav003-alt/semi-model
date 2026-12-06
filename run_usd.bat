@echo off
setlocal EnableExtensions
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
title Semiconductor model - USD daily

rem ============================================================
rem  USD 2x daily run (local only). Same as run_model.bat but does NOT write data\track
rem  (GitHub keeps the weekly track records). It DOES append today's USD target to data\track\usd2x_log.csv (out-of-sample log). Opens the report; click the "USD" tab in the top bar.
rem  Double-click this file. It will:
rem    1. create .venv and install packages (first run only)
rem    2. download data, run the model, build docs\index.html
rem    3. open the report in your browser
rem  Options:  run_usd.bat offline = reuse cached data, no download (USD price still needs the net)
rem  Optional: put your FinMind token in finmind_token.txt (one line)
rem ============================================================

set "OPT=--refresh --simple --no-track --usd-log"
if /i "%~1"=="offline" set "OPT=--simple --no-track --usd-log"

rem ---- 1. find a working Python 3 ----
set "PY="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [ERROR] Python 3 was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

rem ---- 2. virtual environment ----
if not exist ".venv\Scripts\python.exe" (
  echo [setup] creating .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] could not create .venv
    pause
    exit /b 1
  )
)
set "VPY=.venv\Scripts\python.exe"

rem ---- 3. packages (re-install only when requirements.txt changed) ----
fc /b requirements.txt .venv\requirements.installed >nul 2>nul
if errorlevel 1 (
  echo [setup] installing packages ...
  "%VPY%" -m pip install --upgrade pip >nul 2>nul
  "%VPY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] pip install failed. Check your internet connection.
    pause
    exit /b 1
  )
  copy /y requirements.txt .venv\requirements.installed >nul
)

rem ---- 4. optional FinMind token ----
if exist "finmind_token.txt" set /p FINMIND_TOKEN=<finmind_token.txt

rem ---- 5. run ----
echo [run] python run_all.py %OPT%
"%VPY%" run_all.py %OPT%
set "RC=%errorlevel%"

if "%RC%"=="0" goto :ok
if "%RC%"=="2" goto :stale
echo.
echo [ERROR] the run failed ^(code %RC%^). See the messages above.
pause
exit /b %RC%

:stale
echo.
echo [WARN] update failed this time. The report shows the LAST good result marked as stale.
echo Check your internet connection and run again.
start "" "docs\index.html"
pause
exit /b 2

:ok
echo.
echo [done] opening docs\index.html
start "" "docs\index.html"
timeout /t 5 >nul
exit /b 0
