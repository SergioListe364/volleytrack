@echo off
chcp 65001 >nul
cd /d "%~dp0"
set VENV=.venv-%COMPUTERNAME%
if not exist "%VENV%" (
  echo Ejecuta primero iniciar.bat una vez.
  pause
  exit /b 1
)
echo Antes de seguir, CIERRA VolleyTrack (su ventana negra de consola): si esta abierta, la instalacion falla.
pause
echo Instalando la IA completa (YOLO + PyTorch, unos 1-2 GB). Paciencia...
"%VENV%\Scripts\python" -m pip install -r requirements-ia.txt
if errorlevel 1 (
  echo.
  echo La instalacion ha fallado. Comprueba que VolleyTrack esta cerrado y vuelve a intentarlo.
  pause
  exit /b 1
)
echo.
echo Listo. Vuelve a abrir VolleyTrack con iniciar.bat
pause
