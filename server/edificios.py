"""
edificios.py — Los edificios de un aeropuerto, para verlo de cerca en la vista de pasajero.

La base de Little Navmap trae pistas, calles y puestos, pero ningún edificio: parado en Rionegro se veían los
aviones parqueados frente a una terminal que no estaba (lo notó el usuario el 2026-12-31). Los contornos salen de
OpenStreetMap, que tiene las terminales y los hangares de casi todos los aeropuertos con aerolínea.

El contorno es siempre el real: lo que no está en el mapa no se dibuja y queda la foto. La altura sí es de adorno
cuando el mapa no la dice (casi nunca la dice): sale del tipo y del tamaño, y no se muestra en ninguna parte.

Se pide una sola vez por aeropuerto y queda en data/edificios. Sin internet no hay edificios y nada más cambia.
"""
import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from server import planos
from server.core import DATA_DIR

CARPETA = os.path.join(DATA_DIR, "edificios")
SITIOS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
AGENTE = {"User-Agent": "msfs-live-tracker"}
ORILLA_M = 350                  # cuánto más allá de pistas y puestos
AREA_MIN = 220                  # m²: las casitas de alrededor ni se ven y son miles
TOPE = 420
REINTENTO_S = 300
GENERAL, TERMINAL, HANGAR, TORRE, VIVERO = range(5)
_fallo = {}
_candados = {}
_llave = threading.Lock()


def _area(p):
    """En m²; `p` es [x0, z0, x1, z1...]."""
    n = len(p) // 2
    return abs(sum(p[2 * i] * p[2 * ((i + 1) % n) + 1] - p[2 * ((i + 1) % n)] * p[2 * i + 1] for i in range(n))) / 2


def _numero(v):
    m = re.match(r"\s*(\d+(?:\.\d+)?)", str(v or ""))
    return float(m.group(1)) if m else None


