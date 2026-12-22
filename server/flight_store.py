"""Persistencia del vuelo: el vuelo en curso y el historial, en data/*.json.

Extraido de app.py sin cambiarle una linea: mismas funciones, mismo comportamiento.
"""
import json
import math
import os
import threading
import time

from . import archivos
from .core import CURRENT_FILE, HISTORY_FILE, DATA_DIR, state, route, lock
from .geo import _haversine_nm
from .navdata import nearest_airport, NAV
from .despacho import registrar_vuelo

# Trazas de los vuelos del historial, un archivo por vuelo (data/vuelos/<id>.json). Van
# aparte de flights_history.json a propósito: la lista del historial sigue liviana (unos
# 350 bytes por vuelo) aunque haya miles, y una traza se lee solo al pedir verla.
TRAZAS_DIR = os.path.join(DATA_DIR, "vuelos")
TRAZA_MAX_PUNTOS = 600       # sobra para dibujarla: un vuelo de 6.000 puntos queda en ~15 KB

# Leer, cambiar y escribir el historial va de punta a punta con este candado: archivar (hilo
# de telemetría) y borrar desde la página (hilo de Flask) podían leer los dos la misma lista
# y el segundo en escribir se comía el cambio del primero.
lock_historial = threading.RLock()


# ---------------------------------------------------------------------------
# Persistencia del vuelo
# ---------------------------------------------------------------------------
reanudado = {}        # lo que hay que devolverle al vuelo que ya iba en el aire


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
            # Con cuánto combustible despegó, si el reinicio fue hace poco (app._revisar_fin_de_vuelo)
            if time.time() - (data.get("guardado_t") or 0) < 900:
                reanudado["fuel_despegue"] = data.get("fuel_despegue")
                reanudado["guardado_t"] = data["guardado_t"]
    except Exception:
        pass


def save_current_flight():
    try:
        with lock:
            # Copia: json.dump va fuera del candado, y el hilo de cerrar con MSFS guarda
            # mientras la telemetría sigue agregando puntos a la misma lista.
            payload = {
                "route": list(route),
                "distance_nm": state["distance_nm"],
                "max_alt": state["max_alt"],
                "flight_start": state["flight_start"],
                "elapsed_min": state["elapsed_min"],
                "despegue": state.get("despegue"),
                "fuel_despegue": state.get("fuel_despegue"),
                "guardado_t": time.time(),
            }
        # A un temporal y después reemplazo: un corte a mitad dejaba el archivo a medias
        archivos.escribir_json(CURRENT_FILE, payload)
    except Exception:
        pass


def read_history(estricto=False):
    """La lista del historial. Para mostrar (estricto=False) cualquier problema es "vacío".
    Para escribir encima (estricto=True) no: un error pasajero al leer (en Windows pasa si
    otro hilo está reemplazando el archivo) sale como OSError, y quien iba a escribir no
    escribe. Antes se tomaba como "no hay vuelos" y al archivar quedaba solo el nuevo."""
    try:
        h = archivos.leer_json(HISTORY_FILE)
    except FileNotFoundError:
        return []
    except ValueError:
        h = None
    except OSError:
        if estricto:
            raise
        return []
    if isinstance(h, list):
        return h
    if estricto:
        # Dañado: se aparta (no se pisa) para poder rescatarlo a mano
        try:
            os.replace(HISTORY_FILE, "%s.danado-%d" % (HISTORY_FILE, time.time()))
        except OSError:
            raise
    return []


def write_history(h):
    try:
        archivos.escribir_json(HISTORY_FILE, h, indent=2)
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


# ---------------------------------------------------------------------------
# Duplicados y mapa de todos los vuelos
# ---------------------------------------------------------------------------
def _mismo_vuelo(a, b):
    """Dos entradas del historial que son el mismo vuelo guardado dos veces: salieron con
    menos de 60 s de diferencia. (Dos vuelos de verdad no pueden salir tan juntos: el vuelo
    se cierra recién tras aterrizar y quedar quieto ~45 s.)"""
    sa, sb = a.get("start_time"), b.get("start_time")
    return sa is not None and sb is not None and abs(sa - sb) < 60


