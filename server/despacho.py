"""Despacho de aerolínea (Etapa A del plan de cabina): "soy piloto de X y estoy en Y".

La app te asigna el viaje del día desde donde estás, por la red de esa aerolínea y con un
avión que tienes en tu flota (server/flota.py). Al aterrizar en el destino, el tramo
queda hecho, esa ciudad pasa a ser tu posición y sigue el próximo.

Cero carga para el sim: todo esto es de la app; no le pide nada al simulador. Cargar el
avión y la librea lo sigue haciendo el usuario en MSFS (la app solo le dice cuál).

Partes:
  - reglas avión ↔ ruta (A5): `puede_volar`
  - generador con semilla (A6): `generar_viaje`
  - estado guardado en data/despacho.json (A7): `cargar`, `guardar`, `asignar`, `registrar_vuelo`
  - hora programada y puntualidad (A10): `std`/`sta` en el viaje, `a_tiempo` al terminar

Las funciones que deciden (puede_volar, generar_viaje, asignar, al_archivar) son puras:
reciben todo y devuelven el resultado, así se prueban sin MSFS ni archivos.
"""

import glob
import json
import math
import os
import random
import threading

from .core import DATA_DIR
from .flota import AEROLINEAS, TIPOS, leer as leer_flota, nombre_aerolinea, resumen as resumen_flota
from .geo import _haversine_nm

DATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos")
ESTADO_FILE = os.path.join(DATA_DIR, "despacho.json")
FLOTA_FILE = os.path.join(DATA_DIR, "flota.txt")

# Un solo hilo a la vez toca data/despacho.json (Flask atiende pedidos en paralelo y el
# archivo de vuelos también lo actualiza al terminar). Se muta in situ: no se reasigna.
lock_despacho = threading.Lock()

LIMITE_CAMBIOS = 1        # cuántas veces por día se puede pedir otro viaje
TRAMOS_POR_DIA = 3
MARGEN_A_TIEMPO_MIN = 15
# Tope de vuelo por día (suma de bloques): sin esto un 787 armaba tres tramos de 3-4 h
# (13 h). El primer tramo entra siempre, aunque solo él ya lo pase (Bogotá-Madrid).
MAX_BLOQUE_DIA_MIN = 600  # criterio de las aerolíneas: llegar hasta 15 min tarde es "a tiempo"


class DespachoError(Exception):
    """Algo que el usuario tiene que saber ("no tienes aviones de Satena")."""


# ---------------------------------------------------------------------------
# Datos fijos: redes y aeropuertos de las redes
# ---------------------------------------------------------------------------

def _cargar_redes():
    redes = {}
    for ruta in glob.glob(os.path.join(DATOS, "redes", "*.json")):
        with open(ruta, encoding="utf-8") as f:
            r = json.load(f)
        redes[r["aerolinea"]] = r
    return redes


def _cargar_aeropuertos():
    with open(os.path.join(DATOS, "aeropuertos_redes.json"), encoding="utf-8") as f:
        return json.load(f)


with open(os.path.join(DATOS, "carga.json"), encoding="utf-8") as _f:
    CARGA = json.load(_f)      # vuelos de carga (Fase 5): qué lleva cada tramo
REDES = _cargar_redes()
AEROPUERTOS = _cargar_aeropuertos()


def indice_nav(nav_airports):
    """{ICAO: aeropuerto} de NAV["airports"], para no recorrer 70 000 en cada búsqueda."""
    return {a["icao"].upper(): a for a in nav_airports or ()}


def aeropuerto(icao, nav_indice=None):
    """Datos de un aeropuerto: primero los de las redes (fijos, en el repo); si no está,
    de la base completa de la app (`indice_nav(NAV["airports"])`). None si no existe."""
    icao = (icao or "").strip().upper()
    a = AEROPUERTOS.get(icao)
    if a:
        return dict(a, icao=icao)
    x = (nav_indice or {}).get(icao)
    if x:
        return {"icao": icao, "nombre": x["name"], "ciudad": x.get("city", ""),
                "lat": x["lat"], "lon": x["lon"], "tipo": x.get("type"), "pais": x.get("pais") or "",
                "pista_max_m": max([r.get("len_m", 0) for r in x.get("runways", [])] or [0])}
    return None


