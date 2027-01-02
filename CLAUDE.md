# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

MSFS Live Tracker: app web local (Flask + Mapbox GL JS con globo) que muestra en vivo el vuelo de Microsoft Flight Simulator 2020 sobre un mapa satelital. Windows, Python 3.9+, puerto 5001.

## Comandos

```
python app.py                    # app real, lee telemetría por SimConnect (o iniciar.bat)
python app.py --debug            # avión estático en SKRG, nunca toca SimConnect (iniciar-debug.bat)
python tools/demo_medellin.py    # vuelo falso completo SKRG -> KMIA en ~13 min, con reloader (iniciar-demo.bat)
python tools/iniciar_prueba.py   # menú de pruebas: se escoge una y abre sola en el navegador (iniciar-prueba.bat [id])
python tools/prueba_cabina.py    # modo aerolínea sin MSFS: avión de prueba con botones, datos en data/prueba/
python tools/volar_malcriado.py [n] [mal]  # n vuelos del piloto automático en un avión que pierde botones (mal: 0 a 1)
python tools/medir_telemetria.py [ref]   # telemetry_loop actual vs otro commit, con SimConnect falso
python -m pytest                 # pruebas del servidor (pip install -r requirements-dev.txt)
node --test "tests_js/*.test.js" # pruebas de la página (Node 18+); probar.bat corre las dos
```

- Pruebas: `tests/` (pytest, con un SimConnect falso en `tests/simfalso.py`) y `tests_js/` (node:test, con un navegador de mentira en `tests_js/entorno.js`). No necesitan MSFS ni internet y nunca tocan `data/` (ver `tests/LEEME.md`). Correr las dos después de cada cambio. `tests/test_protecciones.py` cuida lo que no se puede romper (botón 3D, contrato con la demo, orden de los scripts, que cada `fetch` del JS tenga su ruta). Si una prueba describe algo que todavía no se arregla, va con `xfail(strict=True)` (hoy no queda ninguna).
- **Al terminar algo que se ve en pantalla**, dejarlo en `ultimo` de `tools/pruebas.json` (título, página y qué mirar): es lo que abre Enter en `iniciar-prueba.bat`. `/?abre=cabina` (o otra pestaña del modo, o `#id` de un botón) abre directo ese menú, sin tutorial; `/ipad?abre=...` también.
- El modo de prueba tiene una barrita sobre el mapa (`#prb-vuelo`, solo en `tools/prueba_cabina.py`; la pidió el usuario): Iniciar vuelo, Ir a la pista, Ir en vuelo, Ir a aterrizar, velocidad y pausa. Sin viaje vuela SKRG-SKCL. El primer botón cambia el modelo y la librea (los de tu flota, `cambiar_avion`; manda sobre el avión del viaje hasta elegir «El del viaje»); en el aire vuelve a embarcar pasajeros, cosa que en un vuelo real nunca pasa.
- Con el modo de prueba, `https://localhost:5001/ipad` muestra la app en un marco de 1180×820 (o 1180×760, Safari): el usuario la mira así desde el Simple Browser de VS Code, que no comparte localStorage con Chrome (el tutorial de prueba arranca de nuevo y cancela el viaje).
- No hay linter ni paso de build (`python -m pyflakes app.py server/ tools/` da limpio). Para ver un cambio en pantalla: arrancar en `--debug` o con la demo y abrir http://localhost:5001.
- Cambios en `static/` o `templates/` se ven recargando el navegador. Cambios en Python requieren reiniciar el server (la demo se reinicia sola).
- Diagnóstico en vivo: `/api/live_airways_status`.
- `poner-clave-gemini.bat` (`tools/poner_clave_gemini.py`) prueba la clave de Gemini y la guarda en `data/api_keys.env` sin tocar las otras. La charla va primero por Groq.
- `node tools/mono_vista.js a320:14A [url] [puerto] [semilla] [segundos] [vuelo.json]` toca la vista al azar y avisa si algo se rompe; cada avión en su proceso.
- Toda prueba que abra Chrome pide su perfil con `require('./limpio.js').perfil('nombre-')` (`tools/limpio.js`), que lo borra al terminar aunque la maten: sin eso se juntaron 105 GB en `%TEMP%`.
- `fotos-cabina.bat` (`tools/fotos_cabina.py`; `--arbol` sin internet) dice qué cabinas detallar según lo que vuela el usuario y baja fotos para copiar el patrón a `PATRONES` (`static/vista/pintura.js`).
- Los `.bat` matan cualquier proceso que siga escuchando en :5001 antes de arrancar.
- `iniciar-con-msfs.pyw` lo lanza MSFS al abrir (vía `exe.xml`, con `pythonw`): arranca `python.exe app.py` sin ventana (`CREATE_NO_WINDOW`; bajo pythonw directo Werkzeug falla con WinError 6) y con `MSFS_LIVE_QUIET=1`. La salida va a `data/msfs-live.log`.

