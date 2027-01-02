# ----------------------------------------------------------------------------
# Anuncios de cabina (Etapa B del plan de cabina)
# ----------------------------------------------------------------------------
# Un hilo aparte (`bucle`) mira `state` una vez por segundo, se lo pasa al detector de
# fases (server/fases.py) y, en cada cambio de fase, arma el anuncio que toca con los
# textos de server/datos/anuncios.json. El iPad los pide por /api/cabina y los dice con
# la voz del navegador (static/js/cabina.js).
#
# Regla 0: este hilo NO toca SimConnect ni agrega variables; solo copia `state` bajo el
# lock (lo mismo que hace /api/state diez veces por segundo).
#
# Lo que se muta in situ vive acá (`cabina`, `lock_cabina`); nada se reasigna con global
# desde otro módulo (ver la cabecera de server/core.py).

import json
import math
import os
import re
import threading
import time
import unicodedata

from server import charla, core, crucero, despacho, especiales, eventos, flota, husos, navdata, pasajeros, plan_vuelo, tierra
from server.fases import ALT_DE_CRUCERO, DetectorFases

# Lo que se guarda en disco: modo de los pasajeros (Auto/Chill/Estándar/Exigente) y la
# aerolínea y el idioma de los anuncios elegidos a mano (None = automático).
CONFIG_FILE = os.path.join(core.DATA_DIR, "cabina.json")
ANUNCIOS_FILE = os.path.join(os.path.dirname(__file__), "datos", "anuncios.json")
COMANDOS_VOZ_FILE = os.path.join(os.path.dirname(__file__), "datos", "comandos_voz.txt")
with open(ANUNCIOS_FILE, encoding="utf-8") as _f:
    TEXTOS = json.load(_f)
# Los textos de los eventos viven con cada evento: el anuncio del capitán y, sin pasajeros, lo que dice el copiloto
for _k, _e in eventos.CATALOGO.items():
    for _clave, _quien in [("especial_evento_" + _k, "capitan")] + [("evento_%s_%s" % (_k, m), "copiloto") for m in eventos.MOMENTOS]:
        TEXTOS["quien"][_clave], TEXTOS["campana"][_clave] = _quien, 0
        for _idioma in ("es", "en"):
            TEXTOS[_idioma][_clave] = {"*": [_e["gente"]["anuncio"][_idioma] if _quien == "capitan"
                                             else eventos.dice_copiloto(_k, _clave.rsplit("_", 1)[1], _idioma)]}

# Audio propio por aerolínea (Fase 4.4): data/audio/<slug>/<clave>.mp3, y variantes
# <clave>_2.mp3, <clave>_3.mp3... que se turnan. Fuera del repo (derechos de las grabaciones).
# Si está, la página lo reproduce en vez de la voz del navegador (el subtítulo sigue siendo
# el texto armado acá).
AUDIO_DIR = os.path.join(core.DATA_DIR, "audio")
MAX_ANUNCIOS = 30          # los que se guardan para el iPad
T_EMBARQUE = 30.0          # s en la puerta antes de la bienvenida a bordo
INTERVALO = 1.0

lock_cabina = threading.Lock()

# Con la app abierta en dos pantallas (el iPad y el navegador de VS Code) las dos decían el mismo
# anuncio y se oía doble (2026-12-22). Habla una sola: la última que se tocó. Si se cierra o se
# silencia, sigue otra; `marca` evita que la que vuelve de dormir le quite el turno por un toque viejo.
VOZ_VIVA_S = 8.0             # la página pregunta cada 2,5 s
_turno_voz = {"pagina": None, "marca": 0.0, "visto": 0.0}
_lock_voz = threading.Lock()


def turno_de_voz(pagina, puede, toque_s, ahora=None):
    """¿Le toca hablar a esta página? `puede`: tiene el sonido prendido. `toque_s`: hace cuánto la tocaron."""
    ahora = time.monotonic() if ahora is None else ahora
    toque = ahora - max(0.0, toque_s)
    with _lock_voz:
        t = _turno_voz
        if t["pagina"] == pagina:
            if not puede:
                t["pagina"] = None
                return False
            t.update(marca=max(t["marca"], toque), visto=ahora)
            return True
        libre = t["pagina"] is None or ahora - t["visto"] > VOZ_VIVA_S
        if puede and (libre or toque > t["marca"]):
            t.update(pagina=pagina, marca=ahora if libre else toque, visto=ahora)
            return True
        return False
cabina: dict = {
    "fase": None,          # fase actual del detector
    "anuncios": [],        # [{id, clave, texto, quien, campana, idioma, voz, t, fase}]
    "ultimo_id": 0,
    "contexto": {},        # aerolínea y destino con que se arman los textos (para la pantalla)
}
_detector = DetectorFases()
_crucero = crucero.CruceroVivo()
_pasajeros = pasajeros.Pasajeros()
_resultado = {"resena": None, "archivado": False}   # la reseña del último vuelo, para el historial
_vuelo = {"embarque": False, "cinturones": False, "fase_desde": None,
          "en_pista": False, "bienvenida_aire": False,   # vuelo empezado en la pista
          "ya_llego": False,     # parado en la puerta donde terminó el vuelo (ver _toca_bienvenida)
          "senal": None, "senal_vista": False}   # señal de cinturones del avión (ver senal_cinturones)
# Elegidos a mano en la pestaña Anuncios ("por si la detección falla"). La aerolínea a mano
# solo vale sin viaje del despacho (el despacho sabe con quién vuelas); el idioma, siempre.
manual = {"aerolinea": None, "idioma": None}
_rotacion = {}             # clave -> cuántas veces se usó (para no repetir la misma frase)
# Debounce / histéresis para detección automática de ruta desde MSFS (evita reinicios por planes a medio cargar)
MSFS_AUTO_HITS = 2
MSFS_SOLTAR_HITS = 10      # vueltas (s) sin plan antes de soltar un vuelo rápido de MSFS
_msfs_auto = {"cand": None, "hits": 0}
_COMANDOS_VOZ_CACHE = {}
_ultimos_comandos_mono = {}
_ultimo_comando_voz = {}
_estado_voz_flags = {
    "abordando": False, "cabina_preparada_despegue": False,
    "cabina_preparada_aterrizaje": False, "turbulencia_avisada": False,
    "demora_comunicada": False, "desvio_comunicado": False,
}
_turnaround = {}


# Vuelo especial del tramo ya calculado; `forzado` lo pone solo el avión de prueba
_especial = {"clave": None, "valor": None, "forzado": None}


def _turnaround_vacio():
    return {
        "etapa": "llegada_cerrada",
        "tramo_cerrado": False,
        "combustible_objetivo_override": None,
        "listas_verificacion": {
            "puertas_ok": False,
            "combustible_ok": False,
            "manifiesto_ok": False,
            "meteorologia_ok": False,
        },
        "embarque_ok": False,
        "advertencia": None,
        "despachado": False,
        "duenio": None,          # viaje|tramo que se está cerrando: en otro, la escala empieza de cero
    }


_turnaround.update(_turnaround_vacio())


# ----------------------------------------------------------------------------
# Números y horas dichos en voz alta
# ----------------------------------------------------------------------------

_UNIDADES = ["", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
             "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
             "dieciocho", "diecinueve", "veinte", "veintiún", "veintidós", "veintitrés",
             "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
             "veintinueve"]
_DECENAS = {3: "treinta", 4: "cuarenta", 5: "cincuenta"}


def _miles_es(n):
    if n < 30:
        return _UNIDADES[n]
    d, u = divmod(n, 10)
    return _DECENAS[d] + ((" y " + _UNIDADES[u]) if u else "")


def altitud_hablada(pies, idioma="es"):
    """33000 -> "treinta y tres mil pies". Redondea a 500. La voz del iPad lee "33.000"
    como "treinta y tres punto cero cero cero" según la voz: en palabras no falla."""
    if pies is None or pies < 500:
        return None
    n = int(round(pies / 500.0)) * 500
    if idioma != "es":
        return "{:,} feet".format(n)
    miles, resto = divmod(n, 1000)
    if miles >= 60:
        return "{} pies".format(n)
    partes = []
    if miles:
        partes.append("mil" if miles == 1 else _miles_es(miles) + " mil")
    if resto:
        partes.append("quinientos")
    return " ".join(partes) + " pies"


