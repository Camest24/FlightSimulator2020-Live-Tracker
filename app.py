"""
MSFS Live Tracker — backend
Sirve la interfaz y expone la telemetría de Microsoft Flight Simulator 2020 vía SimConnect,
más datos reales del mundo (aeropuertos, pistas y VOR de OurAirports; aerovías).

Puerto: 5001  (http://localhost:5001)
"""

from flask import Flask, Response, render_template, jsonify, request, redirect, send_from_directory, stream_with_context
import collections
import ctypes
import threading
import time
import os
import math
import random
import json
import re
import subprocess
import sys
import wave

# SimConnect solo existe en Windows con MSFS. Envolvemos el import para que el servidor
# igual arranque (mostrando "esperando conexión") si la librería no está disponible.
try:
    from SimConnect import SimConnect, AircraftRequests, AircraftEvents, Request
    SIMCONNECT_AVAILABLE = True
except Exception:
    SIMCONNECT_AVAILABLE = False

# Aerovías en vivo (segunda conexión SimConnect, con un DLL más moderno que el que trae
# la librería de arriba, para poder pedir datos que ese DLL viejo no sabe dar). Es un
# módulo aparte y totalmente opcional: si no está disponible, la app sigue igual que
# siempre. Ver server/live_airways.py para el detalle completo.
try:
    from server import live_airways
    LIVE_AIRWAYS_AVAILABLE = True
except Exception:
    LIVE_AIRWAYS_AVAILABLE = False

# Noche real del mapa (sombra y luces de ciudades, ver server/noche.py). Necesita numpy y
# Pillow: si faltan, la app anda igual y el mapa queda siempre de día.
try:
    from server import noche
    NOCHE_AVAILABLE = True
except Exception:
    NOCHE_AVAILABLE = False

# La logica que no depende del estado mutable del simulador vive en server/ (ver
# server/core.py para por que el estado mutable NO se movio). Se reimportan los nombres al
# namespace de app.py porque demo_medellin.py y el resto del codigo los usan como
# `app.<nombre>`, y porque las rutas HTTP de mas abajo los llaman sin prefijo.
# Solo los que se usan: la demo necesita state, route, lock, app, MAX_ROUTE_POINTS,
# _haversine_nm y load_navdata (ver tests/test_protecciones.py). Los ~25 que se
# importaban sin usar se sacaron el 2026-12-02.
from server.core import DATA_DIR, state, route, lock, sim_lock
from server.geo import _haversine_nm, _flat_distance
from server.msfs_plan import read_msfs_plan
from server import lnm, tierra
from server.navdata import NAV, AWY, load_navdata, refrescar_msfs, route_by_airways, aerovias_entre
from server.routing import generate_route_auto, _path_len, _resumen_aerovias, _comprimir
from server.flight_store import (load_current_flight, save_current_flight, read_history,
                                 write_history, archive_flight_to_history, leer_traza,
                                 borrar_traza, marcar_duplicados, vuelos_para_mapa)
from server import archivos, aviones, cabina, cargar_avion, carrera, cielo, cine, control, copiloto, despacho, destinos, edificios, en_vuelo, entrega, eventos, flight_store, flota, fotos, husos, imprevistos, interiores, lecciones, metar, oceano, ondas, pasajeros, pasaporte, perfiles, permanencia, piloto, plan_vuelo, planos, pmdg, relieve, repeticion, servicio, sharklets, simbrief, spotify, ventanilla, vista, voz, vueltas, youtube
from server.libreas import carpeta_paquetes
from server.navdata import nearest_airport

MAX_ROUTE_POINTS = flight_store.MAX_ROUTE_POINTS      # la app ya no la usa: es para la demo

app = Flask(__name__)

# Se probó una versión con WebSocket (push) para la telemetría en vez del polling HTTP de
# abajo. En la práctica, con el servidor de desarrollo de Flask (de por sí no pensado para
# sostener WebSocket bajo carga) el envío quedó más brusco y más espaciado que el polling
# simple: el loop del servidor manda-y-duerme de forma SECUENCIAL, así que cualquier demora
# de red en un ws.send() atrasa directamente el siguiente envío — algo que el polling por
# HTTP no sufre, porque cada pedido del navegador sale independiente de los demás. Se
# revirtió a polling HTTP puro a propósito; no reintroducir WebSocket para esto sin medir
# primero con un servidor de verdad (gunicorn/eventlet), no con el dev server.

# python-simconnect NO es seguro entre hilos: el loop de telemetría y las peticiones web
# tocan el mismo handle de la DLL y los mismos contadores internos de IDs. Sin este
# candado, un evento (una avería, las luces) se podía perder o llegar tarde porque se
# pisaba con una lectura. Es un candado aparte de `lock`, que solo cuida el dict `state`.

last_save = 0
prev_sim_clock = None    # último valor del reloj DEL SIMULADOR, para medir el tiempo de vuelo
prev_wall_clock = None   # reloj de la PC, solo como respaldo si el sim no da la hora
prev_time_source = None  # 'abs' o 'local': para no comparar reloj_sim de dos fuentes distintas
last_pos_t = None        # cuándo llegó la última posición, para el umbral de teletransporte
last_known_sim_rate = 1.0  # último SIMULATION_RATE válido, por si una lectura puntual falla

# Modo debug: `python app.py --debug` arranca sin tocar SimConnect, con un avión de
# mentira parado en SKRG (José María Córdoba, Rionegro) para probar la interfaz sin
# tener MSFS abierto. Los botones que mandan comandos al sim (teleport, autopiloto,
# tren...) siguen sin hacer nada de verdad en este modo: ya están protegidos contra
# sim_aq/sim_events en None, así que no rompen, pero tampoco hay simulador del otro lado
# que reaccione. Sirve para el resto de la interfaz: mapa, paneles, capas, historial.
DEBUG_MODE = "--debug" in sys.argv
DEBUG_AIRPORT_ICAO = "SKRG"
DEBUG_FALLBACK_LATLON = (6.1645, -75.4231)   # SKRG, por si la base de aeropuertos no cargó a tiempo
DEBUG_FALLBACK_ELEV_FT = 7031.0

# Cierre automático del vuelo. Antes el vuelo SOLO pasaba al historial al tocar
# "Reiniciar ruta": si aterrizabas y cerrabas la app, se perdía. Ahora lo guardamos solos
# al detectar que el vuelo terminó (despegaste, aterrizaste y quedaste quieto un rato).
fue_al_aire = False        # ¿este vuelo llegó a despegar? (si no, no hay nada que guardar)
quieto_desde = None        # desde cuándo está detenido en tierra, después de haber volado
salida_pos = None          # dónde estaba parado antes de despegar: un plan viejo de MSFS no sale de ahí
vuelo_archivado = False    # ya lo mandamos al historial: no lo repetimos (se guarda en current_flight.json)
sim_aq = None       # AircraftRequests, para setear posición/variables (teletransporte)
sim_events = None   # AircraftEvents, para disparar eventos (ej. bajar el tren)


def _gear_down():
    """Baja el tren: manda el evento GEAR_DOWN (confiable) + setea la variable como respaldo."""
    try:
        if sim_aq is not None:
            with sim_lock:
                sim_aq.set("GEAR_HANDLE_POSITION", 1)
    except Exception:
        pass
    trigger_event("GEAR_DOWN")


def _engines_idle():
    """Pone los aceleradores a 0 (motores al mínimo). Para el teleporte de despegue."""
    for i in (1, 2, 3, 4):
        try:
            with sim_lock:
                sim_aq.set("GENERAL_ENG_THROTTLE_LEVER_POSITION:" + str(i), 0)
        except Exception:
            pass
    trigger_event("THROTTLE_CUT")






def _safe_get(aq, name, cada=None):
    """Lee una variable de SimConnect sin romper el loop si no existe o falla. `cada` (s) la pide más
    seguido que lo de siempre (FRECUENCIA_S).

    Toma el candado por variable y no por bloque entero: así un evento disparado desde
    la web se puede colar entre dos lecturas en vez de esperar a que termine el ciclo.
    """
    try:
        cada = FRECUENCIA_S.get(name) if cada is None else cada
        if cada is None:
            with sim_lock:
                return aq.get(name)
        return _leer_sin_esperar(aq, name, cada)
    except Exception:
        return None


def _texto_sim(v):
    """Las SimVars de texto llegan como bytes (y a veces con relleno nulo)."""
    if v is None:
        return None
    if isinstance(v, bytes):
        v = v.decode("utf-8", "ignore")
    return str(v).replace("\x00", "").strip()


_RE_AC_MODEL = re.compile(r"AC_MODEL[ _]?([A-Z0-9]{2,5})", re.IGNORECASE)


def _icao_de_modelo_atc(txt):
    """ATC MODEL viene de dos formas: el código pelado ("A20N", "B738") o una clave de
    traducción ("TT:ATCCOM.AC_MODEL A320.0.text", la usa el A32NX). Devuelve el código ICAO
    en mayúsculas, o None si no se reconoce (hay aviones que mandan cualquier cosa)."""
    if not txt:
        return None
    m = _RE_AC_MODEL.search(txt)
    if m:
        return m.group(1).upper()
    t = txt.strip().upper()
    return t if re.fullmatch(r"[A-Z][A-Z0-9]{1,4}", t) else None


# La librería no trae estas en su lista, pero el sim sí las da: la pista que te asignó su ATC y con
# cuánto se tocó la pista la última vez (pies por segundo, hacia el suelo)
SIMVARS_ATC = {"ATC_RUNWAY_SELECTED": b"bool", "ATC_RUNWAY_HEADING_DEGREES_TRUE": b"degrees", "ATC_RUNWAY_DISTANCE": b"meters"}
SIMVARS_FUERA = dict(SIMVARS_ATC, PLANE_TOUCHDOWN_NORMAL_VELOCITY=b"feet per second")


def _fuera_de_lista(aq, name):
    if name not in SIMVARS_FUERA:
        return None
    propias = aq.__dict__.setdefault("fuera_de_lista", {})      # en aq: al reconectar arranca limpio
    if name not in propias:
        propias[name] = Request((name.replace("_", " ").encode(), SIMVARS_FUERA[name]), aq.sm)
    return propias[name]


def _pista_atc(elegida, rumbo, metros):
    """{rumbo, m} de la pista que dio el ATC del juego, o None. Cuál es la busca la página, que tiene las pistas."""
    if not elegida or rumbo is None or metros is None or metros <= 0:
        return None
    return {"rumbo": round(rumbo % 360, 1), "m": round(metros)}


def _leer_sin_esperar(aq, name, cada):
    """Variables lentas (ver SIMVARS_CADA_1S/10S): se manda el pedido y NO se espera la
    respuesta; se devuelve el último valor conocido. La respuesta la deja el hilo de dispatch
    de la librería en Request.outData y se toma en la vuelta siguiente. Darles solo un caché
    más largo (Request.time) NO alcanzaba: al vencer se volvían a esperar una por una, y como
    vencían todas juntas la vuelta seguía tardando ~1 s.

    Usa partes internas de python-simconnect (find, _deff_test, request_data, outData): si se
    actualiza la librería, revisar que sigan igual. El último valor se guarda EN el Request,
    así al reconectar (aq nuevo) arranca limpio solo."""
    r = aq.find(name) or _fuera_de_lista(aq, name)
    if r is None:
        return None
    if r.outData is not None:              # request_data() lo pone en None al pedir: se guarda antes
        r.ultimo_valor = r.outData
    ahora = time.time()
    if ahora - getattr(r, "pedido_t", 0.0) >= cada:
        r.pedido_t = ahora
        with sim_lock:
            if r._deff_test():
                r.sm.request_data(r)
    return getattr(r, "ultimo_valor", None)


def _leer_ya(aq, name):
    """Una de las lentas, esperando la respuesta (~1 frame): para el momento de tocar la pista, donde
    un segundo de atraso lo cambia todo. Si el juego no alcanza a contestar vale lo último que se
    supo: vacío no quiere decir «no» (al tocar es justo cuando se traba)."""
    try:
        r = aq.find(name) or _fuera_de_lista(aq, name)
        if r is None:
            return None
        if r.outData is not None:
            r.ultimo_valor = r.outData
        with sim_lock:
            v = r.value
        if v is not None:
            r.ultimo_valor, r.pedido_t = v, time.time()
        return getattr(r, "ultimo_valor", None)
    except Exception:
        return None














# Umbrales del cierre automático. 45 s parado es suficiente para no confundir un
# touch-and-go o una espera en cabecera con el final del vuelo, y lo bastante corto
# para que quede guardado antes de que cierres la app al llegar a plataforma.
FIN_QUIETO_S = 45
FIN_GS_KT = 25      # por debajo de esta velocidad en tierra lo damos por detenido


# Régimen de aterrizaje (ft/min al tocar): el que mide el propio juego, PLANE TOUCHDOWN NORMAL
# VELOCITY. Lo guarda hasta el toque siguiente, así que solo vale si cambió; si no cambia en
# T_TOQUE_S (o no lo da), la última vertical leída en el aire. Antes se tomaba la peor del
# último 1,2 s: el aviso de tierra llegaba hasta 1,8 s tarde, con la vertical ya en 0, y uno de
# cada tres toques salía "muy suave, 0 ft/min"; y a x4 ese 1,2 s era toda la recogida, y un
# toque de −160 salía de −290 (2026-12-24). Por eso, cerca del suelo, se lee esperando si tocó.
# Solo el primer toque cuenta: un rebote dos segundos después no debe "mejorar" el
# aterrizaje. Uno nuevo vale si pasó más de 30 s (touch-and-go y otra vuelta).
# Los rebotes se cuentan acá, que se mira el doble de seguido que en la cabina: a x4 uno de
# 3,5 s dura menos de un segundo y el detector de fases casi nunca lo veía.
#
# Despegue: el paso de tierra a aire. Se guarda la hora REAL (la de la PC) y la hora local
# del sim, para mostrar "despegaste 8:24 pm" junto al tiempo de vuelo y, con un toque, a
# qué hora saliste en la vida real (con sim rate x4 las dos se separan mucho). Solo cuenta
# si antes se vio el avión en tierra: abrir la app con el avión ya volando no es despegar. Y
# levantarse a los pocos segundos de tocar es un rebote (o tocar y seguir), no otro despegue.
vs_en_el_aire = collections.deque(maxlen=20)
en_tierra_antes = None
toque = {"antes": None, "pendiente": None, "aire": None}    # se muta: también lo ponen a cero las pruebas
T_TOQUE_S = 1.5
OTRO_ATERRIZAJE_S = 30
REBOTE_MIN_S = 1.0            # s de sim en el aire: menos es la señal de tierra parpadeando al asentarse el tren
CERCA_DEL_SUELO_FT = 500      # y rápido: ahí se espera la respuesta de si tocó (a x4 son 10 s antes)
CERCA_DEL_SUELO_KT = 40


def _regimen_estimado():
    """La última vertical en el aire. Si el aviso de tierra llegó tarde ya hay lecturas en cero:
    esas son del avión rodando."""
    vistas = [v for _, v in vs_en_el_aire]
    return next((v for v in reversed(vistas[-6:]) if v < -20), vistas[-1] if vistas else None)


def _registrar_despegue_y_aterrizaje(on_ground, vs, ias, toque_guardado=None, leer_toque=None):
    """Toma `lock`: llamarla fuera de cualquier bloque que ya lo tenga. `toque_guardado` es el toque
    (pies/s) que el juego tiene anotado, leído sin esperar; `leer_toque()` lo pide y lo espera."""
    global en_tierra_antes
    ahora = time.time()
    with lock:
        este, agl = state.get("aterrizaje"), state.get("agl")
    if este and ahora - este["t"] > OTRO_ATERRIZAJE_S:
        este = None                      # el de antes; `este` es el aterrizaje en curso
    antes = toque["antes"]
    otro_toque = antes is not None and bool(toque_guardado) and toque_guardado != antes
    if toque_guardado is not None:
        toque["antes"] = toque_guardado

    if on_ground is False and en_tierra_antes is not False:
        toque["aire"] = ahora
        if en_tierra_antes is True and not este:
            with lock:
                local, zulu = state.get("local_time"), state.get("zulu_time")
                state["despegue"] = {"real": ahora, "sim_local": local}
                if local is not None and zulu is not None:
                    # El huso de donde sales: volando a otro, el reloj local salta y la hora del viaje no
                    state["despegue"]["huso_s"] = (round((local - zulu) / 900) * 900 + 43200) % 86400 - 43200
    if on_ground is False and vs is not None:
        vs_en_el_aire.append((ahora, float(vs)))

    toco = on_ground is True and en_tierra_antes is False
    # Tocó y se levantó entre dos lecturas: no se vio en tierra, pero el juego anotó otro toque
    sin_verlo = otro_toque and on_ground is False and agl is not None and agl < 200
    if (toco or sin_verlo) and este is None:
        toque["pendiente"] = {"antes": antes, "fpm": _regimen_estimado()}
        este = {"fpm": None, "ias": int(round(ias)) if ias else None, "t": ahora, "rebotes": 0}
        with lock:
            state["aterrizaje"] = este
    elif sin_verlo or (toco and (ahora - (toque["aire"] or ahora)) * last_known_sim_rate >= REBOTE_MIN_S):
        este = dict(este, rebotes=este.get("rebotes", 0) + 1)
        with lock:
            state["aterrizaje"] = este
    if toco:
        vs_en_el_aire.clear()
    if sin_verlo:
        toque["aire"] = ahora

    p = toque["pendiente"]
    if p and este:
        medido = None
        if p["antes"] is not None and leer_toque:
            medido = toque_guardado if toque_guardado != p["antes"] else leer_toque()
            if medido == p["antes"]:
                medido = None            # el juego todavía no lo anotó
        if medido is not None:
            p["fpm"], toque["antes"] = -abs(medido) * 60.0, medido
        elif p["antes"] is not None and leer_toque and on_ground is not False and ahora - este["t"] < T_TOQUE_S:
            p = None                     # se mira otra vez en la vuelta que sigue
        if p:
            toque["pendiente"] = None
            if p["fpm"] is not None:
                with lock:
                    state["aterrizaje"] = dict(este, fpm=int(round(p["fpm"])))
    if on_ground is not None:
        en_tierra_antes = on_ground


def _revisar_fin_de_vuelo(on_ground, gs):
    """Archiva el vuelo solo cuando terminó de verdad: despegó, volvió a tierra y quedó
    quieto un rato. NO borra el rastro del mapa (para que puedas seguir mirando la ruta
    que acabás de volar); solo lo marca como guardado. El rastro se limpia al despegar
    de nuevo, o cuando toques "Reiniciar ruta".

    Importante: esta función toma `lock`, así que hay que llamarla FUERA de cualquier
    bloque que ya lo tenga tomado (es un Lock normal, no reentrante: se trabaría)."""
    global fue_al_aire, quieto_desde, vuelo_archivado

    if on_ground is None:
        return

    if not on_ground:
        # Estamos en el aire. Si el vuelo anterior ya quedó guardado, esto es un vuelo
        # nuevo: recién ahora limpiamos el rastro viejo.
        if vuelo_archivado:
            with lock:
                flight_store.rastro_a_cero()
                state["guardado_en"] = None
                state["aterrizaje"] = None
            vuelo_archivado = False
        if not fue_al_aire:
            # Combustible al despegar: con esto el resumen dice cuánto se gastó en el vuelo
            with lock:
                state["fuel_despegue"] = state.get("fuel_gal")
                state["aterrizaje"] = None
        fue_al_aire = True
        quieto_desde = None
        return

    # En tierra
    if not fue_al_aire or vuelo_archivado:
        return                      # todavía no despegó, o ya lo guardamos

    if (gs or 0) > FIN_GS_KT:
        quieto_desde = None         # aterrizó pero sigue rodando a plataforma
        return

    if quieto_desde is None:
        quieto_desde = time.time()
        return
    if time.time() - quieto_desde < FIN_QUIETO_S:
        return

    _archivar_vuelo_terminado()


# El vuelo lo cierra el hilo de telemetría o Flask (al despachar la escala): uno solo a la vez
_lock_fin_de_vuelo = threading.Lock()
INSISTIR_S = 60              # con un archivo ocupado más que esto, el vuelo se guarda sin contar el tramo
_archivado_falla = {"desde": None}


def _archivar_vuelo_terminado(fin=None, insistir=True):
    """Pasa el vuelo al historial, una sola vez. Es lo que avanza el tramo del despacho. False = no se
    pudo leer algún archivo en este momento: queda sin marcar y se vuelve a intentar.
    `fin`: a qué hora terminó, si se guarda después (ver _archivar_guardado)."""
    global fue_al_aire, quieto_desde, vuelo_archivado
    with _lock_fin_de_vuelo:
        if not fue_al_aire or vuelo_archivado:
            return True
        desde = _archivado_falla["desde"]
        try:
            archivado = archive_flight_to_history(fin, insistir and (desde is None or time.time() - desde < INSISTIR_S))
        except OSError as e:
            if desde is None:
                _archivado_falla["desde"] = time.time()
                print("No pude archivar el vuelo todavía:", e, flush=True)
            return False
        _archivado_falla["desde"] = None
        if archivado:
            with lock:
                state["guardado_en"] = time.time()
        vuelo_archivado = True
        fue_al_aire = False
        quieto_desde = None
        return True


# ---------------------------------------------------------------------------
# Los 45 segundos no siempre llegan (2026-12-24): cerrar el juego, salir al menú o cargar otro avión antes
# de eso borraba el vuelo entero, y si la app se cerraba con el rastro en el mapa, al otro día no sabía si
# ya estaba guardado y le pegaba el vuelo siguiente.
# ---------------------------------------------------------------------------
CHOQUE_FPM = -2500
VACIAS_MENU = 3              # lecturas seguidas sin posición (1 por segundo): una suelta es un hipo del juego
VACIAS_FUERA = 15            # si estaba rodando, se le da más tiempo a que vuelva
RETOMAR_S = 900              # la app estuvo cerrada menos que esto: el vuelo sigue donde iba
RETOMAR_VOLANDO_S = 3 * 3600


def _por_donde_va():
    """Lo que hay que saber del vuelo para seguirlo si la app se cierra."""
    return {"archivado": vuelo_archivado, "volo": fue_al_aire, "en_tierra": en_tierra_antes}


def _aterrizo():
    """¿El vuelo ya terminó, aunque falten los 45 s? Volvió a tierra en un aeropuerto, y no fue un choque ni
    un salto de la pista: guardar eso contaría como desvío y cancelaría el resto del día."""
    if not fue_al_aire or vuelo_archivado or not en_tierra_antes:
        return False
    with lock:
        if not route:
            return False
        (la, lo), (la0, lo0) = route[-1][:2], route[0][:2]
        fpm, millas = (state.get("aterrizaje") or {}).get("fpm"), state["distance_nm"]
    if fpm is not None and fpm <= CHOQUE_FPM:
        return False
    if millas < 5 and _haversine_nm(la, lo, la0, lo0) < 3:
        return False
    return not NAV["ready"] or nearest_airport(la, lo, max_nm=3.0) is not None


def _archivar_ya(fin=None):
    """Para cuando no hay próxima vuelta: lo que sigue borra el rastro."""
    for i in range(10):
        if _archivar_vuelo_terminado(fin, insistir=i < 9):
            return
        time.sleep(0.5)


def _guardar_al_cerrar():
    """El juego se cerró y la app se va con él."""
    if _aterrizo():
        _archivar_ya()
    save_current_flight(_por_donde_va())


def _archivar_guardado(r):
    """La app se cortó con el avión ya en tierra: ese vuelo se guarda ahora, con lo que había entonces."""
    global fue_al_aire, en_tierra_antes
    for _ in range(120):                # sin los aeropuertos no se sabe de dónde salió ni adónde llegó
        if NAV["ready"]:
            break
        time.sleep(0.5)
    with lock:
        state["fuel_gal"] = r.get("fuel_gal")
    fue_al_aire = en_tierra_antes = True
    if _aterrizo():
        _archivar_ya(r["guardado_t"])
    fue_al_aire = False


def _guardar_el_que_quedo():
    """En cada vuelta: lo de arriba, sin esperar al simulador si ya pasó el rato en que podía seguir."""
    r = flight_store.reanudado
    if r and r.get("volo") and r.get("en_tierra") and not r.get("archivado") \
            and time.time() - r["guardado_t"] > RETOMAR_S and NAV["ready"]:
        r = dict(r)
        flight_store.reanudado.clear()
        _archivar_guardado(r)


def _en_el_destino(lat, lon):
    """¿Está en el aeropuerto adonde va el tramo que toca?"""
    est = despacho.cargar()
    if not despacho.viaje_activo(est):
        return False
    ap = despacho.aeropuerto(est["viaje"]["tramos"][est.get("tramo", 0)]["destino"], despacho.indice_nav(NAV["airports"]))
    return bool(ap) and _haversine_nm(lat, lon, ap["lat"], ap["lon"]) < 5


def _quitar_rastro_guardado():
    """El vuelo ya está en el historial y empieza otro: fuera su línea, sus millas y su tiempo."""
    global vuelo_archivado
    with lock:
        flight_store.rastro_a_cero()
        state.update(despegue=None, aterrizaje=None, fuel_despegue=None, guardado_en=None)
    vuelo_archivado = False


