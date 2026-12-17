# PLAN-CABINA v2 — Modo Aerolínea, paso a paso

Cuándo: DESPUÉS de PLAN-LIMPIEZA (Pasos 0–5) y del botón de cámara.

Reglas generales:
- No se escribe código de un paso hasta que su ficha esté completa.
- Un paso no empieza hasta que el anterior pasó sus pruebas.
- **Tamaño de un paso:** una función (o un archivo) + su archivo de pruebas. Si necesita más, se parte.

Certeza: **ALTA** = lógica pura, se sabe en papel y se prueba con pytest. **MEDIA** = se confirma con una prueba chica. **BAJA** = solo se sabe probando en tu PC con el sim.

---

## OBJETIVO REAL (dicho por el usuario) Y NUEVO ORDEN

> "Que ir del punto A al punto B no sea tan monótono. Lo básico: que yo sea un piloto contratado por una aerolínea, que suenen las cositas de la aerolínea y cosas así, para añadir realismo."

Esto cambia las prioridades. El corazón del proyecto es **inmersión de aerolínea**, no el puntaje. Humor, puntaje y reseñas pasan a ser un extra ligero.

**Nuevo orden de construcción (después de la Fase 0):**

| Etapa | Qué es | Contenido |
|---|---|---|
| **A. Contrato y despacho** | "Eres piloto de X" | Elegir aerolínea (Avianca, LATAM, JetSMART…), número de vuelo, ruta y hora del día; la hoja del vuelo |
| **B. Anuncios por fase** | Lo que más da realismo | Bienvenida, seguridad, cinturones, ascenso, crucero, descenso, aproximación, aterrizaje, bienvenida en destino. Con campanitas (chimes) |
| **C. Crucero vivo** | Contra la monotonía | Anuncios del capitán con **datos reales de tu vuelo**: "estamos sobrevolando…", tiempo restante, hora local de llegada, altitud. Servicio a bordo según la aerolínea |
| **D. Hoja de servicio** | Tu "contrato" | Vuelos hechos, horas, puntualidad, aterrizajes. Sin dinero al principio |
| **E. Humor, puntaje, reseña** | El extra (Fases 1.4 a 1.6 de abajo) | Solo cuando A–D funcionen |

Qué se reutiliza de lo ya planeado: el detector de fases (1.2), el cargador de reglas y textos (1.1, 1.7), el interruptor y la Regla 0 de FPS, el audio (Fase 4), el historial (2.6). Lo que sube de prioridad: 1.7 (textos por aerolínea e idioma) y 4.1 a 4.4 (voz, cola de audio, packs locales). Lo que baja: 1.4, 1.5, 1.6.

### ETAPA A EN DETALLE — "Despacho de aerolínea" (idea del usuario)

Idea: el usuario elige "soy piloto de Avianca" y dice dónde está (ej. Medellín). La app le **asigna un vuelo sorpresa** desde ahí, hacia un destino de la red de esa aerolínea, con un avión que el usuario **realmente tiene** (según su TXT). Al aterrizar, esa ciudad pasa a ser su posición y se le asigna el siguiente tramo ("rotación del día"). Opcional: "tengo 1 hora" → solo vuelos que quepan.

Cómo se arma (cada paso con su archivo de pruebas):

