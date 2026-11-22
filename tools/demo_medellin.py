"""
Demo sin MSFS: un vuelo completo Medellín (SKRG) -> Miami (KMIA), con el tiempo
comprimido para que dure ~13 min: parqueado, rodaje, despegue por la pista 01, ascenso a
FL370, crucero, descenso, aproximación a la 27 de Miami, aterrizaje, rodaje y parqueado.
Al terminar vuelve a empezar. Sirve para probar todo lo que depende de la fase del vuelo
(el zoom automático del mapa, los colores del trazo por altitud, el dock).

Las vueltas en círculo sobre Medellín de antes (entre 7.500 y 12.500 ft) siguen
disponibles:  DEMO_VUELO=circulo python tools/demo_medellin.py

Uso:
    python tools/demo_medellin.py     (desde la raiz del proyecto)
    (o doble clic en iniciar-demo.bat)

Después abrí http://localhost:5001 en el navegador.

Reutiliza el Flask app y el `state`/`route` de app.py tal cual — por eso todo lo demás
de la interfaz (combustible, luces, AP, etc.) también se ve poblado con datos de
mentira, coherentes entre sí, en vez de quedar en blanco.
"""
import math
import os
import sys
import threading
import time

# Este archivo vive en tools/, pero importa app.py, que esta en la raiz del proyecto. Al
# ejecutarlo directamente, Python solo pone tools/ en sys.path, asi que hay que agregar la
# raiz a mano o el `import app` de abajo falla.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import jsonify

import app as appmod

# Relanzar el proceso solo cuando cambia un .py. Ponelo en False si alguna vez molesta
# (por ejemplo, si el reinicio te corta una prueba larga a mitad de camino).
USAR_RELOADER = True

# Centro del círculo: el valle de Medellín, cerca del centro de la ciudad.
CENTER_LAT = 6.2442
CENTER_LON = -75.5812
RADIUS_NM = 8.0             # radio del círculo
LAP_SECONDS = 240.0         # tiempo por vuelta completa (4 min) -> rumbo cambia todo el tiempo
ALT_CENTER_FT = 10000.0     # altitud media pedida
ALT_AMPLITUDE_FT = 2500.0   # sube/baja entre 7.500 y 12.500 ft
ALT_PERIOD_SECONDS = 150.0  # tiempo por ciclo completo de subida+bajada
TICK_S = 0.25               # 4 lecturas/seg, igual que el telemetry_loop real
KT_GS = 180.0
NM_PER_DEG_LAT = 60.0
VALLE_FT = 4900.0           # suelo del valle de Medellín (para la altura sobre el terreno)

# Vuelo SKRG -> KMIA (el de siempre) o las vueltas en círculo de antes
VUELO_CIRCULO = os.environ.get("DEMO_VUELO", "").lower() == "circulo"

# ---- Pausa (exclusiva de esta demo, no existe en app.py) ------------------------------
# Congela el "reloj" de la simulación (t) en vez de tocar lat/lon/alt directamente: como
# TODO en fake_telemetry se deriva de t (posición, rumbo, altitud, distancia acumulada,
# hora local), basta con dejar de avanzarlo para que el avión quede clavado en el aire tal
# cual estaba, sin necesidad de ramas especiales en cada cálculo.
demo_paused = False
pause_lock = threading.Lock()
pause_started_at = None     # time.time() de cuando arrancó la pausa actual
paused_total = 0.0          # segundos ya descontados por pausas anteriores

# El botón flotante "Pausar demo" se sacó (2026-11-21): tapaba el rincón del dock de abajo.
# La pausa sigue andando por la API, desde la terminal:
#   curl -X POST http://localhost:5001/api/demo_pause      (otra vez para reanudar)


@appmod.app.route("/api/demo_pause", methods=["POST"])
def demo_pause_toggle():
    global demo_paused, pause_started_at, paused_total
    with pause_lock:
        now = time.time()
        if demo_paused:
            paused_total += now - pause_started_at
            pause_started_at = None
            demo_paused = False
        else:
            pause_started_at = now
            demo_paused = True
        return jsonify({"paused": demo_paused})