def destinos_red(slug, icao):
    """{destino: peso} que la red de la aerolínea vuela desde `icao` (las rutas valen en
    los dos sentidos). Vacío si la aerolínea no tiene red o no opera ahí."""
    red = REDES.get(slug)
    if not red:
        return {}
    out = {}
    for base, destinos in red["bases"].items():
        if base == icao:
            for d, w in destinos.items():
                out[d] = max(out.get(d, 0), w)
        elif icao in destinos:
            out[base] = max(out.get(base, 0), destinos[icao])
    out.pop(icao, None)
    return out


def destinos_respaldo(icao, nav_airports):
    """Para aerolíneas sin red cargada: aeropuertos grandes y medianos de la misma región
    ICAO (las dos primeras letras: SK = Colombia). Las reglas del avión filtran después."""
    pref = (icao or "")[:2].upper()
    out = {}
    for a in nav_airports or ():
        if a["icao"][:2].upper() == pref and a["icao"].upper() != icao and len(a["icao"]) == 4:
            if a.get("type") == "large_airport":
                out[a["icao"]] = 2
            elif a.get("type") == "medium_airport":
                out[a["icao"]] = 1
    return out


def bases(slug):
    red = REDES.get(slug)
    return list(red["bases"]) if red else []


# ---------------------------------------------------------------------------
# Reglas avión ↔ ruta (A5)
# ---------------------------------------------------------------------------

def puede_volar(tipo, origen, destino):
    """(True, None) o (False, motivo). `origen`/`destino` son dicts de `aeropuerto()`."""
    t = TIPOS.get(tipo)
    if not t:
        return False, "tipo de avión desconocido"
    if not origen or not destino:
        return False, "aeropuerto desconocido"
    d = _haversine_nm(origen["lat"], origen["lon"], destino["lat"], destino["lon"])
    if d > t["alcance_nm"]:
        return False, "fuera del alcance del %s (%d NM)" % (t["nombre"], round(d))
    if d < t["min_nm"]:
        return False, "muy corto para un %s (%d NM)" % (t["nombre"], round(d))
    for ap in (origen, destino):
        pista = ap.get("pista_max_m") or 0
        if pista and pista < t["pista_m"]:
            return False, "pista corta en %s (%d m)" % (ap["icao"], pista)
    return True, None


def distancia_nm(a, b):
    return _haversine_nm(a["lat"], a["lon"], b["lat"], b["lon"])


def bloque_min(dist_nm, tipo):
    """Tiempo de bloque (calzos a calzos), redondeado a 5 min: crucero + rodajes,
    ascenso y descenso. Aproximado, para el horario."""
    t = TIPOS[tipo]
    extra = 20 if t["categoria"] == "turbohelice" else 25
    return int(math.ceil((dist_nm / t["crucero_kt"] * 60 + extra) / 5.0) * 5)


def escala_min(slug, tipo):
    """Tiempo en tierra entre tramos."""
    estilo = AEROLINEAS.get(slug, {}).get("estilo")
    if TIPOS[tipo]["categoria"] == "widebody":
        return 90
    return 30 if estilo == "bajo_costo" or TIPOS[tipo]["categoria"] == "turbohelice" else 40


# ---------------------------------------------------------------------------
# Generador del viaje del día (A6)
# ---------------------------------------------------------------------------

def _elegir(rnd, pesos):
    """Elige una clave de {clave: peso} con probabilidad proporcional al peso."""
    claves = sorted(pesos)
    total = sum(pesos[k] for k in claves)
    x = rnd.uniform(0, total)
    for k in claves:
        x -= pesos[k]
        if x <= 0:
            return k
    return claves[-1]


def _redondear5(seg):
    return int(math.ceil(seg / 300.0) * 300)


