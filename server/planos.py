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
import struct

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
    r = lnm._leer(("select t.airport_id, a.ident, t.altitude, t.length, t.primary_laty, t.primary_lonx, t.secondary_laty, t.secondary_lonx from runway t" + de, lim),
                  ("select t.airport_id, t.laty, t.lonx from parking t" + de, lim),
                  ("select t.airport_id, t.start_laty, t.start_lonx from taxi_path t" + de, lim))
    if not r:
        return None
    ap = {}
    for i, ident, alt, largo, *q in r[0]:
        if None in q or alt is None:
            continue
        a = ap.setdefault(i, {"alt": alt, "largo": 0, "p": [], "id": ident})
        if (largo or 0) > a["largo"]:               # si las pistas no están a la misma altura, manda la más larga
            a.update(alt=alt, largo=largo)
        a["p"] += [(q[0], q[1]), (q[2], q[3])]
    for i, la, lo in r[1] + r[2]:
        if i in ap and la is not None and lo is not None:
            ap[i]["p"].append((la, lo))
    return [(a["alt"], a["p"], a["id"]) for a in ap.values()]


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
        out.append((alt, p, None))
    return out


def de_cuadro(x, y):
    """[[altura en pies, [[lat, lon], ...], código], ...] de los aeropuertos del cuadro. None si todavía no hay datos."""
    lim = _limites(x, y)
    ap = _del_juego(*lim)
    if ap is None:
        if not NAV["ready"]:
            return None
        ap = _de_ourairports(*lim)
    return [[round(alt, 1), [[round(la, 6), round(lo, 6)] for la, lo in contorno(p)], ident] for alt, p, ident in ap]


# ---------------------------------------------------------------------------
# La planta de un aeropuerto: lo que se dibuja encima de la foto cuando estás cerca
# ---------------------------------------------------------------------------
ANCHO_CALLE = 23.0           # la base da hasta 45 m porque cuenta las bermas: el pavimento de verdad mide esto
PIE = 0.3048


def _poligono(v):
    """Contorno de una losa: cuántos puntos, y (lon, lat) en decimales de 4 bytes, como los guarda Qt."""
    if not v or len(v) < 4:
        return []
    n = struct.unpack(">I", v[:4])[0]
    if n < 3 or len(v) < 4 + 8 * n:
        return []
    f = struct.unpack(">%df" % (2 * n), v[4:4 + 8 * n])
    return list(zip(f[1::2], f[::2]))


def planta(icao):
    """Pistas, losas, calles de rodaje y puestos en metros (este, sur) desde el centro, o None.
    Solo con la base de Little Navmap: sin ella se queda la foto."""
    de = " where airport_id = (select airport_id from airport where ident = ?)"
    r = lnm._leer(("select laty, lonx from airport where ident = ?", (icao,)),
                  ("select r.width, r.edge_light, p.name, p.offset_threshold, p.app_light_system_type, r.primary_laty, r.primary_lonx,"
                   " s.name, s.offset_threshold, s.app_light_system_type, r.secondary_laty, r.secondary_lonx from runway r"
                   " join runway_end p on p.runway_end_id = r.primary_end_id join runway_end s on s.runway_end_id = r.secondary_end_id"
                   + de.replace("airport_id =", "r.airport_id =", 1), (icao,)),
                  ("select surface, vertices from apron" + de + " and surface in ('A', 'CE')", (icao,)),
                  ("select type, width, start_type, start_laty, start_lonx, end_type, end_laty, end_lonx from taxi_path" + de, (icao,)),
                  ("select type, radius, heading, laty, lonx from parking" + de, (icao,)))
    if not r or not r[0]:
        return None
    la0, lo0 = r[0][0]
    k = math.cos(math.radians(la0)) * 111320.0

    def m(la, lo):
        return [round((lo - lo0) * k, 2), round((la0 - la) * 111320.0, 2)]
    pistas = [{"w": round((w or 100) * PIE, 1), "luz": bool(luz or a1 or a2),
               "cab": [{"n": n1, "corr": round((o1 or 0) * PIE, 1), "als": bool(a1), "p": m(la1, lo1)},
                       {"n": n2, "corr": round((o2 or 0) * PIE, 1), "als": bool(a2), "p": m(la2, lo2)}]}
              for w, luz, n1, o1, a1, la1, lo1, n2, o2, a2, la2, lo2 in r[1] if None not in (la1, lo1, la2, lo2)]
    losas = [[1 if s == "A" else 0, [c for q in p for c in m(*q)]] for s, p in ((s, _poligono(v)) for s, v in r[2]) if p]
    # En SKRG y otros la plataforma no trae losa: se cubre con las calles que llevan a los puestos, más anchas
    plataforma = {(round(la, 5), round(lo, 5)) for t, _w, _t1, la1, lo1, _t2, la2, lo2 in r[3] if t == "P"
                  for la, lo in ((la1, lo1), (la2, lo2)) if la is not None and lo is not None}
    calles = []
    for t, w, t1, la1, lo1, t2, la2, lo2 in r[3]:
        if None in (la1, lo1, la2, lo2) or t in ("V", "R", "C"):          # vehículos, y lo que ya es pista
            continue
        espera = 1 if "HS" in (t1 or "") else 2 if "HS" in (t2 or "") else 0
        cerca = t == "P" or (round(la1, 5), round(lo1, 5)) in plataforma or (round(la2, 5), round(lo2, 5)) in plataforma
        ancho = 36.0 if cerca else min((w or 60) * PIE, ANCHO_CALLE)
        calles.append(m(la1, lo1) + m(la2, lo2) + [round(ancho, 1), espera])
    puestos = [m(la, lo) + [round(h or 0, 1), round((ra or 50) * PIE, 1), int((t or "").startswith("G"))]
               for t, ra, h, la, lo in r[4] if t != "FUEL" and None not in (la, lo)]
    return {"lat": la0, "lon": lo0, "pistas": pistas, "losas": losas, "calles": calles, "puestos": puestos}
