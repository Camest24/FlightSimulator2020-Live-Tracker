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
import time
import zlib

from . import archivos
from . import husos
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
MODOS_JORNADA = ("vuelo_rapido", "dia_normal")
ETAPAS_TURNAROUND = ("llegada_cerrada", "desembarque", "carga_y_pesos", "embarque", "listo_despacho")
MARGEN_A_TIEMPO_MIN = 15

_PERFIL_COMBUSTIBLE_CAT = {
    "turbohelice": {"kg_por_nm": 2.6, "reserva_kg": 650, "max_kg": 5000, "vacio_kg": 13500},
    "regional": {"kg_por_nm": 4.5, "reserva_kg": 1200, "max_kg": 13000, "vacio_kg": 22000},
    "narrowbody": {"kg_por_nm": 5.8, "reserva_kg": 2200, "max_kg": 24000, "vacio_kg": 42500},
    "widebody": {"kg_por_nm": 11.5, "reserva_kg": 6500, "max_kg": 105000, "vacio_kg": 120000},
}


def calcular_combustible_y_pesos(tipo_avion, dist_nm, total_pasajeros, estado_sim=None,
                                 combustible_objetivo_override=None):
    """Calcula combustible objetivo, delta y peso estimado para turnaround.
    Nunca disfraza valores estimados como lectura SimConnect: marca `estimado=True` si aplica."""
    est = estado_sim or {}
    _, t_info = _tipo_avion_info(tipo_avion)
    cat = (t_info or {}).get("categoria") or "narrowbody"
    perf = _PERFIL_COMBUSTIBLE_CAT.get(cat, _PERFIL_COMBUSTIBLE_CAT["narrowbody"])

    # Combustible actual desde telemetría (fuel_gal * 3.04 kg/gal Jet-A1) o None si no disponible
    comb_actual = None
    fuel_gal = est.get("fuel_gal")
    if fuel_gal is not None:
        try:
            fg = float(fuel_gal)
            if math.isfinite(fg) and fg >= 0:
                comb_actual = round(fg * 3.04)
        except (TypeError, ValueError):
            comb_actual = None

    dist_valida = None
    if dist_nm is not None:
        try:
            dn = float(dist_nm)
            if math.isfinite(dn) and dn > 0:
                dist_valida = dn
        except (TypeError, ValueError):
            dist_valida = None

    calc_obj = round(min(perf["max_kg"], max(perf["reserva_kg"], (dist_valida or 150.0) * perf["kg_por_nm"] + perf["reserva_kg"])))
    estimado = (comb_actual is None) or (dist_valida is None) or (combustible_objetivo_override is None)

    if combustible_objetivo_override is not None:
        try:
            ov = round(float(combustible_objetivo_override))
        except (TypeError, ValueError):
            raise DespachoError("Combustible objetivo inválido.")
        if ov < perf["reserva_kg"] or ov > perf["max_kg"]:
            raise DespachoError(
                f"Combustible fuera de límites seguros ({perf['reserva_kg']}–{perf['max_kg']} kg)."
            )
        comb_obj = ov
    else:
        comb_obj = calc_obj

    delta = round(comb_obj - comb_actual) if comb_actual is not None else None
    pax_n = max(0, int(total_pasajeros or 0))
    peso_est = round(perf["vacio_kg"] + pax_n * 100 + comb_obj)
    return {
        "combustible_actual_kg": comb_actual,
        "combustible_objetivo_kg": comb_obj,
        "delta_combustible_kg": delta,
        "combustible_min_kg": perf["reserva_kg"],
        "combustible_max_kg": perf["max_kg"],
        "peso_estimado_kg": peso_est,
        "estimado": bool(estimado),
    }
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

# ---------------------------------------------------------------------------
# Catálogo real de rutas colombianas (rutas_colombia_2026.txt) e índices
# ---------------------------------------------------------------------------
RUTAS_COLOMBIA_FILE = os.path.join(DATOS, "rutas_colombia_2026.txt")
TIPOS_RUTA_VALIDOS = (
    "domestica_troncal",
    "domestica_regional",
    "internacional_corta",
    "internacional_media",
    "internacional_larga",
)
AEROLINEA_ICAO_A_SLUG = {
    "AVA": "avianca",
    "ARE": "latam",
    "RPB": "wingo",
    "JEC": "jetsmart",
    "CMP": "copa",
    "EFY": "clic",
    "NSE": "satena",
}
AEROLINEA_IATA_A_ICAO = {
    "AV": "AVA",
    "LA": "ARE",
    "P5": "RPB",
    "JA": "JEC",
    "CM": "CMP",
    "VE": "EFY",
    "9R": "NSE",
}
SLUG_A_AEROLINEA_ICAO = {v: k for k, v in AEROLINEA_ICAO_A_SLUG.items()}
_EQUIPO_ALIAS = {"ERJ145": "E145", "AT45": "AT46"}
_RUTAS_CO_CACHE = {}


def resolver_slug(valor, resumen):
    """Slug de la flota a partir de lo que mande la página: slug, ICAO/IATA o nombre. Es el
    único lugar que traduce: el Hub hablaba en ICAO y el despacho en slug. Si no se reconoce,
    devuelve lo mismo que llegó y el despacho da su error de siempre."""
    v = str(valor or "").strip()
    if v in resumen:
        return v
    bajo = v.lower().replace(" ", "_").replace("-", "_")
    if bajo in resumen:
        return bajo
    por_icao = AEROLINEA_ICAO_A_SLUG.get(_normalizar_aerolinea_icao(v) or "")
    if por_icao in resumen:
        return por_icao
    for slug, d in resumen.items():
        if (d.get("nombre") or "").strip().lower() == v.lower():
            return slug
    return por_icao or v


# Mismo avión con otro motor: el Hub ofrece "A320" y la flota puede tener solo el neo.
_MISMA_FAMILIA = ({"A320", "A20N"}, {"A321", "A21N"}, {"B738", "B38M"})


def tipo_en_flota(tipo, tipos):
    """El tipo pedido, o su hermano de familia si es el que hay; None si no hay ninguno."""
    if tipo in tipos:
        return tipo
    for familia in _MISMA_FAMILIA:
        if tipo in familia:
            return next((t for t in sorted(familia) if t in tipos), None)
    return None


def _normalizar_aerolinea_icao(aerolinea_o_slug):
    v = str(aerolinea_o_slug or "").strip()
    if not v:
        return ""
    up = v.upper()
    if up in AEROLINEA_ICAO_A_SLUG:
        return up
    if up in AEROLINEA_IATA_A_ICAO:
        return AEROLINEA_IATA_A_ICAO[up]
    low = v.lower().replace(" ", "_")
    if low in SLUG_A_AEROLINEA_ICAO:
        return SLUG_A_AEROLINEA_ICAO[low]
    # Alias frecuentes (ej. copa_airlines -> CMP, latam_colombia -> ARE)
    for slug_k, icao_v in SLUG_A_AEROLINEA_ICAO.items():
        if low.startswith(slug_k + "_"):
            return icao_v
    return up if len(up) == 3 and up.isalpha() else ""


def _tipo_avion_info(tipo):
    t = str(tipo or "").strip().upper()
    t = _EQUIPO_ALIAS.get(t, t)
    return t, TIPOS.get(t)


def cargar_rutas_colombia(ruta_archivo=None, recargar=False):
    """Carga, valida e indexa `rutas_colombia_2026.txt` en memoria (cacheado por ruta).
    Formato: AEROLINEA_ICAO|ORIGEN_ICAO|DESTINO_ICAO|EQUIPO_TYPICO|TIPO_RUTA."""
    archivo = ruta_archivo or RUTAS_COLOMBIA_FILE
    if not recargar and archivo in _RUTAS_CO_CACHE:
        return _RUTAS_CO_CACHE[archivo]
    rutas = []
    por_aero_orig = {}
    por_orig_dest = {}
    por_aero = {}
    errores = []
    if archivo and os.path.isfile(archivo):
        with open(archivo, encoding="utf-8") as f:
            for num_linea, raw in enumerate(f, 1):
                linea = raw.strip()
                if not linea or linea.startswith("#"):
                    continue
                partes = [p.strip() for p in linea.split("|")]
                if len(partes) != 5:
                    errores.append((num_linea, "se esperaban 5 campos"))
                    continue
                aero, orig, dest, equipo, tipo_ruta = partes
                if (len(aero) != 3 or not aero.isalpha() or aero != aero.upper()
                        or len(orig) != 4 or not orig.isalnum() or orig != orig.upper()
                        or len(dest) != 4 or not dest.isalnum() or dest != dest.upper()
                        or not equipo or tipo_ruta not in TIPOS_RUTA_VALIDOS):
                    errores.append((num_linea, f"fila inválida: {linea}"))
                    continue
                item = {
                    "aerolinea": aero,
                    "origen": orig,
                    "destino": dest,
                    "equipo": equipo.upper(),
                    "tipo_ruta": tipo_ruta,
                }
                rutas.append(item)
                por_aero_orig.setdefault((aero, orig), []).append(item)
                por_orig_dest.setdefault((orig, dest), []).append(item)
                por_aero.setdefault(aero, []).append(item)
    res = {
        "rutas": rutas,
        "por_aerolinea_origen": por_aero_orig,
        "por_origen_destino": por_orig_dest,
        "por_aerolinea": por_aero,
        "errores": errores,
    }
    _RUTAS_CO_CACHE[archivo] = res
    return res


def _es_ruta_excluida_auto(orig, dest):
    return {orig, dest} == {"SKBO", "LEMD"}


