# Hallazgos de la Fase 0 (plan de cabina)

Respuesta de cada prueba de la Fase 0 de `PLAN-CABINA.md`. Todo lo de esta fase vive en
`tools/fase0/` y no cambia nada de la app. Las grabaciones e informes van a
`tools/fase0/salidas/` (fuera de git).

| # | Prueba | Estado | Resultado |
|---|---|---|---|
| 0.1 | FPS sin la app | pendiente (a mano, usuario) | procedimiento en `PROCEDIMIENTO-FPS.md` |
| 0.2 | FPS con la app | pendiente (a mano, usuario) | mismo procedimiento |
| 0.3a | Grabador desde `/api/state` | **listo**, falta un vuelo real | ver abajo |
| 0.3b | Grabador con variables extra | no empezado | |
| 0.4 | Variables en tus aviones | **script listo**, falta correrlo con MSFS | ver abajo |
| 0.5 | ¿Se detecta la aerolínea? | **script listo** (el mismo), falta correrlo | ver abajo |
| 0.6 | Vuelo a 1x y a 4x | no empezado (usa 0.3a) | |
| 0.7 | Voz en el iPad | **hecho** | sirve: voz, campanitas y pantalla bloqueada |
| 0.8 | Muestreador por frame | no empezado (opcional) | |
| 0.9 | Turbulencia medida | no empezado | |
| 0.10 | Variables de GSX Pro | **script listo**; GSX Pro aún no instalado en esta PC | ver abajo |

---

## 0.7 Voz en el iPad

**Herramienta:** `python tools/fase0/voz_ipad.py` → mini servidor aparte en el puerto
**5002** (la app usa 5001). Solo librería estándar; no importa `app.py`.
Dirección en esta PC (2026-12-17): **http://192.168.1.14:5002** (si la IP cambia, el script
la imprime al arrancar). El firewall de Windows ya deja entrar a `python.exe` (perfil Pública).

Qué prueba la página, en orden:
1. "Hablar sin activar" → ¿suena sin haber tocado "Activar sonido"? (iOS no debería dejar).
2. "🔊 Activar sonido" → desbloquea voz, Web Audio y `<audio>` dentro del toque.
3. Lista de voces en español (nombre, idioma, si es local) con ▶ y casilla "¿Sirve?".
4. Volumen 0.2 contra 1 (en iOS se dice que `volume` se ignora: se comprueba).
5. Campanita por Web Audio y por `<audio>` (generada en Python, nada copiado).
6. Pantalla bloqueada: voz / campanita / ambas a los 15 s, con y sin "audio de fondo"
   (silencio en bucle, que a veces mantiene viva la página).
7. "Enviar informe al PC" → guarda `salidas/voz-AAAAMMDD-HHMMSS.json` con las voces,
   las casillas marcadas y el registro de la página.

**Resultados (informe `voz-20261217-011747.json`, iPad 820×1180, Safari):**

Safari del iPad se presenta como "Macintosh" (pide la versión de escritorio por defecto):
para reconocer el iPad no sirve el `userAgent`, hay que mirar el tamaño o el toque.

Confirmado por el registro de la página:
- **La voz del navegador funciona en el iPad.** 70 voces, 4 en español, todas locales (no
  necesitan internet): Mónica (es-ES) y Paulina (es-MX), cada una en versión `compact` y
  `super-compact`. Al usuario le sirven las dos. No hay voz es-CO.
- Solo vienen las versiones livianas. Las "mejoradas" se bajan en Ajustes → Accesibilidad
  → Contenido leído → Voces → Español. Falta ver si Safari se las pasa a la página.
- Las voces llegan tarde: la primera lista viene vacía y se recarga varias veces
  (`voiceschanged`). La app tiene que esperar ese evento, no leerlas una sola vez al cargar.
- Las dos campanitas suenan: Web Audio y `<audio>`.
- Los `canceled` del registro son normales: cada ▶ corta la frase anterior (`cancel()`).

Según el usuario (todas las casillas marcadas) también funcionan: hablar sin el toque de
"Activar sonido", el volumen desde la página y la voz y la campanita con la pantalla
bloqueada, con y sin audio de fondo. Se toma como válido.

Nota técnica (no cambia la conclusión): el registro guardado solo llega hasta antes de esas
pruebas; en particular no muestra que la página pasara a `hidden`. Si al armar la Fase 4
algo de esto falla (iOS suele exigir el toque y pausar la página bloqueada), el Plan B ya
está escrito: botón "Activar sonido" obligatorio y avisos solo con la pantalla prendida.

**Conclusión 0.7:** los anuncios pueden ir con la voz del navegador (Paulina o Mónica) y
campanitas generadas, sin descargar audios. El paso 4.1 del plan queda en certeza ALTA.

