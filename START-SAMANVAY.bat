@echo off
REM ==========================================================================
REM  SAMANVAY - double-click to run the whole stack on this machine.
REM
REM  Order:  Redis (Docker) -> FastAPI :8000 -> RQ worker -> Vite :5173
REM  then opens the dashboard and shuts all four down on any keypress.
REM
REM  Open http://localhost:5173 and NOT http://127.0.0.1:5173 - Vite binds IPv6
REM  first on this machine, so the 127.0.0.1 form is refused while localhost
REM  answers. The banner at the end prints the address to use.
REM
REM  The previous launcher built the 2.2 GB single-container image and opened a
REM  Cloudflare link (that path still works - see DEPLOY.md). It serves a
REM  frontend BAKED INTO the image at build time, so a UI fix that has not been
REM  rebuilt is invisible in the browser even though the page loads and the API
REM  answers. This launcher serves the working tree instead: what you see is
REM  what is on disk.
REM ==========================================================================
setlocal enabledelayedexpansion
title SAMANVAY - local stack
cd /d "%~dp0"

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "ROOTF=%ROOT:\=/%"
set "LOGS=%TEMP%\samanvay"
if not exist "%LOGS%" mkdir "%LOGS%" >nul 2>&1
set "REDIS=samanvay-redis"
set "STARTED_REDIS="
set "APIPID="
set "WORKERPID="
set "WEBPID="

REM ---- Environment every python process needs ------------------------------
REM Set here rather than in .env: config.py reads env_file=".env" relative to
REM the working directory, and the API runs from backend\ where there is none.
REM Real environment variables also outrank the dotenv, so this stays correct
REM if a backend\.env appears later.
set "DATABASE_URL=sqlite:///%ROOTF%/demo.db"
set "ALEMBIC_DATABASE_URL=sqlite:///%ROOTF%/demo.db"
set "REDIS_URL=redis://localhost:6379/0"
set "PYTHONPATH=%ROOT%;%ROOT%\backend"
set "PYTHONUNBUFFERED=1"

echo ==============================================================
echo   SAMANVAY - starting the local stack
echo ==============================================================
echo.
REM ---- 1. Interpreter ------------------------------------------------------
REM It has to be one with ortools. The .venv-test environment has sqlalchemy but
REM not ortools, and a worker started from it accepts optimization jobs and then
REM fails every one - which reads as a broken solver, not a wrong interpreter.
set "PY="
for %%C in ("%LOCALAPPDATA%\Programs\Python\Python314\python.exe" "python.exe") do (
    if not defined PY (
        "%%~C" -c "import fastapi, uvicorn, ortools, rq, simpy" >nul 2>&1 && set "PY=%%~C"
    )
)
if not defined PY (
    echo   No Python with the app's dependencies was found. Tried:
    echo     %LOCALAPPDATA%\Programs\Python\Python314\python.exe
    echo     python.exe on PATH
    echo   Install them with:  python -m pip install -r backend\requirements.txt
    goto :fail
)
for /f "delims=" %%V in ('"!PY!" -V 2^>^&1') do set "PYVER=%%V"
echo [1/6] !PYVER!
echo       !PY!

REM ---- 2. Redis ------------------------------------------------------------
REM Anything already answering on 6379 is good enough - a container from an
REM earlier run, or a native install. Docker Desktop is only woken if nothing is.
"!PY!" -c "import socket;socket.create_connection(('127.0.0.1',6379),1).close()" >nul 2>&1
if not errorlevel 1 (
    echo [2/6] Redis already reachable on :6379 - reusing it.
    goto :redis_ok
)
echo [2/6] Redis is not up yet - starting it in Docker.
docker version >nul 2>&1
if not errorlevel 1 goto :docker_up
echo       Docker is not running - starting Docker Desktop...
if not exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" goto :no_docker
start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
<nul set /p "=[2/6] waiting for the engine"
for /l %%i in (1,1,60) do (
    ping -n 4 127.0.0.1 >nul
    docker version >nul 2>&1 && goto :docker_ready
    <nul set /p "=."
)
echo.
goto :no_docker
:docker_ready
echo  ok
:docker_up
docker rm -f %REDIS% >nul 2>&1
docker run -d --name %REDIS% -p 6379:6379 redis:7-alpine >nul
if errorlevel 1 (
    echo       Could not start Redis. Something else may hold port 6379.
    goto :fail
)
set "STARTED_REDIS=1"
:redis_ok
if not defined STARTED_REDIS goto :redis_done
<nul set /p "=[2/6] waiting for Redis"
for /l %%i in (1,1,20) do (
    docker exec %REDIS% redis-cli ping 2>nul | findstr /i PONG >nul && goto :redis_live
    <nul set /p "=."
    ping -n 2 127.0.0.1 >nul
)
echo.
echo       Redis never answered PING.
goto :fail
:redis_live
echo  ok  ^(:6379^)
:redis_done