| # | Paso | Se da por hecho cuando | Certeza |
|---|---|---|---|
| A1 | **`flota.txt`** y su lector. Una línea por avión: `Aerolínea \| Tipo \| Nombre de la librea` | Líneas mal escritas dan un error claro con el número de línea | ALTA |
| A2 | **Escáner opcional** que arma ese TXT leyendo la carpeta Community (los `aircraft.cfg` traen el título y datos de aerolínea de cada librea) | Genera el TXT con tus aviones reales. Si el contenido oficial no se puede leer, se llena a mano | BAJA (hay que mirarlo en tu PC) |
| A3 | **Base de aeropuertos de la app**: qué trae (¿mundial o solo Colombia?, ¿país, tamaño, largo de pista?) | Se revisa en el Paso 1 del plan de limpieza y se anota | BAJA hasta mirar |
| A4 | **Redes por aerolínea** (`redes/AVA.json`, etc.): bases y destinos reales. Empezar a mano con las 3 que usas | Cada destino existe en la base de aeropuertos; prueba automática que lo verifica | ALTA (trabajo de datos) |
| A5 | **Reglas avión ↔ ruta**: alcance por tipo (un ATR no va a Nueva York), distancia mínima, pista mínima si el dato existe | Prueba con miles de asignaciones: ninguna rompe una regla | ALTA |
| A6 | **Generador de asignaciones** con semilla (reproducible), peso por importancia de la ruta y filtro por tiempo disponible | Misma semilla = mismo resultado; nunca asigna un avión que no tienes | ALTA |
| A7 | **Rotación y posición actual** guardadas entre sesiones | Cerrar y abrir la app te deja en la ciudad donde aterrizaste | ALTA |
| A8 | **Pantalla de despacho** (aerolínea, posición, botón "Asignar vuelo", hoja del vuelo) | Cabe sin tapar el mapa | ALTA |
| A9 | **Conectar con la ruta**: el vuelo asignado llama a la generación de ruta que ya existe | La ruta aparece en el mapa | ALTA |
| A10 | **Hora programada y puntualidad** | Se compara con el reloj del sim (la hora del sim la pones tú) | MEDIA |

Notas:
- **Cero carga para el sim:** todo el despacho es de la app, no lee nada del simulador.
- **Cargar el avión** (el modelo y la librea) lo sigues haciendo tú en MSFS; la app solo te dice cuál. No hay forma confiable de cambiarlo por SimConnect.
- **Aerolíneas sin red cargada:** respaldo = destinos del mismo país dentro del alcance del avión.
- **Teletransporte:** la app ya tiene uno; se evaluará usarlo para poner el avión en el aeropuerto de origen (se verifica al leer la app).
- Los datos públicos de rutas (por ejemplo el conjunto de OpenFlights) podrían servir de base, pero son antiguos (no incluyen aerolíneas nuevas como JetSMART); por eso se prefiere curar a mano las aerolíneas que realmente usas.

Aviso de derechos: los textos de los anuncios se escriben propios, en el estilo de cada aerolínea. Los audios reales de aerolíneas, si se usan, son archivos locales del usuario en `data/` y nunca van al repo.

---

## REGLA 0 — No tocar los FPS del juego (condición del usuario)

Cero absoluto no se puede prometer sin medirlo. Por eso es un **criterio de aceptación medido**, no una promesa:

1. Todo lo nuevo (fases, humor, puntaje, textos) corre **en el servidor Python sobre datos que YA se leen**. No agrega ninguna petición al sim.
2. Las variables nuevas que haga falta leer van **solo en las listas lentas** (cada 1 s, 3 s o 10 s) y **sin esperar** respuesta (`_leer_sin_esperar`). Cada lectura con espera cuesta un frame; por eso no se usan.
3. **Nada de peticiones por frame por defecto.** El muestreador por frame (G real del toque) es opcional y está apagado hasta pasar la Puerta FPS.
4. El audio y la pantalla corren **en el iPad**, no en el PC del sim.
5. Un **interruptor** apaga toda la cabina (el servidor deja de evaluarla).
6. **Puerta FPS:** cada paso que agregue una variable o petición a SimConnect se mide: mismo avión, misma escena, 3 minutos, contador de FPS de MSFS, con y sin la cabina activa. Si la diferencia pasa el ruido de la medición, el paso se revierte o se baja la frecuencia. Se mide en tres escenas: aeropuerto con tráfico, crucero y aproximación.

---

## FASE 0 — Mediciones y pruebas (no tocan la app)

