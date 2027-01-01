@echo off
chcp 65001 >nul
title MSFS Live Tracker - Fotos de cabinas
cd /d "%~dp0"
python tools\fotos_cabina.py %*
if not errorlevel 1 start "" "data\fotos_cabina"
echo.
pause
