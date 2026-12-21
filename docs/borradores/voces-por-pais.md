# Borrador — Voces y Banderas por País para Pasajeros (`cabina-carrera`)

> **Alcance:** documento de diseño y datos (Tanda 5, sin cambios de código).  
> **Fuentes auditadas (solo lectura):** `server/datos/pasajeros.json`, `server/datos/nombres.json`, `server/datos/cabina_viva.json` y `server/pasajeros.py` (`region_de`, `region_por_ruta`, `_bautizar`, `REGIONALISMOS_CABINA`, `_aplicar_modismo_suave`).

---

## 1. Auditoría de `"parce"` y otros modismos colombianos en `server/datos/pasajeros.json`

### 1.1 Hallazgo principal sobre `"parce"`
- En **`server/datos/pasajeros.json`**, la palabra `"parce"` (y `"parcero"`) aparece **`0` veces**.
- En **`server/datos/cabina_viva.json`**, `"parce"` también aparece **`0` veces** (`"tinto"` aparece `2` veces).
- **Origen real de la repetición de `"parce"`:** está en **`server/pasajeros.py`**, en 2 lugares:
  1. `REGIONALISMOS_CABINA["colombia"]["modismos_broma"]` (línea 1057): `("parce", "de una", "qué susto", "fresco", "tranquilos")` — `"parce"` ocupa la **posición 0** (`pool[0]`), que es el valor por defecto cuando `_aplicar_modismo_suave()` (línea 1134) se invoca sin `rng` o cae en el primer elemento al prefijar frases cortas en tono `broma_cabina`.
  2. `REGIONALISMOS_CABINA["colombia"]["guia"]` (línea 1058): `"base Colombia con modismos suaves (ej. parce, de una, tranquilos, qué susto; máx. 1-2 por intervención)"` — al ir primero en el prompt del LLM (Groq), el modelo lo reutiliza con frecuencia excesiva.

### 1.2 Conteo exacto de modismos colombianos en `server/datos/pasajeros.json` (sección `"es"`)

| Expresión / Modismo | Ocurrencias en `pasajeros.json` | Claves exactas y frases |
|---|---:|---|
| `parce` / `parcero` | **0** | *(ninguna; viene de `REGIONALISMOS_CABINA` / `_aplicar_modismo_suave` en `server/pasajeros.py`)* |
| `tinto` (+ `regó`) | **1** | `es.turbulencia`: `"¡Se me regó el tinto!"` |
| `pandebono` | **1** | `es.servicio`: `"¿Habrá pandebono?"` |
| `de afán` | **1** | `es.rodaje_rapido`: `"Este piloto va de afán."` |
| `cafecito` | **1** | `es.servicio`: `"Por fin, un cafecito."` |
| `uy` *(interjección al inicio; excluye "muy")* | **5** | `es.turbulencia` (`"Uy, se está moviendo mucho…"`), `es.banco` (`"Uy, esa curva estuvo fuerte."`), `es.rodaje_rapido` (`"Uy, qué rápido va por la pista."`), `es.rebote` (`"¡Uy, rebotamos!"`), `es.aterrizaje_firme` (`"Uy, se sintió el golpe."`) |
| `baches` | **1** | `es.turbulencia`: `"Agárrense que hay baches."` |
| `chévere` / `bacano` / `fresco` / `de una` / `juicioso` / `qué susto` | **0** | *(ninguna en `pasajeros.json`)* |

**Resumen:** aunque `"parce"` no está en `pasajeros.json`, el banco `"es"` actual suena uniformemente colombiano por `"tinto"`, `"pandebono"`, `"de afán"` y el uso repetido de `"Uy, …"` (5 de 18 claves de vuelo), sumado a la inyección de `"parce"` desde `server/pasajeros.py`.

---

## 2. Tabla: Región de `nombres.json` → País (ISO 3166-1 alpha-2) → Bandera

Actualmente `server/datos/nombres.json` agrupa 10 claves de región y `_bautizar(region)` asigna el **85 %** de los pasajeros a la región de la aerolínea/ruta (`region_de` / `region_por_ruta`) y el **15 %** (`MEZCLA_NOMBRES`) al azar entre las demás regiones. Varias regiones agrupan múltiples países; la tabla distingue el **país principal / desglose sugerido** cuando haya señal de aerolínea o prefijo ICAO, y un pool ponderado cuando la región es multinacional.