| # | Prueba | Cómo | Certeza |
|---|---|---|---|
| 0.1 | **Línea base de FPS** | Sin la app abierta, 3 escenas, anotar FPS | BAJA (se mide) |
| 0.2 | **FPS con tu app actual abierta** | Igual, con la app corriendo | BAJA (se mide) |
| 0.3a | **Grabador desde `/api/state`** | Script que consulta la app (HTTP) 4×/s y guarda CSV: GS, AGL, VS, on_ground, sim_rate, altitud, rumbo. **Costo extra para el sim: cero**, porque no pide nada nuevo | ALTA |
| 0.3b | **Grabador con variables extra** | Agrega G, aceleraciones, pitch, bank, flaps, luces, parking brake, motores, viento, en lecturas lentas. Pasa la Puerta FPS | MEDIA |
| 0.4 | **Variables en TUS aviones** | Ver si cambian al tocar en cabina: cinturones, luces, freno, motores | BAJA |
| 0.5 | **¿Se detecta la aerolínea?** | Leer `ATC AIRLINE`, `ATC FLIGHT NUMBER` y `ATC ID` con tus livreas | BAJA |
| 0.6 | **Vuelo a 1x y a 4x** | Un vuelo corto con aterrizaje a cada velocidad, grabado con 0.3 | BAJA |
| 0.7 | **Voz en el iPad** | Página de prueba con "Activar sonido" y `speechSynthesis`: qué voces en español hay, pantalla bloqueada, volumen. **Se puede hacer ya desde el iPad** | MEDIA |
| 0.8 | **Muestreador por frame (opcional)** | Conexión propia con SIM_FRAME para G; pasa la Puerta FPS o se descarta | MEDIA |
| 0.9 | **Turbulencia medida** | Con grabaciones: varianza de aceleración vertical en 10–20 s contra lo que sentiste | BAJA |
| 0.10 | **Estado de GSX Pro** (el usuario lo tiene instalado) | Listar las variables `FSDT_GSX_*` en tu instalación (con el listado de LVars de MSFS o el navegador de variables de FSUIPC) y ver cuáles cambian al embarcar, hacer pushback y desembarcar. No se asume ningún nombre hasta verlo | BAJA |

Salida: `HALLAZGOS-FASE0.md` con la respuesta de cada prueba.

---

## FASE 1 — Lógica pura (sin sim, sin pantalla)

Funciones que reciben datos y devuelven un resultado. Se prueban con pytest y con las grabaciones.

**1.1 Reglas**
- 1.1a Cargar `rules.json` → reglas. *Hecho:* carga el ejemplo mínimo. ALTA
- 1.1b Validar (campos obligatorios, rangos). *Hecho:* un archivo roto falla al arrancar con mensaje claro. ALTA

**1.2 Detector de fases** (cada subpaso se prueba con un trozo de grabación)
- 1.2a Parqueado ↔ taxi. ALTA
- 1.2b Carrera de despegue y ascenso. ALTA
- 1.2c Crucero. ALTA
- 1.2d Descenso y aproximación. ALTA
- 1.2e Toque, rodaje de llegada y fin. ALTA
- 1.2f Histéresis (no retroceder de fase) y casos raros: go-around, toque y despegue. MEDIA

**1.3 Aterrizaje**
- 1.3a Clasificar fpm → Butter/Suave/Firme/Duro (valores de borde). ALTA
- 1.3b Primer toque cuenta, rebotes se cuentan aparte. ALTA
- 1.3c Sumar la G solo si existe el muestreador. MEDIA

**1.4 Humor**
- 1.4a Núcleo: cada evento da un impulso (del `rules.json`) y el humor vuelve al valor base con el tiempo. *Hecho:* sin eventos converge a la base y nunca sale de 0–100. ALTA
- 1.4b Estados con nombre (Relajados… Eufóricos). ALTA
- 1.4c Multiplicador de nervios. ALTA

**1.5 Puntaje**
- 1.5a Categorías y penalizaciones/bonos. ALTA
- 1.5b Rango D–S+. ALTA
- 1.5c Reseña de 1–5 estrellas. ALTA

**1.6 Modos y presupuesto de avisos**
- 1.6a Chill / Estándar / Exigente. ALTA
- 1.6b Auto (según avión y largo de ruta). ALTA
- 1.6c Con sim rate > 1x: suspender penalizaciones menores, agrupar avisos. ALTA
- 1.6d Presupuesto: máximo de avisos por hora real y enfriamiento. ALTA

