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
import re
import time
import zlib

from server import aviones, flota, husos, pasaporte
from server.geo import _haversine_nm
from server.noche import _sol

FT_CINTURONES = 10000           # sin la señal del avión: prendida por debajo de esta altura sobre el suelo
# Idioma de lo que se lee a bordo (el folleto del asiento). Manda la aerolínea: un avión de Avianca puede tener
# matrícula de Estados Unidos y el folleto sigue en español. Si no se conoce, la matrícula.
IDIOMA_PAIS = {"NL": "nl", "TR": "tr", "AE": "ar", "QA": "ar", "SA": "ar", "EG": "ar", "CN": "zh", "TW": "zh", "HK": "zh", "JP": "ja",
               "KR": "ko", "BR": "pt", "PT": "pt", "FR": "fr", "DE": "de", "AT": "de", "IT": "it"}
IDIOMA_MATRICULA = {"B": "zh", "JA": "ja", "HL": "ko", "PR": "pt", "PT": "pt", "PP": "pt", "PS": "pt", "CS": "pt", "F": "fr", "D": "de",
                    "OE": "de", "I": "it", "EI": "en", "PH": "nl", "TC": "tr", "A6": "ar", "A7": "ar", "HZ": "ar", "SU": "ar",
                    "HK": "es", "CC": "es", "LV": "es", "LQ": "es", "EC": "es", "XA": "es", "HP": "es", "HC": "es", "OB": "es",
                    "YV": "es", "CP": "es", "CU": "es", "TG": "es", "TI": "es", "ZP": "es", "CX": "es", "YS": "es", "HR": "es"}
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


def fecha(est):
    """(segundos Zulu, día del año) del juego. Si todavía no han llegado, lo más parecido que se sepa: sin esto la vista
    se quedaba de día aunque en el juego ya fuera de noche. La hora local menos la que le toca a esa longitud da la Zulu
    con menos de una hora de error, y mientras no se sepa la fecha, la de hoy."""
    zulu, dia = _num(est.get("zulu_time")), _num(est.get("zulu_dia"))
    if zulu is None and _num(est.get("local_time")) is not None and _num(est.get("lon")) is not None:
        zulu = (est["local_time"] - round(est["lon"] / 15) * 3600) % 86400
    return zulu, dia or time.gmtime().tm_yday


def idioma(slug, matricula):
    a = flota.AEROLINEAS.get(slug or "")
    if a:
        return IDIOMA_PAIS.get(a.get("pais")) or a.get("idioma") or "en"
    m = str(matricula or "").split("-")[0]
    return IDIOMA_MATRICULA.get(m[:2] if m[:2] in ("JA", "HL") else m, "en")      # las de Japón y Corea van sin guion


def _lugar(icao, ap_de, es=True):
    """Lo que se sabe del aeropuerto, de la base de datos. None si no se conoce."""
    a = ap_de(icao) if icao else None
    if not a:
        return None
    try:
        elev = round(float(a.get("elev_ft")) * 0.3048)
    except (TypeError, ValueError):
        elev = None
    return {"icao": a.get("icao"), "nombre": a.get("name"), "ciudad": (pasaporte.ciudad(a) if es else re.split(r"\s*[(/,]", a.get("city") or "")[0].strip()) or None, "pais": a.get("pais") or None,
            "elev_m": elev, "pos": [a["lat"], a["lon"]]}


def completar(ctx, est, ap_de, cerca=lambda pos: None):
    """El contexto de la cabina con los códigos de los dos aeropuertos. Sin viaje del despacho no los trae (solo los
    nombres del plan de MSFS), y sin ellos los papeles y la pantalla no sabían a qué ciudad vas."""
    ctx, fp = dict(ctx or {}), est.get("fplan") or {}
    if not ctx.get("destino_icao"):
        a = ap_de(fp.get("to_icao")) or (cerca(ctx["destino_pos"]) if ctx.get("destino_pos") else None)
        if a:
            ctx.update(destino_icao=a["icao"], destino=ctx.get("destino") or pasaporte.ciudad(a))
    if not ctx.get("origen_icao"):
        a = ap_de(fp.get("from_icao")) or ap_de((est.get("despegue") or {}).get("icao"))
        if not a and est.get("on_ground") and _num(est.get("lat")) is not None and _num(est.get("lon")) is not None:
            a = cerca((est["lat"], est["lon"]))
        if a:
            ctx.update(origen_icao=a["icao"], origen=ctx.get("origen") or pasaporte.ciudad(a))
    return ctx