def _limpio(p):
    """Sin el punto de cierre repetido ni los que caen sobre una pared recta (a menos de 40 cm)."""
    pts = [(p[i], p[i + 1]) for i in range(0, len(p), 2)]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    cambio = True
    while cambio and len(pts) > 3:
        cambio = False
        for i, b in enumerate(pts):
            a, c = pts[i - 1], pts[(i + 1) % len(pts)]
            largo = math.hypot(c[0] - a[0], c[1] - a[1])
            if largo < .01 or abs((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / largo < .4:
                del pts[i]
                cambio = True
                break
    return [round(v, 1) for q in pts for v in q]


def tipo_y_alto(t, area):
    b, a = t.get("building", ""), t.get("aeroway", "")
    if a == "tower" or b in ("tower", "control_tower") or t.get("man_made") == "tower":
        tipo, alto = TORRE, 32
    elif a == "terminal" or b in ("terminal", "transportation", "train_station"):
        tipo, alto = TERMINAL, 13 if area > 2500 else 8
    elif b in ("greenhouse", "tent"):
        tipo, alto = VIVERO, 4
    elif a == "hangar" or b in ("hangar", "warehouse", "industrial"):
        tipo, alto = HANGAR, max(8, min(19, math.sqrt(area) * .24))
    else:
        tipo, alto = GENERAL, 4.5 if b == "roof" else 6 if area < 900 else 9
    pisos = _numero(t.get("building:levels"))
    return tipo, round(max(3, min(90, _numero(t.get("height")) or (pisos * (4.6 if tipo == TERMINAL else 3.4) if pisos else alto))), 1)


def _en_pista(p, pistas):
    """Algún punto sobre el pavimento de una pista: un dibujo viejo o mal hecho no puede quedar atravesado."""
    for r in pistas:
        (x0, z0), (x1, z1) = (c["p"] for c in r["cab"])
        largo = math.hypot(x1 - x0, z1 - z0) or 1
        ux, uz = (x1 - x0) / largo, (z1 - z0) / largo
        for i in range(0, len(p), 2):
            dx, dz = p[i] - x0, p[i + 1] - z0
            if 0 < dx * ux + dz * uz < largo and abs(dx * uz - dz * ux) < r["w"] / 2 + 8:
                return True
    return False


def ordenar(elementos, d):
    """De lo que contesta Overpass a [[tipo, alto, [x, z, ...]], ...] en metros, como `planos.planta`."""
    k = math.cos(math.radians(d["lat"])) * 111320.0
    salen = []
    for e in elementos:
        t = e.get("tags") or {}
        if t.get("location") == "underground" or t.get("building") in ("no", "ruins", "construction"):
            continue
        trozos = [e["geometry"]] if e.get("geometry") else [m["geometry"] for m in e.get("members") or [] if m.get("role") == "outer" and m.get("geometry")]
        for g in trozos:
            g = [q for q in g if q]
            if len(g) < 4 or g[0] != g[-1]:               # un pedazo suelto de un contorno no se cierra a la fuerza
                continue
            p = _limpio([v for q in g for v in ((q["lon"] - d["lon"]) * k, (d["lat"] - q["lat"]) * 111320.0)])
            area = _area(p)
            if len(p) < 6 or _en_pista(p, d["pistas"]):
                continue
            tipo, alto = tipo_y_alto(t, area)
            if area >= (12 if tipo == TORRE else AREA_MIN):
                salen.append((tipo not in (TERMINAL, TORRE), -area, [tipo, alto, p]))
    return [s[2] for s in sorted(salen, key=lambda s: s[:2])[:TOPE]]


def _pedir(d):
    k = math.cos(math.radians(d["lat"])) * 111320.0
    pts = [c["p"] for r in d["pistas"] for c in r["cab"]] + [q[:2] for q in d["puestos"]] + [[0, 0]]
    x0, x1 = min(p[0] for p in pts) - ORILLA_M, max(p[0] for p in pts) + ORILLA_M
    z0, z1 = min(p[1] for p in pts) - ORILLA_M, max(p[1] for p in pts) + ORILLA_M
    caja = "(%.5f,%.5f,%.5f,%.5f)" % (d["lat"] - z1 / 111320.0, d["lon"] + x0 / k, d["lat"] - z0 / 111320.0, d["lon"] + x1 / k)
    q = ('[out:json][timeout:25];(way["building"]%s;relation["building"]%s;way["aeroway"~"^(terminal|hangar|tower)$"]%s;);out tags geom;'
         % (caja, caja, caja))
    error = None
    for s in SITIOS:
        try:
            with urllib.request.urlopen(urllib.request.Request(s, data=urllib.parse.urlencode({"data": q}).encode(), headers=AGENTE), timeout=30) as r:
                j = json.loads(r.read().decode("utf-8"))
            if "remark" in j and not j.get("elements"):            # se le acabó el tiempo: contesta 200 y vacío
                raise ValueError(j["remark"])
            return j["elements"]
        except Exception as e:                                     # red, 429, 504 o respuesta rara: se prueba el otro
            error = e
    raise error


def de_aeropuerto(icao):
    """La lista de edificios (puede venir vacía), o None si no se pudo saber."""
    icao = (icao or "").upper()
    if not re.fullmatch(r"[A-Z0-9_-]{2,8}", icao):
        return None
    ruta = os.path.join(CARPETA, "a-%s.json" % icao)               # «a-»: en Windows no se puede crear un CON.json
    with _llave:
        candado = _candados.setdefault(icao, threading.Lock())
    with candado:
        try:
            with open(ruta, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
        if _fallo.get(icao, 0) > time.monotonic():
            return None
        d = planos.planta(icao)
        if not d:
            return None
        try:
            r = ordenar(_pedir(d), d)
        except Exception as e:
            _fallo[icao] = time.monotonic() + REINTENTO_S
            print("[edificios] %s: %s" % (icao, e))
            return None
        os.makedirs(CARPETA, exist_ok=True)
        with open(ruta + ".tmp", "w", encoding="utf-8") as f:
            json.dump(r, f, separators=(",", ":"))
        os.replace(ruta + ".tmp", ruta)
        return r
