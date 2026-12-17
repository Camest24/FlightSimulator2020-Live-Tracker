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
| 0.7 | Voz en el iPad | **listo**, falta probar en el iPad | ver abajo |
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

**Resultados:** _pendiente: lo prueba el usuario en el iPad._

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
