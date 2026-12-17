# Medir los FPS con y sin la app (pruebas 0.1 y 0.2)

Objetivo: saber si la app (MSFS Live) le quita FPS al simulador. Es la "Puerta FPS" de la
Regla 0: lo que se mida acá es la línea base para comparar cada paso futuro.

## Antes de empezar (una sola vez)

1. **Contador de FPS:** en MSFS, Opciones → General → Desarrolladores → Modo desarrollador
   **activado**. En la barra de arriba que aparece: Opciones → **Display FPS**. Muestra el
   FPS actual y el promedio.
2. **Mismas condiciones en todas las mediciones:**
   - Mismo avión y librea (sugerido: el que más usas, p. ej. el A320 de FBW).
   - Clima: preset **Cielo despejado**. Hora fija (por ejemplo 12:00, sin que avance).
   - Tráfico en vivo/IA: **como lo usas siempre**, pero igual en todas.
   - Vista: cabina, mirando al frente, **sin mover la cámara** durante los 3 minutos.
   - Sin grabar video, sin navegador pesado abierto en el PC, mismas apps de fondo.
3. **"Con la app"** significa como la usas de verdad: `python app.py` corriendo **y** el iPad
   con el mapa abierto (el iPad le pide datos 10 veces por segundo).

## Cómo medir cada escena

Cada escena se mide **tres veces seguidas: sin app → con app → sin app** (3 minutos cada
una). Así, si el sim se calienta o cambia algo con el tiempo, se nota: se compara "con app"
contra el promedio de los dos "sin app".

En cada tramo de 3 minutos, anota el FPS que marca el contador **cada 30 segundos**
(6 lecturas) y saca el promedio. Si usas CapFrameX o MSI Afterburner, mejor: anota el
promedio y el "1 % low" que te dan.

Para abrir/cerrar la app entre tramos: cierra `app.py` con Ctrl+C (o la ventana) y espera
10 s antes de empezar el tramo "sin app"; ábrela y espera a que el iPad muestre el avión
antes de empezar el tramo "con app".

## Las tres escenas

| Escena | Dónde | Cómo |
|---|---|---|
| **1. Aeropuerto** | SKRG (José María Córdova), en puerta, motores apagados | Cargar el vuelo en una puerta, esperar 1 minuto a que cargue todo, y medir |
| **2. Crucero** | Cualquier ruta, a FL350 estable, con piloto automático | Ya nivelado, sin cambiar nada del AP durante los 9 minutos |
| **3. Aproximación** | Final a SKRG o SKBO, ~10 NM, 3000 ft sobre el terreno | Ponerse ahí con el punto "Aproximar" + Teletransportarme de la app (y cerrar la app si el tramo es "sin app") |

En la escena 3 el avión se mueve: para cada uno de los tres tramos vuelve a ponerte en el
mismo punto de la final. Tres minutos a ~180 kt son ~9 NM: empieza a ~12 NM y con el
piloto automático en la senda, para que no aterrices a mitad de la medición.

## Hoja para anotar

| Escena | Tramo | Lecturas cada 30 s | Promedio |
|---|---|---|---|
| Aeropuerto | sin app | | |
| Aeropuerto | con app | | |
| Aeropuerto | sin app | | |
| Crucero | sin app | | |
| Crucero | con app | | |
| Crucero | sin app | | |
| Aproximación | sin app | | |
| Aproximación | con app | | |
| Aproximación | sin app | | |

Avión: ______  Clima: ______  Tráfico: ______  Resolución/ajustes gráficos: ______

## Cómo se lee el resultado

- **Ruido** = diferencia entre los dos "sin app" de la misma escena.
- Si "con app" está por debajo del promedio de los "sin app" **por más que el ruido**, la app
  le quita FPS en esa escena. Si queda dentro del ruido, no se nota.
- Pásame la hoja (o una foto) y la anoto en `HALLAZGOS-FASE0.md`.
