@echo off
chcp 65001 >nul
title Newton ATS - Adaptador de Currículum
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Newton ATS] No se encontró el entorno virtual. Creándolo con Python 3.13...
    py -3.13 -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo.
echo Iniciando Newton ATS en http://127.0.0.1:8000 ...
echo No cierres esta ventana mientras uses la aplicacion.
echo.
start "" "http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
