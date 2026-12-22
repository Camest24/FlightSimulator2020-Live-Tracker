# Cinco ideas: plan por etapas

> Se ejecuta en la misma sesión, una etapa a la vez (superpowers:executing-plans). Cada etapa
> termina con algo que se ve en pantalla y no se empieza la siguiente hasta que el usuario la mire.

**Meta:** copiloto que responde, pasaporte, avión con historia, vuelos especiales y días que se complican.

**Arquitectura:** la lógica va en módulos nuevos y puros de `server/` (reciben datos y devuelven datos),
con rutas finas en `app.py`. Todo se ve dentro del modo aerolínea. No se le pide ninguna SimVar nueva al sim.

**Diseño:** `design/pasaporte-y-copiloto.html` (local, sin commitear: lleva vuelos reales y el repo es público).

## Orden

| # | Etapa | Por qué ahí | Tamaño |
|---|---|---|---|
| 1 | Copiloto | Se nota en cada vuelo; casi todos los datos ya existen | Grande |
| 2 | Pasaporte | Solo lee el historial, no arriesga nada | Mediana |
| 3 | Avión con historia | Usa el mismo recorrido del historial que la 2; el copiloto puede contarla | Mediana |
| 4 | Vuelos especiales | Toca cabina y textos; más fácil con copiloto y pasaporte ya hechos | Mediana |
| 5 | El día se complica | Es la única que cambia el viaje guardado: la de más riesgo, va al final | Grande |

## Reglas para todas

- `#aero-btn`, `#aero-modal`, `#aero-aviso` y el orden actual de los scripts no cambian; un script nuevo va al final.
- Nada de `showToast(` en los scripts del modo; los avisos salen por `aeroAviso`.
- Si falta un dato, se dice que falta. Nunca se inventa un número, una ruta ni un METAR.
- Si el servidor falla, la página no cambia nada de lo que ya mostraba.
- `carrera` y `casual_hermano` separados. Los vuelos SKMD-SKRG (en los dos sentidos) son del hermano.
- `data/` nunca se versiona. Comentarios en español con el porqué.
- Pruebas completas una vez al final de cada etapa, y un commit por tarea.

## Lo que más puede fallar

- Preguntar sin ruta puesta: responde lo que sí sabe y dice qué falta.
- Sin internet o sin clave de IA: las preguntas conocidas funcionan igual.
- El micrófono abierto en los dos botones a la vez: abrir uno cierra el otro.
- Una pregunta que llega a los pasajeros como anuncio, o al revés: cada botón usa su propia ruta.
- El copiloto hablando encima de un anuncio de cabina: espera a que termine.

---

# Etapa 1: Copiloto

**Lo que se ve:** botón de audífonos al lado del micrófono. Se toca, se pregunta por voz, por texto o con
una pregunta rápida, y contesta en el panel y en voz alta.

**Cómo funciona:**

```
pregunta -> página junta los hechos que ya calcula (calcVnav, ETA) -> POST /api/copiloto
         -> servidor suma estado del sim, viaje y METAR
         -> ¿pregunta conocida? sí: respuesta hecha con los hechos, sin IA
                                no: IA, con los hechos y la orden de no inventar números
```

**Alternativas descartadas:** mandar todo a la IA (tarda, necesita internet y puede inventar alturas) y
pasar `calcVnav` a Python (habría dos cálculos del mismo descenso que se pueden contradecir).

### Tarea 1.1: `server/copiloto.py`, entender y responder

**Archivos:** crear `server/copiloto.py` y `tests/test_copiloto.py`.

**Interfaz:**
- `entender(texto: str) -> str | None`: `"altura"`, `"metar_destino"`, `"metar_cerca"`, `"bajar"`, `"como_vamos"`, `"combustible"`, `"velocidad"` o `None`.
- `nivel_recomendado(techo_ft: float, rumbo_mag: float | None, fuente: str) -> int`: con `fuente` `"tuyo"` o `"plan"` lo respeta; con las demás ajusta al nivel de la regla semicircular más cercano sin pasarse de `techo_ft` (rumbo 0-179 impar, 180-359 par; por debajo de 18.000 ft o sin rumbo, solo redondea a miles).
- `responder(intencion: str, hechos: dict) -> dict`: `{"texto", "voz", "raw"}`; `raw` es el METAR crudo o `None`.
- Claves de `hechos`: `destino_icao, destino_nombre, nm_restantes, techo_ft, fuente_techo, tod_nm, tod_min, eta_min, rumbo_mag, alt, gs, vs, on_ground, fuel_gal, endurance_min, metar`. Todas pueden ser `None`.