## Arquitectura

**Hilos del backend** (arrancan en el `__main__` de `app.py`): `telemetry_loop` (o `_debug_telemetry_loop` con `--debug`), `load_navdata` (descarga/carga OurAirports en `data/`), opcional `server/live_airways.run` (segunda conexión SimConnect con un `SimConnect.dll` moderno del SDK para pedir aerovías en vivo) y `_cerrar_con_msfs` (cierra la app al cerrar MSFS; no en `--debug`). La conexión extra es ctypes propia porque el dispatcher de python-simconnect no soporta respuestas de varios objetos con el mismo request id. Flask corre con `threaded=True`; todo acceso a estado compartido pasa por `lock` y todo acceso a SimConnect por `sim_lock`.

**Conexión con el simulador**: `telemetry_loop` en `app.py` crea `SimConnect()` + `AircraftRequests` + `AircraftEvents`, lee SimVars ~4 Hz y vuelca en `state`. Se reconecta tras 5 fallos seguidos; lat/lon en `None` (menú, pantalla de carga) NO cuenta como desconexión. Rumbo y banqueo llegan en radianes pese al nombre de la SimVar. **Cada `aq.get` espera ~1 frame del sim**: solo las 7 variables de movimiento se esperan en cada vuelta; el resto va en `SIMVARS_CADA_1S/3S/10S` y se lee sin esperar (`_leer_sin_esperar`). Una variable nueva va en esas listas salvo que mueva el avión en el mapa, o la posición vuelve a actualizarse más lento. Las escrituras al sim (teleport, hora, luces y demás eventos) pasan por `teleport_aircraft`/`set_sim_time`/`trigger_event` en `app.py`. El piloto automático solo lo toca el copiloto cuando se lo piden (`_Mando` en `app.py`, ver "El copiloto maneja el avión"); nunca en `telemetry_loop`.

**Regla clave de `server/core.py`** (leer su cabecera antes de mover código): ahí vive solo lo que se muta in situ (`state`, `route`, locks, rutas de archivos). Las variables que se reasignan con `global` (`sim_aq`, `sim_events`, `prev_sim_clock`, `fue_al_aire`...) y las funciones que las tocan se quedan en `app.py` a propósito: moverlas a otro módulo rompe en silencio (el otro módulo ve `None` para siempre).

**Contrato con la demo**: `tools/demo_medellin.py` hace `import app` y usa `app.state`, `app.lock`, `app.route`, `app.app`, `app.MAX_ROUTE_POINTS`, `app._haversine_nm` y `app.load_navdata`. Cualquier refactor de Python debe mantener esos atributos accesibles desde `app.py` (re-exportar si hace falta).

**Polling**: el frontend pide `/api/state` 10 veces/seg (`poll()` en `tools-ui.js`). Ese endpoint excluye la ruta a propósito (hasta 6000 puntos); la ruta va aparte por `/api/route` ~1 vez/seg. No volver a meterla en `/api/state`.

**Dónde está cada cosa**: el detalle vive en `docs/arquitectura/`. ANTES de cambiar código de una parte hay que leer su archivo entero: ahí están las decisiones del usuario y los errores que ya se pagaron.

| Si vas a tocar... | Lee primero |
|---|---|
| `templates/`, `main.css`, `partir.js` (pantalla partida), `suelo.js`, mapa, dock, historial, guardado, `server/entrega.py`, `flight_store.py`, `en_vuelo.py`, `archivos.py`, `repeticion.py` | `docs/arquitectura/mapa-y-datos.md` |
| despacho, `eventos.py`, carrera, perfiles, cabina (`puestos.js`), fases, crucero, pasajeros, charla, pasaporte, avión, METAR, imprevistos, especiales | `docs/arquitectura/aerolinea.md` |
| `copiloto.py`, `control.py`, `pmdg.py`, `voz.py`, `vista.py`, `lecciones.py`, `cabina.js` (voz y micrófono) | `docs/arquitectura/copiloto.md` |
| `plan_vuelo.py`, `piloto.py`, `oceano.py`, `vueltas.py`, `lnm.py`, `tierra.py`, `relieve.py`, `simbrief.py`, `cargar_*.py`, `plan.js`, `tierra.js` | `docs/arquitectura/plan-y-piloto.md` |
| `static/vista/`, `ventanilla`, `edificios`, `cielo`, `ondas`, `cine`, `youtube`, `spotify`, `destinos`, `fotos`, `planos` | `docs/arquitectura/vista.md` |
| ramas viejas, etapas, la otra PC, cámara de torre | `docs/arquitectura/historia.md` |

Al agregar o cambiar algo, el detalle se escribe en ese archivo. Aquí solo entra una regla de una línea, y solo si vale para todo el proyecto.

