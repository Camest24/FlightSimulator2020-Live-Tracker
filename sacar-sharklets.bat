@echo off
chcp 65001 >nul
title MSFS Live Tracker - Sacar sharklets
cd /d "%~dp0"
python tools\sacar_sharklets.py %*
if not errorlevel 1 start "" "data\sharklets\muestra.jpg"
echo.
pause
