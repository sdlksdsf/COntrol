@echo off
title PC Control - Fast Local AI Agent (No Supabase)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [PC-Control] Creating virtual environment...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)

.venv\Scripts\python.exe run.py agent
pause
