@echo off
setlocal
title MSFS Live Tracker
cd /d "%~dp0"

echo Cerrando cualquier proceso viejo que siga escuchando en el puerto 5001...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr :5001 ^| findstr LISTENING') do (
    taskkill /PID %%p /F >nul 2>&1
)

echo Verificando dependencias...
pip install -r "%~dp0requirements.txt" >nul 2>&1

set "PROTO=https"
for %%a in (%*) do (
    if /I "%%~a"=="--no-https" set "PROTO=http"
    if /I "%%~a"=="--http" set "PROTO=http"
)
if "%MSFS_HTTPS%"=="0" set "PROTO=http"

if "%PROTO%"=="https" (
    if exist "%~dp0data\prueba\cert.pem" if exist "%~dp0data\prueba\key.pem" (
        set "MSFS_SSL_CERT=%~dp0data\prueba\cert.pem"
        set "MSFS_SSL_KEY=%~dp0data\prueba\key.pem"
    ) else if exist "%~dp0data\certs\cert.pem" if exist "%~dp0data\certs\key.pem" (
        set "MSFS_SSL_CERT=%~dp0data\certs\cert.pem"
        set "MSFS_SSL_KEY=%~dp0data\certs\key.pem"
    ) else if exist "%~dp0data\cert.pem" if exist "%~dp0data\key.pem" (
        set "MSFS_SSL_CERT=%~dp0data\cert.pem"
        set "MSFS_SSL_KEY=%~dp0data\key.pem"
    )
)

set "LAN_IP=192.168.1.14"
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /R /C:"IPv4"') do (
    for /f "tokens=1" %%b in ("%%a") do (
        echo %%b | findstr /B "127." >nul || set "LAN_IP=%%b"
    )
)

if "%PROTO%"=="https" (
    echo Arrancando MSFS Live Tracker en https://%LAN_IP%:5001 ^(y https://localhost:5001^)...
    if defined MSFS_SSL_CERT (
        echo ^(HTTPS activo con certificado local: %MSFS_SSL_CERT%^)
    ) else (
        echo ^(HTTPS activo en modo adhoc; pon cert.pem y key.pem en data\prueba\ o data\certs\. Usa --no-https o --http para HTTP^)
    )
) else (
    echo Arrancando MSFS Live Tracker en http://%LAN_IP%:5001 ^(y http://localhost:5001^)...
)
python "%~dp0app.py" %*

rem Codigo 0 = se cerro sola porque se cerro MSFS: la ventana se cierra tambien.
rem Cualquier otro = error: pausa para poder leerlo.
if errorlevel 1 pause
