# Pruebas automáticas

Pruebas del tipo "si pasa esto, debería pasar aquello", con valores concretos.
**No necesitan MSFS abierto**, no salen a internet y **nunca tocan `data/`**: tus vuelos
guardados están a salvo (cada prueba usa una carpeta temporal propia).

## Cómo se corren

Doble clic en `probar.bat`, o a mano desde la raíz del proyecto:

```
pip install -r requirements-dev.txt     # una sola vez (instala pytest)
python -m pytest                         # servidor (Python)
node --test "tests_js/*.test.js"         # página (JavaScript); Node 18 o más nuevo
```

Resultado esperado hoy: `987 passed` en Python (ninguna pendiente) y `pass 280` en JavaScript.

Para ver solo un tema: `python -m pytest tests/test_fin_de_vuelo.py -v`
Para ver qué queda pendiente y por qué: `python -m pytest -rx`

## Qué prueba cada archivo

| Archivo | Qué cubre |
|---|---|
| `tests/test_geo.py` | Distancias, rumbos y desvío lateral, con valores exactos (1° = 60,04 NM...) y propiedades (A→B = B→A, desigualdad triangular) |
| `tests/test_navdata.py` | Lectura de aeropuertos, pistas y VOR (CSV de OurAirports), aeropuerto más cercano, índice de VOR por celdas (comparado contra revisar uno por uno), intersecciones y red de aerovías |
| `tests/test_routing.py` | Generador de rutas por VOR (pasillo, saltos máximos, desvío ≤ 15 %, sin volantazos) |
| `tests/test_msfs_plan.py` | Lectura del `.PLN` de MSFS: coordenadas, filtro de TIMECLIMB/TIMECRUIS/TIMEDSCNT, crucero, archivos rotos |
| `tests/test_flight_store.py` | Vuelo actual y historial en disco: guardar/cargar, archivos corruptos, regla de 5 puntos, teletransportes que no suman distancia |
| `tests/test_fin_de_vuelo.py` | Cierre automático (45 s quieto, ≤ 25 kt), touch and go, nuevo despegue borra el rastro, nota del aterrizaje (peor VS del último segundo, rebotes) |
| `tests/test_telemetria.py` | El bucle **real** de telemetría contra un simulador falso: unidades (radianes → grados), reconexión tras 5 fallos, rastro y tope de 6000 puntos, teletransporte vs sim rate alto, tiempo de vuelo con el reloj del sim y pausa, y un vuelo completo SKRG → SKBO que se guarda solo |
| `tests/test_api.py` | Las direcciones `/api/...` que usa la página: historial, buscador, navdata, rutas, luces, hora, teletransporte, tren |
| `tests/test_protecciones.py` | Lo que **no se puede romper**: botón 3D, la demo de Medellín, el orden de los scripts, que cada `fetch` del JS tenga su ruta en el servidor |
| `tests/test_pendientes.py` | Los fallos que encontraron las pruebas, ya arreglados: radio ilegible en navdata, teletransporte con coordenadas imposibles |
| `tests/test_limpieza_pendiente.py` | Lo que se borró en la limpieza (clima, tráfico, rutas sin botón...): que no vuelva |
| `tests_js/carga.test.js` | Que la página cargue entera sin errores |
| `tests_js/calculos.test.js` | ETA con el avión parado y en vuelo, regla 3:1 con elevación del destino, T/D, techo en rutas cortas, perfiles de avión (código ICAO > nombre > motor y peso), velocidades y flaps de la tabla de descenso, rumbo magnético |

Piezas de apoyo: `tests/conftest.py` (aislamiento: carpeta temporal, sin internet, estado
limpio, reloj falso) y `tests/simfalso.py` (simulador falso para el bucle de telemetría).
`tests_js/entorno.js` carga los scripts de la página en Node con un "navegador" de mentira.

## Las pruebas marcadas `xfail` (pendientes)

Hoy no queda ninguna: todas se resolvieron en la limpieza y los arreglos del 2026-12-02.
El mecanismo sirve para la próxima vez que una prueba destape algo que no se arregla en
el momento.

Una prueba que describe cómo **debería** ser la app pero hoy falla se marca
`@pytest.mark.xfail(strict=True, reason=...)` y pytest las cuenta como "xfailed" (falla
esperada), así que el conjunto sigue en verde.

Cuando se arregla o se limpia algo, su prueba empieza a pasar y pytest lo marca como
**error** (`XPASS(strict)`). Es a propósito: la señal para **borrar esa línea `xfail`**.
Desde ahí la prueba es normal y protege el arreglo para siempre.

## Regla para agregar pruebas nuevas

- Nombre en español que se lea como una frase: `test_si_..._entonces_...`.
- Valores concretos (no "funciona bien"): `assert etaMinutes(450) == 75`.
- Nada de `time.sleep` real: usar el fixture `reloj`.
- Nada de internet ni de `data/` real: los fixtures `autouse` de `conftest.py` ya lo impiden.