def _plan_de_este_vuelo(pln):
    """El plan del mapa del mundo, si sale de donde saliste tú. MSFS deja el archivo del vuelo anterior si empiezas
    uno sin ruta, y la app decía que ibas de Panamá a Medellín estando parado en Medellín."""
    if not pln.get("ok"):
        return None
    if salida_pos and pln.get("dep_lat") is not None and pln.get("dep_lon") is not None \
            and _haversine_nm(*salida_pos, pln["dep_lat"], pln["dep_lon"]) > 30:
        return None
    return pln


def _retomar_vuelo(lat, lon, en_tierra, titulo, fuel):
    """Primera lectura después de abrir la app: ¿es el mismo vuelo que quedó guardado? Sin seguridad es otro:
    perder un rastro a medias es menos malo que pegar dos vuelos."""
    global fue_al_aire, vuelo_archivado, en_tierra_antes, last_pos_t
    r = dict(flight_store.reanudado)
    flight_store.reanudado.clear()
    hace = max(0.0, time.time() - (r.get("guardado_t") or 0))
    volo = r.get("volo", r.get("fuel_despegue") is not None)
    with lock:
        ult = route[-1] if route else None
        antes = (flight_store.ciclo["avion"] or {}).get("aircraft")
    lejos = _haversine_nm(ult[0], ult[1], lat, lon) if ult else 0.0
    if r.get("archivado"):
        # Ese vuelo ya está en el historial. Su línea solo se queda si recién aterrizaste y reabriste la app: dejarla
        # siempre mostraba el Panamá-Medellín de la mañana, con sus 343 millas, saliendo de noche para Bogotá (2026-12-31)
        vuelo_archivado = True
        if not en_tierra or hace > RETOMAR_S or lejos > 3 or (antes and titulo and antes != titulo):
            _quitar_rastro_guardado()
        return
    alcance = 600 / 3600.0 * max(1.0, last_known_sim_rate) * hace * 1.2 + 3.0
    mismo = (not antes or not titulo or antes == titulo) and lejos <= alcance \
        and not (fuel and r.get("fuel_gal") and fuel > r["fuel_gal"] * 1.02 + 5)
    if volo and r.get("en_tierra"):
        if not (mismo and en_tierra and lejos < 3 and hace < RETOMAR_S):
            _archivar_guardado(r)
            return
        en_tierra_antes = True
    elif not mismo or hace > (RETOMAR_VOLANDO_S if volo else RETOMAR_S) \
            or (volo and en_tierra and hace > RETOMAR_S and not _en_el_destino(lat, lon)):
        with lock:
            flight_store.rastro_a_cero()
            state.update(despegue=None, aterrizaje=None, fuel_despegue=None)
        return
    fue_al_aire = bool(volo)
    if r.get("fuel_despegue") is not None:
        with lock:
            state["fuel_despegue"] = r["fuel_despegue"]
    # Para que lo que avanzó mientras tanto no parezca un teletransporte
    last_pos_t = r.get("guardado_t")




# ---------------------------------------------------------------------------
# Loop de telemetría — versión tolerante a fallos (arregla las desconexiones)
# ---------------------------------------------------------------------------
def teleport_aircraft(lat, lon, alt=None, hdg=None, spd=None, gear=None, wait_gear=False, eng0=False):
    """Teletransporte (beta): setea posición del avión vía SimConnect.
    alt=pies MSL; hdg=rumbo grados; spd=nudos; gear=tren abajo; eng0=motores a 0."""
    # Coordenadas imposibles (lat 95, lon 200, nan, inf) se le mandaban al sim tal cual.
    # Se rechazan ANTES de tocar nada (ni siquiera el tren). Un alt/hdg/spd no finito se
    # ignora, como si no hubiera venido.
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        return False
    alt, hdg, spd = (v if v is None or math.isfinite(v) else None for v in (alt, hdg, spd))
    if sim_aq is None:
        return False

    def _place():
        try:
            with sim_lock:
                if alt is not None:
                    sim_aq.set("PLANE_ALTITUDE", alt)
                if hdg is not None:
                    sim_aq.set("PLANE_HEADING_DEGREES_TRUE", math.radians(hdg))  # SimConnect: radianes
                sim_aq.set("PLANE_LATITUDE", lat)
                sim_aq.set("PLANE_LONGITUDE", lon)
        except Exception:
            return
        if spd is not None:
            try:
                with sim_lock:
                    sim_aq.set("VELOCITY_BODY_Z", spd * 1.68781)   # nudos -> ft/s
                    sim_aq.set("AIRSPEED_TRUE", spd)
            except Exception:
                pass
        if eng0:
            _engines_idle()

    if gear:
        _gear_down()

    if gear and wait_gear:
        # Esperar a que el tren termine de bajar ANTES de posarlo, para que no caiga hundido
        def _wait_then_place():
            for _ in range(30):   # hasta ~15s
                try:
                    with sim_lock:
                        p = sim_aq.get("GEAR_CENTER_POSITION")   # 0=arriba, 1=abajo
                    if p is not None and p >= 0.99:
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            _place()
        threading.Thread(target=_wait_then_place, daemon=True).start()
        return True

    _place()
    return True


def set_sim_time(hh=None, mm=None, dia=None):
    """Cambia la hora del reloj del sim (ZULU/UTC) y, si se da, el día del año.
    Solo la hora, pasada la medianoche UTC, devolvería el juego al comienzo del mismo día.
    Nota: ZULU_TIME es una SimVar de SOLO LECTURA en SimConnect (por eso `.set()` no
    rompía pero tampoco hacía nada — fallaba en silencio). La forma soportada de cambiar
    la hora es disparando los EVENTOS ZULU_HOURS_SET / ZULU_MINUTES_SET, igual que ya
    hacemos con las luces en trigger_event(). El clima real, aparte, sigue sin tener
    un "set" confiable — hay que cambiarlo desde el menú de clima del juego por ahora."""
    if sim_events is None or hh is None or mm is None:
        return False
    try:
        with sim_lock:
            eh = sim_events.find("ZULU_HOURS_SET")
            em = sim_events.find("ZULU_MINUTES_SET")
            if eh is None or em is None:
                return False
            ed = sim_events.find("ZULU_DAY_SET") if dia else None
            if ed is not None:
                ed(int(dia))
            eh(int(hh))
            em(int(mm))
        return True
    except Exception:
        return False


def _debug_position():
    """Dónde parar el avión de mentira: el SKRG real (con su elevación) si la base de
    aeropuertos ya cargó, si no el fallback hardcodeado (arranca igual sin esperar la
    descarga de OurAirports ni depender de tener internet)."""
    for a in NAV["airports"]:
        if a["icao"].upper() == DEBUG_AIRPORT_ICAO:
            try:
                elev = float(a["elev_ft"])
            except (TypeError, ValueError):
                elev = DEBUG_FALLBACK_ELEV_FT
            return a["lat"], a["lon"], elev
    lat, lon = DEBUG_FALLBACK_LATLON
    return lat, lon, DEBUG_FALLBACK_ELEV_FT


def _debug_telemetry_loop():
    """Reemplazo de telemetry_loop() para --debug: nunca toca SimConnect. Avión quieto en
    la pista de SKRG, con datos estáticos coherentes, para probar mapa/paneles/capas sin
    tener MSFS abierto. No incrementa elapsed_min ni dispara el archivado automático de
    vuelo: como on_ground nunca deja de ser True, _revisar_fin_de_vuelo() lo ignora
    (fue_al_aire nunca pasa a True porque el avión nunca despega)."""
    # Espera corta a que load_navdata() (lanzado en paralelo) resuelva el aeropuerto real;
    # si tarda o falla, seguimos con el fallback en vez de dejar la app sin arrancar.
    esperado = time.time() + 8
    while not NAV["ready"] and time.time() < esperado:
        time.sleep(0.5)
    lat, lon, elev = _debug_position()

    with lock:
        state["debug"] = True
        state["connected"] = True
        state["lat"] = lat
        state["lon"] = lon
        state["alt"] = elev
        state["heading"] = 0.0
        state["gs"] = 0.0
        state["ias"] = 0.0
        state["vs"] = 0.0
        state["on_ground"] = True
        state["agl"] = 0.0
        state["gear_pct"] = 1.0
        state["eng_type"] = 1
        state["eng_count"] = 2
        state["aircraft"] = "DEBUG · estático en " + DEBUG_AIRPORT_ICAO
        state["ac_icao"] = "A20N"
        state["ac_mtow_lb"] = 174165
        state["mach"] = 0.0
        state["sim_rate"] = 1.0
        state["pausado"] = False
        state["magvar"] = 0.0
        state["fplan"] = None
        state["lights"] = {"landing": False, "beacon": True, "strobe": False, "nav": True, "taxi": False}
        state["fuel_gal"] = 500.0
        state["fuel_capacity"] = 1000.0
        state["fuel_flow_gph"] = 0.0
        state["endurance_min"] = None
        state["distance_nm"] = 0.0
        state["max_alt"] = elev
        state["flight_start"] = None
        state["elapsed_min"] = 0

    while True:
        with lock:
            state["local_time"] = time.time() % 86400
            state["reloj_sim"] = state["local_time"]
        time.sleep(1)


# ---------------------------------------------------------------------------
# Frecuencia de lectura de cada SimVar
# ---------------------------------------------------------------------------
# python-simconnect lee UNA variable por pedido y se queda esperando la respuesta del sim
# (~1 frame, ver get_data en su SimConnect.py). Con ~45 variables por vuelta, cada vuelta
# tardaba ~1 s (la posición del avión se actualizaba ~1 vez por segundo, no 10) aunque casi
# todo cambia poco y el panel se redibuja 1 vez por segundo. Ahora solo lo que mueve el
# avión en el mapa/3D se pide y se espera en cada vuelta; las de estas listas se piden cada
# 1/3/10 s SIN esperar la respuesta (ver _leer_sin_esperar). Medido con un SimConnect falso
# a 40 FPS: la posición pasa de ~0,8 a ~2,3 actualizaciones por segundo, con menos pedidos
# al sim (de ~37 a ~30 por segundo).
# 1 s: lo que el panel muestra (se redibuja 1 vez/s) o lo que usa la lógica de vuelo
# (fin de vuelo, salto imposible con sim rate, tiempo de vuelo con el reloj del sim) y las
# luces, para que el botón de la app responda rápido.
# Alrededor de 0,0 no hay ningún aeropuerto: ahí es donde MSFS pone el avión mientras carga
SIN_POSICION_GRADOS = 0.1
SIMVARS_CADA_1S = (
    "SIM_ON_GROUND", "GEAR_CENTER_POSITION", "AIRSPEED_INDICATED", "AIRSPEED_MACH",
    "SIMULATION_RATE", "ABSOLUTE_TIME", "PLANE_ALT_ABOVE_GROUND",
    "LIGHT_LANDING", "LIGHT_BEACON", "LIGHT_STROBE", "LIGHT_NAV", "LIGHT_TAXI",
    # Lo que solo mira la ventanilla (server/ventanilla.py), y el clima y la fuerza G. Estos últimos no
    # estaban en ninguna lista: se esperaban uno por uno y atrasaban la posición del avión (2026-12-23)
    "TRAILING_EDGE_FLAPS_LEFT_PERCENT", "SPOILERS_LEFT_POSITION", "AMBIENT_IN_CLOUD",
    "G_FORCE", "AMBIENT_WIND_VELOCITY", "AMBIENT_WIND_DIRECTION", "AMBIENT_TEMPERATURE",
    "AMBIENT_VISIBILITY", "AMBIENT_PRECIP_STATE", "AILERON_POSITION",
    "CABIN_SEATBELTS_ALERT_SWITCH",   # anuncio de cinturones (modo aerolínea); muchos aviones no la conectan
)
# 3 s: cambia despacio (combustible, hora local para la ETA y el día/noche, tramo del GPS)
SIMVARS_CADA_3S = (
    "LOCAL_TIME", "ZULU_TIME", "FUEL_TOTAL_QUANTITY",
    "GPS_IS_ACTIVE_FLIGHT_PLAN", "GPS_WP_DISTANCE", "GPS_FLIGHT_PLAN_WP_INDEX",
    "GPS_FLIGHT_PLAN_WP_COUNT", "GPS_WP_NEXT_LAT", "GPS_WP_NEXT_LON", "GPS_WP_PREV_LAT", "GPS_WP_PREV_LON",
    "ATC_RUNWAY_SELECTED", "ATC_RUNWAY_HEADING_DEGREES_TRUE", "ATC_RUNWAY_DISTANCE", "SEA_LEVEL_PRESSURE",
    "KOHLSMAN_SETTING_MB",      # en cuánto está puesto el altímetro: lo usa el piloto automático para bajar
    "PLANE_TOUCHDOWN_NORMAL_VELOCITY",
)
# 10 s: no cambia en vuelo
SIMVARS_CADA_10S = ("ENGINE_TYPE", "NUMBER_OF_ENGINES", "MAGVAR", "FUEL_TOTAL_CAPACITY",
                    "TITLE", "ATC_MODEL", "ATC_AIRLINE", "ATC_FLIGHT_NUMBER", "ATC_ID", "MAX_GROSS_WEIGHT", "ZULU_DAY_OF_YEAR", "ZULU_YEAR",
                    # Carga útil (total − vacío − combustible): cuántos pasajeros van (modo aerolínea)
                    "TOTAL_WEIGHT", "EMPTY_WEIGHT", "FUEL_TOTAL_QUANTITY_WEIGHT")
FRECUENCIA_S = dict([(n, 1) for n in SIMVARS_CADA_1S] + [(n, 3) for n in SIMVARS_CADA_3S]
                    + [(n, 10) for n in SIMVARS_CADA_10S])
FUEL_FLOW_CADA = 10   # s. ENG_FUEL_FLOW_GPH:n comparte UN Request para todos los motores y la
                      # librería lo redefine (ClearDataDefinition + otro pedido) al cambiar de n,
                      # así que no puede ir "sin esperar": se lee esperando, pero cada 10 s.


_rep_cabina_t = {"t": 0.0}
_rep_lugar = {}


def _rep_aeropuerto(lat, lon):
    """El aeropuerto donde está ese punto, recordado: buscarlo recorre la lista entera y esto corre 4 veces por segundo."""
    k = (round(lat, 2), round(lon, 2))
    if k not in _rep_lugar and NAV["ready"]:
        if len(_rep_lugar) > 50:
            _rep_lugar.clear()
        _rep_lugar[k] = nearest_airport(lat, lon, max_nm=5.0)
    return _rep_lugar.get(k)


def _grabar_repeticion():
    """Un paso de la grabación (server/repeticion.py), liviana y fuera del candado. Lee `state`, que es siempre el avión de
    verdad: aunque se esté viendo una repetición, este vuelo se sigue grabando."""
    try:
        with lock:
            est = {k: v for k, v in state.items() if k != "route"}
            salio = route[0][:2] if route else None
        if repeticion.reproductor.activo and est.get("on_ground") is False:
            repeticion.reproductor.detener()          # despegó con una repetición abierta: el mapa vuelve al avión
        est = cielo.creible(est, _metar_ahora())          # la repetición tampoco graba la nube y la lluvia que no había
        ctx, fp = cabina.contexto_vista(), est.get("fplan") or {}
        # Vuelo libre, sin plan: salió de donde empieza el rastro y llega a donde aterrizó. `completar` toma el aeropuerto
        # más cercano a donde está ahora, y al llegar el origen pasaba a ser el destino
        libre = _rep_aeropuerto(*salio) if salio and not ctx.get("origen_icao") and not fp.get("from_icao") else None
        if libre:
            ctx.update(origen_icao=libre["icao"], origen=pasaporte.ciudad(libre))
        ctx = ventanilla.completar(ctx, est, cabina._aeropuerto_por_icao, lambda p: cabina.buscar_lugar(p[0], p[1], max_nm=20.0))
        if not ctx.get("destino_icao") and est.get("despegue") and est.get("on_ground") and (est.get("gs") or 0) < 40 \
                and est.get("lat") is not None:
            a = _rep_aeropuerto(est["lat"], est["lon"])
            if a:
                ctx.update(destino_icao=a["icao"], destino=pasaporte.ciudad(a))
        cab = fol = None
        if time.time() - _rep_cabina_t["t"] > (30 if repeticion.grabador.cabina else 5):
            _rep_cabina_t["t"] = time.time()
            tipo = flota.normalizar_tipo(est.get("ac_icao") or "", est.get("aircraft") or "") or None
            mtow = est.get("ac_mtow_lb")
            plano = pasajeros.plano_para(tipo, flota.categoria_avion(tipo, mtow), mtow, ctx.get("slug"))
            cab = ventanilla.cabina(plano, cabina.resumen_pasajeros(1 << 60), ctx)
            fol = ventanilla.folleto(est, ctx, cabina._aeropuerto_por_icao)
        with cabina.lock_cabina:
            anuncios = list(cabina.cabina["anuncios"][-5:])
        repeticion.grabador.muestrear(est, time.time(), contexto=ctx, cabina=cab, folleto=fol, anuncios=anuncios,
                                      vuelo=flight_store.ciclo["n"], terminado=vuelo_archivado)
    except Exception as e:
        print("Repetición:", e, flush=True)           # callado, el vuelo se perdía sin que nadie supiera


def _retomar_repeticion():
    """Al abrir la app: sigue la grabación que quedó a medias y les pone nombre a los vuelos recuperados."""
    try:
        ids = repeticion.grabador.retomar()
    except Exception as e:
        print("Repetición:", e, flush=True)
        return

    def poner_nombres():
        for _ in range(240):
            if NAV["ready"]:
                break
            time.sleep(0.5)
        for rid in ids:
            try:
                repeticion.nombrar(rid, nearest_airport)
            except Exception as e:
                print("Repetición:", e, flush=True)
    if ids:
        threading.Thread(target=poner_nombres, daemon=True).start()


