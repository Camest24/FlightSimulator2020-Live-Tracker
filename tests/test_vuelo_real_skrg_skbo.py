"""El despegue SKRG → SKBO del 2026-12-31, tal como salió: la app abrió con la línea del Panamá-Medellín de la mañana, y el
juego juraba estar dentro de una nube y lloviendo con el avión parado en la pista. Las cifras son las de esa grabación."""
import pytest

import app as appmod
from server import cielo, core, flight_store, pasajeros
from simfalso import SimFalso
from volar import MENU, P, cerrar_y_abrir, guion, parado, volar

METAR = "SKRG 010100Z VRB02KT 9999 SCT010 18/17 Q1025"
PISTA = {"lat": 6.15328, "lon": -75.42307, "alt_real": 6986.0, "agl": 14.9, "on_ground": True, "en_nube": True, "precip": 4.0,
         "visibility_m": 4710.0, "qnh_mb": 1025.0, "wind_kt": 2.0}


def metar(raw=METAR):
    return cielo.leer_metar(raw, 7028, (6.16454, -75.4231))


# ---------------------------------------------------------------- Nubes y lluvia en la pista
def test_parado_en_la_pista_ni_nube_ni_lluvia():
    r = cielo.creible(PISTA, metar())
    assert r["en_nube"] is False and r["precip"] == 0
    assert PISTA["en_nube"] is True          # no toca lo que le pasan


def test_sin_informe_tampoco_hay_nube_en_la_pista():
    assert cielo.creible(PISTA)["en_nube"] is False


def test_la_capa_nunca_queda_a_la_altura_de_la_pista():
    """Rodando y subiendo con «dentro de nube» todo el rato: antes la base de la nube quedaba en la pista."""
    c = cielo.Cielo()
    for i in range(60):
        alt = 6986 + max(0, i - 20) * 60
        r = c.paso(dict(PISTA, lat=6.15 + i * .002, alt_real=alt, agl=alt - 6971, on_ground=i < 20), metar())
        assert r["base"] >= 7400, (i, r)


def test_al_llegar_a_la_base_del_informe_si_entra_a_la_nube():
    assert cielo.creible(dict(PISTA, alt_real=8368.8, agl=1345, on_ground=False), metar())["en_nube"] is True
    assert cielo.creible(dict(PISTA, alt_real=7352.0, agl=327, on_ground=False), metar())["en_nube"] is False


@pytest.mark.parametrize("raw", ["SKRG 010100Z 00000KT 0200 FG VV001 12/12 Q1025", "SKRG 010100Z 00000KT 0400 FG OVC001 12/12 Q1025"])
def test_con_niebla_de_verdad_si_se_le_cree(raw):
    assert cielo.creible(PISTA, metar(raw))["en_nube"] is True
    assert cielo.creible(dict(PISTA, visibility_m=300.0))["en_nube"] is True


@pytest.mark.parametrize("tiempo,moja", [("-RA", 1), ("+TSRA", 1), ("VCSH", 1), ("-DZ", 1), ("SHRA", 1), ("SN", 1), ("VCTS", 1),
                                         ("BR", 0), ("HZ", 0), ("", 0), ("FG", 0)])
def test_la_lluvia_del_juego_vale_si_el_informe_la_trae(tiempo, moja):
    r = cielo.creible(PISTA, metar("SKRG 010100Z VRB02KT 6000 %s SCT010 18/17 Q1025" % tiempo))
    assert bool(int(r["precip"]) & 4) == bool(moja)


def test_lejos_arriba_o_con_otro_clima_manda_el_juego():
    for k in ({"agl": 9000.0, "alt_real": 16000.0, "on_ground": False}, {"qnh_mb": 1005.0}, {"lat": 7.5}):
        assert cielo.creible(dict(PISTA, **k), metar())["precip"] == 4.0


def test_los_pasajeros_no_dicen_que_llueve_si_el_informe_no_lo_trae():
    assert "lluvia_ligera" not in pasajeros.clasificar_clima({"precip": 4.0, "on_ground": True}, METAR)["etiquetas"]
    assert "lluvia_ligera" in pasajeros.clasificar_clima({"precip": 4.0, "on_ground": True})["etiquetas"]


