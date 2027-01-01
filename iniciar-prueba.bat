@echo off
chcp 65001 >nul
title MSFS Live Tracker - Pruebas (sin MSFS)
cd /d "%~dp0"
REM El menu, el puerto y el navegador estan en tools\iniciar_prueba.py; las opciones, en tools\pruebas.json.
REM Tambien directo: iniciar-prueba.bat spotting      Sin HTTPS: iniciar-prueba.bat --http
python "%~dp0tools\iniciar_prueba.py" %*
if errorlevel 1 pause