def telemetry_loop():
    global last_save, sim_aq, sim_events, last_pos_t, fue_al_aire, salida_pos
    global prev_sim_clock, prev_wall_clock, prev_time_source, last_known_sim_rate
    sm = None
    aq = None
    consecutive_errors = 0
    ERROR_THRESHOLD = 5   # solo damos por "desconectado" tras varios fallos seguidos
    fuel_flow, fuel_flow_t, motores = 0.0, 0.0, None
    vacias = 0               # lecturas seguidas sin posición
    otro_inicio_t = None     # volando, el juego pasó por el menú o su reloj volvió atrás
    paso_menu = False        # el juego pasó por el menú: lo que se cargue después es otro vuelo
    abierta_t = None

    if not SIMCONNECT_AVAILABLE:
        # Sin librería SimConnect: el server sirve la UI igual, pero sin telemetría.
        while True:
            _guardar_el_que_quedo()
            with lock:
                state["connected"] = False
            time.sleep(2)

    while True:
        try:
            _guardar_el_que_quedo()
            if sm is None:
                sm = SimConnect()
                aq = AircraftRequests(sm, _time=100)   # caché de lo que se pide en cada vuelta;
                                                       # las lentas van aparte (FRECUENCIA_S)
                sim_aq = aq
                try:
                    sim_events = AircraftEvents(sm)
                except Exception:
                    sim_events = None

            # Estas dos van SIN _safe_get a propósito: si SimConnect se cayó queremos que
            # la excepción suba y dispare el contador de reconexión.
            with sim_lock:
                lat = aq.get("PLANE_LATITUDE")
                lon = aq.get("PLANE_LONGITUDE")
            leido = time.time()       # la ventanilla une las lecturas por la hora en que se tomaron

            # Llegamos hasta acá sin excepción => SimConnect está respondiendo.
            consecutive_errors = 0

            # En la pantalla de carga MSFS da 0,0 (en el mar, frente a África) y no None: un
            # 747 "voló" ahí 3,7 min sin despegar y quedó en el historial (2026-12-21).
            if lat is not None and lon is not None and abs(lat) < SIN_POSICION_GRADOS \
                    and abs(lon) < SIN_POSICION_GRADOS:
                lat = lon = None
                vacias = max(vacias, VACIAS_MENU)
            if lat is None or lon is None:
                # Conectado pero sin posición válida: menú principal, pantalla de carga
                # o transición entre vuelos. NO tiramos la conexión ni marcamos
                # desconectado; simplemente esperamos a que haya datos. Se avisa, porque el
                # resto de `state` se queda con el último vuelo y la cabina seguía hablando.
                # Una lectura vacía suelta no es el menú: con ella se volvía a cargar el
                # combustible del plan encima de lo que hubieras cambiado (2026-12-24).
                vacias += 1
                if vacias >= VACIAS_MENU:
                    with lock:
                        state["sin_posicion"] = True
                        gs_ult = state.get("gs") or 0
                    if (gs_ult <= FIN_GS_KT or vacias >= VACIAS_FUERA) and _aterrizo():
                        _archivar_ya()
                    if fue_al_aire and not en_tierra_antes:
                        otro_inicio_t = time.time()
                    paso_menu = True
                time.sleep(1)
                continue
            vacias = 0

            # INDICATED_ALTITUDE = lo que marca el altímetro de la cabina (según presión),
            # para que coincida con lo que ves en el juego (no la altitud verdadera MSL).
            alt = _safe_get(aq, "INDICATED_ALTITUDE")
            heading = _safe_get(aq, "PLANE_HEADING_DEGREES_TRUE")
            # SimConnect devuelve el rumbo en RADIANES pese al nombre de la variable.
            if heading is not None:
                heading = math.degrees(heading) % 360
            # Banqueo REAL del avión (no estimado): antes el frontend trataba de adivinar
            # el ángulo de banco derivando la velocidad de giro del rumbo entre muestras —
            # fràgil (dependía del framerate/buffer del lado del cliente) y seguía
            # "destellando" en las curvas. SimConnect ya lo expone directo, igual que
            # VERTICAL_SPEED para el cabeceo (ver la vieja cesium-3d.js en el historial de git, que sí funcionó bien de
            # entrada con vs). Mismo signo raro que el rumbo: viene en radianes.
            bank = _safe_get(aq, "PLANE_BANK_DEGREES")
            if bank is not None:
                bank = math.degrees(bank)
            # Cabeceo y altura verdadera: solo los usa la ventanilla. El sim da el cabeceo en
            # radianes y negativo con la nariz arriba; acá queda en grados y positivo arriba.
            pitch = _safe_get(aq, "PLANE_PITCH_DEGREES")
            if pitch is not None:
                pitch = -math.degrees(pitch)
            alt_real = _safe_get(aq, "PLANE_ALTITUDE")
            gs = _safe_get(aq, "GROUND_VELOCITY")
            ias = _safe_get(aq, "AIRSPEED_INDICATED")
            vs = _safe_get(aq, "VERTICAL_SPEED")
            # Tocando la pista se espera la respuesta, y justo después de la vertical: así las dos
            # son del mismo instante (ver _registrar_despegue_y_aterrizaje).
            pegado = (state.get("agl") or 0) < CERCA_DEL_SUELO_FT and (gs or 0) > CERCA_DEL_SUELO_KT
            on_ground = (_leer_ya if pegado else _safe_get)(aq, "SIM_ON_GROUND")
            toque_guardado = _safe_get(aq, "PLANE_TOUCHDOWN_NORMAL_VELOCITY", 0 if pegado else None)
            # Altura sobre el terreno: la usa el zoom automático del mapa (telemetry.js).
            # El altímetro no sirve para eso: en Rionegro marca 7.000 ft en la pista.
            agl = _safe_get(aq, "PLANE_ALT_ABOVE_GROUND")
            gear_pct = _safe_get(aq, "GEAR_CENTER_POSITION")

            # Estado del avión (sistemas). Flaps, spoilers, freno de parqueo y piloto automático
            # ya NO se leen: el panel quedó solo con las luces (ver renderStatus en tools-ui.js)
            # y eran 11 pedidos al sim por vuelta para nada. Si vuelven a la UI, leerlos acá
            # (con frecuencia de 1 s, ver SIMVARS_CADA_1S).
            eng_type = _safe_get(aq, "ENGINE_TYPE")       # para elegir el ícono del avión
            eng_count = _safe_get(aq, "NUMBER_OF_ENGINES")
            # El modelo del avión sirve para elegir el perfil de descenso y los topes de
            # ascenso/descenso (un A320 y un 747 no suben ni bajan igual). Antes se leía UNA
            # vez por conexión: si volvías al menú y cambiabas de avión sin cerrar MSFS, la app
            # seguía con el anterior (el menú no cuenta como desconexión). Ahora va cada 10 s
            # sin esperar (SIMVARS_CADA_10S). El título solo no alcanza (hay liveries con
            # nombres de cualquier cosa): ATC MODEL suele traer el código ICAO (A20N, B738) y
            # el peso máximo sirve de último recurso para saber el tamaño.
            titulo = _texto_sim(_safe_get(aq, "TITLE"))
            modelo_atc = _texto_sim(_safe_get(aq, "ATC_MODEL"))
            atc_airline = _texto_sim(_safe_get(aq, "ATC_AIRLINE"))
            atc_flight_num = _texto_sim(_safe_get(aq, "ATC_FLIGHT_NUMBER"))
            atc_id = _texto_sim(_safe_get(aq, "ATC_ID"))
            mtow_lb = _safe_get(aq, "MAX_GROSS_WEIGHT")
            peso_total = _safe_get(aq, "TOTAL_WEIGHT")
            peso_vacio = _safe_get(aq, "EMPTY_WEIGHT")
            peso_comb = _safe_get(aq, "FUEL_TOTAL_QUANTITY_WEIGHT")
            mach = _safe_get(aq, "AIRSPEED_MACH")
            sim_rate = _safe_get(aq, "SIMULATION_RATE")
            local_time = _safe_get(aq, "LOCAL_TIME")   # para saber si es de día o de noche
            # Con la Zulu, local − zulu es el huso horario exacto donde está el avión (el sim
            # sabe los husos reales): el modal de la hora trabaja en hora local, no en UTC.
            zulu_time = _safe_get(aq, "ZULU_TIME")
            # Día del año del sim: con la hora Zulu ubica el sol para la noche real del mapa
            # (server/noche.py). En diciembre la noche es más larga que en junio.
            zulu_dia = _safe_get(aq, "ZULU_DAY_OF_YEAR")
            zulu_anio = _safe_get(aq, "ZULU_YEAR")      # con el día, la luna y las estrellas de esa noche (vista de pasajero)
            abs_time = _safe_get(aq, "ABSOLUTE_TIME")  # reloj corrido del sim, para el tiempo de vuelo
            # La librería marca esto cuando SimConnect avisa que pausaste el juego
            try:
                pausado = bool(getattr(sm, "paused", False))
            except Exception:
                pausado = False
            magvar = _safe_get(aq, "MAGVAR")           # grados de diferencia entre norte real y magnético

            # ---- Plan de vuelo activo del propio MSFS (solo lectura) ----
            # SimConnect solo expone el tramo actual (anterior/siguiente) y el progreso,
            # no la lista completa de waypoints.
            fplan = None
            try:
                if _safe_get(aq, "GPS_IS_ACTIVE_FLIGHT_PLAN"):
                    def _fix(la, lo):
                        """Algunas versiones devuelven radianes: elegimos la interpretación
                        que quede más cerca del avión."""
                        if la is None or lo is None:
                            return None
                        best, bestd = None, None
                        for cla, clo in ((la, lo), (math.degrees(la), math.degrees(lo))):
                            if abs(cla) > 90 or abs(clo) > 180:
                                continue
                            d = _haversine_nm(lat, lon, cla, clo)
                            if bestd is None or d < bestd:
                                best, bestd = [cla, clo], d
                        return best
                    dist = _safe_get(aq, "GPS_WP_DISTANCE")
                    pln = _plan_de_este_vuelo(read_msfs_plan()) or {}
                    fplan = {
                        "index": _safe_get(aq, "GPS_FLIGHT_PLAN_WP_INDEX"),
                        "count": _safe_get(aq, "GPS_FLIGHT_PLAN_WP_COUNT"),
                        "next": _fix(_safe_get(aq, "GPS_WP_NEXT_LAT"), _safe_get(aq, "GPS_WP_NEXT_LON")),
                        "prev": _fix(_safe_get(aq, "GPS_WP_PREV_LAT"), _safe_get(aq, "GPS_WP_PREV_LON")),
                        "dist_nm": (dist / 1852.0) if dist else None,
                        "from_icao": pln.get("departure") if pln.get("ok") else None,
                        "to_icao": pln.get("destination") if pln.get("ok") else None,
                        "dest_lat": pln.get("dest_lat") if pln.get("ok") else None,
                        "dest_lon": pln.get("dest_lon") if pln.get("ok") else None,
                        "crucero_ft": pln.get("cruise_alt") if pln.get("ok") else None,
                    }
            except Exception:
                fplan = None
            lights = {
                "landing": bool(_safe_get(aq, "LIGHT_LANDING")),
                "beacon": bool(_safe_get(aq, "LIGHT_BEACON")),
                "strobe": bool(_safe_get(aq, "LIGHT_STROBE")),
                "nav": bool(_safe_get(aq, "LIGHT_NAV")),
                "taxi": bool(_safe_get(aq, "LIGHT_TAXI")),
            }
            cinturones = _safe_get(aq, "CABIN_SEATBELTS_ALERT_SWITCH")
            pista_atc = _pista_atc(*(_safe_get(aq, n) for n in SIMVARS_ATC))
            g_force = _safe_get(aq, "G_FORCE")
            wind_kt = _safe_get(aq, "AMBIENT_WIND_VELOCITY")
            wind_dir = _safe_get(aq, "AMBIENT_WIND_DIRECTION")
            temp_c = _safe_get(aq, "AMBIENT_TEMPERATURE")
            vis_m = _safe_get(aq, "AMBIENT_VISIBILITY")
            precip = _safe_get(aq, "AMBIENT_PRECIP_STATE")
            en_nube = _safe_get(aq, "AMBIENT_IN_CLOUD")
            flaps = _safe_get(aq, "TRAILING_EDGE_FLAPS_LEFT_PERCENT")
            frenos = _safe_get(aq, "SPOILERS_LEFT_POSITION")
            aleron = _safe_get(aq, "AILERON_POSITION")
            qnh = _safe_get(aq, "SEA_LEVEL_PRESSURE")
            baro = _safe_get(aq, "KOHLSMAN_SETTING_MB")

            # Combustible + autonomía (cada campo protegido por si el avión no lo expone)
            fuel_gal = _safe_get(aq, "FUEL_TOTAL_QUANTITY")
            fuel_cap = _safe_get(aq, "FUEL_TOTAL_CAPACITY")
            if time.time() - fuel_flow_t > FUEL_FLOW_CADA:
                # Solo los motores que tiene el avión (antes eran siempre 4, y cada cambio
                # de índice redefine la variable en la librería).
                fuel_flow_t = time.time()
                n_motores = int(eng_count) if eng_count else 4
                fuel_flow, n_mot, sabe = 0.0, 0, False
                for i in range(1, max(1, min(4, n_motores)) + 1):
                    f = _safe_get(aq, "ENG_FUEL_FLOW_GPH:" + str(i))
                    if f is not None:
                        fuel_flow += f
                        sabe, n_mot = True, n_mot + (f > 5)
                motores = n_mot if sabe else None
            endurance_min = None
            if fuel_gal is not None and fuel_flow and fuel_flow > 0.1:
                endurance_min = (fuel_gal / fuel_flow) * 60.0

            # ---- ¿Esta lectura sigue siendo del mismo vuelo? ----
            # Va antes de tocar `state`: si no lo es, el vuelo que terminó se guarda con lo suyo.
            #
            # Si esta lectura puntual de SIMULATION_RATE falló, usamos la última válida
            # en vez de asumir 1.0 a secas: con sim rate alto (x4, x8...) un solo hueco acá
            # subestimaba mucho lo que el avión pudo recorrer y disparaba un reinicio de
            # vuelo falso ("salto imposible" que en realidad era vuelo normal acelerado).
            if sim_rate:
                last_known_sim_rate = float(sim_rate)
            now_t = time.time()
            if flight_store.reanudado:
                # El avión y si está en tierra llegan sin esperar: en la primera vuelta no están
                abierta_t = abierta_t or now_t
                if (titulo is None or on_ground is None) and now_t - abierta_t < 5:
                    time.sleep(0.1)
                    continue
                _retomar_vuelo(lat, lon, on_ground, titulo, fuel_gal)
            # El tiempo de vuelo se mide con el RELOJ DEL SIMULADOR, no con el de la
            # PC. Así se congela solo cuando pausás el juego (el reloj del sim se
            # detiene) y avanza acelerado cuando usás sim rate, que es lo correcto.
            #
            # Se prefiere ABSOLUTE_TIME (segundos corridos) sobre LOCAL_TIME porque
            # no da la vuelta a medianoche y no cambia si movés la hora del vuelo.
            reloj_sim = None if pausado else (abs_time if abs_time is not None else local_time)
            cur_time_source = None if reloj_sim is None else ("abs" if abs_time is not None else "local")
            paso_reloj = None
            # ABSOLUTE_TIME (segundos desde 1900) y LOCAL_TIME (segundos desde
            # medianoche) son magnitudes completamente distintas. Antes, si una sola
            # lectura de ABSOLUTE_TIME fallaba (más frecuente cuanto más rápido corre
            # el sim rate, según reportado con x4), el código caía a LOCAL_TIME por un
            # tick y comparaba contra el prev_sim_clock viejo basado en ABSOLUTE_TIME:
            # eso da un "salto atrás" de miles de millones de segundos, que disparaba
            # el reinicio de vuelo de más abajo SIN que el vuelo se haya reiniciado de
            # verdad. Por eso: si la fuente cambió respecto a la muestra anterior, no
            # comparamos — solo re-anclamos el reloj con la fuente nueva y seguimos.
            if reloj_sim is not None and prev_sim_clock is not None and prev_time_source == cur_time_source:
                paso_reloj = reloj_sim - prev_sim_clock
                if cur_time_source == "local" and paso_reloj < -43200:   # LOCAL_TIME cruzó medianoche
                    paso_reloj += 86400
            # Teletransporte: un salto imposible reinicia el vuelo. El umbral se
            # calcula según lo que el avión PUDO recorrer: con sim rate alto se
            # recorre mucho más por segundo real, y antes eso disparaba falsos
            # positivos que reiniciaban el vuelo solos.
            dt = max(0.05, now_t - (last_pos_t or now_t))
            last_pos_t = now_t
            posible = (float(gs or 600) / 3600.0) * last_known_sim_rate * dt * 3.0 + 1.0
            with lock:
                salto = bool(route) and _haversine_nm(route[-1][0], route[-1][1], lat, lon) > max(2.7, posible)
                otro_avion = bool(titulo and state.get("aircraft") and titulo != state["aircraft"])
            # El reloj del sim retrocedió más de 5 min: cambiaste la hora, o reiniciaste el
            # vuelo desde el menú de MSFS. Lo segundo puede NO saltar lo suficiente para que
            # se note (si reiniciás cerca de donde ya estabas). Se distinguen porque al reiniciar
            # el avión aparece parado en tierra; antes cambiar la hora volando borraba el rastro
            # y con él de dónde habías salido (2026-12-24). El umbral de 5 min (en vez de
            # cualquier retroceso) es para no confundir esto con un ajuste chico de la hora.
            atras = paso_reloj is not None and paso_reloj <= -300
            if atras:
                otro_inicio_t = now_t
            if (salto or otro_avion or atras) and _aterrizo():
                _archivar_ya()
            reinicio = bool(otro_inicio_t is not None and now_t - otro_inicio_t < 5 and on_ground
                            and (gs or 0) < 5 and not vuelo_archivado)
            # El vuelo anterior ya está guardado y cargaste otro: su línea no espera al despegue para irse
            if vuelo_archivado and not salto and (paso_menu or otro_avion):
                _quitar_rastro_guardado()
            paso_menu = False
            if on_ground and not fue_al_aire and not vuelo_archivado:
                salida_pos = (lat, lon)
            if salto or reinicio:
                fue_al_aire = False      # si aparece volando, _revisar_fin_de_vuelo lo cuenta de nuevo
                otro_inicio_t = None
                toque.update(antes=None, pendiente=None, aire=None)

            with lock:
                if salto or reinicio:
                    flight_store.rastro_a_cero()
                    state["despegue"] = None
                state["connected"] = True
                state["sin_posicion"] = False
                state["lat"] = lat
                state["lon"] = lon
                state["alt"] = alt
                state["heading"] = heading
                state["bank"] = bank
                state["pitch"] = pitch
                state["alt_real"] = alt_real
                state["leido"] = leido
                state["en_nube"] = bool(en_nube) if en_nube is not None else None
                state["flaps"] = flaps
                state["frenos_aire"] = frenos
                state["aleron"] = aleron
                state["qnh_mb"] = qnh
                state["baro_mb"] = baro
                state["gs"] = gs
                state["ias"] = ias
                state["vs"] = vs
                state["on_ground"] = bool(on_ground) if on_ground is not None else None
                if agl is not None:
                    state["agl"] = agl
                if g_force is not None:
                    state["g_force"] = g_force
                if wind_kt is not None:
                    state["wind_kt"] = wind_kt
                if wind_dir is not None:
                    state["wind_dir"] = wind_dir
                if temp_c is not None:
                    state["temp_c"] = temp_c
                if vis_m is not None:
                    state["visibility_m"] = vis_m
                if precip is not None:
                    state["precip"] = precip
                state["gear_pct"] = gear_pct
                state["eng_type"] = int(eng_type) if eng_type is not None else None
                state["eng_count"] = int(eng_count) if eng_count is not None else None
                # Las lecturas sin esperar dan None la primera vuelta: no se pisa lo que había.
                if titulo:
                    # Otro avión: la matrícula del anterior no puede quedar pegada si este no da
                    if titulo != state.get("aircraft"):
                        state["atc_id"] = None
                    state["aircraft"] = titulo
                if atc_airline:
                    state["atc_airline"] = atc_airline
                if atc_flight_num:
                    state["atc_flight_number"] = atc_flight_num
                if atc_id:
                    state["atc_id"] = atc_id
                if modelo_atc is not None:
                    state["ac_icao"] = _icao_de_modelo_atc(modelo_atc)
                if mtow_lb:
                    state["ac_mtow_lb"] = int(mtow_lb)
                if peso_total and mtow_lb:
                    state["peso_rel"] = round(peso_total / mtow_lb, 3)
                if peso_total and peso_vacio is not None and peso_comb is not None:
                    state["carga_util_lb"] = max(0, int(peso_total - peso_vacio - peso_comb))
                state["mach"] = mach
                state["sim_rate"] = sim_rate
                state["local_time"] = local_time
                state["zulu_time"] = zulu_time
                if zulu_dia:
                    state["zulu_dia"] = int(zulu_dia)
                if zulu_anio and zulu_anio > 1900:
                    state["zulu_anio"] = int(zulu_anio)
                # Se publica para poder ver desde la app si detectamos la pausa o no:
                # si el contador sigue corriendo con el juego pausado, mirando esto se
                # sabe si el problema es que el sim no nos avisa.
                state["pausado"] = pausado
                state["reloj_sim"] = abs_time if abs_time is not None else local_time
                state["magvar"] = magvar
                state["fplan"] = fplan
                state["lights"] = lights
                state["pista_atc"] = pista_atc
                state["cinturones"] = bool(cinturones) if cinturones is not None else None
                state["fuel_gal"] = fuel_gal
                state["fuel_capacity"] = fuel_cap
                state["fuel_flow_gph"] = fuel_flow if fuel_flow > 0 else None
                state["motores"] = motores      # cuántos están prendidos, por lo que gastan (sonido de la vista de pasajero)
                state["endurance_min"] = endurance_min

                if alt is not None:
                    state["max_alt"] = max(state["max_alt"], alt)
                if state["flight_start"] is None:
                    state["flight_start"] = time.time()

                # El tiempo de vuelo, con el reloj del sim que se leyó arriba.
                #
                # Segunda red de seguridad: SimConnect avisa por evento cuando pausás
                # ("Paused"/"Unpaused") y la librería lo guarda en sm.paused. Si por lo que
                # sea el reloj del sim NO se congela al pausar, esto igual frena el conteo.
                # Va aparte a propósito: en algunas versiones ese evento no llega nunca, así
                # que no se puede depender solo de él.
                if pausado:
                    prev_sim_clock = None
                    prev_wall_clock = None
                    prev_time_source = None
                if reloj_sim is not None:
                    if paso_reloj is not None and 0 < paso_reloj < 120:   # descartamos saltos (cambiaste la hora)
                        state["elapsed_min"] += paso_reloj / 60.0
                    prev_sim_clock = reloj_sim
                    prev_time_source = cur_time_source
                    prev_wall_clock = None      # volvió el reloj del sim: soltamos el de la PC
                elif pausado:
                    pass                        # en pausa no se cuenta nada, y punto
                else:
                    # Sin reloj del sim seguimos con el de la PC, pero SUMANDO de a poco.
                    # Antes acá se recalculaba `elapsed_min` desde el arranque del vuelo, y
                    # eso era el bug de la pausa: bastaba UNA lectura fallida para que el
                    # contador volviera a incluir todo el rato que estuviste en pausa.
                    ahora_pc = time.time()
                    if prev_wall_clock is not None:
                        d = ahora_pc - prev_wall_clock
                        if 0 < d < 120:
                            state["elapsed_min"] += d / 60.0
                    prev_wall_clock = ahora_pc

                # Agregamos el punto solo si nos movimos (evita duplicados en tierra)
                if not route or _flat_distance(route[-1][:2], (lat, lon)) > 0.00005:
                    flight_store.sumar_punto(lat, lon, alt)
                if not on_ground and on_ground is not None and state["aircraft"]:
                    flight_store.ciclo["avion"] = {k: state.get(k) for k in flight_store.AVION}

            # Fuera del `with lock` de arriba a propósito: estas funciones toman el mismo
            # candado y `lock` no es reentrante.
            _registrar_despegue_y_aterrizaje(state["on_ground"], vs, ias, toque_guardado,
                                             lambda: _leer_ya(aq, "PLANE_TOUCHDOWN_NORMAL_VELOCITY"))
            _revisar_fin_de_vuelo(on_ground, gs)

            _grabar_repeticion()

            if time.time() - last_save > 10:
                save_current_flight(_por_donde_va())
                flight_store.escribir_pendientes()
                last_save = time.time()

        except Exception:
            # Un error puntual (sim ocupado, pausa, hipo de SimConnect) NO debe tumbar todo.
            consecutive_errors += 1
            if consecutive_errors >= ERROR_THRESHOLD:
                # Ahora sí asumimos que el sim se cerró: soltamos la conexión y esperamos
                # un poco más antes de reintentar (backoff), para no martillar SimConnect.
                if _aterrizo():
                    _archivar_ya()
                with lock:
                    state["connected"] = False
                    state["aircraft"] = None   # al reconectar puede haber otro avión cargado
                    state["ac_icao"] = None
                    state["ac_mtow_lb"] = None
                    state["carga_util_lb"] = None
                sm = None
                aq = None
                sim_aq = None
                sim_events = None
                prev_sim_clock = None     # al reconectar, no arrastramos el reloj viejo
                prev_wall_clock = None
                prev_time_source = None
                # last_pos_t NO se resetea a propósito: si lo hiciéramos, el próximo dt
                # daría ~0 en vez de reflejar lo que duró el corte, y el cálculo de
                # "distancia posible" (más abajo) subestimaría muchísimo cuánto pudo
                # avanzar el avión mientras estuvimos desconectados. Eso disparaba un
                # falso "salto imposible" que reiniciaba el vuelo entero al reconectar
                # (más notorio cuanto más rápido volabas, porque más lejos llegabas
                # durante el corte). Dejando el last_pos_t viejo, el dt del próximo tick
                # incluye el tiempo real del corte y el margen se calcula bien.
                consecutive_errors = 0
                time.sleep(3)
            else:
                time.sleep(1)
            continue

        time.sleep(0.1)   # pausa entre vueltas (ver AircraftRequests(_time=100) más arriba: 100ms
                          # de caché, pedir más rápido no traería datos más frescos). OJO: la
                          # vuelta en sí tarda además ~1 frame del sim por cada variable que
                          # se espera, por eso las lentas van sin esperar (FRECUENCIA_S).
























# ---------------------------------------------------------------------------
# Rutas HTTP
# ---------------------------------------------------------------------------
@app.after_request
def _no_cache(resp):
    # Evita que el navegador (iPad) sirva una versión vieja cacheada de la interfaz. Qué se guarda y qué se
    # comprime, en server/entrega.py
    return entrega.preparar(resp)


@app.before_request
def _pantalla_al_dia():
    """Una pantalla que se quedó con el piloto anterior (el celular en el bolsillo) no puede cancelarle el viaje
    al de ahora. La página dice con cuál está en cada orden del modo aerolínea (dspCabeceras en despacho.js)."""
    dice = request.headers.get("X-Piloto")
    if request.method != "POST" or not dice:
        return None
    with perfiles.lock_perfiles:
        p = perfiles.activo(_perfiles_cargados())
    if p["id"] == dice:
        return None
    return jsonify({"ok": False, "codigo": "otro_piloto",
                    "motivo": "Ahora está %s y esta pantalla seguía con el piloto anterior. Ya quedó al día." % p["nombre"]}), 409


@app.errorhandler(PermissionError)
def _archivo_ocupado(e):
    """En Windows no se puede reemplazar un archivo que otro programa tiene abierto. No se cambió nada."""
    print("Un archivo está ocupado:", e, flush=True)
    return jsonify({"ok": False, "codigo": "ocupado", "motivo": "Un archivo está ocupado y no se cambió nada. Prueba otra vez."}), 503


def _mapbox_token():
    """Token público de Mapbox (pk.) para el mapa: un archivo de una línea en data/, fuera
    de git (ver .gitignore; el repo es público y el token gasta la cuota de la cuenta).
    Sin el archivo el mapa no carga y la consola del navegador dice qué falta."""
    path = os.path.join(DATA_DIR, "mapbox_token.txt")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


@app.route("/")
def index():
    # Por ahora el celular abre solo la vista de pasajero, que está en prueba (lo pidió el usuario
    # el 2026-12-23 para medir los fps). El iPad y el PC abren la app; "/?app" la abre donde sea.
    ua = request.headers.get("User-Agent", "")
    if "Mobi" in ua and "iPad" not in ua and "app" not in request.args:
        return redirect(VISTA_URL)
    return render_template(
        "index.html",
        mapbox_token=_mapbox_token(),
    )


lock_vista = threading.Lock()
VISTA_URL = "/static/vista/index.html"


@app.route("/vista")
def vista_pasajero():
    return redirect(VISTA_URL)


# El cielo de la vista (server/cielo.py). El METAR se busca solo con la vista abierta, en un hilo y como mucho cada
# diez minutos o al cambiar de zona: es para saber si está cubierto, que el simulador no lo dice
_cielo, _cielo_lock = cielo.Cielo(), threading.Lock()
_metar_vista = {"t": 0.0, "pos": None, "m": None, "va": False}
METAR_VISTA_S, METAR_VISTA_NM = 600, 40


def _buscar_metar_vista(lat, lon):
    try:
        m = metar.observacion(lat, lon)
        _metar_vista["m"] = m and cielo.leer_metar(m["raw"], m["elev_ft"], m.get("pos"))
    finally:
        _metar_vista["va"] = False


def _metar_ahora():
    """El último informe, mientras sirva. Con la vista cerrada no se pide otro, y uno de hace horas no dice nada de ahora."""
    return _metar_vista["m"] if time.time() - _metar_vista["t"] < 3600 else None


def _metar_de_la_vista(est):
    v, lat, lon = _metar_vista, est.get("lat"), est.get("lon")
    if est.get("qnh_mb") is None or lat is None or lon is None:      # sin la presión del juego no hay con qué compararlo
        return
    if not v["va"] and (time.time() - v["t"] > METAR_VISTA_S or _haversine_nm(*v["pos"], lat, lon) > METAR_VISTA_NM):
        v.update(t=time.time(), pos=(lat, lon), va=True)
        threading.Thread(target=_buscar_metar_vista, args=(lat, lon), daemon=True).start()


@app.route("/api/ventanilla")
def api_ventanilla():
    """Todo lo que necesita la vista de pasajero, en un solo pedido (server/ventanilla.py). La página lo
    pide 5 veces por segundo; la cabina con su gente solo cuando la pide (?cabina=1)."""
    if repeticion.reproductor.activo:
        est = repeticion.reproductor.estado()
        ctx, cab_rep, fol_rep, _ = repeticion.reproductor.datos_vista()
        ctx = ventanilla.completar(ctx or {}, est, cabina._aeropuerto_por_icao, lambda p: cabina.buscar_lugar(p[0], p[1], max_nm=20.0))
        paquete = ventanilla.vuelo(cielo.creible(est), ctx, _aeropuerto_ventanilla)
        paquete["repeticion"] = est.get("repeticion_info")
        paquete["comida"] = None
        if request.args.get("cabina"):
            if not cab_rep:
                tipo = flota.normalizar_tipo(est.get("ac_icao") or "", est.get("aircraft") or "") or None
                plano = pasajeros.plano_para(tipo, flota.categoria_avion(tipo, None), None, ctx.get("slug"))
                cab_rep = ventanilla.cabina(plano, cabina.resumen_pasajeros(1 << 60), ctx)
            paquete["cabina"] = dict(cab_rep, embarca=False, puede_embarcar=False)
            paquete["folleto"] = fol_rep or ventanilla.folleto(est, ctx, cabina._aeropuerto_por_icao)
        return jsonify(paquete)
    with lock:
        est = {k: v for k, v in state.items() if k != "route"}
    ctx = ventanilla.completar(cabina.contexto_vista(), est, cabina._aeropuerto_por_icao, lambda p: cabina.buscar_lugar(p[0], p[1], max_nm=20.0))
    paquete = ventanilla.vuelo(est, ctx, _aeropuerto_ventanilla)
    paquete["comida"] = cabina.comida()
    if paquete["hay"]:
        with _cielo_lock:
            m = _metar_ahora()
            bien = cielo.creible(est, m)          # lo mismo para la ventana: el blanco y las gotas salen de estos dos
            paquete["aire"].update(nube=bien.get("en_nube"), precip=ventanilla._num(bien.get("precip")), cielo=_cielo.paso(est, m))
    if request.args.get("cabina"):
        _metar_de_la_vista(est)
        tipo = flota.normalizar_tipo(est.get("ac_icao") or "", est.get("aircraft") or "") or None
        mtow = est.get("ac_mtow_lb")
        plano = pasajeros.plano_para(tipo, flota.categoria_avion(tipo, mtow), mtow, ctx.get("slug"))
        paquete["cabina"] = ventanilla.cabina(plano, cabina.resumen_pasajeros(1 << 60), ctx)
        paquete["cabina"]["embarca"] = cabina.embarcando()
        paquete["cabina"]["puede_embarcar"] = cabina.puede_embarcar(est, despacho.cargar())
        paquete["folleto"] = ventanilla.folleto(est, ctx, cabina._aeropuerto_por_icao)
    return jsonify(paquete)


