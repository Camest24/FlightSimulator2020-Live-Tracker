"""Probar el modo aerolínea SIN abrir MSFS: un avión de mentira que se maneja con botones.

    python tools/prueba_cabina.py          (o iniciar-prueba.bat, que trae un menú)

Abre la app normal en el puerto 5001, pero en vez de MSFS le pone un SimConnect falso
(el de tests/simfalso.py) alimentado por un "avión de prueba". Todo lo demás es el código
real: telemetry_loop, el toque de pista, el archivado del vuelo, el despacho, los
anuncios, el crucero vivo y los pasajeros.

Sobre el mapa hay una barrita: Iniciar vuelo, Ir a la pista, Ir en vuelo, Ir a aterrizar y la
velocidad del tiempo. Sin viaje pedido vuela SKRG -> SKCL.

En el botón del modo aerolínea (esquina de arriba a la derecha) aparece la pestaña
"🧪 Prueba" con botones: volar el tramo del despacho completo solo (eligiendo cómo aterrizar), ir paso a paso (rodar, despegar,
descender, aterrizar...), cambiar el sim rate y meter eventos (turbulencia, curva
fuerte, rodaje rápido, 300 kt bajo 10.000 ft, pausa).

Los vuelos, el despacho y el modo de los pasajeros van a data/prueba/ (no se mezclan con
el historial de verdad). La flota (data/flota.txt) se copia ahí si existe.
"""
import math
import os
import random
import re
import shutil
import socket
import sys
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "tests"))
os.chdir(RAIZ)

import app as appmod  # noqa: E402
import simfalso  # noqa: E402
from flask import jsonify, request, Response  # noqa: E402
from server import archivos, cabina, core, despacho, entrega, especiales, flight_store, flota, fotos, imprevistos, metar, navdata, pasajeros, perfiles, permanencia, simbrief  # noqa: E402

PRUEBA_DIR = os.path.join(RAIZ, "data", "prueba")
TICK = 0.1                     # s reales entre pasos del avión


# ----------------------------------------------------------------------------
# Datos aparte: nada de esto toca el historial de verdad
# ----------------------------------------------------------------------------

def aislar_datos():
    os.makedirs(PRUEBA_DIR, exist_ok=True)
    actual = os.path.join(PRUEBA_DIR, "current_flight.json")
    historial = os.path.join(PRUEBA_DIR, "flights_history.json")
    for mod in (core, flight_store, appmod):
        if hasattr(mod, "CURRENT_FILE"):
            setattr(mod, "CURRENT_FILE", actual)
        if hasattr(mod, "HISTORY_FILE"):
            setattr(mod, "HISTORY_FILE", historial)
    flight_store.TRAZAS_DIR = os.path.join(PRUEBA_DIR, "vuelos")
    despacho.ESTADO_FILE = os.path.join(PRUEBA_DIR, "despacho.json")
    flota_real = despacho.FLOTA_FILE
    despacho.FLOTA_FILE = os.path.join(PRUEBA_DIR, "flota.txt")
    # Otra vez cuando la de verdad cambia: un avión recién instalado no salía en el botón de cambiar de avión
    if os.path.exists(flota_real) and (not os.path.exists(despacho.FLOTA_FILE)
                                       or os.path.getmtime(flota_real) > os.path.getmtime(despacho.FLOTA_FILE)):
        shutil.copy(flota_real, despacho.FLOTA_FILE)
    cabina.CONFIG_FILE = os.path.join(PRUEBA_DIR, "cabina.json")
    simbrief.CONFIG_FILE = os.path.join(PRUEBA_DIR, "simbrief.json")
    fotos.CARPETA = os.path.join(PRUEBA_DIR, "fotos")
    appmod.repeticion.CARPETA = os.path.join(PRUEBA_DIR, "repeticiones")      # estos vuelos no son de verdad
    appmod.repeticion.grabador = appmod.repeticion.Grabador()
    # Los guardados de jornada también: sin esto la prueba escribía en data/saves/ de verdad
    permanencia.SAVES_DIR = os.path.join(PRUEBA_DIR, "saves")
    # Perfiles: copia de los de verdad (Camilo, Esteban...); las fotos se leen de data/avatares
    perfiles_real = perfiles.PERFILES_FILE
    perfiles.PERFILES_FILE = os.path.join(PRUEBA_DIR, "perfiles.json")
    if os.path.exists(perfiles_real) and not os.path.exists(perfiles.PERFILES_FILE):
        shutil.copy(perfiles_real, perfiles.PERFILES_FILE)


# ----------------------------------------------------------------------------
# Geometría
# ----------------------------------------------------------------------------

def dist_nm(a_lat, a_lon, b_lat, b_lon):
    return appmod._haversine_nm(a_lat, a_lon, b_lat, b_lon)


def rumbo(a_lat, a_lon, b_lat, b_lon):
    la1, la2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lon - a_lon)
    x = math.sin(dl) * math.cos(la2)
    y = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def avanzar(lat, lon, hdg, nm):
    r = math.radians(hdg)
    lat2 = lat + (nm / 60.0) * math.cos(r)
    lon2 = lon + (nm / 60.0) * math.sin(r) / max(0.2, math.cos(math.radians(lat)))
    return lat2, lon2


def buscar_aeropuerto(icao):
    a = despacho.aeropuerto(icao, despacho.indice_nav(navdata.NAV.get("airports")))
    if not a:
        return None
    elev = a.get("elev_ft")
    if elev in (None, "") and navdata.NAV.get("ready"):
        x = despacho.indice_nav(navdata.NAV["airports"]).get(icao.upper())
        elev = x and x.get("elev_ft")
    try:
        elev = float(elev)
    except (TypeError, ValueError):
        elev = 0.0
    pistas = []
    if navdata.NAV.get("ready"):
        x = despacho.indice_nav(navdata.NAV["airports"]).get(icao.upper()) or {}
        pistas = [r for r in (x.get("runways") or []) if r.get("center") and r.get("len_m")]
    return {"icao": icao.upper(), "lat": a["lat"], "lon": a["lon"], "elev": elev,
            "pista": max(pistas, key=lambda r: r["len_m"]) if pistas else None}


def cabecera(ap, rumbo_deseado):
    """Sentido de la pista más larga más parecido a `rumbo_deseado`: (lat, lon, rumbo,
    largo_nm) de la cabecera desde donde se despega o donde se toca. None sin pistas."""
    r = ap and ap.get("pista")
    if not r:
        return None
    hdg = r["hdg"]
    if abs((rumbo_deseado - hdg + 540) % 360 - 180) > 90:
        hdg = (hdg + 180) % 360
    largo = r["len_m"] / 1852.0
    lat, lon = avanzar(r["center"][0], r["center"][1], (hdg + 180) % 360, largo / 2)
    return lat, lon, hdg, largo


# ----------------------------------------------------------------------------
# El avión de prueba
# ----------------------------------------------------------------------------

TOQUES = {"suave": -130, "firme": -320, "duro": -520, "muy_duro": -720, "rebote": -460,
          "motor_y_al_aire": -150}
T_PUERTA_YA = 15.0             # con "Iniciar vuelo": el usuario se cansó de verlo quieto
T_PUERTA_AUTO = 120.0          # s de sim en la puerta antes de rodar (da para la bienvenida)
NOMBRES = {"puerta": "En la puerta", "puerta_auto": "En la puerta, embarcando", "rodar": "Rodando a la pista", "en_pista": "En la pista, listo", "despegar": "Carrera de despegue",
           "subir": "Subiendo", "crucero": "Crucero", "descender": "Descendiendo",
           "aproximar": "Aproximación final", "flare": "Tocando pista", "al_aire": "Motor y al aire",
           "rebote": "Rebotando", "frenar": "Frenando", "rodar_llegada": "Rodando a la puerta"}


# El clima del avión de prueba: cuánto tapa, base y espesor en pies sobre el suelo, lluvia y visibilidad. `None` es «sin dato»,
# como un avión en un clima escogido a mano: la vista deja sus nubes de siempre
CLIMAS = {"auto": None, "despejado": ("CAVOK", 0, 0, 0, 60000), "nubes": ("SCT045", 4500, 2500, 0, 40000),
          "cubierto": ("OVC030", 3000, 5000, 0, 20000), "lluvia": ("OVC020", 2000, 9000, 4, 6000),
          "tormenta": ("TSRA FEW025CB SCT040 BKN250", 2500, 9000, 4, 9000), "de todo": ("FEW035 SCT120 SCT250", 3500, 2500, 0, 60000)}


