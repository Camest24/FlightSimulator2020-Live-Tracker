# Handoff y Guía de Extensión — `cabina-carrera`

Base estable de referencia: commit `7f54506` en la rama `cabina-carrera`.

## 1. Flujo de ramas y respaldo
- Mantener `cabina-carrera` como base estable y probada.
- Para futuras funciones o experimentos, crear ramas cortas desde `cabina-carrera` (por ejemplo `feat/...` o `fix/...`) en lugar de acumular cambios directos.
- Respaldo temporal de notas locales fuera del repo: `..\_cuarentena_fs2020_20261217\` (conservar hasta validar varios vuelos reales en iPad).

## 2. Modelos de IA, variables y seguridad
- **Configuración local:** `configurar-api-key.bat` guarda `GROQ_API_KEY` (y opcionales `GEMINI_API_KEY`, `OPENAI_API_KEY`) en variables de usuario de Windows y en `data/api_keys.env` (ignorado en `.gitignore`).
- **Modelo Groq activo:** por defecto `openai/gpt-oss-20b`, configurable con `GROQ_MODEL` (entorno o `data/api_keys.env`), con reintento automático sobre `IA_GROQ_MODELOS_RESPALDO` ante `404`/`model_not_found` o `decommissioned`.
- **Fallback y trazabilidad:** ante cualquier error de red/429/503/timeout/JSON inválido, `/api/anuncio_voz` cae limpio a `server/datos/cabina_viva.json` sin bloquear `lock_cabina`. Los logs de consola pasan siempre por `_sanitizar_log()` en `server/pasajeros.py` para redactar secretos (`[REDACTED]`).

## 3. Invariantes intocables
- **Aislamiento UI:** no romper la separación ni eventos de `#aero-btn`, `#aero-modal` y `#aero-aviso`, ni el orden clásico de scripts, `btn-3d` o `plane-3d.js` (protegidos por `tests/test_protecciones.py`).
- **Infraestructura HTTPS / arranque:** no modificar `iniciar.bat`, `iniciar-prueba.bat`, certificados `mkcert` (`data/prueba/cert.pem`, `key.pem`) ni `data/api_keys.env` salvo bug bloqueante comprobado.
- **Secretos:** jamás versionar `data/api_keys.env` ni certificados locales; mantener `.gitignore` alineado.

## 4. Guía de extensión segura para futuros cambios
- **Nuevas reglas de cabina / IA (`server/pasajeros.py`, `server/cabina.py`, `server/despacho.py`, `server/servicio.py`):**
  - Añadir pruebas de contrato en `tests/` y casos de caos/regresión (UTF-8 con tildes/emojis, JSON truncado, no-mutación ante fallos de Groq, y preservación de desvíos frente a `.PLN` viejos).
- **Cambios de frontend iPad/Safari (`static/js/cabina.js`, `static/js/pasajeros.js`, `static/js/despacho.js`):**
  - Validar en `tests_js/` los contadores monotónicos `cabPedirSeq`/`paxPedirSeq` (respuestas fuera de orden y errores HTTP 500/abort), `cabMute` (`cabPanicMute` bloqueando `cabSiguiente`, TTS y cues) y límites de `colaReacciones` (`CAB_REAC_MAX = 4`, tope pendiente `12`, deduplicación por `turno_id` y firma normalizada).

## 5. Comandos exactos de verificación
```powershell
python -m pytest -q
node --test "tests_js/*.test.js"
python -m pyflakes app.py server/ tools/
```
