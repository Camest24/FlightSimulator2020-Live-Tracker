# Panel del modo aerolínea por momento — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un solo panel del modo aerolínea que muestra Antes de salir / En vuelo / Llegada según la fase, con la cabina real del avión cargado, pasajeros por país, jornadas realistas y viajes Chárter/Carga/Libre.

**Architecture:** Servidor primero (datos de cabinas, dilemas fuera, voces por país, jornadas, tipos de viaje), cada uno con pytest; después la página: la estructura del panel y luego cada momento y cada icono, con node:test. Todo dentro de `#aero-modal` y de los 11 scripts existentes (el dibujante va en `pasajeros.js`).

**Tech Stack:** Python 3.9 + Flask, JS clásico (scope global), pytest, node:test.

**Spec:** `docs/superpowers/specs/2026-12-21-panel-por-momento-design.md`. Bocetos: `FS2020 Live/canal-ia/bocetos/render-cabina.js` (dibujante de referencia) y `ahora-v6-tus-49-aviones.html`.

## Global Constraints

- No tocar `iniciar.bat`, `iniciar-prueba.bat`, certificados mkcert, `data/api_keys.env`, `..\_cuarentena_fs2020_20261217\`. Nunca versionar `data/`. Sin push, sin `git add .`, stash, reset ni amend.
- `#aero-btn`, `#aero-modal`, `#aero-aviso`, `#aero-mic-btn` intactos; orden de los 11 `<script>` igual; ningún archivo JS nuevo; nada de `showToast(` en `despacho.js`/`cabina.js`/`pasajeros.js`; todos los contratos de `tests/test_protecciones.py`.
- `carrera` y `casual_hermano` separados; candado 409 por `avion_icao`; reloj dual (`sim_time` vs `time.monotonic()`); ante `!r.ok` o error de red la página no cambia nada; no inventar rutas ni telemetría (`estimado=True`).
- iPad Safari 1180×820, táctil, sin hover. Banderas como imagen SVG, nunca emoji.
- Comentarios en español que explican el porqué. Python 4 espacios `snake_case`; JS 2 espacios `camelCase` con punto y coma. Refactors estructurales y cambios de comportamiento en commits separados.
- Commits terminan con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Pruebas una vez al final de cada tarea: `python -m pytest -q -x` y `node --test "tests_js/*.test.js"`; `python -m pyflakes app.py server/ tools/` limpio.

## Review Focus

1. Avión que no está en `cabinas.json` y sin MTOW conocido → cabina genérica de narrowbody, nunca vacía ni con NaN (Tarea 1 y 2).
2. La fase cambia mientras hay un icono abierto (Viaje, Hoja...) → el icono sigue abierto; al cerrarlo se ve el momento nuevo (Tarea 7).
3. `/api/cabina/plano` falla o da `!r.ok` → la página conserva el último dibujo y no borra nada (Tarea 2).
4. Teletransporte o vuelo nuevo vuelven la fase a `puerta` → momento "Antes de salir" sin restos de la reseña anterior (Tarea 7).
5. Chárter con destino desconocido o fuera de alcance → `DespachoError` con el motivo en texto, sin viaje a medias (Tarea 6).

---

### Task 1: Cabinas reales en el servidor

**Files:**
- Create: `server/datos/cabinas.json` (copia de `docs/borradores/cabinas.json`, sin claves que empiecen con `_`)
- Modify: `server/pasajeros.py` (`CABINAS`, `cabina_para`, `asientos_de`), `app.py` (ruta nueva)
- Test: `tests/test_cabinas_reales.py`

**Interfaces:**
- Produces: `pasajeros.PLANOS: dict[str, dict]` (formato de cabinas.json por ICAO); `pasajeros.plano_para(tipo, categoria=None, mtow_lb=None) -> dict` (entrada real o genérica con las mismas claves, `"generica": True`); `cabina_para` devuelve las zonas sacadas de `plano_para` en el formato interno de siempre `[(filas, letras, clase)]`; `GET /api/cabina/plano` → `{"tipo": str|None, "plano": dict}` del avión cargado.

