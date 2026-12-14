@echo off
REM ATC DataHub - LAN server (config.lan.json, 0.0.0.0:5000). Keep this window open.
REM v3.7.34: fix port check (/C: exact match, avoid 50005 false-positive) + clear stale PID.
cd /d E:\atc_datahub

REM Exact port 5000: /C: matches whole string incl. trailing space, excludes 50005/15000.
netstat -ano | findstr /C:":5000 " | findstr "LISTENING" >nul
if %errorlevel%==0 (
  echo Service is already running on port 5000.
  echo Open http://192.168.2.90:5000/
  pause
  exit /b 0
)

REM Port free => stale PID file. On Windows os.kill(pid,0) terminates process, so clear it first.
if exist E:\tmp\aftn_web.pid del /q E:\tmp\aftn_web.pid >nul 2>&1

set PYTHONUTF8=1
echo Starting ATC DataHub LAN mode ... http://192.168.2.90:5000/
.venv\Scripts\python.exe -u -m aftn_web -c config.lan.json --log-dir logs
pause
