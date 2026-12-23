@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VolleyTrack

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

rem Cada ordenador tiene su propio entorno de Python (.venv-NOMBRE_DEL_PC): asi la carpeta
rem funciona aunque se lleve en un disco externo de un PC a otro.
set VENV=.venv-%COMPUTERNAME%

rem Entorno antiguo (.venv): si funciona en este PC, se aprovecha; si no, se deja aparte.
if not exist "%VENV%" if exist .venv (
  .venv\Scripts\python -c "import sys" >nul 2>nul
  if not errorlevel 1 (
    move .venv "%VENV%" >nul
  ) else (
    echo El entorno de Python de esta carpeta se creo en otro ordenador. Se prepara uno nuevo para este.
  )
)

rem Si el entorno de este PC esta roto (por ejemplo, se actualizo o desinstalo Python), se rehace.
if exist "%VENV%" (
  "%VENV%\Scripts\python" -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo El entorno de Python no funciona. Se prepara uno nuevo...
    rmdir /s /q "%VENV%"
  )
)

if not exist "%VENV%" (
  echo Preparando VolleyTrack en este ordenador. Puede tardar unos minutos...
  %PY% -m venv "%VENV%"
  if errorlevel 1 (
    echo.
    echo No se encuentra Python. Instalalo desde https://www.python.org/downloads/
    echo y marca la casilla "Add python.exe to PATH" durante la instalacion.
    pause
    exit /b 1
  )
  "%VENV%\Scripts\python" -m pip install --upgrade pip
  "%VENV%\Scripts\python" -m pip install -r requirements.txt
  copy /y requirements.txt "%VENV%\requisitos.txt" >nul
  echo.
  echo Para la IA completa ^(detectar jugadores^), cierra VolleyTrack y ejecuta instalar-ia.bat
)
rem Si cambian las dependencias (por ejemplo al actualizar la app), se instalan las nuevas.
fc /b requirements.txt "%VENV%\requisitos.txt" >nul 2>nul
if errorlevel 1 (
  echo Instalando lo nuevo de esta version...
  "%VENV%\Scripts\python" -m pip install -q -r requirements.txt
  copy /y requirements.txt "%VENV%\requisitos.txt" >nul
)
"%VENV%\Scripts\python" -m volleytrack %*
pause
