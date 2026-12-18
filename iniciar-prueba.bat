@echo off
setlocal
title MSFS Live Tracker - Prueba del modo aerolinea (sin MSFS)
cd /d "%~dp0"

echo Cerrando cualquier proceso viejo que siga escuchando en el puerto 5001...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr :5001 ^| findstr LISTENING') do (
    taskkill /PID %%p /F >nul 2>&1
)

set "PROTO=https"
for %%a in (%*) do (
    if /I "%%~a"=="--no-https" set "PROTO=http"
    if /I "%%~a"=="--http" set "PROTO=http"
)
if "%MSFS_HTTPS%"=="0" set "PROTO=http"

set "CERT_PEM=%~dp0data\prueba\cert.pem"
set "KEY_PEM=%~dp0data\prueba\key.pem"
if "%PROTO%"=="https" (
    if exist "%CERT_PEM%" if exist "%KEY_PEM%" (
        set "MSFS_SSL_CERT=%CERT_PEM%"
        set "MSFS_SSL_KEY=%KEY_PEM%"
    )
)

set "LAN_IP=192.168.1.14"
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /R /C:"IPv4"') do (
    for /f "tokens=1" %%b in ("%%a") do (
        echo %%b | findstr /B "127." >nul || set "LAN_IP=%%b"
    )
)

if "%PROTO%"=="https" (
    echo Arrancando la prueba del modo aerolinea en https://%LAN_IP%:5001 ^(y https://localhost:5001^)...
    if defined MSFS_SSL_CERT (
        echo ^(HTTPS activo con certificado local: %MSFS_SSL_CERT%^)
    ) else (
        echo ^(HTTPS activo en modo adhoc; pon cert.pem y key.pem en data\prueba\ para mkcert. Usa --no-https o --http para HTTP^)
    )
) else (
    echo Arrancando la prueba del modo aerolinea en http://%LAN_IP%:5001 ^(y http://localhost:5001^)...
)
echo (avion de mentira con botones; los vuelos van a data\prueba, no al historial real)
python "%~dp0tools\prueba_cabina.py" %*

pause