# ---- Vueltas en círculo (DEMO_VUELO=circulo) ------------------------------------------
def _circle_point(t):
    """Posición sobre el círculo (lat, lon) y rumbo de avance, en el instante t (seg)."""
    ang = (t / LAP_SECONDS) * 2 * math.pi
    dlat = (RADIUS_NM / NM_PER_DEG_LAT) * math.cos(ang)
    dlon = (RADIUS_NM / (NM_PER_DEG_LAT * math.cos(math.radians(CENTER_LAT)))) * math.sin(ang)
    lat = CENTER_LAT + dlat
    lon = CENTER_LON + dlon
    dang = 2 * math.pi / LAP_SECONDS
    dlat_dt = -(RADIUS_NM / NM_PER_DEG_LAT) * math.sin(ang) * dang
    dlon_dt = (RADIUS_NM / (NM_PER_DEG_LAT * math.cos(math.radians(CENTER_LAT)))) * math.cos(ang) * dang
    hdg = math.degrees(math.atan2(dlon_dt * math.cos(math.radians(CENTER_LAT)), dlat_dt)) % 360
    return lat, lon, hdg


def _altitude(t):
    ang = (t / ALT_PERIOD_SECONDS) * 2 * math.pi
    return ALT_CENTER_FT + ALT_AMPLITUDE_FT * math.sin(ang)


# ---- Vuelo SKRG -> KMIA -------------------------------------------------------------
# El camino es una línea quebrada (lat, lon). Las puntas de pista son las de OurAirports
# (data/runways.csv): SKRG 01 y KMIA 27.
SKRG_ELEV_FT = 6967.0
KMIA_ELEV_FT = 8.0
CAMINO = [
    (6.1600, -75.4195),           # puesto de estacionamiento (al este de la pista)
    (6.1500, -75.4195),           # rodaje hacia el sur
    (6.14927, -75.423019),        # cabecera 01 de Rionegro
    (6.180367, -75.423225),       # fin de la pista (cabecera 19)
    (6.4000, -75.4300),           # salida hacia el norte
    (25.6200, -79.9300),          # sobre el mar, al sureste de Miami
    (25.8002, -79.9980),          # se mete en la final de la 27, a 15 NM
    (25.787701, -80.275398),      # cabecera 27 de Miami
    (25.7867, -80.2939),          # fin de la carrera de aterrizaje
    (25.7920, -80.2939),          # sale de la pista hacia el norte
    (25.7935, -80.2860),          # puesto de estacionamiento
]


def _acumulado():
    """Distancia acumulada (NM) en cada punto del camino."""
    acum = [0.0]
    for a, b in zip(CAMINO, CAMINO[1:]):
        acum.append(acum[-1] + appmod._haversine_nm(a[0], a[1], b[0], b[1]))
    return acum


ACUM = _acumulado()
D_CABECERA_01 = ACUM[2]
D_CABECERA_27 = ACUM[7]
D_FIN_CARRERA = ACUM[8]
D_TOTAL = ACUM[-1]


def _punto(d):
    """Posición sobre el camino a `d` NM del inicio (interpolando lat/lon en el tramo)."""
    d = max(0.0, min(D_TOTAL, d))
    for i in range(len(CAMINO) - 1):
        if d <= ACUM[i + 1] or i == len(CAMINO) - 2:
            k = (d - ACUM[i]) / max(1e-9, ACUM[i + 1] - ACUM[i])
            a, b = CAMINO[i], CAMINO[i + 1]
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
    return CAMINO[-1]


def _rumbo(d, delta):
    """Rumbo mirando un poco atrás y un poco adelante: así los giros salen redondeados en
    vez de un salto de golpe en cada quiebre del camino."""
    la1, lo1 = _punto(d - delta)
    la2, lo2 = _punto(d + delta)
    dlon = (lo2 - lo1) * math.cos(math.radians((la1 + la2) / 2))
    if abs(dlon) < 1e-12 and abs(la2 - la1) < 1e-12:
        return None
    return math.degrees(math.atan2(dlon, la2 - la1)) % 360