ALCANCES = (None, "nacional", "internacional")
_ALCANCE_TXT = {"nacional": "nacionales", "internacional": "internacionales"}


def _pais(ap):
    """País de un aeropuerto; sin dato, la región ICAO (SK = Colombia), que casi siempre es lo mismo."""
    return (ap or {}).get("pais") or (ap or {}).get("icao", "")[:2]


def generar_viaje(slug, posicion, flota, semilla, minutos=None, tramos=TRAMOS_POR_DIA,
                  hora_sim=None, buscar_ap=aeropuerto, respaldo=None, alcance=None):
    """Arma el viaje del día. Devuelve un dict; si no se puede, DespachoError con el motivo.

    flota:     resumen de server/flota.resumen() ({slug: {"nombre", "tipos": {ICAO: [libreas]}}})
    minutos:   tiempo disponible (bloques + escalas); None = sin límite.
    hora_sim:  hora local del sim en segundos desde medianoche, para el horario.
    respaldo:  función icao -> {destino: peso} para aerolíneas sin red.
    alcance:   None (todos), "nacional" (todos los tramos en el país de salida) o
               "internacional" (el primer tramo sale del país; los demás, libres).
    Misma semilla (y mismos datos) = mismo viaje."""
    rnd = random.Random(semilla)
    posicion = (posicion or "").strip().upper()
    mia = flota.get(slug)
    if not mia or not mia["tipos"]:
        raise DespachoError("No tienes aviones de %s en tu flota." % nombre_aerolinea(slug))
    origen = buscar_ap(posicion)
    if not origen:
        raise DespachoError("No conozco el aeropuerto %s." % (posicion or "(vacío)"))

    def destinos(icao):
        if slug in REDES:
            return destinos_red(slug, icao)
        return respaldo(icao) if respaldo else {}

    pais_salida = _pais(origen)

    def vale(i, dap):
        if alcance == "nacional":
            return _pais(dap) == pais_salida
        if alcance == "internacional" and i == 0:
            return _pais(dap) != pais_salida
        return True

    def opciones(tipo, icao, disponible, i=0):
        ap = buscar_ap(icao)
        out = {}
        for d, w in destinos(icao).items():
            dap = buscar_ap(d)
            if not dap or not vale(i, dap):
                continue
            ok, _ = puede_volar(tipo, ap, dap)
            if ok and (disponible is None or bloque_min(distancia_nm(ap, dap), tipo) <= disponible):
                out[d] = w
        return out

    # Qué avión: uno de tus tipos que tenga al menos un vuelo desde acá.
    candidatos = {t: len(opciones(t, posicion, minutos)) for t in sorted(mia["tipos"]) if t in TIPOS}
    candidatos = {t: n for t, n in candidatos.items() if n}
    if not candidatos:
        if not destinos(posicion):
            cerca = ", ".join(bases(slug)) or "—"
            raise DespachoError("%s no opera desde %s. Sus bases: %s."
                                % (nombre_aerolinea(slug), posicion, cerca))
        if alcance:
            raise DespachoError("No hay vuelos %s de %s desde %s%s."
                                % (_ALCANCE_TXT[alcance], nombre_aerolinea(slug), posicion,
                                   " que quepan en %d min" % minutos if minutos is not None else ""))
        if minutos is not None:
            raise DespachoError("No hay vuelos de %s desde %s que quepan en %d min."
                                % (nombre_aerolinea(slug), posicion, minutos))
        raise DespachoError("Ninguno de tus aviones de %s puede volar desde %s (alcance o pista)."
                            % (nombre_aerolinea(slug), posicion))
    tipo = _elegir(rnd, candidatos)
    libreas = mia["tipos"].get(tipo) or []
    librea = rnd.choice(libreas) if libreas else ""

    codigo = AEROLINEAS.get(slug, {}).get("codigo") or slug[:2].upper()
    numero = rnd.randrange(100, 9800, 2)  # par: los tramos siguientes suman de a uno
    base_set = set(bases(slug))
    hora = None if hora_sim is None else _redondear5(hora_sim + 45 * 60)
    disponible = minutos
    volado = 0
    actual, anterior = posicion, None
    lista = []
    for i in range(tramos):
        ops = opciones(tipo, actual, disponible, i)
        if not ops:
            break
        pesos = {}
        for d, w in ops.items():
            p = float(w)
            if d == anterior:
                p *= 0.5   # ida y vuelta es común, pero no siempre
            if i == tramos - 1 and d in base_set:
                p *= 2     # el día suele terminar en una base
            pesos[d] = p
        dest = _elegir(rnd, pesos)
        a, b = buscar_ap(actual), buscar_ap(dest)
        dist = distancia_nm(a, b)
        blq = bloque_min(dist, tipo)
        if lista and volado + blq > MAX_BLOQUE_DIA_MIN:
            break
        volado += blq
        tramo = {
            "vuelo": "%s %d" % (codigo, numero + i),
            "origen": actual, "destino": dest,
            "origen_nombre": a.get("ciudad") or a.get("nombre"),
            "destino_nombre": b.get("ciudad") or b.get("nombre"),
            "destino_lat": b["lat"], "destino_lon": b["lon"],
            "dist_nm": round(dist), "bloque_min": blq,
            "std": hora, "sta": None if hora is None else (hora + blq * 60) % 86400,
            "estado": "pendiente",
        }
        if AEROLINEAS.get(slug, {}).get("estilo") == "carga":
            c = rnd.choice(CARGA["tipos"])
            lo, hi = CARGA["toneladas"].get(TIPOS[tipo]["categoria"], [5, 15])
            tramo["carga"] = {"tipo": c["id"], "nombre": c["es"], "nombre_en": c["en"],
                              "kg": int(round(rnd.uniform(lo, hi) * 10)) * 100,
                              "fragil": c["fragil"], "perecedero": c["perecedero"]}
        lista.append(tramo)
        if disponible is not None:
            disponible -= blq + escala_min(slug, tipo)
            if disponible <= 0:
                break
        if hora is not None:
            hora = _redondear5(hora + (blq + escala_min(slug, tipo)) * 60) % 86400
        anterior, actual = actual, dest
    return {
        "aerolinea": slug, "aerolinea_nombre": nombre_aerolinea(slug, mia.get("nombre")),
        "tipo": tipo, "tipo_nombre": TIPOS[tipo]["nombre"], "librea": librea,
        "semilla": semilla, "tramos": lista, "sin_red": slug not in REDES, "alcance": alcance,
    }


