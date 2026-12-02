# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

MSFS Live Tracker: app web local (Flask + MapLibre) que muestra en vivo el vuelo de Microsoft Flight Simulator 2020 sobre un mapa satelital. Windows, Python 3.9+, puerto 5001.

## Comandos

```
python app.py                    # app real, lee telemetría por SimConnect (o iniciar.bat)
python app.py --debug            # avión estático en SKRG, nunca toca SimConnect (iniciar-debug.bat)
python tools/demo_medellin.py    # vuelo falso en círculos sobre Medellín, con reloader (iniciar-demo.bat)
python tools/medir_telemetria.py [ref]   # telemetry_loop actual vs otro commit, con SimConnect falso
python tools/aig_modo.py estado|colombia|todo [--simulacro]   # flight plans de AIG que carga AIGTC
python tools/aig_modo.py instalar-tarea  # una vez: tarea programada que abre AIGTC elevado sin aviso de UAC
```

- No hay tests, linter ni paso de build. Para verificar un cambio: arrancar en `--debug` o con la demo y abrir http://localhost:5001.
- Cambios en `static/` o `templates/` se ven recargando el navegador. Cambios en Python requieren reiniciar el server (la demo se reinicia sola).
- Diagnóstico en vivo: `/api/live_airways_status`.
- Los `.bat` matan cualquier proceso que siga escuchando en :5001 antes de arrancar.
- `tools/aig_modo.py` (fuera de la app): con todo el tráfico mundial AIGTC tarda 6-10 min en cargar en cada arranque. El acceso directo "MSFS + AIG" del escritorio (`--abrir-msfs`) pregunta el modo (Colombia por defecto, tecla M = mundial), mueve los flight plans que sobran a `D:\AIG_apartados` y abre AIGTC y MSFS. En `exe.xml` AIGTC ya no se lanza directo sino vía `--preguntar` (respaldo si se abre MSFS desde Steam; respaldo del xml en `exe.xml.bak-aigmodo-20261101`). Antes de usar AIG Manager: modo `todo`. AIGTC SÍ necesita ser administrador (sin elevar no escribe su caché en ProgramData ni abre su WCF en :8733): se abre con la tarea programada si existe, si no con aviso de UAC.
- No matar a la fuerza la app que lanzó MSFS: su servicio de fotos (npm → wrangler → workerd, :8787) queda huérfano y Steam se queda en "Deteniendo". Para recargar Python, cerrar y abrir MSFS.
- `iniciar-con-msfs.pyw` lo lanza MSFS al abrir (vía `exe.xml`, con `pythonw`): arranca `python.exe app.py` sin ventana (`CREATE_NO_WINDOW`; bajo pythonw directo Werkzeug falla con WinError 6) y con `MSFS_LIVE_QUIET=1`. La salida va a `data/msfs-live.log`.

## Arquitectura

**Hilos del backend** (arrancan en el `__main__` de `app.py`): `telemetry_loop` (o `_debug_telemetry_loop` con `--debug`), `load_navdata` (descarga/carga OurAirports en `data/`), opcional `server/live_airways.run` (segunda conexión SimConnect con un `SimConnect.dll` moderno del SDK para pedir aerovías en vivo) y `server/traffic.run` (tercera conexión, tráfico IA por `RequestDataOnSimObjectType`; con `--debug` usa `run_debug`, que genera aviones falsos). Las conexiones extra son ctypes propias porque el dispatcher de python-simconnect no soporta respuestas de varios objetos con el mismo request id. Flask corre con `threaded=True`; todo acceso a estado compartido pasa por `lock` y todo acceso a SimConnect por `sim_lock`.

**Conexión con el simulador**: `telemetry_loop` en `app.py` crea `SimConnect()` + `AircraftRequests` + `AircraftEvents`, lee SimVars ~4 Hz y vuelca en `state`. Se reconecta tras 5 fallos seguidos; lat/lon en `None` (menú, pantalla de carga) NO cuenta como desconexión. Rumbo y banqueo llegan en radianes pese al nombre de la SimVar. **Cada `aq.get` espera ~1 frame del sim**: solo las 7 variables de movimiento se esperan en cada vuelta; el resto va en `SIMVARS_CADA_1S/3S/10S` y se lee sin esperar (`_leer_sin_esperar`). Una variable nueva va en esas listas salvo que mueva el avión en el mapa, o la posición vuelve a actualizarse más lento. Las escrituras al sim (teleport, AP, hora, eventos) pasan por `trigger_event`/`teleport_aircraft`/`set_autopilot`/etc. en `app.py`.