| Región en `nombres.json` | Países (ISO) | Bandera | Criterio de asignación (aerolínea / prefijo ICAO / respaldo) |
|---|---|---|---|
| `es_latam` | `CO` Colombia | 🇨🇴 | Aerolíneas colombianas (`avianca`, `satena`, `wingo`, `clic`, `aces`, `sam`) o prefijo `SK` |
| `es_latam` | `AR` Argentina | 🇦🇷 | `aerolineas argentinas`, `austral` o prefijo `SA` |
| `es_latam` | `MX` México | 🇲🇽 | `aeromexico`, `volaris`, `viva aerobus` o prefijo `MM` |
| `es_latam` | `CL` Chile | 🇨🇱 | `latam`, `jetsmart` o prefijo `SC` |
| `es_latam` | `PE` Perú | 🇵🇪 | Prefijo `SP` (o `latam` en rutas `SP*`) |
| `es_latam` | `VE` Venezuela | 🇻🇪 | `conviasa`, `viasa` o prefijo `SV` |
| `es_latam` | `EC` Ecuador, `PA` Panamá, `UY` Uruguay, `BO` Bolivia, `CR` Costa Rica | 🇪🇨 🇵🇦 🇺🇾 🇧🇴 🇨🇷 | Prefijos `SE`, `MP`, `SU`, `SL`, `MR` (`copa` → `PA`, `boliviana` → `BO`); heredan voz `es` base si no tienen bloque propio |
| `es_es` | `ES` España | 🇪🇸 | `iberia`, `iberojet`, `wamos` o prefijos `LE`, `GC` |
| `pt_br` | `BR` Brasil *(respaldo `PT` Portugal)* | 🇧🇷 *(🇵🇹)* | `azul` o prefijo `SB` → `BR`; `tap` / `LP` → `PT` (fallback voz `BR` o `pt`) |
| `en` | `US` Estados Unidos | 🇺🇸 | `american`, `delta`, `united`, `alaska`, `southwest`, `frontier`, `hawaiian`, `skywest` o prefijo `K` |
| `en` | `GB` Reino Unido, `CA` Canadá, `AU` Australia, `IE` Irlanda, `NZ` Nueva Zelanda | 🇬🇧 🇨🇦 🇦🇺 🇮🇪 🇳🇿 | `british`/`virgin`/`EG` → `GB`, `air canada`/`C` → `CA`, `qantas`/`Y` → `AU`, `ryanair`/`EI` → `IE`, `new zealand` → `NZ` (voz `en`) |
| `fr` | `FR` Francia *(respaldo `BE` Bélgica)* | 🇫🇷 *(🇧🇪)* | `air france`, `corsair`, `LF` → `FR`; `brussels`/`sabena` → `BE` |
| `de` | `DE` Alemania *(respaldo `CH` Suiza, `AT` Austria)* | 🇩🇪 *(🇨🇭 🇦🇹)* | `lufthansa`/`condor`/`eurowings`/`ED` → `DE`; `swiss`/`LS` → `CH`; `austrian`/`LO` → `AT` |
| `it` | `IT` Italia | 🇮🇹 | `alitalia` o prefijo `LI` |
| `eu_other` | `NL` Países Bajos, `PL` Polonia, `SE` Suecia, `NO` Noruega, `FI` Finlandia, `GR` Grecia | 🇳🇱 🇵🇱 🇸🇪 🇳🇴 🇫🇮 🇬🇷 | `klm`/`martinair` → `NL`, `lot` → `PL`, `scandinavian` → `SE`, `finnair` → `FI`, `LG` → `GR` |
| `mena` | `AE` Emiratos Árabes, `QA` Catar, `TR` Turquía, `SA` Arabia Saudita, `EG` Egipto | 🇦🇪 🇶🇦 🇹🇷 🇸🇦 🇪🇬 | `emirates`/`etihad`/`OM` → `AE`, `qatar`/`OT` → `QA`, `turkish`/`pegasus`/`LT` → `TR`, `saudia`/`OE` → `SA`, `egyptair`/`HE` → `EG` |
| `asia` | `JP` Japón, `KR` Corea del Sur, `CN` China, `SG` Singapur, `TH` Tailandia, `PH` Filipinas | 🇯🇵 🇰🇷 🇨🇳 🇸🇬 🇹🇭 🇵🇭 | `ana`/`japan air`/`RJ` → `JP`, `korean`/`asiana`/`RK` → `KR`, `air china`/`Z` → `CN`, `singapore`/`WS` → `SG`, `thai`/`VT` → `TH` |

