@echo off
REM ATC DataHub - stop LAN server on port 5000. Companion to start_lan.bat.
REM CRLF + ASCII only (cmd.exe cannot parse LF line endings / UTF-8 comments).
cd /d E:\atc_datahub

REM Locate the PID listening on port 5000. /C:":5000 " is an exact whole-string
REM match (trailing space included) so 50005 / 15000 are never mistaken for 5000.
set "PID5000="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:":5000 " ^| findstr "LISTENING"') do set "PID5000=%%P"

if not defined PID5000 goto NO_SERVER

REM Safety: only stop a python process, never an unrelated program holding the port.
tasklist /FI "PID eq %PID5000%" /FO CSV /NH | findstr /I "python.exe" >nul
if errorlevel 1 (
  echo Port 5000 is held by a non-python process, PID %PID5000%.
  echo Refusing to stop it. Please check manually.
  pause
  exit /b 1
)

echo Stopping ATC DataHub LAN server (PID %PID5000%) ...
taskkill /PID %PID5000% /F >nul 2>&1
if errorlevel 1 (
  echo Failed to stop PID %PID5000% - it may have already exited.
) else (
  echo Server stopped.
)
if exist E:\tmp\aftn_web.pid del /q E:\tmp\aftn_web.pid >nul 2>&1
pause
exit /b 0

:NO_SERVER
echo No ATC DataHub server listening on port 5000.
REM Clear a stale PID file left behind by a previous forced stop.
if exist E:\tmp\aftn_web.pid (
  del /q E:\tmp\aftn_web.pid >nul 2>&1
  echo Stale PID file removed.
)
pause
exit /b 0
