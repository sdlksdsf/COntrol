@echo off
title PC Control - Arena.ai Remote Relay
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [PC-Control] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Python not found. Install Python 3.10+ first.
        pause
        exit /b 1
    )
    echo [PC-Control] Installing dependencies...
    .venv\Scripts\pip.exe install -r requirements.txt
)

if not exist ".env" (
    echo [PC-Control] Creating .env from .env.example...
    copy .env.example .env >nul
    echo Please paste your SUPABASE_URL and SUPABASE_SERVICE_KEY in Notepad, save, and re-run.
    notepad .env
    exit /b 0
)

echo [PC-Control] Connecting to Arena.ai via Supabase Relay...
.venv\Scripts\python.exe run.py supabase-relay
pause