- [ ] **Step 1: Pruebas que fallan** en `tests/test_cabinas_reales.py`:
  - `test_todos_los_planos_suman_bien`: para cada ICAO de `PLANOS` con `pasajeros` true, `sum(filas*len(letras sin "_"))` > 0 y `cabina_para(icao)` da el mismo total.
  - `test_b788_viene_del_plano_real`: `cabina_para("B788")` tiene una zona `"j"` y otra `"y"` (lo que diga cabinas.json).
  - `test_desconocido_sin_peso_es_narrowbody`: `plano_para("ZZZZ")["generica"] is True`, `familia == "narrowbody"` y 174 asientos (la cabina por defecto de hoy, `CABINA_DEFECTO`: 3 filas `AC_DF` + 27 `ABC_DEF`).
  - `test_sin_pasajeros`: `plano_para("FA18")["pasajeros"] is False` y `cabina_para("FA18") == []`.
  - `test_api_plano` con el cliente de `conftest`: con `state["ac_icao"]="AT76"`, `/api/cabina/plano` da 200 y `plano["familia"] == "turbohelice"`.
- [ ] **Step 2:** `python -m pytest tests/test_cabinas_reales.py -q` → FAIL (no existe `PLANOS`).
- [ ] **Step 3:** Cargar `cabinas.json` al importar; `plano_para` busca el ICAO; si no está, arma el genérico desde las cabinas genéricas que ya existen (`_avioneta`, `_ejecutivo`, `_regional`, `_ancho`, narrowbody) con `familia` según `categoria`/`mtow_lb` como hoy hace `cabina_para`. `cabina_para` pasa a ser una vista de `plano_para`. Ruta en `app.py` junto a las demás `/api/cabina/*`, leyendo `state` bajo `lock`.
- [ ] **Step 4:** pytest + node completos → PASS.
- [ ] **Step 5:** Commit `feat(cabina): cabinas reales de los 49 aviones instalados`.

### Task 2: Dibujante de la cabina en la página

**Files:**
- Modify: `static/js/pasajeros.js` (reemplaza `paxHtmlAsientos`, `paxZonas`, `paxAltoZona`, `paxCentros` y el zoom por pellizco `paxAjustarZoom`/`paxDistToques`/`paxZoomPorPinch`), `static/css/main.css`
- Test: `tests_js/pasajeros.test.js`

**Interfaces:**
- Consumes: `GET /api/cabina/plano` (Tarea 1).
- Produces: `paxSvgCabina(plano, asientos, elegido) -> string` (SVG; `asientos` es la lista por asiento que ya manda `/api/cabina`, con `fila`, `letra`, `humor`, `nombre`, `pais`); `paxPlano` (último plano bueno) y `paxPedirPlano()` (lo pide cuando cambia `ac_icao`).

- [ ] **Step 1: Pruebas que fallan:**
  - `paxSvgCabina sin NaN para los 49`: lee `server/datos/cabinas.json`, para cada entrada el SVG no contiene `NaN`, `undefined` ni `Infinity`, y la cantidad de `data-asiento=` es igual al total de asientos.
  - `paxSvgCabina sin pasajeros`: con `FA18` contiene `Sin pasajeros` y ningún `data-asiento`.
  - `paxPedirPlano con !r.ok no pisa`: con `paxPlano` puesto y un fetch falso que da `ok:false`, `paxPlano` sigue igual.