# ---------------------------------------------------------------------------
# Estado guardado y rotación (A7) + puntualidad (A10)
# ---------------------------------------------------------------------------

def estado_vacio():
    return {"version": 1, "aerolinea": None, "posicion": None, "viaje": None, "tramo": 0,
            "dia": None, "cambios_usados": 0, "limite_cambios": LIMITE_CAMBIOS, "completados": []}


def cargar(ruta=None):
    # Las rutas se leen al llamar (no como valor por defecto): así las pruebas pueden
    # apuntar ESTADO_FILE / FLOTA_FILE a una carpeta temporal y nunca tocar data/.
    ruta = ruta or ESTADO_FILE
    try:
        with open(ruta, encoding="utf-8") as f:
            est = json.load(f)
        base = estado_vacio()
        base.update(est)
        return base
    except (OSError, ValueError):
        return estado_vacio()


def guardar(est, ruta=None):
    ruta = ruta or ESTADO_FILE
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(est, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def viaje_activo(est):
    v = est.get("viaje")
    return bool(v) and est.get("tramo", 0) < len(v["tramos"])


def asignar(est, slug, posicion, flota, hoy, semilla, minutos=None, hora_sim=None,
            buscar_ap=aeropuerto, respaldo=None, alcance=None):
    """Pide un viaje nuevo. Si hay uno a medias, cuenta como "cambio" (LIMITE_CAMBIOS por
    día). Devuelve el estado nuevo (no lo guarda); DespachoError si no se puede."""
    est = dict(est)
    if est.get("dia") != hoy:
        est["dia"], est["cambios_usados"] = hoy, 0
    cambio = viaje_activo(est)
    if cambio and est.get("cambios_usados", 0) >= est.get("limite_cambios", LIMITE_CAMBIOS):
        raise DespachoError("Ya usaste el cambio de hoy: termina el viaje que tienes "
                            "(o cancélalo).")
    if alcance not in ALCANCES:
        raise DespachoError("Alcance desconocido: %s." % alcance)
    viaje = generar_viaje(slug, posicion, flota, semilla, minutos=minutos, hora_sim=hora_sim,
                          buscar_ap=buscar_ap, respaldo=respaldo, alcance=alcance)
    if not viaje["tramos"]:
        raise DespachoError("No salió ningún tramo desde %s." % posicion)
    if cambio:
        est["cambios_usados"] = est.get("cambios_usados", 0) + 1
    est.update(aerolinea=slug, posicion=viaje["tramos"][0]["origen"], viaje=viaje, tramo=0)
    return est


def cancelar(est):
    est = dict(est)
    est["viaje"], est["tramo"] = None, 0
    return est


def _icao_valido(cod):
    s = (cod or "").strip().upper()
    return s if (3 <= len(s) <= 4 and s.isalnum()) else None


def _info_ap(icao, buscar_ap):
    ap = buscar_ap(icao) if buscar_ap else None
    if ap:
        return {
            "icao": ap.get("icao") or icao,
            "nombre": ap.get("ciudad") or ap.get("city") or ap.get("nombre") or ap.get("name") or icao,
            "lat": ap.get("lat"),
            "lon": ap.get("lon"),
        }
    return {"icao": icao, "nombre": icao, "lat": None, "lon": None}


def sincronizar_msfs_auto(est, plan_msfs, estado_sim=None, buscar_ap=aeropuerto):
    """Regla determinista de prioridad de ruta (MSFS vs. Despacho):
      - Prioridad 1: plan activo en MSFS con from_icao != to_icao válidos.
        * En tierra (o sin viaje activo): crea o reemplaza el viaje con origen_fuente='msfs_auto'.
        * En vuelo (on_ground=False) con mismo origen: actualiza solo destino/ETA (desvío FMC)
          sin reiniciar el viaje ni los pasajeros.
      - Prioridad 2/3: sin plan válido en MSFS, mantiene despacho manual o vuelo libre sin destino fijo.
    Devuelve (est_nuevo, accion) donde accion ∈ {'sin_cambio','creado','reemplazado','actualizado_destino'}."""
    est = json.loads(json.dumps(est or {}))
    estado_sim = estado_sim or {}
    plan = plan_msfs or {}
    orig = _icao_valido(plan.get("from_icao") or plan.get("departure"))
    dest = _icao_valido(plan.get("to_icao") or plan.get("destination"))
    if not orig or not dest or _mismo_aeropuerto(orig, dest):
        return est, "sin_cambio"

    activo = viaje_activo(est)
    tramo_act = est["viaje"]["tramos"][est.get("tramo", 0)] if activo else None
    if activo and _mismo_aeropuerto(tramo_act.get("origen"), orig) and _mismo_aeropuerto(tramo_act.get("destino"), dest):
        return est, "sin_cambio"

    # Protección: si hay un desvío de emergencia activo, un .PLN viejo con el destino original
    # (o en vuelo) no debe revertir el desvío.
    en_tierra = estado_sim.get("on_ground")
    if activo and tramo_act.get("desvio_emergencia"):
        if en_tierra is False or _mismo_aeropuerto(tramo_act.get("destino_original"), dest):
            return est, "sin_cambio"

    # Protección: si el viaje ya terminó en el destino y el .PLN sigue en disco con la misma ruta
    # mientras el avión está en tierra, no recrear un viaje fantasma que borre la reseña/memoria.
    if not activo and en_tierra is not False:
        ult_tramo = ((est.get("viaje") or {}).get("tramos") or [None])[-1]
        if ult_tramo and ult_tramo.get("estado") in ("hecho", "desviado") \
                and _mismo_aeropuerto(ult_tramo.get("origen"), orig) \
                and (_mismo_aeropuerto(ult_tramo.get("destino"), dest) or _mismo_aeropuerto(ult_tramo.get("destino_original"), dest)):
            return est, "sin_cambio"

    ap_o = _info_ap(orig, buscar_ap)
    ap_d = _info_ap(dest, buscar_ap)
    if ap_d["lat"] is None and plan.get("dest_lat") is not None:
        ap_d["lat"], ap_d["lon"] = plan.get("dest_lat"), plan.get("dest_lon")

    # Cambio de destino en vuelo (desvío / reprogramación en FMC) con mismo origen:
    # actualiza solo el destino y coordenadas sin borrar el viaje ni la memoria de cabina.
    if activo and en_tierra is False and _mismo_aeropuerto(tramo_act.get("origen"), orig):
        tramo_act["destino"] = dest
        tramo_act["destino_nombre"] = ap_d["nombre"]
        tramo_act["destino_lat"] = ap_d["lat"]
        tramo_act["destino_lon"] = ap_d["lon"]
        if ap_o["lat"] is not None and ap_d["lat"] is not None:
            tramo_act["nm"] = round(_haversine_nm(ap_o["lat"], ap_o["lon"], ap_d["lat"], ap_d["lon"]))
        return est, "actualizado_destino"

    # Detección automática de aerolínea y callsign
    from server import flota
    atc_air = (estado_sim.get("atc_airline") or "").strip()
    atc_num = (estado_sim.get("atc_flight_number") or "").strip()
    atc_id = (estado_sim.get("atc_id") or "").strip()
    titulo = (estado_sim.get("aircraft") or "").strip()
    slug = flota.identificar(atc_air, titulo)
    if slug:
        aero_nombre = flota.nombre_aerolinea(slug)
        cod = (flota.AEROLINEAS.get(slug) or {}).get("codigo") or ""
    else:
        aero_nombre = atc_air or atc_id or "Vuelo libre"
        cod = ""
    callsign = ((cod + atc_num) if (cod and atc_num) else (atc_air + " " + atc_num).strip() or atc_id or (cod + "101" if cod else "MSFS"))
    tipo = flota.normalizar_tipo(estado_sim.get("ac_icao") or "", titulo)
    nm = round(_haversine_nm(ap_o["lat"], ap_o["lon"], ap_d["lat"], ap_d["lon"])) if (ap_o["lat"] is not None and ap_d["lat"] is not None) else None
    sta = None
    loc = estado_sim.get("local_time")
    if loc is not None and nm:
        sta = int((float(loc) + (nm / 420.0 * 3600.0 + 900.0)) % 86400)

    tramo_nuevo = {
        "vuelo": callsign,
        "origen": orig,
        "origen_nombre": ap_o["nombre"],
        "destino": dest,
        "destino_nombre": ap_d["nombre"],
        "destino_lat": ap_d["lat"],
        "destino_lon": ap_d["lon"],
        "nm": nm,
        "sta": sta,
        "estado": "pendiente",
    }
    viaje_nuevo = {
        "aerolinea": slug,
        "aerolinea_nombre": aero_nombre,
        "tipo": tipo,
        "aeronave": titulo or tipo,
        "callsign": callsign,
        "origen_fuente": "msfs_auto",
        "tramos": [tramo_nuevo],
    }
    accion = "reemplazado" if activo else "creado"
    est.update(aerolinea=slug, posicion=orig, viaje=viaje_nuevo, tramo=0)
    return est, accion


def _dif_reloj_min(a, b):
    """a − b en minutos, sobre un reloj de 24 h (23:50 → 00:10 son +20, no −1420)."""
    d = (a - b) % 86400
    if d > 43200:
        d -= 86400
    return round(d / 60.0)


def _mismo_aeropuerto(a, b):
    if not a or not b:
        return False
    a, b = a.upper(), b.upper()
    alias = lambda x: {x, (AEROPUERTOS.get(x) or {}).get("ident_ourairports", x)}  # noqa: E731
    return bool(alias(a) & alias(b))


def al_archivar(est, vuelo):
    """Un vuelo terminó (entrada del historial, ver flight_store.archive_flight_to_history).
    Si es el tramo que tocaba, lo marca hecho, mueve la posición y calcula la puntualidad.
    Devuelve (estado nuevo, info para guardar en el vuelo) o (est, None) si no tiene que ver.

    Un vuelo que sale de otro lado (paseo, prueba) no toca el viaje. Uno que sale del
    origen del tramo pero llega a otro aeropuerto es un desvío: la posición pasa a ser
    donde aterrizaste y el resto del viaje se cancela."""
    if not viaje_activo(est):
        return est, None
    est = json.loads(json.dumps(est))  # copia profunda: no tocar el original
    v = est["viaje"]
    i = est["tramo"]
    t = v["tramos"][i]
    if not _mismo_aeropuerto(vuelo.get("from_icao"), t["origen"]):
        return est, None
    llego = _mismo_aeropuerto(vuelo.get("to_icao"), t["destino"])
    fue_desvio = (not llego) or bool(t.get("desvio_emergencia"))
    retraso = a_tiempo = None
    despegue = vuelo.get("takeoff_sim_local")
    if t.get("sta") is not None and despegue is not None and vuelo.get("flight_min") is not None:
        llegada = (despegue + vuelo["flight_min"] * 60) % 86400
        retraso = _dif_reloj_min(llegada, t["sta"])
        a_tiempo = retraso <= MARGEN_A_TIEMPO_MIN
    info = {"aerolinea": v["aerolinea"], "aerolinea_nombre": v["aerolinea_nombre"],
            "tipo": v.get("tipo"),   # para las horas por avión de la hoja de servicio
            "vuelo": t["vuelo"], "tramo": "%d/%d" % (i + 1, len(v["tramos"])),
            "origen_fuente": v.get("origen_fuente", "despacho"),
            "callsign": v.get("callsign") or t["vuelo"],
            "aeronave": v.get("aeronave") or vuelo.get("avion"),
            "a_tiempo": a_tiempo, "retraso_min": retraso, "desviado": fue_desvio}
    if t.get("destino_original"):
        info["destino_original"] = t["destino_original"]
    t["estado"] = "desviado" if fue_desvio else "hecho"
    t["retraso_min"], t["a_tiempo"] = retraso, a_tiempo
    est["completados"] = (est.get("completados") or [])[-199:] + [dict(
        info, origen=t["origen"], destino=vuelo.get("to_icao") or t["destino"],
        fpm=vuelo.get("landing_fpm"), id=vuelo.get("id"))]
    if llego:
        est["posicion"] = t["destino"]
        est["tramo"] = i + 1
    else:
        est["posicion"] = vuelo.get("to_icao") or est.get("posicion")
        for resto in v["tramos"][i + 1:]:
            resto["estado"] = "cancelado"
        est["tramo"] = len(v["tramos"])
    return est, info


def registrar_vuelo(vuelo, ruta=None):
    """Lo llama el historial al archivar un vuelo. Nunca rompe el guardado del vuelo."""
    try:
        with lock_despacho:
            est, info = al_archivar(cargar(ruta), vuelo)
            if info is not None:
                guardar(est, ruta)
            return info
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Flota (se relee solo si el archivo cambió)
# ---------------------------------------------------------------------------
_cache_flota = {"mtime": None, "datos": None}


def flota_actual(ruta=None):
    """(resumen, errores, existe). Resumen como server/flota.resumen()."""
    ruta = ruta or FLOTA_FILE
    try:
        mtime = os.path.getmtime(ruta)
    except OSError:
        return {}, [], False
    if _cache_flota["mtime"] != (ruta, mtime):
        entradas, errores = leer_flota(ruta)
        _cache_flota["mtime"], _cache_flota["datos"] = (ruta, mtime), (resumen_flota(entradas), errores)
    resumen, errores = _cache_flota["datos"]
    return resumen, errores, True