**Regla clave de `server/core.py`** (leer su cabecera antes de mover código): ahí vive solo lo que se muta in situ (`state`, `route`, locks, rutas de archivos). Las variables que se reasignan con `global` (`sim_aq`, `sim_events`, `sim_raw`, `prev_sim_clock`, `fue_al_aire`...) y las funciones que las tocan se quedan en `app.py` a propósito: moverlas a otro módulo rompe en silencio (el otro módulo ve `None` para siempre).

**Contrato con la demo**: `tools/demo_medellin.py` hace `import app` y usa `app.state`, `app.lock`, `app.route` y `app.app`. Cualquier refactor de Python debe mantener esos atributos accesibles desde `app.py` (re-exportar si hace falta).

**Frontend**: `templates/index.html` (solo markup) + `static/css/main.css` + 9 scripts clásicos en `static/js/` cargados en orden fijo (map-setup → plane-3d → geo-utils → flight-progress → flightplan → telemetry → graph-panel → tools-ui → traffic). Comparten el scope global: nada de `type="module"` ni bundler, y el orden de carga importa. Librerías por CDN: Mapbox GL JS 3.10.0 (`projection:'globe'`), Chart.js 4.4.1. El estilo es propio y liviano (`map-setup.js`): fotos de Esri + límites y nombres en español de `mapbox-streets-v8` + atmósfera, sin relieve (suelo plano a propósito). El `standard-satellite` de Mapbox se probó y se descartó: relieve, luces y 3D lo hacían lento en el iPad, y sus fotos (`mapbox.satellite`) esta cuenta las recibe con 429 y límite -1. Los nombres de ciudades van filtrados por `type` y `symbolrank` según el zoom (antes mareaban de tantos). El token público de Mapbox va en `data/mapbox_token.txt` (fuera de git: el repo es público); `app.py` lo pasa como `window.MAPBOX_TOKEN`. `plane-3d.js` ya no tiene nada 3D (menú de capas, inclinación 2D/3D, pistas, colores por altitud): el modo Terreno 3D (Three.js/Cesium) se sacó con la migración.

**UI** (se usa solo desde un iPad horizontal, 1180×820, táctil): abajo va el dock (`#dock-pila`: estante `#dock-estante` que se abre con •••, y `#dock` con la barrita del vuelo en una fila, altitud, velocidad, guía y rosa de rumbo). Con ruta, `#dock-pila` lleva la clase `con-ruta`, que muestra los `.solo-ruta` y oculta los `.sin-ruta` (la ficha Distancia: con ruta lo volado ya está en la barrita; la Llegada va en el estante); los ids viejos (`pg-*`, `v-*`) se mantienen y los siguen llenando `telemetry.js` y `flight-progress.js`. Sim rate (botón que despliega − / +), luces, hora, añadir puntos y eliminar ruta viven en el menú del engranaje de la barra de arriba (`#ajustes`). Añadir puntos muestra la barrita `#wp-barra` (Deshacer / Listo) y no pone punto si el toque cae en un pin, popup o pulsación larga. La altura de crucero se elige a mano con el ✎ de la fila Crucero (`cruceroManual`, manda sobre plan y AP). Cada cabecera de pista tiene un puntito blanco (capa `rw-ends-pt`) que abre "Aproximar": punto `FINAL xx · N km` sobre el eje extendido (`aproximar` en `flightplan.js`). La tabla de descenso es un modal de dos columnas (estado + perfil SVG | tabla) con el perfil del avión en un `<select>`. No hay botones de zoom ni brújula: todo con los dedos. `--dock-alto`/`--pila-alto` (CSS) los mide un ResizeObserver en `tools-ui.js`.