- [ ] **Step 2:** `node --test tests_js/pasajeros.test.js` → FAIL.
- [ ] **Step 3:** Pasar `dibujarCabina` del boceto (`canal-ia/bocetos/render-cabina.js`) a `paxSvgCabina` en estilo del proyecto, con el color del asiento sacado de `paxColor(humor)` en vez del azar, `data-asiento="<fila><letra>"` en cada asiento de pasajero, y el asiento `elegido` con borde ámbar. Sin zoom por pellizco: el SVG va a lo ancho del panel y se desliza con scroll vertical. Tocar un asiento hace lo que hoy hace el asiento elegido.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(pasajeros): mapa de asientos del avión cargado, dibujado de verdad`.

### Task 3: Sacar los dilemas

**Files:**
- Delete: `server/dilemas.py`, `server/datos/dilemas.json`, sus pruebas (`grep -l dilema tests/ tests_js/`)
- Modify: `server/cabina.py`, `server/pasajeros.py` (`decir` queda solo para eventos raros), `app.py` (`POST /api/cabina/dilema` fuera), `static/js/pasajeros.js` (`paxHtmlDilema` fuera), `tests/conftest.py` (`PROB_POR_MIN`), `tests/test_limpieza_pendiente.py`, partes de `tests_js/despacho.test.js:922` y `tests_js/pasajeros.test.js:76` que hablan de dilemas
- Test: `tests/test_limpieza_pendiente.py`

**Interfaces:** Produces: nada nuevo; `/api/cabina` deja de mandar `dilema`.

- [ ] **Step 1:** En `test_limpieza_pendiente.py` agregar que no existan `server/dilemas.py` ni `/api/cabina/dilema` en `app.py` ni `paxHtmlDilema`/`pax-dilema` en `static/js/`. Correr → FAIL.
- [ ] **Step 2:** Borrar y desenganchar; ajustar las pruebas que los usaban (quitar solo las aserciones de dilema, dejar las demás).
- [ ] **Step 3:** pytest + node + pyflakes → PASS.
- [ ] **Step 4:** Commit `refactor(pasajeros): fuera los dilemas`.

### Task 4: Pasajeros por país, banderas y menos "parce"

**Files:**
- Modify: `server/datos/pasajeros.json` (bloques `regiones_pais` y `paises` del borrador `docs/borradores/voces-por-pais.md`, sección 4), `server/pasajeros.py` (`Pasajeros._llenar`, elección de comentario, `_aplicar_modismo_suave`)
- Create: `static/img/banderas/{co,ar,mx,es,cl,pe,ve,us,br}.svg` (banderas simples hechas a mano, viewBox 3×2)
- Test: `tests/test_pasajeros_pais.py`, `tests_js/pasajeros.test.js`

**Interfaces:**
- Produces: cada pasajero en `/api/cabina` lleva `pais` (ISO alfa-2 en minúscula); `pasajeros.frase_de_pais(pais, clave, idioma, rng) -> str|None`; en la página `paxBandera(pais) -> string` (`<img src="/static/img/banderas/<pais>.svg" alt="<pais>">`, vacío si no hay archivo para ese ISO).

- [ ] **Step 1: Pruebas que fallan:**
  - `test_cada_pasajero_tiene_pais`: vuelo SKBO→SKRG, todos con `pais` en las 9 claves conocidas, y mayoría `co`.
  - `test_frase_brasil_cae_a_es`: `frase_de_pais("br", clave_sin_pt, "es", rng)` devuelve la frase en español.
  - `test_sin_modismo_sobre_frase_de_pais`: con semilla fija, 200 comentarios de pasajeros `ar` no contienen "parce".
  - `test_parce_con_mesura`: 200 comentarios de pasajeros `co`, "parce" en ≤ 10 %.
  - node: `paxBandera('co')` contiene `banderas/co.svg`; `paxBandera('xx')` es `''`.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** País por pasajero según la región de origen/destino (`region_por_ruta`) con la tabla región→ISO del borrador; la frase sale de `paises[ISO]` y, si no hay, del banco general; `_aplicar_modismo_suave` no se aplica a frases de `paises`, y en el banco general su probabilidad baja hasta cumplir el 10 %.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(pasajeros): país, bandera y frases de su país`.

### Task 5: Jornadas realistas y variadas

**Files:**
- Modify: `server/despacho.py` (`_parametros_jornada`, `generar_viaje`, `asignar`, `MAX_BLOQUE_DIA_MIN`)
- Test: `tests/test_jornadas.py`

**Interfaces:**
- Produces: `TIPOS_DIA = ("corto", "tipico", "pesado", "ida_vuelta", "largo_radio")`; `limite_fdp_min(n_tramos) -> int` = `max(540, 780 - 30 * max(0, n_tramos - 2))`; `elegir_tipo_dia(clase, hora_h, rnd, recientes) -> str`; el viaje lleva `"tipo_dia"` y `"pernocta": bool` (el último destino no es base); el estado del despacho guarda `"tipos_dia_recientes"` (últimos 2).

