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


def test_cambiar_de_avion(avion, monkeypatch, tmp_path):
    import prueba_cabina as pc
    f = tmp_path / "flota.txt"
    f.write_text("Satena | AT76 | ATR 72-600 Satena\nAvianca | B788 | Boeing 787-8 Avianca\n", encoding="utf-8")
    monkeypatch.setattr(pc.despacho, "FLOTA_FILE", str(f))
    assert avion.accion("avion", "AT76|ATR 72-600 Satena") is None
    avion.accion("saltar", "vuelo")
    avion.escribir()
    assert avion.sim.v["ATC_MODEL"] == b"AT76" and avion.alt <= 22000 and avion.gs < 300
    assert avion.estado()["avion"] == "ATR 72-600"
    assert avion.accion("avion", "A388|Inventado") and avion.icao_tipo == "AT76"
    assert avion.accion("avion", "") is None and avion.icao_tipo == "A20N"


def test_la_aerolinea_es_la_del_avion_elegido(avion, monkeypatch, tmp_path):
    """Con un viaje de Avianca, elegir el 737 de Copa en el botón dejaba la cabina en Avianca."""
    import prueba_cabina as pc
    from server import cabina
    f = tmp_path / "flota.txt"
    f.write_text("Copa Airlines | B738 | Boeing 737-800 Copa Airlines\n", encoding="utf-8")
    monkeypatch.setattr(pc.despacho, "FLOTA_FILE", str(f))
    est = {"viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N", "tramos": [{"vuelo": "AV123", "destino": "SKCL"}]}, "tramo": 0}
    copa = {"aircraft": "Boeing 737-800 Copa Airlines", "ac_icao": "B738"}
    assert cabina.contexto(copa, est)["slug"] == "avianca"         # en un vuelo de verdad manda el viaje
    avion.accion("avion", "B738|Boeing 737-800 Copa Airlines")
    c = cabina.contexto(copa, est)
    assert (c["slug"], c["vuelo"], c["destino_icao"]) == ("copa", None, "SKCL")
    avion.accion("avion", "")
    assert cabina.contexto(copa, est)["slug"] == "avianca"


def test_la_sorpresa_espera_a_que_mires_y_despues_sigue_el_vuelo(avion):
    assert avion.accion("sorpresa") is None and avion.modo == "crucero" and avion.alt >= 33000
    avion.revisar_sorpresa(100)
    assert avion.sorpresa == "lista"                            # nadie está mirando
    for t in range(100, 112):
        avion.mirando(t)
        avion.revisar_sorpresa(t)
    assert avion.sorpresa == "va" and avion.rate_efectivo() == 1
    peor = 0
    for _ in range(4 * 40):
        avion.abs += .25
        avion.paso(.25)
        peor = min(peor, avion.vs)
    assert peor < -9500 and avion.sorpresa is None and avion.alt > 25000 and abs(avion.vs) < 3000
    avion.accion("sorpresa"), avion.accion("sorpresa")
    assert avion.sorpresa is None                               # tocarlo otra vez lo cancela


def test_cambiar_de_avion_en_el_aire_espera_a_que_llegue_el_nuevo(avion, monkeypatch):
    """La cabina alcanzaba a dar otra vuelta con el avión viejo y el 787 quedaba con los asientos del A320 (2026-12-23)."""
    from server import cabina
    import app
    p = cabina._pasajeros
    avion.reembarca, avion.titulo = {"desde": None, "toco": False}, "Boeing 787-8 X"
    monkeypatch.setitem(app.state, "aircraft", "Airbus A320 Neo")
    for t in range(10):
        p.en_el_aire = True                                     # vuelta con el avión viejo
        avion.reembarcar(t)
        assert not p.en_el_aire and avion.reembarca
    monkeypatch.setitem(app.state, "aircraft", "Boeing 787-8 X")
    for t in range(10, 15):
        avion.reembarcar(t)
    assert avion.reembarca is None
    p.en_el_aire = True
    avion.reembarcar(16)
    assert p.en_el_aire


def test_saltar_a_la_final_guarda_el_vuelo_desde_su_origen(avion, monkeypatch):
    """El rastro empezaba en medio del campo: el tramo nunca quedaba hecho y los transbordos no se podían probar."""
    import prueba_cabina as pc
    guardados = []
    monkeypatch.setattr(pc.appmod, "_archivar_vuelo_terminado", lambda: guardados.append(avion.destino["icao"]))
    avion.accion("saltar", "final")
    pc.appmod.route[:] = [[avion.lat, avion.lon + i / 100, 5000] for i in range(5)]
    avion.coser_origen()
    avion.coser_origen()
    assert len(pc.appmod.route) == 6 and pc.appmod.route[0][:2] == [6.1645, -75.4231]
    assert not guardados
    volar(avion, lambda a: a.modo == "puerta", 6000)
    avion.accion("iniciar")                       # ya llegó: se guarda antes de armar el que sigue
    assert guardados == ["SKCL"]
    avion.accion("iniciar")
    avion.accion("saltar", "pista")
    pc.appmod.route[:] = [[1.0, 1.0, 0]] * 5
    avion.coser_origen()
    assert len(pc.appmod.route) == 5              # despegando de la pista no hace falta