**1.7 Idioma y textos**
- 1.7a Cargador de textos por idioma (`es`, `en`). ALTA
- 1.7b Selección por aerolínea (código ICAO → idioma y tono; sin dato → español). ALTA
- 1.7c Anti-repetición de frases. ALTA

---

## FASE 2 — Integración en el servidor

- 2.1 Una sola llamada en `telemetry_loop` + interruptor de apagado. **Puerta FPS.** ALTA
- 2.2 Estado de cabina en memoria (regla de `server/core.py`). ALTA
- 2.3 `GET /api/cabina`. ALTA
- 2.4 Persistencia (como `current_flight.json`). ALTA
- 2.5 Pausa, reinicio y teletransporte (no cuentan como eventos). MEDIA
- 2.6 Guardar el resultado en el **historial de vuelos** (campo nuevo `cabina`; los vuelos viejos sin ese campo se siguen leyendo). ALTA
- 2.7 Mock de vuelo (extender `demo_medellin.py`). ALTA
- 2.8 Variables nuevas lentas (cinturones, aerolínea, etc.). **Puerta FPS.** MEDIA
- 2.9 Muestreador por frame, solo si 0.8 pasó. **Puerta FPS.** MEDIA

---

## FASE 3 — Pantalla (en el iPad)

- 3.1 Panel compacto, cerrado por defecto. *Hecho:* no tapa mapa, km restantes ni rumbo en 1180×820. ALTA
- 3.2 Barra de humor. ALTA
- 3.3 Feed de comentarios. ALTA
- 3.4 Selector de modo (por vuelo). ALTA
- 3.5 Selector de aerolínea/idioma manual (por si la detección falla). ALTA
- 3.6 Reseña final. ALTA
- 3.7 Pines en el mapa. MEDIA

---

## FASE 4 — Audio

- 4.1 Botón "Activar sonido" + voz del navegador. MEDIA (depende de 0.7)
- 4.2 Voz según idioma de la aerolínea (es / en). MEDIA
- 4.3 Cola de audio que no se acumula a 4x. ALTA
- 4.4 Packs de audio locales por aerolínea en `data/` (fuera del repo, por derechos). MEDIA

---

## ETAPAS F y G — Perfiles de piloto y carrera (idea del usuario, después de A–D)

**Cómo es en la realidad (simplificado):** un piloto de aerolínea normalmente no elige destino el día del vuelo. Crew scheduling arma su calendario (muchas veces por antigüedad y por preferencias que el piloto pide con antelación) y le asignan **viajes de varios tramos**, por ejemplo Medellín–Bogotá–Bucaramanga–Bogotá. Los pilotos sí cambian de aerolínea a lo largo de su carrera (de regionales a grandes, por horas de vuelo, experiencia y habilitaciones de tipo). Esto es general y simplificado; el juego puede ser más flexible.

**Decisión de diseño:** el vuelo se **asigna directamente** (como en la vida real), pero se muestra el **viaje completo del día** (los tramos que siguen), no solo el primero. Un límite configurable de "cambios" por día (por defecto 0 o 1) por si te cae algo que no quieres.

**F. Perfiles de piloto** (varios perfiles, cada uno con su historia)
- Un archivo por perfil en `data/perfiles/<nombre>.json` (fuera del repo).
- Guarda: aerolínea actual, posición actual, horas totales, vuelos, aterrizajes, puntualidad, viaje del día y **historial de empleos** (aerolínea, desde, hasta, horas, vuelos).
- Crear, elegir y borrar perfiles; el historial de vuelos existente se asocia al perfil.

**G. Carrera y ofertas de otras aerolíneas**
- Reglas en `rules.json`: horas mínimas, promedio de aterrizajes, puntualidad, para recibir una oferta.
- Una oferta solo puede venir de aerolíneas que **ya están en tu `flota.txt`** (si no tienes aviones de American, no hay oferta de American, porque no se podría asignar nada).
- Aceptar una oferta cambia la aerolínea del perfil (el historial queda); rechazarla no pasa nada.
- Aquí el puntaje y el humor vuelven a importar: **son lo que decide tus ascensos y ofertas**.

