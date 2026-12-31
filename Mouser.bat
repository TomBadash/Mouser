@echo off
title Mouser - MX Master 3S
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [Mouser] Virtual environment not found: .venv\Scripts\python.exe
    echo [Mouser] Create it once from the project folder:
    echo     python -m venv .venv
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)
".venv\Scripts\python.exe" main_qml.py %*
if errorlevel 1 pause