# Fases: (nombre, segundos reales, distancia al TERMINAR la fase, altitud al terminar,
# velocidad al empezar, velocidad al terminar, en tierra, vs que se muestra).
# Lo largo (ascenso, crucero, descenso) va muy comprimido; lo de tierra casi en tiempo
# real. La vs que se muestra es la de un vuelo de verdad, no la de la demo (que con el
# tiempo comprimido daría 15.000 ft/min).
FASES = [
    ("parqueado",    15, 0.0,                 SKRG_ELEV_FT, 0,   0,   True,  0),
    ("rodaje",       60, D_CABECERA_01,       SKRG_ELEV_FT, 15,  15,  True,  0),
    ("despegue",     30, D_CABECERA_01 + 1.0, SKRG_ELEV_FT, 0,   155, True,  0),
    ("ascenso ini",  60, D_CABECERA_01 + 5.0, 9500,         155, 220, False, 2200),
    ("ascenso",     120, D_CABECERA_01 + 150, 37000,        220, 460, False, 2000),
    ("crucero",     180, D_CABECERA_27 - 145, 37000,        460, 460, False, 0),
    ("descenso",    120, D_CABECERA_27 - 15,  4000,         460, 220, False, -2200),
    ("aproximacion", 90, D_CABECERA_27,       KMIA_ELEV_FT, 220, 140, False, -750),
    ("aterrizaje",   25, D_FIN_CARRERA,       KMIA_ELEV_FT, 140, 20,  True,  0),
    ("rodaje",       45, D_TOTAL,             KMIA_ELEV_FT, 15,  15,  True,  0),
    ("parqueado",    30, D_TOTAL,             KMIA_ELEV_FT, 0,   0,   True,  0),
]
DURACION_VUELO = sum(f[1] for f in FASES)

# Reloj del sim de la demo: sale de Rionegro a las 17:50 hora local (22:50Z), recién
# puesto el sol, y el reloj corre 30 veces más rápido: las luces de las ciudades empiezan a
# los ~20 s y están a pleno en el despegue (con 17:15 y 15× había que esperar minutos).
# Otra hora de salida: DEMO_HORA=06:00 python tools/demo_medellin.py (hora de Medellín)
RELOJ_X = 30.0


def _hora_salida_zulu():
    hh, _, mm = os.environ.get("DEMO_HORA", "17:50").partition(":")
    try:
        return ((int(hh) + 5) * 3600 + int(mm or 0) * 60) % 86400     # Medellín es UTC-5
    except ValueError:
        return 22 * 3600 + 50 * 60


def _terreno(d):
    """Elevación del suelo, inventada: Rionegro los primeros 25 NM, después baja al mar
    (para la altura sobre el terreno, que es lo que usa el zoom automático)."""
    if d < 25:
        return SKRG_ELEV_FT
    if d < 60:
        return SKRG_ELEV_FT * (60 - d) / 35
    return KMIA_ELEV_FT if d > D_TOTAL - 30 else 0.0


def _vuelo(t):
    """Fase, distancia recorrida, altitud, velocidad... a los `t` segundos del vuelo."""
    t = t % DURACION_VUELO
    d0, alt0 = 0.0, SKRG_ELEV_FT
    for nombre, dur, d1, alt1, v0, v1, tierra, vs in FASES:
        if t <= dur:
            u = t / dur
            # Velocidad que cambia pareja de v0 a v1: la distancia avanza con u y u².
            # Con v0 = v1 = 0 (parqueado) no hay de dónde sacar la forma: va lineal.
            if v0 + v1 > 0:
                k = (v0 * u + (v1 - v0) * u * u / 2) / ((v0 + v1) / 2)
            else:
                k = u
            # La altitud sigue una curva suave (sin quiebre al empezar y al terminar)
            alt = alt0 + (alt1 - alt0) * (0.5 - 0.5 * math.cos(math.pi * u))
            return {"fase": nombre, "d": d0 + (d1 - d0) * k, "alt": alt,
                    "gs": v0 + (v1 - v0) * u, "tierra": tierra,
                    "vs": vs if 0.1 < u < 0.9 else vs * 0.5}
        t -= dur
        d0, alt0 = d1, alt1
    return {"fase": "parqueado", "d": D_TOTAL, "alt": KMIA_ELEV_FT, "gs": 0, "tierra": True, "vs": 0}


