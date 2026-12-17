@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  echo Ejecuta primero iniciar.bat una vez.
  pause
  exit /b 1
)
echo Instalando la IA completa (YOLO + PyTorch, unos 1-2 GB). Paciencia...
.venv\Scripts\python -m pip install -r requirements-ia.txt
echo.
echo Listo. Vuelve a abrir VolleyTrack con iniciar.bat
pause
