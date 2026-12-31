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


def rango_reputacion(indice, bajo_revision=False):
    if bajo_revision or indice < 35:
        return "Bajo Revisión"
    if indice >= 88:
        return "Top Aerolínea"
    if indice >= 72:
        return "Referente Regional"
    if indice >= 52:
        return "Confiable"
    return "Novata"


def _num_seguro(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        f = float(v)
        return f if (f == f and abs(f) != float("inf")) else None
    except (TypeError, ValueError):
        return None


def _es_vuelo_casual(v):
    if not isinstance(v, dict):
        return False
    cab = v.get("cabina") if isinstance(v.get("cabina"), dict) else {}
    if cab.get("afecta_reputacion") is False:
        return True
    pv = str(cab.get("perfil_vuelo") or v.get("perfil_vuelo") or "").strip().lower()
    return pv == "casual_hermano"


def _calcular_reputacion(vuelos_lista):
    """Métricas persistentes y reputación (0-100) acumuladas a partir de vuelos cerrados de carrera.
    Excluye vuelos etiquetados como casual_hermano para no contaminar la reputación seria."""
    todos_dict = [v for v in (vuelos_lista or ()) if isinstance(v, dict)]
    limpios = [v for v in todos_dict if not _es_vuelo_casual(v)]
    n_casual = len(todos_dict) - len(limpios)
    n = len(limpios)
    if n == 0:
        return {
            "vuelos_totales": 0, "vuelos_casual_excluidos": n_casual,
            "puntualidad_pct": None, "suavidad_media_fpm": None,
            "satisfaccion_media": None, "tasa_sin_emergencias": 100,
            "incidentes_graves": 0, "accidentes": 0, "toques_duros": 0,
            "indice": 70, "rango": "Novata", "bajo_revision": False,
        }
    con_hor = a_tiempo = 0
    fpms, sats = [], []
    inc_graves = accidentes = toques_duros = sin_emerg = 0
    penalizacion = 0.0

    for v in limpios:
        d = v.get("despacho") if isinstance(v.get("despacho"), dict) else {}
        cab = v.get("cabina") if isinstance(v.get("cabina"), dict) else {}
        if d.get("a_tiempo") is not None:
            con_hor += 1
            if d["a_tiempo"]:
                a_tiempo += 1
        fpm = _num_seguro(v.get("landing_fpm"))
        if fpm is not None:
            afpm = abs(fpm)
            fpms.append(afpm)
        else:
            afpm = 0.0

        sat = _num_seguro(cab.get("humor_prom"))
        if sat is None:
            sat = _num_seguro(cab.get("humor"))
        if sat is None:
            est = _num_seguro(cab.get("estrellas"))
            if est is not None:
                sat = est * 20.0
        if sat is not None:
            sats.append(max(0.0, min(100.0, sat)))

        est_em = cab.get("estado_emergencia") or "NORMAL"
        cons = cab.get("consecuencias") if isinstance(cab.get("consecuencias"), dict) else {}
        fall = int(_num_seguro(cons.get("fallecidos")) or 0)
        graves = int(_num_seguro(cons.get("heridos_graves")) or 0)
        es_accidente = (est_em == "EVACUACION_IMPACTO") or (fall > 0) or (graves > 0)
        es_emerg = (not es_accidente) and (est_em == "EMERGENCIA_ACTIVA")

        if es_accidente:
            accidentes += 1
            penalizacion += 32.0 + (10.0 if (fall > 0 or graves > 0) else 0.0)
        elif es_emerg:
            inc_graves += 1
            penalizacion += 6.0
        else:
            sin_emerg += 1
            if afpm >= 600.0:
                toques_duros += 1
                penalizacion += 3.0

    punt_pct = _pct(a_tiempo, con_hor)
    suav_fpm = -round(sum(fpms) / len(fpms)) if fpms else None
    sat_med = round(sum(sats) / len(sats), 1) if sats else None
    tasa_ok = round(100.0 * sin_emerg / n)

    if fpms:
        prom_abs = sum(fpms) / len(fpms)
        suav_score = 100.0 if prom_abs <= 180.0 else max(10.0, 100.0 - (prom_abs - 180.0) * 0.16)
    else:
        suav_score = 75.0
    sat_score = sat_med if sat_med is not None else 75.0
    punt_score = float(punt_pct) if punt_pct is not None else 80.0

    base = 0.40 * sat_score + 0.25 * punt_score + 0.20 * suav_score + 0.15 * float(tasa_ok)
    indice = max(0, min(100, round(base - penalizacion / max(1.0, n * 0.5))))
    bajo_rev = (accidentes > 0) or (indice < 35)
    return {
        "vuelos_totales": n,
        "vuelos_casual_excluidos": n_casual,
        "puntualidad_pct": punt_pct,
        "suavidad_media_fpm": suav_fpm,
        "satisfaccion_media": sat_med,
        "tasa_sin_emergencias": tasa_ok,
        "incidentes_graves": inc_graves,
        "accidentes": accidentes,
        "toques_duros": toques_duros,
        "indice": indice,
        "rango": rango_reputacion(indice, bajo_rev),
        "bajo_revision": bajo_rev,
    }


def hoja(historial, ultimos=12, perfil=None, primero=None):
    """perfil: solo los vuelos de ese piloto (Etapa F). Los vuelos sin `perfil`, de antes
    de los perfiles, son del primero."""
    # Los casuales no suman horas de carrera (la reputación ya los dejaba afuera)
    vuelos = [v for v in (historial or ()) if isinstance(v, dict) and isinstance(v.get("despacho"), dict)
              and v.get("despacho") and not v.get("duplicado") and not _es_vuelo_casual(v)
              and (perfil is None or v["despacho"].get("perfil", primero) == perfil)]
    vuelos.sort(key=lambda v: v.get("end_time") or 0)
    tot = {"vuelos": len(vuelos), "horas": 0.0, "nm": 0.0, "a_tiempo": 0, "con_horario": 0,
           "desviados": 0, "aterrizajes": 0, "suaves": 0, "duros": 0, "fpm_prom": None,
           "fpm_mejor": None, "aeropuertos": 0, "puntualidad_pct": None, "estrellas_prom": None}
    por_aero, por_aero_vuelos, por_tipo, aeropuertos, fpms, estrellas = {}, {}, {}, set(), [], []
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
        fpm = _num_seguro(v.get("landing_fpm"))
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
        por_aero_vuelos.setdefault(d.get("aerolinea") or "?", []).append(v)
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
        a["reputacion"] = _calcular_reputacion(por_aero_vuelos.get(a["slug"] or "?", []))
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
                      "desviado": bool(d.get("desviado")), "evento": d.get("evento"),
                      "estrellas": (v.get("cabina") or {}).get("estrellas"),
                      "nota": (v.get("cabina") or {}).get("nota")})

    return {"totales": tot, "racha_a_tiempo": racha, "rango": rango(tot["horas"]),
            "reputacion": _calcular_reputacion(vuelos),
            "aerolineas": aerolineas, "aviones": aviones, "ultimos": lista,
            "desde": vuelos[0].get("end_time") if vuelos else None}
