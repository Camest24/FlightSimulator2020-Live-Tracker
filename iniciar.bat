@echo off
title MSFS Live Tracker
cd /d "%~dp0"

echo Cerrando cualquier proceso viejo que siga escuchando en el puerto 5001...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr :5001 ^| findstr LISTENING') do (
    taskkill /PID %%p /F >nul 2>&1
)

echo Verificando dependencias...
pip install -r requirements.txt >nul 2>&1

echo Arrancando MSFS Live Tracker en http://localhost:5001 ...
python app.py

rem Codigo 0 = se cerro sola porque se cerro MSFS: la ventana se cierra tambien.
rem Cualquier otro = error: pausa para poder leerlo.
if errorlevel 1 pause
