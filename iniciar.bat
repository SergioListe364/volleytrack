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
  copy /y requirements.txt .venv\requisitos.txt >nul
)
rem Si cambian las dependencias (por ejemplo al actualizar la app), se instalan las nuevas.
fc /b requirements.txt .venv\requisitos.txt >nul 2>nul
if errorlevel 1 (
  echo Instalando lo nuevo de esta version...
  .venv\Scripts\python -m pip install -q -r requirements.txt
  copy /y requirements.txt .venv\requisitos.txt >nul
)
.venv\Scripts\python -m volleytrack %*
pause