- [ ] Pruebas primero:
  - `entender("a que altura me recomiendas ir")` da `"altura"`; `"léeme el metar de esta zona"` da `"metar_cerca"`; `"cómo está el clima en Bogotá"` da `"metar_destino"` si Bogotá es el destino; `"cuéntame un chiste"` da `None`.
  - `nivel_recomendado(22000, 132, "estimado") == 21000`; `(22000, 270, "estimado") == 22000`; `(35000, 270, "plan") == 35000`.
  - `responder("altura", {todo None})` pide poner un destino y no contiene ningún dígito.
  - `responder("bajar", {"tod_nm": None, "on_ground": False, "vs": -1500, ...})` dice que ya van bajando.
  - Cada número que aparece en `texto` sale de `hechos` (prueba que extrae los dígitos y los compara).
- [ ] Verlas fallar, implementar, verlas pasar, commit `feat(copiloto): entender preguntas y responder con datos reales`.

### Tarea 1.2: la IA para lo que no está en la lista

**Archivos:** `server/copiloto.py`, `tests/test_copiloto.py`.

**Interfaz:** `preguntar_ia(texto: str, hechos: dict, charla: list[dict]) -> str | None`. Usa
`pasajeros._config_ia_voz()` para el proveedor y la clave, con un prompt propio de copiloto (español,
máximo 3 frases, solo números que estén en los hechos). Recuerda las últimas 6 líneas de la charla.

- [ ] Pruebas con `urllib` falso, sin salir a internet:
  - Sin clave devuelve `None`.
  - Con error de red o respuesta vacía devuelve `None`, sin que la clave aparezca en el log.
  - Una respuesta con una altitud o nivel que no está en los hechos se descarta y devuelve `None`.
- [ ] Implementar, commit `feat(copiloto): preguntas libres con IA`.

### Tarea 1.3: ruta `POST /api/copiloto`

**Archivos:** `app.py`, `tests/test_copiloto.py`.

**Interfaz:** recibe `{"texto", "guia": {techo_ft, fuente_techo, tod_nm, tod_min, eta_min, nm_restantes, rumbo_mag, destino}}`.
Devuelve `{"ok": true, "texto", "voz", "raw", "fuente": "datos" | "ia", "nombre"}`. Texto vacío: 400.
El METAR se pide con `metar.por_icao` o `metar.cercano`, fuera de `lock`.

- [ ] Pruebas: pregunta de altura con guía completa; METAR con `metar._pedir` falso; servicio del METAR caído (dice que no pudo leerlo); sin IA y pregunta desconocida (dice qué sí sabe responder); el humor de los pasajeros no cambia al preguntar.
- [ ] Implementar, commit `feat(copiloto): ruta del servidor`.

### Tarea 1.4: el copiloto de hoy

**Archivos:** `server/copiloto.py`, `tests/test_copiloto.py`.

**Interfaz:** `de_hoy(perfil_id: str, fecha: str, historial: list) -> {"nombre", "iniciales", "vuelos_juntos"}`.
Grupo fijo de 8 por piloto, sacado de `server/datos/nombres.json`; el mismo todo el día y repetido con los
días. `flight_store` guarda `copiloto` en cada vuelo nuevo y de ahí se cuentan los vuelos juntos.

- [ ] Pruebas: mismo día, mismo copiloto; en 30 días salen al menos 4 y ninguno fuera del grupo; vuelos viejos sin `copiloto` no rompen la cuenta.
- [ ] Implementar, commit `feat(copiloto): copiloto con nombre que se repite`.

### Tarea 1.5: botón, panel y voz

**Archivos:** crear `static/js/copiloto.js` (después de `perfiles.js`) y `tests_js/copiloto.test.js`; modificar
`templates/index.html`, `static/css/main.css` y `tests/test_protecciones.py` (orden del script y sin `showToast(`).

**Interfaz:** `copGuia()` junta los hechos con `calcVnav` y `etaMinutes`; `copPreguntar(texto)` envía y pinta;
`#aero-cop-btn` abre `#aero-cop`. Reutiliza `cabIniciarMic(alTexto, alEstado, lang)` y la voz de `cabina.js`.

- [ ] Pruebas: `copGuia()` sin ruta manda `null` y no revienta; con `!r.ok` la charla queda igual y sale el aviso; preguntar nunca llama a `/api/anuncio_voz`; el texto del usuario se escapa; abrir un micrófono cierra el otro.
- [ ] Preguntas rápidas según el momento: en tierra altura, METAR de aquí y METAR del destino; en crucero cuándo bajar, METAR del destino y cómo vamos; bajando velocidad y METAR del destino.
- [ ] Implementar con el vidrio del mockup, commit `feat(copiloto): botón, panel y voz`.

### Tarea 1.6: que avise solo