@app.route("/api/interior")
def api_interior():
    """¿El avión cargado trae cabina de pasajeros en el propio simulador? (server/interiores.py)"""
    with lock:
        titulo, peso = state.get("aircraft"), state.get("ac_mtow_lb")
    return jsonify(interiores.del_avion(titulo, peso))


def _lugar_de_foto(a):
    return a["icao"], pasaporte.ciudad(a), (a["lat"], a["lon"])


def _adelantar_fotos(est):
    """Baja desde ya las fotos de los destinos del viaje: al asignarlo en el menú, y para que en el transbordo ya estén."""
    if despacho.viaje_activo(est):
        siguen = [cabina._aeropuerto_por_icao(t.get("destino")) for t in est["viaje"]["tramos"][est.get("tramo", 0):]]
        destinos.adelantar([_lugar_de_foto(x) for x in siguen if x])


@app.route("/api/destino/<icao>")
def api_destino(icao):
    """Fotos reales de la ciudad de ese aeropuerto, con su autor (server/destinos.py)."""
    a = cabina._aeropuerto_por_icao(icao.upper())
    if not a:
        return ("", 404)
    lista = destinos.fotos(*_lugar_de_foto(a))
    _adelantar_fotos(despacho.cargar())
    return jsonify(lista)


@app.route("/api/destino/<icao>/<int:n>.jpg")
def api_destino_foto(icao, n):
    if not re.fullmatch(r"[A-Z0-9]{3,4}", icao):
        return ("", 404)
    return send_from_directory(destinos.CARPETA, "%s-%d.jpg" % (icao, n), max_age=86400)


@app.route("/api/cine")
def api_cine_lista():
    return jsonify(cine.lista())


@app.route("/api/cine/<cual>")
def api_cine(cual):
    """Una película o canción libre de la pantalla del asiento, de paso desde Internet Archive."""
    r = cine.abrir(cual, request.headers.get("Range"))
    if not r:
        return ("", 404)
    return Response(stream_with_context(r[2]), status=r[0], headers=r[1])


@app.route("/api/youtube", methods=["GET", "POST"])
def api_youtube():
    """Los videos guardados para la pantalla del asiento. POST {enlace} agrega uno, POST {quitar: id} lo saca."""
    if request.method == "GET":
        return jsonify({"ok": True, "lista": youtube.lista()})
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    try:
        lista = youtube.quitar(str(d["quitar"])) if d.get("quitar") else youtube.guardar(d.get("enlace"))
    except youtube.YoutubeError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, "lista": lista})


@app.route("/api/youtube/<video>.jpg")
def api_youtube_mini(video):
    b = youtube.mini(video)
    return Response(b, mimetype="image/jpeg", headers={"Cache-Control": "max-age=%d" % (21600 if video.startswith("UU") else 86400)}) if b else ("", 404)


@app.route("/api/spotify", methods=["GET", "POST"])
def api_spotify():
    """Las listas de Spotify de la pantalla del asiento. POST {enlace} agrega una, POST {quitar: id} la saca."""
    if request.method == "GET":
        return jsonify({"ok": True, "lista": spotify.lista()})
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    try:
        lista = spotify.quitar(str(d["quitar"])) if d.get("quitar") else spotify.guardar(d.get("enlace"))
    except spotify.SpotifyError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, "lista": lista})


@app.route("/api/spotify/<cual>.jpg")
def api_spotify_portada(cual):
    b = spotify.portada(cual)
    return Response(b, mimetype="image/jpeg", headers={"Cache-Control": "max-age=86400"}) if b else ("", 404)


@app.route("/api/lugares")
def api_lugares():
    """Las ciudades que quedan alrededor del avión, para «Qué se ve afuera» en la pantalla del asiento."""
    try:
        lat, lon = float(request.args["lat"]), float(request.args["lon"])
    except (KeyError, ValueError):
        return jsonify({"ok": False}), 400
    if not (abs(lat) <= 90 and abs(lon) <= 180):
        return jsonify({"ok": False}), 400
    return jsonify({"ok": True, "lista": ventanilla.lugares(cabina.ciudades(), lat, lon)})


@app.route("/api/ondas")
def api_ondas():
    """La radio y la TV en vivo que llegan hasta donde va el avión, para la pantalla del asiento."""
    try:
        lat, lon, alt = float(request.args["lat"]), float(request.args["lon"]), float(request.args.get("alt") or 0)
    except (KeyError, ValueError):
        return jsonify({"ok": False}), 400
    if not (abs(lat) <= 90 and abs(lon) <= 180 and abs(alt) < 1e5):      # también deja por fuera los nan
        return jsonify({"ok": False}), 400
    return jsonify(ondas.todo(cabina.ciudades(), lat, lon, alt))


@app.route("/api/planos/<int:x>/<int:y>")
def api_planos(x, y):
    """Aeropuertos de un cuadro del mapa (zoom 8): el paisaje de la vista de pasajero los deja planos."""
    if x > 255 or y > 255:
        return ("", 404)
    r = planos.de_cuadro(x, y)
    return (jsonify(r), 200) if r is not None else ("", 503)


@app.route("/api/planta/<icao>")
def api_planta(icao):
    """Pistas, losas, calles y puestos de un aeropuerto, para dibujarlo de cerca en la vista de pasajero."""
    r = planos.planta(icao)
    return (jsonify(r), 200) if r else ("", 404)


@app.route("/api/edificios/<icao>")
def api_edificios(icao):
    """Los edificios de un aeropuerto (OpenStreetMap). Va aparte de la planta: la primera vez se bajan y pueden tardar."""
    r = edificios.de_aeropuerto(icao)
    return (jsonify(r), 200) if r is not None else ("", 404)


def _aeropuerto_ventanilla(icao):
    a = cabina._aeropuerto_por_icao(icao)
    return (a["lat"], a["lon"]) if a else None


@app.route("/api/sharklet/<avion>/<aerolinea>")
def api_sharklet(avion, aerolinea):
    """Qué imágenes de la punta del ala hay para esa aerolínea (server/sharklets.py); {} si no hay."""
    with lock:
        titulo = state.get("aircraft")
    return jsonify(sharklets.de(avion, aerolinea, titulo))


@app.route("/api/sharklet/img/<nombre>.png")
def api_sharklet_img(nombre):
    return send_from_directory(sharklets.CARPETA, nombre + ".png", max_age=86400 * 30)


@app.route("/spotting")
def spotting_en_vivo():
    """La dirección corta de la beta de spotting: tu vuelo en vivo, con el mapa al lado."""
    return redirect("/static/vista/prueba-spotting.html?v=En%20vivo&mapa=.5")


@app.route("/api/spotting/<path:nombre>")
def api_spotting(nombre):
    """Los aviones vistos por fuera (beta de spotting). Los saca tools/sacar_avion.py de los addons y van fuera de git."""
    return send_from_directory(os.path.join(DATA_DIR, "spotting"), nombre, max_age=0)


@app.route("/api/spotting/medida", methods=["POST"])
def api_spotting_medida():
    """Lo que va midiendo la prueba de spotting (static/vista/medidor.js), una línea cada 10 s. Se guardan las últimas."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("fps"), (int, float)) or (request.content_length or 0) > 8000:
        return jsonify({"ok": False}), 400
    ruta = os.path.join(DATA_DIR, "spotting", "fps.jsonl")
    with lock_vista:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        if os.path.exists(ruta) and os.path.getsize(ruta) > 2_000_000:
            with open(ruta, encoding="utf-8") as f:
                quedan = f.readlines()[-500:]
            with open(ruta, "w", encoding="utf-8") as f:
                f.writelines(quedan)
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(d, cuando=time.strftime("%Y-%m-%d %H:%M:%S")), ensure_ascii=False) + "\n")
    return jsonify({"ok": True})


@app.route("/api/vista/medida", methods=["POST"])
def api_vista_medida():
    """Guarda lo que midió el botón «Medir fps» de la vista, para saber qué optimizar."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("filas"), list) or (request.content_length or 0) > 4000:
        return jsonify({"ok": False}), 400
    ruta = os.path.join(DATA_DIR, "vista-fps.json")
    with lock_vista:
        try:
            with open(ruta, encoding="utf-8") as f:
                antes = json.load(f)
        except (OSError, ValueError):
            antes = []
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump((antes + [dict(d, cuando=time.strftime("%Y-%m-%d %H:%M"))])[-30:], f, ensure_ascii=False, indent=1)
    return jsonify({"ok": True})


# ----------------------------------------------------------------------------
# Las fotos del piloto (server/fotos.py). Se toman solo con un botón y se quedan en este PC
# ----------------------------------------------------------------------------
def _pie_de_foto(asiento=None):
    """Dónde y cuándo fue en el juego, con lo que se sepa en ese momento."""
    with lock:
        est = {k: v for k, v in state.items() if k != "route"}
    if not est.get("connected") or est.get("sin_posicion") or est.get("lat") is None or est.get("lon") is None:
        return {}
    ctx, d = cabina.contexto_vista(), {"suelo": bool(est.get("on_ground")), "avion": est.get("aircraft"), "asiento": asiento}
    d["hora"] = est.get("local_time")
    d["momento"] = fotos.momento(ventanilla.sol(est["lat"], est["lon"], *ventanilla.fecha(est)))
    if est.get("alt") is not None:
        d["alt"] = round(est["alt"])
    lugar = cabina.buscar_lugar(est["lat"], est["lon"], max_nm=60.0)
    d["lugar"] = pasaporte.ciudad(lugar) if lugar else None
    d.update({k: ctx.get(k) for k in ("aerolinea", "vuelo")})
    d.update({k: pasaporte.ciudad({"city": ctx[k]}) for k in ("origen", "destino") if ctx.get(k)})      # «Bogota» sale como Bogotá
    return d


def _piloto_de_fotos():
    with perfiles.lock_perfiles:
        return perfiles.activo(_perfiles_cargados())["id"]


@app.route("/api/fotos", methods=["GET", "POST"])
def api_fotos():
    """El álbum del piloto activo; con POST, guarda la foto que tomó la vista de pasajero."""
    if request.method == "GET":
        return jsonify({"fotos": fotos.listar(_piloto_de_fotos())})
    if request.mimetype != "image/jpeg" or not 0 < (request.content_length or 0) <= fotos.PESO_MAX:
        return jsonify({"ok": False}), 400
    asiento = request.args.get("asiento") or ""
    try:
        f = fotos.guardar(request.get_data(), "pasajero", _piloto_de_fotos(),
                          _pie_de_foto(asiento if re.fullmatch(r"\d{1,2}[A-K]", asiento) else None))
    except ValueError:
        return jsonify({"ok": False}), 400
    except OSError:
        return jsonify({"ok": False}), 503
    return jsonify({"ok": True, "foto": f})


@app.route("/api/fotos/piloto", methods=["POST"])
def api_fotos_piloto():
    """La vista del capitán: una foto de la ventana del simulador, solo cuando la persona toca el botón. No se le manda a nadie."""
    if not request.is_json:
        return jsonify({"ok": False}), 400
    try:
        f = fotos.guardar(vista.foto(), "piloto", _piloto_de_fotos(), _pie_de_foto())
    except vista.NoVeo as e:
        return jsonify({"ok": False, "motivo": str(e)}), 409
    except (ValueError, OSError):
        return jsonify({"ok": False, "motivo": "No me salió la foto. Prueba otra vez."}), 409
    return jsonify({"ok": True, "foto": f})


@app.route("/api/fotos/<ident>.jpg")
def api_foto(ident):
    r = fotos.ruta(ident, mini=request.args.get("mini") == "1")
    return send_from_directory(fotos.CARPETA, os.path.basename(r), max_age=86400 * 30) if r else ("", 404)


@app.route("/api/fotos/borrar", methods=["POST"])
def api_fotos_borrar():
    d = request.get_json(silent=True)
    ok = isinstance(d, dict) and fotos.borrar(str(d.get("id")), _piloto_de_fotos())
    return jsonify({"ok": bool(ok)}), 200 if ok else 404