## Reglas que no se rompen

- **Frontend**: scripts clásicos en orden fijo y scope global; nada de `type="module"` ni bundler. Se usa desde un iPad horizontal (1180×820, táctil), sin botones de zoom.
- **Botón 3D** (`btn-3d`): no se toca, y `plane-3d.js` no se renombra. Sin relieve ni `standard-satellite` en el mapa.
- **Modo aerolínea**: todo vive en `#aero-btn` y su panel; nada en la barra, el engranaje, el resumen ni `showToast`. El usuario odia el espacio vacío.
- **Un viaje asignado** nunca lo pisa un plan de MSFS. El viaje vive solo en `data/despacho.json` y el avión cargado manda la aerolínea.
- **Control del avión**: solo cuando el usuario lo pide, con reglas fijas y nunca la IA. Una lectura vacía no significa «apagado», y solo se dice «listo» si se lee el cambio. Lo que el piloto mueve a mano no se le pisa.
- **La IA** nunca inventa cifras ni pasos de cabina, ni decide mirar la pantalla. La pantalla se mira solo cuando el usuario lo pide.
- **Datos de vuelo**: nunca inventar cartas, alturas ni suelo. Lo que falta se dice, y lo viejo (base de 2018) muestra su año.
- **La ventana de la vista es la del simulador**: no puede ser muy distinta de lo que muestra el juego, y nada interrumpe al pasajero. Lo primero son los fps.
- **Los secretos de la vista** (`detalles.js`) no se le cuentan al usuario, a menos que pregunte.
- **Tiempo acelerado**: todo lo que cuente tiempo o compare dos lecturas tiene que valer también a x4 (`tests/test_x4.py`).
- **Mapa**: revisar todo centro calculado con `project`/`unproject` antes de dárselo; un número infinito traba la página.
- **Archivos**: uno dañado se aparta y se vuelve al `.bak`, nunca se pisa. Los vuelos cortos son de verdad (los hace el hermano del usuario): no ocultarlos.
- **Privado**: tokens, claves y datos personales van en `data/`, fuera de git (el repo es público), nunca en el código ni en el chat. Nunca se inicia sesión por el usuario.
- **Los addons** del simulador no se modifican, `test/` (ChasePlane) no se descompila ni se copia, y nada de paquetes pirata de Navigraph.
- **No volver a agregar sin preguntar** lo que se sacó: tráfico IA, AIG, JetPhotos, SimBridge, clima en segundo plano, `/api/ap`, `/api/set`, `/api/camera_test`, `/api/parseroute`, `/api/reset`, dilemas, menú de Capas y Terreno 3D (`tests/test_limpieza_pendiente.py` vigila parte).
- **Vista 3D**: después de cualquier cambio, `node tools/probar_toques.js` en los nueve aviones, una silla por proceso.

## Estado y pendientes

Al 2026-12-30, rama `cabina-carrera` (en GitHub; `main` sigue en lo viejo, no pasarla sin preguntar).

- **Falta con el juego**: golpe de pista, turbulencia por fuerza G, reconocer la puerta, el control del copiloto y el piloto automático en cada familia de avión (repetir SKRG-SKPE, y las vueltas cuando va muy alto), la carga del avión y los umbrales de `fases.py`, `crucero.py` y `pasajeros.py`.
- **Falta en el iPad**: «Medir fps» y ver si la nitidez de 1,5 le gusta.
- **En curso**: las siete fases de `VistaPasajeros/PROMPT-live-tracker.md` están hechas (2026-12-30), más la pantalla Cabina rehecha, cambiar de pasajero desde adentro y la repetición corregida. Falta que el usuario las pruebe en el iPad.
- **Al final de todo**: GSX Pro. La cámara de torre quedó a medias (`historia.md`).
- `exe.xml` apunta al repo en Descargas: si el repo se mueve, actualizar la ruta.

## Convenciones (de `docs/CODESTYLE.md`)

- Comentarios en **español** que explican el *por qué* (decisiones, bugs ya resueltos). No traducirlos, resumirlos ni "limpiarlos" al mover código.
- Python: 4 espacios, `snake_case`, secciones con `# ----...` + título. JS: 2 espacios, `camelCase`, punto y coma siempre.
- Refactors estructurales y cambios de comportamiento van en commits separados.
- `docs/SPECS.md`, `docs/ROADMAP.md` y `docs/ROADMAP-web.md` tienen el contexto de la reorganización y lo pendiente.

## graft

El repo está indexado por graft (`.mcp.json` levanta el MCP con `npx @nanonets/graft mcp`). Las consultas en español con `graft ask` son léxicas y rinden poco: usar nombres de símbolos o términos del código (p. ej. `graft ask "SimConnect connect loop"`, `graft grep "telemetry_loop"`).