REM ---- 3. Clear anything left from a previous run ---------------------------
REM A worker left over from an earlier run keeps serving jobs with the code it
REM imported when it started, so a solver fix looks like it did not take. It has
REM no port to find it by, so match it on its command line.
call :kill_match "app.worker"
call :free_port 8000
call :free_port 5173
echo [3/6] Cleared stale API / worker / Vite processes.

REM ---- 4. Database ---------------------------------------------------------
REM Seeding is destructive (drop_all then create_all), so it only ever runs when
REM there is no demo.db at all. Delete demo.db yourself to force a fresh dataset.
if exist "%ROOT%\demo.db" (
    echo [4/6] Using the existing demo.db
) else (
    echo [4/6] No demo.db found - seeding the demo dataset, this takes a minute...
    "!PY!" -m data.generate_synthetic_data > "%LOGS%\seed.log" 2>&1
    if errorlevel 1 (
        echo       Seeding failed. Last 20 lines:
        powershell -NoProfile -Command "Get-Content -Tail 20 '%LOGS%\seed.log'"
        goto :fail
    )
    echo       ok
)

REM ---- 5. API + worker -----------------------------------------------------
call :spawn APIPID "!PY!" "-m,uvicorn,app.main:app,--host,127.0.0.1,--port,8000" "%ROOT%\backend" api
<nul set /p "=[5/6] waiting for the API"
for /l %%i in (1,1,40) do (
    curl -sf http://127.0.0.1:8000/health >nul 2>&1 && goto :api_ok
    <nul set /p "=."
    ping -n 2 127.0.0.1 >nul
)
echo.
echo       The API never answered /health. Last 20 lines:
powershell -NoProfile -Command "Get-Content -Tail 20 '%LOGS%\api.err'"
goto :fail
:api_ok
echo  ok  ^(http://127.0.0.1:8000/docs^)
call :spawn WORKERPID "!PY!" "-m,app.worker" "%ROOT%\backend" worker
<nul set /p "=[5/6] waiting for the worker"
for /l %%i in (1,1,25) do (
    findstr /i /c:"Listening on" "%LOGS%\worker.log" "%LOGS%\worker.err" >nul 2>&1 && goto :worker_ok
    <nul set /p "=."
    ping -n 2 127.0.0.1 >nul
)
echo.
echo       The worker never registered with Redis. Last 20 lines:
powershell -NoProfile -Command "Get-Content -Tail 20 '%LOGS%\worker.err'"
goto :fail
:worker_ok
echo  ok  ^(queues: optimization, simulation^)

REM ---- 6. Frontend ---------------------------------------------------------
where npm >nul 2>&1
if errorlevel 1 (
    echo   npm was not found - install Node.js LTS, then run this again.
    goto :fail
)
if not exist "%ROOT%\frontend\node_modules" (
    echo [6/6] Installing frontend packages, first run only...
    pushd "%ROOT%\frontend"
    call npm install
    popd
)
call :spawn WEBPID "cmd.exe" "/c,npm run dev" "%ROOT%\frontend" web
<nul set /p "=[6/6] waiting for Vite"
for /l %%i in (1,1,40) do (
    curl -sf http://localhost:5173/ >nul 2>&1 && goto :web_ok
    <nul set /p "=."
    ping -n 2 127.0.0.1 >nul
)
echo.
echo       Vite never served the page. Last 20 lines:
powershell -NoProfile -Command "Get-Content -Tail 20 '%LOGS%\web.log'"
goto :fail
:web_ok
echo  ok

REM The check the old launcher never made. The dashboard reaches the API through
REM Vite's /api proxy, so a page that loads is not the same as a page that works:
REM if the proxy is not up, every screen renders empty and login fails. Verify it
REM here rather than letting the browser be the one to find out.
curl -sf http://localhost:5173/api/health >nul 2>&1
if errorlevel 1 (
    echo       Vite is serving but /api does not reach the API.
    echo       Check %LOGS%\web.log and %LOGS%\api.err
    goto :fail
)
echo       /api proxy verified.
start "" "http://localhost:5173"
echo.
echo ==============================================================
echo   SAMANVAY      http://localhost:5173
echo   API docs      http://127.0.0.1:8000/docs
echo.
echo   planner1  / Demo@12345    plans, optimizes, runs what-if
echo   approver1 / Demo@12345    approves - needs a 6-digit code
echo   viewer1   / Demo@12345    read-only
echo.
echo   MFA code      any TOTP app, secret JBSWY3DPEHPK3PXP
echo   Logs          %LOGS%
echo ==============================================================
echo.
echo   Press any key to SHUT DOWN the stack...
pause >nul

echo.
echo Stopping...
call :stop_all
echo Stopped.
exit /b 0

REM ---- helpers -------------------------------------------------------------

REM :spawn <pid-var> <exe> <comma,separated,args> <workdir> <log-stem>
REM Runs the process hidden with its output on disk and hands back the PID, so
REM the shutdown below can take the whole tree down without hunting windows.
REM
REM The PID travels through a file, NOT through a captured pipe. `for /f` reading
REM powershell's stdout deadlocks here: Start-Process launches the server with
REM handle inheritance on, so the server inherits the capture pipe's write end and
REM holds it for its whole life. powershell exits, the pipe never reaches EOF, and
REM the launcher hangs at [5/6] forever with a perfectly healthy API running.
:spawn
set "_ARGS=%~3"
set "_ARGS=!_ARGS:,=','!"
REM Truncate this stem's files first. The worker readiness check greps worker.log
REM for "Listening on"; a file left by an earlier run already contains that line,
REM so without this a worker that dies on import still reads as ready.
del /q "%LOGS%\%~5.log" "%LOGS%\%~5.err" "%LOGS%\%~5.pid" >nul 2>&1
powershell -NoProfile -Command "(Start-Process -FilePath '%~2' -ArgumentList '!_ARGS!' -WorkingDirectory '%~4' -PassThru -WindowStyle Hidden -RedirectStandardOutput '%LOGS%\%~5.log' -RedirectStandardError '%LOGS%\%~5.err').Id | Set-Content -Encoding ascii '%LOGS%\%~5.pid'" >nul 2>&1
set "%~1="
if exist "%LOGS%\%~5.pid" <"%LOGS%\%~5.pid" set /p "%~1="
goto :eof

REM :kill_match <command-line substring> - for processes with no port to find
REM them by. Excludes this powershell, whose own command line contains the
REM substring it is searching for.
:kill_match
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and ($_.Name -like 'python*' -or $_.Name -like 'node*') -and $_.CommandLine -like '*%~1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
goto :eof

:free_port
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:"LISTENING" ^| findstr /c:":%~1 "') do taskkill /F /PID %%P >nul 2>&1
goto :eof

:stop_all
if defined WEBPID taskkill /T /F /PID !WEBPID! >nul 2>&1
if defined WORKERPID taskkill /T /F /PID !WORKERPID! >nul 2>&1
if defined APIPID taskkill /T /F /PID !APIPID! >nul 2>&1
call :free_port 5173
call :free_port 8000
REM Ports catch the API and Vite even if a PID went missing; the worker has no
REM port, so it gets the command-line sweep whether or not WORKERPID was read.
call :kill_match "app.worker"
if defined STARTED_REDIS docker rm -f %REDIS% >nul 2>&1
goto :eof

:no_docker
echo.
echo   Redis is needed for the job queue, and Docker Desktop is how this
echo   machine runs it. Start Docker Desktop, then run this again.
goto :fail

:fail
echo.
echo --------------------------------------------------------------
echo  FAILED - see the messages above.  Logs: %LOGS%
echo --------------------------------------------------------------
call :stop_all
echo Press any key to close...
pause >nul
exit /b 1
