"""Simulador falso para probar telemetry_loop() sin MSFS ni la librería SimConnect.

Cómo funciona:
  - `SimFalso` guarda los valores de las SimVars (con las MISMAS unidades que devuelve
    python-simconnect: rumbo y banqueo en radianes, velocidad en nudos, VS en ft/min...).
  - `correr_telemetria(sim, vueltas, al_avanzar)` reemplaza SimConnect/AircraftRequests en
    app.py por estos falsos y hace girar el bucle real `vueltas` veces. Entre vuelta y
    vuelta llama a `al_avanzar(sim, reloj)`, que es donde cada prueba "vuela" el avión.
  - El bucle es infinito: para cortarlo, el sleep falso lanza `Basta`, que hereda de
    BaseException para que el `except Exception` del bucle no la atrape.
"""
import ctypes
import math

import app as appmod


class Basta(BaseException):
    pass


VALORES_POR_DEFECTO = {
    "PLANE_LATITUDE": 6.1645, "PLANE_LONGITUDE": -75.4231,
    "INDICATED_ALTITUDE": 7031.0, "PLANE_HEADING_DEGREES_TRUE": 0.0, "PLANE_BANK_DEGREES": 0.0,
    "GROUND_VELOCITY": 0.0, "AIRSPEED_INDICATED": 0.0, "VERTICAL_SPEED": 0.0,
    "SIM_ON_GROUND": 1, "GEAR_CENTER_POSITION": 1.0,
    "ENGINE_TYPE": 1, "NUMBER_OF_ENGINES": 2, "TITLE": b"Airbus A320 Neo Avianca",
    "ATC_MODEL": b"A20N", "MAX_GROSS_WEIGHT": 174165.0, "AIRSPEED_MACH": 0.0,
    "SIMULATION_RATE": 1.0, "LOCAL_TIME": 36000.0, "ZULU_TIME": 54000.0,
    "ABSOLUTE_TIME": 63_000_000_000.0, "MAGVAR": 7.0,
    "GPS_IS_ACTIVE_FLIGHT_PLAN": 0,
    "LIGHT_LANDING": 0, "LIGHT_BEACON": 1, "LIGHT_STROBE": 0, "LIGHT_NAV": 1, "LIGHT_TAXI": 0,
    "FUEL_TOTAL_QUANTITY": 2000.0, "FUEL_TOTAL_CAPACITY": 6400.0,
    "ENG_FUEL_FLOW_GPH:1": 300.0, "ENG_FUEL_FLOW_GPH:2": 300.0,
}


class SimFalso:
    def __init__(self, **valores):
        self.v = dict(VALORES_POR_DEFECTO)
        self.v.update(valores)
        self.paused = False
        self.fallar = False          # True: cada lectura lanza una excepción (sim caído)
        self.escritos = []           # (variable, valor) que la app intentó escribir
        self.eventos = []            # eventos que la app disparó
        self.al_evento = None        # f(evento, valor): para un avión que obedece al copiloto
        self.conexiones = 0          # cuántas veces se creó SimConnect()
        self.atraso = False          # True: lo que se pide sin esperar llega en la vuelta siguiente, como en el juego
        self.vuelta = 0

    def leer(self, nombre):
        if self.fallar:
            raise OSError("SimConnect no responde")
        return self.v.get(nombre, self.v.get(nombre.replace(" ", "_")))

    # Ayudas para mover el avión en las pruebas
    def poner_rumbo(self, grados):
        self.v["PLANE_HEADING_DEGREES_TRUE"] = math.radians(grados)

    def mover_nm(self, nm, rumbo_grados):
        """Mueve el avión `nm` millas náuticas en el rumbo dado (aprox. plana, alcanza)."""
        la = self.v["PLANE_LATITUDE"]
        r = math.radians(rumbo_grados)
        self.v["PLANE_LATITUDE"] = la + (nm / 60.0) * math.cos(r)
        self.v["PLANE_LONGITUDE"] += (nm / 60.0) * math.sin(r) / max(0.2, math.cos(math.radians(la)))


class _SMFalso:
    def __init__(self, sim):
        self.sim = sim

    @property
    def paused(self):
        return self.sim.paused

    def request_data(self, req):
        req.pedir()

    # Órdenes del copiloto (_Mando en app.py): cualquier evento por nombre, con su valor
    def map_to_sim_event(self, nombre):
        return nombre.decode()

    def send_event(self, ev, dato=None):
        valor = 0 if dato is None else ctypes.c_long(dato.value).value
        self.sim.eventos.append((ev, valor))
        if self.sim.al_evento:
            self.sim.al_evento(ev, valor)
        return True


