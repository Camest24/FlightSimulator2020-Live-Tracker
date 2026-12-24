"""Los botones del avión de prueba (tools/prueba_cabina.py): arrancar y saltar a cualquier momento del vuelo."""
import os
import sys

import pytest

import simfalso

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))


@pytest.fixture
def avion(monkeypatch):
    import prueba_cabina as pc
    pistas = {"SKRG": (6.1645, -75.4231, 7025.0, 1), "SKCL": (3.5432, -76.3816, 3162.0, 14)}

    def ap(icao):
        lat, lon, elev, p = pistas[icao]
        return {"icao": icao, "lat": lat, "lon": lon, "elev": elev, "pista": {"center": [lat, lon], "len_m": 3000, "hdg": p * 10.0}}
    monkeypatch.setattr(pc, "buscar_aeropuerto", ap)
    monkeypatch.setattr(pc.despacho, "cargar", lambda: {})
    return pc.AvionPrueba(simfalso.SimFalso())


def volar(a, hasta, tope):
    for t in range(tope * 4):
        a.paso(0.25)
        if hasta(a):
            return t / 4
    raise AssertionError("se quedó en %s a %s ft" % (a.modo, round(a.alt)))


def test_iniciar_vuelo_arranca_sin_viaje_y_llega_solo(avion):
    assert avion.accion("iniciar") is None and avion.destino["icao"] == "SKCL"
    assert volar(avion, lambda a: a.gs > 0, 60) < 20            # antes esperaba dos minutos quieto
    volar(avion, lambda a: a.modo == "crucero", 3000)
    volar(avion, lambda a: a.modo == "puerta", 6000)
    assert avion.en_tierra and avion.dist_destino() < 3


def test_ir_a_la_pista_espera_y_despega(avion):
    assert avion.accion("saltar", "pista") is None
    for _ in range(100):
        avion.paso(0.25)
    assert avion.gs == 0 and avion.estado()["en_pista"]
    avion.accion("iniciar")
    assert volar(avion, lambda a: not a.en_tierra, 90) < 60


@pytest.mark.parametrize("a, alto", [("vuelo", 8000), ("final", 2500)])
def test_ir_en_vuelo_y_a_aterrizar(avion, a, alto):
    avion.accion("pausa")
    assert avion.accion("saltar", a) is None
    assert not avion.pausado and not avion.en_tierra and avion.gs > 100 and avion.alt - avion.suelo() > alto
    volar(avion, lambda a: a.modo == "puerta", 6000)
    assert avion.dist_destino() < 3
    assert avion.accion("saltar", "luna")


def test_la_velocidad_elegida_manda_aunque_suene_un_anuncio(avion):
    avion.accion("hablando", 1)
    avion.accion("rate", 16)
    assert avion.rate_efectivo() == 1
    avion.accion("velocidad", 16)
    assert avion.rate_efectivo() == 16


def test_las_luces_se_prenden_solas_y_obedecen(avion):
    assert avion.luces() == {"LIGHT_LANDING": 0, "LIGHT_TAXI": 0, "LIGHT_STROBE": 0, "LIGHT_BEACON": 0, "LIGHT_NAV": 1}
    avion.accion("saltar", "final")
    assert avion.luces()["LIGHT_LANDING"] and avion.luces()["LIGHT_BEACON"]
    avion.sim.al_evento("LANDING_LIGHTS_TOGGLE", 0)
    avion.sim.al_evento("TOGGLE_TAXI_LIGHTS", 0)
    avion.escribir()
    assert avion.sim.v["LIGHT_LANDING"] == 0 and avion.sim.v["LIGHT_TAXI"] == 1
    avion.poner_modo("frenar")                 # otro momento: vuelven a ir solas
    assert avion.luces()["LIGHT_LANDING"] == 1