> **Nota sobre mezcla realista:** en un vuelo regional (ej. `SKBO → SKRG` en Avianca), ~80–85 % salen con `CO` 🇨🇴 y el 15–20 % restante con mezcla internacional/vecina (`US`, `MX`, `PE`, `AR`, `ES`, `BR`, etc.). En vuelos internacionales (ej. `SKBO → KMIA` o `SKBO → LEMD`), conviene repartir la mayoría entre origen y destino (p. ej. 45 % origen, 40 % destino, 15 % terceros países).

---

## 3. Banco de Voces por País (9 países × 12 claves × 3 variantes = 324 frases)

Reglas aplicadas a todas las frases:
- Frases cortas, naturales y con puntuación limpia para lectura en iPad y pausas de TTS.
- **Máximo 1 modismo por frase** (y varias frases en tono natural del país sin forzar jerga).
- Cero sobreuso de `"parce"` (aparece **0 veces** en las 36 frases de Colombia para compensar el desgaste previo; se reserva si acaso de forma esporádica en IA conversacional, nunca como prefijo mecánico).

### 3.1 Colombia (`CO` 🇨🇴)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Qué aterrizaje tan suave, muy bien capitán. | Ni se sintió el toque, excelente llegada. | Qué calidad de aterrizaje, llegamos perfecto. |
| `aterrizaje_duro` | Qué golpe tan duro, se me fue el aire. | Uy, ese toque estuvo bien pesado. | Me dolió hasta la espalda con ese aterrizaje. |
| `aterrizaje_firme` | Se sintió firme, pero bien controlado. | Un poquito fuerte al tocar, pero llegamos sanos. | Toque seco en la pista, todo bajo control. |
| `turbulencia` | Ojo con el tinto, que esto se está moviendo. | Está bien movido este pedazo, mejor me abrocho. | Qué sacudida tan larga, ojalá pase pronto. |
| `despegue` | ¡Listo, nos fuimos! Qué buena subida. | Qué rico se siente cuando despega. | Chao ciudad, buen viaje para todos. |
| `servicio` | Un tintico ahorita cae de maravilla. | Qué bien que ya pasaron con las bebidas. | Ojalá alcancen a dar algo de comer. |
| `llegada_bien` | Qué vuelo tan tranquilo, muchas gracias. | Excelente servicio, da gusto viajar así. | Todo salió juicioso y a tiempo, perfecto. |
| `llegada_mal` | Qué vuelo tan largo y pesado, por fin bajamos. | Hoy sí nos tocó sufrirla, menos mal llegamos. | Quedé sin ganas de volver a subir tan pronto. |
| `banco` | Qué curva tan cerrada nos acabamos de pegar. | Se inclinó bastante el avión, ¿sí vieron? | Me dio vértigo ese giro tan pronunciado. |
| `rebote` | ¡Rebotamos en la pista! Qué susto. | Pegamos doble salto antes de quedarnos quietos. | Pensé que íbamos a volver a subir con ese rebote. |
| `rodaje_rapido` | Este capitán va de afán por la calle de rodaje. | Vamos bastante rápido en tierra, ¿no? | Qué carrera llevamos antes de llegar a la pista. |
| `motor_y_al_aire` | ¿Por qué metió potencia otra vez? Qué susto. | Tocó dar la vuelta, algo había en la pista. | Casi tocamos y volvimos a subir, respiremos hondo. |