class _Pedido:
    """La respuesta de un pedido: la de ahora mismo o, con `sim.atraso`, la que había al pedirla."""
    dato, llega = None, None

    def pedir(self):
        self.dato, self.llega = self.sm.sim.leer(self.nombre), self.sm.sim.vuelta + 1

    @property
    def outData(self):
        sim = self.sm.sim
        if not sim.atraso:
            return sim.leer(self.nombre)
        return self.dato if self.llega is not None and sim.vuelta >= self.llega else None

    @outData.setter
    def outData(self, _v):
        pass

    def _deff_test(self):
        return True


class _RequestFalso(_Pedido):
    """Request de una variable que la librería no trae (L:... o SIMVARS_FUERA)."""
    def __init__(self, deff, sm, _time=0, _settable=False):
        self.nombre, self.sm = deff[0].decode(), sm

    @property
    def value(self):
        self.pedir()
        self.llega = self.sm.sim.vuelta      # se esperó: ya está
        return self.dato

    @value.setter
    def value(self, v):
        self.sm.sim.escritos.append((self.nombre, v))
        self.sm.sim.v[self.nombre] = v


class _ReqFalso(_Pedido):
    """Lo que devuelve aq.find(): _leer_sin_esperar() usa outData, _deff_test y sm."""
    def __init__(self, aq, nombre):
        self.aq, self.nombre, self.sm = aq, nombre, aq.sm

    @property
    def value(self):
        self.pedir()
        self.llega = self.sm.sim.vuelta      # se esperó: ya está
        return self.dato


class _AQFalso:
    def __init__(self, sm, _time=None, **_k):
        self.sm = sm
        self.sim = sm.sim
        self._reqs = {}

    def get(self, nombre):
        return self.sim.leer(nombre)

    def find(self, nombre):
        if nombre in appmod.SIMVARS_FUERA:
            return None                      # la librería no las trae: van por _fuera_de_lista
        if nombre not in self._reqs:
            self._reqs[nombre] = _ReqFalso(self, nombre)
        return self._reqs[nombre]

    def set(self, nombre, valor):
        self.sim.escritos.append((nombre, valor))
        return True


class _EventoFalso:
    def __init__(self, sim, nombre):
        self.sim, self.nombre = sim, nombre
        self.event = "ev-" + nombre
        self.deff = nombre
        self.sm = self

    def __call__(self, valor=None):
        self.sim.eventos.append((self.nombre, valor))

    # trigger_event() usa ev.sm.map_to_sim_event / ev.sm.send_event
    def map_to_sim_event(self, deff):
        return "ev-" + deff

    def send_event(self, ev):
        self.sim.eventos.append((self.nombre, None))
        if self.sim.al_evento:
            self.sim.al_evento(self.nombre, 0)
        return True


class _EventosFalsos:
    def __init__(self, sm):
        self.sm = sm
        self.sim = sm.sim

    def find(self, nombre):
        return _EventoFalso(self.sim, nombre)


def instalar(monkeypatch, sim):
    """Pone el simulador falso en app.py (SimConnect, AircraftRequests, AircraftEvents)."""
    def _crear_sm():
        sim.conexiones += 1
        return _SMFalso(sim)
    monkeypatch.setattr(appmod, "SIMCONNECT_AVAILABLE", True)
    monkeypatch.setattr(appmod, "SimConnect", _crear_sm, raising=False)
    monkeypatch.setattr(appmod, "AircraftRequests", _AQFalso, raising=False)
    monkeypatch.setattr(appmod, "AircraftEvents", _EventosFalsos, raising=False)
    monkeypatch.setattr(appmod, "Request", _RequestFalso, raising=False)


def conectar_sin_bucle(monkeypatch, sim):
    """Deja sim_aq / sim_events apuntando al sim falso, sin correr el bucle (para probar
    teleport, hora, luces...)."""
    instalar(monkeypatch, sim)
    sm = _SMFalso(sim)
    monkeypatch.setattr(appmod, "sim_aq", _AQFalso(sm))
    monkeypatch.setattr(appmod, "sim_events", _EventosFalsos(sm))


def correr_telemetria(monkeypatch, reloj, sim, vueltas, al_avanzar=None):
    """Corre el telemetry_loop REAL `vueltas` veces contra el simulador falso.

    `al_avanzar(sim, reloj, vuelta)` se llama al final de cada vuelta (en el sleep), para
    que la prueba mueva el avión, cambie la hora, lo pause, etc.
    """
    instalar(monkeypatch, sim)
    cuenta = {"n": 0}

    def sleep_falso(s):
        reloj.avanzar(s)
        cuenta["n"] += 1
        sim.vuelta += 1
        if al_avanzar is not None:
            al_avanzar(sim, reloj, cuenta["n"])
        if cuenta["n"] >= vueltas:
            raise Basta()

    reloj.sleep = sleep_falso
    try:
        appmod.telemetry_loop()
    except Basta:
        pass
    return cuenta["n"]
