"""El cielo de la vista de pasajero (server/cielo.py): lo que se sabe de las nubes con lo que da el simulador."""
from types import SimpleNamespace

import app as appmod
from server import cielo, metar
from tests import simfalso

OVC = "SKRG 241200Z 09004KT 9999 BKN020 OVC030 18/14 Q1021 RMK A3016"


def est(alt, nube=False, lat=6.0, **k):
    return dict({"alt_real": alt, "lat": lat, "lon": -75.0, "en_nube": nube, "precip": 2, "agl": alt, "qnh_mb": 1021.4, "wind_kt": 5.0}, **k)


def test_metar_leido():
    m = cielo.leer_metar(OVC, 7000)
    assert (m["cubre"], m["base"], m["qnh"], m["viento"]) == (1.0, 10000, 1021.0, 4)
    assert cielo.leer_metar("KMIA 241200Z 09010KT 10SM CLR 25/20 A3001", 10)["cubre"] == 0
    assert abs(cielo.leer_metar("KMIA 241200Z 09010KT 10SM FEW020 25/20 A3001", 10)["qnh"] - 1016.3) < 0.1
    assert cielo.leer_metar("EHAM 241200Z 09010KT 0200 FG VV002 05/05 Q1001", 0)["base"] == 200
    assert cielo.leer_metar("SKRG 241200Z 18/14 Q1021", 0) is None and cielo.leer_metar(None, 0) is None


def test_sin_datos_no_inventa():
    c = cielo.Cielo()
    assert c.paso({}) is None and c.paso(est(5000)) is None
    assert c.paso(est(5000, None)) is None


def test_el_metar_solo_vale_si_el_juego_lleva_el_clima_real():
    m = cielo.leer_metar(OVC, 7000)
    assert cielo.Cielo().paso(est(7100, agl=100), m) == {"cubre": 1.0, "base": 10000, "techo": 14000, "fuente": "metar", "raw": OVC.split(" RMK")[0], "elev": 7000}
    assert cielo.Cielo().paso(est(7100, qnh_mb=1013.0), m) is None
    assert cielo.Cielo().paso(est(7100, qnh_mb=None), m) is None
    assert cielo.Cielo().paso(est(7100, agl=100, wind_kt=30.0), m) is None


def test_si_cruza_la_capa_del_metar_sin_tocarla_deja_de_creerle():
    c, m = cielo.Cielo(), cielo.leer_metar(OVC, 7000)
    for a in range(7000, 13000, 200):
        r = c.paso(est(a), m)
    assert r is None


def test_el_metar_crudo_solo_va_si_vale():
    # La vista saca de ahí qué nubes son: con un clima escogido a mano serían de mentira
    m = cielo.leer_metar(OVC.replace("9999", "9999 -RA"), 7000)
    r = cielo.Cielo().paso(est(7100, agl=100, precip=4), m)
    assert r["fuente"] == "juego" and r["raw"].startswith("SKRG") and r["elev"] == 7000
    assert "raw" not in cielo.Cielo().paso(est(7100, precip=4, qnh_mb=1000.0), m)


def test_una_nube_suelta_no_es_un_cielo_cubierto_y_una_capa_si():
    c = cielo.Cielo()
    for a in (5000, 5300, 5600):
        assert c.paso(est(a, True)) is None
    assert c.paso(est(5900)) is None
    for a in range(8000, 12000, 250):
        r = c.paso(est(a, True))
    assert r["cubre"] == 1.0 and r["base"] == 8000 and r["fuente"] == "juego"
    for a in range(12000, 20000, 500):
        r = c.paso(est(a))
    assert r == {"cubre": 1.0, "base": 8000, "techo": 11750, "fuente": "juego"}
    assert c.paso(est(20000, lat=6.4)) and c.paso(est(20000, lat=6.8)) and c.paso(est(20000, lat=7.2)) and c.paso(est(20000, lat=7.6)) is None


def test_vale_igual_a_x4():
    r = []
    for paso in (100, 400):              # a x4 cada lectura avanza cuatro veces más
        c = cielo.Cielo()
        for a in range(8000, 12001, paso):
            ult = c.paso(est(a, True))
        r.append(ult)
    assert r[0]["cubre"] == r[-1]["cubre"] == 1.0 and r[0]["base"] == r[-1]["base"]


def test_si_llueve_arriba_esta_cubierto():
    r = cielo.Cielo().paso(est(7000, precip=4.0))
    assert r["cubre"] == 1.0 and r["base"] > 7000 and r["fuente"] == "juego"
    assert cielo.Cielo().paso(est(7000, precip=8))["cubre"] == 1.0


def test_teletransporte_olvida():
    c = cielo.Cielo()
    for a in range(8000, 12000, 250):
        c.paso(est(a, True))
    assert c.paso(est(12000, lat=20.0)) is None


def test_llega_a_la_vista_y_el_metar_se_pide_solo_con_la_vista_abierta(monkeypatch, reloj):
    pedidos = []
    monkeypatch.setattr(metar, "observacion", lambda la, lo: pedidos.append(la) or {"raw": OVC, "elev_ft": 7000})
    monkeypatch.setattr(appmod, "_cielo", cielo.Cielo())
    monkeypatch.setattr(appmod, "_metar_vista", {"t": 0.0, "pos": None, "m": None, "va": False})
    monkeypatch.setattr(appmod, "threading", SimpleNamespace(Thread=lambda target, args=(), daemon=None: SimpleNamespace(start=lambda: target(*args))))
    sim = simfalso.SimFalso(PLANE_ALTITUDE=7100.0, PLANE_ALT_ABOVE_GROUND=5.0, AMBIENT_IN_CLOUD=0, SEA_LEVEL_PRESSURE=1021.0, AILERON_POSITION=0.5, TOTAL_WEIGHT=139332.0)
    simfalso.correr_telemetria(monkeypatch, reloj, sim, 6)
    c = appmod.app.test_client()
    d = c.get("/api/ventanilla").get_json()
    assert not pedidos and d["aire"]["cielo"] is None and d["aleron"] == 0.5 and d["peso"] == 0.8
    c.get("/api/ventanilla?cabina=1")
    d = c.get("/api/ventanilla?cabina=1").get_json()
    assert len(pedidos) == 1 and d["aire"]["cielo"]["cubre"] == 1.0
