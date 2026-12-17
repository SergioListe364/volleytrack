@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VolleyTrack (con movil)
echo Si Windows pregunta por el firewall, pulsa "Permitir" en redes privadas.
call iniciar.bat --red