### 3.2 Argentina (`AR` 🇦🇷)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Un lujo ese aterrizaje, ni lo sentí. | Bárbaro, capitán, bajamos como en seda. | Qué suave que tocó, aplausos de verdad. |
| `aterrizaje_duro` | ¡Che, qué golpazo nos dimos! | Se sacudió todo el avión con ese toque. | Pareció que caímos de golpe, qué susto. |
| `aterrizaje_firme` | Tocó firme, pero quedamos clavados en pista. | Un toque medio seco, igual estuvo controlado. | Se notó la bajada, pero llegamos tranqui. |
| `turbulencia` | Qué movidito está acá arriba, agarrate. | Che, hay pozos de aire por todos lados. | Se zarandea lindo el avión, mejor cinturón puesto. |
| `despegue` | ¡Vamos todavía, ya estamos en el aire! | Me encanta el empujón del despegue. | Chau pista, linda salida nos mandamos. |
| `servicio` | Qué bien viene un cafecito ahora. | Por fin pasa el carrito, ya tenía sed. | Qué ganas de algo caliente para el viaje. |
| `llegada_bien` | Re lindo vuelo, llegamos impecables. | Diez puntos todo, volvería a volar con ustedes. | Un viaje bárbaro, gracias a la tripulación. |
| `llegada_mal` | Qué vuelo pesado, por fin pisamos tierra. | La pasamos bastante mal hoy, la verdad. | Menos mal que ya terminó, fue un garrón. |
| `banco` | Che, qué inclinación metimos en esa curva. | Se volcó bastante para el costado, ¿viste? | Qué viraje cerrado, me movió todo el estómago. |
| `rebote` | ¡Picamos dos veces en la pista! | Qué rebote nos pegamos, parecía una pelota. | Tocó y volvió a levantar, casi me infarto. |
| `rodaje_rapido` | Che, qué apurado va rodando este piloto. | Vamos a las chapas por la pista de rodaje. | Un poco rápido en tierra, ¿no les parece? |
| `motor_y_al_aire` | ¿Por qué aceleró de nuevo si ya bajábamos? | Nos vamos al aire otra vez, tranqui que es seguro. | Che, abortó el aterrizaje, a dar otra vuelta. |

### 3.3 México (`MX` 🇲🇽)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Qué padre aterrizaje, ni se sintió. | Muy suave el toque, excelente capitán. | Aterrizamos de maravilla, mis respetos. |
| `aterrizaje_duro` | ¡Híjole, qué trancazo al aterrizar! | Ese golpe sí estuvo fuerte, me asusté. | Sentí que se movió hasta el asiento con ese toque. |
| `aterrizaje_firme` | Estuvo algo firme, pero llegamos bien. | Se sintió el bajón, ni modo, ya estamos abajo. | Un toque seco, pero todo bajo control. |
| `turbulencia` | Híjole, se está sacudiendo bastante esto. | Agárrense bien que hay turbulencia fuerte. | Ojalá pase ahorita este tramo movido. |
| `despegue` | ¡Órale, ya vamos para arriba! | Qué padre se ve todo desde la ventanilla. | Despegamos súper bien, buen vuelo a todos. |
| `servicio` | Qué bueno, ahorita un café cae perfecto. | Ya hacía falta que pasaran con las bebidas. | Qué rico, ya tenía bastante sed. |
| `llegada_bien` | Qué buen vuelo, todo estuvo excelente. | Llegamos súper a tiempo, muchas gracias. | Muy buen viaje, da gusto volar así. |
| `llegada_mal` | Qué vuelo tan pesado, ya quería bajarme. | Hoy sí estuvo complicado, menos mal llegamos. | La verdad no la pasé nada bien en este vuelo. |
| `banco` | Órale, sí que inclinó el avión en ese giro. | Qué vuelta tan cerrada dimos ahorita. | Se sintió fuerte esa curva hacia un lado. |
| `rebote` | ¡Híjole, dimos un brinco en la pista! | Rebotamos feo antes de asentarnos. | Tocamos y volvimos a saltar, qué nervios. |
| `rodaje_rapido` | Vamos bastante rápido rodando, ¿trae prisa el capitán? | Híjole, siento que vamos volando ya en el piso. | Qué carrera nos traemos por la pista de rodaje. |
| `motor_y_al_aire` | ¡Órale! Volvimos a subir de golpe. | ¿Por qué aceleró otra vez? Ya casi tocábamos. | Ni modo, toca dar otra vuelta antes de bajar. |