---

## 0.3a Grabador desde `/api/state`

**Herramienta:** `python tools/fase0/grabador.py [--minutos N] [--hz 4] [--url ...]`
con la app corriendo. Costo extra para el sim: **cero** (solo HTTP a la app, que ya tiene
todo en memoria; no abre SimConnect).

- Columnas: `t_pc`, `t_rel` y las claves de `state` (connected, pausado, sim_rate, reloj_sim,
  lat, lon, alt, agl, heading, bank, gs, ias, vs, mach, on_ground, gear_pct, horas local/zulu, combustible,
  avión, ICAO, MTOW, motores, distancia), las 5 luces y el último aterrizaje (fpm, ias).
  Booleanos como 1/0; lo que falta, vacío.
- Si la app se cae o se reinicia, avisa una vez y sigue grabando cuando vuelve.
- Probado contra una app de mentira: 12 filas en 3 s a 4 Hz; sin app, avisa y no se cae.
  Pruebas en `tests/test_fase0.py`.

**Hallazgo:** `/api/state` **sí trae AGL** (`agl`, de `PLANE ALT ABOVE GROUND`), y también
`bank` y `zulu_dia`, aunque no estén en el `state` inicial de `server/core.py`: los agrega
`telemetry_loop` al leerlos. (Una primera versión de esta nota decía que no había AGL: era
un error, corregido el mismo día.) Con eso el detector de fases tiene `on_ground`, `agl`,
`vs`, `alt`, `gs` e `ias` sin pedir nada nuevo al sim.

**Resultados con un vuelo real:** _pendiente (sirve para la 0.6)._

---

## 0.4, 0.5 y 0.10 — Variables de tus aviones, aerolínea y GSX

**Herramienta:** `python tools/fase0/variables_avion.py` con MSFS abierto y el avión cargado.
Mientras corre, tocas cosas en cabina y pides servicios de GSX; el script imprime cada
cambio en vivo y al terminar (Ctrl+C) guarda `salidas/aviones/<avión>-<fecha>.json`.
`--resumen` arma la tabla avión × variable con todas las pruebas guardadas.

Qué lee (cada variable en su propio pedido, una vez por segundo, sin esperar respuesta):
- **0.5 Identidad:** TITLE, ATC AIRLINE, ATC FLIGHT NUMBER, ATC ID, ATC TYPE, ATC MODEL,
  ATC HEAVY.
- **0.4 Cabina:** cinturones, no fumar, freno de parqueo (posición e indicador), batería,
  APU, combustión de los motores 1–4, 8 luces, puertas 0–3, flaps, spoilers, tren,
  pushback, AGL, en tierra.
- **0.10 GSX:** los nombres `FSDT_GSX_*` **no se asumen**: se buscan como texto en la carpeta
  donde se instale GSX (Community, Addon Manager, `%APPDATA%\Virtuali`), sin abrir ni
  interpretar sus programas. `--buscar-gsx` solo lista lo encontrado; `--gsx-carpeta`
  agrega otra ruta y `--lvars archivo.txt` suma nombres a mano. En MSFS una L:var que no
  existe se lee como 0, así que **solo cuenta la que cambia** durante la prueba.

Hallazgos de mirar el disco (2026-12-17):
- **GSX Pro no está instalado en esta PC** (ni en Community ni en Addon Manager). Solo hay
  perfiles `gsx.cfg` que traen algunos aviones (FBW A320/A380, iniBuilds A350, Headwind
  A330neo, Aerosoft A346, FSPX A350). El usuario lo instala después; la 0.10 espera eso.
- En Community hay un módulo de MobiFlight (`mobiflight-event-module`). Si la
  búsqueda en disco no encuentra los nombres de GSX, MobiFlight puede listar todas las
  L:vars cargadas en el sim: es el plan B de la 0.10.
- **Ya existe `D:\MSFS_Addons\Mis_aviones_y_aerolineas.txt`** (253 líneas, 32 aviones), hecho
  por el usuario. Está agrupado por avión ("- Airbus A320neo" y debajo las aerolíneas), no
  en el formato `Aerolínea | Tipo | Librea` del paso A1. Para la Etapa A: o se convierte,
  o el lector de A1 acepta también este formato. No se tocó (es Etapa A).

**Resultados:** _pendiente: correrlo con MSFS en 2–3 aviones (sugerido: ATR de Satena,
A320 de FBW con librea de Avianca o JetSMART y el PMDG 737)._

---

## 0.1 y 0.2 — FPS

Los mide el usuario a mano con `tools/fase0/PROCEDIMIENTO-FPS.md` (3 escenas, mismo avión,
3 minutos por tramo, sin app → con app → sin app).

**Resultados:** _pendiente._