**Tráfico IA** (detalle, decisiones y pendientes en `docs/TRAFFIC-UPDATE.md`): `static/js/traffic.js` pide `/api/traffic?radius=<aptRadius>` cada 2 s y extrapola posiciones a 4 Hz. El radio es el mismo de aeropuertos, recortado a ~108 NM (200 km, tope de SimConnect); `server/traffic.py` pide solo ese radio y se pausa si nadie consulta en 15 s. Estacionados apagados siempre ocultos (`activo`; el botón para mostrarlos se sacó del engranaje el 2026-12-02). Aerolínea: del prefijo ICAO del callsign en ATC ID; si AIG manda la matrícula en vez del callsign (pasa con el tráfico de MSFS en "IA desconectada"), `server/aig_fp.py` la saca de los flight plans de AIG (matrícula + número de vuelo → ICAO/IATA, indexa solo lo que hay en la carpeta AIGFP). Fotos: `server/jetphotos.py` (JetPhotos, con permiso de uso universitario no comercial: una consulta a la vez y caché larga) y Wikimedia Commons de respaldo. AIG Traffic Controller y la app se lanzan con MSFS desde `%APPDATA%\Microsoft Flight Simulator\exe.xml`; la app se cierra sola al cerrar MSFS (`_cerrar_con_msfs`).

**Polling**: el frontend pide `/api/state` 10 veces/seg (`poll()` en `tools-ui.js`). Ese endpoint excluye la ruta a propósito (hasta 6000 puntos); la ruta va aparte por `/api/route` ~1 vez/seg. No volver a meterla en `/api/state`.

**Persistencia**: `data/current_flight.json` (vuelo actual, autosave) y `data/flights_history.json` (solo resúmenes, ~350 bytes por vuelo). La traza de cada vuelo archivado va aparte en `data/vuelos/<id>.json`, simplificada a ≤600 puntos (`guardar_traza` en `server/flight_store.py`), y se pide solo al tocar el vuelo en el historial (`/api/history/<id>/traza`, `verTraza` en `tools-ui.js`). Los vuelos anteriores al 2026-11-22 no tienen traza (en el mapa de todos van como recta punteada entre aeropuertos). El historial tiene pestañas Vuelos (por mes; tocar un vuelo abre su traza o su resumen; borrar deja "Deshacer" 6 s) y Números, más "Todos en el mapa" (`/api/history/mapa`). Las copias de un mismo vuelo (salida a <60 s) se marcan `duplicado` y se ocultan sin borrarse (`marcar_duplicados`); al archivar, una copia reemplaza a la anterior. Los vuelos cortos son de verdad (los hace el hermano del usuario): no ocultarlos. El vuelo se archiva solo tras despegar, aterrizar y quedar detenido ~45 s (`_revisar_fin_de_vuelo`). `design/` son mockups viejos, no forman parte de la app.

## Estado y pendientes (al 2026-12-02, rama `mapbox-globo`, sale de `traffic-update`)

**PC actual (2026-12-02)**: otra PC (usuario `Usuario`, no `juanc`), SIN AIG (lo desinstaló). MSFS de Steam; paquetes en `D:\FS2020` (`InstalledPackagesPath`), Community en `D:\FS2020\Community`. `exe.xml` creado con una sola entrada (MSFS Live → `pythonw` + `iniciar-con-msfs.pyw`) apuntando al repo en Descargas: si el repo se mueve, actualizar la ruta. Sin credenciales de GitHub ni `gh` en esta PC: no se puede pushear desde acá (hay commits locales sin subir).

**Probar en el iPad/MSFS lo del 2026-12-02** (nada se vio en pantalla, no había navegador): tabla de descenso nueva, crucero ✎, puntitos de aproximación, barrita de Añadir puntos, menú de pulsación larga (solo Teletransportarme), seguimiento a ~30 fps y zoom de crucero que encuadra lo que falta de ruta (`zoomRutaRestante` en `telemetry.js`).

