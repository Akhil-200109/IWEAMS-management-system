@echo off
cd /d "%~dp0"
title IWEAMS

set PY=
py -3 -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set PY=py -3
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set PY=python
if not defined PY goto nopython

if not exist .venv\Scripts\python.exe (
  echo Setting up for the first time. This takes a few minutes...
  %PY% -m venv .venv || goto failed
)
.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto failed
if not exist .env .venv\Scripts\python.exe setup_env.py || goto failed
.venv\Scripts\python.exe manage.py migrate --verbosity 0 || goto failed
.venv\Scripts\python.exe manage.py seed_demo || goto failed

echo.
echo IWEAMS is at http://127.0.0.1:8000
echo Sample logins are in demo-logins.txt. Close this window to stop.
echo.
start "" http://127.0.0.1:8000
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
goto end

:nopython
echo IWEAMS needs Python 3.12 or newer. Install it from https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" in the installer, then open start.bat again.
goto end

:failed
echo.
echo Setup stopped because of the error above.

:end
pause
