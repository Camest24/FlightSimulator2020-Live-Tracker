# Panel del modo aerolínea por momento del vuelo: diseño

Fecha: 2026-12-21. Rama de trabajo: sale de `cabina-carrera`. Bocetos de referencia (fuera del repo):
`FS2020 Live/canal-ia/bocetos/` (`ahora-v4-mapa-asientos.html`, `ahora-v6-tus-49-aviones.html`, `render-cabina.js`).

## 1. Por qué

El usuario vuela con el iPad al lado y se satura con el panel del modo aerolínea: seis pestañas
(Viaje, Pasajeros, Anuncios, Hoja de servicio, Carrera, Prueba) y en vuelo solo mira Pasajeros.
Quiere el modo "absurdamente pulido y entretenido". Probándolo encontró pantallas feas, botones
sin sentido, cosas que nunca usa y un mapa de asientos genérico (A320) para cualquier avión.

Eligió la **opción A**: un solo panel que muestra lo que toca según el momento del vuelo, todo en
un solo menú, con el mismo vidrio de la app, del tamaño de su contenido, y en vuelo el avión que
tiene cargado dibujado de verdad, en vertical, como el mapa de asientos de una aerolínea.

## 2. Objetivos

- Un panel, tres momentos que cambian solos: **Antes de salir**, **En vuelo**, **Llegada**.
- El resto (viaje completo, hoja de servicio, carrera, ajustes) como iconos en la cabecera que se
  abren encima del momento y se cierran volviendo a él.
- En vuelo, la cabina del avión cargado: una por cada modelo instalado (49 hoy, en
  `docs/borradores/cabinas.json`), y una genérica por familia/peso si el avión no está.
- Pasajeros con país (bandera como imagen) y frases de su país; menos "parce".
- Anuncios encendidos por defecto, automáticos, con la voz más simple. El micrófono del capitán es
  el botón que ya existe fuera del panel (`#aero-mic-btn`); el de adentro (`#cab-mic-btn`) se va.
- Hoja de servicio y carrera en tarjetas bonitas.
- Que el panel nunca tenga espacio vacío: alto según contenido, con tope de pantalla y scroll.

## 3. No objetivos

- Nada del sim nuevo: no se leen más SimVars (salvo lo que ya se lee). GSX, FPS, fuerza G: después.
- No se toca el mapa, el dock, el engranaje, la barra de arriba ni el botón 3D.
- No hay dinero, ni economía, ni tienda.
- No se rehace la lógica de despacho, carrera, fases o pasajeros más allá de lo que pide la
  interfaz (sí: sacar dilemas, voces por país, cabinas reales, tipos de viaje nuevos).

## 4. Antiobjetivos (sería un fracaso aunque funcione)

- Que en vuelo haya que tocar algo para ver a los pasajeros.
- Que tape el avión del mapa más de lo que tapa hoy (sigue siendo ventana, no columna fija).
- Que aparezca algo del modo fuera de `#aero-btn` / `#aero-modal` / `#aero-aviso`.
- Que un avión ajeno (Pilatus, carguero) muestre la cabina o la aerolínea del viaje anterior.
- Que el iPad vaya más lento: el dibujo de la cabina se arma una vez por avión, no en cada poll.

## 5. Restricciones (innegociables)

- Intocables: `iniciar.bat`, `iniciar-prueba.bat`, certificados mkcert, `data/api_keys.env`,
  `..\_cuarentena_fs2020_20261217\`. Nunca versionar `data/`.
- Aislamiento: `#aero-btn`, `#aero-modal`, `#aero-aviso` intactos; mismo orden de los 11
  `<script>` (no se agrega ningún archivo JS: el dibujante va dentro de `pasajeros.js`); nada de
  `showToast(` en `despacho.js`/`cabina.js`/`pasajeros.js`; todos los contratos de
  `tests/test_protecciones.py`.
- Contratos: `carrera` y `casual_hermano` separados; candado 409 por `avion_icao`; reloj dual
  (`sim_time` vs `time.monotonic()`); ante `!r.ok` o error de red la página no cambia nada; no
  inventar rutas ni telemetría (lo estimado va con `estimado=True`).
- Safari de iPad 1180×820, táctil, sin hover. Banderas como imagen (SVG propio o recortado), no
  emoji: Windows no las dibuja y el usuario también mira desde la PC.
