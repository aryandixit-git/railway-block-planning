@echo off
REM ==========================================================================
REM  SAMANVAY - double-click to start the app and get a public HTTPS link.
REM
REM  Builds the single-container image (SPA + API + Redis + RQ worker + Nginx),
REM  runs it on localhost:7860, then opens a Cloudflare Quick Tunnel and prints
REM  the public URL. Needs only Docker Desktop - cloudflared runs as a container.
REM ==========================================================================
setlocal enabledelayedexpansion
title SAMANVAY - public demo link
cd /d "%~dp0"

set "IMAGE=samanvay:local"
set "APP=samanvay"
set "TUN=samanvay-tunnel"
set "NET=samanvay-net"
set "PORT=7860"

echo ==============================================================
echo   SAMANVAY - starting the app and opening a public link
echo ==============================================================
echo.

REM ---- 1. Docker ---------------------------------------------------------
docker version >nul 2>&1
if not errorlevel 1 goto :docker_ok
echo [1/4] Docker Desktop is not running - launching it...
if not exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
    echo       Docker Desktop was not found. Install/start it, then run this again.
    goto :fail
)
start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
<nul set /p "=      waiting for the Docker engine"
for /l %%i in (1,1,60) do (
    ping -n 4 127.0.0.1 >nul
    docker version >nul 2>&1 && goto :docker_ready
    <nul set /p "=."
)
echo.
echo       Docker did not become ready. Start Docker Desktop manually, then retry.
goto :fail
:docker_ready
echo  ok
:docker_ok
echo [1/4] Docker is ready.

REM ---- 2. Image ----------------------------------------------------------
echo [2/4] Building the image (the FIRST run takes several minutes)...
docker build -t %IMAGE% .
if errorlevel 1 goto :fail

REM ---- 3. App container --------------------------------------------------
echo [3/4] Starting the app on http://localhost:%PORT%
docker network inspect %NET% >nul 2>&1 || docker network create %NET% >nul
docker rm -f %TUN% >nul 2>&1
docker rm -f %APP% >nul 2>&1
docker run -d --name %APP% --network %NET% -p %PORT%:%PORT% %IMAGE% >nul
if errorlevel 1 goto :fail
<nul set /p "=      seeding the demo database"
for /l %%i in (1,1,150) do (
    curl -sf http://127.0.0.1:%PORT%/api/health >nul 2>&1 && goto :app_ok
    <nul set /p "=."
    ping -n 3 127.0.0.1 >nul
)
echo.
echo       The app did not come up. Last 30 log lines:
docker logs --tail 30 %APP%
goto :fail
:app_ok
echo  ok

REM ---- 4. Public tunnel --------------------------------------------------
echo [4/4] Opening the Cloudflare tunnel...
docker run -d --rm --name %TUN% --network %NET% cloudflare/cloudflared:latest tunnel --no-autoupdate --url http://%APP%:%PORT% >nul
if errorlevel 1 goto :fail
REM cloudflared prints the URL to its log, so poll `docker logs` for it rather
REM than making the user read the tunnel banner. No ^ escaping here: everything
REM after -Command is inside double quotes, so cmd leaves > and | alone.
for /f "usebackq delims=" %%U in (`powershell -NoProfile -Command "for($i=0;$i -lt 45;$i++){$t=(docker logs %TUN% 2>&1 | Out-String); if($t -match 'https://[a-z0-9-]+\.trycloudflare\.com'){$matches[0];break}; Start-Sleep -Seconds 2}"`) do set "URL=%%U"
if not defined URL (
    echo       No tunnel URL appeared. Tunnel log:
    docker logs --tail 30 %TUN%
    goto :fail
)

echo !URL!| clip

REM cloudflared logs the hostname the moment the tunnel registers, which is a
REM second or two before Cloudflare's DNS starts answering for it. Opening the
REM browser at that point gets DNS_PROBE_POSSIBLE and the browser caches the
REM failure - so wait for the link to actually answer first.
<nul set /p "=      waiting for the link to go live"
for /l %%i in (1,1,30) do (
    curl -sf --max-time 5 "!URL!/api/health" >nul 2>&1 && goto :link_ok
    <nul set /p "=."
    ping -n 3 127.0.0.1 >nul
)
echo.
echo       Registered but not answering yet - wait a few seconds and reload.
goto :show
:link_ok
echo  ok
:show
start "" "!URL!"
echo.
echo ==============================================================
echo   PUBLIC LINK   !URL!
echo   LOGIN         planner1  /  Demo@12345
echo ==============================================================
echo.
echo   Copied to your clipboard and opened in your browser.
echo   Anyone with the link can reach it, from any network.
echo   Local address: http://localhost:%PORT%
echo.
echo   Press any key to SHUT DOWN the app and close the link...
pause >nul
docker rm -f %TUN% >nul 2>&1
docker rm -f %APP% >nul 2>&1
echo Stopped.
exit /b 0

:fail
echo.
echo --------------------------------------------------------------
echo  FAILED - see the messages above.
echo --------------------------------------------------------------
echo Press any key to close...
pause >nul
exit /b 1