def rutas_red_aerolinea(aerolinea_o_slug, buscar_ap=None, ruta_archivo=None):
    """Devuelve aeropuertos únicos (con lat/lon reales) y pares `{origen_icao, destino_icao}`
    de una aerolínea usando `rutas_colombia_2026.txt` o `REDES` (sin inventar datos).
    Soporta ICAO (`AVA`), IATA (`AV`), slugs (`avianca`, `copa_airlines`) y espacios/minúsculas."""
    raw = str(aerolinea_o_slug or "").strip()
    if not raw:
        return None
    buscar_ap = buscar_ap or aeropuerto
    aero_icao = _normalizar_aerolinea_icao(raw)
    low = raw.lower().replace(" ", "_")
    slug = AEROLINEA_ICAO_A_SLUG.get(aero_icao) if aero_icao in AEROLINEA_ICAO_A_SLUG else low
    if slug not in AEROLINEAS:
        # Intenta emparejar por código IATA en flota.AEROLINEAS
        up = raw.upper()
        for s_k, info_a in AEROLINEAS.items():
            if not s_k.startswith("_") and (info_a.get("codigo") or "").upper() == up:
                slug = s_k
                break

    cat = cargar_rutas_colombia(ruta_archivo)
    filas = list(cat["por_aerolinea"].get(aero_icao, ())) if aero_icao else []

    pares = []
    vistos = set()
    conocida = bool(filas or slug in REDES or slug in AEROLINEAS)
    if filas:
        for r in filas:
            par = (r["origen"], r["destino"])
            if par not in vistos:
                vistos.add(par)
                pares.append({
                    "origen_icao": r["origen"],
                    "destino_icao": r["destino"],
                    "equipo": r["equipo"],
                    "tipo_ruta": r["tipo_ruta"],
                })
    elif slug in REDES:
        for base, dests in REDES[slug]["bases"].items():
            for d in dests:
                for o, dst in ((base, d), (d, base)):
                    if (o, dst) not in vistos:
                        vistos.add((o, dst))
                        pares.append({"origen_icao": o, "destino_icao": dst, "equipo": None, "tipo_ruta": None})
    elif not conocida:
        return {"encontrada": False}

    aps_map = {}
    rutas_validas = []
    for r in pares:
        o, d = r["origen_icao"], r["destino_icao"]
        for cod in (o, d):
            if cod not in aps_map:
                ap = buscar_ap(cod)
                if ap and ap.get("lat") is not None and ap.get("lon") is not None:
                    try:
                        lat_f, lon_f = float(ap["lat"]), float(ap["lon"])
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(lat_f) and math.isfinite(lon_f):
                        aps_map[cod] = {
                            "icao": cod,
                            "nombre": ap.get("ciudad") or ap.get("nombre") or cod,
                            "lat": lat_f,
                            "lon": lon_f,
                        }
        if o in aps_map and d in aps_map:
            rutas_validas.append(r)

    return {
        "ok": True,
        "encontrada": True,
        "sin_rutas": len(rutas_validas) == 0,
        "aerolinea_icao": aero_icao or (AEROLINEAS.get(slug, {}).get("codigo") or raw.upper()),
        "aerolinea_slug": slug if slug in AEROLINEAS else None,
        "aerolinea_nombre": nombre_aerolinea(slug) if slug in AEROLINEAS else raw.upper(),
        "aeropuertos": sorted(aps_map.values(), key=lambda x: x["icao"]),
        "rutas": rutas_validas,
    }


def _compatibilidad_avion_ruta(tipo, ap_orig, ap_dest, dist_nm=None):
    """Evalúa compatibilidad avión-pista y clase de aeronave (widebody/narrowbody/regional).
    Devuelve (ok, motivo_asignacion_o_None, detalle_o_None)."""
    t_cod, t_info = _tipo_avion_info(tipo)
    if not t_info:
        return True, None, None
    # 1. Validación de pista mínima real en origen y destino (si el dato de pista existe)
    for ap in (ap_orig, ap_dest):
        if not ap:
            continue
        pista = ap.get("pista_max_m") or 0
        if pista > 0 and pista < t_info["pista_m"]:
            return False, "incompatibilidad_pista", (
                f"Pista insuficiente en {ap.get('icao')} ({int(pista)} m < {t_info['pista_m']} m para {t_cod})."
            )
    # 2. Avión pesado/widebody no debe hacer saltos domésticos cortos (< 350 NM) como comercial normal
    if dist_nm is None and ap_orig and ap_dest:
        dist_nm = distancia_nm(ap_orig, ap_dest)
    if t_info.get("categoria") == "widebody" and dist_nm is not None:
        mismo_pais = (ap_orig and ap_dest and _pais(ap_orig) == _pais(ap_dest))
        if mismo_pais and dist_nm < 350.0:
            return False, "posicionamiento", (
                f"Tramo doméstico corto ({round(dist_nm)} NM) no comercial para widebody {t_cod}; requiere posicionamiento."
            )
    if dist_nm is not None and dist_nm > t_info["alcance_nm"]:
        return False, "posicionamiento", f"Fuera de alcance para {t_cod} ({round(dist_nm)} NM)."
    return True, None, None


def proponer_hub_compatible(aerolinea_o_slug, tipo_avion, desde_icao, buscar_ap=None, ruta_archivo=None):
    """Propone el aeropuerto hub más cercano compatible donde exista al menos una ruta real
    en `rutas_colombia_2026.txt` para la aerolínea y equipo indicados."""
    buscar_ap = buscar_ap or aeropuerto
    cat = cargar_rutas_colombia(ruta_archivo)
    aero = _normalizar_aerolinea_icao(aerolinea_o_slug)
    desde = (desde_icao or "").strip().upper()
    ap_desde = buscar_ap(desde) if desde else None
    t_cod, t_info = _tipo_avion_info(tipo_avion)
    if not t_info:
        return None
    pools = []
    if aero and aero in cat["por_aerolinea"]:
        pools.append(cat["por_aerolinea"][aero])
    pools.append(cat["rutas"])

    for pool in pools:
        candidatos = {}
        for r in pool:
            if _es_ruta_excluida_auto(r["origen"], r["destino"]):
                continue
            orig = r["origen"]
            if orig in candidatos:
                continue
            ap_o = buscar_ap(orig)
            ap_d = buscar_ap(r["destino"])
            if not ap_o or not ap_d:
                continue
            dist_r = distancia_nm(ap_o, ap_d)
            ok, _, _ = _compatibilidad_avion_ruta(t_cod, ap_o, ap_d, dist_nm=dist_r)
            if not ok:
                continue
            if t_info.get("categoria") == "widebody" and r["tipo_ruta"] not in ("internacional_media", "internacional_larga"):
                continue
            d_hub = round(distancia_nm(ap_desde, ap_o), 1) if (ap_desde and ap_o) else 9999.0
            candidatos[orig] = {
                "hub_icao": orig,
                "hub_nombre": ap_o.get("ciudad") or ap_o.get("nombre") or orig,
                "distancia_nm": d_hub if ap_desde else None,
                "ejemplo_destino": r["destino"],
                "equipo_tipico": r["equipo"],
                "tipo_ruta_catalogo": r["tipo_ruta"],
                "aerolinea": r["aerolinea"],
            }
        if candidatos:
            ordenados = sorted(candidatos.values(), key=lambda x: (x["distancia_nm"] if x["distancia_nm"] is not None else 9999.0, x["hub_icao"]))
            return ordenados[0]
    return None


def evaluar_asignacion_ruta(aerolinea_o_slug, tipo_avion, origen_icao, destino_icao,
                            buscar_ap=None, manual=False, ruta_archivo=None):
    """Evalúa asignación realista de una ruta contra `rutas_colombia_2026.txt` y metadatos reales
    de pista/alcance. Devuelve contrato completo con `motivo_asignacion`, `equipo_tipico`,
    `tipo_ruta_catalogo`, `hub_sugerido` (si incompatible) y `pack_audio_aerolinea`."""
    buscar_ap = buscar_ap or aeropuerto
    cat = cargar_rutas_colombia(ruta_archivo)
    aero = _normalizar_aerolinea_icao(aerolinea_o_slug)
    orig = (origen_icao or "").strip().upper()
    dest = (destino_icao or "").strip().upper()
    ap_o = buscar_ap(orig) if orig else None
    ap_d = buscar_ap(dest) if dest else None
    dist = round(distancia_nm(ap_o, ap_d), 1) if (ap_o and ap_d) else None

    coincidencias = cat["por_origen_destino"].get((orig, dest), [])
    exacta = next((r for r in coincidencias if aero and r["aerolinea"] == aero), None)
    en_colombia = orig.startswith("SK") or dest.startswith("SK")
    ref_cat = exacta or (coincidencias[0] if (coincidencias and en_colombia) else None)

    ok_comp, mot_incomp, detalle = _compatibilidad_avion_ruta(tipo_avion, ap_o, ap_d, dist_nm=dist)
    if not ok_comp:
        hub = proponer_hub_compatible(aero, tipo_avion, orig, buscar_ap=buscar_ap, ruta_archivo=ruta_archivo)
        return {
            "compatible": False,
            "motivo_asignacion": mot_incomp,
            "detalle": detalle,
            "equipo_tipico": ref_cat["equipo"] if ref_cat else None,
            "tipo_ruta_catalogo": ref_cat["tipo_ruta"] if ref_cat else None,
            "hub_sugerido": hub,
            "pack_audio_aerolinea": None,
        }

    if not manual and _es_ruta_excluida_auto(orig, dest):
        return {
            "compatible": False,
            "motivo_asignacion": "posicionamiento",
            "detalle": "Ruta SKBO-LEMD excluida de asignación automática salvo petición manual.",
            "equipo_tipico": None,
            "tipo_ruta_catalogo": None,
            "hub_sugerido": proponer_hub_compatible(aero, tipo_avion, orig, buscar_ap=buscar_ap, ruta_archivo=ruta_archivo),
            "pack_audio_aerolinea": None,
        }

    if exacta:
        motivo = "red_real_colombia"
    elif ref_cat and en_colombia:
        motivo = "prioridad_colombia"
    else:
        motivo = "fallback_general"
    return {
        "compatible": True,
        "motivo_asignacion": motivo,
        "detalle": None,
        "equipo_tipico": ref_cat["equipo"] if ref_cat else None,
        "tipo_ruta_catalogo": ref_cat["tipo_ruta"] if ref_cat else None,
        "hub_sugerido": None,
        "pack_audio_aerolinea": None,
    }