def fake_telemetry():
    t0 = time.time()
    prev_alt = None
    prev_t = None
    prev_hdg = None
    t_vuelo_prev = 0.0
    with appmod.lock:
        appmod.state["flight_start"] = t0
        appmod.state["elapsed_min"] = 0
        appmod.route.clear()
        appmod.state["distance_nm"] = 0.0
        appmod.state["max_alt"] = 0
        # Para ver la hora de despegue en el panel: "despegó" hace 3 min (hora real) y en
        # la hora local del sim de ese momento.
        appmod.state["despegue"] = {"real": t0 - 180, "sim_local": (t0 - 180 - 5 * 3600) % 86400}

    while True:
        now = time.time()
        with pause_lock:
            paused = demo_paused
            # Reloj de la sim: en pausa queda clavado en el instante en que empezó (no en
            # "now"), así el avión no salta para adelante quieto en el aire mientras espera.
            clock_now = pause_started_at if paused else now
            t = clock_now - t0 - paused_total

        v = None
        if VUELO_CIRCULO:
            lat, lon, hdg = _circle_point(t)
            alt = _altitude(t)
            vs = 0.0
            if not paused and prev_alt is not None and prev_t is not None:
                dt = max(0.01, now - prev_t)
                vs = (alt - prev_alt) / dt * 60.0   # ft/min
            gs, en_tierra, agl, fase = KT_GS, False, alt - VALLE_FT, "circulo"
        else:
            v = _vuelo(t)
            fase = v["fase"]
            lat, lon = _punto(v["d"])
            r = _rumbo(v["d"], 0.03 if v["tierra"] else 1.5)
            hdg = r if r is not None else (prev_hdg if prev_hdg is not None else 0.0)
            alt, gs, vs, en_tierra = v["alt"], v["gs"], v["vs"], v["tierra"]
            agl = 0.0 if en_tierra else max(0.0, alt - _terreno(v["d"]))
            # Vuelta nueva: rastro y contadores de cero, como un vuelo nuevo
            t_vuelo = t % DURACION_VUELO
            if t_vuelo < t_vuelo_prev:
                with appmod.lock:
                    appmod.route.clear()
                    appmod.state["distance_nm"] = 0.0
                    appmod.state["max_alt"] = 0
            t_vuelo_prev = t_vuelo
        prev_alt, prev_t, prev_hdg = alt, now, hdg

        with appmod.lock:
            s = appmod.state
            s["connected"] = True
            s["lat"] = lat
            s["lon"] = lon
            s["alt"] = alt
            s["agl"] = agl
            s["demo_fase"] = fase
            s["heading"] = hdg
            s["gs"] = 0.0 if paused else gs
            s["ias"] = 0.0 if paused else max(0.0, gs - 10)
            s["vs"] = 0.0 if paused else vs
            s["pausado"] = paused
            s["on_ground"] = en_tierra
            s["gear_pct"] = 1.0 if (en_tierra or agl < 1500) else 0.0
            s["flaps_pct"] = 0.0
            s["flaps_index"] = 0
            s["spoilers_pct"] = 0.0
            s["parking_brake"] = en_tierra and gs < 1
            s["eng_type"] = 1
            s["eng_count"] = 2
            s["aircraft"] = "Demo A320"
            # Para probar otros perfiles (T/C, T/D, tabla de descenso) sin MSFS:
            # DEMO_ICAO=B744 python tools/demo_medellin.py
            s["ac_icao"] = os.environ.get("DEMO_ICAO", "A320")
            s["ac_mtow_lb"] = 172000
            s["mach"] = round(gs / 660.0, 2)
            s["sim_rate"] = 1.0
            if VUELO_CIRCULO:
                s["zulu_time"] = (t0 + t) % 86400
            else:
                s["zulu_time"] = (_hora_salida_zulu() + (t % DURACION_VUELO) * RELOJ_X) % 86400
            s["zulu_dia"] = time.gmtime(t0).tm_yday
            s["local_time"] = (s["zulu_time"] - 5 * 3600) % 86400   # Medellín es UTC-5
            s["reloj_sim"] = s["local_time"]
            s["magvar"] = -6.0
            # Tramo del plan de vuelo de MSFS: directo a la cabecera 27 de Miami
            s["fplan"] = None if v is None else {
                "index": 1, "count": 2, "next": list(CAMINO[7]), "prev": list(CAMINO[2]),
                "dist_nm": max(0.0, D_CABECERA_27 - v["d"])}
            s["lights"] = {"landing": agl < 10000 and gs > 30, "beacon": True,
                           "strobe": (not en_tierra) or gs > 30, "nav": True,
                           "taxi": en_tierra and 5 < gs < 40}
            s["ap"] = {"master": (not en_tierra) and agl > 1000, "hdg_lock": True, "alt_lock": True,
                       "spd_lock": True, "hdg": hdg, "alt": alt, "spd": gs}
            s["fuel_gal"] = 500.0
            s["fuel_capacity"] = 1000.0
            s["fuel_flow_gph"] = 150.0 if gs > 0 else 0.0
            s["endurance_min"] = (500.0 / 150.0) * 60.0
            s["max_alt"] = max(s["max_alt"], alt)
            s["elapsed_min"] = t / 60.0
            s["weather"] = None

            # En pausa lat/lon no cambian (t está clavado): no sumamos distancia ni
            # apilamos puntos de ruta duplicados en el buffer.
            if not paused:
                if appmod.route:
                    last = appmod.route[-1]
                    s["distance_nm"] += appmod._haversine_nm(last[0], last[1], lat, lon)
                appmod.route.append([lat, lon, alt])
                if len(appmod.route) > appmod.MAX_ROUTE_POINTS:
                    del appmod.route[: len(appmod.route) - appmod.MAX_ROUTE_POINTS]

        time.sleep(TICK_S)