def marcar_duplicados(h):
    """Marca con "duplicado": True las copias de un mismo vuelo que quedaron de antes del
    arreglo de archive_flight_to_history. Queda la de llegada más tardía (la más completa).
    No borra nada: el historial las oculta y las estadísticas no las cuentan."""
    orden = sorted(range(len(h)), key=lambda i: h[i].get("start_time") or 0)
    grupo = []

    def cerrar():
        if len(grupo) > 1:
            mejor = max(grupo, key=lambda i: h[i].get("end_time") or 0)
            for i in grupo:
                if i != mejor:
                    h[i]["duplicado"] = True

    for i in orden:
        if grupo and not _mismo_vuelo(h[grupo[-1]], h[i]):
            cerrar()
            grupo = []
        grupo.append(i)
    cerrar()
    return h


_coords_icao = {}


def _coords_aeropuerto(icao):
    """(lat, lon) de un aeropuerto por ICAO, con un índice armado una vez de la navdata."""
    if not icao or not NAV.get("ready"):
        return None
    if not _coords_icao:
        for a in NAV["airports"]:
            _coords_icao[a["icao"].upper()] = (a["lat"], a["lon"])
        for a in NAV["airports"]:             # vuelos guardados con el código viejo (Lima era SPIM)
            if a.get("viejo"):
                _coords_icao.setdefault(a["viejo"].upper(), (a["lat"], a["lon"]))
    return _coords_icao.get(icao.upper())


_mapa_cache = {}      # id -> (mtime del archivo, tramos achicados)
MAPA_PUNTOS_POR_VUELO = 80


def _traza_para_mapa(fid):
    """Traza todavía más simplificada para el mapa de todos los vuelos: a esa escala
    80 puntos por vuelo sobran y con mil vuelos la respuesta sigue en ~2 MB."""
    ruta = _archivo_traza(fid)
    try:
        mtime = os.path.getmtime(ruta)
    except OSError:
        return None
    ya = _mapa_cache.get(fid)
    if ya and ya[0] == mtime:
        return ya[1]
    t = leer_traza(fid)
    if not t or not t.get("tramos"):
        return None
    tramos = t["tramos"]
    eps = 0.002
    while True:
        chicos = [[t_[i][:2] for i in _rdp(t_, eps)] for t_ in tramos]
        if sum(len(c) for c in chicos) <= MAPA_PUNTOS_POR_VUELO or eps > 2:
            break
        eps *= 2
    _mapa_cache[fid] = (mtime, chicos)
    return chicos


def vuelos_para_mapa():
    """Todos los vuelos del historial para dibujarlos juntos. Los que tienen traza van con
    su recorrido; los viejos (sin traza) como línea recta de salida a llegada, marcados
    "aprox" para dibujarlos punteados. Los que no tienen aeropuertos conocidos, o salen y
    llegan al mismo sin traza, no tienen nada que dibujar y se saltean."""
    h = marcar_duplicados(read_history())
    vuelos, aptos = [], {}
    for i, e in enumerate(h):
        if e.get("duplicado"):
            continue
        fid = e.get("id", i + 1)
        tramos = _traza_para_mapa(fid) if e.get("traza") else None
        aprox = False
        if not tramos:
            a, b = _coords_aeropuerto(e.get("from_icao")), _coords_aeropuerto(e.get("to_icao"))
            if not a or not b or a == b:
                tramos = None
            else:
                tramos, aprox = [[list(a), list(b)]], True
        for icao in (e.get("from_icao"), e.get("to_icao")):
            c = _coords_aeropuerto(icao)
            if c:
                ap = aptos.setdefault(icao, {"icao": icao, "lat": c[0], "lon": c[1], "n": 0})
                ap["n"] += 1
        if tramos:
            vuelos.append({"id": fid, "de": e.get("from_icao"), "a": e.get("to_icao"),
                           "aprox": aprox, "tramos": tramos})
    return {"vuelos": vuelos, "aeropuertos": list(aptos.values())}


def _gastado(inicial, final):
    """Galones usados. None si falta un dato o si cargaste combustible en el medio."""
    if inicial is None or final is None or final > inicial:
        return None
    return round(inicial - final, 1)