def _clase_jornada_avion(tipo_avion):
    """Clasifica una aeronave para planificar la jornada realista: regional, troncal o largo_alcance."""
    _, t_info = _tipo_avion_info(tipo_avion)
    cat = (t_info or {}).get("categoria") or ""
    if cat == "widebody":
        return "largo_alcance"
    if cat in ("turbohelice", "regional"):
        return "regional"
    return "troncal"


# ---------------------------------------------------------------------------
# Tipos de día (2026-12-21): el usuario encontraba cortas y parecidas las jornadas y pidió "lo
# que es realista", con variación. Límites inspirados en el tiempo de servicio de vuelo (FDP)
# de EASA: 13 h con 1-2 tramos, 30 min menos por tramo extra, mínimo 9 h; el largo radio va
# con tripulación reforzada.
# ---------------------------------------------------------------------------
TIPOS_DIA = ("corto", "tipico", "pesado", "ida_vuelta", "largo_radio")
# tipo de día: (tramos mín, tramos máx, tope de bloque del día en min)
_DIA = {"corto": (1, 2, 240), "tipico": (3, 4, 480), "pesado": (5, 6, 480),
        "ida_vuelta": (2, 2, 540), "largo_radio": (1, 1, 840)}
_PESOS_DIA = {"regional": {"tipico": 45, "corto": 20, "pesado": 15},
              "troncal": {"tipico": 45, "corto": 20, "ida_vuelta": 20},
              "largo_alcance": {"largo_radio": 70, "corto": 30}}
FDP_REFORZADA_MIN = 1080   # largo radio con tripulación reforzada


def limite_fdp_min(n_tramos):
    """Tiempo de servicio máximo (min) para un día de n tramos."""
    return max(540, 780 - 30 * max(0, int(n_tramos) - 2))


def elegir_tipo_dia(clase, hora_h, rnd, recientes=()):
    """Sortea el tipo de día para la clase de avión; nunca el mismo tres días seguidos, y
    empezando de noche (desde las 18) solo días cortos."""
    pesos = dict(_PESOS_DIA.get(clase) or _PESOS_DIA["troncal"])
    if hora_h >= 18:
        pesos = {k: w for k, w in pesos.items() if k in ("corto", "largo_radio")}
    rec = list(recientes or ())[-2:]
    if len(rec) == 2 and rec[0] == rec[1] and len(pesos) > 1:
        pesos.pop(rec[0], None)
    total = sum(pesos.values())
    x = rnd.random() * total
    for k in sorted(pesos):
        x -= pesos[k]
        if x <= 0:
            return k
    return sorted(pesos)[-1]