def test_la_ventana_recibe_lo_corregido(cliente, monkeypatch, reloj):
    monkeypatch.setattr(appmod, "_cielo", cielo.Cielo())
    monkeypatch.setattr(appmod, "_metar_vista", {"t": reloj.t, "pos": (6.16, -75.42), "m": metar(), "va": True})
    core.state.update(PISTA, connected=True, sin_posicion=False)
    a = cliente.get("/api/ventanilla").get_json()["aire"]
    assert a["nube"] is False and a["precip"] == 0
    assert a["cielo"]["base"] == 8028 and a["cielo"]["raw"] == METAR


# ---------------------------------------------------------------- La línea del vuelo anterior
def _mañana(monkeypatch, reloj):
    volar(monkeypatch, reloj, guion("SKBQ", "SKRG"))
    assert appmod.vuelo_archivado and len(core.route) > 50


def _limpio():
    return len(core.route) < 3 and core.state["distance_nm"] < 1 and core.state["elapsed_min"] < 2 and core.state["despegue"] is None


def test_horas_despues_la_linea_vieja_no_sale(monkeypatch, reloj):
    _mañana(monkeypatch, reloj)
    cerrar_y_abrir(cerrando=True)
    reloj.avanzar(7 * 3600)
    volar(monkeypatch, reloj, parado("SKRG", 10))
    assert _limpio() and not appmod.vuelo_archivado


def test_recien_aterrizado_la_linea_se_queda_para_mirarla(monkeypatch, reloj):
    _mañana(monkeypatch, reloj)
    cerrar_y_abrir(cerrando=True)
    reloj.avanzar(120)
    volar(monkeypatch, reloj, parado("SKRG", 10))
    assert len(core.route) > 50 and appmod.vuelo_archivado


def test_cargar_otro_vuelo_desde_el_menu_quita_la_linea_sin_esperar_al_despegue(monkeypatch, reloj):
    _mañana(monkeypatch, reloj)
    volar(monkeypatch, reloj, [MENU] * 10 + parado("SKRG", 10))
    assert _limpio()
    # Y el vuelo que sigue se guarda entero
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    hist = flight_store.read_history()
    assert len(hist) == 2
    traza = [p for t in flight_store.leer_traza(hist[-1]["id"])["tramos"] for p in t]
    assert abs(traza[0][0] - P["SKRG"][0]) < .1 and abs(traza[-1][0] - P["SKBO"][0]) < .1


def test_cargar_otro_avion_tambien_la_quita(monkeypatch, reloj):
    _mañana(monkeypatch, reloj)
    sim = SimFalso()
    sim.v["TITLE"] = b"Airbus A330-900neo Avianca 2023"
    volar(monkeypatch, reloj, parado("SKRG", 10), sim=sim)
    assert _limpio()


def test_la_pagina_sabe_si_la_linea_es_de_un_vuelo_guardado(cliente, monkeypatch, reloj):
    _mañana(monkeypatch, reloj)
    assert cliente.get("/api/state").get_json()["rastro_guardado"] is True


# ---------------------------------------------------------------- El plan de MSFS que quedó de antes
def test_un_plan_que_sale_de_otro_aeropuerto_no_es_de_este_vuelo(monkeypatch):
    pln = {"ok": True, "departure": "MPTO", "destination": "SKRG", "dep_lat": 9.068, "dep_lon": -79.382}
    monkeypatch.setattr(appmod, "salida_pos", P["SKRG"])
    assert appmod._plan_de_este_vuelo(pln) is None
    monkeypatch.setattr(appmod, "salida_pos", (9.07, -79.38))
    assert appmod._plan_de_este_vuelo(pln) is pln
    monkeypatch.setattr(appmod, "salida_pos", None)          # la app se abrió en pleno vuelo: no hay con qué dudar
    assert appmod._plan_de_este_vuelo(pln) is pln
    assert appmod._plan_de_este_vuelo({"ok": False}) is None
