"""Persistencia del vuelo: el vuelo en curso y el historial, en data/*.json.

Extraido de app.py sin cambiarle una linea: mismas funciones, mismo comportamiento.
"""
import json
import math
import os
import time

from .core import CURRENT_FILE, HISTORY_FILE, DATA_DIR, state, route, lock
from .geo import _haversine_nm
from .navdata import nearest_airport

# Trazas de los vuelos del historial, un archivo por vuelo (data/vuelos/<id>.json). Van
# aparte de flights_history.json a propósito: la lista del historial sigue liviana (unos
# 350 bytes por vuelo) aunque haya miles, y una traza se lee solo al pedir verla.
TRAZAS_DIR = os.path.join(DATA_DIR, "vuelos")
TRAZA_MAX_PUNTOS = 600       # sobra para dibujarla: un vuelo de 6.000 puntos queda en ~15 KB


# ---------------------------------------------------------------------------
# Persistencia del vuelo
# ---------------------------------------------------------------------------
def load_current_flight():
    if not os.path.exists(CURRENT_FILE):
        return
    try:
        with open(CURRENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        with lock:
            route.extend(data.get("route", []))
            state["distance_nm"] = data.get("distance_nm", 0.0)
            state["max_alt"] = data.get("max_alt", 0)
            state["flight_start"] = data.get("flight_start")
            state["elapsed_min"] = data.get("elapsed_min", 0)
            # Para no perder la hora de despegue si la app se reinicia en pleno vuelo
            state["despegue"] = data.get("despegue")
    except Exception:
        pass


def save_current_flight():
    try:
        with lock:
            payload = {
                "route": route,
                "distance_nm": state["distance_nm"],
                "max_alt": state["max_alt"],
                "flight_start": state["flight_start"],
                "elapsed_min": state["elapsed_min"],
                "despegue": state.get("despegue"),
            }
        with open(CURRENT_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except Exception:
        pass


def read_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            h = json.load(f)
        return h if isinstance(h, list) else []
    except Exception:
        return []


def write_history(h):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(h, f, indent=2)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Trazas del historial
# ---------------------------------------------------------------------------
def _rdp(pts, eps):
    """Índices que quedan al simplificar con Douglas-Peucker (en grados, con la longitud
    achicada por cos(lat) para que un grado valga lo mismo en las dos direcciones).
    Iterativo: con miles de puntos la versión recursiva se pasa del límite de Python."""
    n = len(pts)
    if n < 3:
        return list(range(n))
    k = math.cos(math.radians(sum(p[0] for p in pts) / n))
    xy = [(p[1] * k, p[0]) for p in pts]
    quedan = [False] * n
    quedan[0] = quedan[-1] = True
    pila = [(0, n - 1)]
    while pila:
        a, b = pila.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay
        largo = math.hypot(dx, dy)
        peor, i_peor = -1.0, -1
        for i in range(a + 1, b):
            px, py = xy[i]
            if largo == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                d = abs(dy * (px - ax) - dx * (py - ay)) / largo
            if d > peor:
                peor, i_peor = d, i
        if peor > eps:
            quedan[i_peor] = True
            pila.append((a, i_peor))
            pila.append((i_peor, b))
    return [i for i in range(n) if quedan[i]]


def _simplificar_traza(snapshot):
    """Del rastro completo ([lat, lon, alt] cada ~0,25 s) a tramos cortos para el historial.
    - Se corta en los saltos de más de 5 NM entre dos lecturas (teletransportes, mismo
      criterio que la distancia): unidos, cruzarían el mapa con una recta que no se voló.
    - Douglas-Peucker solo mira la forma en planta: en un ascenso derecho dejaría dos
      puntos y el trazo saldría de un solo color. Por eso se conserva además un punto cada
      1.000 ft de cambio de altura (los colores del trazo van por bandas de 1.500 ft).
    - Si con la tolerancia inicial (~10 m, para que el rodaje no salga a los saltos) quedan demasiados puntos, se duplica hasta
      entrar en TRAZA_MAX_PUNTOS."""
    tramos, actual = [], []
    for p in snapshot:
        if len(p) < 2 or p[0] is None or p[1] is None:
            continue
        if actual and _haversine_nm(actual[-1][0], actual[-1][1], p[0], p[1]) > 5.0:
            tramos.append(actual)
            actual = []
        actual.append(p)
    if actual:
        tramos.append(actual)
    tramos = [t for t in tramos if len(t) >= 2]
    if not tramos:
        return []

    def por_altura(t):
        idx, ref = set(), None
        for i, p in enumerate(t):
            alt = p[2] if len(p) > 2 and p[2] is not None else 0
            if ref is None or abs(alt - ref) >= 1000:
                idx.add(i)
                ref = alt
        return idx

    alturas = [por_altura(t) for t in tramos]
    eps = 0.0001
    while True:
        elegidos = [sorted(set(_rdp(t, eps)) | alt) for t, alt in zip(tramos, alturas)]
        if sum(len(e) for e in elegidos) <= TRAZA_MAX_PUNTOS or eps > 1:
            break
        eps *= 2
    return [[[round(t[i][0], 5), round(t[i][1], 5),
              int(round(t[i][2])) if len(t[i]) > 2 and t[i][2] is not None else 0] for i in e]
            for t, e in zip(tramos, elegidos)]


def _archivo_traza(fid):
    return os.path.join(TRAZAS_DIR, "%d.json" % int(fid))


def guardar_traza(fid, snapshot):
    """Escribe la traza simplificada del vuelo. Devuelve True si quedó guardada."""
    try:
        tramos = _simplificar_traza(snapshot)
        if not tramos:
            return False
        os.makedirs(TRAZAS_DIR, exist_ok=True)
        with open(_archivo_traza(fid), "w", encoding="utf-8") as f:
            json.dump({"id": fid, "tramos": tramos}, f, separators=(",", ":"))
        return True
    except Exception:
        return False


def leer_traza(fid):
    try:
        with open(_archivo_traza(fid), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def borrar_traza(fid):
    try:
        os.remove(_archivo_traza(fid))
    except Exception:
        pass


def _gastado(inicial, final):
    """Galones usados. None si falta un dato o si cargaste combustible en el medio."""
    if inicial is None or final is None or final > inicial:
        return None
    return round(inicial - final, 1)


def archive_flight_to_history():
    with lock:
        if not route:
            return False
        start, end = state["flight_start"], time.time()
        snapshot = list(route)
        first, last = route[0], route[-1]
        pts = len(route)

    # La distancia la recalculamos desde el rastro en vez de confiar en el acumulador:
    # ese arrastra saltos de teletransporte y valores heredados de sesiones anteriores.
    # Ignoramos tramos de más de 5 NM entre dos lecturas: a 0,25 s ni con el simulador
    # a 8x se recorre tanto, así que solo pueden ser saltos.
    dist = 0.0
    for i in range(len(snapshot) - 1):
        d = _haversine_nm(snapshot[i][0], snapshot[i][1], snapshot[i + 1][0], snapshot[i + 1][1])
        if d <= 5.0:
            dist += d

    if pts < 5 or dist < 1.0:
        if os.path.exists(CURRENT_FILE):
            try:
                os.remove(CURRENT_FILE)
            except Exception:
                pass
        return False

    org = nearest_airport(first[0], first[1])
    dst = nearest_airport(last[0], last[1])
    entry = {
        "id": int(end * 1000),
        "start_time": start,
        "end_time": end,
        "distance_nm": round(dist, 1),
        "max_alt_ft": state["max_alt"],
        "points": pts,
        "from_icao": org["icao"] if org else None,
        "from_name": org["name"] if org else None,
        "to_icao": dst["icao"] if dst else None,
        "to_name": dst["name"] if dst else None,
        # Para el resumen de fin de vuelo y el historial
        "flight_min": round(state.get("elapsed_min") or 0, 1),   # con el reloj del sim
        "landing_fpm": (state.get("aterrizaje") or {}).get("fpm"),
        "fuel_used_gal": _gastado(state.get("fuel_despegue"), state.get("fuel_gal")),
        # Hora real de despegue: con end_time da cuánto duró el vuelo en la vida real
        "takeoff_real": (state.get("despegue") or {}).get("real"),
        "takeoff_sim_local": (state.get("despegue") or {}).get("sim_local"),
    }
    # La traza va antes que la entrada: si falla (disco lleno...), el vuelo se guarda igual,
    # solo que sin el botón para verlo en el mapa.
    if guardar_traza(entry["id"], snapshot):
        entry["traza"] = True
    history = read_history()
    history.append(entry)
    write_history(history)
    if os.path.exists(CURRENT_FILE):
        try:
            os.remove(CURRENT_FILE)
        except Exception:
            pass
    return True