def _parametros_dia(modo, hora_inicio_sim, tipo_avion, rnd, recientes=(), tipo_dia=None):
    """(tipo_dia, max_tramos, tope_bloque_min, turnaround_min) para el día. vuelo_rapido: 1 tramo."""
    clase = _clase_jornada_avion(tipo_avion)
    turn = {"largo_alcance": 45, "regional": 30}.get(clase, 35)
    if modo == "vuelo_rapido":
        return None, 1, MAX_BLOQUE_DIA_MIN, 0
    hora_h = 8 if hora_inicio_sim is None else int((hora_inicio_sim % 86400) // 3600)
    tipo_dia = tipo_dia if tipo_dia in TIPOS_DIA else elegir_tipo_dia(clase, hora_h, rnd, recientes)
    lo, hi, tope = _DIA[tipo_dia]
    return tipo_dia, rnd.randint(lo, hi), tope, turn


def _parametros_jornada(modo, hora_inicio_sim, tipo_avion, rnd):
    """Calcula (max_tramos, limite_servicio_min, turnaround_min) según modo, hora de inicio y clase de avión."""
    if modo == "vuelo_rapido":
        return 1, 480, 0
    tipo_dia, n, _, turn = _parametros_dia(modo, hora_inicio_sim, tipo_avion, rnd)
    return n, (FDP_REFORZADA_MIN if tipo_dia == "largo_radio" else limite_fdp_min(n)), turn


def _construir_resumen_jornada(modo, tramos, hora_inicio_sim, duty_min, limite_servicio_min,
                               fin_jornada, motivo_fin_jornada):
    """Construye el diccionario compacto `resumen_jornada`."""
    n = len(tramos)
    lim = max(1, int(limite_servicio_min or 480))
    ratio_duty = min(1.0, max(0.0, duty_min / float(lim)))
    if modo == "vuelo_rapido":
        fatiga = round(min(0.45, max(0.08, ratio_duty * 0.45)), 2)
    else:
        fatiga = round(min(0.95, max(0.10, ratio_duty * 0.65 + max(0, n - 1) * 0.10)), 2)
    return {
        "modo": modo,
        "tramos_asignados": n,
        "horas_servicio_estimadas": round(duty_min / 60.0, 2),
        "limite_servicio_horas": round(lim / 60.0, 2),
        "hora_inicio": hora_inicio_sim,
        "hora_fin_estimada": None if hora_inicio_sim is None else int(hora_inicio_sim + duty_min * 60) % 86400,
        "nivel_fatiga_final": fatiga,
        "fin_jornada": bool(fin_jornada),
        "motivo_fin_jornada": motivo_fin_jornada,
    }


def indice_nav(nav_airports):
    """{ICAO: aeropuerto} de NAV["airports"], para no recorrer 70 000 en cada búsqueda."""
    out = {a["icao"].upper(): a for a in nav_airports or ()}
    for a in nav_airports or ():
        if a.get("viejo"):
            out.setdefault(a["viejo"].upper(), a)
    return out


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
        if a.get("comercial") is False:      # Palanquero (La Dorada) es una base militar
            continue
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


def avion_para(tipos, origen, destino):
    """(tipo, motivo) para un destino que eligió el usuario y al que ninguno de esos aviones llega
    por las reglas: el que más se acerca, y qué regla se salta. Elegir tú es elegir sin límite; la
    app solo avisa (el usuario, 2026-12-23: su chárter salía rechazado por "muy corto")."""
    d = distancia_nm(origen, destino)
    lejos = all(d > TIPOS[t]["alcance_nm"] for t in tipos)
    tipo = max(tipos, key=lambda t: TIPOS[t]["alcance_nm"]) if lejos else min(
        tipos, key=lambda t: (d > TIPOS[t]["alcance_nm"], TIPOS[t]["pista_m"], TIPOS[t]["min_nm"]))
    return tipo, puede_volar(tipo, origen, destino)[1]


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


# Cuánto falta para salir en la puerta cuando la app arma el día. Eran 45 min y después 20: el usuario
# ya está sentado en el avión, y pidió 10 (2026-12-23). Empezando en la pista se sale al instante.
SALIDA_EN_MIN = 10


def _redondear5(seg):
    return int(math.ceil(seg / 300.0) * 300)


def _salida_en_puerta(hora_sim):
    """La hora de salida más cercana a SALIDA_EN_MIN que termina en 0 o en 5. Hacia arriba, los 10
    minutos se volvían 15."""
    return int(round((hora_sim + SALIDA_EN_MIN * 60) / 300.0) * 300)


ALCANCES = (None, "nacional", "internacional")
# Tipos de viaje (2026-12-21): aerolínea (la red, lo de siempre), chárter (un tramo al destino
# que elige el usuario, sin red), carga (manifiesto en cada tramo, sin pasajeros, aunque la
# aerolínea sea de pasajeros) y libre (no arma viaje: es el vuelo_libre de /api/despacho).
# evento: los de server/eventos.py (entrega de un avión nuevo, inaugural, ayuda humanitaria...).
TIPOS_VIAJE = ("aerolinea", "charter", "carga", "evento", "libre")
# Los pides tú, con la aerolínea que quieras: no gastan el cambio del día ni tocan el contrato
POR_FUERA = ("charter", "evento")
_ALCANCE_TXT = {"nacional": "nacionales", "internacional": "internacionales"}


def _pais(ap):
    """País de un aeropuerto; sin dato, la región ICAO (SK = Colombia), que casi siempre es lo mismo."""
    return (ap or {}).get("pais") or (ap or {}).get("icao", "")[:2]


def generar_viaje(slug, posicion, flota, semilla, minutos=None, tramos=None,
                  hora_sim=None, buscar_ap=aeropuerto, respaldo=None, alcance=None,
                  modo="dia_normal", destino=None, recientes=(), tipo_dia=None, con_carga=False):
    """Arma el viaje del día. Devuelve un dict; si no se puede, DespachoError con el motivo.

    flota:     resumen de server/flota.resumen() ({slug: {"nombre", "tipos": {ICAO: [libreas]}}})
    minutos:   tiempo disponible (bloques + escalas); None = sin límite.
    hora_sim:  hora local del sim en segundos desde medianoche, para el horario.
    respaldo:  función icao -> {destino: peso} para aerolíneas sin red.
    alcance:   None (todos), "nacional" (todos los tramos en el país de salida) o
               "internacional" (el primer tramo sale del país; los demás, libres).
    modo:      "vuelo_rapido" (1 tramo) o "dia_normal" (jornada variable realista).
    recientes: tipos de día de los últimos días (para no repetir tres veces seguidas).
    tipo_dia:  forzar uno de TIPOS_DIA (si no, se sortea).
    con_carga: manifiesto de carga en cada tramo aunque la aerolínea sea de pasajeros.
    Misma semilla (y mismos datos) = mismo viaje."""
    modo_norm = (modo or "dia_normal").strip().lower()
    if modo_norm not in MODOS_JORNADA:
        raise DespachoError("Modo de jornada desconocido: %s." % modo)
    rnd = random.Random(semilla)
    posicion = (posicion or "").strip().upper()
    mia = flota.get(slug)
    if not mia or not mia["tipos"]:
        raise DespachoError("No tienes aviones de %s en tu flota." % nombre_aerolinea(slug))
    origen = buscar_ap(posicion)
    if not origen:
        raise DespachoError("No conozco el aeropuerto %s." % (posicion or "(vacío)"))
    dest_fijo = (destino or "").strip().upper() or None
    dest_fijo_ap = None
    if dest_fijo:
        if not _icao_valido(dest_fijo):
            raise DespachoError("Destino inválido: %s." % dest_fijo)
        if dest_fijo == posicion:
            raise DespachoError("El destino no puede ser igual al origen (%s)." % posicion)
        dest_fijo_ap = buscar_ap(dest_fijo)
        if not dest_fijo_ap:
            raise DespachoError("No conozco el aeropuerto de destino %s." % dest_fijo)

    def destinos(icao):
        en_red = slug in REDES
        base_d = dict(destinos_red(slug, icao)) if en_red else dict(respaldo(icao) if respaldo else {})
        # Prioridad colombiana desde rutas_colombia_2026.txt cuando toca Colombia (SK*)
        aero_icao = SLUG_A_AEROLINEA_ICAO.get(slug)
        if aero_icao and (icao.startswith("SK") or any(d.startswith("SK") for d in base_d)):
            cat_co = cargar_rutas_colombia()
            for r in cat_co["por_aerolinea_origen"].get((aero_icao, icao), ()):
                d_co = r["destino"]
                if _es_ruta_excluida_auto(icao, d_co):
                    continue
                if en_red:
                    if d_co in base_d:
                        base_d[d_co] = max(base_d[d_co], 4)
                elif buscar_ap(d_co):
                    base_d[d_co] = max(base_d.get(d_co, 0), 4)
        # Excluye SKBO <-> LEMD en generación automática
        if icao == "SKBO":
            base_d.pop("LEMD", None)
        elif icao == "LEMD":
            base_d.pop("SKBO", None)
        return base_d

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
    fuera_de_regla = None
    if dest_fijo:
        # El destino lo eligió el usuario: alcance, distancia y pista escogen el avión, no lo prohíben
        candidatos = {}
        for t in sorted(mia["tipos"]):
            if t not in TIPOS:
                continue
            ok_d, _ = puede_volar(t, origen, dest_fijo_ap)
            if ok_d:
                candidatos[t] = max(1, len(opciones(t, posicion, minutos)))
        conocidos = sorted(t for t in mia["tipos"] if t in TIPOS)
        if not candidatos and conocidos:
            t, fuera_de_regla = avion_para(conocidos, origen, dest_fijo_ap)
            candidatos = {t: 1}
    else:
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
    hora = None if hora_sim is None else _salida_en_puerta(hora_sim)
    disponible = minutos
    tipo_dia_v = None
    tope_bloque = MAX_BLOQUE_DIA_MIN
    if tramos is not None:
        max_tramos = max(1, int(tramos))
        limite_servicio_min = MAX_BLOQUE_DIA_MIN + 180
        turnaround_duty = escala_min(slug, tipo)
    else:
        tipo_dia_v, max_tramos, tope_bloque, turnaround_duty = _parametros_dia(
            modo_norm, hora_sim, tipo, rnd, recientes, None if dest_fijo else tipo_dia)
        limite_servicio_min = (FDP_REFORZADA_MIN if tipo_dia_v == "largo_radio"
                               else limite_fdp_min(max_tramos) if tipo_dia_v else 480)
    clase = _clase_jornada_avion(tipo)
    duty_min = 45
    volado = 0
    actual, anterior = posicion, None
    lista = []
    fin_jornada = False
    motivo_fin = "vuelo_unico" if modo_norm == "vuelo_rapido" else "jornada_completa"
    for i in range(max_tramos):
        if i > 0 and tramos is None and clase == "largo_alcance" and lista[0]["bloque_min"] >= 270:
            fin_jornada = True
            motivo_fin = "limite_servicio"
            break
        if i == 0 and dest_fijo:
            dest = dest_fijo
        elif i == 1 and tipo_dia_v == "ida_vuelta":
            # Ida y vuelta: el segundo tramo vuelve a donde empezó (si cabe en el tiempo y la red)
            if posicion not in opciones(tipo, actual, disponible, i):
                break
            dest = posicion
        else:
            ops = opciones(tipo, actual, disponible, i)
            if not ops:
                break
            pesos = {}
            for d, w in ops.items():
                p = float(w)
                if d == anterior:
                    p *= 0.5   # ida y vuelta es común, pero no siempre
                if i == max_tramos - 1 and d in base_set:
                    p *= 2     # el día suele terminar en una base
                pesos[d] = p
            dest = _elegir(rnd, pesos)
        a, b = buscar_ap(actual), buscar_ap(dest)
        dist = distancia_nm(a, b)
        blq = bloque_min(dist, tipo)
        extra_duty = blq if i == 0 else (turnaround_duty + blq)
        if lista and (volado + blq > tope_bloque or (tramos is None and duty_min + extra_duty > limite_servicio_min)):
            fin_jornada = True
            motivo_fin = "limite_servicio"
            break
        duty_min += extra_duty
        volado += blq
        ev_asig = evaluar_asignacion_ruta(slug, tipo, actual, dest, buscar_ap=buscar_ap)
        tramo = {
            "vuelo": "%s %d" % (codigo, numero + i),
            "origen": actual, "destino": dest,
            "origen_lat": a["lat"], "origen_lon": a["lon"],   # para "Ver ruta" en el panel
            "origen_nombre": a.get("ciudad") or a.get("nombre"),
            "destino_nombre": b.get("ciudad") or b.get("nombre"),
            "destino_lat": b["lat"], "destino_lon": b["lon"],
            "dist_nm": round(dist), "bloque_min": blq,
            "std": hora, "sta": None if hora is None else (hora + blq * 60) % 86400,
            "estado": "pendiente",
            "motivo_asignacion": ev_asig["motivo_asignacion"],
            "equipo_tipico": ev_asig["equipo_tipico"],
            "tipo_ruta_catalogo": ev_asig["tipo_ruta_catalogo"],
            "pack_audio_aerolinea": ev_asig["pack_audio_aerolinea"],
        }
        if con_carga or AEROLINEAS.get(slug, {}).get("estilo") == "carga":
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
            # El tramo que sigue sale con la hora de allá, que es la que tendrá el juego al aterrizar
            hora = _redondear5(hora + (blq + escala_min(slug, tipo)) * 60 + husos.cambio(actual, dest)) % 86400
        anterior, actual = actual, dest
    resumen_jornada = _construir_resumen_jornada(
        modo_norm, lista, hora_sim, duty_min if lista else 0,
        limite_servicio_min, True if lista else fin_jornada,
        "vuelo_unico" if modo_norm == "vuelo_rapido" else motivo_fin,
    )
    # Si la red no dio para el día sorteado, se nombra por lo que salió
    if tipo_dia_v in ("tipico", "pesado") and len(lista) < _DIA[tipo_dia_v][0]:
        tipo_dia_v = "corto" if len(lista) <= 2 else "tipico"
    if tipo_dia_v == "ida_vuelta" and len(lista) < 2:
        tipo_dia_v = "corto"
    mis_bases = set(bases(slug))
    return {
        "tipo_dia": tipo_dia_v,
        "pernocta": bool(lista and mis_bases and lista[-1]["destino"] not in mis_bases),
        "aerolinea": slug, "aerolinea_nombre": nombre_aerolinea(slug, mia.get("nombre")),
        "tipo": tipo, "tipo_nombre": TIPOS[tipo]["nombre"], "librea": librea,
        "semilla": semilla, "tramos": lista, "sin_red": slug not in REDES, "alcance": alcance,
        "fuera_de_regla": fuera_de_regla,
        "modo_jornada": modo_norm, "fin_jornada": resumen_jornada["fin_jornada"],
        "resumen_jornada": resumen_jornada,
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
    # Solo "no existe" o "dañado y sin copia" es un estado vacío. Si no se pudo leer en este momento,
    # el error sube: devolver vacío hacía que quien guardara después borrara el viaje.
    try:
        est = archivos.leer_json(ruta, dict)
    except (FileNotFoundError, ValueError):
        return estado_vacio()
    base = estado_vacio()
    base.update(est)
    return base


def guardar(est, ruta=None):
    global _revision
    archivos.escribir_json(ruta or ESTADO_FILE, est, copia=True, indent=1)
    _revision += 1


# Cambia cada vez que se escribe el despacho: va en /api/state para que la página sepa cuándo
# volver a pedirlo. Arranca en la hora para no repetir números al reiniciar el servidor.
_revision = int(time.time())


def revision():
    return _revision


def mutar(fn, ruta=None):
    """Lee, cambia y guarda en un solo paso, con el candado tomado de punta a punta.
    `fn(est)` devuelve (estado nuevo, resultado); estado None = no guardar nada.
    Leer afuera y guardar después pisaba lo que otro hilo hubiera escrito en el medio."""
    with lock_despacho:
        nuevo, resultado = fn(cargar(ruta))
        if nuevo is not None:
            guardar(nuevo, ruta)
        return resultado


def viaje_activo(est):
    v = est.get("viaje")
    return bool(v) and est.get("tramo", 0) < len(v["tramos"])


def asignar(est, slug, posicion, flota, hoy, semilla, minutos=None, hora_sim=None,
            buscar_ap=aeropuerto, respaldo=None, alcance=None, modo="dia_normal", destino=None,
            tipo_viaje="aerolinea", evento=None):
    """Pide un viaje nuevo. Si hay uno a medias, cuenta como "cambio" (LIMITE_CAMBIOS por
    día). Devuelve el estado nuevo (no lo guarda); DespachoError si no se puede."""
    est = dict(est)
    if est.get("dia") != hoy:
        est["dia"], est["cambios_usados"] = hoy, 0
    # El chárter lo pides tú: no gasta el cambio del día ni lo necesita
    # Otro viaje de aerolínea sí reemplaza al día de aerolínea en pausa (y cuenta como cambio); la carga se queda
    siguen = [p for p in pausados(est) if p["viaje"].get("tipo_viaje") in ("carga", "evento")]
    cambio = (viaje_activo(est) and tipo_viaje not in POR_FUERA) or (tipo_viaje == "aerolinea" and len(siguen) < len(pausados(est)))
    if cambio and est.get("cambios_usados", 0) >= est.get("limite_cambios", LIMITE_CAMBIOS):
        raise DespachoError("Ya usaste el cambio de hoy: termina el viaje que tienes "
                            "(o cancélalo).")
    if alcance not in ALCANCES:
        raise DespachoError("Alcance desconocido: %s." % alcance)
    tipo_viaje = tipo_viaje or "aerolinea"
    if tipo_viaje not in TIPOS_VIAJE:
        raise DespachoError("Tipo de viaje desconocido: %s." % tipo_viaje)
    if tipo_viaje == "libre":
        raise DespachoError("El vuelo libre no arma viaje: se activa aparte (vuelo_libre).")
    if tipo_viaje == "charter":
        if not (destino or "").strip():
            raise DespachoError("El chárter necesita un destino: elige a dónde vas.")
        modo = "vuelo_rapido"   # un tramo, al destino del usuario
    if tipo_viaje == "evento":
        from . import eventos                # eventos importa este módulo
        viaje = eventos.generar(slug, posicion, flota, semilla, destino, evento, hora_sim=hora_sim, buscar_ap=buscar_ap)
    else:
        viaje = generar_viaje(slug, posicion, flota, semilla, minutos=minutos, hora_sim=hora_sim,
                              buscar_ap=buscar_ap, respaldo=respaldo, alcance=alcance, modo=modo,
                              destino=destino, recientes=est.get("tipos_dia_recientes") or (),
                              con_carga=tipo_viaje == "carga")
    viaje["tipo_viaje"] = tipo_viaje
    if viaje.get("tipo_dia"):
        est["tipos_dia_recientes"] = (list(est.get("tipos_dia_recientes") or []) + [viaje["tipo_dia"]])[-2:]
    if not viaje["tramos"]:
        raise DespachoError("No salió ningún tramo desde %s." % posicion)
    if cambio:
        est["cambios_usados"] = est.get("cambios_usados", 0) + 1
    if tipo_viaje in POR_FUERA:
        _guardar_en_pausa(est)
    elif tipo_viaje == "aerolinea":
        _poner_pausados(est, siguen)
    # El papel de la asignación (plan.js): se firma antes de preparar el primer vuelo. No impide volar.
    viaje["papel"] = {"numero": semilla % 9000 + 1000, "firmado": False}
    est.update(aerolinea=slug, posicion=viaje["tramos"][0]["origen"], viaje=viaje, tramo=0)
    est.pop("planes_descartados", None)
    est.pop("vuelo_libre", None)
    return est


def anotar_pesos(est, combustible_kg=None, carga_kg=None):
    """Combustible y carga que pidió el Hub, en el primer tramo. DespachoError si el valor no
    es un número o no entra en el avión (mismos límites que la escala)."""
    t = est["viaje"]["tramos"][est.get("tramo", 0)]
    if combustible_kg not in (None, ""):
        calcular_combustible_y_pesos(est["viaje"].get("tipo"), t.get("dist_nm") or t.get("nm"), 0,
                                     estado_sim={}, combustible_objetivo_override=combustible_kg)
        t["combustible_objetivo_kg"] = round(float(combustible_kg))
    if carga_kg not in (None, ""):
        try:
            carga = float(carga_kg)
        except (TypeError, ValueError):
            carga = -1.0
        if not 0 <= carga <= 150000:
            raise DespachoError("Peso de carga inválido.")
        t["peso_carga_kg"] = round(carga)


def cancelar(est, plan_msfs=None):
    """Cancela el viaje. Recuerda su ruta y el plan que MSFS tenga cargado (`plan_msfs`): el
    .PLN sigue en el simulador y sin esto el viaje volvía solo a los dos segundos."""
    est = dict(est)
    descartados = []
    if viaje_activo(est):
        t = est["viaje"]["tramos"][est.get("tramo", 0)]
        descartados.append([t.get("origen"), t.get("destino")])
    par = par_del_plan(plan_msfs)
    if par and list(par) not in descartados:
        descartados.append(list(par))
    est["viaje"], est["tramo"] = None, 0
    if descartados:
        est["planes_descartados"] = descartados
    return est


# --- Viaje en pausa (2026-12-23, lo pidió el usuario): dejar el día de aerolínea donde va, volar
# otra cosa y seguirlo después. Vive en est["pausado"], con el estado de su piloto. Pueden ser varios
# (el día de aerolínea y un vuelo de carga): el último va ahí y el de antes, dentro de su "antes".
# Con un solo lugar, dejar en pausa el segundo borraba uno de los dos (2026-12-24). ---
def pausados(est):
    """Los viajes en pausa, del último que se dejó al primero."""
    lista, p = [], (est or {}).get("pausado")
    while p:
        lista.append(p)
        p = p.get("antes")
    return lista


def _poner_pausados(est, lista):
    cadena = None
    for p in reversed(lista):
        p = {k: x for k, x in p.items() if k != "antes"}
        cadena = dict(p, antes=cadena) if cadena else p
    est.pop("pausado", None)
    if cadena:
        est["pausado"] = cadena


def _guardar_en_pausa(est):
    """Guarda en `est` el viaje a medias, si es de los asignados: un chárter o uno del plan de
    MSFS se vuelve a pedir en un momento."""
    v = est.get("viaje")
    if viaje_activo(est) and v.get("tipo_viaje") != "charter" and not es_de_msfs(v):
        _poner_pausados(est, [{"viaje": v, "tramo": est.get("tramo", 0), "aerolinea": v.get("aerolinea")}] + pausados(est))


def conservar_pausados(nuevo, actual):
    """Al cargar un guardado (`nuevo`) manda lo que está en pausa hoy (`actual`), no lo de cuando se
    guardó: eso pudo volarse después. El viaje que se carga no queda además en pausa, y uno que
    estaba en pausa en el guardado y hoy se está volando vuelve a quedar en pausa, por donde va."""
    lista, suyo = pausados(actual), clave_viaje(nuevo)
    if viaje_activo(actual) and clave_viaje(actual) in {clave_viaje(p) for p in pausados(nuevo)}:
        lista = [{"viaje": actual["viaje"], "tramo": actual.get("tramo", 0), "aerolinea": actual["viaje"].get("aerolinea")}] + lista
    _poner_pausados(nuevo, [p for p in lista if clave_viaje(p) != suyo])


def pausar(est, plan_msfs=None):
    if not viaje_activo(est):
        raise DespachoError("No hay ningún viaje para dejar en pausa.")
    nuevo = cancelar(est, plan_msfs)
    nuevo["viaje"], nuevo["tramo"] = est["viaje"], est.get("tramo", 0)
    _guardar_en_pausa(nuevo)
    nuevo["viaje"], nuevo["tramo"] = None, 0
    return nuevo


def poner_en_hora(est, hora_sim, ya=False):
    """Corre las horas de los tramos que faltan para salir en SALIDA_EN_MIN desde `hora_sim` (`ya`:
    en este mismo minuto). Un viaje
    pedido en el menú, sin hora todavía, nace sin horario: aquí lo recibe. Modifica `est`."""
    v = est["viaje"]
    faltan = v["tramos"][est.get("tramo", 0):]
    sale = int(hora_sim // 60) * 60 if ya else _salida_en_puerta(hora_sim)
    primera = faltan[0].get("std")
    for t in faltan:
        t.setdefault("std_base", t.get("std"))      # la ocupación del plan sale de la hora original
        if primera is None:
            t["std"], t["sta"] = sale % 86400, (sale + t["bloque_min"] * 60) % 86400
            sale = _redondear5(sale + (t["bloque_min"] + escala_min(v["aerolinea"], v["tipo"])) * 60 + husos.cambio(t.get("origen"), t.get("destino")))
        else:
            for k in ("std", "sta"):
                if t.get(k) is not None:
                    t[k] = (t[k] + sale - primera) % 86400


_reloj_horario = {"hora": None, "t": None}
SALTO_RELOJ_S = 300          # el reloj del juego se movió más que esto de golpe: lo cambió el piloto


def horario_al_dia(muestra, fase, t, ruta=None, en_pista=False):
    """Una vez por segundo. En la puerta, antes de salir, el horario sigue al reloj del juego: si
    apareces a otra hora o la cambias, el vuelo se corre contigo y no cuenta como tarde (lo pidió el
    usuario el 2026-12-23). Quedarse quieto dejando pasar la hora sí es llegar tarde.
    `en_pista`: el vuelo empezó ya sobre la pista (lo deduce fases.py), así que la salida es ahora,
    también si el viaje se pide estando ahí. Rodar hasta la pista desde la puerta no cuenta."""
    hora = muestra.get("local_time")
    if muestra.get("sin_posicion") or muestra.get("lat") is None or hora is None or not muestra.get("connected"):
        _reloj_horario["hora"] = None
        return False
    antes, t_antes = _reloj_horario["hora"], _reloj_horario["t"]
    _reloj_horario.update(hora=hora, t=t)
    ya = en_pista and fase in ("rodaje_salida", "despegue")
    if not (ya or fase == "puerta") or not muestra.get("on_ground"):
        return False
    aparece = antes is None
    if not aparece:
        paso = (hora - antes) % 86400
        paso = paso - 86400 if paso > 43200 else paso
        espera = max(0.0, t - t_antes) * max(1.0, muestra.get("sim_rate") or 1.0)
        if abs(paso - espera) > SALTO_RELOJ_S:
            aparece = True

    def cambiar(est):
        if not viaje_activo(est) or es_de_msfs(est["viaje"]):
            return None, False
        tramo = est["viaje"]["tramos"][est.get("tramo", 0)]
        std = tramo.get("std")
        if std is not None:
            falta = (std - hora) % 86400
            falta = falta - 86400 if falta > 43200 else falta
            if ya:
                if -300 <= falta <= 60 or (falta < 0 and not aparece):
                    return None, False
            elif not aparece or -300 <= falta <= (SALIDA_EN_MIN + 10) * 60:
                return None, False
        elif not tramo.get("bloque_min") or est["viaje"].get("tipo") not in TIPOS:
            return None, False
        est = json.loads(json.dumps(est))
        poner_en_hora(est, hora, ya)
        return est, True
    return mutar(cambiar, ruta)


def adelanto(est, hora):
    """La hora del juego (segundos locales) a la que conviene saltar para no esperar en la puerta: SALIDA_EN_MIN antes
    de la salida que sigue. None si no hay viaje, si ya casi es la hora o si esa hora ya pasó."""
    if hora is None or not viaje_activo(est):
        return None
    std = est["viaje"]["tramos"][est.get("tramo", 0)].get("std")
    if std is None:
        return None
    falta = (std - hora) % 86400
    return (std - SALIDA_EN_MIN * 60) % 86400 if (SALIDA_EN_MIN + 10) * 60 < falta <= 43200 else None


def retomar(est, hora_sim=None, cual=0):
    """Vuelve a un viaje en pausa (`cual`: 0 es el último que se dejó), en el tramo que tocaba. Las
    horas que faltan se corren para salir ahora: con las de antes, todo el día nacía tarde."""
    if not 0 <= cual < len(pausados(est)):
        raise DespachoError("No hay ningún viaje en pausa.")
    if viaje_activo(est):
        raise DespachoError("Termina o cancela primero el vuelo que tienes.")
    est = json.loads(json.dumps(est))
    lista = pausados(est)
    p = lista.pop(cual)
    _poner_pausados(est, lista)
    est.pop("planes_descartados", None)
    est.pop("vuelo_libre", None)
    v, i = p["viaje"], p["tramo"]
    faltan = v["tramos"][i:]
    # Lo que se puso en el avión ya no está: el plan firmado se carga otra vez
    (faltan[0].get("plan") or {}).pop("cargado", None)
    est.update(viaje=v, tramo=i, aerolinea=p.get("aerolinea"), posicion=faltan[0]["origen"])
    if hora_sim is not None:
        poner_en_hora(est, hora_sim)
    return est


def _icao_valido(cod):
    s = (cod or "").strip().upper()
    return s if (3 <= len(s) <= 4 and s.isalnum()) else None


def clave_viaje(est):
    """Identifica el viaje actual (no cambia al avanzar de tramo ni con un desvío). "" = no hay."""
    v = (est or {}).get("viaje") or {}
    tramos = v.get("tramos") or []
    if not tramos:
        return ""
    texto = "|".join([str(v.get("aerolinea"))] + ["%s:%s" % (t.get("vuelo"), t.get("origen")) for t in tramos])
    return "%08x" % zlib.crc32(texto.encode("utf-8"))


def par_del_plan(plan):
    """(origen, destino) del plan de MSFS, o None si está incompleto o no sirve."""
    plan = plan or {}
    orig = _icao_valido(plan.get("from_icao") or plan.get("departure"))
    dest = _icao_valido(plan.get("to_icao") or plan.get("destination"))
    if not orig or not dest or _mismo_aeropuerto(orig, dest):
        return None
    return orig, dest


def _es_par(par, orig, dest):
    return bool(par) and _mismo_aeropuerto(par[0], orig) and _mismo_aeropuerto(par[1], dest)


def _plan_descartado(est, orig, dest):
    # el tramo que quedó en pausa tampoco se arma solo
    en_pausa = [p["viaje"]["tramos"][p["tramo"]] for p in pausados(est)]
    return (any(_es_par((t.get("origen"), t.get("destino")), orig, dest) for t in en_pausa)
            or any(_es_par(x, orig, dest) for x in est.get("planes_descartados") or []))


def _tramo_ya_volado(est, orig, dest):
    """¿Ese par ya se voló en el viaje actual? El .PLN del tramo anterior sigue cargado
    durante toda la escala. Mira también el destino original de un desvío."""
    viajes = [est.get("viaje")] + [p["viaje"] for p in pausados(est)]
    return any(t.get("estado") in ("hecho", "desviado")
               and (_es_par((t.get("origen"), t.get("destino")), orig, dest)
                    or _es_par((t.get("origen"), t.get("destino_original")), orig, dest))
               for v in viajes for t in ((v or {}).get("tramos") or []))


def plan_sugerido(est, plan_msfs):
    """El plan de MSFS que la app NO adoptó sola, para ofrecerlo con un botón. None si no hay
    plan, si es el del tramo actual o si ese tramo ya se voló."""
    par = par_del_plan(plan_msfs)
    if not par or _tramo_ya_volado(est, *par):
        return None
    if viaje_activo(est):
        t = est["viaje"]["tramos"][est.get("tramo", 0)]
        if _es_par((t.get("origen"), t.get("destino")), *par) or t.get("desvio_emergencia"):
            return None
    return {"origen": par[0], "destino": par[1]}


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


_PRIORIDAD_AEROLINEAS_CO = ("AVA", "ARE", "RPB", "JEC", "CMP", "EFY", "NSE")


def _resolver_aerolinea_menu(plan, estado_sim, orig, dest, tipo_avion, slug_previo=None, ruta_archivo=None):
    """Resuelve (slug, aero_icao, aero_nombre, cod_iata) para un vuelo preplaneado desde menú:
      1) Aerolínea explícita en plan / callsign / livery (SimConnect).
      2) Catálogo `rutas_colombia_2026.txt` para (orig, dest) compatible con `tipo_avion`
         priorizando AVA, ARE, RPB, JEC, CMP, EFY, NSE.
      3) Aerolínea previa seleccionada o fallback neutro sin inventar marcas."""
    from server import flota
    atc_air = (estado_sim.get("atc_airline") or "").strip()
    atc_id = (estado_sim.get("atc_id") or "").strip()
    titulo = (estado_sim.get("aircraft") or "").strip()
    explicita = (plan.get("aerolinea_icao") or plan.get("aerolinea") or "").strip()

    slug = None
    if explicita:
        aero_exp = _normalizar_aerolinea_icao(explicita)
        slug = AEROLINEA_ICAO_A_SLUG.get(aero_exp) if aero_exp else flota.identificar(explicita, "")
    if not slug:
        slug = flota.identificar(atc_air, titulo)

    # 2. Catálogo rutas_colombia_2026.txt cuando no hay aerolínea explícita. Solo para un avión
    # de aerolínea sin librea conocida que vuele el equipo de esa ruta: un 747 de Atlas Air o
    # una avioneta en SKBO-SKRG no son de Avianca (pasó el 2026-12-21). Si el sim trae el
    # nombre de otra aerolínea (atc_airline que no conocemos), es esa, no una del catálogo.
    categoria = flota.categoria_avion(tipo_avion, estado_sim.get("ac_mtow_lb"))
    if not slug and not atc_air and categoria != "privado" and not flota.es_carguero(titulo):
        cat = cargar_rutas_colombia(ruta_archivo)
        coincidencias = cat["por_origen_destino"].get((orig, dest), [])
        if coincidencias and tipo_avion:
            t_cod_f, _ = _tipo_avion_info(tipo_avion)
            coincidencias = [r for r in coincidencias if _tipo_avion_info(r.get("equipo"))[0] == t_cod_f]
        if coincidencias:
            t_cod, _ = _tipo_avion_info(tipo_avion)
            prio = {c: i for i, c in enumerate(_PRIORIDAD_AEROLINEAS_CO)}

            def _orden(r):
                r_eq, _ = _tipo_avion_info(r.get("equipo"))
                match_eq = 0 if (t_cod and r_eq and r_eq == t_cod) else 1
                return (match_eq, prio.get(r["aerolinea"], 99))

            elegida = sorted(coincidencias, key=_orden)[0]
            slug = AEROLINEA_ICAO_A_SLUG.get(elegida["aerolinea"])

    # 3. Conserva la aerolínea previa solo si todavía no se sabe qué avión hay (el título llega
    # unos segundos después del plan). Con el avión a la vista, la librea manda: un DA62 y
    # después un 747 de Atlas Air salieron como vuelos de Avianca por heredarla de un viaje
    # que ya había terminado.
    if not slug and slug_previo:
        conocido = bool(titulo or (estado_sim.get("ac_icao") or "").strip())
        if not conocido:
            slug = slug_previo

    if slug:
        aero_nombre = flota.nombre_aerolinea(slug)
        cod = (flota.AEROLINEAS.get(slug) or {}).get("codigo") or ""
        aero_icao = SLUG_A_AEROLINEA_ICAO.get(slug)
    else:
        aero_nombre = atc_air or atc_id or "Vuelo libre"
        cod = ""
        aero_icao = None
    return slug, aero_icao, aero_nombre, cod


def _aviso_compatibilidad_menu(aero_o_slug, tipo_avion, orig, dest, buscar_ap=None, ruta_archivo=None):
    """Evalúa compatibilidad avión-pista/distancia como advertencia NO bloqueante para vuelos
    preplaneados desde menú (SKBO<->LEMD se permite explícitamente con manual=True)."""
    if not tipo_avion:
        return None
    ev = evaluar_asignacion_ruta(
        aero_o_slug, tipo_avion, orig, dest,
        buscar_ap=buscar_ap, manual=True, ruta_archivo=ruta_archivo,
    )
    if ev["compatible"]:
        return None
    return {
        "codigo": ev["motivo_asignacion"],
        "detalle": ev["detalle"],
        "hub_sugerido": ev["hub_sugerido"],
        "bloqueante": False,
    }


def es_de_msfs(viaje):
    """¿El viaje lo armó la app con el plan cargado en MSFS (y no el usuario en Viaje)?"""
    return bool(viaje) and (viaje.get("origen_plan") == "menu_aerolinea"
                            or viaje.get("origen_fuente") == "msfs_auto")


def avion_ajeno(viaje, estado_sim):
    """¿El avión cargado en MSFS es claramente otro que el del viaje? Un Pilatus o un carguero
    sobre un viaje de pasajeros de Avianca: ese vuelo no es el tramo, y la cabina no puede
    mostrar a Avianca ni un A320 lleno (2026-12-21). Con dudas (avión sin reconocer y sin
    peso), no es ajeno: mejor no quitarle al piloto el tramo que sí está volando."""
    from server import flota
    if not viaje:
        return False
    estado_sim = estado_sim or {}
    titulo = estado_sim.get("aircraft") or estado_sim.get("avion") or ""
    tipo = flota.normalizar_tipo(estado_sim.get("ac_icao") or "", titulo)
    cat = flota.categoria_avion(tipo, estado_sim.get("ac_mtow_lb"))
    cat_v = flota.categoria_avion(viaje.get("tipo"))
    if cat and cat_v and (cat == "privado") != (cat_v == "privado"):
        return True
    viaje_carga = (flota.AEROLINEAS.get(viaje.get("aerolinea") or "") or {}).get("estilo") == "carga"
    return bool(titulo) and not viaje_carga and flota.es_carguero(titulo, estado_sim.get("atc_airline") or "")


# Lejos del origen y del destino, en tierra: ese viaje de MSFS ya no se está haciendo
NM_FUERA_DEL_VIAJE = 30


def soltar_viaje_msfs(est, estado_sim, buscar_ap=aeropuerto, volado=False):
    """Un vuelo rápido armado con el plan de MSFS sigue a ese plan: si en tierra ya no hay plan
    y cambiaste de avión, o el avión está lejos del origen y del destino, se suelta. Antes
    quedaba para siempre (un "AV123 de Avianca en Icon A5" seguía mandando en los vuelos
    siguientes con otros aviones). Nunca en el aire, ni con el tramo ya volado sin archivar,
    ni un viaje que asignó el usuario. Devuelve (est, accion)."""
    if not viaje_activo(est) or volado:
        return est, "sin_cambio"
    v = est["viaje"]
    estado_sim = estado_sim or {}
    if not es_de_msfs(v) or estado_sim.get("on_ground") is not True or estado_sim.get("lat") is None:
        return est, "sin_cambio"
    t = v["tramos"][est.get("tramo", 0)]
    if t.get("estado") not in (None, "pendiente"):
        return est, "sin_cambio"
    titulo = (estado_sim.get("aircraft") or "").strip()
    otro_avion = bool(titulo and v.get("aeronave") and titulo != v["aeronave"])
    lejos = True
    for icao, lat, lon in ((t.get("origen"), None, None), (t.get("destino"), t.get("destino_lat"), t.get("destino_lon"))):
        ap = (buscar_ap(icao) if (buscar_ap and icao) else None) or {}
        lat = ap.get("lat", lat)
        lon = ap.get("lon", lon)
        if lat is None or lon is None:
            lejos = False      # sin saber dónde queda, no se suelta por distancia
            continue
        if _haversine_nm(lat, lon, estado_sim["lat"], estado_sim["lon"]) <= NM_FUERA_DEL_VIAJE:
            lejos = False
    if not (otro_avion or lejos):
        return est, "sin_cambio"
    est = json.loads(json.dumps(est))
    est["viaje"], est["tramo"] = None, 0
    est.pop("planes_descartados", None)
    return est, "soltado"


def sincronizar_msfs_auto(est, plan_msfs, estado_sim=None, buscar_ap=aeropuerto, ruta_archivo=None,
                          forzar=False):
    """Regla determinista de prioridad de ruta (MSFS vs. Despacho):
      - Prioridad 1: plan activo en MSFS con from_icao != to_icao válidos.
        * Sin viaje activo (o si el activo también vino de MSFS): crea/adopta vuelo como
          `vuelo_rapido` (1/1, `fin_jornada=True`, `origen_plan="menu_aerolinea"`,
          `motivo_asignacion="asignacion_aerolinea_menu"`).
        * En `dia_normal` activo con mismo par origen–destino: NO pisa ni degrada la jornada.
        * En tierra sobre `menu_aerolinea`: soporta cambio en caliente de aerolínea o avión
          con advertencia no bloqueante (`aviso_compatibilidad`).
        * En vuelo (`on_ground=False`): nunca resetea jornada/aerolínea; solo actualiza destino/ETA
          si cambia el destino con el mismo origen (desvío FMC), y solo en un viaje que salió del
          plan de MSFS: uno asignado manda sobre el plan también en el aire.
      - Prioridad 2/3: sin plan válido (o incompleto/origen==destino), degrada seguro sin cambio.
      - Nunca adopta solo un plan cancelado, uno ya volado en este viaje ni nada en "Vuelo libre".
        `forzar=True` (botón "usar el plan de MSFS") se salta esas tres protecciones.
    Devuelve (est_nuevo, accion)."""
    est = json.loads(json.dumps(est or {}))
    estado_sim = estado_sim or {}
    plan = plan_msfs or {}
    orig = _icao_valido(plan.get("from_icao") or plan.get("departure"))
    dest = _icao_valido(plan.get("to_icao") or plan.get("destination"))
    if not orig or not dest or _mismo_aeropuerto(orig, dest):
        return est, "sin_cambio"

    from server import flota
    activo = viaje_activo(est)
    viaje_act = est.get("viaje") if activo else None
    tramo_act = viaje_act["tramos"][est.get("tramo", 0)] if activo else None
    en_tierra = estado_sim.get("on_ground")
    en_vuelo = (en_tierra is False)

    # Protección: si hay un desvío de emergencia activo, un .PLN viejo con el destino original
    # (o en vuelo) no debe revertir el desvío.
    if activo and tramo_act.get("desvio_emergencia"):
        if en_vuelo or _mismo_aeropuerto(tramo_act.get("destino_original"), dest):
            return est, "sin_cambio"

    # Protección en vuelo: un micro-corte o reconexión de SimConnect nunca resetea aerolínea ni jornada
    if activo and en_vuelo:
        if _mismo_aeropuerto(tramo_act.get("origen"), orig) and _mismo_aeropuerto(tramo_act.get("destino"), dest):
            return est, "sin_cambio"
        if es_de_msfs(viaje_act) and _mismo_aeropuerto(tramo_act.get("origen"), orig):
            ap_o = _info_ap(orig, buscar_ap)
            ap_d = _info_ap(dest, buscar_ap)
            if ap_d["lat"] is None and plan.get("dest_lat") is not None:
                ap_d["lat"], ap_d["lon"] = plan.get("dest_lat"), plan.get("dest_lon")
            tramo_act["destino"] = dest
            tramo_act["destino_nombre"] = ap_d["nombre"]
            tramo_act["destino_lat"] = ap_d["lat"]
            tramo_act["destino_lon"] = ap_d["lon"]
            if ap_o["lat"] is not None and ap_d["lat"] is not None:
                tramo_act["nm"] = round(_haversine_nm(ap_o["lat"], ap_o["lon"], ap_d["lat"], ap_d["lon"]))
            return est, "actualizado_destino"
        return est, "sin_cambio"

    # Mismo par origen–destino en tierra
    if activo and _mismo_aeropuerto(tramo_act.get("origen"), orig) and _mismo_aeropuerto(tramo_act.get("destino"), dest):
        # Si es una jornada dia_normal activa de despacho, NO pisar ni degradar a vuelo_rapido
        es_menu = (viaje_act.get("origen_plan") == "menu_aerolinea" or viaje_act.get("origen_fuente") == "msfs_auto")
        if not es_menu:
            return est, "sin_cambio"
        # Cambio en caliente de aerolínea o avión en tierra antes de despegar
        titulo = (estado_sim.get("aircraft") or "").strip()
        tipo_nuevo = flota.normalizar_tipo(estado_sim.get("ac_icao") or "", titulo) or viaje_act.get("tipo")
        slug_prev = viaje_act.get("aerolinea")
        slug_n, aero_icao_n, aero_nombre_n, cod_n = _resolver_aerolinea_menu(
            plan, estado_sim, orig, dest, tipo_nuevo, slug_previo=slug_prev, ruta_archivo=ruta_archivo,
        )
        # Sin aerolínea reconocida también es un cambio: cargar un Pilatus sobre un vuelo
        # rápido de Avianca no puede seguir siendo de Avianca.
        cambio_aero = slug_n != slug_prev
        cambio_avion = bool(tipo_nuevo and tipo_nuevo != viaje_act.get("tipo"))
        if not cambio_aero and not cambio_avion:
            return est, "sin_cambio"
        if cambio_aero:
            atc_air = (estado_sim.get("atc_airline") or "").strip()
            atc_num = (estado_sim.get("atc_flight_number") or "").strip()
            atc_id = (estado_sim.get("atc_id") or "").strip()
            callsign_n = ((cod_n + atc_num) if (cod_n and atc_num)
                          else (atc_air + " " + atc_num).strip() or atc_id or (cod_n + "101" if cod_n else "MSFS"))
            viaje_act["aerolinea"] = slug_n
            viaje_act["aerolinea_icao"] = aero_icao_n
            viaje_act["aerolinea_nombre"] = aero_nombre_n
            viaje_act["callsign"] = callsign_n
            tramo_act["vuelo"] = callsign_n
            tramo_act["pack_audio_aerolinea"] = None
            tramo_act["motivo_asignacion"] = "asignacion_aerolinea_menu"
            est["aerolinea"] = slug_n
        if cambio_avion:
            viaje_act["tipo"] = tipo_nuevo
            viaje_act["aeronave"] = titulo or tipo_nuevo
        aviso_n = _aviso_compatibilidad_menu(
            aero_icao_n or slug_n, tipo_nuevo, orig, dest, buscar_ap=buscar_ap, ruta_archivo=ruta_archivo,
        )
        viaje_act["aviso_compatibilidad"] = aviso_n
        tramo_act["aviso_compatibilidad"] = aviso_n
        viaje_act["modo_jornada"] = "vuelo_rapido"
        viaje_act["origen_plan"] = "menu_aerolinea"
        viaje_act["fin_jornada"] = True
        nm_cur = tramo_act.get("nm")
        if nm_cur and tipo_nuevo in TIPOS:
            blq_n = bloque_min(nm_cur, tipo_nuevo)
            tramo_act["bloque_min"] = blq_n
            viaje_act["resumen_jornada"] = _construir_resumen_jornada(
                "vuelo_rapido", [tramo_act], estado_sim.get("local_time"), 45 + blq_n, 480, True, "vuelo_unico",
            )
        return est, ("actualizado_aerolinea" if cambio_aero else "actualizado_avion")

    if not forzar:
        # Vuelo libre: lo eligió el usuario, la app no arma viajes por su cuenta
        if est.get("vuelo_libre") or _plan_descartado(est, orig, dest):
            return est, "sin_cambio"
        # El .PLN del tramo recién volado sigue cargado: ni recrear un viaje fantasma al
        # terminar, ni reemplazar la jornada que sigue por un vuelo rápido ya hecho.
        if en_tierra is not False and _tramo_ya_volado(est, orig, dest):
            return est, "sin_cambio"
        # Un viaje asignado no se borra por cargar otra ruta en MSFS (lo decidió el usuario el
        # 2026-12-21): se ofrece con un botón (plan_sugerido). Uno que ya venía de MSFS sí la sigue.
        if activo and viaje_act.get("origen_plan") != "menu_aerolinea" \
                and viaje_act.get("origen_fuente") != "msfs_auto":
            return est, "sin_cambio"

    ap_o = _info_ap(orig, buscar_ap)
    ap_d = _info_ap(dest, buscar_ap)
    if ap_d["lat"] is None and plan.get("dest_lat") is not None:
        ap_d["lat"], ap_d["lon"] = plan.get("dest_lat"), plan.get("dest_lon")

    # Detección automática de aerolínea, equipo y callsign
    atc_air = (estado_sim.get("atc_airline") or "").strip()
    atc_num = (estado_sim.get("atc_flight_number") or "").strip()
    atc_id = (estado_sim.get("atc_id") or "").strip()
    titulo = (estado_sim.get("aircraft") or "").strip()
    tipo = flota.normalizar_tipo(estado_sim.get("ac_icao") or "", titulo)
    slug_prev = est.get("aerolinea")
    slug, aero_icao, aero_nombre, cod = _resolver_aerolinea_menu(
        plan, estado_sim, orig, dest, tipo, slug_previo=slug_prev, ruta_archivo=ruta_archivo,
    )
    callsign = ((cod + atc_num) if (cod and atc_num) else (atc_air + " " + atc_num).strip() or atc_id or (cod + "101" if cod else "MSFS"))
    nm = round(_haversine_nm(ap_o["lat"], ap_o["lon"], ap_d["lat"], ap_d["lon"])) if (ap_o["lat"] is not None and ap_d["lat"] is not None) else None
    sta = None
    loc = husos.reloj_de_salida(estado_sim)      # el horario va en la hora de donde se salió
    if loc is not None and nm:
        sta = int((float(loc) + (nm / 420.0 * 3600.0 + 900.0)) % 86400)
    if nm and tipo in TIPOS:
        blq = bloque_min(nm, tipo)
    elif nm:
        blq = int(math.ceil((nm / 420.0 * 60.0 + 25.0) / 5.0) * 5)
    else:
        blq = 60

    cat_co = cargar_rutas_colombia(ruta_archivo)
    coincidencias = cat_co["por_origen_destino"].get((orig, dest), [])
    ref_cat = next((r for r in coincidencias if aero_icao and r["aerolinea"] == aero_icao), None) or (coincidencias[0] if coincidencias else None)
    aviso_comp = _aviso_compatibilidad_menu(
        aero_icao or slug, tipo, orig, dest, buscar_ap=buscar_ap, ruta_archivo=ruta_archivo,
    )

    tramo_nuevo = {
        "vuelo": callsign,
        "origen": orig,
        "origen_nombre": ap_o["nombre"],
        "destino": dest,
        "destino_nombre": ap_d["nombre"],
        "destino_lat": ap_d["lat"],
        "destino_lon": ap_d["lon"],
        "nm": nm,
        "dist_nm": nm or 0,
        "bloque_min": blq,
        "sta": sta,
        "estado": "pendiente",
        "motivo_asignacion": "asignacion_aerolinea_menu",
        "equipo_tipico": ref_cat["equipo"] if ref_cat else None,
        "tipo_ruta_catalogo": ref_cat["tipo_ruta"] if ref_cat else None,
        "pack_audio_aerolinea": None,
        "aviso_compatibilidad": aviso_comp,
    }
    resumen_j = _construir_resumen_jornada(
        "vuelo_rapido", [tramo_nuevo], loc, 45 + blq, 480, True, "vuelo_unico",
    )
    viaje_nuevo = {
        "aerolinea": slug,
        "aerolinea_icao": aero_icao,
        "aerolinea_nombre": aero_nombre,
        "tipo": tipo,
        "tipo_nombre": (TIPOS.get(tipo) or {}).get("nombre") or titulo or tipo or "Aeronave",
        "aeronave": titulo or tipo,
        "callsign": callsign,
        "origen_fuente": "msfs_auto",
        "origen_plan": "menu_aerolinea",
        "modo_jornada": "vuelo_rapido",
        "fin_jornada": True,
        "motivo_asignacion": "asignacion_aerolinea_menu",
        "aviso_compatibilidad": aviso_comp,
        "resumen_jornada": resumen_j,
        "tramos": [tramo_nuevo],
    }
    accion = "reemplazado" if activo else "creado"
    est.update(aerolinea=slug, posicion=orig, viaje=viaje_nuevo, tramo=0)
    est.pop("planes_descartados", None)
    est.pop("vuelo_libre", None)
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
    # Salir del origen en un Pilatus no es volar el tramo de Avianca (ni desviarlo)
    if avion_ajeno(v, vuelo):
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
    from . import plan_vuelo                 # plan_vuelo importa este módulo
    contra = None if fue_desvio else plan_vuelo.comparar(t, vuelo)
    if contra:
        t["plan_contra"] = contra
    est["completados"] = (est.get("completados") or [])[-199:] + [dict(
        info, origen=t["origen"], destino=vuelo.get("to_icao") or t["destino"],
        fpm=vuelo.get("landing_fpm"), id=vuelo.get("id"))]
    # Aterrizar en el alterno elegido también es "llegar", pero el tramo que sigue sale del
    # destino original, donde el avión no está: el resto del día se cancela igual.
    sigue = v["tramos"][i + 1] if i + 1 < len(v["tramos"]) else None
    if v.get("evento_nombre"):
        info["evento"] = v["evento_nombre"]
    if llego and not (sigue and t.get("desvio_emergencia") and not _mismo_aeropuerto(sigue["origen"], t["destino"])):
        est["posicion"] = t["destino"]
        est["tramo"] = i + 1
    else:
        est["posicion"] = vuelo.get("to_icao") or est.get("posicion")
        for resto in v["tramos"][i + 1:]:
            resto["estado"] = "cancelado"
        est["tramo"] = len(v["tramos"])
    return est, info


def _con_imprevisto(est):
    """A veces, al terminar un tramo, Operaciones pide algo para el siguiente. Si algo falla se
    queda sin propuesta: el tramo volado se tiene que guardar igual."""
    try:
        from . import imprevistos, navdata      # imprevistos importa este módulo
        aps = navdata.NAV.get("airports") or ()
        indice = indice_nav(aps)
        est = imprevistos.proponer(est, time.strftime("%Y-%m-%d"), lambda i: aeropuerto(i, indice),
                                   lambda i: destinos_respaldo(i, aps))
        return imprevistos.relevar(est)
    except Exception as e:   # noqa: BLE001
        print("imprevisto:", e, flush=True)
        return est


def registrar_vuelo(vuelo, ruta=None):
    """Lo llama el historial al archivar un vuelo. OSError = despacho.json no se dejó leer o escribir ahora:
    el historial espera y vuelve a llamar (antes el tramo se quedaba sin contar, sin avisar). Cualquier otro
    problema no frena el guardado del vuelo."""
    try:
        with lock_despacho:
            est, info = al_archivar(cargar(ruta), vuelo)
            if info is not None:
                if vuelo.get("perfil_vuelo") != "casual_hermano":
                    est = _con_imprevisto(est)
                guardar(est, ruta)
            return info
    except OSError:
        raise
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
