# ----------------------------------------------------------------------------
# Hoja de servicio (Etapa D del plan de cabina)
# ----------------------------------------------------------------------------
# Tu "contrato" de piloto: vuelos hechos para las aerolíneas, horas, puntualidad y
# aterrizajes. Sale entera del historial (data/flights_history.json): solo cuentan los
# vuelos que llevan el campo `despacho` (los que eran un tramo asignado). Los vuelos
# libres siguen en el historial de siempre y acá no suman. Sin dinero (plan: "sin dinero
# al principio"); el rango es solo por horas, la carrera de verdad es la Etapa G.
#
# Lógica pura: recibe la lista del historial y devuelve un dict para /api/servicio.

from server import flota

# Mismos cortes que calificarAterrizaje() de static/js/tools-ui.js
SUAVE_FPM = 240
DURO_FPM = 400

RANGOS = [   # (horas desde las que se tiene, nombre)
    (0, "Primer oficial en entrenamiento"),
    (5, "Primer oficial"),
    (25, "Primer oficial sénior"),
    (75, "Capitán"),
    (150, "Capitán sénior"),
    (300, "Comandante instructor"),
]


def rango(horas):
    """(nombre, siguiente nombre, horas que faltan para el siguiente)"""
    actual, sig = RANGOS[0], None
    for i, r in enumerate(RANGOS):
        if horas >= r[0]:
            actual = r
            sig = RANGOS[i + 1] if i + 1 < len(RANGOS) else None
    return {"nombre": actual[1], "siguiente": sig[1] if sig else None,
            "faltan_h": round(sig[0] - horas, 1) if sig else None}


def _tipo(v):
    d = v.get("despacho") or {}
    codigo = d.get("tipo") or flota.normalizar_tipo(v.get("avion") or "")
    if codigo and codigo in flota.TIPOS:
        return codigo, flota.TIPOS[codigo]["nombre"]
    return None, (v.get("avion") or "Otro avión")


def _pct(a, b):
    return round(100.0 * a / b) if b else None


def hoja(historial, ultimos=12, perfil=None, primero=None):
    """perfil: solo los vuelos de ese piloto (Etapa F). Los vuelos sin `perfil`, de antes
    de los perfiles, son del primero."""
    vuelos = [v for v in historial if v.get("despacho") and not v.get("duplicado")
              and (perfil is None or v["despacho"].get("perfil", primero) == perfil)]
    vuelos.sort(key=lambda v: v.get("end_time") or 0)
    tot = {"vuelos": len(vuelos), "horas": 0.0, "nm": 0.0, "a_tiempo": 0, "con_horario": 0,
           "desviados": 0, "aterrizajes": 0, "suaves": 0, "duros": 0, "fpm_prom": None,
           "fpm_mejor": None, "aeropuertos": 0, "puntualidad_pct": None, "estrellas_prom": None}
    por_aero, por_tipo, aeropuertos, fpms, estrellas = {}, {}, set(), [], []
    for v in vuelos:
        d = v["despacho"]
        horas = (v.get("flight_min") or 0) / 60.0
        tot["horas"] += horas
        tot["nm"] += v.get("distance_nm") or 0
        if d.get("desviado"):
            tot["desviados"] += 1
        if d.get("a_tiempo") is not None:
            tot["con_horario"] += 1
            tot["a_tiempo"] += 1 if d["a_tiempo"] else 0
        fpm = v.get("landing_fpm")
        if fpm is not None:
            fpms.append(abs(fpm))
            tot["suaves"] += 1 if abs(fpm) < SUAVE_FPM else 0
            tot["duros"] += 1 if abs(fpm) >= DURO_FPM else 0
        if (v.get("cabina") or {}).get("estrellas"):   # reseña de los pasajeros (Etapa E)
            estrellas.append(v["cabina"]["estrellas"])
        for icao in (v.get("from_icao"), v.get("to_icao")):
            if icao:
                aeropuertos.add(icao)
        a = por_aero.setdefault(d.get("aerolinea") or "?", {
            "slug": d.get("aerolinea"), "nombre": d.get("aerolinea_nombre") or d.get("aerolinea") or "?",
            "vuelos": 0, "horas": 0.0, "a_tiempo": 0, "con_horario": 0, "ultimo": None})
        a["vuelos"] += 1
        a["horas"] += horas
        a["ultimo"] = v.get("end_time")
        if d.get("a_tiempo") is not None:
            a["con_horario"] += 1
            a["a_tiempo"] += 1 if d["a_tiempo"] else 0
        codigo, nombre = _tipo(v)
        t = por_tipo.setdefault(nombre, {"tipo": codigo, "nombre": nombre, "vuelos": 0, "horas": 0.0})
        t["vuelos"] += 1
        t["horas"] += horas

    tot["horas"] = round(tot["horas"], 1)
    tot["nm"] = round(tot["nm"])
    tot["aeropuertos"] = len(aeropuertos)
    tot["puntualidad_pct"] = _pct(tot["a_tiempo"], tot["con_horario"])
    tot["aterrizajes"] = len(fpms)
    if estrellas:
        tot["estrellas_prom"] = round(sum(estrellas) / len(estrellas), 1)
    if fpms:
        tot["fpm_prom"] = -round(sum(fpms) / len(fpms))
        tot["fpm_mejor"] = -round(min(fpms))

    # Racha: vuelos seguidos a tiempo, desde el último hacia atrás (los sin horario no cortan)
    racha = 0
    for v in reversed(vuelos):
        d = v["despacho"]
        if d.get("desviado") or d.get("a_tiempo") is False:
            break
        if d.get("a_tiempo"):
            racha += 1

    aerolineas = sorted(por_aero.values(), key=lambda a: (-a["vuelos"], a["nombre"]))
    for a in aerolineas:
        a["horas"] = round(a["horas"], 1)
        a["puntualidad_pct"] = _pct(a["a_tiempo"], a["con_horario"])
    aviones = sorted(por_tipo.values(), key=lambda t: (-t["horas"], t["nombre"]))
    for t in aviones:
        t["horas"] = round(t["horas"], 1)

    lista = []
    for v in reversed(vuelos[-ultimos:]):
        d = v["despacho"]
        lista.append({"id": v.get("id"), "fecha": v.get("end_time"), "vuelo": d.get("vuelo"),
                      "aerolinea": d.get("aerolinea_nombre"), "tramo": d.get("tramo"),
                      "origen": v.get("from_icao"), "destino": v.get("to_icao"),
                      "min": v.get("flight_min"), "fpm": v.get("landing_fpm"),
                      "a_tiempo": d.get("a_tiempo"), "retraso_min": d.get("retraso_min"),
                      "desviado": bool(d.get("desviado")),
                      "estrellas": (v.get("cabina") or {}).get("estrellas"),
                      "nota": (v.get("cabina") or {}).get("nota")})

    return {"totales": tot, "racha_a_tiempo": racha, "rango": rango(tot["horas"]),
            "aerolineas": aerolineas, "aviones": aviones, "ultimos": lista,
            "desde": vuelos[0].get("end_time") if vuelos else None}
