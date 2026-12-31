"""Cruzar un océano por lo directo.

La red de aerovías casi no tiene tramos en alta mar, así que buscar solo por ella daba rodeos enormes:
Toulouse-Bogotá salía de 10.500 km cuando directo son 8.500 (2026-12-31). De verdad se vuela por aerovías
hasta la costa, el océano por el camino más corto con un punto cada 10 grados (40N030W) y otra vez por
aerovías al llegar. Eso arma `ruta`.
"""
import math

from .geo import _haversine_nm
from .navdata import AWY, NAV, _awy_near, route_by_airways

MIN_NM = 1200               # un vuelo más corto no cruza ningún océano
PASO_NM = 50
SIN_AEROPUERTO_NM = 110     # lejos de todo aeropuerto con vuelos: alta mar (o desierto, donde también se va directo)
ISLA_NM = 350               # una isla en medio (las Azores) no parte el cruce en dos
CRUCE_MIN_NM = 600
GRADOS = 10


def _entre(a, b, f):
    """El punto a la parte `f` del camino más corto entre a y b."""
    (la1, lo1), (la2, lo2) = ([math.radians(x) for x in p] for p in (a, b))
    d = 2 * math.asin(math.sqrt(math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2))
    if d < 1e-9:
        return a
    p, q = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
    x = p * math.cos(la1) * math.cos(lo1) + q * math.cos(la2) * math.cos(lo2)
    y = p * math.cos(la1) * math.sin(lo1) + q * math.cos(la2) * math.sin(lo2)
    z = p * math.sin(la1) + q * math.sin(la2)
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def _nombre(lat, lon):
    return "%02d%s%03d%s" % (abs(lat), "N" if lat >= 0 else "S", abs(lon), "E" if lon >= 0 else "W")


def _cruce(a, b):
    """(por dónde empieza el mar, por dónde acaba), en puntos del camino directo, o None si no hay cruce."""
    total = _haversine_nm(*a, *b)
    n = max(2, int(total / PASO_NM))
    ps = [_entre(a, b, i / float(n)) for i in range(n + 1)]
    aps = [(x["lat"], x["lon"]) for x in NAV.get("airports") or () if x.get("type") in ("large_airport", "medium_airport")]
    if not aps:
        return None
    # Un grado de latitud son 60 millas: con eso se descartan casi todos sin hacer la cuenta cara
    solo = [not any(abs(p[0] - x[0]) < 2 and _haversine_nm(*p, *x) < SIN_AEROPUERTO_NM for x in aps) for p in ps]
    tramos, i = [], 0
    while i <= n:
        if solo[i]:
            j = i
            while j < n and solo[j + 1]:
                j += 1
            if tramos and (i - tramos[-1][1]) * total / n <= ISLA_NM:
                tramos[-1][1] = j
            else:
                tramos.append([i, j])
            i = j
        i += 1
    if not tramos:
        return None
    i, j = max(tramos, key=lambda t: t[1] - t[0])
    return (ps[i], ps[j]) if (j - i) * total / n >= CRUCE_MIN_NM else None


def _hasta(desde, cerca, hacia):
    """Aerovías desde un aeropuerto hasta el punto de la red pegado a `cerca` que menos desvía."""
    ops = sorted((d + _haversine_nm(*desde, *p), p, k) for d, k in _awy_near(*cerca, 180.0)[:40] for p in [_pos(k)])
    for _, p, _k in ops[:6]:
        pts = route_by_airways(*(desde + p if hacia else p + desde))
        if pts:
            return pts
    return None


def _pos(k):
    return tuple(AWY["pos"][k][1:3])


def _medio(a, b):
    """Los puntos del océano entre a y b: donde el camino directo corta cada 10 grados, con la latitud redonda."""
    dlon = (b[1] - a[1] + 540) % 360 - 180
    este = abs(dlon) * math.cos(math.radians((a[0] + b[0]) / 2)) >= abs(b[0] - a[0])       # más de lado que de arriba abajo
    out, ant = [], None
    n = 400
    for i in range(n + 1):
        p = _entre(a, b, i / float(n))
        v = p[1] if este else p[0]
        if este and ant is not None:                 # en la línea de fecha 179 sigue a -179: se cuenta de corrido
            v += round((ant - v) / 360) * 360
        if ant is not None and math.floor(v / GRADOS) != math.floor(ant / GRADOS):
            raya = max(math.floor(v / GRADOS), math.floor(ant / GRADOS)) * GRADOS
            q = (round(p[0]), (raya + 180) % 360 - 180) if este else (raya, round(p[1]))
            if _haversine_nm(*a, *q) > 100 and _haversine_nm(*b, *q) > 100:
                out.append({"id": _nombre(*q), "lat": float(q[0]), "lon": float(q[1]), "via": None, "oceano": True})
        ant = v
    return out


def ruta(lat1, lon1, lat2, lon2):
    """Los puntos de la ruta, como los de route_by_airways, o None si no cruza un océano."""
    a, b = (lat1, lon1), (lat2, lon2)
    if _haversine_nm(*a, *b) < MIN_NM:
        return None
    mar = _cruce(a, b)
    if not mar:
        return None
    # Si el mar empieza junto al aeropuerto no hace falta aerovía para llegar
    ida = _hasta(a, mar[0], True) if _haversine_nm(*a, *mar[0]) > 150 else []
    vuelta = _hasta(b, mar[1], False) if _haversine_nm(*b, *mar[1]) > 150 else []
    if ida is None or vuelta is None:
        return None
    sale = (ida[-1]["lat"], ida[-1]["lon"]) if ida else a
    entra = (vuelta[0]["lat"], vuelta[0]["lon"]) if vuelta else b
    if vuelta:
        vuelta = [dict(vuelta[0], via=None)] + vuelta[1:]      # hasta ahí se llega directo, no por una aerovía
    return ida + _medio(sale, entra) + vuelta