def hora_txt(seg):
    if seg is None:
        return None
    m = int(round(seg / 60.0)) % 1440
    return "{:d}:{:02d}".format(m // 60, m % 60)


def saludo(seg, idioma="es"):
    h = ((seg or 36000) / 3600.0) % 24
    if idioma == "en":
        return "Good morning" if 4 <= h < 12 else ("Good afternoon" if h < 18 else "Good evening")
    return "Buenos días" if 4 <= h < 12 else ("Buenas tardes" if h < 19 else "Buenas noches")


# Tabla declarativa de guardas por anuncio (Fase 2): evita reproducir anuncios fuera de
# ventana válida (p. ej. "embarque" o "seguridad" al arrancar en pista o a 4x ya en ascenso).
GUARDAS_ANUNCIOS = {
    "embarque":       {"fases_permitidas": ("puerta",), "alt_min_ft": None, "alt_max_ft": 15000, "vs_min": -300, "vs_max": 300, "requiere_tierra": True,  "ttl_ms": 45000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "seguridad":      {"fases_permitidas": ("puerta", "rodaje_salida"), "alt_min_ft": None, "alt_max_ft": 15000, "vs_min": -300, "vs_max": 300, "requiere_tierra": True,  "ttl_ms": 45000, "prioridad": 2, "invalidar_en_cambio_fase": True},
    "despegue":       {"fases_permitidas": ("rodaje_salida", "despegue"), "alt_min_ft": None, "alt_max_ft": 15000, "vs_min": None, "vs_max": None, "requiere_tierra": None, "ttl_ms": 25000, "prioridad": 2, "invalidar_en_cambio_fase": True},
    "cinturones":     {"fases_permitidas": ("despegue", "ascenso", "crucero"), "alt_min_ft": 1500, "alt_max_ft": None, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 40000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "cinturones_on":  {"fases_permitidas": ("ascenso", "crucero", "descenso", "aproximacion"), "alt_min_ft": 500, "alt_max_ft": None, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 30000, "prioridad": 2, "invalidar_en_cambio_fase": False},
    "bienvenida_aire": {"fases_permitidas": ("ascenso", "crucero"), "alt_min_ft": 1500, "alt_max_ft": None, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 50000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "crucero":        {"fases_permitidas": ("crucero",), "alt_min_ft": 2500, "alt_max_ft": None, "vs_min": -800, "vs_max": 800, "requiere_tierra": False, "ttl_ms": 60000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "servicio":       {"fases_permitidas": ("crucero",), "alt_min_ft": 2500, "alt_max_ft": None, "vs_min": -800, "vs_max": 800, "requiere_tierra": False, "ttl_ms": 60000, "prioridad": 0, "invalidar_en_cambio_fase": True},
    "servicio_corto": {"fases_permitidas": ("crucero",), "alt_min_ft": 2500, "alt_max_ft": None, "vs_min": -800, "vs_max": 800, "requiere_tierra": False, "ttl_ms": 60000, "prioridad": 0, "invalidar_en_cambio_fase": True},
    "servicio_largo": {"fases_permitidas": ("crucero",), "alt_min_ft": 2500, "alt_max_ft": None, "vs_min": -800, "vs_max": 800, "requiere_tierra": False, "ttl_ms": 60000, "prioridad": 0, "invalidar_en_cambio_fase": True},
    "capitan_vuelo":  {"fases_permitidas": ("crucero",), "alt_min_ft": 2500, "alt_max_ft": None, "vs_min": -1000, "vs_max": 1000, "requiere_tierra": False, "ttl_ms": 60000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "frontera":       {"fases_permitidas": ("ascenso", "crucero", "descenso"), "alt_min_ft": 1500, "alt_max_ft": None, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 60000, "prioridad": 0, "invalidar_en_cambio_fase": False},
    "turbulencia":    {"fases_permitidas": ("ascenso", "crucero", "descenso", "aproximacion"), "alt_min_ft": 500, "alt_max_ft": None, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 30000, "prioridad": 2, "invalidar_en_cambio_fase": False},
    "turbulencia_fin": {"fases_permitidas": ("ascenso", "crucero", "descenso", "aproximacion"), "alt_min_ft": 500, "alt_max_ft": None, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 40000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "descenso":       {"fases_permitidas": ("descenso", "aproximacion"), "alt_min_ft": None, "alt_max_ft": None, "vs_min": None, "vs_max": 500, "requiere_tierra": False, "ttl_ms": 50000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "aproximacion":   {"fases_permitidas": ("aproximacion",), "alt_min_ft": None, "alt_max_ft": 18000, "vs_min": None, "vs_max": 1000, "requiere_tierra": False, "ttl_ms": 35000, "prioridad": 2, "invalidar_en_cambio_fase": True},
    "motor_y_al_aire": {"fases_permitidas": ("aproximacion", "ascenso", "aterrizaje"), "alt_min_ft": None, "alt_max_ft": 15000, "vs_min": None, "vs_max": None, "requiere_tierra": False, "ttl_ms": 25000, "prioridad": 3, "invalidar_en_cambio_fase": False},
    "rodaje_llegada": {"fases_permitidas": ("aterrizaje", "rodaje_llegada", "llegada"), "alt_min_ft": None, "alt_max_ft": 15000, "vs_min": -500, "vs_max": 500, "requiere_tierra": True,  "ttl_ms": 45000, "prioridad": 1, "invalidar_en_cambio_fase": True},
    "llegada":        {"fases_permitidas": ("llegada",), "alt_min_ft": None, "alt_max_ft": 15000, "vs_min": -300, "vs_max": 300, "requiere_tierra": True,  "ttl_ms": 60000, "prioridad": 1, "invalidar_en_cambio_fase": True},
}


def guarda_anuncio(clave):
    return GUARDAS_ANUNCIOS.get(clave, {"fases_permitidas": None, "alt_min_ft": None, "alt_max_ft": None,
                                        "vs_min": None, "vs_max": None, "requiere_tierra": None,
                                        "ttl_ms": 45000, "prioridad": 1, "invalidar_en_cambio_fase": False})


def anuncio_permitido(clave, fase, muestra):
    """Evalúa las precondiciones de `GUARDAS_ANUNCIOS` contra fase y telemetría actual."""
    g = GUARDAS_ANUNCIOS.get(clave)
    if not g or not muestra:
        return True
    if g["fases_permitidas"] and fase and fase not in g["fases_permitidas"]:
        return False
    en_tierra = muestra.get("on_ground")
    if g["requiere_tierra"] is True and en_tierra is False:
        return False
    if g["requiere_tierra"] is False and en_tierra is True:
        return False
    alt = muestra.get("alt")
    if alt is not None:
        try:
            alt_f = float(alt)
            if g["alt_min_ft"] is not None and alt_f < g["alt_min_ft"]:
                return False
            if g["alt_max_ft"] is not None and alt_f > g["alt_max_ft"]:
                return False
        except (TypeError, ValueError):
            pass
    vs = muestra.get("vs")
    if vs is not None:
        try:
            vs_f = float(vs)
            if g["vs_min"] is not None and vs_f < g["vs_min"]:
                return False
            if g["vs_max"] is not None and vs_f > g["vs_max"]:
                return False
        except (TypeError, ValueError):
            pass
    return True


def _aeropuerto_por_icao(icao):
    if not icao:
        return None
    cod = str(icao).strip().upper()
    for a in navdata.NAV.get("airports") or []:
        if (a.get("icao") or "").upper() == cod:
            return a
    return None


def _geo_desde_telemetria(estado_sim):
    """Resuelve origen/destino/destino_pos desde el plan activo de MSFS o telemetría actual,
    sin imponer nunca una ciudad fija ajena al vuelo (fallback neutral None)."""
    out = {}
    if not estado_sim:
        return out
    fp = estado_sim.get("fplan") or {}
    ap_orig = _aeropuerto_por_icao(fp.get("from_icao") or estado_sim.get("origen_icao"))
    ap_dest = _aeropuerto_por_icao(fp.get("to_icao") or estado_sim.get("destino_icao"))
    # El punto que sigue solo es el destino si es el último del plan. Antes valía cualquiera: saliendo de Medellín para
    # Rionegro, el primero del plan quedaba al lado de Medellín y la app decía que ibas a Medellín (2027-01-01)
    ultimo = fp.get("index") is None or not fp.get("count") or fp["index"] >= fp["count"] - 1
    if not ap_dest and ultimo and isinstance(fp.get("next"), (list, tuple)) and len(fp["next"]) >= 2:
        ap_dest = buscar_lugar(fp["next"][0], fp["next"][1], max_nm=25.0)
    if not ap_orig and estado_sim.get("lat") is not None and estado_sim.get("lon") is not None and estado_sim.get("on_ground"):
        ap_orig = buscar_lugar(estado_sim["lat"], estado_sim["lon"], max_nm=20.0)
    if ap_orig:
        out["origen"] = ap_orig.get("city") or ap_orig.get("name") or ap_orig.get("icao")
    elif estado_sim.get("origen_nombre"):
        out["origen"] = estado_sim.get("origen_nombre")
    if ap_dest:
        out["destino"] = ap_dest.get("city") or ap_dest.get("name") or ap_dest.get("icao")
        if ap_dest.get("lat") is not None and ap_dest.get("lon") is not None:
            out["destino_pos"] = (ap_dest["lat"], ap_dest["lon"])
    elif estado_sim.get("destino_nombre"):
        out["destino"] = estado_sim.get("destino_nombre")
    return out


# ----------------------------------------------------------------------------
# Contexto (aerolínea, vuelo, destino) y armado de textos
# ----------------------------------------------------------------------------

# Solo lo cambia el avión de prueba (tools/prueba_cabina.py): con otro avión elegido en su botón, la aerolínea es la
# de esa librea aunque el viaje sea de otra. En un vuelo de verdad manda el viaje.
aerolinea_de_la_librea = False


def contexto(estado_sim, est_despacho=None):
    """Datos para los textos. El despacho manda si hay viaje activo; sin despacho, intenta
    el plan de vuelo activo de MSFS / telemetría real con fallback neutral (nunca una ciudad fija)."""
    est_despacho = est_despacho or {}
    ctx = {"slug": None, "aerolinea": None, "vuelo": None, "origen": None, "destino": None,
           "origen_icao": None, "destino_icao": None, "origen_fuente": None, "callsign": None,
           "llegada": None, "destino_pos": None, "destino_elev": None, "sta": None, "tipo": None}
    # Un viaje con otro avión cargado (un Pilatus sobre el viaje de Avianca) no manda: la
    # cabina es la del avión que de verdad está en MSFS. El viaje sigue esperando.
    if despacho.viaje_activo(est_despacho) and not despacho.avion_ajeno(est_despacho["viaje"], estado_sim):
        v = est_despacho["viaje"]
        idx_t = est_despacho.get("tramo", 0)
        t = v["tramos"][idx_t]
        res_j = v.get("resumen_jornada") or {}
        total_t = len(v.get("tramos") or [])
        modo_j = v.get("modo_jornada") or res_j.get("modo") or "dia_normal"
        horas_srv = res_j.get("horas_servicio_estimadas")
        fin_j = bool((idx_t + 1) >= total_t and (v.get("fin_jornada") or res_j.get("fin_jornada") or modo_j == "vuelo_rapido"))
        ctx.update(slug=v.get("aerolinea"), aerolinea=v.get("aerolinea_nombre"),
                   vuelo=t.get("vuelo"), origen=t.get("origen_nombre"),
                   destino=t.get("destino_nombre"), origen_icao=t.get("origen"),
                   destino_icao=t.get("destino"), origen_fuente=v.get("origen_fuente", "despacho"),
                   callsign=v.get("callsign") or t.get("vuelo"),
                   llegada=hora_txt(t.get("sta")), nm=t.get("nm"),
                   sta=t.get("sta"), tipo=v.get("tipo"), carga=t.get("carga"),
                   tipo_viaje=v.get("tipo_viaje"), pax_evento=t.get("pax_evento"), espero_conexion=t.get("espero_conexion"),
                   motivo_asignacion=t.get("motivo_asignacion") or v.get("motivo_asignacion"),
                   equipo_tipico=t.get("equipo_tipico"),
                   tipo_ruta_catalogo=t.get("tipo_ruta_catalogo"),
                   pack_audio_aerolinea=t.get("pack_audio_aerolinea"),
                   origen_plan=v.get("origen_plan") or v.get("origen_fuente", "despacho"),
                   aviso_compatibilidad=t.get("aviso_compatibilidad") or v.get("aviso_compatibilidad"),
                   modo_jornada=modo_j,
                   indice_tramo_jornada=idx_t + 1,
                   total_tramos_jornada=total_t,
                   horas_servicio_estimadas=horas_srv,
                   fin_jornada=fin_j)
        if t.get("destino_lat") is not None and t.get("destino_lon") is not None:
            ctx["destino_pos"] = (t["destino_lat"], t["destino_lon"])
        if aerolinea_de_la_librea:
            slug = flota.identificar(estado_sim.get("atc_airline") or "", estado_sim.get("aircraft") or "")
            if slug != ctx["slug"]:      # el número de vuelo del viaje es de la otra aerolínea
                ctx.update(slug=slug, aerolinea=flota.nombre_aerolinea(slug) if slug else None, vuelo=None, callsign=None)
    else:
        slug = flota.identificar(estado_sim.get("atc_airline") or "", estado_sim.get("aircraft") or "")
        if slug:
            ctx.update(slug=slug, aerolinea=flota.nombre_aerolinea(slug))
        ctx.update(_geo_desde_telemetria(estado_sim))
        if _pasajeros.desvio and _pasajeros.desvio.get("desvio"):
            ctx["destino"] = _pasajeros.desvio.get("nombre_alterno") or ctx.get("destino")
            ctx["destino_icao"] = _pasajeros.desvio.get("destino_alterno") or ctx.get("destino_icao")
            alterno = _aeropuerto_por_icao(ctx["destino_icao"])      # la posición también: seguía contando lo que faltaba al de antes
            if alterno:
                ctx["destino_pos"] = (alterno["lat"], alterno["lon"])
    # Categoría del avión (para el modo Auto y los cortes del aterrizaje): el del despacho,
    # si no el ICAO que trae el avión cargado, si no por el peso máximo.
    # El avión cargado manda sobre el del viaje cuando se lo reconoce (en un vuelo rápido de
    # MSFS el viaje puede llevar el tipo de otro avión hasta el próximo plan).
    tipo = (flota.normalizar_tipo(estado_sim.get("ac_icao") or "", estado_sim.get("aircraft") or "")
            or ctx["tipo"])
    ctx["tipo"] = tipo or None   # cabina del mapa de asientos
    ctx["carga_util_lb"] = estado_sim.get("carga_util_lb")
    ctx["mtow_lb"] = estado_sim.get("ac_mtow_lb")
    ctx["categoria"] = flota.categoria_avion(tipo, estado_sim.get("ac_mtow_lb"))
    if manual["aerolinea"] and not despacho.viaje_activo(est_despacho):
        ctx.update(slug=manual["aerolinea"], aerolinea=flota.nombre_aerolinea(manual["aerolinea"]))
    info = flota.AEROLINEAS.get(ctx["slug"] or "", {})
    idioma = manual["idioma"] or info.get("idioma", "es")
    ctx["idioma"] = idioma if idioma in ("es", "en") else "en"   # fr/de: en inglés
    ctx["estilo"] = info.get("estilo", "completo" if ctx["slug"] else "*")
    if flota.es_carguero(estado_sim.get("aircraft") or "", estado_sim.get("atc_airline") or ""):
        ctx["estilo"] = "carga"     # un 747 de carga no lleva pasajeros, sea de quien sea
    if ctx.get("tipo_viaje") == "carga":
        ctx["estilo"] = "carga"     # viaje de carga (2026-12-21): sin pasajeros, con manifiesto
    if ctx.get("tipo_viaje") == "evento" and not ctx.get("pax_evento"):
        ctx["estilo"] = "carga"     # una entrega, por ejemplo: solo va la tripulación
    pais = info.get("pais", "CO")
    if ctx["idioma"] == "es":
        ctx["voz"] = "es-ES" if pais == "ES" else "es-MX"   # Mónica / Paulina en el iPad
    else:
        ctx["voz"] = "en-GB" if pais == "GB" else "en-US"
    seg = estado_sim.get("local_time")
    ctx["hora_local"] = hora_txt(seg)
    ctx["hora_seg"] = seg        # la ocupación depende de la hora de salida
    ctx["saludo"] = saludo(seg, ctx["idioma"])
    ctx["altitud"] = altitud_hablada(estado_sim.get("alt"), ctx["idioma"])
    _hora_de_llegada(ctx, estado_sim)
    ap_pais = _aeropuerto_por_icao(ctx.get("destino_icao") or ctx.get("origen_icao"))
    ctx["pais"] = (ap_pais.get("country") if ap_pais else None) or None
    if ap_pais and ctx.get("destino_icao"):
        ctx["destino_elev"] = crucero._num(ap_pais.get("elev_ft"))
    ctx["pais_destino"] = ctx["pais"]
    ctx["motivo_desembarque"] = _pasajeros.motivo_desembarque
    ctx["ultimo_comando_voz"] = dict(_ultimo_comando_voz) if _ultimo_comando_voz else None
    return ctx


def _hora_de_llegada(ctx, est):
    """La llegada se dice en la hora del destino. `huso_s`: la del destino contra la Zulu; `huso`: «hora de Japón», solo si
    allá es otra hora que donde salió, que en un vuelo nacional sobra."""
    d = husos.de(ctx.get("destino_icao"))
    if not d:
        return
    ctx["huso_s"] = d["s"]
    o, salida = husos.de(ctx.get("origen_icao")), (est.get("despegue") or {}).get("huso_s")
    sale = o["s"] if o else salida
    if sale is None or sale == d["s"]:
        return
    ctx["huso"] = d["hora_de"] if ctx["idioma"] == "es" else d["en"]
    if ctx.get("sta") is not None:
        ctx["llegada"] = hora_txt((ctx["sta"] + d["s"] - sale) % 86400)


def _eta_dicha(ctx):
    """La llegada con su huso, para quien la repite suelta (los pasajeros y la charla)."""
    return ", ".join(x for x in (ctx.get("llegada"), ctx.get("huso")) if x) if ctx.get("llegada") else None


_CAMPO = re.compile(r"\{(\w+)\}")
_OPCIONAL = re.compile(r"\[([^\[\]]*)\]")


def rellenar(plantilla, datos):
    """{campo} -> valor; [ ... ] se borra entero si adentro falta algún campo. Los
    corchetes se pueden anidar ("[ a {destino}[ hacia las {llegada}].]": la hora solo
    si hay destino). Soporta alias {numero_vuelo} <-> {vuelo} y garantiza cero placeholders huérfanos."""
    d = dict(datos or {})
    if d.get("vuelo") and not d.get("numero_vuelo"):
        d["numero_vuelo"] = d["vuelo"]
    elif d.get("numero_vuelo") and not d.get("vuelo"):
        d["vuelo"] = d["numero_vuelo"]

    def opcional(m):
        trozo = m.group(1)
        if any(not d.get(c) for c in _CAMPO.findall(trozo)):
            return ""
        return _CAMPO.sub(lambda c: str(d[c.group(1)]), trozo)
    texto, antes = plantilla, None
    while texto != antes:          # de adentro hacia afuera
        antes, texto = texto, _OPCIONAL.sub(opcional, texto)
    if any(not d.get(c) for c in _CAMPO.findall(texto)):
        return None
    texto = _CAMPO.sub(lambda c: str(d[c.group(1)]), texto)
    if _CAMPO.search(texto):
        return None
    texto = re.sub(r"\s+([.,!?;:])", r"\1", re.sub(r"\s{2,}", " ", texto))
    return re.sub(r"\.{2,}", ".", texto).strip()   # "pies.." cuando se omitió lo del medio


# Memoria corta anti-repetición de variantes de anuncios (por fase + historial global)
ultimas_variantes_anuncio = {"por_fase": {}, "global": []}
_anuncio_mono_t = {}
_ANUNCIO_MEM_FASE_MAX = 4
_ANUNCIO_MEM_GLOBAL_MAX = 12
_ALIAS_FASE_ANUNCIO = {
    "seguridad": "rodaje_salida",
    "crucero": "crucero_normal",
    "llegada": "desembarque",
    "cinturones": "crucero_normal",
    "cinturones_on": "cinturones_despegue",
}


def seleccionar_variante_anuncio(fase, ctx=None, estado_pax=None, memoria=None, t_mono=None, cooldown_s=0.0):
    """Selecciona una variante contextual de `anuncios.json['variantes_contextuales']` con
    anti-repetición por fase/global, cooldown por reloj monotónico y respaldo local limpio."""
    c = dict(ctx or {})
    if c.get("estilo") == "carga":
        return None
    clave = str(fase or "").strip().lower()
    banco_raiz = TEXTOS.get("variantes_contextuales") or {}
    if clave not in banco_raiz:
        clave = _ALIAS_FASE_ANUNCIO.get(clave, clave)
    cubos = banco_raiz.get(clave)
    if not isinstance(cubos, dict):
        return None

    ahora_m = time.monotonic() if t_mono is None else float(t_mono)
    if cooldown_s and cooldown_s > 0:
        ult_m = _anuncio_mono_t.get(clave)
        if ult_m is not None and (ahora_m - ult_m) < float(cooldown_s):
            return None

    pax = estado_pax if isinstance(estado_pax, dict) else {}
    perfil = str(pax.get("perfil_vuelo") or c.get("perfil_vuelo") or "carrera").strip().lower()
    tono = str(pax.get("tono_humor") or c.get("tono_humor") or "broma_cabina").strip().lower()
    num_tramo = int(pax.get("numero_tramo") or c.get("numero_tramo") or 1)
    fatiga = float(pax.get("nivel_fatiga") or c.get("nivel_fatiga") or 0.0)
    prop_con = pax.get("proporcion_conexion")
    cat_prev = pax.get("categoria_ruta_previa")
    clima = pax.get("clima") or c.get("clima")
    clima_adv = bool(isinstance(clima, dict) and clima.get("etiqueta") in (
        "tormenta", "lluvia_ligera", "neblina_baja_visibilidad", "viento_cruzado_fuerte"
    ))
    encadenado_ok = (num_tramo >= 2 or fatiga >= 0.45) and not (cat_prev == "regional_terminal" and prop_con == 0.0)

    orden_cubos = []
    if clima_adv and "clima_adverso" in cubos:
        orden_cubos.append("clima_adverso")
    if encadenado_ok and "encadenado_fatiga" in cubos:
        orden_cubos.append("encadenado_fatiga")
    if perfil == "casual_hermano" and "casual_hermano" in cubos:
        orden_cubos.append("casual_hermano")
    if tono in ("crudo_controlado", "broma_cabina") and tono in cubos:
        orden_cubos.append(tono)
    if perfil == "carrera" and "carrera" in cubos:
        orden_cubos.append("carrera")
    if "base" in cubos:
        orden_cubos.append("base")

    candidatas = []
    for cubo in orden_cubos:
        for tpl in cubos.get(cubo) or ():
            resuelto = rellenar(tpl, c)
            if resuelto:
                fmt = pasajeros._formatear_ritmo_tts(resuelto)
                if fmt and fmt not in candidatas:
                    candidatas.append(fmt)
    if not candidatas:
        return None

    mem = ultimas_variantes_anuncio if memoria is None else memoria
    por_fase = mem.setdefault("por_fase", {})
    rec_fase = list(por_fase.get(clave) or ())
    rec_glob = list(mem.get("global") or ())

    frescas = [t for t in candidatas if t not in rec_fase and t not in rec_glob]
    if not frescas:
        frescas = [t for t in candidatas if t not in rec_fase]
    if not frescas:
        ultima = rec_fase[-1] if rec_fase else None
        sin_ultima = [t for t in candidatas if t != ultima]
        frescas = sin_ultima or candidatas

    elegida = frescas[0]
    rec_fase.append(elegida)
    por_fase[clave] = rec_fase[-_ANUNCIO_MEM_FASE_MAX:]
    rec_glob.append(elegida)
    mem["global"] = rec_glob[-_ANUNCIO_MEM_GLOBAL_MAX:]
    _anuncio_mono_t[clave] = ahora_m
    return elegida


def armar(clave, ctx, rotacion=None):
    """Texto del anuncio `clave` para este contexto, o None si no corresponde (aerolínea
    de carga: no hay pasajeros). Va rotando entre las variantes que sirven."""
    if ctx.get("estilo") == "carga" and not str(clave).startswith("evento_"):     # esos los dice el copiloto
        return None
    if ctx.get("usar_variantes"):
        v = seleccionar_variante_anuncio(clave, ctx)
        if v:
            return v
    rotacion = _rotacion if rotacion is None else rotacion
    por_estilo = TEXTOS.get(ctx.get("idioma", "es"), TEXTOS["es"]).get(clave) or {}
    variantes = list(por_estilo.get(ctx.get("estilo"), [])) or list(por_estilo.get("*", []))
    textos = [x for x in (rellenar(p, ctx) for p in variantes) if x]
    if not textos:   # al estilo le faltan datos (p. ej. sin aerolínea): las genéricas
        textos = [x for x in (rellenar(p, ctx) for p in por_estilo.get("*", [])) if x]
    if not textos:
        return seleccionar_variante_anuncio(clave, ctx)
    n = rotacion.get(clave, 0)
    rotacion[clave] = n + 1
    return textos[n % len(textos)]


# ----------------------------------------------------------------------------
# Eventos del detector -> anuncios
# ----------------------------------------------------------------------------

_POR_FASE = {"rodaje_salida": "seguridad", "despegue": "despegue", "crucero": "crucero",
             "descenso": "descenso", "aproximacion": "aproximacion",
             "rodaje_llegada": "rodaje_llegada", "llegada": "llegada"}


def claves_de_eventos(eventos, t, vuelo=None):   # t: reloj de sim del detector
    """Qué anuncios tocan con estos eventos. `vuelo` guarda lo ya dicho en este vuelo
    (embarque, cinturones) para no repetirlo."""
    vuelo = _vuelo if vuelo is None else vuelo
    claves = []
    for e in eventos:
        if e["evento"] == "fase":
            vuelo["fase_desde"] = t
            if e["fase"] in ("puerta", "llegada") or e.get("nuevo_vuelo") or e.get("en_pista"):
                vuelo["cinturones"] = False
                vuelo["senal_vista"] = False
                vuelo["en_pista"] = vuelo["bienvenida_aire"] = False
            if e.get("en_pista"):
                # Empezó en la pista: no hay embarque ni seguridad; solo el "tripulación,
                # asientos para el despegue" al momento, y la bienvenida ya en el aire.
                vuelo["embarque"] = vuelo["en_pista"] = True
                claves.append("despegue")
                continue
            if e["fase"] == "puerta":
                vuelo["embarque"] = False
            if e.get("silencioso"):
                continue
            clave = _POR_FASE.get(e["fase"])
            if clave == "despegue" and vuelo.get("en_pista"):
                clave = None             # ya se dijo al empezar en la pista
            if clave == "crucero" and not vuelo["cinturones"] and not vuelo.get("senal_vista"):
                vuelo["cinturones"] = True
                claves.append("cinturones")
            if clave:
                claves.append(clave)
            if e["fase"] == "rodaje_salida":
                vuelo["embarque"] = True   # ya salió: la bienvenida no tiene sentido
        elif e["evento"] == "10k_subiendo" and not vuelo["cinturones"] and not vuelo.get("senal_vista"):
            vuelo["cinturones"] = True
            claves.append("cinturones")
        elif e["evento"] == "motor_y_al_aire":
            claves.append("motor_y_al_aire")
    return claves


def senal_cinturones(valor, en_aire, fase, vuelo=None):
    """La señal de cinturones del avión (CABIN SEATBELTS ALERT SWITCH). Muchos aviones de
    terceros no la conectan y queda siempre apagada: solo se le cree si se la vio prendida
    en este vuelo (`senal_vista`). Mientras no, mandan los 10.000 ft (claves_de_eventos).
    Prendida -> apagada en el aire, subiendo o en crucero: "cinturones". Apagada ->
    prendida en crucero (después de haberla apagado): "cinturones_on"."""
    vuelo = _vuelo if vuelo is None else vuelo
    if valor is None:
        return []
    valor, antes, claves = bool(valor), vuelo.get("senal"), []
    vuelo["senal"] = valor
    if valor:
        vuelo["senal_vista"] = True
        if antes is False and en_aire and fase == "crucero" and vuelo["cinturones"]:
            vuelo["cinturones"] = False        # al apagarla otra vez, se vuelve a avisar
            claves.append("cinturones_on")
    elif antes and vuelo.get("senal_vista") and en_aire and fase in ("despegue", "ascenso", "crucero") \
            and not vuelo["cinturones"]:
        vuelo["cinturones"] = True
        claves.append("cinturones")
    return claves


# ----------------------------------------------------------------------------
# Lugares para "estamos pasando a 20 millas al este de Montería"
# ----------------------------------------------------------------------------

_ciudades = {"n": -1, "lista": []}


def ciudades():
    """Los aeropuertos que cuentan como ciudad: medianos y grandes con municipio (son ciudades que la
    gente conoce; los pequeños son fincas y pistas de nombre raro). Se rehace si cambia la base."""
    aps = navdata.NAV.get("airports") or []
    if _ciudades["n"] != len(aps):
        _ciudades["lista"] = [a for a in aps if a.get("type") in ("medium_airport", "large_airport")
                              and a.get("city")]
        _ciudades["n"] = len(aps)
    return _ciudades["lista"]


def buscar_lugar(lat, lon, max_nm=150.0):
    """Ciudad de referencia más cercana."""
    mejor, mejor_d = None, max_nm
    for a in ciudades():
        if abs(a["lat"] - lat) > 3 or abs(a["lon"] - lon) > 3:   # descarte rápido
            continue
        d = crucero.dist_nm(lat, lon, a["lat"], a["lon"])
        if d < mejor_d:
            mejor, mejor_d = a, d
    return mejor


def audio_para(slug, clave, vez=0):
    """Archivo de audio propio para este anuncio, o None. vez: cuál de las variantes."""
    if not slug or os.path.basename(slug) != slug:
        return None
    carpeta = os.path.join(AUDIO_DIR, slug)
    try:
        archivos = sorted(f for f in os.listdir(carpeta)
                          if f.lower().endswith(".mp3") and re.fullmatch(re.escape(clave) + r"(_\d+)?", f[:-4]))
    except OSError:
        return None
    return archivos[vez % len(archivos)] if archivos else None


def _agregar(clave, ctx, t):
    texto = armar(clave, ctx)
    if not texto:
        return None
    vez = _rotacion.get("audio:" + clave, 0)
    archivo = audio_para(ctx.get("slug"), clave, vez)
    if archivo:
        _rotacion["audio:" + clave] = vez + 1
    g = guarda_anuncio(clave)
    with lock_cabina:
        cabina["ultimo_id"] += 1
        a = {"id": cabina["ultimo_id"], "clave": clave, "texto": texto,
             "quien": TEXTOS["quien"].get(clave, "tripulacion"),
             "campana": TEXTOS["campana"].get(clave, 1),
             "idioma": ctx["idioma"], "voz": ctx["voz"], "t": t, "fase": cabina["fase"],
             "ttl_ms": g["ttl_ms"], "prioridad": g["prioridad"],
             # La página botaba todo lo de la fase anterior, aunque aquí se permitiera: así usan la misma regla
             "fases": list(g["fases_permitidas"]) if g["fases_permitidas"] else None,
             "invalidar_en_cambio_fase": g["invalidar_en_cambio_fase"],
             "audio": "/api/cabina/audio/%s/%s" % (ctx["slug"], archivo) if archivo else None}
        cabina["anuncios"].append(a)
        del cabina["anuncios"][:-MAX_ANUNCIOS]
    return a


def _invalidar_anuncios_fase(nueva_fase):
    """Marca como obsoletos los anuncios previos con invalidar_en_cambio_fase que ya no aplican
    a la nueva fase (sin borrar el historial de cabina['anuncios'])."""
    if not nueva_fase:
        return
    with lock_cabina:
        for a in cabina["anuncios"]:
            if not a.get("invalidar_en_cambio_fase") or a.get("fase") == nueva_fase:
                continue
            permitidas = guarda_anuncio(a.get("clave")).get("fases_permitidas")
            if permitidas and nueva_fase not in permitidas:
                a["obsoleto"] = True


# ----------------------------------------------------------------------------
# ¿Sobre una pista? (vuelos empezados en la pista)
# ----------------------------------------------------------------------------
M_POR_GRADO = 111320.0


def en_pista(lat, lon, margen_m=15.0):
    """¿(lat, lon) cae sobre alguna pista de OurAirports? Rectángulo de la pista (largo ×
    ancho, con su rumbo) más un margen. Solo la llama el detector al deducir la fase."""
    for a in navdata.NAV.get("airports") or []:
        if abs(a["lat"] - lat) > 0.06 or abs(a["lon"] - lon) > 0.06 or not a.get("runways"):
            continue
        for r in a["runways"]:
            c = r.get("center")
            if not c:
                continue
            dy = (lat - c[0]) * M_POR_GRADO
            dx = (lon - c[1]) * M_POR_GRADO * math.cos(math.radians(lat))
            h = math.radians(r.get("hdg") or 0.0)
            largo = dx * math.sin(h) + dy * math.cos(h)        # sobre el eje
            ancho = dx * math.cos(h) - dy * math.sin(h)        # de lado
            if abs(largo) <= (r.get("len_m") or 0) / 2 + margen_m and abs(ancho) <= (r.get("wid_m") or 45) / 2 + margen_m:
                return True
    return False


_detector.en_pista = en_pista


def en_puesto(lat, lon):
    """¿(lat, lon) es una puerta o un parqueo del propio juego? Sin la base de Little Navmap, nunca se sabe."""
    try:
        return any(tierra.estacionado(a["icao"], lat, lon) for a in navdata.NAV.get("airports") or []
                   if abs(a["lat"] - lat) <= 0.06 and abs(a["lon"] - lon) <= 0.06 and a.get("icao"))
    except (KeyError, TypeError, ValueError):       # otra petición estaba releyendo esa base
        return False


_detector.en_puesto = en_puesto


def _para_el_detector(muestra, est_despacho):
    """Lo que la telemetría no dice del viaje: a qué altura iba a volar y cuánto falta. Con eso, una parada en la
    subida no es el crucero ni un cambio de nivel el descenso. Sale del contexto de la vuelta anterior."""
    ctx = cabina["contexto"] or {}
    pos, fp = ctx.get("destino_pos"), muestra.get("fplan") or {}
    lat, lon = crucero._num(muestra.get("lat")), crucero._num(muestra.get("lon"))
    tramo = plan_vuelo.tramo_actual(est_despacho or {})
    if tramo and despacho.avion_ajeno(est_despacho["viaje"], muestra):
        tramo = None
    previsto = crucero._num(plan_vuelo.del_tramo(tramo).get("crucero")) or crucero._num(fp.get("crucero_ft"))
    nm = crucero._num((tramo or {}).get("nm"))
    if not previsto and nm:         # un vuelo cortico no sube tanto: su crucero queda más abajo
        previsto = min(ALT_DE_CRUCERO, 10000.0 + 100.0 * nm)
    return {"crucero_previsto": previsto, "elev_destino": ctx.get("destino_elev"),
            "nm_destino": crucero.dist_nm(lat, lon, pos[0], pos[1]) if pos and lat is not None and lon is not None else None}


def _est_a_bordo(est):
    """El despacho como estaba para los que van a bordo. El vuelo se guarda a los 45 s por debajo de 25 nudos,
    casi siempre rodando, y ahí pasa al tramo siguiente: en la puerta se despedían con la ciudad y el
    horario del próximo vuelo (2026-12-24)."""
    i = _tramo_volado["indice"]
    if (i is not None and _detector.fase in ("aterrizaje", "rodaje_llegada", "llegada") and not _vuelo.get("renovada")
            and (est or {}).get("viaje") and _tramo_volado["viaje"] == despacho.clave_viaje(est) and est.get("tramo", 0) > i):
        return dict(est, tramo=i)
    return est


def sincronizar_plan_msfs(muestra, est_despacho=None, guardar=True, hits_min=MSFS_AUTO_HITS, forzar=False):
    """Sincroniza el plan activo de MSFS con despacho y cabina usando debounce de `hits_min` lecturas.
    En tierra reemplaza y reinicia memoria corta/anuncios obsoletos; en vuelo solo actualiza destino/ETA."""
    fp = (muestra or {}).get("fplan") or {}
    orig = despacho._icao_valido(fp.get("from_icao") or fp.get("departure"))
    dest = despacho._icao_valido(fp.get("to_icao") or fp.get("destination"))
    if not orig or not dest or despacho._mismo_aeropuerto(orig, dest):
        _msfs_auto.update(cand=None, hits=0)
        if guardar:
            return _soltar_viaje_msfs_si_toca(muestra, est_despacho)
        return est_despacho, "sin_cambio"
    _msfs_auto["sin_plan"] = 0
    # Protección contra reversión por .PLN viejo tras un desvío activo en vuelo:
    # si ya estamos desviados a un alterno y MSFS sigue reportando el destino original en aire, no pisar el alterno.
    with lock_cabina:
        desv_activo = dict(_pasajeros.desvio) if (_pasajeros.desvio and _pasajeros.desvio.get("desvio")) else None
    if desv_activo and not bool((muestra or {}).get("on_ground")):
        dest_orig = str(desv_activo.get("destino_original") or "").strip().upper()
        dest_alt = str(desv_activo.get("destino_alterno") or "").strip().upper()
        if dest != dest_alt and (dest == dest_orig or (dest_alt and dest != dest_alt)):
            # Solo acepta el nuevo plan si el piloto realmente actualizó MSFS al alterno o a otro nuevo en tierra
            if dest == dest_orig:
                return est_despacho, "desvio_protegido"
    clave = (orig, dest)
    if _msfs_auto["cand"] == clave:
        _msfs_auto["hits"] += 1
    else:
        _msfs_auto.update(cand=clave, hits=1)
    if _msfs_auto["hits"] < max(1, int(hits_min)):
        return est_despacho, "esperando_debounce"

    buscar = lambda cod: (_aeropuerto_por_icao(cod) or despacho.aeropuerto(cod))  # noqa: E731

    def sincronizar(base):
        nuevo, acc = despacho.sincronizar_msfs_auto(base, fp, muestra, buscar_ap=buscar, forzar=forzar)
        return (None if acc == "sin_cambio" else nuevo), (nuevo if acc != "sin_cambio" else base, acc)

    if guardar and est_despacho is None:
        est_nuevo, accion = despacho.mutar(sincronizar)     # relee con el candado puesto
    else:
        _, (est_nuevo, accion) = sincronizar(est_despacho if est_despacho is not None else despacho.cargar())
        if guardar and accion != "sin_cambio":
            with despacho.lock_despacho:
                despacho.guardar(est_nuevo)
    if accion == "sin_cambio":
        return est_nuevo, "sin_cambio"
    if accion in ("creado", "reemplazado"):
        _crucero.reiniciar()
        with lock_cabina:
            _pasajeros.reiniciar_para_ruta_nueva()
            for a in cabina["anuncios"]:
                a["obsoleto"] = True
    elif accion == "actualizado_aerolinea":
        _rotacion.clear()
        with lock_cabina:
            _pasajeros.memoria_anuncios.clear()
            for a in cabina["anuncios"]:
                a["obsoleto"] = True
    ctx = contexto(muestra, est_nuevo)
    with lock_cabina:
        cabina["contexto"] = {
            "aerolinea": ctx["aerolinea"], "destino": ctx["destino"],
            "origen": ctx["origen"], "origen_icao": ctx.get("origen_icao"),
            "destino_icao": ctx.get("destino_icao"), "vuelo": ctx["vuelo"],
            "idioma": ctx["idioma"], "origen_fuente": ctx.get("origen_fuente"),
            "origen_plan": ctx.get("origen_plan"),
            "modo_jornada": ctx.get("modo_jornada"),
            "indice_tramo_jornada": ctx.get("indice_tramo_jornada"),
            "total_tramos_jornada": ctx.get("total_tramos_jornada"),
            "fin_jornada": ctx.get("fin_jornada"),
            "motivo_asignacion": ctx.get("motivo_asignacion"),
            "aviso_compatibilidad": ctx.get("aviso_compatibilidad"),
            "aeronave": ctx.get("tipo"), "pais": ctx.get("pais"),
            "slug": ctx.get("slug"), "destino_pos": ctx.get("destino_pos"),      # ventanilla
            "hora_local": ctx.get("hora_local"), "eta": _eta_dicha(ctx),
        }
    return est_nuevo, accion


def _soltar_viaje_msfs_si_toca(muestra, est_despacho):
    """Sin plan en MSFS un rato seguido: suelta el vuelo rápido que había armado ese plan si
    ya no se está haciendo (despacho.soltar_viaje_msfs). Espera MSFS_SOLTAR_HITS vueltas: el
    plan desaparece unos segundos al cargar un vuelo o reconectar."""
    _msfs_auto["sin_plan"] = _msfs_auto.get("sin_plan", 0) + 1
    if _msfs_auto["sin_plan"] < MSFS_SOLTAR_HITS:
        return est_despacho, "sin_cambio"
    buscar = lambda cod: (_aeropuerto_por_icao(cod) or despacho.aeropuerto(cod))  # noqa: E731

    def soltar(base):
        nuevo, acc = despacho.soltar_viaje_msfs(base, muestra, buscar_ap=buscar,
                                                volado=tramo_sin_archivar(base))
        return (None if acc == "sin_cambio" else nuevo), (nuevo, acc)

    if est_despacho is None:
        est_nuevo, accion = despacho.mutar(soltar)     # relee con el candado puesto
    else:
        _, (est_nuevo, accion) = soltar(est_despacho)
        if accion != "sin_cambio":
            with despacho.lock_despacho:
                despacho.guardar(est_nuevo)
    if accion == "soltado":
        _crucero.reiniciar()
        with lock_cabina:
            _pasajeros.reiniciar_para_ruta_nueva()
            for a in cabina["anuncios"]:
                a["obsoleto"] = True
    return est_nuevo, accion


def _sigue_la_jornada(est_despacho):
    """¿Queda otro tramo después del que se acaba de volar?"""
    _, tramos, idx, _, sig, modo_j, _, _, _ = _info_jornada_turnaround(est_despacho)
    volado = bool(tramos) and (tramos[idx].get("estado") in ("hecho", "desviado") or tramo_sin_archivar(est_despacho))
    return bool(sig and volado and modo_j != "vuelo_rapido")


def _reiniciar_cabina_si_toca(eventos, fase_antes, est_despacho, ctx_t=None):
    """La cabina empieza de cero con cada VUELO, no con cada evento "puerta". Antes, quedarse
    180 s en la escala borraba el desembarque a medias, y salir borraba la gente recién
    embarcada, la fatiga y lo que se hubiera cargado de un guardado."""
    fases_ev = [e for e in eventos if e["evento"] == "fase"]
    if not fases_ev:
        return
    if _vuelo.pop("restaurada", False):
        return                        # primera ubicación después de cargar: respeta lo cargado
    sale = any(e.get("nuevo_vuelo") for e in fases_ev)
    if any(e["fase"] == "puerta" for e in fases_ev) and fase_antes == "llegada":
        with lock_cabina:
            bajando = bool(_pasajeros.desembarque)
        if bajando or _vuelo.get("renovada") or _sigue_la_jornada(est_despacho):
            _vuelo["reinicio_pendiente"] = True      # se hace al salir, no en plena escala
            return
    elif _vuelo.get("reinicio_pendiente") and any(e["fase"] != "puerta" for e in fases_ev):
        sale = True
    if not (sale or any(e["fase"] == "puerta" or e.get("en_pista") for e in fases_ev)):
        return
    # Al archivarse, el despacho ya apunta al tramo que sale: el anterior está "hecho"
    renovada = _vuelo.pop("renovada", False)
    _vuelo["reinicio_pendiente"] = False
    with lock_cabina:
        if sale and (renovada or _sigue_la_jornada(est_despacho)):
            _pasajeros.nuevo_tramo(renovada=renovada, t=ctx_t)
        else:
            _pasajeros.reiniciar()


def vuelo_especial(estado_sim, est_despacho, ctx=None):
    """El vuelo especial del tramo actual (server/especiales.py), o None. Solo en viajes del
    despacho: hace falta un tramo fijo para que dé siempre lo mismo. Se calcula una vez por
    tramo: leer el historial cada segundo sería un desperdicio."""
    if _especial["forzado"]:
        return especiales.armar(_especial["forzado"], (ctx or contexto(estado_sim, est_despacho)).get("destino"))
    if not despacho.viaje_activo(est_despacho or {}) or _pasajeros.perfil_vuelo == "casual_hermano":
        return None
    ctx = ctx or contexto(estado_sim, est_despacho)
    if (ctx.get("estilo") == "carga" or despacho.avion_ajeno(est_despacho["viaje"], estado_sim)
            or pasajeros.PLANOS.get(ctx.get("tipo") or "", {}).get("pasajeros") is False):
        return None
    if est_despacho["viaje"].get("tipo_viaje") == "evento":      # la gente es la del evento, y no se sortea otra cosa
        return especiales.armar("evento_" + est_despacho["viaje"]["evento"], ctx.get("destino"))
    semilla = "%s|%s|%s" % (est_despacho.get("dia"), despacho.clave_viaje(est_despacho), est_despacho.get("tramo", 0))
    clave = (semilla, estado_sim.get("zulu_dia"), ctx.get("destino_icao"))
    if _especial["clave"] != clave:
        from server import flight_store, pasaporte, perfiles     # flight_store importa este módulo
        datos = perfiles.cargar()
        sellos = pasaporte.armar(flight_store.read_history(), perfiles.activo(datos)["id"], datos.get("primero"),
                                 lambda icao: None)["sellos"]
        a, b = (pasajeros._pais_de_icao(ctx.get(k)) for k in ("origen_icao", "destino_icao"))
        _especial.update(clave=clave, valor=especiales.del_vuelo(
            semilla, estado_sim.get("zulu_dia"), bool(a) and a == b, ctx.get("destino_icao"), ctx.get("destino"),
            {s["icao"] for s in sellos}))
    return _especial["valor"]


_evento_dicho = set()            # {"viaje|momento"}: lo que el copiloto ya comentó del evento


def _dice_el_copiloto(eventos_fase, est, ctx):
    """En una entrega no va nadie y no hay anuncios: el copiloto comenta la salida, el crucero
    y la llegada del viaje entero, sin repetirse en las escalas técnicas."""
    if ctx.get("tipo_viaje") != "evento" or ctx.get("pax_evento") or ctx.get("estilo") != "carga":
        return []
    v, i, claves = est["viaje"], est.get("tramo", 0), []
    for e in eventos_fase:
        momento = {"rodaje_salida": "salida", "crucero": "crucero", "llegada": "llegada"}.get(e.get("fase")) if e["evento"] == "fase" else None
        if not momento or i != (len(v["tramos"]) - 1 if momento == "llegada" else 0):
            continue
        marca = "%s|%s|%s" % (est.get("dia"), despacho.clave_viaje(est), momento)
        if marca not in _evento_dicho:
            _evento_dicho.add(marca)
            claves.append("evento_%s_%s" % (v["evento"], momento))
    return claves


def _toca_bienvenida(est_despacho):
    """Parado en la puerta donde acaba de llegar no se embarca a nadie, salvo que haya otro tramo.
    Antes, tres minutos después de cualquier aterrizaje sonaba "bienvenidos a bordo" (2026-12-22)."""
    if not _vuelo.get("ya_llego") or _vuelo.get("renovada"):
        return True
    with lock_cabina:
        bajando = _pasajeros.desembarque
    return _sigue_la_jornada(est_despacho) and (not bajando or bool(bajando.get("completado")))


def procesar(muestra, t, est_despacho=None):
    """Una vuelta: muestra de `state` -> detector -> anuncios nuevos. Devuelve la lista
    de anuncios agregados (para las pruebas)."""
    if (muestra or {}).get("sin_posicion"):
        # En el menú `state` se queda con el último vuelo: el avión seguía "en la puerta" y a los
        # 30 s sonaba la bienvenida. Al volver a un avión empieza a contar de nuevo.
        _detector.paso(dict(muestra, pausado=True), t)
        _vuelo["ya_llego"] = False
        if _vuelo["fase_desde"] is not None:
            _vuelo["fase_desde"] = _detector.t_sim
        return []
    if (muestra or {}).get("fplan") and est_despacho is not None:
        est_despacho, _ = sincronizar_plan_msfs(muestra, est_despacho, guardar=False)
    at = muestra.get("aterrizaje") or {}
    muestra = dict(muestra, toque_fpm=at.get("fpm"), toque_id=at.get("t"), rebotes=at.get("rebotes"),
                   **_para_el_detector(muestra, est_despacho))
    if _vuelo.pop("recargar", False):
        # Se cargó un guardado (o cambió el piloto): el detector se ubica de nuevo donde está
        # el avión. Lo pide otro hilo, por eso se hace acá y no allá.
        _detector.reiniciar()
    fase_antes = _detector.fase
    eventos = _detector.paso(muestra, t)
    # Al despegar o aparecer en otro lado ya es otro vuelo. Sin esto el viaje terminado volvía en cada aterrizaje: después
    # del Guadalajara-México, en San Salvador, Medellín y Rionegro sonó "¡Bienvenidos a Mexico City!" (2027-01-01)
    if any(e["evento"] == "salto" or (e["evento"] == "fase" and e["fase"] in ("despegue", "ascenso")) for e in eventos):
        _tramo_volado.update(viaje=None, indice=None)
    if any(e["evento"] == "toque" for e in eventos):
        va = despacho.viaje_activo(est_despacho or {})
        _tramo_volado.update(viaje=despacho.clave_viaje(est_despacho) if va else None,
                             indice=est_despacho.get("tramo", 0) if va else None)
    with lock_cabina:
        cabina["fase"] = _detector.fase
    if _detector.fase != fase_antes:
        _invalidar_anuncios_fase(_detector.fase)
    for e in eventos:
        if e["evento"] == "salto":
            _vuelo["ya_llego"] = False           # apareció en otro lado: es otro vuelo
        elif e["evento"] == "fase" and e["fase"] != "puerta":
            _vuelo["ya_llego"] = e["fase"] == "llegada"
    claves = claves_de_eventos(eventos, _detector.t_sim)
    claves += senal_cinturones(muestra.get("cinturones"), not muestra.get("on_ground"), _detector.fase)
    if _vuelo.get("en_pista") and "cinturones" in claves and not _vuelo.get("bienvenida_aire"):
        # Empezó en la pista: la bienvenida que no hubo en la puerta, del capitán, al
        # apagar la señal de cinturones (o a los 10.000 ft)
        _vuelo["bienvenida_aire"] = True
        claves.append("bienvenida_aire")
    if any(e["evento"] == "fase" and (e["fase"] in ("puerta", "llegada") or e.get("nuevo_vuelo") or e.get("en_pista"))
           for e in eventos):
        _crucero.reiniciar()
    if (_detector.fase == "puerta" and not _vuelo["embarque"] and _vuelo["fase_desde"] is not None
            and _detector.t_sim - _vuelo["fase_desde"] >= T_EMBARQUE     # segundos de sim
            and _toca_bienvenida(est_despacho)):
        _vuelo["embarque"] = True
        claves.append("embarque")
    # Guardas declarativas por fase/altitud/VS: descarta cualquier anuncio fuera de ventana
    claves = [c for c in claves if anuncio_permitido(c, _detector.fase, muestra)]
    _reiniciar_cabina_si_toca(eventos, fase_antes, est_despacho, ctx_t=t)
    # Otro avión en tierra = otro vuelo: los pasajeros del anterior no se pasan al Pilatus
    # (antes la cabina se rearmaba solo si no había aterrizado todavía con la anterior).
    titulo = (muestra.get("aircraft") or "").strip()
    if titulo and muestra.get("on_ground") and _vuelo.get("avion") not in (None, titulo) \
            and not _vuelo.get("restaurada"):
        _crucero.reiniciar()
        with lock_cabina:
            _pasajeros.reiniciar()
    if titulo:
        _vuelo["avion"] = titulo
    if any(e["evento"] == "fase" and e["fase"] in ("rodaje_salida", "despegue")
           and (not e.get("silencioso") or e.get("en_pista")) for e in eventos):
        # La reseña del vuelo anterior se descarta recién cuando arranca el siguiente: la
        # app archiva ~45 s reales después de quedar quieto, y a 4x o más la cabina ya
        # había pasado a "puerta" (180 s de sim) y la borraba antes.
        with lock_cabina:
            _resultado.update(resena=None, archivado=False)
    a_bordo = _est_a_bordo(est_despacho)
    ctx = contexto(muestra, a_bordo)
    ctx["especial"] = vuelo_especial(muestra, a_bordo, ctx)
    claves += _dice_el_copiloto(eventos, a_bordo, ctx)
    vivos = _crucero.paso(muestra, t, _detector.fase, ctx["destino_pos"], buscar_lugar, ctx["idioma"], ctx.get("huso_s"))
    # Los comentarios quedan en _pasajeros.comentarios; la página los pide por /api/cabina.
    # Bajo el lock: /api/cabina lee el resumen desde el hilo de Flask.
    with lock_cabina:
        cabina["contexto"] = {
            "aerolinea": ctx["aerolinea"], "destino": ctx["destino"],
            "origen_icao": ctx.get("origen_icao"), "destino_icao": ctx.get("destino_icao"),
            "origen": ctx.get("origen"), "vuelo": ctx["vuelo"], "idioma": ctx["idioma"],
            "aeronave": ctx.get("tipo"), "pais": ctx.get("pais"),
            "slug": ctx.get("slug"), "destino_pos": ctx.get("destino_pos"),      # ventanilla
            "hora_local": ctx.get("hora_local"), "eta": _eta_dicha(ctx), "destino_elev": ctx.get("destino_elev"),
            "destino_original": (cabina.get("contexto") or {}).get("destino_original"),
        }
        _pasajeros.paso(muestra, t, _detector.fase, eventos, claves + [c for c, _ in vivos], ctx)
        if any(e.get("llegada_falsa") for e in eventos) and not _resultado["archivado"]:
            _resultado["resena"] = None
        _recordar_vista()
        if _pasajeros.resena is not None:
            _resultado["resena"] = _pasajeros.resena   # si ya se archivó, sigue archivado
        _pasajeros.comentar_especial(_detector.fase)
        _pasajeros.agradecer_espera(ctx.get("espero_conexion"), _detector.fase)
        # El del vuelo especial va pegado a la bienvenida o, si empezó en la pista, al de crucero
        if (_pasajeros.especial and "anuncio" not in _pasajeros.especial_dichos
                and ("embarque" in claves or "crucero" in claves)):
            _pasajeros.especial_dichos.add("anuncio")
            claves.append("especial_" + _pasajeros.especial["clave"])
    _traer_recurrentes(ctx, _detector.fase)
    if not claves and not vivos:
        return []
    nuevos = []
    for c in claves:
        datos = ctx
        if c == "crucero":   # con cuánto falta y la llegada estimada (manda sobre la del horario)
            datos = dict(ctx, **_crucero.datos(muestra, ctx["destino_pos"], None, ctx["idioma"], ctx.get("huso_s")))
        elif c == "descenso" and ctx.get("huso_s") is not None and muestra.get("zulu_time") is not None:
            datos = dict(ctx, hora_local=hora_txt((muestra["zulu_time"] + ctx["huso_s"]) % 86400))      # «allá son las…»: la de allá
        nuevos.append(_agregar(c, datos, t))
    for c, extra in vivos:
        if c == "servicio":
            c = {"corto": "servicio_corto", "largo": "servicio_largo"}.get(extra.get("duracion"), "servicio")
        nuevos.append(_agregar(c, dict(ctx, **extra), t))
    return [a for a in nuevos if a]


def probar(clave, estado_sim, est_despacho=None):
    """Anuncio de prueba (botón del menú): el que se pida, con los datos reales de ahora,
    acoplado a Pasajeros para alterar humor, tensión, memoria y disparar reacción."""
    if clave not in TEXTOS["quien"]:
        return None
    ctx = contexto(estado_sim, est_despacho)
    ctx.update(_crucero.datos(estado_sim, ctx["destino_pos"], buscar_lugar, ctx["idioma"], ctx.get("huso_s")))
    if clave == "frontera" and not ctx.get("pais"):
        lat, lon = (estado_sim or {}).get("lat"), (estado_sim or {}).get("lon")
        ap = buscar_lugar(lat, lon) if (lat is not None and lon is not None) else None
        pais_real = crucero.nombre_pais(ap.get("pais"), ctx["idioma"]) if ap else None
        ctx["pais"] = pais_real or ("el espacio aéreo vecino" if ctx["idioma"] == "es" else "neighboring airspace")
    a = _agregar(clave, ctx, time.time())
    if a:
        with lock_cabina:
            reac = _pasajeros.notificar_anuncio(clave, a["texto"], t=a["t"], fase=cabina.get("fase"))
        if reac:
            a = dict(a, reaccion=reac)
    return a


def cambiar_piloto():
    """Entró otro piloto: ni los pasajeros, ni la escala, ni los avisos del anterior son suyos."""
    _crucero.reiniciar()
    _turnaround.clear()
    _turnaround.update(_turnaround_vacio())
    _tramo_volado.update(viaje=None, indice=None)
    _vuelo.update(renovada=False, reinicio_pendiente=False, restaurada=False, recargar=True, ya_llego=False)
    _especial["clave"] = None        # cada piloto tiene sus destinos conocidos
    with lock_cabina:
        _pasajeros.reiniciar()
        _resultado.update(resena=None, archivado=False)
        for a in cabina["anuncios"]:
            a["obsoleto"] = True


def reiniciar():
    """Vuelta a cero (pruebas)."""
    _detector.reiniciar()
    _crucero.reiniciar()
    _pasajeros.reiniciar()
    _pasajeros.modo = "auto"
    # Sin esto, una prueba que volaba con el hermano dejaba ese modo puesto para las que venían después
    _pasajeros.tono_humor = pasajeros.TONO_HUMOR_DEFECTO
    _pasajeros.perfil_vuelo = pasajeros.PERFIL_VUELO_DEFECTO
    _resultado.update(resena=None, archivado=False)
    _vuelo.update(embarque=False, cinturones=False, fase_desde=None, senal=None, senal_vista=False,
                  en_pista=False, bienvenida_aire=False, ya_llego=False)
    manual.update(aerolinea=None, idioma=None)
    _msfs_auto.update(cand=None, hits=0, sin_plan=0)
    _vuelo["avion"] = None
    _especial.update(clave=None, valor=None, forzado=None)
    _rotacion.clear()
    _ultimos_comandos_mono.clear()
    _ultimo_comando_voz.clear()
    _turnaround.clear()
    _turnaround.update(_turnaround_vacio())
    _tramo_volado.update(viaje=None, indice=None)
    _vuelo.update(recargar=False, restaurada=False, reinicio_pendiente=False, renovada=False)
    for k in _estado_voz_flags:
        _estado_voz_flags[k] = False
    with lock_cabina:
        cabina.update(fase=None, anuncios=[], ultimo_id=0, contexto={})
        _vista.update(n=None, contexto={})


# ----------------------------------------------------------------------------
# Motor determinista de comandos por voz con candados (server/datos/comandos_voz.txt)
# ----------------------------------------------------------------------------

def _norm_voz(texto):
    """Minúsculas, sin tildes ni puntuación ruidosa, espacios colapsados."""
    s = unicodedata.normalize("NFKD", str(texto or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def cargar_comandos_voz(ruta=None, recargar=False):
    """Lee y cachea `server/datos/comandos_voz.txt` ignorando comentarios `#` y líneas vacías."""
    archivo = ruta or COMANDOS_VOZ_FILE
    if not recargar and archivo in _COMANDOS_VOZ_CACHE:
        return _COMANDOS_VOZ_CACHE[archivo]
    comandos = {}
    actual = None
    try:
        with open(archivo, encoding="utf-8") as f:
            lineas = f.readlines()
    except OSError:
        _COMANDOS_VOZ_CACHE[archivo] = {}
        return {}
    for raw in lineas:
        linea = raw.strip()
        if not linea or linea.startswith("#"):
            continue
        if linea.startswith("[") and linea.endswith("]"):
            sec = linea[1:-1].strip().upper()
            if sec == "REGLAS_GLOBALES":
                actual = None
            else:
                actual = {
                    "id": sec,
                    "frases_clave": [],
                    "fases_permitidas": set(),
                    "candados": "",
                    "accion_sistema": "",
                    "anti_rebote_seg": 5.0,
                    "si_bloqueado": "",
                    "respuesta_ok": "",
                    "perfil_hermano": "",
                }
                comandos[sec] = actual
            continue
        if actual is None or ":" not in linea:
            continue
        clave, val = linea.split(":", 1)
        clave = clave.strip().upper()
        val = val.strip()
        if clave == "FRASES_CLAVE":
            actual["frases_clave"] = [f for f in (_norm_voz(x) for x in val.split("|")) if f]
        elif clave == "FASES_PERMITIDAS":
            actual["fases_permitidas"] = {_norm_voz(x).replace(" ", "_") for x in val.split("|") if x.strip()}
        elif clave == "CANDADOS":
            actual["candados"] = val
        elif clave == "ACCION_SISTEMA":
            actual["accion_sistema"] = val
        elif clave == "ANTI_REBOTE_SEG":
            try:
                actual["anti_rebote_seg"] = max(0.0, float(val))
            except ValueError:
                actual["anti_rebote_seg"] = 5.0
        elif clave == "SI_BLOQUEADO":
            actual["si_bloqueado"] = val
        elif clave == "RESPUESTA_OK":
            actual["respuesta_ok"] = val.strip().strip('"').strip("'")
        elif clave == "PERFIL_HERMANO":
            actual["perfil_hermano"] = val
    _COMANDOS_VOZ_CACHE[archivo] = comandos
    return comandos


_FASE_ALIASES_VOZ = {
    "puerta": {"puerta", "tierra", "preflight", "estacionado", "turnaround"},
    "rodaje_salida": {"rodaje_salida", "rodaje", "tierra", "preflight"},
    "rodaje_llegada": {"rodaje_llegada", "rodaje", "tierra", "llegada", "aterrizaje_completado"},
    "llegada": {"llegada", "estacionado", "turnaround", "aterrizaje_completado", "tierra"},
    "estacionado": {"estacionado", "llegada", "turnaround", "puerta", "tierra"},
    "aterrizaje_completado": {"aterrizaje_completado", "llegada", "estacionado", "turnaround"},
    "aterrizaje": {"aterrizaje", "aproximacion", "llegada"},
    "despegue": {"despegue"},
    "ascenso": {"ascenso"},
    "crucero": {"crucero"},
    "descenso": {"descenso"},
    "aproximacion": {"aproximacion"},
    "preflight": {"preflight", "puerta", "tierra"},
    "turnaround": {"turnaround", "llegada", "estacionado", "puerta", "tierra"},
    "tierra": {"tierra", "puerta", "preflight", "estacionado", "turnaround"},
}


def _fase_permitida_voz(fase, permitidas):
    if not permitidas or "todas" in permitidas or not fase:
        return True
    f = _norm_voz(fase).replace(" ", "_")
    aliases = _FASE_ALIASES_VOZ.get(f, {f})
    return bool(aliases & permitidas)


def _eval_atom_candado(atom, tele):
    m = re.match(r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*(==|!=|<=|>=|<|>)\s*(True|False|-?\d+(?:\.\d+)?)\s*$", atom)
    if not m:
        return True
    var, op, lit = m.group(1), m.group(2), m.group(3)
    val = tele.get(var)
    if lit in ("True", "False"):
        tgt = (lit == "True")
        if val is None:
            return False
        return (bool(val) == tgt) if op == "==" else (bool(val) != tgt)
    tgt_f = float(lit)
    if val is None:
        return False
    val_f = float(val)
    if op == "==":
        return val_f == tgt_f
    if op == "!=":
        return val_f != tgt_f
    if op == "<":
        return val_f < tgt_f
    if op == "<=":
        return val_f <= tgt_f
    if op == ">":
        return val_f > tgt_f
    if op == ">=":
        return val_f >= tgt_f
    return False


def _evaluar_candados_voz(expr, tele):
    """Evaluador seguro y determinista para expresiones de CANDADOS en comandos_voz.txt."""
    s = (expr or "").strip()
    if not s or s.lower().startswith("ninguno"):
        return True
    # Resuelve paréntesis más internos iterativamente
    while "(" in s:
        m = re.search(r"\(([^()]+)\)", s)
        if not m:
            break
        sub_ok = _evaluar_candados_voz(m.group(1), tele)
        s = s[:m.start()] + ("__TRUE__" if sub_ok else "__FALSE__") + s[m.end():]
    # Divide por OR de nivel superior
    for rama_or in re.split(r"\bOR\b", s):
        partes_and = re.split(r"\bAND\b", rama_or)
        rama_ok = True
        for p in partes_and:
            tok = p.strip()
            if not tok:
                continue
            if tok == "__TRUE__":
                ok = True
            elif tok == "__FALSE__":
                ok = False
            else:
                ok = _eval_atom_candado(tok, tele)
            if not ok:
                rama_ok = False
                break
        if rama_ok:
            return True
    return False


def _extraer_bloqueo_voz(cmd, tele):
    raw = cmd.get("si_bloqueado") or ""
    m_mot = re.search(r'motivo_rechazo\s*=\s*"([^"]+)"', raw)
    motivo = m_mot.group(1) if m_mot else "condicion_bloqueada"
    if cmd["id"] == "DESEMBARCAR":
        if tele.get("on_ground") is False:
            return motivo, "No es posible desembarcar en vuelo. Estamos en el aire."
        if (tele.get("ground_speed") or 0) >= 15:
            return motivo, "Aún estamos en movimiento. Reduce velocidad y detén la aeronave."
        return motivo, "No es posible desembarcar todavía. Verifica que estemos detenidos en plataforma."
    frases = re.findall(r'"([^"]+)"', raw)
    msg = next((f for f in frases if f != motivo), None) or "Comando bloqueado por seguridad en esta fase."
    return motivo, msg


def _emparejar_comando_voz(texto, comandos):
    norm = _norm_voz(texto)
    if not norm:
        return None
    candidatos = []
    for cid, cmd in comandos.items():
        for frase in cmd["frases_clave"]:
            if not frase:
                continue
            if re.search(r"(?:^|\s)" + re.escape(frase) + r"(?:$|\s)", norm):
                prio_esp = 1 if cid == "CANCELAR_ULTIMO" else 0
                candidatos.append((prio_esp, len(frase), cid))
    if not candidatos:
        return None
    candidatos.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return comandos[candidatos[0][2]]


def forzar_desembarque(motivo="manual_respaldo", estado_sim=None, ahora_mono=None):
    """Desembarque manual de respaldo (o por voz confirmada) con candado físico de seguridad.
    Nunca fuerza desembarque en vuelo (`on_ground == False`) ni con `ground_speed >= 15` kt."""
    est = estado_sim or {}
    gs = est.get("ground_speed") if est.get("ground_speed") is not None else est.get("gs")
    en_tierra = est.get("on_ground")
    if en_tierra is False:
        return {
            "ok": False,
            "motivo_rechazo": "condicion_insegura_desembarque",
            "respuesta_tts": "No es posible desembarcar en vuelo. Estamos en el aire.",
        }
    if gs is not None and float(gs) >= 15.0:
        return {
            "ok": False,
            "motivo_rechazo": "condicion_insegura_desembarque",
            "respuesta_tts": "Aún estamos en movimiento. Reduce velocidad y detén la aeronave.",
        }
    with lock_cabina:
        des = _pasajeros.forzar_desembarque(motivo=motivo, ahora_mono=ahora_mono)
    return {
        "ok": True,
        "motivo_desembarque": _pasajeros.motivo_desembarque,
        "desembarque": des,
        "respuesta_tts": "Recibido. Puertas liberadas e iniciando desembarque de pasajeros.",
    }


def evaluar_comando_voz(texto, estado_sim=None, est_despacho=None, fase=None,
                        ahora_mono=None, ruta_comandos=None):
    """Evalúa una frase del capitán contra `server/datos/comandos_voz.txt`.
    Devuelve None si la frase no corresponde a ningún comando de sistema (para seguir al PA normal),
    o dict `{intencion, aceptado, motivo_rechazo, respuesta_tts}`."""
    comandos = cargar_comandos_voz(ruta_comandos)
    cmd = _emparejar_comando_voz(texto, comandos)
    if not cmd:
        return None
    cid = cmd["id"]
    ahora = time.monotonic() if ahora_mono is None else float(ahora_mono)
    est = estado_sim or {}
    fase_act = fase if fase is not None else cabina.get("fase")

    gs_val = est.get("ground_speed") if est.get("ground_speed") is not None else est.get("gs", 0.0)
    agl_val = est.get("altitud_agl_ft")
    if agl_val is None:
        agl_val = est.get("agl") if est.get("agl") is not None else (0.0 if est.get("on_ground") else est.get("alt", 0.0))
    vs_val = est.get("vertical_speed_abs")
    if vs_val is None:
        vs_val = abs(float(est.get("vs") or 0.0))
    tele = {
        "on_ground": est.get("on_ground"),
        "ground_speed": float(gs_val or 0.0),
        "altitud_agl_ft": float(agl_val or 0.0),
        "vertical_speed_abs": float(vs_val),
        "puerta_abierta": bool(est.get("puerta_abierta", True if est.get("on_ground") else False)),
        "modo_turnaround": bool(est.get("modo_turnaround", _pasajeros.tramo_encadenado > 0)),
    }

    def _registrar(res):
        _ultimo_comando_voz.clear()
        _ultimo_comando_voz.update(res)
        with lock_cabina:
            _pasajeros.ultimo_comando_voz = dict(res)
        return res

    # 1. Anti-rebote con time.monotonic() (nunca sim_time)
    ult = _ultimos_comandos_mono.get(cid)
    if ult is not None and (ahora - ult) < cmd["anti_rebote_seg"]:
        return _registrar({
            "intencion": cid,
            "aceptado": False,
            "motivo_rechazo": "anti_rebote",
            "respuesta_tts": "Comando reciente. Espera unos segundos antes de repetir.",
        })

    # 2. Candados de seguridad + fases permitidas (sin mutar estado si falla)
    fase_ok = _fase_permitida_voz(fase_act, cmd["fases_permitidas"])
    cand_ok = _evaluar_candados_voz(cmd["candados"], tele)
    if not fase_ok or not cand_ok:
        motivo_blq, msg_blq = _extraer_bloqueo_voz(cmd, tele)
        return _registrar({
            "intencion": cid,
            "aceptado": False,
            "motivo_rechazo": motivo_blq,
            "respuesta_tts": msg_blq,
        })

    # 3. Ejecución segura
    _ultimos_comandos_mono[cid] = ahora
    resp = cmd["respuesta_ok"] or "Recibido."
    if cid == "DESEMBARCAR":
        forzar_desembarque(motivo="voz_confirmada", estado_sim=est, ahora_mono=ahora)
    elif cid == "FINALIZAR_DESEMBARQUE":
        with lock_cabina:
            _pasajeros.finalizar_desembarque(motivo="voz_confirmada")
    elif cid == "CANCELAR_ULTIMO":
        with lock_cabina:
            rev = _pasajeros.cancelar_desembarque(ahora_mono=ahora)
        if not rev:
            resp = "No hay ningún desembarque reciente por cancelar."
    elif cid == "INICIAR_EMBARQUE":
        _estado_voz_flags["abordando"] = True
    elif cid == "EMBARQUE_COMPLETADO":
        _estado_voz_flags["abordando"] = False
    elif cid == "CINTURONES_ON":
        _vuelo["cinturones"] = True
    elif cid == "CINTURONES_OFF":
        _vuelo["cinturones"] = False
    elif cid == "PREPARAR_DESPEGUE":
        _estado_voz_flags["cabina_preparada_despegue"] = True
        _vuelo["cinturones"] = True
    elif cid == "PREPARAR_ATERRIZAJE":
        _estado_voz_flags["cabina_preparada_aterrizaje"] = True
        _vuelo["cinturones"] = True
    elif cid == "AVISO_TURBULENCIA":
        _estado_voz_flags["turbulencia_avisada"] = True
        _vuelo["cinturones"] = True
    elif cid == "AVISO_DEMORA":
        _estado_voz_flags["demora_comunicada"] = True
    elif cid == "AVISO_DESVIO":
        _estado_voz_flags["desvio_comunicado"] = True
    elif cid == "ESTADO_CABINA":
        ctx = contexto(est, est_despacho)
        with lock_cabina:
            snap = _pasajeros.snapshot_situacional("consulta_estado", est, fase_act or "tierra", ctx=ctx)
        sat = snap["cabina"]["satisfaccion_actual"]
        cint = "encendidos" if _vuelo.get("cinturones") else "apagados"
        resp = f"Cabina estable, satisfacción en {sat} sobre 100, cinturones {cint}."
    elif cid == "ESTADO_JORNADA":
        ctx = contexto(est, est_despacho)
        mj = ctx.get("modo_jornada")
        idx = ctx.get("indice_tramo_jornada") or 1
        tot = ctx.get("total_tramos_jornada") or 1
        hrs = ctx.get("horas_servicio_estimadas")
        if mj == "vuelo_rapido":
            resp = "Vuelo rápido, tramo 1 de 1."
        elif mj == "dia_normal":
            extra = f" Servicio estimado {hrs} horas." if hrs is not None else ""
            resp = f"Día normal, tramo {idx} de {tot}.{extra}"
        else:
            resp = "Sin jornada de despacho activa en este momento."

    return _registrar({
        "intencion": cid,
        "aceptado": True,
        "motivo_rechazo": None,
        "respuesta_tts": resp,
    })


# ----------------------------------------------------------------------------
# Máquina de estados estricta de Turnaround y despacho guiado (Paso 4)
# ----------------------------------------------------------------------------

# Tramo del último toque de pista (clave del viaje, índice). Dice si el tramo actual ya se voló y
# falta archivarlo, o si es el que sigue: al archivar, el despacho avanza solo.
_tramo_volado = {"viaje": None, "indice": None}


def tramo_sin_archivar(est):
    """¿El tramo actual ya tocó pista y todavía no pasó al historial?"""
    return bool(despacho.viaje_activo(est or {}) and _tramo_volado["viaje"] == despacho.clave_viaje(est)
                and _tramo_volado["indice"] == est.get("tramo", 0))


def _tramo_que_se_cierra(est, tramos):
    """Índice del tramo que cierra la escala. Archivar el vuelo YA avanzó `est["tramo"]`
    (despacho.al_archivar): ahí el que se cierra es el anterior. Tomar siempre el actual
    adelantaba dos veces: con 2 tramos daba fin de jornada y con 3 se saltaba uno."""
    idx = int(est.get("tramo", 0) or 0)
    if idx >= len(tramos):
        return max(0, len(tramos) - 1)
    if idx > 0 and not tramo_sin_archivar(est) and tramos[idx].get("estado") == "pendiente" \
            and tramos[idx - 1].get("estado") in ("hecho", "desviado"):
        return idx - 1
    return idx


def _info_jornada_turnaround(est_despacho):
    est = est_despacho or {}
    v = est.get("viaje") if despacho.viaje_activo(est) else (est.get("viaje") or {})
    tramos = list(v.get("tramos") or [])
    idx = _tramo_que_se_cierra(est, tramos)
    tramo_act = tramos[idx] if (0 <= idx < len(tramos)) else (tramos[-1] if tramos else None)
    tramo_sig = tramos[idx + 1] if (0 <= idx + 1 < len(tramos)) else None
    res_j = v.get("resumen_jornada") or {}
    modo_j = v.get("modo_jornada") or res_j.get("modo") or ("dia_normal" if len(tramos) > 1 else "vuelo_rapido")
    fin_j = bool(modo_j == "vuelo_rapido" or tramo_sig is None or (v.get("fin_jornada") and tramo_sig is None))
    motivo_fin = res_j.get("motivo_fin_jornada") or ("vuelo_unico" if modo_j == "vuelo_rapido" else ("jornada_completa" if fin_j else None))
    return v, tramos, idx, tramo_act, tramo_sig, modo_j, fin_j, motivo_fin, res_j


def _duenio_escala(est):
    tramos = ((est or {}).get("viaje") or {}).get("tramos") or []
    return "%s|%d" % (despacho.clave_viaje(est), _tramo_que_se_cierra(est, tramos)) if tramos else ""


def _escala_de(est):
    """La escala pertenece a un viaje y un tramo. Si cambió (otro viaje, cancelado, otro piloto
    o el tramo siguiente ya volado), lo que quedaba de la anterior no vale."""
    duenio = _duenio_escala(est)
    if _turnaround.get("duenio") not in (None, duenio):
        _turnaround.clear()
        _turnaround.update(_turnaround_vacio())
    _turnaround["duenio"] = duenio


def obtener_turnaround(estado_sim=None, est_despacho=None):
    """Devuelve el snapshot completo de Turnaround (etapas, pasajeros, combustible, listas y fin_jornada)."""
    est = est_despacho if est_despacho is not None else despacho.cargar()
    _escala_de(est)
    v, tramos, idx, tramo_act, tramo_sig, modo_j, fin_j, motivo_fin, res_j = _info_jornada_turnaround(est)
    orig_sig = (tramo_sig or {}).get("origen") or (tramo_act or {}).get("destino")
    dest_sig = (tramo_sig or {}).get("destino")
    dist_sig = (tramo_sig or {}).get("dist_nm") or (tramo_sig or {}).get("nm")
    tipo_av = v.get("tipo") or _pasajeros.tipo_avion or "A320"

    with lock_cabina:
        cont = _pasajeros.calcular_contabilidad_turnaround(
            modo_jornada=modo_j, origen_icao=orig_sig,
            destino_siguiente=dest_sig, dist_nm_siguiente=dist_sig, misma_gente=v.get("tipo_viaje") == "evento",
        )
        perfil = _pasajeros.perfil_vuelo

    comb = despacho.calcular_combustible_y_pesos(
        tipo_av, dist_sig, cont["total_manifiesto_siguiente"],
        estado_sim=estado_sim,
        combustible_objetivo_override=_turnaround.get("combustible_objetivo_override"),
    )
    return {
        # Estable mientras no cambie el viaje, el tramo o la etapa (la página la usa para
        # recordar qué cierre de turno ya se ocultó)
        "clave": "%s|%s" % (_turnaround["duenio"], _turnaround["etapa"]),
        "etapa": _turnaround["etapa"],
        "etapas": list(despacho.ETAPAS_TURNAROUND),
        "tramo_cerrado": bool(_turnaround["tramo_cerrado"]),
        "pasajeros": cont,
        "combustible": comb,
        "listas_verificacion": dict(_turnaround["listas_verificacion"]),
        "embarque_ok": bool(_turnaround["embarque_ok"]),
        "fin_jornada": fin_j,
        "motivo_fin_jornada": motivo_fin,
        "resumen_jornada": res_j or None,
        "modo_jornada": modo_j,
        "indice_tramo_jornada": idx + 1 if tramos else 0,
        "total_tramos_jornada": len(tramos),
        "siguiente_tramo": tramo_sig,
        "perfil_vuelo": perfil,
        "advertencia": _turnaround.get("advertencia"),
        "despachado": bool(_turnaround.get("despachado")),
    }


def avanzar_turnaround(etapa_objetivo, combustible_objetivo_kg=None, listas_verificacion=None,
                       estado_sim=None, est_despacho=None, modo_rapido_debug=False):
    """Valida y ejecuta una transición estricta de Turnaround sin mutar estado si falla."""
    etapa_obj = str(etapa_objetivo or "").strip().lower()
    if etapa_obj not in despacho.ETAPAS_TURNAROUND:
        raise ValueError(f"Etapa de turnaround desconocida: {etapa_objetivo}.")

    est = est_despacho if est_despacho is not None else despacho.cargar()
    snap = obtener_turnaround(estado_sim=estado_sim, est_despacho=est)
    etapas = despacho.ETAPAS_TURNAROUND
    idx_act = etapas.index(_turnaround["etapa"])
    idx_obj = etapas.index(etapa_obj)
    es_hermano = (snap["perfil_vuelo"] == "casual_hermano")
    if (estado_sim or {}).get("on_ground") is False:
        raise ValueError("La escala se hace en tierra: todavía estás en vuelo.")
    permite_salto = bool(modo_rapido_debug or es_hermano)

    if idx_obj < idx_act:
        raise ValueError(f"No se puede retroceder de '{_turnaround['etapa']}' a '{etapa_obj}'.")
    if idx_obj > idx_act + 1 and not permite_salto:
        raise ValueError(
            f"Transición inválida: no puedes saltar de '{_turnaround['etapa']}' a '{etapa_obj}'."
        )

    # Validar combustible objetivo ANTES de mutar nada
    nuevo_comb_override = _turnaround.get("combustible_objetivo_override")
    if combustible_objetivo_kg is not None:
        v = (est or {}).get("viaje") or {}
        tipo_av = v.get("tipo") or _pasajeros.tipo_avion or "A320"
        dist_sig = (snap.get("siguiente_tramo") or {}).get("dist_nm") or (snap.get("siguiente_tramo") or {}).get("nm")
        try:
            despacho.calcular_combustible_y_pesos(
                tipo_av, dist_sig, snap["pasajeros"]["total_manifiesto_siguiente"],
                estado_sim=estado_sim, combustible_objetivo_override=combustible_objetivo_kg,
            )
        except despacho.DespachoError as e:
            raise ValueError(str(e))
        nuevo_comb_override = round(float(combustible_objetivo_kg))

    # Mezclar listas en copia temporal antes de validar
    nuevas_listas = dict(_turnaround["listas_verificacion"])
    if isinstance(listas_verificacion, dict):
        for k in ("puertas_ok", "combustible_ok", "manifiesto_ok", "meteorologia_ok"):
            if k in listas_verificacion:
                nuevas_listas[k] = bool(listas_verificacion[k])

    # Precondiciones por etapa destino
    if etapa_obj == "carga_y_pesos" and not permite_salto:
        a_bordo = snap["pasajeros"]["pasajeros_a_bordo"]
        liberado = bool(
            a_bordo == 0
            or (_pasajeros.motivo_desembarque in ("manual_respaldo", "auto_puerta", "voz_confirmada")
                and _pasajeros.desembarque is not None)
        )
        if not liberado:
            raise ValueError("Completa o libera el desembarque antes de pasar a carga y pesos.")

    if etapa_obj == "embarque" and not permite_salto:
        if not nuevas_listas.get("combustible_ok"):
            raise ValueError("Confirma la revisión de combustible (combustible_ok) antes de embarcar.")
        if not all(nuevas_listas.values()):
            faltan = [k for k, v_ok in nuevas_listas.items() if not v_ok]
            raise ValueError("Completa las listas de verificación antes de embarcar: " + ", ".join(faltan) + ".")

    # Aplicar mutaciones solo tras pasar todas las validaciones
    _turnaround["combustible_objetivo_override"] = nuevo_comb_override
    _turnaround["listas_verificacion"] = nuevas_listas
    if idx_obj > idx_act + 1 and es_hermano and not modo_rapido_debug:
        _turnaround["advertencia"] = "Salto rápido permitido en modo casual_hermano."
    if etapa_obj in ("desembarque", "carga_y_pesos", "embarque", "listo_despacho"):
        _turnaround["tramo_cerrado"] = True
    if etapa_obj == "listo_despacho":
        _turnaround["embarque_ok"] = True
        with lock_cabina:
            _pasajeros.renovar_cabina_para_tramo(
                snap["pasajeros"]["total_manifiesto_siguiente"],
                pasajeros_conexion=snap["pasajeros"]["pasajeros_conexion"],
            )
        _vuelo["renovada"] = True        # el próximo despegue sale con esta gente
    _turnaround["etapa"] = etapa_obj
    _turnaround["despachado"] = False
    return obtener_turnaround(estado_sim=estado_sim, est_despacho=est)


def despachar_turnaround(estado_sim=None, est_despacho=None, guardar=True):
    """Cierra la escala y despacha el siguiente tramo, respetando fin_jornada y casual_hermano.
    El que avanza de tramo es despacho.al_archivar; acá solo se avanza si el vuelo no pasó por
    el historial (sin traza, muy corto)."""
    if (estado_sim or {}).get("on_ground") is False:
        raise ValueError("No se puede despachar en vuelo.")
    est = json.loads(json.dumps(est_despacho if est_despacho is not None else despacho.cargar()))
    snap = obtener_turnaround(estado_sim=estado_sim, est_despacho=est)
    es_hermano = (snap["perfil_vuelo"] == "casual_hermano")

    if snap["fin_jornada"] and not es_hermano:
        raise PermissionError("Fin de jornada alcanzado: cierra el turno o inicia un nuevo día.")
    if _turnaround["etapa"] != "listo_despacho" and not es_hermano:
        raise ValueError("Completa todas las etapas del turnaround antes de despachar.")

    duenio = _turnaround["duenio"]

    def avanzar(e):
        e = json.loads(json.dumps(e))
        tramos = (e.get("viaje") or {}).get("tramos") or []
        idx = int(e.get("tramo", 0) or 0)
        if _duenio_escala(e) != duenio or _tramo_que_se_cierra(e, tramos) != idx or idx + 1 >= len(tramos):
            return None, e            # ya avanzó al archivarse (o es el último)
        if tramos[idx].get("estado") == "pendiente":
            tramos[idx]["estado"] = "hecho"
        e["tramo"] = idx + 1
        e["posicion"] = tramos[idx + 1].get("origen") or e.get("posicion")
        return e, e

    if guardar and est_despacho is None:
        est = despacho.mutar(avanzar)
    else:
        nuevo, est = avanzar(est)
        if guardar and nuevo is not None:
            with despacho.lock_despacho:
                despacho.guardar(nuevo)

    _rotacion.clear()
    _crucero.reiniciar()
    _turnaround.clear()
    _turnaround.update(_turnaround_vacio())
    _turnaround.update(despachado=True, duenio=duenio)
    nuevo_snap = obtener_turnaround(estado_sim=estado_sim, est_despacho=est)
    return {
        "ok": True,
        "turnaround": nuevo_snap,
        "despacho": est,
        "pasajeros": resumen_pasajeros(),
    }


# ----------------------------------------------------------------------------
# Pasajeros: modo y resultado del vuelo
# ----------------------------------------------------------------------------

def cargar_modo():
    """Lee data/cabina.json: modo de los pasajeros y aerolínea/idioma a mano."""
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    m = cfg.get("modo", "auto")
    _pasajeros.modo = m if m in pasajeros.NOMBRE_MODO else "auto"
    _pasajeros.tono_humor = pasajeros.normalizar_tono_humor(cfg.get("tono_humor"))
    _pasajeros.perfil_vuelo = pasajeros.normalizar_perfil_vuelo(cfg.get("perfil_vuelo"))
    manual["aerolinea"] = cfg.get("aerolinea") if cfg.get("aerolinea") in flota.AEROLINEAS else None
    manual["idioma"] = cfg.get("idioma") if cfg.get("idioma") in ("es", "en") else None
    return _pasajeros.modo


def _guardar_config():
    tmp = CONFIG_FILE + ".tmp"
    datos = {
        "modo": _pasajeros.modo,
        "aerolinea": manual["aerolinea"],
        "idioma": manual["idioma"],
    }
    if _pasajeros.tono_humor != pasajeros.TONO_HUMOR_DEFECTO:
        datos["tono_humor"] = _pasajeros.tono_humor
    if _pasajeros.perfil_vuelo != pasajeros.PERFIL_VUELO_DEFECTO:
        datos["perfil_vuelo"] = _pasajeros.perfil_vuelo
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f)
    os.replace(tmp, CONFIG_FILE)


def poner_modo(modo):
    if modo not in pasajeros.NOMBRE_MODO:
        return False
    _pasajeros.modo = modo
    _guardar_config()
    return True


def poner_tono_humor(tono):
    """Configura y persiste el nivel de tono/humor (familiar | broma_cabina | crudo_controlado)."""
    t = str(tono or "").strip().lower()
    if t not in pasajeros.TONOS_HUMOR:
        return False
    with lock_cabina:
        _pasajeros.tono_humor = t
    _guardar_config()
    return True


def poner_perfil_vuelo(perfil):
    """Configura y persiste el perfil de vuelo (carrera | casual_hermano)."""
    p = str(perfil or "").strip().lower()
    if p not in pasajeros.PERFILES_VUELO:
        return False
    with lock_cabina:
        _pasajeros.perfil_vuelo = p
    _guardar_config()
    return True


def poner_manual(aerolinea, idioma):
    """Aerolínea e idioma de los anuncios a mano ('' o None = automático)."""
    aerolinea, idioma = aerolinea or None, idioma or None
    if (aerolinea and (aerolinea not in flota.AEROLINEAS or aerolinea.startswith("_"))) \
            or idioma not in (None, "es", "en"):
        return False
    manual.update(aerolinea=aerolinea, idioma=idioma)
    _guardar_config()
    return True


# De qué vuelo son los pasajeros que van a bordo, para la vista de pasajero. Al archivar, el despacho ya apunta al tramo
# siguiente mientras los de este todavía se bajan: hasta que salga el último, los papeles y la pantalla son de este.
_vista = {"n": None, "contexto": {}}


def _recordar_vista():
    """Con lock_cabina tomado, después de cada vuelta."""
    d = _pasajeros.desembarque or {}
    quedan = not _pasajeros.sin_pasajeros and len(d.get("asientos_fuera") or ()) < len(_pasajeros.asientos)
    if not (_vista["n"] == _pasajeros.vuelo_n and _pasajeros.toco and quedan):
        _vista.update(n=_pasajeros.vuelo_n, contexto=dict(cabina["contexto"] or {}))


def _contexto_a_bordo():
    """Con lock_cabina tomado."""
    mio = _vista["contexto"] if _vista["n"] == _pasajeros.vuelo_n and _pasajeros.toco else None
    return dict(mio or cabina.get("contexto") or {})


def contexto_vista():
    with lock_cabina:
        return _contexto_a_bordo()


def embarcando():
    """¿Está en la puerta antes de salir, con la gente subiendo? Tras llegar no: ahí están bajando."""
    with lock_cabina:
        # En la escala, desde que la tripulación avisa (`embarcar_siguiente`) hasta que sale
        return bool(not _pasajeros.desembarque and (
            _vuelo.get("renovada") and cabina.get("fase") in ("puerta", "llegada")
            or cabina.get("fase") == "puerta" and not _pasajeros.toco))


def puede_embarcar(estado_sim, est_despacho):
    """¿Ya se bajaron todos y hay otro tramo? Entonces la tripulación puede avisar que suban los del que sigue."""
    e = estado_sim or {}
    if e.get("on_ground") is not True or (e.get("gs") or 0) >= 3 or _vuelo.get("renovada"):
        return False
    with lock_cabina:
        d = _pasajeros.desembarque
        listo = bool(d) and bool(d.get("completado")) and _pasajeros.perfil_vuelo != "casual_hermano"
    return listo and _sigue_la_jornada(est_despacho)


def embarcar_siguiente(estado_sim, est_despacho=None):
    """La tripulación, desde la vista de pasajero, avisa a la puerta de embarque: sube la gente del tramo que sigue.
    Es la misma escala del panel, con sus pasos y sus reglas, hecha de una vez."""
    est = est_despacho if est_despacho is not None else despacho.cargar()
    if not puede_embarcar(estado_sim, est):
        raise ValueError("Todavía no se puede embarcar: falta que se bajen todos, o no hay otro tramo.")
    listas = {k: True for k in ("puertas_ok", "combustible_ok", "manifiesto_ok", "meteorologia_ok")}
    for etapa in ("desembarque", "carga_y_pesos", "embarque", "listo_despacho"):
        avanzar_turnaround(etapa, listas_verificacion=listas, estado_sim=estado_sim, est_despacho=est)
    return True


def bajando():
    """¿Hay gente bajando ahora mismo?"""
    with lock_cabina:
        d = _pasajeros.desembarque
        return bool(d) and not d.get("completado")


def comida():
    """Lo que la vista de pasajero necesita para la comida: por dónde va el carrito y qué clase de vuelo es."""
    with lock_cabina:
        r = _pasajeros.reparto()
        if r:
            ctx = _contexto_a_bordo()
            r.update(min=_pasajeros.servicio.get("duracion_vuelo_min"),
                     estilo=flota.AEROLINEAS.get(ctx.get("slug") or "", {}).get("estilo", "completo"),
                     # Con el origen y no el destino: un desvío no cambia la comida que ya va en el avión
                     vuelo="%s/%s/%s" % (ctx.get("vuelo") or "", ctx.get("origen_icao") or "", _pasajeros.vuelo_n))
        return r


def resumen_pasajeros(desde=0, estado_sim=None):
    with lock_cabina:
        r = _pasajeros.resumen(desde)
        if r["resena"] is None:      # en la puerta, la del vuelo que acaba de terminar
            r["resena"] = _resultado["resena"]
        necesita_alt = (r.get("estado_emergencia") == "EMERGENCIA_ACTIVA" or r.get("requiere_desvio"))
        est = estado_sim or core.state
        if necesita_alt and est.get("lat") is not None and est.get("lon") is not None:
            r["alternos"] = alternos_cercanos(est.get("lat"), est.get("lon"), est.get("gs"),
                                              excluir_icao=(cabina.get("contexto") or {}).get("destino_icao"),
                                              pista_m=pista_minima(est))
        else:
            r["alternos"] = []
        return r


def _rumbo_deg(lat1, lon1, lat2, lon2):
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlon = lo2 - lo1
    y = math.sin(dlon) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dlon)
    return round((math.degrees(math.atan2(y, x)) + 360.0) % 360.0) % 360


def pista_minima(estado_sim):
    """Metros de pista que pide el avión cargado; 0 si no se reconoce."""
    tipo = flota.normalizar_tipo(estado_sim.get("ac_icao") or "", estado_sim.get("aircraft") or "")
    return (flota.TIPOS.get(tipo) or {}).get("pista_m", 0)


def alternos_cercanos(lat, lon, gs_kt=None, excluir_icao=None, limite=3, pista_m=0):
    """Devuelve los 2-3 aeropuertos alternos reales más cercanos desde navdata con
    distancia_nm, rumbo_deg y eta_min (protegido contra NaN/inf/gs<=0 y polos/antimeridiano)."""
    try:
        lat_f, lon_f = float(lat), float(lon)
    except (TypeError, ValueError):
        return []
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)) or abs(lat_f) > 90.0:
        return []
    lon_f = ((lon_f + 180.0) % 360.0) - 180.0
    aps = navdata.NAV.get("airports") or []
    excl = (excluir_icao or "").strip().upper()
    try:
        gs_f = float(gs_kt) if gs_kt is not None else 0.0
        if not math.isfinite(gs_f) or gs_f < 0:
            gs_f = 0.0
    except (TypeError, ValueError):
        gs_f = 0.0
    vel = max(120.0, gs_f)
    cand = []
    for radio in (120.0, 350.0, 99999.0):
        cand = []
        for a in aps:
            if a.get("type") not in ("large_airport", "medium_airport") or a.get("comercial") is False:
                continue
            largo = max([r.get("len_m") or 0 for r in a.get("runways") or ()] or [0])
            if largo and largo < pista_m:        # sin el dato de la pista no se descarta
                continue
            icao = (a.get("icao") or "").strip().upper()
            if not icao or icao == excl:
                continue
            alat, alon = a.get("lat"), a.get("lon")
            if alat is None or alon is None:
                continue
            d = crucero.dist_nm(lat_f, lon_f, alat, alon)
            if d <= radio:
                cand.append({
                    "icao": icao,
                    "nombre": a.get("city") or a.get("name") or icao,
                    "ciudad": a.get("city") or a.get("name") or icao,
                    "distancia_nm": round(d, 1),
                    "rumbo_deg": _rumbo_deg(lat_f, lon_f, alat, alon),
                    "eta_min": max(1, round(d / vel * 60.0 + 4.0)),
                    "lat": alat,
                    "lon": alon,
                    "tipo": a.get("type"),
                })
        if len(cand) >= limite:
            break
    cand.sort(key=lambda x: x["distancia_nm"])
    return cand[:limite]


def desviar_a_alterno(icao, estado_sim=None, est_despacho=None, guardar=True, motivo=None):
    """Confirma desvío a un aeropuerto alterno real: actualiza destino/contexto sin reiniciar
    pasajeros ni memoria corta, purga anuncios obsoletos y registra el desvío."""
    cod = (icao or "").strip().upper()
    ap = _aeropuerto_por_icao(cod) or despacho.aeropuerto(cod)
    if not ap:
        raise ValueError(f"Aeropuerto alterno '{cod}' no encontrado.")
    nombre_alt = ap.get("city") or ap.get("ciudad") or ap.get("name") or ap.get("nombre") or cod
    dest_orig = None

    def desviar(est):
        nonlocal dest_orig
        base = json.loads(json.dumps(est or {}))
        if not despacho.viaje_activo(base):
            return None, base
        t = base["viaje"]["tramos"][base.get("tramo", 0)]
        dest_orig = t.get("destino_original") or t.get("destino")
        # Para poder arrepentirse (cancelar_desvio): lo del destino tal como estaba
        t.setdefault("antes_desvio", {k: t.get(k) for k in ("destino", "destino_nombre", "destino_lat", "destino_lon")})
        t["destino_original"] = dest_orig
        t["destino"] = cod
        t["destino_nombre"] = nombre_alt
        t["destino_lat"] = ap.get("lat")
        t["destino_lon"] = ap.get("lon")
        t["desvio_emergencia"] = True
        return base, base

    if guardar and est_despacho is None:
        base = despacho.mutar(desviar)
    else:
        nuevo, base = desviar(est_despacho if est_despacho is not None else despacho.cargar())
        if guardar and nuevo is not None:
            with despacho.lock_despacho:
                despacho.guardar(nuevo)
    if not despacho.viaje_activo(base):
        dest_orig = (cabina.get("contexto") or {}).get("destino")
    with lock_cabina:
        for a in cabina["anuncios"]:
            a["obsoleto"] = True
        reac = _pasajeros.registrar_desvio(dest_orig, cod, nombre_alt, t=time.time(), motivo=motivo)
        ctx = contexto(estado_sim or {}, base)
        ctx["destino"] = nombre_alt
        ctx["destino_icao"] = cod
        if ap.get("lat") is not None and ap.get("lon") is not None:
            ctx["destino_pos"] = (ap["lat"], ap["lon"])
        for k in ("huso", "huso_s"):
            ctx.pop(k, None)
        _hora_de_llegada(ctx, estado_sim or {})
        cabina["contexto"] = {
            "aerolinea": ctx["aerolinea"], "destino": nombre_alt,
            "origen_icao": ctx.get("origen_icao"), "destino_icao": cod,
            "origen": ctx["origen"], "vuelo": ctx["vuelo"], "idioma": ctx["idioma"],
            "aeronave": ctx.get("tipo") or _pasajeros.tipo_avion,
            "pais": ap.get("country") or ctx.get("pais"),
            "pais_destino": ap.get("country") or ctx.get("pais"),
            "hora_local": ctx.get("hora_local"), "eta": _eta_dicha(ctx),
            "desvio": True, "destino_original": dest_orig,
        }
    aviso_plan = f"Desvío activo a {nombre_alt} ({cod}). Recuerda actualizar el destino en el plan/FMC de MSFS 2020."
    return {"icao": cod, "nombre": nombre_alt, "destino_original": dest_orig,
            "lat": ap.get("lat"), "lon": ap.get("lon"),
            "aviso_plan": aviso_plan,
            "contexto": dict(cabina["contexto"]), "reaccion": reac, "estado_despacho": base}


def cancelar_desvio():
    """Vuelve al destino original (se despejó el clima, o fue un toque equivocado)."""
    with lock_cabina:
        desv = dict(_pasajeros.desvio or {})
    destino = {}

    def volver(est):
        if not despacho.viaje_activo(est):
            return None, None
        base = json.loads(json.dumps(est))
        t = base["viaje"]["tramos"][base.get("tramo", 0)]
        if not t.get("desvio_emergencia"):
            return None, None
        antes = t.pop("antes_desvio", None) or {"destino": t.get("destino_original")}
        t.update(antes)
        t.pop("desvio_emergencia", None)
        t.pop("destino_original", None)
        destino.update(icao=t["destino"], nombre=t.get("destino_nombre"),
                       lat=t.get("destino_lat"), lon=t.get("destino_lon"))
        return base, None

    despacho.mutar(volver)
    if not destino:
        if not desv.get("desvio"):
            raise ValueError("No hay ningún desvío activo.")
        # Vuelo sin viaje asignado: el destino vuelve a salir del plan de MSFS
        destino.update(icao=desv.get("destino_original"), nombre=desv.get("destino_original"), lat=None, lon=None)
    ap = _aeropuerto_por_icao(destino["icao"] or "") or despacho.aeropuerto(destino["icao"] or "") or {}
    destino["nombre"] = destino["nombre"] or ap.get("city") or ap.get("ciudad") or destino["icao"] or "el destino"
    for k in ("lat", "lon"):
        destino[k] = ap.get(k) if destino[k] is None else destino[k]
    with lock_cabina:
        reac = _pasajeros.cancelar_desvio(destino["nombre"])
        cabina["contexto"] = dict(cabina["contexto"] or {}, destino=destino["nombre"], destino_icao=destino["icao"],
                                  desvio=False, destino_original=None)
    return dict(destino, reaccion=reac)


def _traer_recurrentes(ctx, fase):
    """Pasajeros que ya volaron contigo en esta aerolínea y vuelven a subir. Una vez por
    embarque; el historial se lee fuera del candado. Va en el hilo de `bucle`."""
    slug = ctx.get("slug")
    with lock_cabina:
        p = _pasajeros
        if (p.recurrentes_buscados or not p.nombres or p.sin_pasajeros or p.toco or not slug
                or p.perfil_vuelo == "casual_hermano"):
            buscar = False
        else:
            buscar = p.recurrentes_buscados = True
            gente = p.nombres
    if buscar:
        from server import flight_store, perfiles     # flight_store importa este módulo
        datos = perfiles.cargar()
        pid = perfiles.activo(datos)["id"]
        hist = [v for v in flight_store.read_history()
                if perfiles.es_del_perfil(v.get("despacho"), pid, datos.get("primero"))]
        lista = pasajeros.extraer_recurrentes(hist, slug, prob=pasajeros.PROB_RECURRENTES)
        for r in lista:
            ap = despacho.aeropuerto(r.get("ultimo_destino") or "") or _aeropuerto_por_icao(r.get("ultimo_destino") or "") or {}
            r["ultimo_destino_ciudad"] = ap.get("ciudad") or ap.get("city")
        with lock_cabina:
            if p.nombres is gente:          # nadie cambió el embarque mientras se leía
                p.inyectar_recurrentes(lista)
    momento = ("tierra" if fase == "rodaje_salida" or (fase == "puerta" and _vuelo["embarque"])
               else "crucero" if fase == "crucero" else None)
    if momento:
        with lock_cabina:
            _pasajeros.recurrente_que_habla(momento)


def iniciar_servicio():
    """Activa o reanuda el servicio a bordo en crucero estable (POST /api/cabina/servicio)."""
    with lock_cabina:
        return _pasajeros.iniciar_servicio(t=time.time(), fase=cabina.get("fase"))


def anuncio_voz(texto, modo="local", tipo_brief=None, tono_humor=None):
    """Anuncio del capitán por micrófono o texto (POST /api/anuncio_voz). Si modo=='ia',
    la consulta externa corre fuera de lock_cabina para no frenar el bucle de 1 Hz."""
    limpio = (texto or "").strip()
    if not limpio:
        raise ValueError("El anuncio está vacío.")
    ia_res = None
    with lock_cabina:
        sin_pax = _pasajeros.sin_pasajeros
        fase = cabina.get("fase")
        humor = _pasajeros.humor
        tono_ef = pasajeros.normalizar_tono_humor(tono_humor if tono_humor is not None else _pasajeros.tono_humor)
        memoria = list(_pasajeros.memoria_anuncios)
        hechos = list(_pasajeros.hechos_confirmados)
        tramo_ant = _pasajeros.resumen_tramo_anterior()
        fatiga = _pasajeros.nivel_fatiga
        ctx_voz = dict(cabina.get("contexto") or {})
        if not ctx_voz.get("aeronave") and _pasajeros.tipo:
            ctx_voz["aeronave"] = _pasajeros.tipo_avion
        limpio_norm, corrs = pasajeros.normalizar_toponimos_stt(limpio, ctx=ctx_voz)
        target = None if sin_pax else _pasajeros.resolver_target_pasajero(limpio_norm)
        destino_real = ctx_voz.get("destino")
        if modo == "ia" and not sin_pax:
            ctx_voz.update(charla.para_ia(_pasajeros, limpio_norm))
    if modo == "ia" and not sin_pax:
        ia_res = pasajeros.clasificar_anuncio_voz_ia(
            limpio_norm, fase=fase, humor=humor, memoria=memoria,
            ctx=ctx_voz, hechos=hechos, target=target, tono_humor=tono_ef,
            tramo_anterior=tramo_ant, nivel_fatiga=fatiga,
        )
    with lock_cabina:
        res = _pasajeros.anuncio_voz(
            limpio_norm, modo=modo, ia_res=ia_res, fase=fase,
            tipo_brief=tipo_brief, destino_real=destino_real, ctx=ctx_voz, tono_humor=tono_ef,
        )
    if corrs:
        res["texto_normalizado"] = limpio_norm
        res["correcciones_toponimos"] = corrs
    return res


def resultado_para_archivar():
    """Lo que va al historial (campo `cabina`) al archivar el vuelo. La reseña se arma al
    llegar a la puerta; si se archiva antes (o sin llegar a verla), se arma ahí mismo si
    hubo aterrizaje. Una vez por vuelo."""
    with lock_cabina:
        if _resultado["archivado"]:
            return None
        r = _resultado["resena"]
        if r is None and _pasajeros.toco:
            r = _pasajeros.calcular_resena()
        if r is None:
            return None
        _resultado.update(resena=r, archivado=True)
        return dict(r)


def bucle(state, lock, intervalo=INTERVALO, creible=dict):
    """Hilo: una vez por segundo. `creible`: quita la nube y la lluvia que el juego inventa en la pista (cielo.py). Los errores se cuentan y se sigue (un texto roto no
    puede tumbar la app)."""
    from server import en_vuelo, permanencia     # acá adentro: ya importan este módulo
    cargar_modo()
    en_vuelo.abrir(time.time())
    while True:
        try:
            with lock:
                muestra = dict(state)
            muestra = creible(muestra)
            if en_vuelo.retomar(muestra, time.time()):      # la app se reinició: esperar al avión
                time.sleep(intervalo)
                continue
            # Sin pasarle el despacho: lo relee con el candado tomado, para no pisar un viaje
            # que se haya asignado o cancelado mientras tanto.
            est_desp, _ = sincronizar_plan_msfs(muestra, guardar=True)
            est_desp = est_desp if est_desp is not None else despacho.cargar()
            procesar(muestra, time.time(), est_desp)
            charla.preparar(_pasajeros, _detector.fase, cabina.get("contexto"), lock_cabina)
            despacho.horario_al_dia(muestra, _detector.fase, time.time(), en_pista=bool(_vuelo.get("en_pista")))
            # Permanencia: con la telemetría de verdad y aunque no haya ningún iPad abierto
            permanencia.actualizar_permanencia(muestra, est_despacho=est_desp)
            en_vuelo.guardar(muestra, time.time())
        except Exception as e:   # noqa: BLE001 — el hilo no se puede morir
            print("cabina:", e, flush=True)
        time.sleep(intervalo)
