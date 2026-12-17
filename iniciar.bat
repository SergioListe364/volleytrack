@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VolleyTrack

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

if not exist .venv (
  echo Preparando VolleyTrack por primera vez. Puede tardar unos minutos...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo.
    echo No se encuentra Python. Instalalo desde https://www.python.org/downloads/
    echo y marca la casilla "Add python.exe to PATH" durante la instalacion.
    pause
    exit /b 1
  )
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\python -m volleytrack %*
pause
