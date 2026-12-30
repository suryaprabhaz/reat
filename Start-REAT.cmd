@echo off
setlocal
title REAT - Private Telegram replay
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto done
)
".venv\Scripts\python.exe" -c "import telethon, pathlib, sys; sys.exit(('Telethon=='+telethon.__version__) != pathlib.Path('requirements.txt').read_text().strip())" 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto done
)
".venv\Scripts\python.exe" automatic.py %*
:done
pause
