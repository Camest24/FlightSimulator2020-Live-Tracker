"""
ventanilla.py — Todo lo que le llega a la vista de pasajero en 3D (static/vista), en un solo lugar.

La vista no le pide nada al simulador ni conoce el resto de la app: recibe este paquete por
/api/ventanilla y con eso se mueve, se ilumina y se arma. Son dos partes:

- `vuelo`: lo que cambia todo el tiempo (posición, inclinación, sol, clima, luces, viaje).
- `cabina`: cómo es el avión por dentro y quién va en cada silla. Se pide aparte porque casi no cambia.

Lógica pura: recibe copias de los datos y no toca candados ni archivos. Lo que no se sabe va en None:
nunca se inventa (la vista decide qué hacer sin ese dato).
"""

import math
import zlib

from server import flota
from server.geo import _haversine_nm
from server.noche import _sol

FT_CINTURONES = 10000           # sin la señal del avión: prendida por debajo de esta altura sobre el suelo
FAMILIAS_SIN_VISTA = ("avioneta", "privado", "carga", "sin_pasajeros")


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def sol(lat, lon, zulu_s, dia):
    """Hacia dónde está el sol: azimut desde el norte y altura sobre el horizonte, en grados."""
    if None in (_num(lat), _num(lon), _num(zulu_s), _num(dia)):
        return None
    decl, lon_sol = _sol(zulu_s, dia)
    la, de, h = math.radians(lat), math.radians(decl), math.radians(lon - lon_sol)
    alto = math.asin(max(-1.0, min(1.0, math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(h))))
    az = math.atan2(-math.sin(h) * math.cos(de), math.cos(la) * math.sin(de) - math.sin(la) * math.cos(de) * math.cos(h))
    return {"az": round(math.degrees(az) % 360, 2), "el": round(math.degrees(alto), 2)}


def _viaje(est, ctx, pos_de):
    destino = ctx.get("destino_pos") or (pos_de(ctx["destino_icao"]) if ctx.get("destino_icao") else None)
    nm = minutos = None
    if destino and _num(est.get("lat")) is not None:
        nm = round(_haversine_nm(est["lat"], est["lon"], destino[0], destino[1]), 1)
        gs = _num(est.get("gs")) or 0
        if gs > 60 and not est.get("on_ground"):
            minutos = round(nm / gs * 60)
    return {"aerolinea": ctx.get("aerolinea"), "slug": ctx.get("slug"), "vuelo": ctx.get("vuelo"),
            "origen": ctx.get("origen"), "destino": ctx.get("destino"), "nm": nm, "min": minutos}


def vuelo(est, ctx, pos_de=lambda icao: None):
    """Lo que cambia siempre. `est` es una copia de state; `pos_de(icao)` da (lat, lon) o None."""
    hay = bool(est.get("connected") and not est.get("sin_posicion")
               and _num(est.get("lat")) is not None and _num(est.get("lon")) is not None)
    if not hay:
        return {"ok": True, "hay": False}
    alt = _num(est.get("alt_real"))
    agl = _num(est.get("agl"))
    senal = est.get("cinturones")
    if senal is None:
        senal = bool(est.get("on_ground")) or agl is None or agl < FT_CINTURONES
    return {
        "ok": True, "hay": True, "t": est.get("leido"), "lat": est["lat"], "lon": est["lon"],
        "alt": alt if alt is not None else _num(est.get("alt")), "alt_cabina": _num(est.get("alt")), "agl": agl,
        "rumbo": _num(est.get("heading")), "banqueo": _num(est.get("bank")), "cabeceo": _num(est.get("pitch")),
        "gs": _num(est.get("gs")), "vs": _num(est.get("vs")), "g": _num(est.get("g_force")),
        "suelo": bool(est.get("on_ground")), "pausado": bool(est.get("pausado")), "ritmo": _num(est.get("sim_rate")),
        "flaps": _num(est.get("flaps")), "frenos": _num(est.get("frenos_aire")), "tren": _num(est.get("gear_pct")),
        "luces": est.get("lights"), "cinturones": senal, "hora": _num(est.get("local_time")),
        "sol": sol(est["lat"], est["lon"], est.get("zulu_time"), est.get("zulu_dia")),
        "aire": {"nube": est.get("en_nube"), "vis_m": _num(est.get("visibility_m")), "precip": _num(est.get("precip")),
                 "temp_c": _num(est.get("temp_c")), "viento_kt": _num(est.get("wind_kt")), "viento": _num(est.get("wind_dir"))},
        "viaje": _viaje(est, ctx, pos_de),
    }


def cabina(plano, pax, ctx):
    """La cabina del avión cargado y su gente. Sin vista posible (carguero, avioneta): `se_puede` en False."""
    ids = [] if pax.get("sin_pasajeros") else sorted(pax.get("asientos") or {})
    zonas = [{k: z[k] for k in ("filas", "letras", "clase", "desde") if k in z} for z in pax.get("zonas") or plano.get("zonas") or []]
    edades, generos, nombres = pax.get("edades") or {}, pax.get("generos") or {}, pax.get("nombres") or {}
    alas = plano.get("alas") or {}
    return {
        "se_puede": bool(zonas and ids and plano.get("familia") not in FAMILIAS_SIN_VISTA),
        "tipo": plano.get("tipo"), "nombre": plano.get("nombre"), "zonas": zonas,
        "pasillos": max([z["letras"].count("_") for z in zonas] or [0]),
        "ala_filas": [alas.get("desde_fila") or 0, alas.get("hasta_fila") or 0],
        "slug": ctx.get("slug"), "logo": flota.mapa_logos({ctx["slug"]: ctx.get("aerolinea")}).get(ctx["slug"]) if ctx.get("slug") else None,
        "vuelo_n": pax.get("vuelo_n"),
        # El último es un número propio de cada persona (sale del nombre, sin mandarlo): siempre se ve igual
        "gente": [[a, generos.get(a), edades.get(a), zlib.crc32(nombres[a].encode()) if nombres.get(a) else None] for a in ids],
        "fuera": list((pax.get("desembarque") or {}).get("asientos_fuera") or []),
    }