**Cámara del sim ("Torre aquí")**, investigación del 2026-12-02:
- La API de cámara de verdad (`CameraAcquire/CameraSet`, `fsCamera*` en WASM, referencial WORLD) es solo MSFS 2024. En 2020 solo está `CameraSetRelative6DOF` (obsoleta, traba la cámara; ver `camera_jump_to` en `app.py`).
- ChasePlane 2020 (copia legal del usuario en `test/`, excluida en `.git/info/exclude`; NO descompilar ni copiar su código ni sus datos de torres) no importa ninguna función de cámara: escribe `CAMERA STATE`/`CAMERA VIEW TYPE AND INDEX` y trabaja con definiciones de cámara (`cameras.cfg`). Las torres salen de `SimConnect_RequestFacilityData`.
- El SDK 2020 documenta en `cameras.cfg` `Origin="Fixed"` (+ `FixedLatitude/Longitude/Altitude`) y `Origin="Tower"` (torre del aeropuerto, de la base del sim). `Track` figura como legado de FSX.
- **Prueba armada, sin probar**: cámaras 39 ("FS2020Live Torre SKRG", Fixed, 350 m al oeste de la pista de SKRG, 7095 ft) y 40 ("FS2020Live Torre real", Origin=Tower) agregadas al `cameras.cfg` del PMDG 737-800, Category FixedOnPlane (lista Showcase → Fixed), con el `size` de `layout.json` actualizado. Respaldos originales en `D:\FS2020\respaldos-fs2020live\`. Mirar: si aparecen, dónde quedan (si la Fixed sale muy alta, `FixedAltitude` es en metros) y si siguen al avión. Si sirven: que la app agregue la cámara a cada avión de Community (respaldo + layout) y ver si la posición se puede cambiar en vivo. Si no: truco del drone (pausar, mover el avión al punto, `CAMERA STATE`=4, `DRONE CAMERA FOLLOW`=0, `DRONE CAMERA LOCKED`=1, devolver el avión) y, por último, 6DOF recalculado varias veces por segundo.

Lo de antes (2026-11-22): El mapa ya es Mapbox con globo y el usuario lo probó en el iPad. El token público (`pk.`) va en `data/mapbox_token.txt`, fuera del repo, nunca en el código ni en el chat; para otra PC hay que copiar ese archivo o crear un token nuevo. Si algún día la cuenta recibe las fotos de `mapbox.satellite`, se podrían usar en vez de las de Esri.

Configuración de la PC fuera del repo: MSFS en "IA desconectada", densidad 0 y aeronaves en tierra 0 (con "en línea en tiempo real" MSFS metía su tráfico encima del de AIG: libreas absurdas y callsigns duplicados). Acceso directo "MSFS + AIG" en `C:\Users\juanc\OneDrive\Escritorio`. Flight plans apartados en `D:\AIG_apartados` (en C: no hay espacio: nada pesado ahí).

Pendiente de probar con MSFS real:
- Abrir con "MSFS + AIG" de punta a punta: ventanita en el monitor secundario, AIGTC minimizado (su splash sale igual), logos y fotos en el mapa.
- Que el servicio de fotos lanzado con `CREATE_BREAKAWAY_FROM_JOB` ya no deje a Steam en "Deteniendo" (si el job de Steam no permite salir, cae al lanzamiento normal).
- La tarea programada (`instalar-tarea`): la tiene que crear el usuario; el auto mode de Claude Code la bloquea por ser persistencia elevada.

Ideas para después: modo por ruta en `aig_modo.py` (cargar solo las aerolíneas de origen/destino, p. ej. LEMD-RJTT: 226 de 1942 archivos); indicador en el mapa de "AIG cargando flight plans" leyendo su log; `jetphotos.detener_servicio` no cierra un servicio que la app encontró ya vivo (`lanzado_por_app=False`).

## Convenciones (de `docs/CODESTYLE.md`)

- Comentarios en **español** que explican el *por qué* (decisiones, bugs ya resueltos). No traducirlos, resumirlos ni "limpiarlos" al mover código.
- Python: 4 espacios, `snake_case`, secciones con `# ----...` + título. JS: 2 espacios, `camelCase`, punto y coma siempre.
- Refactors estructurales y cambios de comportamiento van en commits separados.
- `docs/SPECS.md`, `docs/ROADMAP.md` y `docs/ROADMAP-web.md` tienen el contexto de la reorganización y lo pendiente.

## graft

El repo está indexado por graft (`.mcp.json` levanta el MCP con `npx @nanonets/graft mcp`). Las consultas en español con `graft ask` son léxicas y rinden poco: usar nombres de símbolos o términos del código (p. ej. `graft ask "SimConnect connect loop"`, `graft grep "telemetry_loop"`).