| # | Paso | Certeza |
|---|---|---|
| F1 | Formato del perfil + lector/escritor con pruebas (incluye migración si el formato cambia) | ALTA |
| F2 | Elegir/crear/borrar perfil en la pantalla | ALTA |
| F3 | Historial de empleos | ALTA |
| G1 | Reglas de oferta en `rules.json` | ALTA |
| G2 | Generar y mostrar ofertas; aceptar/rechazar | ALTA |

---

## FASE 5 — Opcional
Pasajeros con nombre, dilemas, reputación por aerolínea, SimBrief, cinturones al avión, carga.

---

## Plan B
- Cinturones no se pueden leer → botón virtual propio.
- No hay G por frame o no pasa la Puerta FPS → solo fpm para el aterrizaje.
- No se detecta la aerolínea → selector manual (paso 3.5).
- La voz no sirve bien en el iPad → solo texto y sonidos cortos.
- A 4x los números no son confiables → a más de 1x solo la reseña final.

## Decisiones tomadas
1. Cero impacto en FPS → Regla 0 y Puerta FPS.
2. Más fases → este documento ya está partido en pasos chicos.
3. Idioma: español por defecto; cambia según la aerolínea.
4. Modo por defecto: **Auto** (paso 1.6b), y se puede cambiar. Es un solo valor en `rules.json`, así que se decide al probar.
5. El resultado se guarda en el historial de vuelos (paso 2.6).

## Aviones que usa el usuario
"str" (por aclarar), A320, A330, 737, 747, 787, CJ y algunos más. Es un rango muy amplio, y eso cambia tres cosas:

1. **Categorías de avión.** Las reglas no pueden ser iguales para todos. `rules.json` agrupa por categoría (según el ICAO y el MTOW que la app ya detecta: `ac_icao`, `ac_mtow_lb`):
   - jet pequeño / privado (CJ): sin cabina de aerolínea; modo reducido (solo aterrizaje y reseña) o apagado.
   - narrowbody (A320, 737).
   - widebody (A330, 747, 787): umbrales de aterrizaje distintos (un avión pesado se evalúa distinto; no existe un fpm ideal universal).
2. **Matriz de la prueba 0.4:** avión × variable (cinturones, luces, freno, motores, aerolínea). Cada avión de terceros se comporta distinto, así que se prueba uno por uno y se anota en una tabla. Si un avión no expone algo, ese avión usa el Plan B.
3. **Detección de fases por categoría:** las alturas y velocidades de descenso/aproximación cambian entre un CJ y un 747 (paso 1.2d se parametriza por categoría).

## Aclarado por el usuario
- "str" = **ATR** (turbohélice regional). Se agrega la categoría **turbohélice** (vuelos cortos, alturas y velocidades menores; encaja con el perfil de vuelos cortos colombianos).
- Aviones: ATR, A320, A330, 737, 747, 787, CJ y algunos más.
- Aerolíneas: Avianca, LATAM, JetSMART (ejemplos). Cada una tendrá su paquete de textos en español con su tono (JetSMART: bajo costo, servicio de pago; Avianca y LATAM: servicio completo). Los códigos ICAO exactos NO se asumen: se confirman en la prueba 0.5 con las livreas reales.
- Addon que usaba en FSX/P3D: **FsPassengers**. Referencia de lo que se quiere recuperar: pasajeros que reaccionan a cómo vuelas, anuncios y sonidos, servicios a bordo, registro de vuelos y carrera.

## Todavía pendiente
- ¿Qué parte de FsPassengers disfrutaba más? (reacción de pasajeros / sonidos / carrera y dinero). Si fue la carrera, "reputación y carrera" sube de la Fase 5 a una fase propia más temprana.
- Lista completa de aviones y aerolíneas (para la matriz 0.4 y los paquetes de texto).
