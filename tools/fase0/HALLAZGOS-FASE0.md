# Hallazgos de la Fase 0 (plan de cabina)

Respuesta de cada prueba de la Fase 0 de `PLAN-CABINA.md`. Todo lo de esta fase vive en
`tools/fase0/` y no cambia nada de la app. Las grabaciones e informes van a
`tools/fase0/salidas/` (fuera de git).

| # | Prueba | Estado | Resultado |
|---|---|---|---|
| 0.1 | FPS sin la app | pendiente (a mano, usuario) | |
| 0.2 | FPS con la app | pendiente (a mano, usuario) | |
| 0.3a | Grabador desde `/api/state` | **listo**, falta un vuelo real | ver abajo |
| 0.3b | Grabador con variables extra | no empezado | |
| 0.4 | Variables en tus aviones | no empezado | |
| 0.5 | ¿Se detecta la aerolínea? | no empezado | |
| 0.6 | Vuelo a 1x y a 4x | no empezado (usa 0.3a) | |
| 0.7 | Voz en el iPad | **en parte**: voz y campanitas sí; falta repetir 3 cosas | ver abajo |
| 0.8 | Muestreador por frame | no empezado (opcional) | |
| 0.9 | Turbulencia medida | no empezado | |
| 0.10 | Variables de GSX Pro | no empezado | |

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

**Falta repetir** (en el informe están marcadas, pero el registro no las respalda):
- "Hablar sin activar": se tocó *después* de Activar sonido (`activado=true`), así que no
  dice nada de si iOS exige el toque.
- Volumen 0.2 contra 1: no hay ninguna frase con `vol 0.2` en el registro.
- Pantalla bloqueada: la voz a los 15 s se disparó, pero la página nunca pasó a `hidden`, o
  sea que la pantalla no llegó a bloquearse. Tampoco se probó la campanita ni el audio de
  fondo con la pantalla bloqueada.

---

## 0.3a Grabador desde `/api/state`

**Herramienta:** `python tools/fase0/grabador.py [--minutos N] [--hz 4] [--url ...]`
con la app corriendo. Costo extra para el sim: **cero** (solo HTTP a la app, que ya tiene
todo en memoria; no abre SimConnect).

- Columnas: `t_pc`, `t_rel` y las claves de `state` (connected, pausado, sim_rate, reloj_sim,
  lat, lon, alt, heading, gs, ias, vs, mach, on_ground, gear_pct, horas local/zulu, combustible,
  avión, ICAO, MTOW, motores, distancia), las 5 luces y el último aterrizaje (fpm, ias).
  Booleanos como 1/0; lo que falta, vacío.
- Si la app se cae o se reinicia, avisa una vez y sigue grabando cuando vuelve.
- Probado contra una app de mentira: 12 filas en 3 s a 4 Hz; sin app, avisa y no se cae.
  Pruebas en `tests/test_fase0.py`.

**Hallazgo:** `/api/state` **no tiene AGL** (altura sobre el terreno), que el plan pedía.
Para el detector de fases se puede usar `on_ground` + `vs` + `alt`; si hace falta AGL de
verdad, es una variable nueva (`PLANE ALT ABOVE GROUND`) y va en la 0.3b, en lectura lenta.

**Resultados con un vuelo real:** _pendiente (sirve para la 0.6)._