Tabla (del spec 7.11): corto 1-2 tramos, 2-4 h, todos; típico 3-4, 5-8 h, regional/troncal; pesado 5-6 cortos, 6-8 h, regional; ida_vuelta 2 (el segundo vuelve al origen), 4-9 h, troncal; largo_radio 1 tramo hasta 840 min de bloque, widebody. Pesos: típico 45, corto 20, ida_vuelta 20, pesado 15 (los que no aplican a la clase se reparten); widebody: largo_radio 70, corto 30.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_fdp`: `limite_fdp_min(1)==780`, `(2)==780`, `(4)==720`, `(10)==540`.
  - `test_no_tres_iguales`: `elegir_tipo_dia("troncal", 8, rnd, ["tipico","tipico"]) != "tipico"` para 50 semillas.
  - `test_ida_vuelta_vuelve`: viaje con `tipo_dia="ida_vuelta"` tiene 2 tramos y `tramos[1]["destino"] == tramos[0]["origen"]`.
  - `test_largo_radio_un_tramo`: B788 con red de Avianca → 1 tramo y bloque ≤ 840.
  - `test_variacion`: 100 semillas de A320 dan al menos 3 tipos de día distintos.
  - `test_pernocta`: viaje que termina fuera de `bases(slug)` tiene `pernocta` true.
  - Las pruebas viejas de jornada que fijan los tramos por hora se actualizan a la tabla nueva.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** `_parametros_jornada` usa `elegir_tipo_dia` y la tabla; el corte por servicio usa `limite_fdp_min(len(lista)+1)`; `vuelo_rapido` sigue igual (1 tramo). Si la red no da para el tipo sorteado, bajar al siguiente que cabe (típico → corto). `asignar` lee y actualiza `tipos_dia_recientes`.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(despacho): jornadas realistas con tipos de día y pernocta`.

### Task 6: Viajes Chárter, Carga y Libre

**Files:**
- Modify: `server/despacho.py` (`asignar`, `generar_viaje`), `app.py` (`POST /api/despacho/asignar` acepta `tipo_viaje`), `server/servicio.py` (Libre no cuenta)
- Test: `tests/test_tipos_viaje.py`

**Interfaces:**
- Produces: `TIPOS_VIAJE = ("aerolinea", "charter", "carga", "libre")`; `asignar(..., tipo_viaje="aerolinea")`; el viaje lleva `"tipo_viaje"`. Chárter: 1 tramo, `destino` obligatorio (lo elige el usuario), sin red (solo `puede_volar`), con pasajeros, número de vuelo con el código de la aerolínea del contrato. Carga: tramo con `carga` (manifiesto de `server/datos/carga.json`) y sin pasajeros aunque la aerolínea no sea de carga. Libre: usa el `vuelo_libre` que ya existe (`POST /api/despacho/vuelo_libre`), sin viaje.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_charter_destino_elegido`: SKBO→SKCG con A320 → 1 tramo a SKCG aunque la red no tenga esa ruta.
  - `test_charter_sin_destino`: `DespachoError` con "destino".
  - `test_charter_fuera_de_alcance`: C172 SKBO→KMIA → `DespachoError` con "alcance" y el estado sin viaje.
  - `test_carga_sin_pasajeros`: viaje `carga` con Avianca → `tramos[0]["carga"]` presente y `/api/cabina` del vuelo sin pasajeros.
  - `test_libre_no_cuenta`: un vuelo archivado con `vuelo_libre` no suma en `/api/servicio`.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Implementar en `asignar`/`generar_viaje` reutilizando `destino` y `modo="vuelo_rapido"` para chárter; la carga reutiliza el armado de manifiesto de la línea ~1050 forzándolo.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(despacho): viajes chárter, carga y libre`.

### Task 7: Estructura del panel por momento

