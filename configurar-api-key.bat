@echo off
setlocal EnableExtensions
title Configurar API Keys - MSFS Live Tracker
cd /d "%~dp0"

echo ============================================================
echo   Configurar API Keys (MSFS Live Tracker - Cabina Viva)
echo ============================================================
echo.
echo Pega tu API key y presiona Enter.
echo Si alguna no la tienes, dejala vacia y presiona Enter para saltarla.
echo.
echo - GROQ_API_KEY   : sirve para AMBOS (microfono STT en iPad + IA en cabina)
echo - GEMINI_API_KEY : opcional (reacciones IA con Gemini Flash)
echo - OPENAI_API_KEY : opcional (respaldo STT Whisper)
echo.

set "GROQ_IN="
set /p "GROQ_IN=Pega tu GROQ_API_KEY (o Enter para mantener/saltar): "
set "GEMINI_IN="
set /p "GEMINI_IN=Pega tu GEMINI_API_KEY (opcional, Enter para saltar): "
set "OPENAI_IN="
set /p "OPENAI_IN=Pega tu OPENAI_API_KEY (opcional, Enter para saltar): "

if not exist "%~dp0data" mkdir "%~dp0data"

set "ENV_FILE=%~dp0data\api_keys.env"
set "SAVED=0"

if defined GROQ_IN (
    set "GROQ_IN=%GROQ_IN:"=%"
    setx GROQ_API_KEY "%GROQ_IN%" >nul
    set "SAVED=1"
    echo [OK] GROQ_API_KEY guardada en variables de usuario de Windows.
)
if defined GEMINI_IN (
    set "GEMINI_IN=%GEMINI_IN:"=%"
    setx GEMINI_API_KEY "%GEMINI_IN%" >nul
    set "SAVED=1"
    echo [OK] GEMINI_API_KEY guardada en variables de usuario de Windows.
)
if defined OPENAI_IN (
    set "OPENAI_IN=%OPENAI_IN:"=%"
    setx OPENAI_API_KEY "%OPENAI_IN%" >nul
    set "SAVED=1"
    echo [OK] OPENAI_API_KEY guardada en variables de usuario de Windows.
)

if "%SAVED%"=="0" (
    echo.
    echo No se ingreso ninguna clave nueva. No se hicieron cambios.
    echo.
    pause
    exit /b 0
)

python -c "import os, pathlib; p = pathlib.Path(r'%ENV_FILE%'); vals = {}; [vals.__setitem__(l.split('=',1)[0].strip(), l.split('=',1)[1].strip()) for l in (p.read_text(encoding='utf-8').splitlines() if p.is_file() else []) if '=' in l and not l.strip().startswith('#')]; [vals.__setitem__(k, os.environ[k].strip()) for k in ('GROQ_IN','GEMINI_IN','OPENAI_IN') if os.environ.get(k,'').strip()]; mapa = {'GROQ_IN':'GROQ_API_KEY','GEMINI_IN':'GEMINI_API_KEY','OPENAI_IN':'OPENAI_API_KEY'}; out = {mapa.get(k,k): v for k, v in vals.items() if v}; p.write_text('# Claves locales (ignoradas por git)\n' + ''.join(f'{k}={v}\n' for k, v in sorted(out.items())), encoding='utf-8'); print('[OK] Guardado tambien en:', p); print('[OK] Claves activas:', ', '.join(sorted(out.keys())))"

echo.
echo Listo! Ya queda activa en:
echo   - iniciar.bat (modo real con MSFS)
echo   - iniciar-prueba.bat (modo prueba sin MSFS)
echo   - /api/stt (microfono directo en iPad) y /api/anuncio_voz (IA)
echo   - Cualquier consola nueva de Windows
echo.
echo Nota: si ya tenias iniciar.bat o iniciar-prueba.bat abierto, cierralo y vuelvelo a abrir.
echo.
pause