@app.route("/api/vista/falla", methods=["POST"])
def api_vista_falla():
    """La vista de pasajero avisa que un cuadro falló: en el iPad no hay consola para mirar."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or (request.content_length or 0) > 4000:
        return jsonify({"ok": False}), 400
    print("[vista] %s (silla %s, %s)" % (d.get("que"), d.get("silla"), d.get("equipo")), flush=True)
    return jsonify({"ok": True})


@app.route("/api/state")
def api_state():
    if repeticion.reproductor.activo:
        est_r = repeticion.reproductor.estado()
        if est_r:
            return jsonify({**est_r, "despacho_rev": "rep"})
    # OJO: a propósito SIN la ruta acá. `route` puede tener hasta MAX_ROUTE_POINTS (6000)
    # puntos, y este endpoint se pide 10 veces por segundo (ver poll() en tools-ui.js) — el
    # frontend solo necesita la ruta completa ~1 vez por segundo (updateRoute/drawRoute están
    # dentro del bloque "pesado" gateado a 900ms). Mandarla en cada tick significa serializar
    # y transferir un JSON de cientos de KB 10x/seg, incluso en los 9 de cada 10 pedidos que
    # ni la usan: eso es lo que hacía que "el mapa se mueva fluido pero el avión se actualice
    # cada mucho" (el fetch tardaba más que los 100ms del intervalo, así que las lecturas
    # nuevas se acumulaban esperando red en vez de llegar al buffer de interpolación a tiempo).
    # La ruta ahora vive en /api/route, pedida aparte y con menos frecuencia.
    with lock:
        # despacho_rev: cambia al escribirse el despacho o al cargar otro plan en MSFS (el botón
        # para usarlo sale de /api/despacho); cuando cambia, la página lo vuelve a pedir
        plan = despacho.par_del_plan(state.get("fplan"))
        rev = "%d|%s" % (despacho.revision(), "-".join(plan) if plan else "")
        return jsonify({**state, "despacho_rev": rev, "rastro_guardado": vuelo_archivado})


@app.route("/api/route")
def api_route():
    if repeticion.reproductor.activo:
        _, _, _, rr = repeticion.reproductor.datos_vista()
        return jsonify({"route": rr, "desde": 0})
    # La página pide la ruta 1 vez por segundo. Mandarla entera (hasta 6000 puntos, ~160 KB)
    # apilaba pedidos en Wi-Fi lenta y llenaba las conexiones del navegador: los botones
    # quedaban esperando y la app parecía trabada. Ahora la página dice cuántos puntos tiene
    # (n) y cuál es el último (lat, lon); si ese punto sigue en el mismo lugar se mandan solo
    # los nuevos. Si la ruta se reinició o se adelgazó, el punto ya no coincide y va entera.
    # Se copia con el candado y se arma el JSON afuera, para no frenar la telemetría.
    try:
        n = int(request.args.get("n", 0))
        ult = (float(request.args["lat"]), float(request.args["lon"])) if n > 0 else None
    except (KeyError, TypeError, ValueError):
        n, ult = 0, None
    with lock:
        if ult and 0 < n <= len(route) and (route[n - 1][0], route[n - 1][1]) == ult:
            desde, puntos = n, [list(p) for p in route[n:]]
        else:
            desde, puntos = 0, [list(p) for p in route]
    return jsonify({"route": puntos, "desde": desde})


@app.route("/api/metar")
def api_metar():
    """METAR real traducido (icono METAR del modo aerolínea): ?icao=XXXX o ?lat=&lon= para el
    más cercano. Solo cuando la página lo pide; ver server/metar.py."""
    if request.args.get("icao"):
        return jsonify(metar.por_icao(request.args.get("icao")))
    return jsonify(metar.cercano(request.args.get("lat"), request.args.get("lon")))


@app.route("/api/teleport", methods=["POST"])
def api_teleport():
    try:
        lat = float(request.args.get("lat"))
        lon = float(request.args.get("lon"))
    except (TypeError, ValueError):
        return jsonify({"ok": False})
    alt = request.args.get("alt")
    try:
        alt = float(alt) if alt is not None else None
    except ValueError:
        alt = None
    hdg = request.args.get("hdg")
    try:
        hdg = float(hdg) if hdg is not None else None
    except ValueError:
        hdg = None
    spd = request.args.get("spd")
    try:
        spd = float(spd) if spd is not None else None
    except ValueError:
        spd = None
    gear = request.args.get("gear")
    gear = None if gear is None else (gear == "1" or gear.lower() == "true")
    wg = request.args.get("wg") == "1"
    eng0 = request.args.get("eng0") == "1"
    return jsonify({"ok": teleport_aircraft(lat, lon, alt, hdg, spd, gear, wg, eng0)})


@app.route("/api/set_time", methods=["POST"])
def api_set_time():
    """Hora del sim (beta). Recibe hora/minuto en ZULU (UTC) y los pasa a segundos."""
    try:
        hh = int(request.args.get("h"))
        mm = int(request.args.get("m"))
    except (TypeError, ValueError):
        return jsonify({"ok": False})
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return jsonify({"ok": False})
    return jsonify({"ok": set_sim_time(hh, mm)})


@app.route("/api/search")
def api_search():
    q = (request.args.get("q") or "").strip().lower()
    if not q or not NAV["ready"]:
        return jsonify([])
    matches = []
    for a in NAV["airports"]:
        ic = a["icao"].lower()
        nm = (a.get("name") or "").lower()
        # También por ciudad: "bog" encuentra El Dorado, que no dice Bogotá en el nombre
        city = (a.get("city") or "").lower()
        if q in ic or q in nm or q in city:
            score = 0 if ic == q else (1 if ic.startswith(q) else (2 if nm.startswith(q) or city.startswith(q) else 3))
            matches.append((score, a))
    # A igual parecido, primero los grandes: "bog" daba pistas de EE. UU. antes que El Dorado
    tam = {"large_airport": 0, "medium_airport": 1, "small_airport": 2}
    matches.sort(key=lambda x: (x[0], tam.get(x[1].get("type"), 3)))
    return jsonify([a for _, a in matches[:20]])


@app.route("/api/gear", methods=["POST"])
def api_gear():
    _gear_down()
    return jsonify({"ok": sim_aq is not None})


def trigger_event(name):
    """Dispara un evento de SimConnect por nombre (tren, flaps, luces, averías...).

    Devuelve (ok, motivo). La librería descarta el resultado real del envío dentro de
    Event.__call__, así que replicamos sus dos pasos a mano para saber de verdad si el
    sim aceptó el evento: sin esto, una avería que nunca llegaba se reportaba como OK.
    """
    if not name:
        return False, "sin evento"
    if sim_events is None:
        return False, "sin conexión con el simulador"
    try:
        with sim_lock:
            ev = sim_events.find(name)
            if ev is None:
                return False, "evento desconocido"
            if ev.event is None:
                ev.event = ev.sm.map_to_sim_event(ev.deff)
            ok = bool(ev.sm.send_event(ev.event))
        return ok, ("" if ok else "el simulador rechazó el evento")
    except Exception as e:
        return False, str(e) or "error al enviar"


@app.route("/api/cmd", methods=["POST"])
def api_cmd():
    ok, motivo = trigger_event(request.args.get("ev") or "")
    return jsonify({"ok": ok, "error": motivo})


# ---- Repetición del vuelo (Fase 5 / IDEA 1) ----
# Mientras se mira una repetición no se toca nada de esto: ni el avión de verdad, ni el viaje, ni los pasajeros de ahora.
# Va en un solo sitio para que una ruta nueva de estas quede cuidada sola. Soltar el piloto automático y el copiloto,
# que contesta hablando, se miran en sus rutas.
REP_QUIETO = ("/api/cmd", "/api/teleport", "/api/gear", "/api/set_time", "/api/despacho", "/api/jornada", "/api/carrera",
              "/api/cabina", "/api/anuncio_voz")
REP_AVISO = "Estás viendo una repetición: sal de ella primero."


@app.before_request
def _repeticion_no_toca():
    if request.method == "POST" and repeticion.reproductor.activo and request.path.startswith(REP_QUIETO):
        return jsonify({"ok": False, "error": REP_AVISO, "motivo": REP_AVISO}), 409


@app.route("/api/repeticion")
def api_repeticion():
    return jsonify({
        "ok": True,
        "lista": repeticion.listar(),
        "grabacion": repeticion.grabador.estado_grabacion(),
        "activo": repeticion.reproductor.activo,
        "info": repeticion.reproductor.info(),
    })


@app.route("/api/repeticion/guardar", methods=["POST"])
def api_repeticion_guardar():
    d = request.get_json(silent=True) or {}
    solo = bool(d.get("solo_aterrizaje")) or request.args.get("solo") == "aterrizaje"
    titulo = str(d.get("titulo") or "")[:80] or None
    return jsonify(repeticion.grabador.guardar(solo_aterrizaje=solo, titulo=titulo))


@app.route("/api/repeticion/iniciar", methods=["POST"])
def api_repeticion_iniciar():
    d = request.get_json(silent=True) or {}
    rid = str(d.get("id") or request.args.get("id") or "").strip()
    # Volando no: el mapa y las alturas serían de otro vuelo. Antes se abría y le soltaba el piloto automático al avión
    with lock:
        volando = state.get("connected") and not state.get("sin_posicion") and state.get("on_ground") is False
    if volando:
        return jsonify({"ok": False, "error": "Estás volando. Cuando aterrices puedes ver la repetición."}), 409
    if rid == "muestra":
        return jsonify(repeticion.reproductor.cargar(repeticion.crear_aterrizaje_muestra()))
    if rid == "ultimo":          # el botón de rebobinar: el que acabas de volar, o el último que quedó guardado
        actual = repeticion.grabador.actual()
        if actual:
            return jsonify(repeticion.reproductor.cargar(actual))
        rid = (repeticion.listar()[:1] or [{}])[0].get("id") or ""
        if not rid:
            return jsonify({"ok": False, "error": "Todavía no hay ningún vuelo grabado."})
    rid_limpio = repeticion._id_seguro(rid)
    if not rid_limpio:
        return jsonify({"ok": False, "error": "Falta elegir una repetición."})
    ruta_gz = os.path.join(repeticion.CARPETA, rid_limpio + ".rep.json.gz")
    return jsonify(repeticion.reproductor.cargar_archivo(ruta_gz))


@app.route("/api/repeticion/control", methods=["POST"])
def api_repeticion_control():
    d = request.get_json(silent=True) or {}
    return jsonify(repeticion.reproductor.controlar(d.get("accion"), d.get("valor")))


@app.route("/api/repeticion/borrar", methods=["POST"])
def api_repeticion_borrar():
    d = request.get_json(silent=True) or {}
    rid = str(d.get("id") or request.args.get("id") or "")
    return jsonify({"ok": repeticion.borrar(rid)})


@app.route("/api/navdata")
def api_navdata():
    """Aeropuertos y VOR dentro de un radio (nm) del punto dado."""
    if not NAV["ready"]:
        return jsonify({"ready": False, "airports": [], "vors": []})
    try:
        lat = float(request.args.get("lat"))
        lon = float(request.args.get("lon"))
    except (TypeError, ValueError):
        return jsonify({"ready": True, "airports": [], "vors": []})
    # Un radio ilegible (?radius=abc, vacío, nan) daba error 500: usamos el de por defecto.
    try:
        radius = float(request.args.get("radius", 120))
    except ValueError:
        radius = 120.0
    if not math.isfinite(radius) or radius <= 0:
        radius = 120.0

    def near(items):
        res = []
        for it in items:
            d = _haversine_nm(lat, lon, it["lat"], it["lon"])
            if d <= radius:
                res.append(it)
        return res

    airports = near(NAV["airports"])
    # Limitamos para no saturar el mapa: priorizamos los grandes/medianos
    order = {"large_airport": 0, "medium_airport": 1, "small_airport": 2}
    airports.sort(key=lambda a: order.get(a.get("type"), 3))
    airports = airports[:60]
    vors = near(NAV["vors"])[:40]
    return jsonify({"ready": True, "airports": airports, "vors": vors})












@app.route("/api/msfs_plan")
def api_msfs_plan():
    return jsonify(read_msfs_plan())
























@app.route("/api/simbrief", methods=["GET", "POST"])
def api_simbrief():
    """POST: trae el último plan de ese usuario de simBrief para ponerlo en el mapa. GET: el usuario
    guardado. No toca el viaje del día."""
    if request.method == "GET":
        return jsonify({"ok": True, "usuario": simbrief.leer().get("usuario") or ""})
    d = request.get_json(silent=True)
    usuario = str((d if isinstance(d, dict) else {}).get("usuario") or "").strip() or simbrief.leer().get("usuario")
    try:
        plan = simbrief.convertir(simbrief.pedir(usuario))
    except simbrief.SimbriefError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    simbrief.guardar(usuario, plan)
    return jsonify({"ok": True, "plan": plan})


@app.route("/api/aerovias")
def api_aerovias():
    """Las aerovías entre dos aeropuertos, para el mapa donde se cambia la ruta del plan."""
    try:
        lat, lon, dlat, dlon = (float(request.args.get(k)) for k in ("lat", "lon", "dlat", "dlon"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "reason": "bad_params"})
    red = aerovias_entre(lat, lon, dlat, dlon)
    return jsonify(dict(red, ok=True) if red else {"ok": False, "reason": "sin_aerovias"})


@app.route("/api/puntos")
def api_puntos():
    """Qué es cada punto de la ruta, para dibujarlo con su símbolo: ?p=RNG,5.98,-75.41;OSUSO,... (server/lnm.py).
    Sin la base del juego, al menos los VOR y los aeropuertos salen de OurAirports."""
    puntos = []
    for t in (request.args.get("p") or "").split(";")[:200]:
        try:
            i, la, lo = t.rsplit(",", 2)
            puntos.append((i.strip().upper(), float(la), float(lo)))
        except ValueError:
            return jsonify({"ok": False, "reason": "bad_params"})
    son = lnm.que_son(puntos) or [None] * len(puntos)
    for k, (i, la, lo) in enumerate(puntos):
        if son[k] is None:
            v = next((v for v in NAV["vors"] if v["id"] == i and _haversine_nm(la, lo, v["lat"], v["lon"]) < 3), None)
            a = None if v else next((a for a in NAV["airports"] if a["icao"] == i and _haversine_nm(la, lo, a["lat"], a["lon"]) < 3), None)
            son[k] = {"tipo": "vor", "nombre": v["name"], "freq": v["freq"]} if v else {"tipo": "aeropuerto", "nombre": a.get("name") or ""} if a else None
    return jsonify({"ok": True, "puntos": son})


@app.route("/api/procedimientos")
def api_procedimientos():
    """Las salidas, llegadas y aproximaciones publicadas de un aeropuerto (server/lnm.py). Con ok false y
    `falta` si Little Navmap todavía no ha leído el juego."""
    refrescar_msfs()
    icao = (request.args.get("icao") or "").strip().upper()
    p = lnm.procedimientos(icao)
    return jsonify(dict(p, ok=True, seguridad=tierra.seguridad(icao)) if p else {"ok": False, "falta": lnm.archivo() is None})


@app.route("/api/lugar")
def api_lugar():
    """Ciudad por la que se va pasando, para la pantalla de pasajero (asiento.js)."""
    try:
        lat, lon = float(request.args["lat"]), float(request.args["lon"])
    except (KeyError, ValueError):
        return jsonify({"ok": False}), 400
    a = cabina.buscar_lugar(lat, lon, 60.0) if abs(lat) <= 90 and abs(lon) <= 180 else None
    if not a:
        return jsonify({"ok": False})
    return jsonify({"ok": True, "ciudad": pasaporte.ciudad(a), "lat": a["lat"], "lon": a["lon"],
                    "nm": round(_haversine_nm(lat, lon, a["lat"], a["lon"]), 1)})


@app.route("/api/tierra")
def api_tierra():
    """Puerta, rodaje, frecuencias y aproximación frustrada de un tramo del viaje (server/tierra.py)."""
    with despacho.lock_despacho:
        v = despacho.cargar().get("viaje") or {}
    try:
        i = int(request.args.get("tramo") or 0)
    except ValueError:
        i = -1
    if not 0 <= i < len(v.get("tramos") or ()):
        return jsonify({"ok": False})
    return jsonify(_tierra(v, i, "salida" if request.args.get("modo") == "salida" else "llegada") or {"ok": False})


def _tierra(v, i, modo):
    with lock:
        lat, lon = (state.get("lat"), state.get("lon")) if state.get("on_ground") else (None, None)
    d = tierra.de_tramo(v, i, modo, lat, lon)
    return dict(d, ok=True) if d else None


def _copiloto_tierra(texto, destino):
    """Radio, rodaje, puerta, frustrada, altura mínima y esperas para el copiloto: el texto, o (texto, espera
    para dibujar). None si no preguntó eso o no hay datos."""
    t = copiloto._pregunta(texto)
    que = tierra.que_pregunta(t)
    if not que or lnm.archivo() is None:
        return None
    with despacho.lock_despacho:
        est = despacho.cargar()
    v, i = est.get("viaje") or {}, est.get("tramo") or 0
    tramo = v["tramos"][i] if i < len(v.get("tramos") or ()) else None
    with lock:
        lat, lon, suelo = state.get("lat"), state.get("lon"), state.get("on_ground")
    aqui = nearest_airport(lat, lon, max_nm=5.0) if lat is not None and suelo else None
    if que == "radio":
        ap = copiloto.buscar_aeropuerto(texto, NAV["airports"]) or aqui \
            or next((a for a in NAV["airports"] if a["icao"] == destino), None)
        return tierra.decir_radio(t, ap["icao"], pasaporte.ciudad(ap)) if ap else None
    if que in ("minima", "espera"):
        # En tierra se pregunta por el destino igual que en el aire: es para donde se va
        icao = tramo["destino"] if tramo else destino
        ap = next((a for a in NAV["airports"] if a["icao"] == icao), None)
        nombre = (tramo or {}).get("destino_nombre") or (pasaporte.ciudad(ap) if ap else icao)
        if que == "minima":
            return tierra.decir_minima(icao, nombre, lat, lon, plan_vuelo.del_tramo(tramo).get("pista_llegada"))
        seg = tierra.seguridad(icao)
        e = tierra.escoger_espera(seg, t, lat, lon)
        return (tierra.decir_espera(e, None if suelo else lat, lon, seg), e) if e else None
    if not tramo:
        return None
    if que == "frustrada":
        x = (_tierra(v, i, "llegada") or {}).get("frustrada")
        return x and "Si nos vamos al aire en %s: %s" % (tramo.get("destino_nombre") or tramo["destino"], x[0].lower() + x[1:])
    d = _tierra(v, i, "salida" if aqui and aqui["icao"] == tramo["origen"] else "llegada")
    if not d:
        return None
    if d.get("dice"):
        return d["dice"]
    if suelo and aqui and aqui["icao"] == tramo["origen"]:
        return "Firma el plan con la pista y te digo por dónde rodar."
    return d["puesto"] and "En %s nos toca: %s. Al aterrizar te digo por dónde rodar." % (d["nombre"], d["puesto"][0].lower() + d["puesto"][1:])


@app.route("/api/genroute_awy")
def api_genroute_awy():
    """Rutas por aerovías reales. Devuelve varias opciones para elegir."""
    if not AWY["ready"]:
        return jsonify({"ok": False, "reason": "sin_aerovias"})
    try:
        lat = float(request.args.get("lat")); lon = float(request.args.get("lon"))
        dlat = float(request.args.get("dlat")); dlon = float(request.args.get("dlon"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "reason": "bad_params"})

    directo = _haversine_nm(lat, lon, dlat, dlon)
    opciones, usadas, vistas = [], set(), set()
    for _ in range(4):                       # hasta cuatro alternativas distintas
        pts = route_by_airways(lat, lon, dlat, dlon, penal=usadas)
        if not pts:
            break
        vias = _resumen_aerovias(pts)
        firma = ">".join(vias) or ">".join(p["id"] for p in pts[:6])
        if firma not in vistas:
            vistas.add(firma)
            corta = _comprimir(pts, dlat, dlon)
            total = _path_len(lat, lon, corta, dlat, dlon)
            opciones.append({"waypoints": corta, "airways": vias,
                             "distance_nm": round(total, 1),
                             "detour_pct": round((total / directo - 1) * 100, 1) if directo > 0 else 0})
        usadas.update(vias)
        if not vias:
            break

    mar = oceano.ruta(lat, lon, dlat, dlon)         # las aerovías solas rodean el océano
    if mar:
        corta = _comprimir(mar, dlat, dlon)
        total = _path_len(lat, lon, corta, dlat, dlon)
        opciones.append({"waypoints": corta, "airways": _resumen_aerovias(mar), "oceano": True, "distance_nm": round(total, 1),
                         "detour_pct": round((total / directo - 1) * 100, 1)})
    if not opciones:
        return jsonify({"ok": False, "reason": "no_route"})
    opciones.sort(key=lambda o: o["distance_nm"])
    return jsonify({"ok": True, "options": opciones[:4], "direct_nm": round(directo, 1)})


@app.route("/api/genroute")
def api_genroute():
    if not NAV["ready"]:
        return jsonify({"ok": False, "reason": "nav_not_ready"})
    try:
        lat = float(request.args.get("lat"))
        lon = float(request.args.get("lon"))
        dlat = float(request.args.get("dlat"))
        dlon = float(request.args.get("dlon"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "reason": "bad_params"})

    wps, total, leg = generate_route_auto(lat, lon, dlat, dlon)
    if wps is None:
        return jsonify({"ok": False, "reason": "no_route"})

    direct = _haversine_nm(lat, lon, dlat, dlon)
    return jsonify({
        "ok": True,
        "waypoints": wps,
        "distance_nm": round(total, 1),
        "direct_nm": round(direct, 1),
        "detour_pct": round((total / direct - 1) * 100, 1) if direct > 0 else 0,
        "max_leg_nm": leg,
    })















@app.route("/api/history")
def api_history():
    """Vuelos guardados, del más nuevo al más viejo."""
    h = read_history()
    for i, e in enumerate(h):
        e.setdefault("id", i + 1)          # entradas viejas no tenían identificador
    # Las copias de un mismo vuelo van marcadas ("duplicado") y el historial las oculta
    return jsonify(list(reversed(marcar_duplicados(h))))


@app.route("/api/history/mapa")
def api_history_mapa():
    """Todos los vuelos juntos para el mapa del historial (ver vuelos_para_mapa)."""
    return jsonify(vuelos_para_mapa())


@app.route("/api/history/delete", methods=["POST"])
def api_history_delete():
    try:
        fid = int(request.args.get("id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False})
    # Con el candado del historial y lectura estricta: si no se pudo leer ahora, no se
    # escribe (antes una lectura fallida era "historial vacío" y quedaba vacío de verdad)
    with flight_store.lock_historial:
        try:
            h = read_history(estricto=True)
        except OSError:
            return jsonify({"ok": False, "reason": "no_se_pudo_leer"})
        for i, e in enumerate(h):
            e.setdefault("id", i + 1)
        nuevo = [e for e in h if e.get("id") != fid]
        if len(nuevo) == len(h):
            return jsonify({"ok": False, "reason": "not_found"})
        ok = write_history(nuevo)
    if ok:
        borrar_traza(fid)
    return jsonify({"ok": ok, "left": len(nuevo)})


@app.route("/api/history/<int:fid>/traza")
def api_history_traza(fid):
    """Traza simplificada de un vuelo del historial: {"id", "tramos": [[[lat, lon, alt_ft]...]...]}.
    Solo la tienen los vuelos archivados desde que existe (2026-11-22); los viejos dan 404."""
    t = leer_traza(fid)
    if t is None:
        return jsonify({"error": "sin_traza"}), 404
    return jsonify(t)


@app.route("/api/airport")
def api_airport():
    """Busca un aeropuerto por ICAO en TODA la base, no solo cerca del avión.
    Hace falta para mostrar el nombre del destino cuando está a miles de millas."""
    icao = (request.args.get("icao") or "").strip().upper()
    if not icao or not NAV["ready"]:
        return jsonify({})
    for a in NAV["airports"]:
        if icao in (a["icao"].upper(), (a.get("viejo") or "").upper()):
            return jsonify(a)
    return jsonify({})


@app.route("/api/huso")
def api_huso():
    """Qué hora es en el destino: {"s": segundos sobre Zulu, "lugar": "Japón", "hora_de": "hora de Japón"}. Un punto del mapa
    sin código usa el del aeropuerto más cercano; si no hay ninguno (el mar), {} y se queda el reloj del avión."""
    lat, lon = request.args.get("lat", type=float), request.args.get("lon", type=float)
    d = husos.de(request.args.get("icao"))
    if not d and lat is not None and lon is not None and math.isfinite(lat) and math.isfinite(lon):
        d = husos.de_aeropuerto(nearest_airport(lat, lon, max_nm=100.0))
    return jsonify(d or {})


# ---------------------------------------------------------------------------
# Despacho de aerolínea (Etapa A del plan de cabina). La lógica vive en server/despacho.py;
# acá solo se juntan los datos de la app (posición, hora del sim, NAV) y se responde.
# ---------------------------------------------------------------------------
def _llegadas_de_alla(est):
    """El viaje para la página, con la llegada de cada tramo en la hora del destino (`llega_h`) y de dónde es esa hora
    (`llega_de`, solo si allá es otra). Va en una copia: lo guardado sigue en la hora de salida, que mide los retrasos."""
    v = est.get("viaje")
    if not v or not v.get("tramos"):
        return est
    tramos = []
    for t in v["tramos"]:
        mas = husos.cambio(t.get("origen"), t.get("destino")) if t.get("sta") is not None else 0
        tramos.append(dict(t, llega_h=(t["sta"] + mas) % 86400, llega_de=husos.de(t["destino"])["hora_de"]) if mas else t)
    return dict(est, viaje=dict(v, tramos=tramos))


def _despacho_respuesta(est=None, **extra):
    resumen, errores, existe = despacho.flota_actual()
    with lock:
        lat, lon, hora = state.get("lat"), state.get("lon"), state.get("local_time")
        plan_msfs = dict(state.get("fplan") or {})
        avion = {k: state.get(k) for k in ("aircraft", "ac_icao", "ac_mtow_lb", "atc_airline", "zulu_dia")}
        atc_id, en_tierra = state.get("atc_id"), state.get("on_ground")
    cerca = nearest_airport(lat, lon, max_nm=5.0) if lat is not None else None
    aerolineas = []
    for slug, d in resumen.items():
        tipos = [{"tipo": t, "nombre": flota.TIPOS[t]["nombre"], "libreas": len(ls)}
                 for t, ls in sorted(d["tipos"].items()) if t in flota.TIPOS]
        if tipos:
            aerolineas.append({"slug": slug, "nombre": d["nombre"],
                               "red": slug in despacho.REDES, "tipos": tipos})
    # Primero las que tienen red de rutas cargada (las "de verdad"), después el resto.
    aerolineas.sort(key=lambda a: (not a["red"], a["nombre"].lower()))
    if est is None:
        with despacho.lock_despacho:
            est = despacho.cargar()
    # El piloto activo (Etapa F): si ya trabaja para una aerolínea, la página solo ofrece esa.
    with perfiles.lock_perfiles:
        p = perfiles.activo(_perfiles_cargados())
    return jsonify(dict({
        "ok": True,
        "perfil": {"id": p["id"], "nombre": p["nombre"], "aerolinea": p.get("aerolinea"),
                   "aerolinea_nombre": p.get("aerolinea_nombre"), "con_foto": bool(perfiles.ruta_avatar(p))},
        "flota": {"existe": existe, "errores": errores[:20], "aerolineas": aerolineas},
        "estado": _llegadas_de_alla(est),
        "posicion_detectada": cerca["icao"] if cerca else None,
        "hora_sim": hora,
        "vuelo_libre": bool(est.get("vuelo_libre")),
        "copiloto": _copiloto_de_hoy(est)["nombre"],      # sale en el papel de la asignación
        "relevo": copiloto.aviso_relevo(p["id"], est) if en_tierra is not False else None,
        "especial": cabina.vuelo_especial(avion, est) or eventos.tarjeta(est),
        "eventos": eventos.para_la_pagina(resumen),
        # Lo que pide Operaciones para el tramo que sigue; en vuelo no se muestra
        "imprevisto": imprevistos.vigente(est) if en_tierra is not False else None,
        # Hasta dónde se puede adelantar el reloj para no esperar el tramo que sigue
        "adelanto": despacho.adelanto(est, hora) if en_tierra else None,
        "ficha_avion": aviones.ficha(read_history(), avion["aircraft"], atc_id),
        # Plan cargado en MSFS que la app no adoptó sola (cancelado, vuelo libre...): la página
        # lo ofrece con un botón (/api/despacho/usar_plan_msfs)
        "plan_msfs_sugerido": despacho.plan_sugerido(est, plan_msfs),
        # El avión cargado en MSFS claramente no es el del viaje (un Pilatus sobre un viaje
        # de Avianca): ese vuelo no cuenta como tramo. La página lo avisa; None si no.
        "avion_ajeno": ({"cargado": avion.get("aircraft"), "viaje": est["viaje"].get("tipo_nombre")
                         or est["viaje"].get("tipo")}
                        if despacho.viaje_activo(est) and despacho.avion_ajeno(est["viaje"], avion) else None),
    }, **extra))


@app.route("/api/logos")
def api_logos():
    """Logo de cada aerolínea ({slug: url}); la página los pone en vez del nombre."""
    resumen, _, _ = despacho.flota_actual()
    return jsonify(flota.mapa_logos({s: d.get("nombre") for s, d in resumen.items()}))


@app.route("/api/despacho/adelantar", methods=["POST"])
def api_despacho_adelantar():
    """Adelanta el reloj del juego hasta poco antes de la salida del tramo que sigue. Solo parado en tierra."""
    with lock:
        local, zulu, dia = state.get("local_time"), state.get("zulu_time"), state.get("zulu_dia")
        quieto = bool(state.get("connected") and state.get("on_ground")) and (state.get("gs") or 0) < 1
    if not quieto or local is None or zulu is None:
        return jsonify({"ok": False, "motivo": "Solo se puede con el avión parado en tierra."}), 409
    if cabina.bajando():
        return jsonify({"ok": False, "motivo": "Espera a que bajen todos."}), 409
    hora = despacho.adelanto(despacho.cargar(), local)
    if hora is None:
        return jsonify({"ok": False, "motivo": "No hace falta: la salida ya está cerca."}), 409
    nueva = zulu + (hora - local) % 86400
    otro_dia = dia % 366 + 1 if dia and nueva >= 86400 else None
    if not set_sim_time(int(nueva % 86400 // 3600), int(nueva % 3600 // 60), otro_dia):
        return jsonify({"ok": False, "motivo": "El juego no dejó cambiar la hora."}), 503
    return _despacho_respuesta(hora_nueva=hora)


@app.route("/api/despacho")
def api_despacho():
    _adelantar_fotos(despacho.cargar())
    return _despacho_respuesta()


@app.route("/api/despacho/rutas_aerolinea", methods=["GET"])
def api_despacho_rutas_aerolinea():
    """Devuelve aeropuertos (con lat/lon reales) y pares de rutas de una aerolínea."""
    aero = (request.args.get("aerolinea") or "").strip()
    if not aero:
        return jsonify({"ok": False, "motivo": "Indica una aerolínea válida."}), 400
    indice = despacho.indice_nav(NAV.get("airports") or ())
    res = despacho.rutas_red_aerolinea(aero, buscar_ap=lambda i: despacho.aeropuerto(i, indice))
    if not res or not res.get("encontrada"):
        return jsonify({"ok": False, "motivo": f"Aerolínea sin red de rutas disponible: {aero}."}), 404
    return jsonify({
        "ok": True,
        "sin_rutas": bool(res.get("sin_rutas")),
        "aerolinea_icao": res["aerolinea_icao"],
        "aerolinea_slug": res["aerolinea_slug"],
        "aerolinea_nombre": res["aerolinea_nombre"],
        "aeropuertos": res["aeropuertos"],
        "rutas": res["rutas"],
    })


@app.route("/api/despacho/asignar", methods=["POST"])
def api_despacho_asignar():
    datos = request.get_json(silent=True) or {}
    posicion = (datos.get("posicion") or "").strip().upper()
    destino = (datos.get("destino") or "").strip().upper() or None
    try:
        minutos = int(datos["minutos"]) if datos.get("minutos") else None
    except (TypeError, ValueError):
        minutos = None
    alcance = datos.get("alcance") or None      # nacional / internacional (None = todos)
    modo = (datos.get("modo") or datos.get("modo_jornada") or "dia_normal").strip().lower()
    resumen, _, _ = despacho.flota_actual()
    slug = despacho.resolver_slug(datos.get("aerolinea"), resumen)
    aviso = None
    # Tipo de avión elegido a mano (selector partido en dos, idea del usuario): el viaje
    # sale solo con ese tipo; sin elegir, el despacho elige entre todos los de la aerolínea.
    tipo = (datos.get("tipo") or "").strip().upper()
    if tipo and slug in resumen:
        # Elegido a mano: sale con ese, o con su hermano de familia avisando. Antes, si no
        # estaba en la flota, salía cualquier otro sin decir nada.
        tipos = resumen[slug]["tipos"]
        hay = despacho.tipo_en_flota(tipo, tipos)
        nombre_t = (flota.TIPOS.get(tipo) or {}).get("nombre") or tipo
        if hay is None:
            disponibles = sorted(t for t in tipos if t in flota.TIPOS)
            return jsonify({"ok": False, "codigo": "avion_no_disponible", "tipos_disponibles": disponibles,
                            "motivo": "No tienes ningún %s de %s en la flota. Disponibles: %s." % (
                                nombre_t, resumen[slug]["nombre"],
                                ", ".join(flota.TIPOS[t]["nombre"] for t in disponibles) or "ninguno")})
        if hay != tipo:
            aviso = "Sale con %s: no tienes %s de %s." % (
                flota.TIPOS[hay]["nombre"], nombre_t, resumen[slug]["nombre"])
        tipo = hay
    if not tipo:
        # "Cualquiera": si el avión cargado en el sim es de un tipo que la aerolínea tiene,
        # el viaje sale con ese (no tiene sentido asignar un E170 con un 787 en la pista)
        with lock:
            cargado = flota.normalizar_tipo(state.get("ac_icao") or "", state.get("aircraft") or "")
        tipo = cargado or ""
    if tipo and tipo in (resumen.get(slug) or {}).get("tipos", {}):
        resumen = dict(resumen, **{slug: dict(resumen[slug], tipos={tipo: resumen[slug]["tipos"][tipo]})})
    with lock:
        hora = state.get("local_time")
    indice = despacho.indice_nav(NAV["airports"])
    hoy = time.strftime("%Y-%m-%d")
    tipo_viaje = (datos.get("tipo_viaje") or "aerolinea").strip().lower()
    # Mismo orden de locks que /api/perfiles/elegir: perfiles y después despacho.
    with perfiles.lock_perfiles, despacho.lock_despacho:
        # El piloto solo vuela para su aerolínea; si no trabaja para nadie, el primer viaje
        # lo deja contratado (Etapa F). Se guarda solo si el viaje sale. El chárter va por fuera del
        # contrato: con cualquier aerolínea de la flota, sin contratar ni cambiar de empleo (2026-12-23).
        datos_pf = _perfiles_cargados()
        try:
            if tipo_viaje not in despacho.POR_FUERA:
                datos_pf = perfiles.contratar_si_libre(
                    datos_pf, slug, (resumen.get(slug) or {}).get("nombre") or slug, hoy)
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "codigo": "otra_aerolinea", "motivo": str(e)})
        est = despacho.cargar()
        try:
            est = despacho.asignar(
                est, slug, posicion, resumen, time.strftime("%Y-%m-%d"),
                random.randrange(1, 10 ** 9), minutos=minutos, hora_sim=hora,
                buscar_ap=lambda i: despacho.aeropuerto(i, indice),
                respaldo=lambda i: despacho.destinos_respaldo(i, NAV["airports"]),
                alcance=alcance, modo=modo, destino=destino,
                tipo_viaje=tipo_viaje, evento=datos.get("evento") if isinstance(datos.get("evento"), dict) else None)
            despacho.anotar_pesos(est, datos.get("combustible_objetivo_kg"), datos.get("peso_carga_kg"))
        except despacho.DespachoError as e:
            return jsonify({"ok": False, "codigo": "no_asignable", "motivo": str(e)})
        despacho.guardar(est)
        perfiles.guardar(datos_pf)
    paradas = est["viaje"].get("escalas_tecnicas")
    if paradas:
        aviso = " ".join(x for x in (aviso, "Directo no llega: para en %s." % " y ".join(
            [", ".join(paradas[:-1]), paradas[-1]] if paradas[1:] else paradas)) if x)
    raro = est["viaje"].get("fuera_de_regla")
    if raro:
        aviso = " ".join(x for x in (aviso, "Ojo: %s. El vuelo sale igual." % raro) if x)
    return _despacho_respuesta(est, **({"aviso": aviso} if aviso else {}))


@app.route("/api/despacho/vuelo_libre", methods=["POST"])
def api_despacho_vuelo_libre():
    """`{activo}`: en vuelo libre la app no arma viajes sola con el plan de MSFS. No toca el
    viaje que haya: si vuelas su tramo, cuenta igual."""
    activo = bool((request.get_json(silent=True) or {}).get("activo"))

    def cambiar(est):
        if bool(est.get("vuelo_libre")) == activo:
            return None, est
        est = dict(est, vuelo_libre=activo)
        return est, est
    return _despacho_respuesta(despacho.mutar(cambiar))


@app.route("/api/despacho/pausa", methods=["POST"])
def api_despacho_pausa():
    """`{seguir}`: false deja el viaje en pausa para volar otra cosa; true vuelve a él. Con varios
    en pausa, `cual` dice a cuál (0, o sin decir nada: el último que se dejó)."""
    datos = request.get_json(silent=True) or {}
    seguir, cual = bool(datos.get("seguir")), datos.get("cual")
    cual = cual if isinstance(cual, int) else 0
    with lock:
        if state.get("on_ground") is False:
            return jsonify({"ok": False, "codigo": "vuelo_en_curso", "motivo": "Aterriza antes de cambiar de vuelo."}), 409
        hora, plan_msfs = state.get("local_time"), dict(state.get("fplan") or {})

    def cambiar(est):
        nuevo = despacho.retomar(est, hora, cual) if seguir else despacho.pausar(est, plan_msfs)
        return nuevo, nuevo
    try:
        return _despacho_respuesta(despacho.mutar(cambiar))
    except despacho.DespachoError as e:
        return jsonify({"ok": False, "codigo": "sin_pausa", "motivo": str(e)}), 409


@app.route("/api/despacho/usar_plan_msfs", methods=["POST"])
def api_despacho_usar_plan_msfs():
    """Adopta a propósito el plan cargado en MSFS, aunque se haya cancelado antes."""
    with lock:
        muestra = dict(state)
    if muestra.get("on_ground") is False:
        return jsonify({"ok": False, "codigo": "vuelo_en_curso",
                        "motivo": "Aterriza antes de cambiar de viaje."}), 409
    if not despacho.par_del_plan(muestra.get("fplan")):
        return jsonify({"ok": False, "codigo": "sin_plan_msfs",
                        "motivo": "MSFS no tiene un plan de vuelo completo cargado."})
    est, _ = cabina.sincronizar_plan_msfs(muestra, guardar=True, hits_min=1, forzar=True)
    return _despacho_respuesta(est)


@app.route("/api/despacho/imprevisto", methods=["POST"])
def api_despacho_imprevisto():
    """`{acepta}`: responde lo que pidió Operaciones (server/imprevistos.py)."""
    acepta = (request.get_json(silent=True) or {}).get("acepta")
    if not isinstance(acepta, bool):
        return jsonify({"ok": False, "motivo": "Falta la respuesta."}), 400
    with lock:
        if state.get("on_ground") is False:
            return jsonify({"ok": False, "codigo": "vuelo_en_curso", "motivo": "Eso se decide en tierra."}), 409

    def responder(est):
        nuevo = imprevistos.resolver(est, acepta)
        return nuevo, nuevo
    est = despacho.mutar(responder)
    if est is None:
        return jsonify({"ok": False, "codigo": "vencido", "motivo": "Eso ya no aplica a tu viaje."}), 409
    return _despacho_respuesta(est)


def _plan_datos(est):
    aps = NAV.get("airports") or ()
    indice = despacho.indice_nav(aps)
    with lock:
        avion = {k: state.get(k) for k in ("aircraft", "ac_icao", "ac_mtow_lb", "atc_airline", "zulu_dia")}
    # En el menú el juego todavía no dice qué día es: vale el de hoy
    if avion["zulu_dia"] is None:
        avion["zulu_dia"] = time.gmtime().tm_yday
    return plan_vuelo.datos(est, lambda i: despacho.aeropuerto(i, indice), plan_vuelo.candidatos_alterno(aps),
                            cabina.vuelo_especial(avion, est))


@app.route("/api/despacho/plan", methods=["GET", "POST"])
def api_despacho_plan():
    """Plan de vuelo del tramo que toca (server/plan_vuelo.py). POST: `{clave, valores, pistas,
    puntos, crucero, respuesta, firmar}` guarda lo que venga; `{papel: true}` firma la asignación."""
    error = None
    if request.method == "POST":
        c = request.get_json(silent=True)
        if not isinstance(c, dict):
            return jsonify({"ok": False, "motivo": "Falta el plan."}), 400

        def cambiar(est):
            if c.get("papel"):
                return plan_vuelo.firmar_papel(est), None
            if c.get("clave") != plan_vuelo.clave(est):
                raise plan_vuelo.PlanError("Ese ya no es el vuelo que toca.", 409)
            return plan_vuelo.guardar(est, c, _plan_datos(est)), None
        try:
            despacho.mutar(cambiar)
        except plan_vuelo.PlanError as e:
            error = e
    return _plan_respuesta(error)


def _plan_respuesta(error=None):
    with despacho.lock_despacho:
        est = despacho.cargar()
    t, d = plan_vuelo.tramo_actual(est), _plan_datos(est)
    plan = plan_vuelo.del_tramo(t)
    if t and t.get("crucero_ft") and not plan.get("crucero"):
        plan = dict(plan, crucero=t["crucero_ft"])      # el nivel que pidió al armar el evento
    out = {"ok": error is None, "clave": plan_vuelo.clave(est), "datos": d, "plan": plan,
           "ayudas": plan_vuelo.ayudas(d) if d else None,
           "revision": plan_vuelo.revisar(d, plan["valores"]) if d and plan.get("valores") else None,
           "copiloto": _copiloto_de_hoy(est)["nombre"],
           "simbrief": {"enlace": simbrief.enlace(t, est["viaje"].get("tipo"), d), "usuario": bool(simbrief.leer().get("usuario")),
                        "cuentas": simbrief.cuentas_de(simbrief.leer().get("plan"), t)} if t and d else None}
    if error is not None:
        return jsonify(dict(out, motivo=str(error))), error.codigo
    return jsonify(out)


# ---- El plan firmado, puesto en el avión (server/cargar_avion.py) ----
_cargando = threading.Lock()         # dos cargas a la vez se pisarían los tanques
# nuevo: se vio el menú o la pantalla de carga, así que el avión viene con lo que trae el juego
_vigia_carga = {"nuevo": False, "quieto": 0, "hecho": None}


def _estado_carga():
    with lock:
        return {k: state.get(k) for k in ("connected", "sin_posicion", "lat", "lon", "on_ground", "gs", "aircraft",
                                          "ac_icao", "ac_mtow_lb", "atc_airline")}


def _cargar_plan(est, p, dormir=time.sleep):
    """Lo pone en el avión y lo anota en el tramo. PlanError si ya se está cargando."""
    if not _cargando.acquire(blocking=False):
        raise plan_vuelo.PlanError("Ya estoy cargando el avión.", 409)
    try:
        clave = plan_vuelo.clave(est)
        _vigia_carga.update(nuevo=False, hecho=(clave, p["comb_kg"], p["carga_kg"]))
        mando = _Mando()
        try:
            r = cargar_avion.cargar(mando, p, dormir, _estado_carga())
        finally:
            mando.cerrar()
        despacho.mutar(lambda e: (cargar_avion.anotar(e, clave, r), None))
    finally:
        _cargando.release()


def _revisar_carga(dormir=time.sleep):
    """Una pasada: carga el avión solo, una vez por vuelo, cuando ya está quieto en la puerta. Si
    después cambias algo a mano en el juego, no se vuelve a tocar."""
    s, v = _estado_carga(), _vigia_carga
    if s["sin_posicion"]:
        v.update(nuevo=True, quieto=0)
        return
    if sim_aq is None or not s["connected"] or not s["on_ground"] or (s["gs"] or 0) > 1:
        v["quieto"] = 0
        return
    v["quieto"] += 1
    # Unos segundos quieto: recién aparecido, el juego todavía está poniendo sus propios pesos
    if v["quieto"] < 3 or cabina._pasajeros.perfil_vuelo == "casual_hermano":
        return
    with despacho.lock_despacho:
        est = despacho.cargar()
    if not plan_vuelo.del_tramo(plan_vuelo.tramo_actual(est)).get("firmado"):
        return
    p = cargar_avion.pedido(est, _plan_datos(est))
    if p is None or cargar_avion.por_que_no(est, s, solo=True):
        return
    hecho = v["hecho"] == (plan_vuelo.clave(est), p["comb_kg"], p["carga_kg"]) or cargar_avion.ya_cargado(est, p)
    if hecho and not v["nuevo"]:
        return
    mando = _Mando()
    try:
        # Mirar el CDU del PMDG abre otra conexión: cada 10 s alcanza
        if not cargar_avion.en_el_avion(mando) or (cargar_avion.es_pmdg(s) and v["quieto"] % 5) \
                or not cargar_avion.listo(mando, s):
            return
    finally:
        mando.cerrar()
    _cargar_plan(est, p, dormir)


def _vigilar_carga():
    while True:
        time.sleep(2)
        try:
            _revisar_carga()
        except Exception as e:
            print("Carga del avión:", e)


@app.route("/api/despacho/cargar", methods=["POST"])
def api_despacho_cargar():
    """Pone ya mismo en el avión el combustible y la carga del plan firmado. Tarda unos 10 s."""
    with despacho.lock_despacho:
        est = despacho.cargar()
    p = cargar_avion.pedido(est, _plan_datos(est))
    try:
        if p is None:
            raise plan_vuelo.PlanError("Primero firma el plan.", 409)
        motivo = "Primero abre el vuelo en MSFS." if sim_aq is None else cargar_avion.por_que_no(est, _estado_carga())
        if motivo:
            raise plan_vuelo.PlanError(motivo, 409)
        _cargar_plan(est, p)
    except plan_vuelo.PlanError as e:
        return _plan_respuesta(e)
    return _plan_respuesta()


@app.route("/api/despacho/cancelar", methods=["POST"])
def api_despacho_cancelar():
    historial = read_history()
    with lock:
        plan_msfs = dict(state.get("fplan") or {})
    with perfiles.lock_perfiles, despacho.lock_despacho:
        antes = despacho.cargar()
        por_fuera = (antes.get("viaje") or {}).get("tipo_viaje") in despacho.POR_FUERA
        est = despacho.cancelar(antes, plan_msfs)
        despacho.guardar(est)
        # Si el viaje cancelado fue el que lo contrató y no voló nada, queda libre otra vez
        datos_pf = _perfiles_cargados()
        p = perfiles.activo(datos_pf)
        if p.get("aerolinea") and not por_fuera:
            nuevo = perfiles.soltar_si_no_volo(datos_pf, _vuelos_con(historial, datos_pf, p))
            if nuevo is not datos_pf:
                perfiles.guardar(nuevo)
    return _despacho_respuesta(est)


def _vuelos_con(historial, datos_pf, p):
    """Vuelos del despacho del piloto con su aerolínea actual desde que entró a ella."""
    abierto = [e for e in p.get("empleos") or [] if e.get("hasta") is None]
    desde = abierto[-1]["desde"] if abierto else ""
    n = 0
    for v in historial:
        d = v.get("despacho") or {}
        if (d and not v.get("duplicado") and not servicio._es_vuelo_casual(v) and d.get("aerolinea") == p["aerolinea"]
                and d.get("perfil", datos_pf.get("primero")) == p["id"]
                and time.strftime("%Y-%m-%d", time.localtime(v.get("end_time") or 0)) >= desde):
            n += 1
    return n


@app.route("/api/despacho/flota", methods=["POST"])
def api_despacho_flota():
    """Arma data/flota.txt leyendo las libreas instaladas (paso A2). Si ya existe, solo la
    reemplaza con {"reemplazar": true}: el usuario la puede haber corregido a mano."""
    datos = request.get_json(silent=True) or {}
    if os.path.exists(despacho.FLOTA_FILE) and not datos.get("reemplazar"):
        return jsonify({"ok": False, "motivo": "Ya tienes una flota guardada."})
    base = carpeta_paquetes()
    if not base:
        return jsonify({"ok": False, "motivo": "No encontré la carpeta de MSFS (UserCfg.opt)."})
    entradas, n = flota.generar_desde_disco([os.path.join(base, "Community"),
                                             os.path.join(base, "Official")])
    if not entradas:
        return jsonify({"ok": False, "motivo": "No reconocí ninguna librea de aerolínea."})
    flota.escribir(despacho.FLOTA_FILE, entradas)
    return _despacho_respuesta(generada=len(entradas), libreas=n)


def _flota_al_dia():
    """Al abrir la app: los aviones instalados después de armar la flota entran solos."""
    try:
        base = carpeta_paquetes()
        nuevas = flota.poner_al_dia(despacho.FLOTA_FILE, [os.path.join(base, "Community"), os.path.join(base, "Official")],
                                    os.path.join(DATA_DIR, "flota-vistas.json")) if base else []
        if nuevas:
            print("Flota: %d librea(s) nueva(s): %s" % (len(nuevas), ", ".join(e["librea"] for e in nuevas)), flush=True)
    except Exception as e:
        print("Flota:", e, flush=True)


# ---------------------------------------------------------------------------
# Perfiles de piloto (Etapa F, empezada): el selector de la entrada (perfiles.js) los pide
# acá. La lógica vive en server/perfiles.py.
# ---------------------------------------------------------------------------
def _perfiles_cargados():
    return perfiles.cargar(despacho.cargar(), time.strftime("%Y-%m-%d"))


def _pilotos_y_despacho():
    """(pilotos, despacho del activo), con los dos candados tomados. Si la app se cortó en medio de un cambio de
    piloto, despacho.json todavía es del anterior: aquí se arregla."""
    datos, est = _perfiles_cargados(), despacho.cargar()
    suyo = perfiles.cuadrar(datos, est, despacho.estado_vacio)
    if suyo is None:
        return datos, est
    despacho.guardar(suyo)
    return datos, suyo


def _cuadrar_piloto():
    """Al abrir la app."""
    try:
        with perfiles.lock_perfiles, despacho.lock_despacho:
            _pilotos_y_despacho()
    except OSError as e:
        print("No pude revisar de quién es el viaje:", e, flush=True)


def _tramo_en_el_aire():
    """El tramo del viaje que se está volando, desde el despegue hasta que el vuelo queda guardado. None si no
    hay o si lo que se vuela es otra cosa."""
    if not fue_al_aire or vuelo_archivado:
        return None
    est = despacho.cargar()
    with lock:
        sale = route[0] if route else None
        avion = dict(flight_store.ciclo["avion"] or state)
    ap = nearest_airport(sale[0], sale[1]) if sale else None
    if not ap or not despacho.viaje_activo(est) or despacho.avion_ajeno(est["viaje"], avion):
        return None
    t = est["viaje"]["tramos"][est.get("tramo", 0)]
    return t if despacho._mismo_aeropuerto(ap["icao"], t["origen"]) else None


@app.route("/api/perfiles")
def api_perfiles():
    with perfiles.lock_perfiles:
        return jsonify(dict(perfiles.resumen(_perfiles_cargados()), ok=True))


@app.route("/api/perfiles/avatar/<pid>")
def api_perfiles_avatar(pid):
    from flask import send_file, abort
    with perfiles.lock_perfiles:
        ruta = perfiles.ruta_avatar(perfiles.buscar(_perfiles_cargados(), pid))
    if not ruta:
        abort(404)
    return send_file(ruta)            # sin plazo: el navegador pregunta si cambió


@app.route("/api/perfiles/elegir", methods=["POST"])
def api_perfiles_elegir():
    pid = (request.get_json(silent=True) or {}).get("id")
    with perfiles.lock_perfiles:
        en_uso = perfiles.activo(_perfiles_cargados())
    if pid != en_uso["id"]:
        # El vuelo es del piloto que lo voló: si ya parqueó, se guarda antes de cambiar
        if quieto_desde is not None and _aterrizo():
            _archivar_ya()
        t = _tramo_en_el_aire()
        if t:
            return jsonify({"ok": False, "codigo": "vuelo_en_curso",
                            "motivo": "%s va volando el %s a %s. Cambia de piloto al terminar, o cancela antes ese viaje." % (
                                en_uso["nombre"], t.get("vuelo") or "vuelo", t["destino"])}), 409
    with perfiles.lock_perfiles, despacho.lock_despacho:
        antes, est = _pilotos_y_despacho()
        try:
            datos, est = perfiles.elegir(antes, pid, est, despacho.estado_vacio)
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "motivo": str(e)})
        cambia = datos["activo"] != antes["activo"]     # volver a elegir el mismo no borra nada
        perfiles.guardar(datos)     # primero: ya lleva adentro el viaje del que se va
        if cambia:
            try:
                despacho.guardar(est)       # despacho.json es siempre el del perfil activo
            except OSError:
                perfiles.guardar(antes)     # todo como estaba
                raise
    if cambia:
        cabina.cambiar_piloto()
    return jsonify(dict(perfiles.resumen(datos), ok=True))


@app.route("/api/perfiles/crear", methods=["POST"])
def api_perfiles_crear():
    nombre = (request.get_json(silent=True) or {}).get("nombre")
    usados = {(v.get(k) or {}).get("perfil") for v in read_history(estricto=True) for k in ("despacho", "copiloto")}
    usados |= fotos.pilotos() | permanencia.pilotos()
    with perfiles.lock_perfiles:
        try:
            datos, _ = perfiles.crear(_perfiles_cargados(), nombre, time.strftime("%Y-%m-%d"), usados)
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "motivo": str(e)})
        perfiles.guardar(datos)
        return jsonify(dict(perfiles.resumen(datos), ok=True))


def _perfiles_cambio(fn):
    """Aplica un cambio de server/perfiles.py al archivo y responde como /api/perfiles."""
    with perfiles.lock_perfiles:
        try:
            datos = fn(_perfiles_cargados())
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "motivo": str(e)})
        perfiles.guardar(datos)
        return jsonify(dict(perfiles.resumen(datos), ok=True))


@app.route("/api/perfiles/borrar", methods=["POST"])
def api_perfiles_borrar():
    pid = (request.get_json(silent=True) or {}).get("id")
    r = _perfiles_cambio(lambda d: perfiles.borrar(d, pid))
    if r.get_json().get("ok"):
        permanencia.apartar_guardados(pid)
    return r


@app.route("/api/perfiles/renombrar", methods=["POST"])
def api_perfiles_renombrar():
    datos = request.get_json(silent=True) or {}
    return _perfiles_cambio(lambda d: perfiles.renombrar(d, datos.get("id"), datos.get("nombre")))


@app.route("/api/perfiles/borrar_empleo", methods=["POST"])
def api_perfiles_borrar_empleo():
    i = (request.get_json(silent=True) or {}).get("indice")
    return _perfiles_cambio(lambda d: perfiles.borrar_empleo(d, i))


@app.route("/api/perfiles/renunciar", methods=["POST"])
def api_perfiles_renunciar():
    # El viaje era de esa aerolínea: se cancela con el empleo (igual que al aceptar una oferta)
    with perfiles.lock_perfiles, despacho.lock_despacho:
        antes = _perfiles_cargados()
        try:
            datos = perfiles.renunciar(antes, time.strftime("%Y-%m-%d"))
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "motivo": str(e)})
        est = despacho.cargar()
        habia_pausa = est.pop("pausado", None)      # era de esa aerolínea
        if (est.get("viaje") or {}).get("aerolinea") == perfiles.activo(antes).get("aerolinea"):
            despacho.guardar(despacho.cancelar(est))
        elif habia_pausa:
            despacho.guardar(est)
        perfiles.guardar(datos)
    return jsonify(dict(perfiles.resumen(datos), ok=True))


# ---------------------------------------------------------------------------
# Carrera (Etapa G): ofertas de otras aerolíneas según la hoja del piloto. La lógica vive
# en server/carrera.py; las ofertas se ponen al día al abrir la pestaña Carrera.
# ---------------------------------------------------------------------------
def _carrera_numeros(datos, con_rep=False):
    p = perfiles.activo(datos)
    historial = read_history()
    h = servicio.hoja(historial, perfil=p["id"], primero=datos.get("primero"))
    rep = carrera.reputacion(historial, p["id"], datos.get("primero"))
    nums = carrera.numeros(h, p.get("aerolinea"), rep)
    return (nums, rep) if con_rep else nums


def _carrera_respuesta(datos, **extra):
    nums, rep = _carrera_numeros(datos, con_rep=True)
    return jsonify(dict(perfiles.resumen(datos), ok=True,
                        carrera=carrera.resumen(datos, nums, rep), **extra))


@app.route("/api/carrera")
def api_carrera():
    resumen, _, _ = despacho.flota_actual()
    # Solo aerolíneas con algún avión que el despacho sepa asignar
    candidatos = [s for s, d in resumen.items() if any(t in flota.TIPOS for t in d["tipos"])]
    with perfiles.lock_perfiles:
        datos = _perfiles_cargados()
        datos, nueva = carrera.al_dia(datos, _carrera_numeros(datos), candidatos,
                                      time.strftime("%Y-%m-%d"), random.Random())
        perfiles.guardar(datos)
        return _carrera_respuesta(datos, nueva=nueva)


@app.route("/api/carrera/aceptar", methods=["POST"])
def api_carrera_aceptar():
    oid = (request.get_json(silent=True) or {}).get("id")
    with perfiles.lock_perfiles, despacho.lock_despacho:
        try:
            datos, oferta = carrera.aceptar(_perfiles_cargados(), oid, time.strftime("%Y-%m-%d"))
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "motivo": str(e)})
        # El viaje que quedaba era de la aerolínea anterior: ya no le toca
        est = despacho.cargar()
        habia_pausa = est.pop("pausado", None)
        if est.get("viaje") and est["viaje"].get("aerolinea") != oferta["aerolinea"]:
            despacho.guardar(despacho.cancelar(est))
        elif habia_pausa:
            despacho.guardar(est)
        perfiles.guardar(datos)
        return _carrera_respuesta(datos)


@app.route("/api/carrera/rechazar", methods=["POST"])
def api_carrera_rechazar():
    oid = (request.get_json(silent=True) or {}).get("id")
    with perfiles.lock_perfiles:
        try:
            datos = carrera.rechazar(_perfiles_cargados(), oid)
        except perfiles.PerfilError as e:
            return jsonify({"ok": False, "motivo": str(e)})
        perfiles.guardar(datos)
        return _carrera_respuesta(datos)


@app.route("/api/servicio")
def api_servicio():
    """Hoja de servicio (server/servicio.py): lo volado para las aerolíneas del despacho."""
    with perfiles.lock_perfiles:
        datos = _perfiles_cargados()
    p = perfiles.activo(datos)
    return jsonify(dict(servicio.hoja(read_history(), perfil=p["id"], primero=datos.get("primero")),
                        piloto=p["nombre"]))


def _ficha_avion():
    with lock:
        titulo, atc_id = state.get("aircraft"), state.get("atc_id")
    return aviones.ficha(read_history(), titulo, atc_id)


@app.route("/api/avion")
def api_avion():
    """Historia del avión cargado (server/aviones.py): matrícula, horas y mantenimiento."""
    return jsonify({"ok": True, "ficha": _ficha_avion()})


@app.route("/api/pasaporte")
def api_pasaporte():
    """Sellos del piloto activo (server/pasaporte.py), sacados del historial."""
    with perfiles.lock_perfiles:
        datos = _perfiles_cargados()
    p = perfiles.activo(datos)
    aps = {a["icao"]: a for a in NAV["airports"]}
    return jsonify(dict(pasaporte.armar(read_history(), p["id"], datos.get("primero"), aps.get, time.time()),
                        piloto=p["nombre"]))


@app.route("/api/cabina")
def api_cabina():
    """Anuncios de cabina para el iPad (server/cabina.py). ?desde=<id> devuelve solo los
    nuevos; la página arranca pidiendo sin `desde` y toma ultimo_id para no repetir los
    viejos al recargar."""
    try:
        desde = int(request.args.get("desde", "0"))
    except ValueError:
        desde = 0
    if repeticion.reproductor.activo:
        ult, an = repeticion.reproductor.anuncios_desde(desde)
        return _con_turno_de_voz({"fase": "repeticion", "repeticion": True, "ultimo_id": ult, "ahora": time.time(),
                                  "contexto": {}, "anuncios": an})
    with cabina.lock_cabina:
        # ahora: la edad de cada anuncio se mide con el reloj de la PC, no con el del iPad
        respuesta = {"fase": cabina.cabina["fase"], "ultimo_id": cabina.cabina["ultimo_id"],
                        "ahora": time.time(),
                        "contexto": dict(cabina.cabina["contexto"]),
                        "anuncios": [a for a in cabina.cabina["anuncios"] if a["id"] > desde]}
    # Pasajeros (Etapa E): humor, puntaje y los comentarios desde ?desde_com=<id>
    try:
        desde_com = int(request.args.get("desde_com", "0"))
    except ValueError:
        desde_com = 0
    respuesta["pasajeros"] = cabina.resumen_pasajeros(desde_com)
    return _con_turno_de_voz(respuesta)


def _con_turno_de_voz(respuesta):
    # Con dos pantallas abiertas habla una sola (cabina.turno_de_voz)
    pagina = request.args.get("pagina", "")[:40]
    if pagina:
        try:
            toque_s = float(request.args.get("toque", "1e9"))
        except ValueError:
            toque_s = 1e9
        respuesta["habla"] = cabina.turno_de_voz(pagina, request.args.get("voz") == "1", toque_s)
    return jsonify(respuesta)


@app.route("/api/cabina/plano")
def api_cabina_plano():
    """Cómo dibujar la cabina del avión cargado (server/datos/cabinas.json o una genérica de su
    tamaño). La página lo pide solo cuando cambia de avión, no en cada vuelta."""
    with lock:
        icao, titulo, mtow = state.get("ac_icao"), state.get("aircraft"), state.get("ac_mtow_lb")
    tipo = flota.normalizar_tipo(icao or "", titulo or "") or None
    return jsonify({"tipo": tipo,
                    "plano": pasajeros.plano_para(tipo, flota.categoria_avion(tipo, mtow), mtow,
                                                 cabina.contexto_vista().get("slug"))})


@app.route("/api/cabina/modo", methods=["POST"])
def api_cabina_modo():
    """Modo de los pasajeros: auto / chill / estandar / exigente (se guarda en data/cabina.json)."""
    modo = (request.get_json(silent=True) or {}).get("modo", "")
    if not cabina.poner_modo(modo):
        return jsonify({"ok": False, "motivo": "Modo desconocido: %s" % modo}), 400
    return jsonify({"ok": True, "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/manual", methods=["GET", "POST"])
def api_cabina_manual():
    """Aerolínea e idioma de los anuncios elegidos a mano (pestaña Anuncios). '' = automático."""
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        if not cabina.poner_manual(d.get("aerolinea"), d.get("idioma")):
            return jsonify({"ok": False, "motivo": "Aerolínea o idioma desconocido"}), 400
    opciones = sorted(({"slug": s, "nombre": a.get("nombre") or s} for s, a in flota.AEROLINEAS.items()
                       if not s.startswith("_")), key=lambda a: a["nombre"].lower())
    return jsonify({"ok": True, "aerolinea": cabina.manual["aerolinea"], "idioma": cabina.manual["idioma"],
                    "opciones": opciones})


@app.route("/api/cabina/audio/<slug>/<archivo>")
def api_cabina_audio(slug, archivo):
    """Audio propio de un anuncio (data/audio/<slug>/, ver cabina.audio_para)."""
    if os.path.basename(slug) != slug or os.path.basename(archivo) != archivo or not archivo.lower().endswith(".mp3"):
        return "", 404
    carpeta = os.path.join(cabina.AUDIO_DIR, slug)
    if not os.path.isfile(os.path.join(carpeta, archivo)):
        return "", 404
    from flask import send_from_directory
    return send_from_directory(carpeta, archivo, mimetype="audio/mpeg")


@app.route("/api/cabina/probar", methods=["POST"])
def api_cabina_probar():
    """Dice un anuncio ya (botón "Probar" del menú), con la aerolínea y el destino de ahora."""
    clave = (request.get_json(silent=True) or {}).get("clave", "")
    with lock:
        estado = dict(state)
    a = cabina.probar(clave, estado, despacho.cargar())
    if not a:
        return jsonify({"ok": False, "motivo": "No hay anuncio '%s' para esta aerolínea" % clave}), 400
    return jsonify({"ok": True, "anuncio": a, "reaccion": a.get("reaccion"),
                    "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/servicio", methods=["POST"])
def api_cabina_servicio():
    """Activa o reanuda el servicio a bordo en crucero estable (Fase 1)."""
    try:
        res = cabina.iniciar_servicio()
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e), "pasajeros": cabina.resumen_pasajeros()}), 400
    return jsonify({"ok": True, **res, "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/alternos")
def api_cabina_alternos():
    """Devuelve 2-3 aeropuertos alternos cercanos reales desde navdata (Fase 7)."""
    with lock:
        est = dict(state)
    alts = cabina.alternos_cercanos(est.get("lat"), est.get("lon"), est.get("gs"), limite=4,
                                    excluir_icao=(cabina.cabina.get("contexto") or {}).get("destino_icao"),
                                    pista_m=cabina.pista_minima(est))
    return jsonify({"ok": True, "alternos": alts})


@app.route("/api/cabina/desviar", methods=["POST"])
def api_cabina_desviar():
    """Confirma desvío de emergencia a un aeropuerto alterno real (Fase 7)."""
    d = request.get_json(silent=True) or {}
    icao = (d.get("icao") or "").strip().upper()
    if not icao:
        return jsonify({"ok": False, "motivo": "Indica un código ICAO alterno."}), 400
    with lock:
        est = dict(state)
    try:
        res = cabina.desviar_a_alterno(icao, estado_sim=est, motivo=d.get("motivo"))
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, "icao": res["icao"], "nombre": res["nombre"],
                    "lat": res["lat"], "lon": res["lon"],
                    "destino_original": res["destino_original"], "aviso_plan": res.get("aviso_plan"),
                    "contexto": res["contexto"], "reaccion": res["reaccion"],
                    "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/desvio_cancelar", methods=["POST"])
def api_cabina_desvio_cancelar():
    """Vuelve al destino original del vuelo."""
    try:
        res = cabina.cancelar_desvio()
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, **res, "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/tono", methods=["POST"])
def api_cabina_tono():
    """Configura y persiste el tono/humor de cabina (familiar | broma_cabina | crudo_controlado)."""
    d = request.get_json(silent=True) or {}
    tono = str(d.get("tono") or "").strip().lower()
    if not cabina.poner_tono_humor(tono):
        return jsonify({"ok": False, "motivo": "Tono inválido (usa familiar, broma_cabina o crudo_controlado)."}), 400
    return jsonify({"ok": True, "tono_humor": tono})


@app.route("/api/cabina/perfil_vuelo", methods=["POST"])
def api_cabina_perfil_vuelo():
    """Configura y persiste el perfil de vuelo (carrera | casual_hermano)."""
    d = request.get_json(silent=True) or {}
    perfil = str(d.get("perfil") or "").strip().lower()
    if not cabina.poner_perfil_vuelo(perfil):
        return jsonify({"ok": False, "motivo": "Perfil inválido (usa carrera o casual_hermano)."}), 400
    return jsonify({"ok": True, "perfil_vuelo": perfil})


@app.route("/api/jornada/saves", methods=["GET"])
def api_jornada_saves():
    """Lista slots guardados (1..5) aislados por perfil + ultimo_slot_abierto."""
    perfil = request.args.get("perfil")
    return jsonify(permanencia.listar_slots(perfil=perfil))


@app.route("/api/jornada/guardar", methods=["POST"])
def api_jornada_guardar():
    """Guarda el estado actual de la jornada en slot_id (1..5) o auto-slot."""
    d = request.get_json(silent=True) or {}
    with lock:
        est_sim = dict(state)
    try:
        res = permanencia.guardar_slot(
            perfil=d.get("perfil"),
            slot_id=d.get("slot_id"),
            etiqueta=d.get("etiqueta"),
            es_autosave=bool(d.get("es_autosave")),
            estado_sim=est_sim,
            est_despacho=despacho.cargar(),
        )
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    if not res.get("ok"):
        return jsonify(res), int(res.get("status") or 400)
    return jsonify(res)


@app.route("/api/jornada/cargar", methods=["POST"])
def api_jornada_cargar():
    """Restaura un save state validando mismo avión obligatorio; 409 en conflicto_avion."""
    d = request.get_json(silent=True) or {}
    with lock:
        est_sim = dict(state)
    if est_sim.get("connected") and est_sim.get("on_ground") is False and not d.get("solo_lectura"):
        return jsonify({"ok": False, "codigo": "vuelo_en_curso",
                        "motivo": "Hay un vuelo en curso: aterriza antes de cargar otra jornada."}), 409
    avion_act = d.get("avion_icao_actual")
    if not avion_act and est_sim.get("connected"):
        avion_act = flota.normalizar_tipo(est_sim.get("ac_icao") or "", est_sim.get("aircraft") or "")
    res = permanencia.cargar_slot(
        d.get("slot_id"),
        perfil=d.get("perfil"),
        avion_icao_actual=avion_act,
        solo_lectura=bool(d.get("solo_lectura")),
        guardar_despacho=True,
        hora_sim=est_sim.get("local_time") if est_sim.get("connected") else None,
    )
    if not res.get("ok"):
        return jsonify(res), int(res.get("status") or 400)
    return jsonify(res)


@app.route("/api/jornada/saves/<int:slot_id>", methods=["DELETE"])
def api_jornada_eliminar_rest(slot_id):
    """Elimina un slot guardado (1..5) del perfil indicado sin tocar el otro perfil."""
    d = request.get_json(silent=True) or {}
    perfil = request.args.get("perfil") or d.get("perfil")
    res = permanencia.eliminar_slot(slot_id, perfil=perfil)
    if not res.get("ok"):
        return jsonify(res), int(res.get("status") or 400)
    return jsonify(res)


@app.route("/api/jornada/eliminar", methods=["POST"])
def api_jornada_eliminar():
    """Elimina un slot guardado vía POST `{perfil, slot_id}`."""
    d = request.get_json(silent=True) or {}
    res = permanencia.eliminar_slot(d.get("slot_id"), perfil=d.get("perfil"))
    if not res.get("ok"):
        return jsonify(res), int(res.get("status") or 400)
    return jsonify(res)


@app.route("/api/jornada/preparativo", methods=["POST"])
def api_jornada_preparativo():
    """Guarda borrador de vuelo en menú y devuelve checklist automático (estimado=True)."""
    d = request.get_json(silent=True) or {}
    indice = despacho.indice_nav(NAV["airports"])
    try:
        borrador = permanencia.crear_preparativo_menu(
            origen_icao=d.get("origen_icao"),
            destino_icao=d.get("destino_icao"),
            aerolinea_icao=d.get("aerolinea_icao"),
            avion_icao=d.get("avion_icao"),
            modo_jornada=d.get("modo_jornada", "dia_normal"),
            combustible_objetivo_kg=d.get("combustible_objetivo_kg"),
            peso_carga_borrador_kg=d.get("peso_carga_borrador_kg"),
            perfil=d.get("perfil"),
            buscar_ap=lambda i: despacho.aeropuerto(i, indice),
        )
    except (ValueError, despacho.DespachoError) as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, "preparativo": borrador})


@app.route("/api/jornada/permanencia", methods=["GET", "POST"])
def api_jornada_permanencia():
    """Consulta o actualiza estado de Modo Permanencia (pausa_sim vs. menu_sim)."""
    if request.method == "GET":
        return jsonify({"ok": True, "permanencia": permanencia.estado_permanencia()})
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify({"ok": False, "motivo": "Payload JSON inválido para permanencia."}), 400
    if "estado_sim" in d and d["estado_sim"] is not None and not isinstance(d["estado_sim"], dict):
        return jsonify({"ok": False, "motivo": "estado_sim debe ser un objeto JSON."}), 400
    if "campos_editados" in d and d["campos_editados"] is not None and not isinstance(d["campos_editados"], list):
        return jsonify({"ok": False, "motivo": "campos_editados debe ser una lista."}), 400
    if d.get("perfil") is not None and str(d.get("perfil")).strip().lower() not in permanencia.PERFILES_VALIDOS:
        return jsonify({"ok": False, "motivo": "Perfil inválido para permanencia."}), 400
    # `estado_sim` se ignora: la página mandaba "conectado y en tierra" fijo. El estado lo
    # calcula cabina.bucle con la telemetría de verdad.
    permanencia.registrar_edicion(d.get("editado_en_menu"), d.get("campos_editados"))
    return jsonify({"ok": True, "permanencia": permanencia.estado_permanencia()})


@app.route("/api/cabina/embarcar", methods=["POST"])
def api_cabina_embarcar():
    """De tripulación en la vista de pasajero: que suba la gente del tramo que sigue."""
    with lock:
        est = {k: v for k, v in state.items() if k != "route"}
    try:
        cabina.embarcar_siguiente(est)
    except (ValueError, PermissionError) as e:
        return jsonify({"ok": False, "motivo": str(e)}), 409
    return jsonify({"ok": True})


@app.route("/api/cabina/turnaround", methods=["GET"])
def api_cabina_turnaround():
    """Devuelve snapshot completo de turnaround: etapas, pasajeros, combustible, listas y fin_jornada."""
    with lock:
        est = dict(state)
    snap = cabina.obtener_turnaround(estado_sim=est, est_despacho=despacho.cargar())
    return jsonify({"ok": True, "turnaround": snap})


@app.route("/api/cabina/turnaround/avanzar", methods=["POST"])
def api_cabina_turnaround_avanzar():
    """Valida y ejecuta una transición de etapa de turnaround sin mutar estado si falla."""
    d = request.get_json(silent=True) or {}
    etapa = (d.get("etapa") or "").strip().lower()
    if not etapa:
        return jsonify({"ok": False, "motivo": "Indica la etapa objetivo del turnaround."}), 400
    with lock:
        est = dict(state)
    try:
        snap = cabina.avanzar_turnaround(
            etapa,
            combustible_objetivo_kg=d.get("combustible_objetivo_kg"),
            listas_verificacion=d.get("listas_verificacion"),
            estado_sim=est,
            est_despacho=despacho.cargar(),
            modo_rapido_debug=bool(d.get("modo_rapido_debug")),
        )
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, "turnaround": snap, "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/turnaround/despachar", methods=["POST"])
def api_cabina_turnaround_despachar():
    """Cierra la escala y despacha el siguiente tramo (409 si fin_jornada, 400 si faltan checks)."""
    with lock:
        est = dict(state)
    try:
        # Escala terminada antes de los ~45 s quieto que espera el archivado: primero se guarda
        # el vuelo, o el tramo avanzaba y ese vuelo nunca llegaba a la hoja de servicio.
        if est.get("on_ground") and (est.get("gs") or 0) <= FIN_GS_KT and cabina.tramo_sin_archivar(despacho.cargar()):
            _archivar_vuelo_terminado()
        res = cabina.despachar_turnaround(estado_sim=est, guardar=True)
    except PermissionError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 409
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify(res)


@app.route("/api/cabina/desembarcar", methods=["POST"])
def api_cabina_desembarcar():
    """Desembarque manual de respaldo en puerta con candado de seguridad física."""
    with lock:
        est = dict(state)
    res = cabina.forzar_desembarque(motivo="manual_respaldo", estado_sim=est)
    if not res.get("ok"):
        return jsonify({**res, "pasajeros": cabina.resumen_pasajeros()}), 400
    return jsonify({**res, "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/cabina/comando_voz", methods=["POST"])
def api_cabina_comando_voz():
    """Evalúa un comando por voz contra server/datos/comandos_voz.txt con candados y anti-rebote."""
    d = request.get_json(silent=True) or {}
    texto = (d.get("texto") or "").strip()
    if not texto:
        return jsonify({"ok": False, "motivo": "Escribe o dicta un comando primero."}), 400
    with lock:
        est = dict(state)
    res = cabina.evaluar_comando_voz(
        texto, estado_sim=est, est_despacho=despacho.cargar(), fase=cabina.cabina.get("fase"),
    )
    if res is None:
        return jsonify({"ok": False, "motivo": "No coincide con ningún comando de cabina.", "comando": None}), 404
    return jsonify({"ok": True, "comando": res, "pasajeros": cabina.resumen_pasajeros()})


@app.route("/api/anuncio_voz", methods=["POST"])
def api_anuncio_voz():
    """Micrófono del capitán (v1 local, v2 opcional IA con modo='ia' y fallback local)."""
    d = request.get_json(silent=True) or {}
    texto = (d.get("texto") or "").strip()
    modo = "ia" if str(d.get("modo") or "").strip().lower() == "ia" else "local"
    tb = str(d.get("tipo_brief") or "").strip().lower()
    tipo_brief = tb if tb in ("salida", "aproximacion") else None
    tono_raw = str(d.get("tono_humor") or "").strip().lower()
    tono_humor = tono_raw if tono_raw in pasajeros.TONOS_HUMOR else None
    if not texto:
        return jsonify({"ok": False, "motivo": "Escribe o dicta un anuncio primero."}), 400
    # Comandos de alta prioridad (desembarque/cancelación/consultas) pasan por candados antes del PA
    with lock:
        est_sim = dict(state)
    cmd_match = cabina._emparejar_comando_voz(texto, cabina.cargar_comandos_voz())
    if cmd_match and (d.get("como_comando") or cmd_match["id"] in (
        "DESEMBARCAR", "FINALIZAR_DESEMBARQUE", "CANCELAR_ULTIMO", "ESTADO_CABINA", "ESTADO_JORNADA"
    )):
        cmd_res = cabina.evaluar_comando_voz(
            texto, estado_sim=est_sim, est_despacho=despacho.cargar(), fase=cabina.cabina.get("fase"),
        )
        return jsonify({
            "ok": True, "es_comando_voz": True, "comando": cmd_res,
            "intencion": cmd_res["intencion"], "delta_humor": 0,
            "texto_normalizado": cmd_res["respuesta_tts"], "reacciones": [],
            "pasajeros": cabina.resumen_pasajeros(),
        })
    try:
        res = cabina.anuncio_voz(texto, modo=modo, tipo_brief=tipo_brief, tono_humor=tono_humor)
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return jsonify({"ok": True, **res, "pasajeros": cabina.resumen_pasajeros()})


def _copiloto_de_hoy(est=None):
    pid = perfiles.activo(_perfiles_cargados())["id"]
    return copiloto.de_hoy(pid, time.strftime("%Y-%m-%d"), read_history(), est or despacho.cargar())


class _Mando:
    """Lo que server/control.py necesita del simulador. Vive aquí porque sim_aq y sim_events se
    reasignan al reconectar (ver la cabecera de server/core.py)."""

    def __init__(self):
        self._lector = None

    def leer(self, nombre):
        try:
            with sim_lock:
                if not nombre.startswith("L:") and nombre != "CAMERA STATE":
                    return sim_aq.get(nombre)
                return self._interna(nombre).value
        except Exception:
            return None

    @staticmethod
    def _interna(nombre):
        """Variables internas del avión: la librería no las trae en su lista, el sim sí las acepta."""
        if nombre not in _lvars or _lvars[nombre].sm is not sim_aq.sm:     # se reconectó
            _lvars[nombre] = Request((nombre.encode(), b"number"), sim_aq.sm, _time=50, _settable=True)
        return _lvars[nombre]

    def escribir(self, nombre, valor):
        """Que no falle no quiere decir que el avión lo aceptó: hay que volver a leer."""
        try:
            with sim_lock:
                if nombre.startswith("L:"):
                    self._interna(nombre).value = float(valor)
                    return True
                return bool(sim_aq.set(nombre, valor))
        except Exception:
            return False

    def enviar(self, nombre, valor=0):
        try:
            with sim_lock:
                ev = sim_events.sm.map_to_sim_event(nombre.encode())
                # Los negativos (bajar a 1500) viajan como entero de 32 bits sin signo
                return ev is not None and bool(sim_events.sm.send_event(ev, ctypes.c_ulong(int(valor) & 0xFFFFFFFF)))
        except Exception:
            return False

    def _con_lector(self, que):
        try:
            if self._lector is None:
                self._lector = pmdg.Lector().__enter__()
            return que(self._lector)
        except Exception:
            return None

    def pmdg(self):
        return self._con_lector(lambda x: x.leer())

    def cdu(self):
        return self._con_lector(lambda x: x.leer_cdu())

    def cerrar(self):
        if self._lector is not None:
            self._lector.__exit__()
            self._lector = None


_lvars = {}
_control_lock = threading.Lock()     # una orden a la vez: dos a medias dejarían el panel mezclado
ESPERA_ORDEN_S = 6.0         # lo que espera su turno: el que sigue la ruta lo tiene medio segundo cada vez que lee el panel


def _suelo_cerca(lat, lon, nm=40.0):
    """Lo más alto que se conoce alrededor (elevación de aeropuertos): no hay datos de montañas."""
    altos = []
    for a in NAV["airports"]:
        if abs(a["lat"] - lat) < 1 and _haversine_nm(lat, lon, a["lat"], a["lon"]) <= nm:
            try:
                altos.append(float(a["elev_ft"]))
            except (KeyError, TypeError, ValueError):
                pass
    return max(altos, default=None)


def _orden_al_avion(texto, permitido=True):
    """Si el piloto le dio una orden al avión, la hace y devuelve la respuesta. None = era una pregunta."""
    with lock:
        h = {k: state.get(k) for k in ("alt", "agl", "ias", "vs", "on_ground")}
        h.update(avion=state.get("aircraft"), tipo=state.get("ac_icao"))
        lat, lon, hdg, magvar = state.get("lat"), state.get("lon"), state.get("heading"), state.get("magvar")
    if hdg is not None:
        h["rumbo_avion"] = (hdg - (magvar or 0)) % 360      # el panel va en magnético
    r = control.elegir(texto)            # ¿contestó «a 5.000» o «5.000 más»?
    dicho = None if r else control.responder_pendiente(texto)
    if dicho is False:
        return {"texto": control.NADA}
    if dicho == "tarde":
        return {"texto": control.TARDE}
    if dicho:
        ordenes, confirmado = dicho, True
    else:
        r = r or control.entender(texto, h)
        if not r:
            return None
        if r["que"] not in ("ordenes", "elegir"):
            return {"texto": r["texto"]}
        ordenes, confirmado = r.get("ordenes"), False
    if not permitido:
        return {"texto": "Tengo las manos quietas: prende «El copiloto maneja el avión» en Ajustes y te hago caso."}
    if sim_aq is None or sim_events is None or h["alt"] is None:
        return {"texto": "No tengo conexión con el simulador, así que no puedo mover nada."}
    if ordenes is None:                  # «baja 5.000 pies» se entiende de dos formas
        control.guardar_opciones(r)
        return {"texto": r["texto"], "botones": [b for b, _ in r["opciones"]]}
    if lat is not None:
        h["suelo_ft"] = _suelo_cerca(lat, lon)
    mando, tomado = _Mando(), False
    try:
        if "vs" in ordenes and "alt" not in ordenes and h["on_ground"] is False:
            h["panel"] = control.panel(h, mando)      # solo lo frena la altura que ya esté puesta
        no, duda = control.revisar(ordenes, h)
        if no:
            return {"texto": no}
        if duda and not confirmado:
            control.guardar_pendiente(ordenes)
            return {"texto": duda, "confirmar": True}
        tomado = _control_lock.acquire(timeout=ESPERA_ORDEN_S)
        if not tomado:
            control.guardar_pendiente(ordenes)        # que un «sí» no se pierda: se puede repetir
            return {"texto": "Todavía estoy con la orden anterior. ¿La hago ahora?", "confirmar": True}
        res = control.ejecutar(ordenes, h, mando)
        queda = _avisar_al_piloto(res["puesto"])
    finally:
        mando.cerrar()
        if tomado:
            _control_lock.release()
    guia = copiloto.guia_avion(h["tipo"], h["avion"])
    if res["fallo"] and guia:
        res["texto"] += " Hazlo tú así: " + guia["temas"][res["fallo"][0]]
    return {"texto": res["texto"] + (" " + queda if queda else ""), "hecho": res["ok"]}


def _avisar_al_piloto(puesto):
    """El que sigue la ruta tiene que saber lo que pediste hablando, o lo tomaría por suyo y lo cambiaría. Se llama
    con `_control_lock` tomado, para que no alcance a dar una vuelta en medio. Devuelve lo que hay que decir."""
    with _piloto_lock:
        s = _piloto["s"]
        if s is None or not puesto:
            return None
        dice = s.orden(puesto)
        _publicar_piloto(None, _datos_piloto())
        return dice


# ----------------------------------------------------------------------------
# Piloto automático que sigue la ruta (server/piloto.py). La página manda los puntos del mapa y
# los vuelve a mandar si cambian; volar, vuela desde aquí: sigue aunque se apague el iPad.
# ----------------------------------------------------------------------------
_piloto = {"s": None, "mando": None, "n": 0}
_piloto_lock = threading.Lock()


def _datos_piloto():
    with lock:
        return {k: state.get(k) for k in ("connected", "sin_posicion", "pausado", "lat", "lon", "alt", "alt_real", "agl", "gs", "vs", "ias",
                                          "qnh_mb", "baro_mb",
                                          "on_ground", "magvar", "wind_kt", "wind_dir", "sim_rate", "aircraft", "ac_icao", "heading", "bank")}


def _publicar_piloto(texto, h):
    s = _piloto["s"]
    if texto:
        _piloto["n"] += 1
    antes = state.get("piloto") or {}
    dato = dict(s.resumen(h), n=_piloto["n"], texto=texto or antes.get("texto"))
    with lock:
        state["piloto"] = dato
    if s.fin:
        _piloto["s"] = None
        _piloto["mando"].cerrar()
    return dato


def _paso_piloto(t=None):
    """Una vuelta. Va con el mismo candado de las órdenes del copiloto: no se mandan cosas a medias."""
    with _piloto_lock:
        s = _piloto["s"]
        if s is None or not _control_lock.acquire(blocking=False):
            return
        try:
            h = _datos_piloto()
            _publicar_piloto(s.paso(h, time.monotonic() if t is None else t), h)
        finally:
            _control_lock.release()


def _soltar_por_falla(veces):
    """Algo se rompe en cada vuelta: el avión seguía solo con lo último que se le puso, y la página decía «siguiendo la ruta»."""
    if veces < 5:
        return veces
    with _piloto_lock:
        s = _piloto["s"]
        if s is not None:
            s.fin, s.estado = True, "fin"
            with lock:
                h = {"lat": state.get("lat"), "lon": state.get("lon")}
            _publicar_piloto("Tuve una falla y solté la ruta. El avión se queda con el rumbo y la altura que llevaba: tómalo tú.", h)
    return 0


def _bucle_piloto():
    fallas = 0
    while True:
        # Con el tiempo acelerado se piensa más seguido: a 16x, un segundo son 16 de vuelo
        time.sleep(1 / max(1, min(4, state.get("sim_rate") or 1)))
        try:
            _paso_piloto()
            fallas = 0
        except Exception as e:
            print("Piloto automático:", e, flush=True)
            fallas = _soltar_por_falla(fallas + 1)


def _buscar_vueltas(s, puntos, icao):
    """Dónde podría dar vueltas si va muy alto. Lee el relieve de internet, así que va en su hilo; hasta que
    llegue (o si no llega) el piloto solo avisa, como antes."""
    def buscar():
        try:
            z = vueltas.zonas(puntos, icao)
        except Exception as e:
            print("Vueltas:", e)
            return
        with _piloto_lock:
            # Del primer punto no se sabe por dónde se llega (lo de atrás ya se voló): vale lo que se miró antes
            s.g.zonas = {**{k: x for k, x in s.g.zonas.items() if k == (puntos[0]["lat"], puntos[0]["lon"])}, **z}
    threading.Thread(target=buscar, daemon=True).start()


def _escalones(destino):
    """Las subidas por escalones del evento que se está volando (server/eventos.py), si va a ese destino."""
    t = plan_vuelo.tramo_actual(despacho.cargar()) or {}
    return [tuple(x) for x in t.get("escalones") or ()] if destino and t.get("destino") == destino else []


@app.route("/api/piloto", methods=["POST"])
def api_piloto():
    """`{prender: true, puntos, crucero}` lo activa (en tierra queda armado), sin `prender` le cambia
    la ruta y `{prender: false}` lo suelta. `{vueltas: false}`: que no dé vueltas para perder altura."""
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    if repeticion.reproductor.activo and d.get("prender") is not False:      # soltarlo se puede siempre
        return jsonify({"ok": False, "motivo": REP_AVISO}), 409

    def no(motivo, codigo=409):
        return jsonify({"ok": False, "motivo": motivo}), codigo
    with _piloto_lock:
        s, h = _piloto["s"], _datos_piloto()
        if d.get("prender") is False:
            if s is None:
                return jsonify({"ok": True, "piloto": None})
            return jsonify({"ok": True, "piloto": _publicar_piloto(s.soltar(), h)})
        if d.get("vueltas") is False:
            if s is None or h["lat"] is None:
                return no("El piloto automático no está siguiendo ninguna ruta.")
            dando = bool(s.g.vuelta and s.g.vuelta["fase"])
            s.g.sin_vueltas(nunca=True)
            return jsonify({"ok": True, "piloto": _publicar_piloto(
                "Vuelvo a %s y sigo la ruta, sin más vueltas." % s.g.vuelta["id"] if dando else "Listo, sin vueltas. Vamos altos: ayúdame con los frenos de aire.", h)})
        puntos, cru = piloto.limpiar(d.get("puntos")), d.get("crucero")
        cru = float(cru) if isinstance(cru, (int, float)) and not isinstance(cru, bool) and 1000 <= cru <= 60000 else None
        if not puntos:
            return no("Primero pon una ruta en el mapa.", 400)
        icao = str(d.get("destino") or "").upper()      # con la elevación de la pista baja también en la final
        pista = icao and next((a for a in NAV.get("airports") or [] if a.get("icao") == icao), None)
        try:
            puntos[-1]["elev"] = float(pista["elev_ft"])
        except (TypeError, ValueError, KeyError):
            pass
        mar = d.get("margen")                            # millas para frenar: con ellas el menú dice cuándo bajar
        mar = float(mar) if isinstance(mar, (int, float)) and not isinstance(mar, bool) and 0 <= mar <= 30 else None
        fi = d.get("final")                              # pies por milla de la final, si la carta es más empinada que 3 grados
        fi = float(fi) if isinstance(fi, (int, float)) and not isinstance(fi, bool) and 300 <= fi <= 400 else 300.0
        if d.get("prender") is None:
            if s is None:
                return no("El piloto automático no está siguiendo ninguna ruta.")
            if h["lat"] is not None:
                s.g.margen, s.g.final = mar, fi
                s.cambiar_ruta(puntos, cru, h)
                _buscar_vueltas(s, puntos, icao)
            return jsonify({"ok": True, "piloto": state.get("piloto")})
        if d.get("control") is False:
            return no("Prende «El copiloto maneja el avión» en Ajustes y vuelve a intentarlo.")
        if sim_aq is None or sim_events is None or not h["connected"] or h["sin_posicion"] or h["lat"] is None:
            return no("Primero abre el vuelo en MSFS.")
        if s is None:
            _piloto["mando"] = _Mando()
        _piloto["s"] = s = piloto.Seguidor(puntos, cru, h, _piloto["mando"], s.g.hechos if s else ())
        s.g.margen, s.g.final = mar, fi
        s.g.escalones = _escalones(icao)
        _buscar_vueltas(s, puntos, icao)
        with lock:
            state["piloto"] = None
        return jsonify({"ok": True, "piloto": _publicar_piloto(
            "Listo: en tierra no toco nada. Despega tú y a 1.000 pies del suelo tomo la ruta." if h["on_ground"] else None, h)})


@app.route("/api/copiloto", methods=["GET", "POST"])
def api_copiloto():
    """GET: quién es el copiloto hoy. POST: una pregunta; la página manda en `guia` lo que ya
    calcula (crucero, T/D, llegada). No pasa por la cabina: los pasajeros no se enteran."""
    if request.method == "GET":
        return jsonify({"ok": True, **_copiloto_de_hoy()})
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    texto = str(d.get("texto") or "").strip()[:400]
    if not texto:
        return jsonify({"ok": False, "motivo": "Pregúntame algo primero."}), 400
    if repeticion.reproductor.activo:    # ni órdenes al avión ni datos de un vuelo distinto al que se está viendo
        dice = "Estamos viendo una repetición. Sal de ella y te ayudo con el avión."
        return jsonify({"ok": True, "raw": None, "fuente": "control", "intencion": "repeticion", "texto": dice, "voz": dice})
    if vista.pide_mirar(texto):          # solo aquí se toma la foto del juego: cuando él lo pide
        return _copiloto_mira(texto, d.get("charla"))
    pista = copiloto.pista_asignada(texto)
    if pista:                            # la ruta la tiene la página: ella cambia la pista y cuenta cómo quedó
        dice = "Cambio a la pista %s." % pista
        return jsonify({"ok": True, "raw": None, "fuente": "control", "intencion": "orden", "texto": dice, "voz": dice,
                        "accion": "pista", "pista": pista})
    sigue = piloto.es_orden(texto)
    if sigue is not None:                # los puntos los tiene la página: ella lo activa o lo suelta
        dice = "Voy." if sigue else "Suelto la ruta."
        return jsonify({"ok": True, "raw": None, "fuente": "control", "intencion": "orden", "texto": dice,
                        "voz": dice, "accion": "piloto_on" if sigue else "piloto_off"})
    orden = _orden_al_avion(texto, d.get("control") is not False)
    if orden:
        return jsonify({"ok": True, "raw": None, "fuente": "control", "intencion": "orden",
                        "voz": copiloto.para_voz(orden["texto"]), **orden})
    guia = d.get("guia") if isinstance(d.get("guia"), dict) else {}
    with lock:
        fp = dict(state.get("fplan") or {})
        tipo, titulo = state.get("ac_icao"), state.get("aircraft")
    techo = guia.get("techo_ft")
    with perfiles.lock_perfiles:
        piloto_id = perfiles.activo(_perfiles_cargados())["id"]
    clase = lecciones.responder(texto, tipo, titulo, {
        "origen": fp.get("from_icao"), "destino": fp.get("to_icao"), "perfil": piloto_id,
        "crucero_ft": techo if isinstance(techo, (int, float)) and techo > 0 else None})
    if clase:
        return jsonify({"ok": True, "raw": None, "fuente": "guia", "intencion": "leccion", **clase,
                        "voz": copiloto.para_voz(clase.get("voz") or clase["texto"])})
    h = {k: guia.get(k) for k in ("techo_ft", "fuente_techo", "recortado", "tod_nm", "tod_min", "tod_dest_nm",
                                  "eta_min", "nm_restantes", "rumbo_mag", "vel_sug_kt", "llega", "llega_de", "tarde_min", "vs_rec", "vs_por")}
    with lock:
        h.update({k: state.get(k) for k in ("alt", "ias", "gs", "vs", "on_ground", "fuel_gal", "endurance_min")})
        h["avion"], lat, lon = state.get("aircraft"), state.get("lat"), state.get("lon")
        tipo = state.get("ac_icao")
    h["guia"] = copiloto.guia_avion(tipo, h["avion"])
    h["fase"] = cabina.cabina.get("fase")
    por_icao = str(guia.get("destino") or "").strip().upper()
    ap = next((a for a in NAV["airports"] if a["icao"] == por_icao), None) if por_icao else None
    h["destino_icao"] = por_icao or None
    h["destino_nombre"] = ((pasaporte.ciudad(ap) if ap else por_icao) or None)
    # Lo que trae el juego de cada aeropuerto; sin la base de Little Navmap sigue lo de siempre
    campo = _copiloto_tierra(texto, por_icao)
    if campo:
        campo, espera = campo if isinstance(campo, tuple) else (campo, None)
        return jsonify({**({"accion": "espera", "espera": espera["id"]} if espera else {}), "ok": True, "texto": campo, "voz": copiloto.para_voz(campo), "raw": None, "fuente": "datos", "intencion": "tierra"})
    # Lo escrito a mano va primero: "¿cuándo bajo el tren?" no pregunta por el descenso
    sabe = copiloto.saber(texto)
    if sabe:
        return jsonify({"ok": True, "texto": sabe[1], "voz": copiloto.para_voz(sabe[1]), "raw": None,
                        "fuente": "guia", "intencion": sabe[0]})
    # "¿Cómo activo...?" antes que los datos: "¿cómo cambio la altura?" pide el botón, no la altura
    tema = copiloto.tema_cabina(texto)
    if tema:
        return jsonify({"ok": True, **copiloto.responder_cabina(tema, h["guia"], h["avion"]),
                        "fuente": "guia", "intencion": tema})
    que = copiloto.entender(texto)
    if not que and h["guia"] and copiloto.tema_suelto(texto):
        tema = copiloto.tema_suelto(texto)
        return jsonify({"ok": True, **copiloto.responder_cabina(tema, h["guia"], h["avion"]),
                        "fuente": "guia", "intencion": tema})
    ia = None
    if not que:
        _copiloto_datos(h, None, texto, lat, lon, ap)
        ia = copiloto.preguntar_ia(texto, h, d.get("charla") if isinstance(d.get("charla"), list) else [])
        que = copiloto.dato_pedido(ia)       # la entendió, pero el dato lo damos nosotros
    if que:
        _copiloto_datos(h, que, texto, lat, lon, ap)
        res, fuente = copiloto.responder(que, h), "datos"
    else:
        dicho = ia or copiloto.NO_SE
        res, fuente = {"texto": dicho, "voz": copiloto.para_voz(dicho), "raw": None}, "ia" if ia else "datos"
        if dicho == copiloto.NO_SE_CABINA and pasajeros._obtener_api_key("GEMINI_API_KEY"):
            res["botones"] = [vista.MIRA]     # no se la sabe, pero mirando puede ayudar
    return jsonify({"ok": True, **res, "fuente": fuente, "intencion": que})


def _copiloto_mira(texto, charla):
    with lock:
        tipo, titulo = state.get("ac_icao"), state.get("aircraft")
    try:
        dicho = vista.mirar(texto, titulo or "", copiloto.guia_avion(tipo, titulo or ""), lecciones.paso_actual(),
                            charla if isinstance(charla, list) else [])
        fuente = "vista"
    except vista.NoVeo as e:
        dicho, fuente = str(e), "datos"
    return jsonify({"ok": True, "texto": dicho, "voz": copiloto.para_voz(dicho), "raw": None, "fuente": fuente,
                    "intencion": "mirar", "botones": lecciones.BOTONES if lecciones.actual["clave"] else None})


def _copiloto_datos(h, que, texto, lat, lon, ap):
    """Completa los hechos `h` con lo que hace falta buscar para esa pregunta. `que` None: lo que la IA
    puede necesitar. `ap`: el aeropuerto de destino."""
    por_icao = h["destino_icao"]
    if que in (None, "quien"):
        h["copiloto"] = _copiloto_de_hoy()["nombre"]
    if que in (None, "donde") and lat is not None:
        a = nearest_airport(lat, lon, max_nm=150.0)
        if a:
            h["cerca"] = {"icao": a["icao"], "nombre": pasaporte.ciudad(a), "nm": _haversine_nm(lat, lon, a["lat"], a["lon"]),
                          "hacia": copiloto.punto_cardinal(lat, lon, a["lat"], a["lon"])}
    if que in (None, "avion"):        # la IA también puede necesitarla
        h["ficha"] = _ficha_avion()
    if que and (que.startswith("metar") or que == "pista"):
        # Fuera de los candados: sale a internet y puede tardar
        nombrado = copiloto.buscar_aeropuerto(texto, NAV["airports"])
        if nombrado:
            h["metar"], h["metar_nombre"] = metar.por_icao(nombrado["icao"]), pasaporte.ciudad(nombrado)
        elif que in ("metar_destino", "pista") and por_icao:
            h["metar"], h["metar_nombre"] = metar.por_icao(por_icao), h["destino_nombre"]
        elif que != "pista":
            h["metar"] = metar.cercano(lat, lon)
        if que == "pista":
            h["pista"] = copiloto.pista_por_viento(nombrado or ap, h.get("metar"))


@app.route("/api/stt", methods=["POST"])
def api_stt():
    """Transcribe audio del micrófono (iPadOS sin SpeechRecognition) sin tocar lock_cabina."""
    f = request.files.get("audio")
    if f is not None:
        audio = f.read()
        nombre = f.filename or "anuncio.webm"
        mime = f.mimetype or "audio/webm"
        lang = request.form.get("lang", "es")
    else:
        audio = request.get_data() or b""
        nombre = "anuncio.webm"
        mime = request.mimetype or "audio/webm"
        lang = request.args.get("lang", "es")
    if not audio:
        return jsonify({"ok": False, "motivo": "No se recibió audio."}), 400
    return _transcribir(audio, lang, nombre, mime)


@app.route("/api/voz", methods=["POST"])
def api_voz():
    """La frase dicha con las voces de Windows (server/voz.py), en WAV. 404 si este PC no puede:
    la página usa entonces la voz del navegador."""
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    try:
        wav = voz.decir(d.get("texto"), d.get("lang") or "es-MX", d.get("genero"),
                        d.get("ritmo") or 1.0, d.get("tono") or 1.0)
    except voz.SinVoz as e:
        print("[Voz] %s" % e, flush=True)
        return jsonify({"ok": False, "motivo": str(e)}), 404
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    return wav, 200, {"Content-Type": "audio/wav", "Cache-Control": "no-store"}


def _pide_este_pc():
    """¿Lo pide una página nuestra abierta en este mismo PC? El micrófono no se le abre a nadie más:
    ni a otro aparato de la red ni a otra web abierta en este navegador (esas no pueden mandar JSON)."""
    return (request.remote_addr in ("127.0.0.1", "::1") and request.is_json
            and request.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin")


@app.route("/api/oir", methods=["POST"])
def api_oir():
    """Graba del micrófono del PC hasta que haya silencio y lo pasa a texto. Para el navegador de
    VS Code, que no presta el micrófono. Contesta cuando termina de oír."""
    if not _pide_este_pc():
        return jsonify({"ok": False, "motivo": "Solo desde el mismo PC."}), 403
    try:
        audio = voz.oir()
    except RuntimeError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 409
    except (OSError, AttributeError, EOFError, wave.Error) as e:
        print("[Voz] micrófono: %s" % e, flush=True)
        return jsonify({"ok": False, "motivo": "No pude abrir el micrófono del PC. Mira en Windows: "
                                               "Privacidad, Micrófono, aplicaciones de escritorio."}), 503
    if not audio:
        return jsonify({"ok": False, "motivo": "No te oí. Revisa qué micrófono tiene puesto Windows."}), 422
    return _transcribir(audio, (request.get_json(silent=True) or {}).get("lang", "es"), "voz.wav", "audio/wav")


@app.route("/api/oir/parar", methods=["POST"])
def api_oir_parar():
    if not _pide_este_pc():
        return jsonify({"ok": False}), 403
    voz.parar(descartar=bool((request.get_json(silent=True) or {}).get("descartar")))
    return jsonify({"ok": True})


def _transcribir(audio, lang, nombre, mime):
    try:
        res = pasajeros.transcribir_audio(audio, lang=lang, nombre=nombre, mime=mime)
    except NotImplementedError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 501
    except ValueError as e:
        return jsonify({"ok": False, "motivo": str(e)}), 400
    except Exception as e:   # noqa: BLE001 — fallo externo: la página cae a texto manual
        print("[Voz] transcribir: %s" % type(e).__name__, flush=True)
        return jsonify({"ok": False, "motivo": "No se pudo transcribir el audio; usa el texto manual."}), 502
    if not res["texto"]:
        return jsonify({"ok": False, "motivo": "No se entendió el audio; intenta de nuevo o escribe."}), 422
    # Normaliza topónimos ruidosos (Colombia/Pacífico/Andes) sin adquirir lock_cabina
    ctx_stt = dict(cabina.cabina.get("contexto") or {})
    with lock:
        fp = state.get("fplan") or {}
        if not ctx_stt.get("origen_icao") and fp.get("from_icao"):
            ctx_stt["origen_icao"] = fp.get("from_icao")
        if not ctx_stt.get("destino_icao") and fp.get("to_icao"):
            ctx_stt["destino_icao"] = fp.get("to_icao")
        if state.get("lat") is not None and state.get("lon") is not None:
            ctx_stt["lat"] = state.get("lat")
            ctx_stt["lon"] = state.get("lon")
    texto_norm, corrs = pasajeros.normalizar_toponimos_stt(res["texto"], ctx=ctx_stt)
    res["texto"] = texto_norm
    if corrs:
        res["correcciones_toponimos"] = corrs
    return jsonify({"ok": True, **res})


@app.route("/api/live_airways_status")
def api_live_airways_status():
    """Diagnóstico de las aerovías en vivo: si encontró un SimConnect.dll moderno, si
    logró conectarse, cuántos waypoints/aristas ya sumó al grafo, y el último error si
    lo hubo. Sirve para que, al probar esto en la máquina real con MSFS corriendo, se
    pueda ver acá qué está pasando sin tener que leer la consola del servidor."""
    if not LIVE_AIRWAYS_AVAILABLE:
        return jsonify({"disponible": False, "motivo": "módulo live_airways no cargó"})
    out = dict(live_airways.STATUS)
    out["disponible"] = True
    return jsonify(out)


def _pos_actual():
    with lock:
        return state.get("lat"), state.get("lon")


# ---------------------------------------------------------------------------
# Cerrar la app cuando se cierra MSFS
# ---------------------------------------------------------------------------
MSFS_EXES = ('"flightsimulator.exe"', '"flightsimulator2024.exe"')


def _msfs_abierto():
    """True/False según haya un proceso de MSFS; None si no se pudo mirar (en ese caso
    no se decide nada: mejor no cerrar que cerrar por un tasklist que falló)."""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                             timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception:
        return None
    out = out.lower()
    return any(n in out for n in MSFS_EXES)


def _cerrar_con_msfs():
    """Hilo: si MSFS estuvo abierto y se cerró, guarda el vuelo y termina el proceso.
    Solo si llegó a verlo abierto: abrir la app sin el sim (para mirar el historial) no
    la cierra. Pide 3 ausencias seguidas (~15 s) para no cortar por un tasklist raro.
    Sale con código 0 a propósito: iniciar.bat solo deja la ventana en pausa si es != 0."""
    visto = False
    ausencias = 0
    while True:
        time.sleep(5)
        abierto = _msfs_abierto()
        if abierto is None:
            continue
        if abierto:
            visto, ausencias = True, 0
        elif visto:
            ausencias += 1
            if ausencias >= 3:
                # flush: os._exit no vacía el buffer de salida y el aviso se perdía
                print("MSFS se cerró: guardando el vuelo y cerrando MSFS Live.", flush=True)
                try:
                    _guardar_al_cerrar()
                except Exception as e:   # noqa: BLE001 — cerrar es lo importante
                    print("No se pudo guardar el vuelo:", e, flush=True)
                try:
                    with lock:
                        est_sim = dict(state)
                    permanencia.guardar_al_cerrar(est_sim)
                except Exception as e:   # noqa: BLE001 — cerrar es lo importante
                    print("No se pudo guardar la jornada:", e, flush=True)
                os._exit(0)


@app.route("/api/noche/<capa>/<int:z>/<int:x>/<int:y>.png")
def api_noche(capa, z, x, y):
    """Mosaicos de la noche real del mapa (sombra y luces de ciudades), ver server/noche.py.
    ?t= hora Zulu del sim en segundos, ?d= día del año. Sin Pillow/numpy devuelve 404 y el
    mapa queda siempre de día."""
    if not NOCHE_AVAILABLE:
        return ("", 404)
    try:
        t = float(request.args.get("t", 0))
        d = int(request.args.get("d", 1))
    except ValueError:
        return ("", 400)
    png = noche.mosaico(capa, z, x, y, t, d)
    if png is None:
        return ("", 404)
    resp = app.response_class(png, mimetype="image/png")
    # La URL ya trae la hora: el mismo mosaico con la misma hora no cambia nunca
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


def _ip_local():
    """IP local de la PC en la LAN (para mostrar la URL del iPad); fallback 192.168.1.14."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "192.168.1.14"