- El viaje vive solo en `data/despacho.json`; el avión cargado manda (ver CLAUDE.md, "Viaje y
  avión: una sola verdad").

## 6. Enfoques considerados

1. **Pestañas ordenadas** (mantener la columna de pestañas, limpiar cada una). Barato, pero sigue
   obligando a buscar; el usuario dijo que solo usa una.
2. **Un panel por momento** (elegido por el usuario). El momento sale de la fase que ya calcula
   `server/fases.py`; lo demás en iconos de la cabecera. Más trabajo de interfaz, cero datos nuevos.
3. **Dos paneles** (vuelo a un costado fijo, gestión en ventana). Tapa el mapa; el usuario no
   quiere columnas fijas.

## 7. Diseño

### 7.1 Estructura

`#aero-modal` conserva su id. Dentro:

- **Cabecera** (una fila): piloto activo (como hoy), título del momento ("Antes de salir · AV9312
  SKBO→SKRG"), iconos: Viaje, Hoja de servicio, Carrera, Ajustes. Sin micrófono (decisión del
  usuario: se queda solo el de fuera del panel).
  Se quita la columna `#aero-tabs`.
- **Cuerpo**: la vista del momento, o la vista de un icono si se tocó uno (con "volver").
- Alto: según contenido, `max-height` = alto de la pantalla menos barra y dock; scroll interno.
  Ancho: el del momento (más angosto que 880 en vuelo; se decide con el boceto). Se reemplaza el
  880×660 fijo de `.aero-card`.

### 7.2 Qué momento se ve

| Fase (`server/fases.py`) | Momento |
|---|---|
| sin fase, `puerta`, `rodaje_salida` sin haber despegado | Antes de salir |
| `despegue` … `aterrizaje` | En vuelo |
| `rodaje_llegada`, `llegada` (hasta archivar o 10 min) | Llegada |

Si el usuario abrió un icono, el panel no lo cierra solo al cambiar de momento; al cerrar el icono
vuelve al momento actual.

### 7.3 Antes de salir

- Tarjeta del tramo: vuelo, origen→destino, hora de salida/llegada del sim, avión y librea,
  "a tiempo / tarde". Botón **Ver ruta** por tramo (dibuja ese tramo en el mapa) con horas.
- Si no hay viaje: "¿Qué volás hoy?" con las opciones de viaje (7.7).
- Pasajeros embarcando: número, mapa chico de la cabina coloreándose.
- Se quitan: botón "Escuchar", elegir destino a mano dentro del tramo (el destino sale del viaje).

### 7.4 En vuelo

- **La cabina del avión cargado** en vertical, nariz arriba, grande y deslizable (como v4/v6):
  respaldo, letras, fila en el pasillo, salidas, cocinas/WC, alas y motores; color de cada asiento
  según humor; tocar un asiento muestra nombre, país (bandera) y lo último que dijo.
- Debajo, una fila de datos: humor general, servicio a bordo (estado y **cuándo empieza**),
  cinturones, cuánto falta.
- Los comentarios salen en el globito `#aero-aviso` y (si están activados) como pines; se quita la
  lista "Lo que dicen".
- Se quitan los **dilemas** por completo (interfaz, `server/dilemas.py`, `server/datos/dilemas.json`,
  `POST /api/cabina/dilema` y sus pruebas).
- Avión sin pasajeros o carguero: el dibujo del avión con "Sin pasajeros" o el manifiesto de carga.

### 7.5 Llegada

- Reseña (letra D…S+ y estrellas), puntualidad, aterrizaje, lo mejor y lo peor del vuelo, en
  tarjetas. "Desembarcar" como botón normal, no gigante.
- Siguiente tramo del día y botón para empezarlo.

### 7.6 Iconos de la cabecera

- **Viaje**: el día completo (tramos con hora, hecho/pendiente), cancelar, cambiar de aerolínea.
- **Hoja de servicio**: tarjetas (horas, vuelos, puntualidad, racha, aterrizajes, rango) y por
  aerolínea/avión.
- **Carrera**: nivel, requisitos con barra de progreso, ofertas con vencimiento, reputación.
- **Ajustes**: solo pines en el mapa, exigencia de pasajeros, perfil; aerolínea e idioma de los
  anuncios; y la pestaña Prueba cuando corre `tools/prueba_cabina.py`.
- Micrófono: no va dentro del panel. Se queda `#aero-mic-btn` donde está hoy y se quita
  `#cab-mic-btn` de la pestaña Anuncios.

### 7.7 Tipos de viaje

En "¿Qué volás hoy?": **Aerolínea** (lo de hoy), **Chárter** (sin red; el destino lo elige el
usuario, decisión suya; pasajeros sí), **Carga** (sin pasajeros, manifiesto), **Libre** (sin aerolínea, sin
pasajeros salvo que el avión los tenga, nada se registra como tramo). Usan el `alcance` y los
tipos de `flota.TIPOS` que ya existen.

### 7.8 Anuncios

Encendidos por defecto (sigue haciendo falta un toque para desbloquear el audio en Safari: el
primer toque en cualquier parte del panel lo hace). Salen solos en cada fase. Se quitan los
botones de anuncio manual. Voz: la del navegador más simple, o el audio propio de `data/audio/`.

### 7.9 Pasajeros por país

`server/datos/pasajeros.json` gana `regiones_pais` y `paises[ISO]` (borrador de Gemini en
`docs/borradores/voces-por-pais.md`, 9 países × 12 claves). Cada pasajero lleva `pais`; la región
del origen/destino decide la mezcla. Brasil cae a "es" si no hay frase. Los modismos de
`REGIONALISMOS_CABINA` no se aplican sobre frases que ya son del país (de ahí sale el exceso de
"parce"). Banderas como imagen por ISO.

### 7.10 Cabinas reales

`docs/borradores/cabinas.json` pasa a `server/datos/cabinas.json` y reemplaza las cabinas fijas
de `server/pasajeros.py` (`cabina_para` busca por tipo ICAO; si no está, la genérica por
categoría/peso que ya existe). El servidor manda la cabina en `/api/cabina` una vez por avión; el
dibujante (`dibujarCabina` del boceto) va dentro de `static/js/pasajeros.js`.

### 7.11 Jornadas realistas y variadas

El usuario encuentra cortas las jornadas de hoy (2-3 tramos, tope 10 h de bloque) y pidió "lo que
es realista", con variación. `server/despacho.py` arma el día según el equipo, con límites
inspirados en el tiempo de servicio de vuelo de EASA (FDP máximo de 13 h con 1-2 tramos, 30 min
menos por cada tramo extra, mínimo 9 h; el bloque cabe en el FDP con ~1 h de margen):

| Tipo de día | Equipo | Tramos | Bloque aprox. |
|---|---|---|---|
| Corto | todos | 1-2 | 2-4 h |
| Típico | regional / narrowbody | 3-4 | 5-8 h |
| Pesado | regional / turbohélice | 5-6 tramos cortos | 6-8 h |
| Ida y vuelta | narrowbody | 2 (ir y volver a base) | 4-9 h |
| Largo radio | widebody | 1 (con tripulación reforzada hasta ~14 h de bloque) | 7-14 h |

El tipo de día se sortea con pesos (típico más común) y no se repite tres días seguidos. Un día
puede terminar fuera de base (**pernocta**): el siguiente empieza ahí. Los tramos usan solo rutas
de la red; si la red no da para el tipo sorteado, se baja al siguiente que sí cabe.

## 8. Lo que queda para quien lo construya

Tamaños exactos, iconos, animaciones de cambio de momento, cómo se recorta el dibujo grande en el
iPad, nombres de funciones y orden de los commits (estructurales y de comportamiento separados).
Cada parte con sus pruebas (pytest y node) antes de pasar a la siguiente.

## 9. Decisiones mías (a revisar)

- Momento por fase de `server/fases.py`; un icono abierto no se cierra solo.
- Dilemas fuera del todo, no solo ocultos.
- "Libre" no cuenta como tramo ni para la hoja de servicio.
- El primer toque en el panel desbloquea el audio.
- Tabla de tipos de día y pesos del sorteo (7.11), a ajustar jugando.

## 10. Respuestas del usuario (2026-12-21)

1. Chárter: el destino lo elige el usuario.
2. Jornada: realista y con variación (ver 7.11).
3. Micrófono: el botón de la interfaz general queda como está; nada de micrófono dentro del menú
   del modo aerolínea.
