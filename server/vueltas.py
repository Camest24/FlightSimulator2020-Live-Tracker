"""Las vueltas que da el piloto automático cuando va muy alto para la pista (2026-12-28, lo pidió el usuario
después de llegar altísimo a Pereira).

Una vuelta es un hipódromo que pasa siempre por un punto de la ruta: se cruza el punto, se gira media vuelta, se
vuela la pata de alejamiento, y se gira otra vez para volver al punto. Aquí está la geometría y hasta dónde se
puede bajar en cada punto; cuándo hacen falta lo decide `piloto.Guia`.

Las montañas: se mira el relieve de toda la caja donde cabe la vuelta, con colchón. Sin ese dato no hay vueltas."""
import math

from . import relieve, tierra
from .geo import _bearing, _haversine_nm

PATA = 4.0                   # NM del tramo de alejamiento
GS_MAX = 340.0               # más rápido, el giro se sale de la caja revisada
BANQUEO = 22.0
COLCHON = 3.0                # NM alrededor de la vuelta más grande
SOBRE_CERRO = 2000           # ft
_cerros = {}                 # {(lat, lon, rumbo, giro): ft}: las montañas no cambian


def radio(gs):
    return gs * gs / (11.26 * math.tan(math.radians(BANQUEO))) / 6076.0


R_MAX = radio(GS_MAX)
# La caja, desde el punto: hacia adelante, hacia atrás y hacia el lado de los giros (al otro lado, solo el colchón)
ADELANTE, ATRAS, AL_LADO = R_MAX + COLCHON, PATA + R_MAX + COLCHON, 2 * R_MAX + COLCHON


def local(z, lat, lon):
    """(millas adelante del punto, millas hacia el lado de los giros)."""
    d = _haversine_nm(z["lat"], z["lon"], lat, lon)
    a = math.radians(_bearing(z["lat"], z["lon"], lat, lon) - z["rumbo"])
    return d * math.cos(a), d * math.sin(a) * z["lado"]


def dentro(z, lat, lon, margen=1.0):
    """¿Sigue en la caja revisada, a `margen` millas del borde?"""
    x, y = local(z, lat, lon)
    return margen - ATRAS <= x <= ADELANTE - margen and margen - COLCHON <= y <= AL_LADO - margen


def _cerro(lat, lon, rumbo, lado):
    k = (round(lat, 3), round(lon, 3), round(rumbo), lado)
    if _cerros.get(k) is None:                    # si falló (sin internet) se vuelve a intentar
        _cerros[k] = relieve.cerro_en_caja(lat, lon, rumbo, lado, ADELANTE, ATRAS, AL_LADO, COLCHON)
    return _cerros[k]


def _minima(s, z):
    """La mínima más alta de los sectores que toca la caja."""
    out = 0
    for x in (-ATRAS, -ATRAS / 2, 0, ADELANTE):
        for y in (-COLCHON, 0, AL_LADO / 2, AL_LADO):
            r, d = math.radians(z["rumbo"]) + math.atan2(y * z["lado"], x), math.hypot(x, y)
            la = z["lat"] + d / 60 * math.cos(r)
            lo = z["lon"] + d / 60 * math.sin(r) / math.cos(math.radians(z["lat"]))
            out = max(out, tierra.minima(s, la, lo) or 0)
    return out


def zonas(puntos, icao=None):
    """{(lat, lon): zona} de los puntos de la bajada donde se puede dar vueltas. `piso` es lo más bajo que se
    baja ahí: lo más alto entre la mínima del sector, el cerro más alto de la caja más 2.000 pies, la altura del
    punto que sigue y la de la espera publicada. Baja relieve de internet: va en un hilo aparte."""
    s = tierra.seguridad(icao) if icao else None
    esperas, out = (s or {}).get("esperas") or [], {}
    for i, p in enumerate(puntos[:-1]):
        if not p["baja"] or p["ft"] is None:
            continue
        pub = next((e for e in esperas if _haversine_nm(e["lat"], e["lon"], p["lat"], p["lon"]) < .5), None)
        formas = [(pub["cierto"], -1 if pub["giro"] == "L" else 1, pub)] if pub else []
        if i:                                     # la nuestra va en el sentido en que se llega
            q = puntos[i - 1]
            formas += [(_bearing(q["lat"], q["lon"], p["lat"], p["lon"]), lado, None) for lado in (1, -1)]
        hay = []
        for rumbo, lado, e in formas:
            cerro = _cerro(p["lat"], p["lon"], rumbo, lado)
            if cerro is None:                     # sin internet: tampoco habrá para los demás
                return out
            z = {"id": p["id"], "lat": p["lat"], "lon": p["lon"], "rumbo": rumbo % 360, "lado": lado, "cerro": cerro, "publicada": bool(e)}
            piso = max(_minima(s, z), cerro + SOBRE_CERRO, p["min"] or 0, puntos[i + 1]["ft"] or 0, (e or {}).get("ft") or 0)
            hay.append(dict(z, piso=int(math.ceil(piso / 100.0) * 100)))
        if hay:
            out[(p["lat"], p["lon"])] = sorted(hay, key=lambda z: (not z["publicada"], z["cerro"]))
    return out
