"""
planos.py — Qué terreno va plano: los aeropuertos, para el paisaje de la vista de pasajero.

El relieve satelital trae lomas de varios metros donde hay pistas, parqueos y edificios, y desde la
ventana los aeropuertos se veían ondulados. El juego pone cada aeropuerto a una sola altura; aquí se dice
cuál y hasta dónde llega: el contorno que encierra pistas, parqueos y calles de rodaje (de la base de
Little Navmap; sin ella, solo las pistas de OurAirports). static/vista/paisaje.js aplana eso y lo une
con el terreno de alrededor.

Se entrega por cuadros de zoom 8 del mapa (unos 156 km): un aeropuerto en el borde sale en los dos.
"""
import math

from server import lnm
from server.navdata import NAV

BORDE = 0.02                 # grados de más alrededor del cuadro (~2 km)


def _limites(x, y):
    n = 2 ** 8
    lat = lambda j: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * j / n))))
    return lat(y + 1) - BORDE, lat(y) + BORDE, x / n * 360 - 180 - BORDE, (x + 1) / n * 360 - 180 + BORDE


def contorno(puntos):
    """El polígono convexo más chico que encierra los puntos (lat, lon), en orden."""
    p = sorted(set(puntos))
    if len(p) < 3:
        return p

    def media(ps):
        h = []
        for q in ps:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (q[1] - h[-2][1]) <= (h[-1][1] - h[-2][1]) * (q[0] - h[-2][0]):
                h.pop()
            h.append(q)
        return h[:-1]
    return media(p) + media(p[::-1])


def _del_juego(s, n, o, e):
    zona = "a.laty between ? and ? and a.lonx between ? and ? and a.num_runways > 0"
    de = " join airport a on a.airport_id = t.airport_id where " + zona
    lim = (s, n, o, e)
    r = lnm._leer(("select t.airport_id, t.altitude, t.length, t.primary_laty, t.primary_lonx, t.secondary_laty, t.secondary_lonx from runway t" + de, lim),
                  ("select t.airport_id, t.laty, t.lonx from parking t" + de, lim),
                  ("select t.airport_id, t.start_laty, t.start_lonx from taxi_path t" + de, lim))
    if not r:
        return None
    ap = {}
    for i, alt, largo, *q in r[0]:
        if None in q or alt is None:
            continue
        a = ap.setdefault(i, {"alt": alt, "largo": 0, "p": []})
        if (largo or 0) > a["largo"]:               # si las pistas no están a la misma altura, manda la más larga
            a.update(alt=alt, largo=largo)
        a["p"] += [(q[0], q[1]), (q[2], q[3])]
    for i, la, lo in r[1] + r[2]:
        if i in ap and la is not None and lo is not None:
            ap[i]["p"].append((la, lo))
    return [(a["alt"], a["p"]) for a in ap.values()]


def _de_ourairports(s, n, o, e):
    out = []
    for a in NAV["airports"]:
        if not (s <= a["lat"] <= n and o <= a["lon"] <= e) or not a["runways"]:
            continue
        try:
            alt = float(a["elev_ft"])
        except (TypeError, ValueError):
            continue
        p = []
        for r in a["runways"]:
            la, lo = r["center"]
            d, h = r["len_m"] / 2 / 111320.0, math.radians(r["hdg"])
            for k in (1, -1):
                p.append((la + k * d * math.cos(h), lo + k * d * math.sin(h) / math.cos(math.radians(la))))
        out.append((alt, p))
    return out


def de_cuadro(x, y):
    """[[altura en pies, [[lat, lon], ...]], ...] de los aeropuertos del cuadro. None si todavía no hay datos."""
    lim = _limites(x, y)
    ap = _del_juego(*lim)
    if ap is None:
        if not NAV["ready"]:
            return None
        ap = _de_ourairports(*lim)
    return [[round(alt, 1), [[round(la, 6), round(lo, 6)] for la, lo in contorno(p)]] for alt, p in ap]