### 3.4 España (`ES` 🇪🇸)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Qué suavidad al aterrizar, una pasada. | Ni me he enterado del toque, estupendo capitán. | Aterrizaje de manual, qué bien hemos bajado. |
| `aterrizaje_duro` | ¡Madre mía, menudo golpe nos hemos dado! | Vaya porrazo contra la pista, qué susto. | Ha entrado durísimo, se ha movido todo. |
| `aterrizaje_firme` | Un poco seco el toque, pero vale, ya estamos. | Ha sido firme, aunque muy controlado. | Se ha notado el contacto, pero sin problema. |
| `turbulencia` | Madre mía, cómo se menea esto ahora. | Vaya baches tenemos por aquí, cinturón abrochado. | Se está moviendo bastante, a ver si calma pronto. |
| `despegue` | ¡Vamos allá, ya estamos en el aire! | Qué pasada el empuje del despegue. | Salida limpia, a disfrutar del vuelo. |
| `servicio` | Qué bien, un café ahora sienta de lujo. | Por fin viene el carro, tenía muchísima sed. | Estupendo, a ver qué nos ofrecen hoy. |
| `llegada_bien` | Un vuelo genial, puntual y muy cómodo. | Todo estupendo, muchas gracias a la tripulación. | Así da gusto viajar, de diez. |
| `llegada_mal` | Qué vuelo tan malo, qué ganas de bajar. | Menudo viaje hemos pasado, por fin en tierra. | Hoy no ha sido el día, ha costado llegar. |
| `banco` | Hombre, vaya inclinación en ese viraje. | Qué curva tan cerrada acabamos de hacer. | Se ha ladeado bastante, me ha impresionado. |
| `rebote` | ¡Vaya bote hemos dado en la pista! | Hemos tocado dos veces, qué susto madre mía. | Ha rebotado antes de frenar, menos mal que agarró. |
| `rodaje_rapido` | Qué rápido va rodando, parece que lleva prisa. | Hombre, vamos lanzados por la calle de rodaje. | Un pelín rápido en tierra, ¿no creéis? |
| `motor_y_al_aire` | ¿Por qué damos motores otra vez? Ya bajábamos. | Madre mía, motor y al aire, a dar otra vuelta. | Abortamos la toma, vale, mejor prevenir. |

### 3.5 Chile (`CL` 🇨🇱)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Qué bacán el aterrizaje, súper suave. | Ni se sintió cuando tocó, excelente capitán. | Bajamos impecable, qué buena maniobra. |
| `aterrizaje_duro` | ¡Chuta, qué golpe más fuerte! | Nos pegamos tremendo porrazo al aterrizar. | Se remeció entero el avión con ese toque. |
| `aterrizaje_firme` | Estuvo firme el toque, pero bien controlado. | Se sintió un poco duro, igual llegamos bien. | Aterrizaje seco, pero sin mayores problemas. |
| `turbulencia` | Chuta, se está moviendo harto esto. | Está bien movido el aire por acá, afirmarse. | Ojalá pase luego esta turbulencia. |
| `despegue` | ¡Súper, ya vamos arriba! | Qué buena vista se ve al despegar. | Despegamos al tiro, excelente salida. |
| `servicio` | Qué buena, un tecito o café viene ideal. | Por fin pasaron con el servicio, tenía sed. | Súper, justo necesitaba tomar algo. |
| `llegada_bien` | Qué vuelo más bueno, todo impecable. | Bacán el viaje, llegamos justo a la hora. | Muy buena atención, gracias a todos. |
| `llegada_mal` | Pucha, qué vuelo más agotador. | Hoy costó harto llegar, menos mal ya bajamos. | Quedé súper mareado, qué alivio estar en tierra. |
| `banco` | Chuta, media curva que nos acabamos de mandar. | Se inclinó harto el avión hacia ese lado. | Qué giro tan pronunciado, me dio cosquillas. |
| `rebote` | ¡Saltamos dos veces en la pista! | Chuta, rebotamos fuerte antes de frenar. | Tocó y volvió a subir un poco, qué susto. |
| `rodaje_rapido` | Vamos súper rápido rodando, parece apurado el piloto. | Chuta, vamos corriendo por la calle de rodaje. | Qué velocidad en tierra, todavía no despegamos. |
| `motor_y_al_aire` | ¿Por qué subimos de nuevo? Ya estábamos llegando. | Pucha, tocó abortar y dar otra vuelta. | Metió potencia al tiro, mejor asegurar el aterrizaje. |