**Files:**
- Modify: `tools/prueba_cabina.py` (hoy inyecta `#aero-p-prueba` y su pestaña en `#aero-tabs`, línea ~577: pasa a colgar su botón dentro de Ajustes), `templates/index.html` (dentro de `#aero-modal`: fuera `#aero-tabs`; cabecera con `#aero-iconos` de 4 botones `data-vista="viaje|hoja|carrera|ajustes"` y botón volver `#aero-volver`; `#aero-momento` como primer panel), `static/js/despacho.js` (`aeroPestana`, `abrirDespacho`), `static/css/main.css` (`.aero-card` sin 880×660), `tests/test_protecciones.py` (contratos que nombran `#aero-tabs`, si los hay)
- Test: `tests_js/despacho.test.js`

**Interfaces:**
- Consumes: `cabFaseActual` (`cabina.js`, sale de `/api/cabina`).
- Produces: `aeroMomento(fase) -> "antes"|"vuelo"|"llegada"` (tabla del spec 7.2: sin fase/`puerta`/`rodaje_salida` → antes; `despegue`…`aterrizaje` → vuelo; `rodaje_llegada`/`llegada` → llegada); `aeroVista` (`"momento"` o un icono); `aeroPestana(p)` se conserva como nombre (lo usan otras pruebas) y acepta `"momento"`, `"viaje"`, `"hoja"`, `"carrera"`, `"ajustes"`, `"prueba"`; evento `aero-momento` con el momento nuevo cuando cambia.

- [ ] **Step 1: Pruebas que fallan:**
  - `aeroMomento` con cada una de las 10 fases y `null`.
  - icono abierto + cambio de fase → `aeroVista` sigue en el icono; `aeroPestana('momento')` muestra el momento nuevo.
  - fase vuelve a `puerta` tras `llegada` → momento `antes`.
  - el HTML no tiene `aero-tabs` y sí `aero-iconos` con los 4 `data-vista`.
  - CSS: `.aero-card` sin `height: 660px` y con `max-height` en `calc(` (lectura del archivo).
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Commit estructural primero (HTML + CSS + `aeroPestana` con la vista `momento` vacía), después el de comportamiento (cambio de momento por fase). Alto según contenido, `max-height: calc(100vh - var(--pila-alto) - 90px)`, scroll interno; el desbloqueo del audio ya existe (`cabDesbloqueado` en `cabina.js`, primer toque en cualquier parte): no se toca.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commits `refactor(aero): panel sin columna de pestañas` y `feat(aero): el panel muestra el momento del vuelo`.

### Task 8: Momento "Antes de salir"

**Files:** Modify `static/js/despacho.js` (`dspHtmlViaje` se parte), `static/css/main.css`. Test `tests_js/despacho.test.js`.

**Interfaces:**
- Consumes: `aeroMomento`, `/api/despacho`, `paxSvgCabina` (versión chica).
- Produces: `dspHtmlAntes(est, avionAjeno) -> string`; `dspVerRuta(i)` dibuja el tramo `i` en el mapa con una capa `aero-tramo` (línea entre origen y destino del tramo, sin tocar la ruta del usuario) y la quita al cerrar el panel.

- [ ] **Step 1: Pruebas que fallan:** con viaje activo, `dspHtmlAntes` tiene vuelo, origen→destino, horas, un `data-ver-ruta` por tramo y no tiene "Escuchar"; sin viaje, tiene "¿Qué volás hoy?" con 4 botones `data-tipo-viaje` (aerolinea, charter, carga, libre) y, para chárter, un campo de destino; con `avionAjeno` mantiene el aviso `.dsp-aviso-ajeno`.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Implementar; `POST /api/despacho/asignar` con `tipo_viaje` (Tarea 6); ante `!r.ok` no cambia nada y muestra el motivo dentro del panel.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(aero): momento Antes de salir`.

### Task 9: Momento "En vuelo"

**Files:** Modify `static/js/pasajeros.js` (`paxHtml` se parte), `server/crucero.py` + `server/cabina.py` (exponer cuándo empieza el servicio), `static/js/cabina.js` (fuera `#cab-mic-btn` y "Probar anuncios manuales"), `templates/index.html` (fuera el `<details class="cab-detalles">` de anuncios manuales), `server/cabina.py` (anuncios activos por defecto). Tests `tests_js/pasajeros.test.js`, `tests_js/cabina.test.js`, `tests/test_crucero.py`.