class AvionPrueba:
    def __init__(self, sim):
        self.sim = sim
        self.lock = threading.Lock()
        self.rate = 1.0
        self.local = 9 * 3600.0       # 9:00 hora del sim
        self.abs = 63_000_000_000.0
        self.pausado = False
        self.auto = False
        self.t_puerta = T_PUERTA_AUTO
        self.toque = "suave"
        self.ya_al_aire = False
        self.turb_hasta = self.curva_hasta = 0.0
        # Botón «Sorpresa»: lista espera a que mires por la ventana, y ahí empieza (sin eso pasaba detrás del mapa)
        self.sorpresa, self.sorpresa_hasta, self.vista_desde, self.vista_ult = None, 0.0, 0.0, 0.0
        self.rodaje_rapido = self.v300 = False
        self.cinturones = None        # None = el avión no expone la señal (se usan los 10.000 ft)
        self.titulo, self.icao_tipo, self.mtow = "Airbus A320 Neo", "A20N", 174000.0
        self.cat_kt, self.crucero_ft = 450.0, 30000.0
        self.salto = False            # apareció en el aire, sin despegar
        self.reembarca = None         # avión recién cambiado: la gente vuelve a embarcar
        self.mano = None              # avión elegido en la barrita; manda sobre el del viaje
        self.origen = self.destino = self.rumbo_dep = None
        self.fuel = 6000.0
        self.clima, self.bank_ant, self.t_ant, self.palanca = "auto", 0.0, 0.0, 0.0
        self.camino = []              # puntos (lat, lon) del rodaje en tierra
        self.pista_dep = self.pista_arr = None   # cabeceras (lat, lon, rumbo, largo_nm)
        # Piloto automático de mentira, para las órdenes del copiloto (server/control.py)
        self.ap = {"on": False, "alt": 10000.0, "hdg": 0.0, "vel": 250.0, "vs": 0.0, "flc": False, "vs_on": False, "hdg_on": False}
        self.obedece = True           # apagado: como un avión que bloquea el control
        self.luces_mano, self.luces_modo = {}, None      # las que tocaste a mano, y en qué momento del vuelo
        self.sim.al_evento = self.orden
        self.hablando_hasta = 0.0     # la página avisa que suena un anuncio: va a 1x
        self.sync_anuncios = True
        self.colocar(buscar_aeropuerto("SKRG") or {"icao": "SKRG", "lat": 6.1645, "lon": -75.4231, "elev": 7025.0})

    # -- datos del tramo del despacho --
    def leer_despacho(self):
        est = despacho.cargar()
        if not despacho.viaje_activo(est):
            return None
        v = est["viaje"]
        if self.mano:
            self.vestir(*self.mano)
            return v["tramos"][est.get("tramo", 0)]
        t = v["tramos"][est.get("tramo", 0)]
        tipo = flota.TIPOS.get(v.get("tipo") or "", {})
        self.titulo = v.get("librea") or (v.get("aerolinea_nombre", "") + " " + v.get("tipo_nombre", ""))
        self.icao_tipo = v.get("tipo") or "A20N"
        self.cat_kt = float(tipo.get("crucero_kt", 450))
        cat = tipo.get("categoria")
        self.mtow = {"widebody": 500000, "narrowbody": 170000, "regional": 80000,
                     "turbohelice": 50000, "privado": 30000}.get(cat, 170000)
        techo = {"turbohelice": 22000, "privado": 41000, "regional": 35000}.get(cat, 37000)
        self.crucero_ft = min(techo, max(9000.0, round((3000 + t["dist_nm"] * 90) / 1000.0) * 1000))
        return t

    def vestir(self, tipo, librea):
        """Ponerle otro modelo y otra librea al avión de prueba, con su peso, velocidad y techo."""
        t = flota.TIPOS.get(tipo, {})
        cat = t.get("categoria")
        self.titulo, self.icao_tipo, self.cat_kt = librea, tipo, float(t.get("crucero_kt", 450))
        self.mtow = {"widebody": 500000, "narrowbody": 170000, "regional": 80000, "turbohelice": 50000, "privado": 30000}.get(cat, 170000)
        self.crucero_ft = min({"turbohelice": 22000.0, "privado": 41000.0, "regional": 35000.0}.get(cat, 37000.0), max(self.crucero_ft, 18000.0))

    def cambiar_avion(self, valor):
        """`valor`: "TIPO|librea" de tu flota, o "" para volver al avión del viaje."""
        tipo, _, librea = (valor or "").partition("|")
        if not tipo:
            self.mano = None
            if not self.leer_despacho():
                self.vestir("A20N", "Airbus A320 Neo")
        elif any(e["tipo"] == tipo and e["librea"] == librea for e in flota.leer(despacho.FLOTA_FILE)[0]):
            self.mano = (tipo, librea)
            self.vestir(tipo, librea)
        else:
            return "Ese avión no está en tu flota."
        cabina.aerolinea_de_la_librea = bool(self.mano)       # la Copa que elegiste es Copa, aunque el viaje sea de Avianca
        self.reembarca = {"desde": None, "toco": cabina._pasajeros.toco}
        return None

    def reembarcar(self, ahora):
        """En el aire la cabina ya no cambia a nadie de asiento: se le dice que vuelva a embarcar con el avión
        nuevo (en un vuelo de verdad esto no pasa nunca). Decírselo una sola vez era una carrera: si la cabina
        alcanzaba a dar otra vuelta con el avión viejo, el 787 se quedaba con los asientos del A320."""
        r = self.reembarca
        if not r:
            return
        with appmod.lock:
            llego = appmod.state.get("aircraft") == self.titulo
        if llego and r["desde"] is None:
            r["desde"] = ahora
        fin = r["desde"] is not None and ahora - r["desde"] > 3
        with cabina.lock_cabina:
            cabina._pasajeros.en_el_aire = False
            cabina._pasajeros.toco = r["toco"] if fin else False
        if fin:
            self.reembarca = None

    def tramo(self):
        t = self.leer_despacho()
        if not t:
            return None
        self.origen = buscar_aeropuerto(t["origen"])
        self.destino = buscar_aeropuerto(t["destino"])
        plan = t.get("plan") or {}
        m = re.match(r"\d+", str(plan.get("pista_salida") or "")) if plan.get("firmado") else None
        self.rumbo_dep = int(m.group()) * 10.0 if m else None       # la pista que firmaste, no la que más le guste al avión
        return t

    def preparar(self):
        """Origen y destino para los botones del mapa: el tramo del despacho o, sin viaje, uno de muestra
        desde donde está el avión (así siempre se puede volar)."""
        if self.tramo() and self.origen and self.destino:
            return
        if not (self.origen and self.destino):
            self.origen = self.origen or buscar_aeropuerto("SKRG")
            self.destino = buscar_aeropuerto("SKBO" if self.origen and self.origen["icao"] == "SKCL" else "SKCL")
        self.rumbo_dep = None

    def saltar(self, a):
        """Poner el avión directo en la cabecera, en crucero a mitad de camino o en la final."""
        self.sorpresa = None
        self.cerrar_tramo()
        self.preparar()
        if not (self.origen and self.destino):
            return "Todavía estoy cargando los aeropuertos. Prueba en unos segundos."
        o, d = self.origen, self.destino
        hacia = rumbo(o["lat"], o["lon"], d["lat"], d["lon"])
        self.colocar(o)
        self.pausado = False
        self.salto = a != "pista"
        if a == "pista":
            if self.pista_dep:
                self.lat, self.lon, self.hdg = self.pista_dep[:3]
            self.poner_modo("en_pista")
            return None
        self.en_tierra, self.auto = False, True
        if a == "vuelo":
            total = dist_nm(o["lat"], o["lon"], d["lat"], d["lon"])
            self.lat, self.lon = avanzar(o["lat"], o["lon"], hacia, total * 0.4)
            self.hdg = rumbo(self.lat, self.lon, d["lat"], d["lon"])
            self.alt, self.gs = self.crucero_ft, self.cat_kt
            self.poner_modo("crucero")
        else:
            self.pista_arr = cabecera(d, hacia)
            lat, lon, hdg = self.pista_arr[:3] if self.pista_arr else (d["lat"], d["lon"], hacia)
            self.lat, self.lon = avanzar(lat, lon, (hdg + 180) % 360, 10)
            self.hdg, self.alt, self.gs, self.vs = hdg, d["elev"] + 3000, 180.0, 0.0
            self.poner_modo("aproximar")
        return None

    def iniciar(self):
        """Arranca de una vez: desde la puerta espera poco, desde la pista despega y en el aire sigue."""
        self.pausado = False
        if self.modo == "en_pista":
            self.poner_modo("despegar")
        elif self.modo == "puerta":
            self.cerrar_tramo()
            self.salto = False
            self.preparar()
            if not (self.origen and self.destino):
                return "Todavía estoy cargando los aeropuertos. Prueba en unos segundos."
            self.colocar(self.origen)
            self.poner_modo("puerta_auto")
            self.t_puerta = T_PUERTA_YA
        self.auto = True
        return None

    def colocar(self, ap):
        self.lat, self.lon, self.elev_suelo = ap["lat"], ap["lon"], ap["elev"]
        self.alt, self.gs, self.vs, self.bank = ap["elev"], 0.0, 0.0, 0.0
        self.en_tierra, self.modo, self.t_modo = True, "puerta", 0.0
        self.hdg = rumbo(ap["lat"], ap["lon"], *(self.destino and (self.destino["lat"], self.destino["lon"]) or (0, 0)))
        self.auto = False
        self.ya_al_aire = False
        self.camino, self.pista_arr = [], None
        # Con pista: en la plataforma, a 0,15 NM del medio de la pista más larga (antes
        # aparecía en el centro del aeropuerto y rodaba derecho a cualquier lado)
        self.pista_dep = cabecera(ap, self.hdg if self.rumbo_dep is None else self.rumbo_dep) if ap is self.origen else None
        r = ap.get("pista")
        if r:
            lado = (r["hdg"] + 90) % 360
            self.lat, self.lon = avanzar(r["center"][0], r["center"][1], lado, 0.15)
            self.hdg = (lado + 180) % 360         # mirando a la pista

    # -- suelo debajo del avión: entre la elevación del origen y la del destino --
    def suelo(self):
        if not (self.origen and self.destino):
            return self.elev_suelo
        do = dist_nm(self.lat, self.lon, self.origen["lat"], self.origen["lon"])
        dd = dist_nm(self.lat, self.lon, self.destino["lat"], self.destino["lon"])
        f = do / max(0.1, do + dd)
        return self.origen["elev"] + (self.destino["elev"] - self.origen["elev"]) * f

    def dist_destino(self):
        if not self.destino:
            return None
        return dist_nm(self.lat, self.lon, self.destino["lat"], self.destino["lon"])

    # -- piloto automático: los eventos estándar del simulador --
    LUCES = {"LANDING_LIGHTS_TOGGLE": "LIGHT_LANDING", "TOGGLE_TAXI_LIGHTS": "LIGHT_TAXI", "TOGGLE_BEACON_LIGHTS": "LIGHT_BEACON",
             "STROBES_TOGGLE": "LIGHT_STROBE", "TOGGLE_NAV_LIGHTS": "LIGHT_NAV"}

    def motores(self):
        """Lo que gasta cada motor. Uno se prende antes que el otro, y al llegar se rueda con uno solo: así se oye en la
        vista de pasajero la bomba de los A320 (static/vista/sonido.js)."""
        m, n = self.modo, 2
        if m in ("puerta", "puerta_auto"):
            self.prendio, n = None, 0
        elif m == "rodar_llegada":
            n = 1
        else:
            self.prendio = self.abs if getattr(self, "prendio", None) is None else self.prendio
            n = 1 if self.en_tierra and self.abs - self.prendio < 25 else 2
        gasto = 110.0 if self.en_tierra and self.gs < 40 else 380.0
        return {"ENG_FUEL_FLOW_GPH:%d" % i: gasto if i <= n else 0.0 for i in (1, 2)}

    def luces(self):
        """Las cinco luces: solas según el momento, salvo la que tocaste (vuelve a ser automática al
        cambiar de momento, como quien sigue la lista de chequeo)."""
        alto, m = self.alt - self.suelo(), self.modo
        solas = {"LIGHT_LANDING": alto < 10000 and m not in ("puerta", "puerta_auto", "rodar", "rodar_llegada"),
                 "LIGHT_TAXI": m in ("rodar", "rodar_llegada"), "LIGHT_STROBE": not self.en_tierra or self.gs >= 30 or m == "en_pista",
                 "LIGHT_BEACON": m not in ("puerta", "puerta_auto"), "LIGHT_NAV": True}
        if self.luces_modo != m:
            self.luces_modo, self.luces_mano = m, {}
        return {k: int(self.luces_mano.get(k, v)) for k, v in solas.items()}

    def orden(self, ev, valor):
        if ev in self.LUCES:
            k = self.LUCES[ev]
            self.luces_mano[k] = not self.luces()[k]
            return
        if not self.obedece:
            return
        a = self.ap
        if ev == "AUTOPILOT_ON":
            a["on"] = True
        elif ev == "AUTOPILOT_OFF":
            a.update(on=False, flc=False, vs_on=False, hdg_on=False)
        elif ev == "FLIGHT_LEVEL_CHANGE":
            a.update(flc=not a["flc"], vs_on=False)
        elif ev == "AP_VS_HOLD":
            a.update(vs_on=not a["vs_on"], flc=False)
        elif ev == "AP_PANEL_HEADING_ON":
            a["hdg_on"] = True
        elif ev in ("AP_ALT_VAR_SET_ENGLISH", "HEADING_BUG_SET", "AP_SPD_VAR_SET", "AP_VS_VAR_SET_ENGLISH"):
            a[{"AP_A": "alt", "HEAD": "hdg", "AP_S": "vel", "AP_V": "vs"}[ev[:4]]] = float(valor)

    def seguir_ap(self, dt, hdg0, vs0):
        a = self.ap
        if not a["on"] or self.en_tierra or self.modo not in ("subir", "crucero", "descender"):
            return
        if a["hdg_on"]:
            dif = (a["hdg"] - hdg0 + 540) % 360 - 180
            self.hdg = (hdg0 + max(-3 * dt, min(3 * dt, dif))) % 360
            self.bank = max(-25, min(25, dif)) if abs(dif) > 2 else 0.0
        if a["flc"] or a["vs_on"]:
            falta = a["alt"] - self.alt
            if abs(falta) < 40:
                self.alt, self.vs = a["alt"], 0.0
            else:
                obj = a["vs"] if a["vs_on"] else math.copysign(1800.0, falta)
                obj = math.copysign(min(abs(obj), abs(falta) * 3 + 200), obj)      # frena al llegar
                self.vs = obj if abs(obj - vs0) <= 300 * dt else vs0 + math.copysign(300 * dt, obj - vs0)

    def poner_modo(self, modo):
        self.modo, self.t_modo = modo, 0.0

    # -- un paso de dt segundos de sim --
    def paso(self, dt):
        self.t_modo += dt
        hdg0, vs0 = self.hdg, self.vs
        suelo = self.suelo()
        agl = self.alt - suelo
        dd = self.dist_destino()
        m = self.modo
        acercar = lambda v, obj, tasa: obj if abs(obj - v) <= tasa * dt else v + math.copysign(tasa * dt, obj - v)  # noqa: E731

        # Pista de llegada: la cabecera del sentido que más se parece al de la llegada
        if self.destino and self.pista_arr is None and dd is not None and dd < 40 and not self.en_tierra:
            self.pista_arr = cabecera(self.destino, rumbo(self.lat, self.lon, self.destino["lat"], self.destino["lon"]))
        d_umbral = dd
        if self.pista_arr and dd is not None:
            d_umbral = dist_nm(self.lat, self.lon, self.pista_arr[0], self.pista_arr[1])
        # Rumbo en el aire: al destino y, cerca, a un punto del eje extendido de la pista
        # que se va acercando a la cabecera (así entra alineado). Nada hasta 800 ft AGL.
        if not self.en_tierra and self.destino and m != "al_aire" and dd is not None and dd > 0.6 and agl > 800 \
                and not (self.pista_arr and d_umbral < 0.6):
            if self.pista_arr and d_umbral < 25:
                plat, plon, phdg, _ = self.pista_arr
                atras = max(0.0, d_umbral - 2.0)
                obj = rumbo(self.lat, self.lon, *avanzar(plat, plon, (phdg + 180) % 360, atras))
            else:
                obj = rumbo(self.lat, self.lon, self.destino["lat"], self.destino["lon"])
            dif = (obj - self.hdg + 540) % 360 - 180
            self.hdg = (self.hdg + max(-3 * dt, min(3 * dt, dif))) % 360
            self.bank = max(-25, min(25, dif)) if abs(dif) > 2 else 0.0
        elif not self.en_tierra:
            self.bank = 0.0

        if m in ("puerta", "en_pista"):
            self.gs = 0.0
        elif m == "puerta_auto":
            self.gs = 0.0
            if self.t_modo >= self.t_puerta:
                self.poner_modo("rodar")
        elif m == "rodar":
            self.gs = acercar(self.gs, 40.0 if self.rodaje_rapido else 15.0, 3)
            if self.pista_dep and not self.camino and self.t_modo < dt * 1.5:
                # Plataforma -> calle paralela a la altura de la cabecera -> cabecera
                plat, plon, phdg, _ = self.pista_dep
                r = self.origen["pista"]
                lado = (r["hdg"] + 90) % 360
                self.camino = [avanzar(plat, plon, lado, 0.15), (plat, plon)]
            if self.camino:
                if self.rodar_camino(dt):
                    self.hdg = self.pista_dep[2]
                    if self.auto:
                        self.poner_modo("despegar")
            elif self.t_modo > 90 and self.auto:
                self.poner_modo("despegar")
        elif m == "despegar":
            if self.pista_dep:
                self.hdg = self.pista_dep[2]
            self.gs += 3.0 * dt
            if self.gs >= 140:
                self.en_tierra, self.vs = False, 1800.0
                self.poner_modo("subir")
        elif m == "subir":
            vs_obj = 2200.0 if self.alt < 25000 else 1400.0
            self.vs = acercar(self.vs, vs_obj, 300)
            ias = 300.0 if (self.v300 and self.alt < 10000) else (250.0 if self.alt < 10000 else 290.0)
            self.gs = acercar(self.gs, min(self.cat_kt, ias * (1 + self.alt / 1000 * 0.017)), 4)
            if self.alt >= self.crucero_ft - 30:
                self.alt, self.vs = self.crucero_ft, 0.0
                self.poner_modo("crucero")
        elif m == "crucero":
            self.vs = acercar(self.vs, 0.0, 300)
            self.gs = acercar(self.gs, self.cat_kt, 3)
            if self.auto and dd is not None and self.destino:
                tod = (self.alt - self.destino["elev"] - 3000) / 1000.0 * 3.2 + 12
                if dd <= tod:
                    self.poner_modo("descender")
        elif m == "descender":
            # Ritmo para llegar a 3000 ft sobre el destino a 12 NM (no antes: si no, quedaba
            # bajo y lejos y después tenía que subir a buscar la senda)
            obj = -2200.0
            if self.destino and dd is not None:
                minutos = max(1.0, (dd - 12) / max(150.0, self.gs) * 60)
                obj = -max(800.0, min(3000.0, (self.alt - self.destino["elev"] - 3000) / minutos))
            self.vs = acercar(self.vs, obj, 300)
            self.gs = acercar(self.gs, 300.0 if self.alt > 10000 else 230.0, 3)
            # Con el piloto automático siguiendo la ruta, el avión no se va por su cuenta: lo entrega a 3 NM
            # (y pasar alto por encima del aeropuerto, camino a la otra cabecera, no es llegar)
            guiado = (self.ap["on"] and self.ap["hdg_on"] and dd is not None
                      and (dd > 3.4 or self.alt > self.destino["elev"] + 3000))
            if self.destino and not guiado and (self.alt <= self.destino["elev"] + 3000 or (dd is not None and dd < 12)):
                self.pista_arr = cabecera(self.destino, self.hdg) if dd is not None and dd < 6 else self.pista_arr
                self.poner_modo("aproximar")
        elif m == "aproximar":
            self.gs = acercar(self.gs, 140.0, 3)
            if self.destino and dd is not None:
                # Senda de 3° a la pista (318 ft por NM), como un ILS: bajar a ritmo fijo
                # dejaba el avión en el suelo a 10 NM de la pista.
                senda = self.destino["elev"] + d_umbral * 318.0
                # Por debajo de la senda: nivelado hasta cortarla (como un ILS de verdad)
                self.vs = max(-1800.0, min(0.0, -self.gs * 5.3 + (senda - self.alt) * 2.5))
                # El toque elegido se fija recién en el flare (40 ft): los últimos 400 ft van
                # a 1x (rate_efectivo), así la peor vs del último 1,2 s REAL que mide la app
                # es la del toque. Antes bajaba a -130 desde 300 ft y flotaba 2 NM.
            if self.toque == "motor_y_al_aire" and not self.ya_al_aire and agl < 200:
                self.ya_al_aire = True
                self.poner_modo("al_aire")
            elif agl < 40 or (d_umbral is not None and d_umbral < 0.05):
                self.poner_modo("flare")
        elif m == "al_aire":
            self.vs = acercar(self.vs, 1800.0, 600)
            self.gs = acercar(self.gs, 170.0, 3)
            if agl >= 2500:
                self.vs = 0.0
                if self.t_modo > 150:
                    self.poner_modo("aproximar")   # vuelve: el rumbo apunta otra vez a la pista
        elif m in ("flare", "rebote"):
            if self.pista_arr:
                self.hdg = self.pista_arr[2]
            self.vs = float(TOQUES.get(self.toque, -150) if m == "flare" else -200)
            self.gs = acercar(self.gs, 130.0, 2)
            if self.alt + self.vs / 60.0 * dt <= suelo + 0.5:   # toca en este paso
                self.alt, self.en_tierra = suelo, True
                if m == "flare" and self.toque == "rebote":
                    self.en_tierra, self.vs, self.alt = False, 400.0, suelo + 1
                    self.poner_modo("rebote_sube")
                else:
                    self.vs = 0.0
                    self.poner_modo("frenar")
        elif m == "rebote_sube":
            if self.t_modo > 2.5:
                self.poner_modo("rebote")
        elif m == "frenar":
            if self.pista_arr:
                self.hdg = self.pista_arr[2]
            self.gs = acercar(self.gs, 15.0, 4)
            if self.gs <= 15.5:
                self.poner_modo("rodar_llegada")
                r = self.destino and self.destino.get("pista")
                if r:   # sale de la pista por el costado y va a la plataforma
                    lado = (r["hdg"] + 90) % 360
                    salida = avanzar(self.lat, self.lon, lado, 0.08)
                    self.camino = [salida, avanzar(r["center"][0], r["center"][1], lado, 0.15)]
        elif m == "rodar_llegada":
            self.gs = acercar(self.gs, 40.0 if self.rodaje_rapido else 15.0, 3)
            if (self.rodar_camino(dt) if self.camino else self.t_modo > 60):
                self.gs = 0.0
                self.poner_modo("puerta")
                self.auto = False

        self.seguir_ap(dt, hdg0, vs0)

        # Eventos encima
        t_abs = self.abs
        if t_abs < self.turb_hasta and not self.en_tierra:
            self.vs += random.choice((-1, 1)) * random.uniform(500, 1100)
        if t_abs < self.curva_hasta and not self.en_tierra:
            self.bank = 50.0
            self.hdg = (self.hdg + 2.5 * dt) % 360

        if self.sorpresa == "va" and not self.en_tierra:
            self.vs = max(-9800.0, vs0 - 3500 * dt) if t_abs < self.sorpresa_hasta else min(0.0, vs0 + 1600 * dt)
            if t_abs >= self.sorpresa_hasta and self.vs >= 0:
                self.sorpresa = None

        # Mover
        if not self.en_tierra:
            self.alt = max(suelo, self.alt + self.vs / 60.0 * dt)
        else:
            self.alt = suelo
        if self.gs > 0:
            self.lat, self.lon = avanzar(self.lat, self.lon, self.hdg, self.gs * dt / 3600.0)
        self.fuel = max(0.0, self.fuel - (0.0 if self.modo == "puerta" else 0.25 * dt))

    def rodar_camino(self, dt):
        """Gira hacia el próximo punto del camino y lo descarta al llegar. True al terminar."""
        while self.camino and dist_nm(self.lat, self.lon, *self.camino[0]) < 0.012:
            self.camino.pop(0)
        if not self.camino:
            return True
        obj = rumbo(self.lat, self.lon, *self.camino[0])
        dif = (obj - self.hdg + 540) % 360 - 180
        self.hdg = (self.hdg + max(-25 * dt, min(25 * dt, dif))) % 360
        if abs(dif) > 60:
            self.gs = min(self.gs, 8.0)       # curva cerrada: despacio
        return False

    def mirando(self, ahora):
        """La vista de pasajero pidió datos: está abierta."""
        if ahora - self.vista_ult > 3:
            self.vista_desde = ahora
        self.vista_ult = ahora

    def revisar_sorpresa(self, ahora):
        if self.sorpresa == "lista" and ahora - self.vista_ult < 2 and ahora - self.vista_desde > 9 and not self.pausado:
            self.sorpresa, self.sorpresa_hasta = "va", self.abs + 16

    def rate_efectivo(self):
        if self.sorpresa:
            return min(self.rate, 1.0)
        # Mientras la página dice un anuncio, 1x: si no, a 16x la seguridad sonaba con el
        # avión ya subiendo y los anuncios atrasados se descartaban
        if self.sync_anuncios and time.time() < self.hablando_hasta:
            return min(self.rate, 1.0)
        # Los últimos 400 ft y el toque, a 1x (ver "aproximar")
        if self.modo in ("flare", "rebote", "rebote_sube") or (
                self.modo == "aproximar" and self.alt - self.suelo() < 400):
            return min(self.rate, 1.0)
        return self.rate

    def metar(self):
        """El METAR que le toca al clima escogido (lo lee server/cielo.py, igual que con el juego)."""
        c = CLIMAS[self.clima]
        return c and {"raw": "ZZZZ 010000Z 00000KT 9999 %s 18/14 Q1008" % c[0], "elev_ft": self.suelo()}

    def escribir_clima(self, v, suelo):
        c = CLIMAS[self.clima]
        for k in ("AMBIENT_VISIBILITY", "AMBIENT_PRECIP_STATE", "AMBIENT_IN_CLOUD", "SEA_LEVEL_PRESSURE"):
            v.pop(k, None)
        if c:
            tapa, alto = c[0].startswith("OVC"), self.alt - suelo
            v.update(AMBIENT_VISIBILITY=float(c[4]) if alto < c[1] + c[2] else 60000.0, SEA_LEVEL_PRESSURE=1008.0,
                     AMBIENT_PRECIP_STATE=c[3] or 2 if alto < c[1] else 2, AMBIENT_IN_CLOUD=int(tapa and c[1] < alto < c[1] + c[2]))

    def escribir(self):
        """Vuelca el avión en las SimVars del SimConnect falso (mismas unidades que MSFS)."""
        v = self.sim.v
        suelo = self.suelo()
        # La palanca se saca de lo rápido que se inclina, y vuelve al centro con las alas quietas
        if self.abs > self.t_ant:
            pide = max(-1.0, min(1.0, (self.bank - self.bank_ant) / (self.abs - self.t_ant) / 8))
            self.palanca += (pide - self.palanca) * 0.4
        self.bank_ant, self.t_ant = self.bank, self.abs
        self.escribir_clima(v, suelo)
        frena = self.en_tierra and self.ya_al_aire and self.gs > 35
        ias = self.gs / (1 + max(0.0, self.alt) / 1000 * 0.017) if not self.en_tierra else self.gs
        v.update({
            "PLANE_LATITUDE": self.lat, "PLANE_LONGITUDE": self.lon,
            "INDICATED_ALTITUDE": self.alt, "PLANE_ALT_ABOVE_GROUND": max(0.0, self.alt - suelo),
            "PLANE_HEADING_DEGREES_TRUE": math.radians(self.hdg),
            # Como en MSFS: el banqueo es positivo a la izquierda y el cabeceo negativo con la nariz arriba
            "PLANE_BANK_DEGREES": math.radians(-self.bank),
            "PLANE_PITCH_DEGREES": -math.radians(0 if self.en_tierra else 2 + max(-5, min(10, self.vs / 250))),
            "PLANE_ALTITUDE": self.alt, "TRAILING_EDGE_FLAPS_LEFT_PERCENT": 1.0 if frena else 0.6 if not self.en_tierra and self.alt - suelo < 4000 else 0.3 if self.en_tierra and self.gs > 25 else 0.0,
            "SPOILERS_LEFT_POSITION": 1.0 if frena else 0.0, "AILERON_POSITION": self.palanca,
            "TOTAL_WEIGHT": self.mtow * 0.85, "G_FORCE": 1.0 + (0.22 * math.sin(self.abs * 2.3) + 0.12 * math.sin(self.abs * 5.1) if self.abs < self.turb_hasta and not self.en_tierra else 0.0),
            "GROUND_VELOCITY": self.gs, "AIRSPEED_INDICATED": ias, "VERTICAL_SPEED": self.vs,
            "SIM_ON_GROUND": 1 if self.en_tierra else 0,
            "GEAR_CENTER_POSITION": 1.0 if (self.en_tierra or self.alt - suelo < 2000) else 0.0,
            "TITLE": self.titulo.encode("utf-8"), "ATC_MODEL": self.icao_tipo.encode("utf-8"),
            "MAX_GROSS_WEIGHT": float(self.mtow), "AIRSPEED_MACH": round(self.gs / 660.0, 3),
            "SIMULATION_RATE": self.rate_efectivo(),
            "LOCAL_TIME": self.local % 86400, "ZULU_TIME": (self.local + 5 * 3600) % 86400,
            "ABSOLUTE_TIME": self.abs, "ZULU_DAY_OF_YEAR": time.gmtime().tm_yday,
            **self.luces(), **self.motores(),
            "FUEL_TOTAL_QUANTITY": self.fuel,
            "AUTOPILOT_MASTER": int(self.ap["on"]), "AUTOPILOT_ALTITUDE_LOCK_VAR": self.ap["alt"],
            "AUTOPILOT_HEADING_LOCK_DIR": self.ap["hdg"], "AUTOPILOT_HEADING_LOCK": int(self.ap["hdg_on"]), "AUTOPILOT_AIRSPEED_HOLD_VAR": self.ap["vel"],
            "AUTOPILOT_VERTICAL_HOLD_VAR": self.ap["vs"], "AUTOPILOT_FLIGHT_LEVEL_CHANGE": int(self.ap["flc"]),
            "AUTOPILOT_VERTICAL_HOLD": int(self.ap["vs_on"]),
        })
        if self.cinturones is None:
            v.pop("CABIN_SEATBELTS_ALERT_SWITCH", None)
        else:
            v["CABIN_SEATBELTS_ALERT_SWITCH"] = 1 if self.cinturones else 0
        self.sim.paused = self.pausado

    def bucle(self):
        ult = time.time()
        while True:
            time.sleep(TICK)
            ahora = time.time()
            dt_real, ult = min(0.5, ahora - ult), ahora
            with self.lock:
                self.revisar_sorpresa(ahora)
                if not self.pausado:
                    dt = dt_real * self.rate_efectivo()
                    self.local += dt
                    self.abs += dt
                    # Pasos chicos: a 16x el avión hace 1,6 s de sim por vuelta
                    n = max(1, int(math.ceil(dt / 0.25)))
                    for _ in range(n):
                        self.paso(dt / n)
                self.escribir()
            self.reembarcar(ahora)
            self.coser_origen()

    def coser_origen(self):
        """Tras «Ir en vuelo» o «Ir a aterrizar» el rastro empieza donde apareció el avión: el vuelo se guardaba como
        salido de la finca más cercana y el día nunca pasaba al tramo siguiente. Se le pone el origen adelante."""
        with appmod.lock:
            if self.origen and self.salto and not self.en_tierra and len(appmod.route) > 3 \
                    and dist_nm(appmod.route[0][0], appmod.route[0][1], self.origen["lat"], self.origen["lon"]) > 5:
                appmod.route.insert(0, [self.origen["lat"], self.origen["lon"], self.origen["elev"]])

    def cerrar_tramo(self):
        """Si ya llegó y sigue otro tramo, el vuelo se guarda de una vez: esperar los 45 s de siempre hacía que
        «Iniciar vuelo» repitiera el mismo tramo."""
        dd = self.dist_destino()
        if self.en_tierra and dd is not None and dd < 4:
            appmod._archivar_vuelo_terminado()

    # -- lo que pide el panel --
    def accion(self, accion, valor=None):
        with self.lock:
            if accion == "rate":
                self.rate = float(valor)
            elif accion == "velocidad":      # la de la barrita del mapa manda, aunque esté sonando un anuncio
                self.rate, self.sync_anuncios, self.pausado = float(valor), False, False
            elif accion == "toque":
                self.toque = valor if valor in TOQUES else "suave"
            elif accion == "hora":
                self.local = (self.local + float(valor) * 3600) % 86400
            elif accion == "pausa":
                self.pausado = not self.pausado
            elif accion == "avion":
                return self.cambiar_avion(valor)
            elif accion == "iniciar":
                return self.iniciar()
            elif accion == "saltar":
                return self.saltar(valor) if valor in ("pista", "vuelo", "final") else "Salto desconocido: %s" % valor
            elif accion in ("colocar", "auto"):
                t = self.tramo()
                if not t:
                    return "Primero pide un viaje en la pestaña Viaje."
                self.colocar(self.origen)
                if accion == "auto":
                    self.auto = True
                    self.poner_modo("puerta_auto")
                    self.t_puerta = T_PUERTA_AUTO
            elif accion == "paso":
                if not self.destino:
                    self.tramo()
                if valor == "descender" and self.en_tierra:
                    return "Primero hay que estar en el aire."
                if valor in ("aterrizar",):
                    if self.en_tierra:
                        return "Ya estás en tierra."
                    self.poner_modo("aproximar" if self.alt - self.suelo() < 3500 else "descender")
                    self.auto = True
                else:
                    self.poner_modo(valor)
                    self.auto = valor not in ("puerta",)
                    if valor == "puerta":
                        self.gs = 0.0
            elif accion == "sorpresa":
                if self.sorpresa:
                    self.sorpresa = None
                    return None
                if self.en_tierra or self.modo != "crucero":
                    motivo = self.saltar("vuelo")
                    if motivo:
                        return motivo
                self.alt, self.vs, self.pausado = max(self.alt, 33000.0), 0.0, False
                self.ap["on"], self.sorpresa, self.vista_ult = False, "lista", 0.0
            elif accion == "turbulencia":
                self.turb_hasta = self.abs + 60 * max(1.0, self.rate)
            elif accion == "curva":
                self.curva_hasta = self.abs + 12 * max(1.0, self.rate)
            elif accion == "rodaje_rapido":
                self.rodaje_rapido = not self.rodaje_rapido
            elif accion == "v300":
                self.v300 = not self.v300
            elif accion == "cinturones":     # sin señal -> prendida -> apagada -> prendida...
                self.cinturones = True if not self.cinturones else False
            elif accion == "clima":          # sin valor: el que sigue
                l = list(CLIMAS)
                self.clima = valor if valor in CLIMAS else l[(l.index(self.clima) + 1) % len(l)]
                appmod._metar_vista.update(t=0.0, m=None)
                appmod._cielo.olvidar()
            elif accion == "obedece":        # el avión bloquea al copiloto, o vuelve a hacerle caso
                self.obedece = not self.obedece
            elif accion == "hablando":      # la página: suena un anuncio (se renueva cada 1 s)
                self.hablando_hasta = time.time() + 3.0 if valor else 0.0
            elif accion == "sync":
                self.sync_anuncios = not self.sync_anuncios
            elif accion == "imprevisto":
                if not self.en_tierra:
                    return "Eso solo pasa en tierra."
                indice = despacho.indice_nav(navdata.NAV["airports"])

                def poner(est):
                    nuevo = imprevistos.proponer(est, time.strftime("%Y-%m-%d"), lambda i: despacho.aeropuerto(i, indice),
                                                 lambda i: despacho.destinos_respaldo(i, navdata.NAV["airports"]), forzar=valor)
                    return (None, False) if nuevo is est else (nuevo, True)
                if valor not in imprevistos.CLAVES or not despacho.mutar(poner):
                    return "No se puede ahora: hace falta un viaje, y para cambiar de destino, estar en el último tramo."
            elif accion == "especial":      # "" = el que toque de verdad
                if valor and valor not in especiales.CATALOGO:
                    return "Vuelo especial desconocido: %s" % valor
                cabina._especial["forzado"] = valor or None
            elif accion == "evento_raro":
                with cabina.lock_cabina:
                    pax = cabina._pasajeros
                    if valor == "limpiar":
                        pax.evento_raro = None
                        pax.evento_raro_usado = False
                    elif valor in pasajeros.EVENTOS_RAROS:
                        if pax.sin_pasajeros:
                            return "Es un vuelo de carga: no hay pasajeros a bordo."
                        pax.evento_raro_usado = False
                        pax._activar_evento_raro(valor, time.time())
                    else:
                        return "Evento raro desconocido: %s" % valor
            elif accion == "simular_desembarque":
                # Permite probar el desembarque en puerta sin volar 40 minutos
                self.auto = False
                self.poner_modo("puerta")
                self.en_tierra, self.gs, self.vs = True, 0.0, 0.0
                with cabina.lock_cabina:
                    pax = cabina._pasajeros
                    if pax.sin_pasajeros:
                        return "Es un vuelo de carga: no hay pasajeros a bordo."
                    if pax.evento_raro and pax.evento_raro.get("requiere_desvio"):
                        pax.evento_raro = None
                        pax.evento_raro_usado = False
                    pax.resena = pax.calcular_resena(0)
                    pax._iniciar_desembarque()
            elif accion == "reiniciar":     # "Empezar de cero" del tutorial: avión quieto en la puerta
                self.auto = self.pausado = self.rodaje_rapido = self.v300 = False
                self.rate, self.toque, self.ya_al_aire = 1.0, "suave", False
                self.turb_hasta = self.curva_hasta = 0.0
                self.poner_modo("puerta")
                self.gs = self.vs = 0.0
            else:
                return "Acción desconocida: %s" % accion
        return None

    def estado(self):
        with self.lock:
            dd = self.dist_destino()
            return {"modo": NOMBRES.get(self.modo, self.modo), "quieto": self.modo in ("puerta", "en_pista"), "en_pista": self.modo == "en_pista",
                    "origen": self.origen and self.origen["icao"], "tipo": self.icao_tipo, "librea": self.titulo, "a_mano": bool(self.mano),
                    "avion": flota.TIPOS.get(self.icao_tipo, {}).get("nombre") or self.icao_tipo,
                    "alt": round(self.alt), "agl": round(self.alt - self.suelo()), "gs": round(self.gs),
                    "vs": round(self.vs), "rate": self.rate, "pausado": self.pausado, "auto": self.auto,
                    "toque": self.toque, "hora": "%d:%02d" % (int(self.local // 3600) % 24, int(self.local % 3600 // 60)),
                    "destino": self.destino and self.destino["icao"], "dist": round(dd) if dd is not None else None,
                    "rodaje_rapido": self.rodaje_rapido, "v300": self.v300, "cinturones": self.cinturones, "obedece": self.obedece,
                    "sync": self.sync_anuncios, "rate_ef": self.rate_efectivo(),
                    "clima": self.clima, "sorpresa": self.sorpresa, "fase_cabina": cabina.cabina.get("fase")}



# ----------------------------------------------------------------------------
# Panel en la página del mapa
# ----------------------------------------------------------------------------

PANEL_JS = r"""
(function(){
  // `/?abre=pasaporte` entra directo a esa pestaña del modo aerolínea y `/?abre=#id` toca ese botón. Lo usa el menú de
  // iniciar-prueba.bat para mostrar algo puntual sin explicarle al usuario dónde tocar
  const abre = new URLSearchParams(location.search).get('abre');
  if (abre) {
    try { window.history.replaceState(null, '', location.pathname); } catch (e) {}          // con `window.`: la app tiene su propia variable `history`
    const pasos = /^[#.]/.test(abre) ? [abre] : ['#aero-btn', '#aero-modal [data-acc="pestana"][data-p="' + abre.replace(/[^a-z]/g, '') + '"]'];
    let van = 0; const reloj = setInterval(() => {
      const b = document.querySelector(pasos[0]); if (b) { b.click(); pasos.shift(); }
      if (!pasos.length || ++van > 40) clearInterval(reloj);
    }, 400);
  }
  const css = `
  .prb-sec summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between}
  .prb-sec summary::-webkit-details-marker{display:none}
  .prb-sec summary::after{content:'▾';opacity:.6} .prb-sec[open] summary::after{content:'▴'}
  #prb{color:var(--text);font-size:12.5px}
  #prb .prb-est{font:500 12px var(--mono);color:#7dd3fc;margin:8px 0 6px;line-height:1.45}
  #prb .prb-t{font-size:11px;color:var(--text-dim);margin:9px 0 4px}
  #prb .prb-g{display:flex;flex-wrap:wrap;gap:5px}
  #prb button{border:none;cursor:pointer;font:600 12.5px inherit;font-family:inherit;color:var(--text);
    background:rgba(255,255,255,.1);border-radius:10px;padding:0 10px;height:34px}
  #prb button.on{background:rgba(56,189,248,.25);color:#7dd3fc}
  #prb button.prb-go{background:var(--amber);color:#1a1204;width:100%;height:40px;font-size:13.5px}
  #prb .prb-msg{color:#fca5a5;margin-top:6px;min-height:0}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  // Controles del avión de prueba: sección plegable al final de Ajustes (2026-12-21: el usuario
  // no quiere un icono propio en la cabecera del panel; nada suelto sobre el mapa).
  const ajustes = document.getElementById('cab-body');
  if (!ajustes) return;
  const d = document.createElement('details'); d.id = 'aero-p-prueba'; d.className = 'aero-sec prb-sec';
  const B = (acc, txt, val) => '<button data-a="'+acc+'"'+(val!=null?' data-v="'+val+'"':'')+'>'+txt+'</button>';
  d.innerHTML = '<summary class="aero-sec-t">Avión de prueba</summary><div id="prb">'
    + '<div class="prb-est" id="prb-est">…</div>'
    + '<div class="prb-t">Cómo aterrizar</div><div class="prb-g" id="prb-toques">'
    + B('toque','Suave','suave')+B('toque','Firme','firme')+B('toque','Duro','duro')+B('toque','Rebote','rebote')+B('toque','Al aire','motor_y_al_aire')+'</div>'
    + '<div style="margin-top:8px">'+B('auto','▶ Volar el tramo del despacho')+'</div>'
    + '<div class="prb-t">Sim rate</div><div class="prb-g" id="prb-rates">'
    + B('rate','1x',1)+B('rate','4x',4)+B('rate','16x',16)+B('rate','32x',32)+B('rate','64x',64)+B('pausa','⏸')+'</div>'
    + '<div class="prb-g" style="margin-top:5px">'+B('sync','🔊 1x mientras suena un anuncio')+'</div>'
    + '<div class="prb-t">Paso a paso</div><div class="prb-g">'
    + B('colocar','Puerta en origen')+B('paso','Rodar','rodar')+B('paso','Despegar','despegar')
    + B('paso','Descender','descender')+B('paso','Aterrizar','aterrizar')+B('paso','Parar','puerta')+'</div>'
    + '<div class="prb-t">Eventos</div><div class="prb-g">'
    + B('turbulencia','Turbulencia 1 min')+B('curva','Curva 50°')+B('rodaje_rapido','Rodaje rápido')+B('v300','300 kt <10k')+B('cinturones','Señal cinturones')+B('obedece','Bloquear al copiloto')+'</div>'
    + '<div class="prb-t">Eventos raros en cabina</div><div class="prb-g">'
    + B('evento_raro','Desmayo','desmayo')+B('evento_raro','Crisis de pánico','crisis_panico')+B('evento_raro','Conflictivo','pasajero_conflictivo')+B('evento_raro','Amenaza (falsa)','amenaza')+B('evento_raro','Quitar aviso','limpiar')+B('simular_desembarque','Simular desembarque')+'</div>'
    + '<div class="prb-t">Vuelo especial</div><div class="prb-g">'
    + B('especial','🎄 Navidad','navidad')+B('especial','⚽ Hinchas','hinchas')+B('especial','✨ Primer vuelo','primer_vuelo')+B('especial','El que toque','')+'</div>'
    + '<div class="prb-t">El día se complica</div><div class="prb-g">'
    + B('imprevisto','Esperar conexión','conexion')+B('imprevisto','Cambio de destino','cambio_destino')+'</div>'
    + '<div class="prb-t">Hora del sim</div><div class="prb-g">'+B('hora','−1 h',-1)+B('hora','+1 h',1)+'</div>'
    + '<div class="prb-t">Tutorial</div><div class="prb-g">'
    + '<button id="prb-tuto-otra">↺ Empezar de cero con el tutorial</button></div>'
    + '<div class="prb-msg" id="prb-msg"></div></div>';
  ajustes.appendChild(d);
  d.querySelector('[data-a=auto]').classList.add('prb-go');
  const msg = t => { document.getElementById('prb-msg').textContent = t || ''; };
  d.addEventListener('click', e => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    fetch('/prueba/accion', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({accion: b.dataset.a, valor: b.dataset.v})}).then(r => r.json()).then(r => {
      msg(r.motivo); pedir();
      if ((b.dataset.a === 'evento_raro' || b.dataset.a === 'simular_desembarque') && typeof paxPedir === 'function') paxPedir();
    });
  });
  // Barrita sobre el mapa: arrancar y saltar sin entrar a Ajustes (lo pidió el usuario el 2026-12-23:
  // el botón de volar estaba escondido y el avión se quedaba quieto en la puerta)
  const vst = document.createElement('style'); vst.textContent = `
  #prb-vuelo{position:absolute;left:50%;transform:translateX(-50%);bottom:calc(var(--pila-alto,110px) + 26px);z-index:900;display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:4px;
    box-sizing:border-box;width:max-content;max-width:calc(100% - 16px);   /* con la pantalla partida se salía por los dos lados y faltaban botones */
    padding:5px;border-radius:17px;color:var(--text);white-space:nowrap;font-size:13px}
  #prb-vuelo button{border:none;cursor:pointer;height:36px;min-width:36px;padding:0 11px;border-radius:12px;background:transparent;color:inherit;font:600 13px inherit;font-family:inherit}
  #prb-vuelo button.on{background:rgba(56,189,248,.25);color:#7dd3fc}
  #prb-vuelo button.ya{background:var(--amber);color:#1a1204}
  #prb-vuelo span{padding:0 10px;opacity:.85} #prb-vuelo i{width:1px;height:20px;background:rgba(255,255,255,.16);margin:0 3px}
  #prb-avion{position:absolute;left:50%;transform:translateX(-50%);bottom:calc(var(--pila-alto,110px) + 80px);z-index:901;display:flex;gap:6px;padding:7px;border-radius:17px;color:var(--text);max-width:94vw}
  #prb-avion[hidden]{display:none} #prb-avion select{height:38px;border:none;border-radius:12px;padding:0 10px;background:rgba(255,255,255,.12);color:inherit;font:600 13px inherit;font-family:inherit;max-width:330px}
  #prb-avion option{color:#111}
  body.asiento-on #prb-vuelo,body.asiento-on #prb-avion{display:none}
  #prb-v-mini{display:none}
  /* Con el mapa angosto tapaba medio mapa: queda una pastilla con el estado y los botones salen al tocarla */
  @container (max-width:700px){ #prb-v-mini{display:block} #prb-vuelo{bottom:calc(var(--pila-alto,110px) + 14px)}
    #prb-vuelo:not(.abierta) > :not(#prb-v-mini):not(#prb-v-est){display:none} #prb-vuelo:not(.abierta){padding:0 2px 0 6px} }`; document.head.appendChild(vst);
  const vu = document.createElement('div'); vu.id = 'prb-vuelo'; vu.className = 'glass';
  vu.innerHTML = '<button id="prb-v-av" aria-expanded="false"></button><i></i><span id="prb-v-est"></span>' + B('iniciar','▶ Iniciar vuelo') + '<i></i>' + B('saltar','Ir a la pista','pista') + B('saltar','Ir en vuelo','vuelo') + B('saltar','Ir a aterrizar','final')
    + '<i></i>' + [1,4,16,64].map(n => B('velocidad', n + 'x', n)).join('') + B('pausa','❚❚') + '<i></i>' + B('clima','Clima') + B('sorpresa','Sorpresa') + '<button id="prb-v-mas">Más pruebas</button><button id="prb-v-mini" aria-label="Botones de prueba">▾</button>';
  document.body.appendChild(vu); let queja = 0;
  vu.addEventListener('click', e => { const b = e.target.closest('button[data-a]'); if (!b) return;
    fetch('/prueba/accion', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({accion: b.dataset.a, valor: b.dataset.v})}).then(r => r.json())
      .then(r => { if (r.motivo) { document.getElementById('prb-v-est').textContent = r.motivo; queja = Date.now() + 5000; } pedir(); }).catch(() => {}); });
  // Los demás botones viven plegados al fondo de Ajustes y el usuario creyó que se habían borrado (2026-12-31): esto lleva directo
  document.getElementById('prb-v-mini').onclick = e => { const si = vu.classList.toggle('abierta'); e.currentTarget.textContent = si ? '✕' : '▾'; };
  document.getElementById('prb-v-mas').onclick = () => { if (!abierto()) document.getElementById('aero-btn').click();
    setTimeout(() => { const i = document.querySelector('#aero-iconos [data-vista="ajustes"]'); if (i && dspPestana !== 'anuncios') i.click(); setTimeout(() => { d.open = true; d.scrollIntoView({ block: 'start' }); }, 250); }, 250); };
  // Cambiar de avión: modelo y librea de tu flota. Vale en tierra y en el aire
  const pa = document.createElement('div'); pa.id = 'prb-avion'; pa.className = 'glass'; pa.hidden = true; pa.innerHTML = '<select aria-label="Modelo"></select><select aria-label="Aerolínea y librea"></select>'; document.body.appendChild(pa);
  const [selT, selL] = pa.querySelectorAll('select'), op = (v, t) => { const o = document.createElement('option'); o.value = v; o.textContent = t; return o; }; let flota = null;
  const libreas = (tipo, cual) => { const f = flota.find(x => x.tipo === tipo); selL.replaceChildren(...(f ? f.libreas.map(([a, l]) => op(l, a + ' · ' + l)) : [])); selL.hidden = !f; if (f) selL.value = cual || (f.libreas.find(([a]) => /avianca|latam|satena|jetsmart/i.test(a)) || f.libreas[0])[1]; };
  const ponerAvion = () => fetch('/prueba/accion', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({accion:'avion', valor: selT.value ? selT.value + '|' + selL.value : ''})}).then(r => r.json()).then(pedir).catch(() => {});
  selT.onchange = () => { libreas(selT.value); ponerAvion(); }; selL.onchange = ponerAvion;
  document.getElementById('prb-v-av').onclick = async () => { if (!pa.hidden) { pa.hidden = true; return; }
    if (!flota) { flota = await fetch('/prueba/flota').then(r => r.json()).catch(() => null); if (!flota) return; selT.replaceChildren(op('', 'El del viaje'), ...flota.map(f => op(f.tipo, f.nombre))); }
    const m = ultimo && ultimo.a_mano; selT.value = m ? ultimo.tipo : ''; libreas(selT.value, m && ultimo.librea); pa.hidden = false; };
  function pintarVuelo(s){
    document.getElementById('prb-v-av').textContent = '✈ ' + s.avion.replace(/^(Airbus|Boeing) /, '') + ' ▾'; document.getElementById('prb-v-av').setAttribute('aria-expanded', !pa.hidden);
    const ini = vu.querySelector('[data-a=iniciar]'), est = document.getElementById('prb-v-est'); ini.hidden = !s.quieto && s.auto; ini.classList.add('ya'); ini.textContent = s.en_pista ? '▶ Despegar' : s.quieto ? '▶ Iniciar vuelo' : '▶ Seguir solo';
    vu.querySelector('[data-a=clima]').textContent = 'Clima: ' + s.clima;
    vu.querySelector('[data-a=sorpresa]').classList.toggle('on', !!s.sorpresa);
    if (Date.now() > queja) est.textContent = s.sorpresa === 'lista' ? 'Entra a «Ver vista» y espera' : s.modo + (s.destino && !s.quieto ? ' · a ' + s.destino + ', ' + s.dist + ' NM' : '') + (s.rate_ef < s.rate ? ' · 1x por ahora' : '');
    vu.querySelectorAll('[data-a=velocidad]').forEach(b => b.classList.toggle('on', +b.dataset.v === s.rate)); vu.querySelector('[data-a=pausa]').classList.toggle('on', s.pausado);
  }
  let ultimo = null;   // último /prueba/estado (lo usa el tutorial)
  function pedir(){
    fetch('/prueba/estado').then(r => r.json()).then(s => {
      ultimo = s; pintarVuelo(s);
      document.getElementById('prb-est').innerHTML = s.modo + (s.auto ? ' · auto' : '') + (s.pausado ? ' · PAUSA' : '')
        + (s.rate_ef < s.rate ? ' · 1x (anuncio)' : '')
        + '<br>' + s.alt.toLocaleString('es') + ' ft (' + s.agl.toLocaleString('es') + ' AGL) · ' + s.gs + ' kt · ' + s.vs + ' fpm'
        + '<br>' + (s.destino ? s.destino + ' a ' + s.dist + ' NM · ' : 'sin despacho · ') + s.hora + ' · cabina: ' + (s.fase_cabina || '—');
      document.querySelectorAll('#prb-toques button').forEach(b => b.classList.toggle('on', b.dataset.v === s.toque));
      document.querySelectorAll('#prb-rates button[data-a=rate]').forEach(b => b.classList.toggle('on', +b.dataset.v === s.rate));
      document.querySelector('#prb [data-a=pausa]').classList.toggle('on', s.pausado);
      document.querySelector('#prb [data-a=rodaje_rapido]').classList.toggle('on', s.rodaje_rapido);
      document.querySelector('#prb [data-a=v300]').classList.toggle('on', s.v300);
      document.querySelector('#prb [data-a=cinturones]').classList.toggle('on', !!s.cinturones);
      document.querySelector('#prb [data-a=obedece]').classList.toggle('on', s.obedece === false);
      document.querySelector('#prb [data-a=sync]').classList.toggle('on', s.sync);
    }).catch(() => {});
  }
  pedir(); setInterval(pedir, 1000);
  // Avisar al avión de prueba que suena un anuncio (cabHablando es de cabina.js)
  setInterval(() => {
    if (typeof cabHablando !== 'undefined' && cabHablando) {
      fetch('/prueba/accion', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({accion:'hablando', valor:1})}).catch(() => {});
    }
  }, 1000);

  // ------------------------------------------------------------------------
  // Tutorial: un vuelo normal contado paso a paso. Tarjetita en la esquina, al lado del
  // botón del modo (nada en el medio del mapa). Cada paso marca qué tocar y avanza solo
  // cuando lo hiciste o cuando el vuelo llegó a esa fase. Se guarda en localStorage
  // ('prb-tuto'), así sobrevive a recargar la página.
  // ------------------------------------------------------------------------
  const tcss = `
  #tuto{position:absolute;top:96px;right:16px;z-index:2300;width:290px;border-radius:16px;padding:12px 14px 12px;
    color:var(--text);font-size:13.5px;line-height:1.45;background:rgba(10,14,22,.86);
    -webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px);border:1px solid rgba(251,191,36,.45)}
  #tuto.hidden{display:none}
  #tuto .tu-n{font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--amber)}
  #tuto b.tu-t{display:block;font-size:15.5px;margin:3px 0 5px}
  #tuto .tu-pie{display:flex;justify-content:space-between;align-items:center;margin-top:10px;gap:8px}
  #tuto .tu-pie span{font-size:11.5px;opacity:.6}
  #tuto button{border:none;border-radius:10px;height:34px;padding:0 12px;font:600 13px inherit;font-family:inherit;cursor:pointer;
    color:var(--text);background:rgba(255,255,255,.1)}
  #tuto button.tu-ok{background:var(--amber);color:#1a1204}
  .tu-marca{outline:3px solid #fbbf24 !important;outline-offset:2px;animation:tuPulso 1.1s ease-in-out infinite}
  @keyframes tuPulso{50%{outline-color:rgba(251,191,36,.25)}}
  body.tu-con-aviso #aero-aviso{right:322px}`;
  const tst = document.createElement('style'); tst.textContent = tcss; document.head.appendChild(tst);

  const ORDEN = ['puerta','rodaje_salida','despegue','ascenso','crucero','descenso','aproximacion','aterrizaje','rodaje_llegada','llegada'];
  let faseMax = -1;          // fase más avanzada vista desde que arrancó el vuelo del tutorial
  let vuelosBase = null;     // vuelos en la hoja de servicio al empezar
  let vuelosAhora = null;
  let faseVieja = null;      // fase que quedó del vuelo anterior: no cuenta hasta que cambie
  // Pasajeros es el momento en vuelo (sin icono: se llega con Volver); Anuncios vive en Ajustes
  // El avión de prueba vive en Ajustes (dspPestana 'anuncios'), plegado en #aero-p-prueba
  const ICONO = { anuncios: 'ajustes', prueba: 'ajustes', viaje: 'viaje', hoja: 'hoja', carrera: 'carrera' };
  const pest = p => ICONO[p] ? '#aero-iconos [data-vista="' + ICONO[p] + '"]' : '#aero-volver';
  const abierto = () => typeof aeroAbierto === 'function' && aeroAbierto();
  const enPest = p => {
    if (p !== 'prueba') return abierto() && dspPestana === p;
    const sec = document.getElementById('aero-p-prueba');
    if (abierto() && dspPestana === 'anuncios' && sec && !sec.open) sec.open = true;   // el tutorial la despliega
    return abierto() && dspPestana === 'anuncios';
  };
  const conViaje = () => !!(dspDatos && dspDatos.estado && dspDatos.estado.viaje);
  const fase = n => faseMax >= ORDEN.indexOf(n);

  const PASOS = [
    { t: 'Un vuelo normal con el modo aerolínea',
      x: 'Te muestro cómo se usa en un día cualquiera, de principio a fin. Todo el modo vive en el avioncito de la esquina (el que está marcado). Tócalo.',
      marca: () => '#aero-btn', listo: abierto },
    { t: 'Prende los anuncios',
      x: 'Ve a <b>Ajustes</b> (el solcito de arriba) y toca el interruptor de <b>Anuncios de cabina</b> (viene prendido: si lo ves encendido, tócalo dos veces). Ese toque activa el sonido del iPad, que Safari pide.',
      marca: () => enPest('anuncios') ? '#btn-anuncios' : (abierto() ? pest('anuncios') : '#aero-btn'),
      listo: () => typeof cabPrendido !== 'undefined' && cabPrendido },
    { t: 'Pide tu viaje del día',
      x: 'Pestaña <b>Viaje</b>: elige la aerolínea, escribe el aeropuerto donde estás (por ejemplo <b>SKBO</b>) y toca <b>Asignar</b>. Te toca un viaje de 2 o 3 tramos con avión, librea y horarios, como en una aerolínea.',
      marca: () => enPest('viaje') ? '[data-acc="asignar"]' : (abierto() ? pest('viaje') : '#aero-btn'),
      listo: conViaje },
    { t: 'Prepara el avión',
      x: 'En un vuelo de verdad, ahora abres MSFS con el avión y la librea que dice la tarjeta, en el aeropuerto de salida. Con <b>Ruta</b> te dibuja el camino en el mapa.<br>Aquí no hay juego: el avión de prueba hace de MSFS.',
      boton: 'Entendido' },
    { t: 'Despega (de mentira)',
      x: 'En <b>Ajustes</b>, abajo, <b>Avión de prueba</b>: toca <b>16x</b> para que vaya rápido y después <b>▶ Volar el tramo del despacho</b>. Con el juego, esto lo harías tú volando.',
      marca: () => enPest('prueba') ? (ultimo && ultimo.rate < 16 ? '#prb-rates [data-v="16"]' : '#prb [data-a="auto"]') : (abierto() ? pest('prueba') : '#aero-btn'),
      listo: () => ultimo && ultimo.auto, alListo: () => { faseMax = 0; faseVieja = ultimo && ultimo.fase_cabina; } },
    { t: 'Embarque y rodaje',
      x: 'Cierra el panel con la <b>✕</b> y mira el mapa. En la puerta suena la bienvenida y, al rodar, la demostración de seguridad. Los subtítulos salen en el globito de arriba (tocarlo corta el anuncio).<br>Mientras suena un anuncio el avión va a 1x, para que no se adelante a la voz.',
      marca: () => abierto() ? '#aero-close' : null, listo: () => fase('ascenso') },
    { t: 'En el aire',
      x: 'Despegaste. A los 10.000 ft suena lo de los cinturones. El <b>puntito</b> del avioncito es el humor de los pasajeros: con el panel abierto ves la cabina y cómo van (si estás en otra sección, toca <b>‹</b>).',
      marca: () => enPest('pasajeros') ? null : (abierto() ? pest('pasajeros') : '#aero-btn'), listo: () => fase('crucero') },
    { t: 'Crucero',
      x: 'Ahora viene el servicio a bordo y el capitán cuenta por dónde van y a qué hora llegan.<br>Haz algo mal a propósito: en <b>Ajustes → Avión de prueba</b> toca <b>Turbulencia</b> o <b>Curva 50°</b> y mira en <b>Pasajeros</b> cómo se quejan.',
      marca: () => abierto() && !enPest('prueba') && !enPest('pasajeros') ? pest('prueba') : null, listo: () => fase('descenso') },
    { t: 'Descenso y aterrizaje',
      x: 'Anuncio de descenso, después el de aproximación, y el avión aterriza solo con el tipo de toque elegido en Avión de prueba (Suave por defecto). Los pasajeros califican ese aterrizaje.',
      listo: () => fase('llegada') },
    { t: 'En la puerta: la reseña',
      x: 'Llegaste. En el panel (momento Llegada) está la reseña del vuelo: estrellas, nota (D a S+) y por qué. Unos 45 segundos después de quedar quieto, la app guarda el vuelo.',
      marca: () => enPest('pasajeros') ? null : (abierto() ? pest('pasajeros') : '#aero-btn'),
      listo: () => vuelosBase !== null && vuelosAhora > vuelosBase },
    { t: 'Hoja de servicio',
      x: 'El vuelo quedó en tu <b>Hoja de servicio</b>: horas, puntualidad, racha y rango. El despacho ya te puso en el destino: el próximo tramo del viaje sale de ahí.<br>Eso es todo. Para repetir: Ajustes → Avión de prueba → ↺ Empezar de cero.',
      marca: () => enPest('hoja') ? null : (abierto() ? pest('hoja') : '#aero-btn'), boton: 'Terminar' },
  ];

  const card = document.createElement('div'); card.id = 'tuto'; card.className = 'hidden';
  document.body.appendChild(card);
  // Yendo directo a un menú no sale: en un navegador nuevo arrancaba solo, devolvía el avión a la puerta y tapaba lo que se iba a mostrar
  let paso = abre ? 'fin' : (() => { try { return localStorage.getItem('prb-tuto'); } catch (e) { return null; } })();
  const guardar = v => { try { localStorage.setItem('prb-tuto', String(v)); } catch (e) {} };

  function empezarDeCero() {
    // Lo que se haya tocado antes: anuncios, aerolínea elegida, viaje y avión de prueba
    ['cabina.anuncios', 'dsp-minutos', 'dsp-aerolinea'].forEach(k => { try { localStorage.removeItem(k); } catch (e) {} });
    guardar(0);
    const post = (u, b) => fetch(u, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(b || {})});
    Promise.all([post('/api/despacho/cancelar'), post('/prueba/accion', {accion:'reiniciar'})])
      .catch(() => {}).then(() => location.reload());
  }
  document.getElementById('prb-tuto-otra').onclick = empezarDeCero;
  if (paso === null) {   // primera vez en este navegador
    // Con un viaje ya pedido no se empieza de cero: abrir la prueba en otro navegador borraba el viaje firmado
    fetch('/api/despacho').then(r => r.ok ? r.json() : null).then(d => {
      if (d && d.estado && !d.estado.viaje) { empezarDeCero(); return; }
      if (d && d.estado) guardar('fin');
    }).catch(() => {});
    return;
  }
  paso = paso === 'fin' ? 'fin' : (+paso || 0);

  let marcado = null, pintado = null;
  function marcar(sel) {
    const el = sel ? document.querySelector(sel) : null;
    if (el === marcado) return;
    if (marcado) marcado.classList.remove('tu-marca');
    marcado = el;
    if (el) el.classList.add('tu-marca');
  }
  function pintar() {
    if (paso === 'fin') { card.classList.add('hidden'); document.body.classList.remove('tu-con-aviso'); marcar(null); return; }
    const P = PASOS[paso];
    card.classList.remove('hidden'); document.body.classList.add('tu-con-aviso');
    if (pintado !== paso) {
      pintado = paso;
      card.innerHTML = '<div class="tu-n">Tutorial · paso ' + (paso + 1) + ' de ' + PASOS.length + '</div>'
        + '<b class="tu-t">' + P.t + '</b><div>' + P.x + '</div><div class="tu-pie">'
        + '<button data-tu="salir">Salir</button>'
        + (P.boton ? '<button class="tu-ok" data-tu="ok">' + P.boton + '</button>' : '<span>sigue solo cuando lo hagas</span>')
        + '</div>';
    }
    marcar(P.marca ? P.marca() : null);
  }
  function avanzar() {
    const P = PASOS[paso];
    if (P.alListo) P.alListo();
    paso = paso + 1 >= PASOS.length ? 'fin' : paso + 1;
    guardar(paso); pintar();
  }
  card.addEventListener('click', e => {
    const b = e.target.closest('[data-tu]'); if (!b) return;
    if (b.dataset.tu === 'salir') { paso = 'fin'; guardar('fin'); pintar(); }
    else avanzar();
  });
  function revisar() {
    if (ultimo && faseVieja !== null && ultimo.fase_cabina !== faseVieja) faseVieja = null;
    if (ultimo && faseMax >= 0 && faseVieja === null) {
      const i = ORDEN.indexOf(ultimo.fase_cabina);
      if (i > faseMax) faseMax = i;
    }
    if (paso !== 'fin') {
      const P = PASOS[paso];
      if (P.listo && P.listo()) avanzar(); else pintar();
    }
  }
  function pedirHoja() {
    fetch('/api/servicio').then(r => r.json()).then(h => {
      vuelosAhora = (h.totales && h.totales.vuelos) || 0;
      if (vuelosBase === null || paso === 0 || (typeof paso === 'number' && paso <= 4)) vuelosBase = vuelosAhora;
    }).catch(() => {});
  }
  // Si se recargó a mitad de vuelo, la fase ya vista cuenta
  if (typeof paso === 'number' && paso >= 5) faseMax = 0;
  pedirHoja(); setInterval(pedirHoja, 3000);
  pintar(); setInterval(revisar, 500);
})();
"""


# Marco de iPad para mirar la app desde el Simple Browser de VS Code (o cualquier ventana):
# la app adentro de un iframe del tamaño exacto del iPad horizontal, achicado para que
# entre. Así se ve siempre lo mismo que en el iPad, sin devtools. Solo en el modo de prueba.
IPAD_HTML = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>iPad · MSFS Live</title>
<style>
  html,body{margin:0;height:100%;background:#0b0f16;color:#cbd5e1;font:13px system-ui,sans-serif;overflow:hidden}
  #barra{height:38px;display:flex;align-items:center;gap:8px;padding:0 12px}
  #barra button{background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:8px;padding:5px 10px;cursor:pointer;font:inherit}
  #barra button.on{background:#fbbf24;color:#111;border-color:#fbbf24}
  #barra span{margin-left:auto;opacity:.6}
  #zona{position:absolute;top:38px;left:0;right:0;bottom:0}
  #ipad{position:absolute;left:50%;top:50%;transform-origin:0 0;border:0;border-radius:18px;
    box-shadow:0 0 0 10px #1f2937,0 20px 60px rgba(0,0,0,.6);background:#000}
</style></head><body>
<div id="barra">
  <button data-t="1180x820" class="on">iPad 1180×820</button>
  <button data-t="1180x760">Safari 1180×760</button>
  <button id="recargar">↻ Recargar</button>
  <span id="info"></span>
</div>
<div id="zona"><iframe id="ipad" src="/" allow="autoplay; microphone"></iframe></div>
<script>
  const f = document.getElementById('ipad'), zona = document.getElementById('zona');
  let w = 1180, h = 820;
  function ajustar() {
    const esc = Math.min((zona.clientWidth - 40) / w, (zona.clientHeight - 40) / h, 1);
    f.style.width = w + 'px'; f.style.height = h + 'px';
    f.style.transform = 'scale(' + esc + ') translate(-50%,-50%)';
    document.getElementById('info').textContent = w + '×' + h + ' al ' + Math.round(esc * 100) + '%';
  }
  document.querySelectorAll('[data-t]').forEach(b => b.onclick = () => {
    [w, h] = b.dataset.t.split('x').map(Number);
    document.querySelectorAll('[data-t]').forEach(x => x.classList.toggle('on', x === b));
    try { localStorage.setItem('prb-ipad', b.dataset.t); } catch (e) {}
    ajustar();
  });
  document.getElementById('recargar').onclick = () => f.contentWindow.location.reload();
  try { const g = localStorage.getItem('prb-ipad'); const b = g && document.querySelector('[data-t="' + g + '"]'); if (b) b.click(); } catch (e) {}
  if (location.search) f.src = '/' + location.search;          // /ipad?abre=pasaporte
  addEventListener('resize', ajustar); ajustar();
</script></body></html>
"""


def instalar_rutas(avion):
    flask_app = appmod.app
    metar.observacion = lambda lat, lon: avion.metar()

    @flask_app.route("/prueba/estado")
    def prueba_estado():
        return jsonify(avion.estado())

    @flask_app.route("/prueba/accion", methods=["POST"])
    def prueba_accion():
        d = request.get_json(silent=True) or {}
        motivo = avion.accion(d.get("accion"), d.get("valor"))
        return jsonify({"ok": motivo is None, "motivo": motivo})

    @flask_app.route("/prueba/flota")
    def prueba_flota():
        por_tipo = {}
        for e in flota.leer(despacho.FLOTA_FILE)[0]:
            por_tipo.setdefault(e["tipo"], set()).add((e["aerolinea"], e["librea"]))
        orden = [t for t in flota.TIPOS if t in por_tipo] + sorted(set(por_tipo) - set(flota.TIPOS))
        return jsonify([{"tipo": t, "nombre": flota.TIPOS.get(t, {}).get("nombre") or t, "libreas": sorted(por_tipo[t])} for t in orden])

    @flask_app.before_request
    def alguien_mira():
        if request.path == "/api/ventanilla":
            avion.mirando(time.time())

    @flask_app.route("/ipad")
    def prueba_ipad():
        return Response(IPAD_HTML, mimetype="text/html")

    @flask_app.route("/prueba/panel.js")
    def prueba_panel():
        return Response(PANEL_JS, mimetype="application/javascript")

    @flask_app.after_request
    def meter_panel(resp):
        # Solo en la página del mapa: el panel va al final del body
        if request.path == "/" and resp.mimetype == "text/html":
            html = resp.get_data(as_text=True)
            # «¿Quién vuela hoy?» no sirve de nada probando (lo dijo el usuario, 2027-01-02): sigue el piloto que estaba.
            # Se cambia igual en la pestaña Carrera
            html = html.replace('<div id="perfil-picker">', '<div id="perfil-picker" class="hidden">')
            resp.set_data(html.replace("</body>", '<script src="/prueba/panel.js"></script>\n</body>'))
        return resp


def ip_local():
    """IP local de la PC en la LAN (para mostrar la URL del iPad); fallback 192.168.1.14."""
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
    """Contexto SSL para el modo de prueba: HTTPS activo por defecto usando rutas absolutas
    desde Path(__file__) (priorizando data/prueba/cert.pem + key.pem de mkcert, con fallback
    a adhoc). Pasar --no-https, --http o MSFS_HTTPS=0 para arrancar en HTTP."""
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
    raiz = Path(__file__).resolve().parent.parent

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
    carpetas = [Path(cert_dir)] if cert_dir is not None else [raiz / "data" / "prueba", raiz / "data" / "certs"]
    for carpeta in carpetas:
        c_def, k_def = carpeta / "cert.pem", carpeta / "key.pem"
        if c_def.is_file() and k_def.is_file():
            return (str(c_def), str(k_def))
    return "adhoc"


def main():
    aislar_datos()
    if not archivos.tomar(PRUEBA_DIR):
        print("La prueba ya está abierta en otra ventana. Esta copia se cierra.", flush=True)
        sys.exit(1)
    appmod._cuadrar_piloto()
    sim = simfalso.SimFalso()

    def _crear_sm():
        sim.conexiones += 1
        return simfalso._SMFalso(sim)
    appmod.SIMCONNECT_AVAILABLE = True

    def hora(hh, mm, dia=None):              # el reloj de este avión, no el del juego
        zulu = (avion.local + 5 * 3600) % 86400
        avion.local = (avion.local + (int(hh) * 3600 + int(mm) * 60 - zulu) % 86400) % 86400
        return True
    appmod.set_sim_time = hora
    appmod.SimConnect = _crear_sm
    appmod.AircraftRequests = simfalso._AQFalso
    appmod.AircraftEvents = simfalso._EventosFalsos
    appmod.Request = simfalso._RequestFalso
    # El avión de prueba solo entiende los eventos estándar, aunque la librea diga PMDG o A320
    appmod.control.familia = lambda *_a: (appmod.control.Estandar, None)

    avion = AvionPrueba(sim)
    est = despacho.cargar()
    if despacho.viaje_activo(est):
        avion.tramo()
        if avion.origen:
            avion.colocar(avion.origen)
    avion.escribir()
    instalar_rutas(avion)

    flight_store.load_current_flight()
    appmod._retomar_repeticion()
    threading.Thread(target=navdata.load_navdata, daemon=True).start()
    threading.Thread(target=avion.bucle, daemon=True).start()
    threading.Thread(target=appmod.telemetry_loop, daemon=True).start()
    threading.Thread(target=cabina.bucle, args=(appmod.state, appmod.lock), daemon=True).start()
    threading.Thread(target=appmod._bucle_piloto, daemon=True).start()
    ssl_ctx = resolver_ssl(sys.argv[1:], os.environ)
    proto = "https" if ssl_ctx else "http"
    ip = ip_local()
    print("Prueba del modo aerolínea en %s://%s:5001 y %s://localhost:5001 (datos en data/prueba/)." % (proto, ip, proto), flush=True)
    if isinstance(ssl_ctx, tuple):
        print("HTTPS activo con certificado local: %s" % ssl_ctx[0], flush=True)
    elif ssl_ctx == "adhoc":
        print("HTTPS adhoc (respaldo sin cert.pem/key.pem): en Safari (iPad) acepta el certificado autofirmado.", flush=True)
    entrega.servir(appmod.app, "0.0.0.0", 5001, ssl_ctx)


if __name__ == "__main__":
    main()