### 3.6 Perú (`PE` 🇵🇪)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Qué chévere el aterrizaje, ni se sintió. | Excelente toque capitán, súper suave. | Llegamos perfecto, qué buena mano. |
| `aterrizaje_duro` | ¡Asu, qué golpe tan fuerte al bajar! | Se sacudió horrible el avión en ese toque. | Ese aterrizaje sí me sacó un buen susto. |
| `aterrizaje_firme` | Se sintió firme, pero bien puesto en pista. | Un poquito fuerte al tocar, pero todo tranquilo. | Bajada seca, igual ya estamos en tierra. |
| `turbulencia` | Asu, se está moviendo bastante el avión. | Hay mucha turbulencia ahorita, mejor abrocharse. | Qué sacudida, ojalá calme rápido. |
| `despegue` | ¡Qué buena, ya despegamos! | Me encanta cuando toma velocidad en la pista. | Buen viaje a todos, salimos súper bien. |
| `servicio` | Qué bueno que ya pasaron, un café cae preciso. | Ya era hora del servicio, tenía bastante sed. | Qué chévere, algo para tomar se agradece. |
| `llegada_bien` | Qué vuelo tan chévere, todo muy puntual. | Excelente servicio, llegamos sin ningún problema. | Muy buen viaje, gracias a la tripulación. |
| `llegada_mal` | Asu, qué vuelo tan pesado nos tocó hoy. | Por fin en tierra, no la pasé nada bien. | Qué alivio bajar, estuvo bien movido todo. |
| `banco` | Asu, sí que se inclinó en esa curva. | Qué viraje tan cerrado hicimos ahorita. | Me dio algo de vértigo esa inclinación. |
| `rebote` | ¡Asu, rebotamos dos veces en la pista! | Saltamos feo al tocar, qué susto pasé. | Pareció que volvíamos a despegar con ese rebote. |
| `rodaje_rapido` | Qué rápido va rodando, ¿estamos contra la hora? | Asu, vamos volando pero todavía en el suelo. | Vamos bien apurados rumbo a la pista. |
| `motor_y_al_aire` | ¿Por qué volvimos a subir tan de golpe? | Asu, nos fuimos al aire otra vez, a esperar. | Abortó la bajada, mejor dar otra vuelta seguros. |

### 3.7 Venezuela (`VE` 🇻🇪)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Qué fino ese aterrizaje, ni se sintió. | Buenísimo capitán, bajamos súper suave. | Qué chévere, tocamos pista como una pluma. |
| `aterrizaje_duro` | ¡Ay chamo, qué golpe tan duro! | Se estremeció todo el avión con ese toque. | Ese aterrizaje estuvo demasiado fuerte. |
| `aterrizaje_firme` | Estuvo firme, pero bien controlado. | Un poco seco el toque, igual llegamos bien. | Se sintió la pisada, pero todo tranquilo. |
| `turbulencia` | Qué sacudida, esto se está moviendo bastante. | Agárrense que hay turbulencia fuerte por aquí. | Ojalá salgamos rápido de estas nubes movidas. |
| `despegue` | ¡Qué fino, ya estamos en el aire! | Me encanta el arranque del despegue. | Salimos buenísimo, feliz vuelo a todos. |
| `servicio` | Qué chévere, un cafecito ahorita cae genial. | Ya hacía falta algo de tomar, gracias. | Qué bien que ya empezaron el servicio. |
| `llegada_bien` | Qué vuelo tan chévere, todo salió perfecto. | Excelente viaje, muy buena atención hoy. | Llegamos buenísimo y a tiempo, gracias. |
| `llegada_mal` | Qué vuelo tan difícil, por fin tocamos tierra. | Hoy sí estuvo pesado el viaje, qué alivio bajar. | No fue el mejor vuelo, menos mal ya llegamos. |
| `banco` | Chamo, qué curva tan inclinada acabamos de hacer. | Se ladeó bastante el avión, ¿vieron eso? | Qué giro tan fuerte, me movió el estómago. |
| `rebote` | ¡Rebotamos dos veces en la pista! | Qué susto con ese salto al aterrizar. | Tocó y volvió a brincar, menos mal frenó bien. |
| `rodaje_rapido` | Vamos bien rápido en tierra, ¿llevamos apuro? | Chamo, siento que vamos a despegar de la calle de rodaje. | Qué velocidad trae el piloto rodando. |
| `motor_y_al_aire` | ¿Por qué subió otra vez si ya estábamos abajo? | Nos vamos al aire de nuevo, calma que es rutina. | Metió potencia de golpe, toca dar otra vuelta. |

