@echo off
REM Corre todas las pruebas automaticas (Python y JavaScript).
REM No necesita MSFS abierto ni toca tus vuelos guardados.
cd /d "%~dp0"
echo.
echo === Pruebas de Python (servidor) ===
python -m pytest
set ERR_PY=%ERRORLEVEL%
echo.
echo === Pruebas de JavaScript (pagina) ===
node --test "tests_js/*.test.js"
set ERR_JS=%ERRORLEVEL%
echo.
if %ERR_PY%==0 if %ERR_JS%==0 (echo TODO EN VERDE) else (echo HAY PRUEBAS FALLANDO: revisar arriba)
pause