**Interfaces:**
- Consumes: `paxSvgCabina`, `paxBandera`.
- Produces: `paxHtmlVuelo(d) -> string`; en `/api/cabina` el resumen trae `servicio: {"estado": "pendiente"|"en_curso"|"hecho", "empieza_en_s": int|None}`; modo por defecto de los anuncios `activo: True` cuando `data/cabina.json` no lo dice.

- [ ] **Step 1: Pruebas que fallan:**
  - pytest: crucero a 5 min de `SERVICIO_MIN` → `empieza_en_s == 300`; ya servido → `estado == "hecho"`; sin `data/cabina.json` los anuncios salen activos.
  - node: `paxHtmlVuelo` tiene el SVG de la cabina, humor, servicio con "en 5 min", cinturones, cuánto falta; no tiene "Lo que dicen" ni `pax-dilema`; tocar un asiento muestra nombre, bandera y último comentario; con carguero muestra el manifiesto.
  - node: `cabina.js` no genera `cab-mic-btn`; `#aero-mic-btn` sigue funcionando (actualizar las pruebas de `tests_js/cabina.test.js:45,49,218,841`).
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(aero): momento En vuelo con la cabina real`.

### Task 10: Momento "Llegada"

**Files:** Modify `static/js/pasajeros.js` (`paxHtmlResena`, `paxHtmlDesembarque`), `static/css/main.css`. Test `tests_js/pasajeros.test.js`.

**Interfaces:** Produces `paxHtmlLlegada(d, est) -> string`.

- [ ] **Step 1: Pruebas que fallan:** tiene letra y estrellas, puntualidad, aterrizaje, lo mejor y lo peor (de lo que ya trae la reseña), "Desembarcar" con la clase normal `dsp-btn` (no la gigante), y si hay tramo siguiente, botón `data-siguiente-tramo` con su vuelo y destino.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Implementar en tarjetas `.aero-sec`.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(aero): momento Llegada`.

### Task 11: Iconos Viaje, Hoja de servicio, Carrera y Ajustes

**Files:** Modify `static/js/despacho.js` (viaje completo y hoja), `static/js/perfiles.js` (carrera), `static/js/pasajeros.js` + `static/js/cabina.js` (ajustes), `static/css/main.css`. Tests `tests_js/despacho.test.js`, `tests_js/pasajeros.test.js`.

**Interfaces:** Produces `dspHtmlViajeDia(est)`, `dspHtmlHoja(h)` (tarjetas), la carrera en tarjetas con barra de progreso por requisito, `aeroHtmlAjustes()` (pines, exigencia, perfil, aerolínea e idioma de anuncios, y el botón de Prueba si `tools/prueba_cabina.py` inyectó `#aero-p-prueba`).

- [ ] **Step 1: Pruebas que fallan:** viaje del día con un renglón por tramo (hecho/pendiente) y cancelar; hoja con tarjetas de horas, vuelos, puntualidad, racha, aterrizajes y rango; carrera con una barra por requisito (`style="width:NN%"`, 0-100) y ofertas con días para vencer; ajustes con exactamente esos grupos y sin anuncios manuales.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** pytest + node → PASS.
- [ ] **Step 5:** Commit `feat(aero): viaje, hoja, carrera y ajustes en tarjetas`.

### Task 12: Documentación y pasada final

**Files:** Modify `CLAUDE.md` (párrafos del panel del modo aerolínea, despacho, pasajeros y anuncios: lo que cambió), borrar `docs/borradores/cabinas.json` (ya vive en `server/datos/`).

- [ ] **Step 1:** Actualizar `CLAUDE.md`.
- [ ] **Step 2:** `python -m pytest -q`, `node --test "tests_js/*.test.js"`, `python -m pyflakes app.py server/ tools/` → todo verde.
- [ ] **Step 3:** Arrancar `python tools/prueba_cabina.py` y abrir http://localhost:5001 para mirar los tres momentos (o dejarlo para el iPad del usuario si no hay navegador).
- [ ] **Step 4:** Commit `docs: panel del modo aerolínea por momento`.