### 3.8 Estados Unidos (`US` 🇺🇸 — inglés)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Butter! Barely felt us touch down. | Nice and smooth, great job captain. | Awesome landing, super gentle touchdown. |
| `aterrizaje_duro` | Whoa, that was a rough touchdown! | Ouch, we hit the runway pretty hard. | That landing rattled the whole cabin. |
| `aterrizaje_firme` | Pretty firm touchdown, but solid control. | Felt that one, at least we're down safely. | A bit crisp on the runway, all good though. |
| `turbulencia` | Whoa, getting pretty bumpy up here. | Hold onto your drinks, rough air ahead. | Some serious chop right now, seatbelt stays on. |
| `despegue` | Here we go, liftoff! | Love that climb-out push. | Smooth takeoff, off we go. |
| `servicio` | Awesome, a hot coffee sounds great right now. | Glad the drink cart is finally coming through. | Perfect timing, I was getting thirsty. |
| `llegada_bien` | Great flight all around, thanks crew. | Right on time and super smooth, awesome job. | Really pleasant trip, I'd fly this route again. |
| `llegada_mal` | Rough flight today, glad to be on the ground. | That was a tiring ride, ready to get off. | Not our smoothest trip, finally parked. |
| `banco` | Whoa, that's a pretty steep bank angle. | Sharp turn there, felt that in my stomach. | Easy on the turn, we're leaning way over. |
| `rebote` | We bounced right back off the runway! | Double touchdown, that was a little wild. | Whoa, skipped on landing, glad we settled. |
| `rodaje_rapido` | Are we racing to the runway or what? | Easy there, taxiing pretty fast today. | Pilot's definitely in a hurry on the taxiway. |
| `motor_y_al_aire` | Wait, why are we climbing again? | Go-around! Better safe than sorry I guess. | Full power right above the runway, round two. |

### 3.9 Brasil (`BR` 🇧🇷 — portugués)

| Clave | Variante 1 | Variante 2 | Variante 3 |
|---|---|---|---|
| `aterrizaje_suave` | Que pouso suave, nem senti tocar. | Show de bola, comandante, pouso perfeito. | Aterrissamos direitinho, muito bom mesmo. |
| `aterrizaje_duro` | Nossa, que pancada forte na pista! | Que susto, o avião sacudiu inteiro no pouso. | Esse toque foi bem pesado, viu. |
| `aterrizaje_firme` | Foi um pouso firme, mas bem seguro. | Deu para sentir o toque, beleza, chegamos. | Um pouco seco na pista, tudo sob controle. |
| `turbulencia` | Nossa, está balançando bastante aqui em cima. | Melhor apertar o cinto que tem turbulência. | Que chacoalhada, tomara que passe logo. |
| `despegue` | Beleza, já estamos subindo! | Adoro essa hora da decolagem. | Boa viagem para todo mundo, decolagem linda. |
| `servicio` | Um cafezinho agora vai cair muito bem. | Que ótimo, o carrinho já está passando. | Estava com sede mesmo, valeu. |
| `llegada_bien` | Voo excelente, tudo tranquilo e no horário. | Muito bom o serviço, voltaria a voar aqui. | Viagem show, obrigado à tripulação. |
| `llegada_mal` | Nossa, que voo cansativo, finalmente em terra. | Hoje foi complicado, que alívio descer. | Não foi dos melhores voos, ainda bem que chegou. |
| `banco` | Nossa, que curva inclinada a gente fez. | O avião virou bastante para o lado agora. | Deu um friozinho na barriga nessa curva. |
| `rebote` | Quicamos duas vezes na pista, que susto! | O avião deu um pulinho antes de firmar. | Nossa, pareceu que ia decolar de novo. |
| `rodaje_rapido` | Estamos correndo bastante no táxi, que pressa. | Nossa, o piloto está com pressa na pista. | Bem rapidinho em solo hoje, hein. |
| `motor_y_al_aire` | Ué, por que subimos de novo? | Arremetida! Melhor dar outra volta com segurança. | Acelerou tudo na final, vamos tentar de novo. |

---

## 4. Formato JSON Propuesto para `server/datos/pasajeros.json`

Diseño **100 % retrocompatible**: mantiene intactos `_nota`, `_buenas`, `"es"` y `"en"` como respaldo universal, y añade:
1. `"paises"`: mapa indexado por código ISO (`CO`, `AR`, `MX`, `ES`, `CL`, `PE`, `VE`, `US`, `BR`, y metadatos mínimos para países sin banco de frases propio que caen a `es` / `en`).
2. `"regiones_pais"`: pesos por defecto cuando `_bautizar()` asigna un país ISO desde una región de `nombres.json` y no hay señal específica de aerolínea/ICAO.

### Regla de resolución propuesta (cuando se implemente en código)
1. En `_bautizar()`: cada asiento guarda `pais[asiento] = "CO"` (y opcionalmente se expone `banderas` o un mapa `paises_meta` compacto en `/api/cabina` para no repetir strings por asiento).
2. Al elegir frase para `(asiento, clave)`:
   - Busca `FRASES["paises"][pais_asiento]["frases"][clave]`.
   - Si ese país no tiene esa clave específica, cae a `FRASES[idioma_del_pais][clave]` (o `FRASES["es"][clave]`).
   - En `_aplicar_modismo_suave()`: si la frase ya proviene de `FRASES["paises"][pais]`, **NO anteponer** otro modismo encima (evita doble modismo y elimina el spam de `"Parce, …"`).