if __name__ == "__main__":
    # Esta demo existe para iterar sobre la interfaz, asi que se recarga sola:
    #
    #   .js / .css  -> se sirven como estaticos: F5 y listo, nunca hizo falta reiniciar.
    #   .html       -> TEMPLATES_AUTO_RELOAD hace que Jinja2 relea la plantilla del disco.
    #                  Sin esto (el default con debug=False) la plantilla queda cacheada en
    #                  memoria y editar index.html no se ve NUNCA hasta reiniciar el proceso
    #                  entero. Fue el origen de varias sesiones perdidas creyendo que un
    #                  arreglo "no funcionaba" cuando en realidad no se estaba sirviendo.
    #   .py         -> use_reloader relanza el proceso solo al detectar el cambio.
    appmod.app.config["TEMPLATES_AUTO_RELOAD"] = True
    appmod.app.jinja_env.auto_reload = True

    # Con el reloader activo, Werkzeug ejecuta ESTE archivo dos veces: un proceso padre que
    # solo vigila los archivos, y un hijo que corre el servidor de verdad. Sin esta guarda
    # los hilos arrancarian en los dos, y tendriamos dos simulaciones pisandose el mismo
    # `state` (el avion daria saltos). WERKZEUG_RUN_MAIN solo esta puesto en el hijo.
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not USAR_RELOADER:
        threading.Thread(target=fake_telemetry, daemon=True).start()
        threading.Thread(target=appmod.load_navdata, daemon=True).start()
        if VUELO_CIRCULO:
            print("Demo: avion dando vueltas sobre Medellin, entre 7.500 y 12.500 ft.")
        else:
            print("Demo: vuelo Medellin (SKRG) -> Miami (KMIA), %.0f NM en %.0f min, y vuelve a empezar."
                  % (D_TOTAL, DURACION_VUELO / 60))
        print("Abri http://localhost:5001")

    appmod.app.run(host="0.0.0.0", debug=False, port=5001, use_reloader=USAR_RELOADER)