def resolver_ssl(argv=None, env=None, cert_dir=None):
    """Contexto SSL para el arranque principal: HTTPS activo por defecto usando rutas absolutas
    desde Path(__file__) (priorizando data/prueba/cert.pem + key.pem de mkcert, luego
    data/certs/ y data/, con fallback a adhoc). Pasar --no-https, --http o MSFS_HTTPS=0 para HTTP."""
    from pathlib import Path
    args = list(argv or ())
    e = env if env is not None else os.environ
    desactivar = (
        ("--no-https" in args)
        or ("--http" in args)
        or (str(e.get("MSFS_HTTPS") or "").strip().lower() in ("0", "false", "no"))
    )
    if desactivar:
        return None
    raiz = Path(__file__).resolve().parent

    def _abs(p):
        if not p:
            return None
        ruta = Path(p)
        return ruta if ruta.is_absolute() else (raiz / ruta)

    cert = (e.get("MSFS_SSL_CERT") or "").strip()
    key = (e.get("MSFS_SSL_KEY") or "").strip()
    if "--cert" in args and args.index("--cert") + 1 < len(args):
        cert = args[args.index("--cert") + 1]
    if "--key" in args and args.index("--key") + 1 < len(args):
        key = args[args.index("--key") + 1]
    cp, kp = _abs(cert), _abs(key)
    if cp and kp and cp.is_file() and kp.is_file():
        return (str(cp), str(kp))
    carpetas = (
        [Path(cert_dir)] if cert_dir is not None
        else [raiz / "data" / "prueba", raiz / "data" / "certs", raiz / "data"]
    )
    for carpeta in carpetas:
        c_def, k_def = carpeta / "cert.pem", carpeta / "key.pem"
        if c_def.is_file() and k_def.is_file():
            return (str(c_def), str(k_def))
    return "adhoc"


