@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Crear VolleyTrack.exe

rem Crea el programa de escritorio VolleyTrack.exe con todo dentro (también la IA)
rem y lo deja en la carpeta "programa", con un acceso directo en el escritorio.
rem Solo hace falta Python para crearlo; para usarlo, no.

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)
set BVENV=.venv-exe-%COMPUTERNAME%

if exist "%BVENV%" (
  "%BVENV%\Scripts\python" -c "import sys" >nul 2>nul
  if errorlevel 1 rmdir /s /q "%BVENV%"
)
if not exist "%BVENV%" (
  echo Preparando las herramientas para crear el programa. Puede tardar bastante la primera vez...
  %PY% -m venv "%BVENV%"
  if errorlevel 1 (
    echo No se encuentra Python. Instalalo desde https://www.python.org/downloads/
    pause
    exit /b 1
  )
)
"%BVENV%\Scripts\python" -m pip install -q --upgrade pip
"%BVENV%\Scripts\python" -m pip install -q -r requirements-ia.txt pyinstaller
if errorlevel 1 goto :error

echo Descargando los modelos de la IA...
"%BVENV%\Scripts\python" -c "from ultralytics import YOLO; YOLO('yolo11n.pt'); YOLO('yolo11s.pt')"
if errorlevel 1 goto :error

echo Descargando el descargador de videos (yt-dlp)...
if not exist build mkdir build
powershell -NoProfile -Command "Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe' -OutFile 'build\yt-dlp.exe'"
if errorlevel 1 goto :error

echo Creando VolleyTrack.exe...
"%BVENV%\Scripts\python" -m PyInstaller --noconfirm --clean VolleyTrack.spec
if errorlevel 1 goto :error

rem Copia el programa a "programa" sin tocar los datos que haya alli.
robocopy dist\VolleyTrack programa /MIR /XD datos /NFL /NDL /NJH /NJS /NP >nul
if %errorlevel% GEQ 8 goto :error

powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\VolleyTrack.lnk'); $s.TargetPath='%CD%\programa\VolleyTrack.exe'; $s.WorkingDirectory='%CD%\programa'; $s.IconLocation='%CD%\programa\VolleyTrack.exe,0'; $s.Save()"

echo.
echo Listo: %CD%\programa\VolleyTrack.exe
echo Tienes un acceso directo "VolleyTrack" en el escritorio.
pause
exit /b 0

:error
echo.
echo Algo ha fallado al crear el programa. Revisa los mensajes de arriba.
pause
exit /b 1