def archive_flight_to_history():
    from server import aviones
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
        # Para las estadísticas del historial ("avión más usado"). Antes no se guardaba.
        "avion": state.get("aircraft"),
        "matricula": aviones.matricula(state.get("aircraft"), state.get("atc_id")),
    }
    # La traza va antes que la entrada: si falla (disco lleno...), el vuelo se guarda igual,
    # solo que sin el botón para verlo en el mapa.
    if guardar_traza(entry["id"], snapshot):
        entry["traza"] = True
    with lock_historial:
        try:
            history = read_history(estricto=True)
        except OSError:
            # No se pudo leer ahora: mejor no archivar (se reintenta) que pisar los vuelos
            if entry.get("traza"):
                borrar_traza(entry["id"])
            raise
        # Si el último vuelo guardado salió a la misma hora, es el mismo vuelo archivado otra vez
        # (pasó: tres entradas con la misma salida y 3,4 / 5,1 / 6,8 NM, y dos SKEJ -> SKMD
        # guardados con medio segundo de diferencia). Se reemplaza en vez de sumar otro.
        viejo = None
        if history and _mismo_vuelo(history[-1], entry):
            viejo = history.pop()
            if viejo.get("id") is not None:
                borrar_traza(viejo["id"])
        # Despacho de aerolínea: si este vuelo era el tramo asignado, queda hecho y se guarda
        # con qué vuelo era y si llegó a tiempo. Una copia repetida no vuelve a avanzar el
        # viaje (su origen ya no es el del tramo que sigue): hereda lo que tenía la anterior.
        # De qué piloto es (Etapa F): la hoja de servicio y la carrera cuentan por perfil. Bajo
        # el lock de perfiles para que nadie cambie de piloto (y de despacho.json) en el medio.
        from server import cabina, perfiles
        # Con qué avión se voló (no va al historial): un Pilatus que sale del origen del tramo
        # no es el tramo de Avianca (despacho.avion_ajeno)
        with lock:
            avion = {k: state.get(k) for k in ("ac_icao", "ac_mtow_lb", "atc_airline")}
        # Con qué copiloto se voló, para contar los vuelos juntos. Se mira antes de cerrar el tramo:
        # en la escala puede haber relevo y ya sería otro. Nunca frena el archivado.
        con_quien = None
        with perfiles.lock_perfiles:
            try:
                from server import copiloto, despacho
                pid = perfiles.activo(perfiles.cargar())["id"]
                dia = time.strftime("%Y-%m-%d", time.localtime(start or end))
                con_quien = {"nombre": copiloto.de_hoy(pid, dia, [], despacho.cargar())["nombre"], "perfil": pid}
            except Exception as e:   # noqa: BLE001
                print("[Copiloto] no se guardó en el vuelo: %s" % e, flush=True)
            info = registrar_vuelo(dict(entry, perfil_vuelo=cabina._pasajeros.perfil_vuelo, **avion))
            if info:
                info["perfil"] = perfiles.activo(perfiles.cargar())["id"]
        if info:
            entry["despacho"] = info
        elif viejo and viejo.get("despacho"):
            entry["despacho"] = viejo["despacho"]
        # Pasajeros (Etapa E): puntaje, nota, estrellas y lo que pesó. Import acá adentro:
        # server/cabina carga textos y navdata, y no hace falta para leer el historial.
        if cabina._pasajeros.perfil_vuelo == "casual_hermano":
            entry["perfil_vuelo"] = "casual_hermano"    # aunque no haya reseña que lo diga
        elif not info and viejo and viejo.get("copiloto"):
            entry["copiloto"] = viejo["copiloto"]       # copia del mismo vuelo: el tramo ya avanzó
        elif con_quien:
            entry["copiloto"] = con_quien
        res = cabina.resultado_para_archivar()
        if res:
            entry["cabina"] = res
        elif viejo and viejo.get("cabina"):
            entry["cabina"] = viejo["cabina"]
        history.append(entry)
        write_history(history)
    if os.path.exists(CURRENT_FILE):
        try:
            os.remove(CURRENT_FILE)
        except Exception:
            pass
    return True