if __name__ == "__main__":
    if os.environ.get("MSFS_LIVE_QUIET"):
        # Arrancado en segundo plano por iniciar-con-msfs.pyw: el log va a un archivo y no
        # tiene que anotar cada pedido HTTP, solo advertencias y errores. python-simconnect
        # loguea "SIM def(...)" como error en cada reintento mientras MSFS no responde: ruido.
        import logging
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        logging.getLogger("SimConnect").setLevel(logging.CRITICAL)
    # iniciar.bat y MSFS pueden abrir la app dos veces: la segunda se cierra sin haber tocado nada
    if not archivos.tomar(DATA_DIR):
        print("La app ya está abierta en este PC (en otra ventana, o la abrió MSFS al arrancar): sirve esa. "
              "Esta copia se cierra.", flush=True)
        sys.exit(1)
    _cuadrar_piloto()
    if not DEBUG_MODE:
        load_current_flight()
        en_vuelo.ARCHIVO = os.path.join(DATA_DIR, "cabina-en-vuelo.bin")
        relieve.ARCHIVO = os.path.join(DATA_DIR, "relieve.json")
        _retomar_repeticion()
    threading.Thread(target=(_debug_telemetry_loop if DEBUG_MODE else telemetry_loop), daemon=True).start()
    threading.Thread(target=load_navdata, daemon=True).start()
    # Anuncios de cabina: solo lee `state` una vez por segundo, no toca SimConnect
    threading.Thread(target=cabina.bucle, args=(state, lock), kwargs={"creible": lambda e: cielo.creible(e, _metar_ahora())}, daemon=True).start()
    if DEBUG_MODE:
        print("Modo DEBUG: avion estatico en " + DEBUG_AIRPORT_ICAO + ", sin tocar SimConnect.")
    elif LIVE_AIRWAYS_AVAILABLE:
        threading.Thread(target=live_airways.run, args=(AWY, _pos_actual, DATA_DIR), daemon=True).start()
    if not DEBUG_MODE:
        threading.Thread(target=_cerrar_con_msfs, daemon=True).start()
        threading.Thread(target=_vigilar_carga, daemon=True).start()
        threading.Thread(target=_bucle_piloto, daemon=True).start()
        threading.Thread(target=_flota_al_dia, daemon=True).start()

    # host="0.0.0.0" => accesible desde el celular/iPad en la misma red (no solo localhost)
    # threaded=True: sin esto, Werkzeug atiende un request HTTP a la vez, en serie — con
    # /api/state pidiendo ahora 10 veces por segundo, cualquier otro pedido que tarde un
    # poco (ej. /api/navdata, una consulta geoespacial) bloqueaba toda la cola detrás,
    # telemetría incluida. Eso es lo que se veía como "el avión se actualiza 1 vez por
    # segundo" mientras la escena 3D (puramente del lado del navegador) rendía normal. Es
    # seguro: todo el estado compartido (state, acceso a SimConnect) ya pasa por
    # threading.Lock/RLock (ver lock/sim_lock en server/core.py), pensado desde el
    # principio para convivir con el hilo de telemetry_loop.
    ssl_ctx = resolver_ssl(sys.argv[1:], os.environ)
    proto = "https" if ssl_ctx else "http"
    ip = _ip_local()
    print("MSFS Live Tracker en %s://%s:5001 y %s://localhost:5001" % (proto, ip, proto), flush=True)
    if isinstance(ssl_ctx, tuple):
        print("HTTPS activo con certificado local: %s" % ssl_ctx[0], flush=True)
    elif ssl_ctx == "adhoc":
        print("HTTPS adhoc (respaldo sin cert.pem/key.pem): en Safari (iPad) acepta el certificado autofirmado.", flush=True)
    entrega.servir(app, "0.0.0.0", 5001, ssl_ctx)