**Archivos:** `static/js/copiloto.js`, `static/js/flight-progress.js`, `tests_js/copiloto.test.js`.

Solo dos avisos: "en unos 3 minutos empezamos a bajar" y "ya toca bajar". Salen del mismo `avisoTod` que ya
existe. Interruptor "El copiloto avisa" en Ajustes, prendido por defecto.

- [ ] Pruebas: cada aviso sale una sola vez por destino; con el interruptor apagado queda solo el aviso de siempre.
- [ ] Implementar, commit `feat(copiloto): avisos de descenso`.

### Tarea 1.7: cierre

- [ ] Suite completa, pyflakes, capturas a 1180x820 en tierra, crucero y descenso, y `CLAUDE.md` al día.
- [ ] El usuario lo prueba en el iPad.

---

# Etapa 2: Pasaporte

- `server/pasaporte.py`, `armar(historial, perfil, aeropuertos) -> {"sellos", "paises", "continentes"}`. Puro: se calcula del historial y no guarda nada aparte, así que si se borra un vuelo se va su sello.
- `GET /api/pasaporte`, icono nuevo en `#aero-iconos` y panel del mockup. En la app los países se pintan en el globo de Mapbox, sin cargar otra librería.
- Cuenta: destino distinto del origen, con aterrizaje guardado, del piloto activo, sin duplicados, sin `casual_hermano` y sin SKMD-SKRG.
- Aterrizaje de más de 1.500 ft/min: suma aeropuerto y país como cualquier otro (lo decidió el usuario el 2026-12-22), pero penaliza: el sello queda marcado como "aterrizaje duro" y baja la reputación con la aerolínea. Antes de tocar nada, revisar cuánto castiga ya `carrera.nota_vuelo`, para no cobrarlo dos veces. Un aterrizaje bueno posterior limpia la marca del sello, no la reputación.
- Al ganar un sello nuevo, aparece en la pantalla de Llegada.
- Pruebas clave: cada exclusión por separado, aterrizaje duro que suma y luego se limpia, aeropuerto que no está en la base, historial vacío.

# Etapa 3: Avión con historia

- `server/aviones.py`, `ficha(historial, titulo) -> {"matricula", "horas", "vuelos", "ultimo", "reportes"}`. La identidad es la librea (`avion` del historial). La matrícula es la del sim (`atc_id`, que ya se lee) y se empieza a guardar en cada vuelo; si no hay, no se muestra.
- Reporte según el último aterrizaje de ese avión: 600 ft/min o más, revisión visual del tren; 1.000 o más, inspección completa. Se cierra solo tras dos aterrizajes suaves. Solo texto: nunca daña ni bloquea nada en el sim.
- Se ve en Antes de salir, junto al tramo, y se le puede preguntar al copiloto ("¿cómo está el avión?").
- Pruebas clave: dos libreas del mismo tipo no se mezclan; vuelos viejos sin matrícula; el reporte abre y cierra.

# Etapa 4: Vuelos especiales

- `server/especiales.py` y `server/datos/especiales.json`: `del_vuelo(fecha_sim, origen, destino, historial, semilla) -> dict | None`.
- Tres para empezar: Navidad (del 16 de diciembre al 6 de enero), hinchas (al azar, 1 de cada 15 vuelos nacionales) y primer vuelo a un destino (sale del pasaporte).
- Cambia la mezcla de pasajeros, la ocupación, los comentarios y un anuncio. Una etiqueta en Antes de salir lo avisa.
- Pruebas clave: el mismo vuelo da siempre lo mismo aunque se reinicie la app; nunca en carga ni en `casual_hermano`.
- Por confirmar al llegar: si el sim entrega la fecha. Hoy solo se lee la hora; si no se puede, se usa la fecha de la PC.

# Etapa 5: El día se complica

- `server/imprevistos.py` y `server/datos/imprevistos.json`: `proponer(est, hora_sim, semilla) -> dict | None` y `resolver(est, opcion) -> est`.
- Dos para empezar: esperar pasajeros en conexión (sale tarde, mejor humor) y tramo cancelado con otro destino posible.
- Como mucho uno cada tres días, solo en tierra y entre tramos, y siempre se puede decir que no sin castigo.
- Todo cambio pasa por `despacho.mutar`. No repite lo que tenían los dilemas viejos (botones en vuelo): `test_limpieza_pendiente.py` sigue vigilando.
- Pruebas clave: nunca en el aire, ni con un plan de MSFS mandando, ni dos veces por reiniciar; el tramo nuevo cumple alcance, pista y las 10 h de bloque.

Las etapas 2 a 5 se detallan en tareas, como la 1, al llegar a cada una: lo que el usuario diga de la anterior las puede cambiar.
