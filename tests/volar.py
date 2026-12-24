"""Vuelos enteros por el telemetry_loop de verdad, para las pruebas que pasan de un vuelo al siguiente
o cierran la app en el medio (test_no_perder_vuelos.py). El simulador es el falso de simfalso.py."""
import copy

import app as appmod
from conftest import _GLOBALES_APP, _STATE_INICIAL
from server import cabina, core, despacho, flight_store
from server.geo import _haversine_nm
from simfalso import SimFalso, correr_telemetria

P = {"SKRG": (6.1645, -75.4231), "SKBO": (4.7016, -74.1469), "SKCL": (3.5432, -76.3816), "SKBQ": (10.8896, -74.7808)}
MENU = (None, None, 0, 1, 0, 1.0)


def jornada(*aeropuertos, **k):
    """Un viaje asignado de Avianca por esos aeropuertos, ya guardado."""
    tramos = [{"vuelo": "AV%d" % (i + 1), "origen": a, "destino": b, "nm": 150, "dist_nm": 150, "estado": "pendiente"}
              for i, (a, b) in enumerate(zip(aeropuertos, aeropuertos[1:]))]
    est = dict(despacho.estado_vacio(), aerolinea="avianca", posicion=aeropuertos[0], viaje={
        "aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N", "modo_jornada": "dia_normal", "tramos": tramos}, **k)
    despacho.guardar(est)
    return est


def parado(donde, segundos):
    return [(*P[donde], 0, 1, 0, 1.0)] * segundos


def guion(a, b, puerta=20, quieto=60, dt=5.0):
    """Pasos (lat, lon, gs, en tierra, vs, segundos) de un vuelo derecho de a hasta b."""
    (la, lo), (lb, lob) = P[a], P[b]
    n = int(_haversine_nm(la, lo, lb, lob) / (450 / 3600 * dt)) + 1
    aire = [(la + (lb - la) * i / n, lo + (lob - lo) * i / n, 450, 0, -200 if i > .9 * n else 100, dt) for i in range(1, n + 1)]
    return parado(a, puerta) + aire + [(lb, lob, 60, 1, 0, 1.0)] * 5 + parado(b, quieto)


def volar(monkeypatch, reloj, pasos, sim=None, cada=None):
    """Corre los pasos por el bucle real. `cada(sim, reloj, n)` cambia algo más en el paso n."""
    sim = sim or SimFalso()

    def poner(p):
        sim.v.update(PLANE_LATITUDE=p[0], PLANE_LONGITUDE=p[1], GROUND_VELOCITY=float(p[2]), SIM_ON_GROUND=p[3],
                     VERTICAL_SPEED=float(p[4]), INDICATED_ALTITUDE=7000.0 if p[3] else 20000.0)

    def avanzar(s, r, n):
        if n >= len(pasos):
            return
        r.avanzar(pasos[n][5])
        s.v["ABSOLUTE_TIME"] += pasos[n][5]
        s.v["LOCAL_TIME"] = (s.v["LOCAL_TIME"] + pasos[n][5]) % 86400
        poner(pasos[n])
        if cada:
            cada(s, r, n)
    poner(pasos[0])
    correr_telemetria(monkeypatch, reloj, sim, len(pasos), avanzar)
    return sim


def cerrar_y_abrir(cerrando=False):
    """La app se cierra y se abre otra vez. cerrando=True: la cerró MSFS al cerrarse; si no, se cortó de golpe."""
    if cerrando:
        appmod._guardar_al_cerrar()
    core.state.clear()
    core.state.update(copy.deepcopy(_STATE_INICIAL))
    core.route.clear()
    for nombre, valor in _GLOBALES_APP.items():
        if hasattr(appmod, nombre):
            setattr(appmod, nombre, valor)
    appmod.vs_en_el_aire.clear()
    appmod.toque.update(antes=None, pendiente=None, aire=None)
    flight_store.reanudado.clear()
    flight_store.ciclo.update(avion=None, extra_nm=0.0)
    cabina.reiniciar()
    flight_store.load_current_flight()


def viajes():
    """[(origen, destino)] del historial y el estado de los tramos del viaje."""
    v = despacho.cargar().get("viaje") or {}
    return [(h["from_icao"], h["to_icao"]) for h in flight_store.read_history()], [t["estado"] for t in v.get("tramos", [])]