### Ejemplo completo del bloque JSON propuesto

```json
{
  "_nota": "Lo que dicen los pasajeros (server/pasajeros.py). Frases propias. _buenas: claves que se muestran en verde.",
  "_buenas": ["aterrizaje_muy_suave", "aterrizaje_suave", "servicio", "despegue", "llegada_bien", "resena_4", "resena_5"],
  "es": { "...": ["(se conserva íntegro como respaldo universal en español)"] },
  "en": { "...": ["(se conserva íntegro como respaldo universal en inglés)"] },
  "regiones_pais": {
    "es_latam": [["CO", 30], ["MX", 20], ["AR", 15], ["CL", 12], ["PE", 11], ["VE", 7], ["EC", 3], ["PA", 2]],
    "es_es": [["ES", 100]],
    "pt_br": [["BR", 90], ["PT", 10]],
    "en": [["US", 65], ["GB", 15], ["CA", 10], ["AU", 6], ["IE", 2], ["NZ", 2]],
    "fr": [["FR", 90], ["BE", 10]],
    "de": [["DE", 75], ["CH", 15], ["AT", 10]],
    "it": [["IT", 100]],
    "eu_other": [["NL", 30], ["PL", 20], ["SE", 20], ["NO", 15], ["FI", 10], ["GR", 5]],
    "mena": [["AE", 30], ["TR", 25], ["QA", 20], ["SA", 15], ["EG", 10]],
    "asia": [["JP", 25], ["CN", 25], ["KR", 18], ["SG", 12], ["TH", 10], ["PH", 10]]
  },
  "paises": {
    "CO": {
      "nombre": "Colombia",
      "bandera": "🇨🇴",
      "idioma": "es",
      "frases": {
        "aterrizaje_suave": [
          "Qué aterrizaje tan suave, muy bien capitán.",
          "Ni se sintió el toque, excelente llegada.",
          "Qué calidad de aterrizaje, llegamos perfecto."
        ],
        "aterrizaje_duro": [
          "Qué golpe tan duro, se me fue el aire.",
          "Uy, ese toque estuvo bien pesado.",
          "Me dolió hasta la espalda con ese aterrizaje."
        ],
        "turbulencia": [
          "Ojo con el tinto, que esto se está moviendo.",
          "Está bien movido este pedazo, mejor me abrocho.",
          "Qué sacudida tan larga, ojalá pase pronto."
        ]
      }
    },
    "AR": {
      "nombre": "Argentina",
      "bandera": "🇦🇷",
      "idioma": "es",
      "frases": {
        "aterrizaje_suave": [
          "Un lujo ese aterrizaje, ni lo sentí.",
          "Bárbaro, capitán, bajamos como en seda.",
          "Qué suave que tocó, aplausos de verdad."
        ],
        "turbulencia": [
          "Qué movidito está acá arriba, agarrate.",
          "Che, hay pozos de aire por todos lados.",
          "Se zarandea lindo el avión, mejor cinturón puesto."
        ]
      }
    },
    "BR": {
      "nombre": "Brasil",
      "bandera": "🇧🇷",
      "idioma": "pt",
      "fallback_idioma": "es",
      "frases": {
        "aterrizaje_suave": [
          "Que pouso suave, nem senti tocar.",
          "Show de bola, comandante, pouso perfeito.",
          "Aterrissamos direitinho, muito bom mesmo."
        ],
        "servicio": [
          "Um cafezinho agora vai cair muito bem.",
          "Que ótimo, o carrinho já está passando.",
          "Estava com sede mesmo, valeu."
        ]
      }
    },
    "US": {
      "nombre": "Estados Unidos",
      "bandera": "🇺🇸",
      "idioma": "en",
      "frases": {
        "aterrizaje_suave": [
          "Butter! Barely felt us touch down.",
          "Nice and smooth, great job captain.",
          "Awesome landing, super gentle touchdown."
        ],
        "motor_y_al_aire": [
          "Wait, why are we climbing again?",
          "Go-around! Better safe than sorry I guess.",
          "Full power right above the runway, round two."
        ]
      }
    }
  }
}
```