def folleto(est, ctx, ap_de=lambda icao: None):
    """Lo que cuenta la hojita del asiento: idioma, matrícula y los dos aeropuertos. Los textos los pone la vista."""
    mat = aviones.matricula(est.get("aircraft"), est.get("atc_id"))
    es = idioma(ctx.get("slug"), mat) == "es"        # la ciudad, como se dice en el idioma del avión
    return {"idioma": idioma(ctx.get("slug"), mat), "matricula": mat, "aerolinea": ctx.get("aerolinea"), "slug": ctx.get("slug"),
            "pais": (flota.AEROLINEAS.get(ctx.get("slug") or "") or {}).get("pais"),
            "origen": _lugar(ctx.get("origen_icao"), ap_de, es), "destino": _lugar(ctx.get("destino_icao"), ap_de, es)}


def _viaje(est, ctx, pos_de):
    destino = ctx.get("destino_pos") or (pos_de(ctx["destino_icao"]) if ctx.get("destino_icao") else None)
    nm = minutos = None
    if destino and _num(est.get("lat")) is not None:
        nm = round(_haversine_nm(est["lat"], est["lon"], destino[0], destino[1]), 1)
        gs = _num(est.get("gs")) or 0
        if gs > 60 and not est.get("on_ground"):
            minutos = round(nm / gs * 60)
    # La hora a la que se llega, en la del destino. Si allá es otra que donde salió, `llega_de` dice de dónde es
    d, llega, de = husos.de(ctx.get("destino_icao")) if minutos is not None else None, None, None
    if d and _num(est.get("zulu_time")) is not None:
        m = round((est["zulu_time"] + d["s"]) % 86400 / 60 + minutos) % 1440
        llega, o = "%02d:%02d" % (m // 60, m % 60), husos.de(ctx.get("origen_icao"))
        de = d["lugar"] if o and o["s"] != d["s"] else None
    return {"llega": llega, "llega_de": de,
            "aerolinea": ctx.get("aerolinea"), "slug": ctx.get("slug"), "vuelo": ctx.get("vuelo"),
            "origen": ctx.get("origen"), "destino": ctx.get("destino"), "nm": nm, "min": minutos,
            "destino_pos": list(destino) if destino else None,
            "origen_pos": list(pos_de(ctx["origen_icao"]) or ()) or None if ctx.get("origen_icao") else None}


def vuelo(est, ctx, pos_de=lambda icao: None):
    """Lo que cambia siempre. `est` es una copia de state; `pos_de(icao)` da (lat, lon) o None."""
    hay = bool(est.get("connected") and not est.get("sin_posicion")
               and _num(est.get("lat")) is not None and _num(est.get("lon")) is not None)
    if not hay:
        return {"ok": True, "hay": False}
    alt = _num(est.get("alt_real"))
    agl = _num(est.get("agl"))
    zulu, dia = fecha(est)
    senal = est.get("cinturones")
    if senal is None:
        senal = bool(est.get("on_ground")) or agl is None or agl < FT_CINTURONES
    return {
        "ok": True, "hay": True, "t": est.get("leido"), "lat": est["lat"], "lon": est["lon"],
        "alt": alt if alt is not None else _num(est.get("alt")), "alt_cabina": _num(est.get("alt")), "agl": agl,
        "rumbo": _num(est.get("heading")), "banqueo": _num(est.get("bank")), "cabeceo": _num(est.get("pitch")),
        "gs": _num(est.get("gs")), "ias": _num(est.get("ias")), "vs": _num(est.get("vs")), "g": _num(est.get("g_force")),
        "suelo": bool(est.get("on_ground")), "pausado": bool(est.get("pausado")), "ritmo": _num(est.get("sim_rate")),
        "flaps": _num(est.get("flaps")), "frenos": _num(est.get("frenos_aire")), "tren": _num(est.get("gear_pct")),
        "motores": _num(est.get("motores")), "aleron": _num(est.get("aleron")), "peso": _num(est.get("peso_rel")),
        "luces": est.get("lights"), "cinturones": senal, "hora": _num(est.get("local_time")),
        "sol": sol(est["lat"], est["lon"], zulu, dia),
        "zulu": zulu, "dia": dia, "anio": _num(est.get("zulu_anio")),      # la luna, las estrellas y el cielo de la pantalla
        "aire": {"nube": est.get("en_nube"), "vis_m": _num(est.get("visibility_m")), "precip": _num(est.get("precip")),
                 "temp_c": _num(est.get("temp_c")), "viento_kt": _num(est.get("wind_kt")), "viento": _num(est.get("wind_dir"))},
        "viaje": _viaje(est, ctx, pos_de),
    }


def lugares(ciudades, lat, lon, tope=14, max_nm=130.0):
    """Las ciudades alrededor: nombre, a cuántos km y hacia dónde (grados desde el norte). Las grandes van primero al
    escoger, porque son las que uno reconoce desde arriba; al final, de cerca a lejos y sin repetir."""
    l = []
    for a in ciudades:
        if abs(a["lat"] - lat) > 2.5:
            continue
        nm = _haversine_nm(lat, lon, a["lat"], a["lon"])
        if 2 < nm <= max_nm:
            l.append((nm * (0.5 if a.get("type") == "large_airport" else 1), nm, a))
    vistas, r = set(), []
    for _, nm, a in sorted(l, key=lambda q: q[0]):
        n = pasaporte.ciudad(a)
        if not n or n in vistas:
            continue
        vistas.add(n)
        f1, f2, dl = math.radians(lat), math.radians(a["lat"]), math.radians(a["lon"] - lon)
        az = math.degrees(math.atan2(math.sin(dl) * math.cos(f2), math.cos(f1) * math.sin(f2) - math.sin(f1) * math.cos(f2) * math.cos(dl)))
        r.append({"ciudad": n, "km": round(nm * 1.852, 1), "hacia": round(az % 360, 1)})
        if len(r) >= tope:
            break
    return sorted(r, key=lambda q: q["km"])


def animo(pax):
    """Cómo se siente cada uno, de 0 a 100: el humor de la cabina más su carácter (la misma cuenta del dibujo del avión)."""
    h = _num(pax.get("humor"))
    return {} if h is None else {a: max(0, min(100, round(h + (c or 0)))) for a, c in (pax.get("asientos") or {}).items()}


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
        # Las filas de salida de emergencia: van más separadas y con su letrero (caracter.js)
        "salidas": [f for f in plano.get("salidas") or [] if isinstance(f, int)],
        "slug": ctx.get("slug"), "logo": flota.mapa_logos({ctx["slug"]: ctx.get("aerolinea")}).get(ctx["slug"]) if ctx.get("slug") else None,
        "vuelo_n": pax.get("vuelo_n"),
        # El último es un número propio de cada persona (sale del nombre, sin mandarlo): siempre se ve igual
        "gente": [[a, generos.get(a), edades.get(a), zlib.crc32(nombres[a].encode()) if nombres.get(a) else None] for a in ids],
        "animo": animo(pax), "emergencia": pax.get("estado_emergencia") not in (None, "NORMAL", "PRECAUCION"),
        # Con una amenaza (siempre falsa) la tripulación revisa los maleteros hasta que dan el avión por seguro
        "revisan": bool((pax.get("evento_raro") or {}).get("clave") == "amenaza" and pax["evento_raro"].get("requiere_desvio")),
        "fuera": list((pax.get("desembarque") or {}).get("asientos_fuera") or []),
    }
