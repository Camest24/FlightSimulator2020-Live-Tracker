@echo off
title MSFS Live Tracker - Prueba del modo aerolinea (sin MSFS)
cd /d "%~dp0"

echo Cerrando cualquier proceso viejo que siga escuchando en el puerto 5001...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr :5001 ^| findstr LISTENING') do (
    taskkill /PID %%p /F >nul 2>&1
)

echo Arrancando la prueba del modo aerolinea en http://localhost:5001 ...
echo (avion de mentira con botones; los vuelos van a data\prueba, no al historial real)
python tools\prueba_cabina.py

pause
