"""Alturas mínimas, esperas y sentido de las aerovías (lnm.seguridad), con dos bases chiquitas: la del juego y la de 2018."""
import io
import math
import os
import sqlite3
import struct
import urllib.error

import numpy as np
import pytest

from server import lnm, relieve, simbrief, tierra


def _geo(lat, lon, sectores, radio=25.0):
    """Como lo guarda Little Navmap: dibujo, cuántos sectores y, por cada uno, rumbo, altura, borde y letrero."""
    g = struct.pack(">H2f", 1, lon, lat) + bytes([len(sectores)])
    for de, ft in sectores:
        la, lo = lat + radio / 60 * math.cos(math.radians(de)), lon + radio / 60 * math.sin(math.radians(de)) / math.cos(math.radians(lat))
        g += struct.pack(">6f", (de + 180) % 360, ft, lo, la, lon, lat)
    return g


@pytest.fixture
def bases(tmp_path, monkeypatch):
    def crear(nombre, sql, filas):
        con = sqlite3.connect(tmp_path / nombre)
        con.executescript(sql)
        for t, f in filas:
            con.execute("insert into %s values (%s)" % (t, ",".join("?" * len(f))), f)
        con.commit()
        con.close()
    comun = """create table waypoint(waypoint_id int, ident text, region text, airport_ident text, laty real, lonx real);
               create table airway(airway_name text, from_waypoint_id int, to_waypoint_id int, from_laty real, from_lonx real, to_laty real, to_lonx real, direction text);"""
    w = [("waypoint", (1, "AAA", "SK", None, 6.0, -75.4)), ("waypoint", (2, "BBB", "SK", None, 5.0, -75.4)), ("waypoint", (3, "CCC", "SK", None, 4.0, -75.4))]
    crear("little_navmap_msfs.sqlite", comun + """
        create table airport(airport_id int, ident text, laty real, lonx real, mag_var real, altitude int);
        create table runway(airport_id int, primary_end_id int, secondary_end_id int, primary_laty real, primary_lonx real, secondary_laty real, secondary_lonx real);
        create table runway_end(runway_end_id int, name text); create table vor(ident text, region text, airport_ident text, laty real, lonx real);
        create table ndb(ident text, region text, airport_ident text, laty real, lonx real); create table approach(approach_id int, airport_ident text);
        create table approach_leg(approach_id int, type text, fix_ident text, fix_region text, course real, turn_direction text, time real, distance real, altitude1 real, speed_limit int);
        """, w + [("airport", (1, "SKRG", 6.16, -75.42, -8.0, 6996)), ("runway", (1, 1, 2, 6.15, -75.42, 6.17, -75.42)), ("runway_end", (1, "01")), ("runway_end", (2, "19")),
                  ("approach", (1, "SKRG")), ("approach_leg", (1, "HM", "AAA", "SK", 8.0, "L", 1.0, None, 9000, 230)), ("approach_leg", (1, "HM", "AAA", "SK", 8.0, "L", 1.0, None, 11000, 230)),
                  ("approach_leg", (1, "TF", "BBB", "SK", 8.0, None, None, 3, 9000, None)),
                  ("airway", ("W9", 2, 1, 5.0, -75.4, 6.0, -75.4, "\x00")), ("airway", ("W9", 2, 3, 5.0, -75.4, 4.0, -75.4, "\x00"))])
    crear("little_navmap_navigraph.sqlite", comun + """
        create table metadata(airac_cycle text);
        create table airport_msa(airport_ident text, nav_ident text, laty real, lonx real, radius real, geometry blob);
        create table holding(airport_ident text, nav_ident text, laty real, lonx real, course real, turn_direction text, leg_time real, leg_length real, minimum_altitude real, speed_limit int, mag_var real);
        """, w + [("metadata", ("1801",)), ("airport_msa", ("SKRG", "RNG", 6.0, -75.4, 25.0, _geo(6.0, -75.4, [(0, 12100), (90, 13100), (180, 12600), (270, 12800)]))),
                  ("airport_msa", ("SKRG", "01", 6.15, -75.42, 25.0, _geo(6.15, -75.42, [(0, 12000)]))),
                  ("holding", ("SKRG", "AAA", 6.0, -75.4, 200.0, "R", 1.0, None, 5000, 200, -8.0)), ("holding", ("SKRG", "GEMLI", 5.87, -75.42, 6.0, "L", 1.0, None, 12000, 230, -8.0)),
                  ("airway", ("W9", 1, 2, 6.0, -75.4, 5.0, -75.4, "F"))])
    monkeypatch.setattr(lnm, "LUGARES", [str(tmp_path / "little_navmap_msfs.sqlite")])
    monkeypatch.setattr(lnm, "por_tierra", lambda icao: {"sitio": (6.16, -75.42)} if icao == "SKRG" else None)
    tierra._memo.clear()
    yield tmp_path
    tierra._memo.clear()


def test_cada_sector_tiene_su_altura(bases, monkeypatch):
    monkeypatch.setattr(tierra, "_oficiales", lambda: {})
    s = tierra.seguridad("SKRG")
    assert s["elev"] == 6996 and [round(f[2]) % 360 for f in s["finales"]] == [0, 180]
    assert [tierra.minima(s, la, lo) for la, lo in ((6.2, -75.2), (5.8, -75.2), (5.8, -75.6), (6.2, -75.6))] == [12100, 13100, 12600, 12800]
    assert tierra.minima(s, 6.2, -75.2, "01") == 12000 and tierra.minima(s, 9, -75.4) is None


def test_la_espera_de_tu_juego_manda_sobre_la_de_2018(bases):
    a, g = tierra.seguridad("SKRG")["esperas"]
    assert (a["id"], a["rumbo"], a["cierto"], a["giro"], a["ft"], a["vieja"]) == ("AAA", 8, 0.0, "L", 11000, False)
    assert (g["id"], g["cierto"], g["vieja"]) == ("GEMLI", 358.0, True)
    s = tierra.seguridad("SKRG")
    assert tierra.decir_espera(g, s=s).endswith("Es dato de 2018.") and "2018" not in tierra.decir_espera(a, s=s)


def test_si_la_base_se_actualiza_el_anio_cambia_solo(bases, monkeypatch):
    monkeypatch.setattr(tierra, "_oficiales", lambda: {})
    antes = lnm.marca()
    assert "dato de 2018" in tierra.decir_minima("SKRG", "Medellín", 6.2, -75.2)
    p = bases / "little_navmap_navigraph.sqlite"
    con = sqlite3.connect(p)
    con.execute("update metadata set airac_cycle = '2613'")
    con.commit()
    con.close()
    os.utime(p, (1, 1))
    assert lnm.marca() != antes and "dato de 2026" in tierra.decir_minima("SKRG", "Medellín", 6.2, -75.2)


def test_sin_la_base_de_2018_no_hay_minimas_ni_se_rompe(bases):
    (bases / "little_navmap_navigraph.sqlite").unlink()
    s = lnm.seguridad("SKRG")
    assert s["msa"] == [] and [e["id"] for e in s["esperas"]] == ["AAA"]
    assert {f[7] for f in lnm.aerovias()} == {"N"}


def test_una_geometria_rara_no_inventa_alturas():
    assert lnm._sectores(b"\x00\x05abc", 6, -75) == [] and lnm._sectores(None, 6, -75) == []


def test_el_sentido_de_2018_se_aplica_al_mismo_tramo_dado_vuelta(bases):
    # En 2018 solo se volaba de AAA a BBB; el juego guarda el tramo al revés, así que desde BBB es solo de vuelta
    assert [f[7] for f in lnm.aerovias()] == ["B", "N"]


@pytest.mark.parametrize("giro,rumbo,como", [("R", 0, "directa"), ("R", 90, "directa"), ("R", 150, "gota"), ("R", 200, "paralela"), ("R", 280, "paralela"), ("R", 300, "directa"),
                                             ("L", 210, "gota"), ("L", 160, "paralela"), ("L", 60, "directa")])
def test_como_se_entra(giro, rumbo, como):
    assert tierra.entrada({"cierto": 0, "giro": giro}, rumbo) == como


@pytest.mark.parametrize("texto,que", [("cual es la altura minima aqui", "minima"), ("donde esperamos", "espera"), ("como entro en la espera", "espera"), ("dibuja la espera de gemli", "espera"),
                                       ("como va la espera de los pasajeros en conexion", None), ("que es una espera", None), ("cuanto falta", None)])
def test_que_pregunta(texto, que):
    assert tierra.que_pregunta(texto) == que


OFP = {"fuel": {"enroute_burn": "2205", "contingency": "110", "alternate_burn": "1000", "reserve": "1000", "plan_ramp": "4500"}, "params": {"units": "lbs", "time_generated": "1000"},
       "weights": {"est_zfw": "120000", "est_tow": "124000", "est_ldw": "122000", "pax_count": "150"}, "alternate": [{"icao_code": "skpe"}]}


def test_las_cuentas_de_simbrief_en_kilos():
    c = simbrief._cuentas(OFP)
    assert (c["viaje"], c["alterno"], c["pax"]) == (1000, "SKPE", 150)
    assert simbrief._cuentas(dict(OFP, fuel={})) is None and simbrief._cuentas({}) is None
    t = {"origen": "SKRG", "destino": "SKCL"}
    plan = {"origen": "SKRG", "destino": "SKCL", "cuentas": c}
    assert simbrief.cuentas_de(plan, t, 2000) == c
    assert simbrief.cuentas_de(plan, t, 1000 + 40 * 3600) is None                  # de otro día
    assert simbrief.cuentas_de(dict(plan, destino="SKBO"), t, 2000) is None and simbrief.cuentas_de(None, t) is None


def test_el_enlace_lleva_el_vuelo_llenado():
    t = {"vuelo": "AV 5034", "origen": "SKRG", "destino": "SKCL"}
    u = simbrief.enlace(t, "A20N", {"alterno": {"icao": "SKPE"}, "pax": 150})
    for x in ("orig=SKRG", "dest=SKCL", "type=A20N", "airline=AV", "fltnum=5034", "altn=SKPE", "pax=150", "units=KGS"):
        assert x in u
    assert "cargo=12.5" in simbrief.enlace(t, "A332", {"alterno": None, "carga_kg": 12500})


# ---- De dónde sale la altura: carta oficial, base de 2018 o la cuenta con las montañas ----
def test_la_carta_oficial_manda_sobre_la_de_2018(bases):
    s = tierra.seguridad("SKRG")
    assert s["msa_dato"] == "Carta oficial vigente en 2026" and [c["de"] for c in s["msa"]] == ["RNG"]
    # Las cifras de la carta ILS Z RWY 01 (AD 2 SKRG-109): al nordeste, sudeste, suroeste y noroeste del RNG
    assert [tierra.minima(s, la, lo) for la, lo in ((6.2, -75.2), (5.8, -75.2), (5.8, -75.6), (6.2, -75.6))] == [12100, 13100, 12600, 12800]
    assert "carta oficial, vigente en 2026" in tierra.decir_minima("SKRG", "Medellín", 6.2, -75.2)


def _terreno():
    e, n = np.meshgrid(np.arange(-32, 32.1, .25), np.arange(32, -32.1, -.25))
    pies = np.full(e.shape, 500.0)
    pies[np.hypot(e - 10, n - 10) < 1] = 9000      # un cerro al nordeste
    pies[np.hypot(e + 28, n) < 1] = 4000           # otro al oeste, a 28 millas: fuera del círculo, dentro del colchón
    return pies, np.hypot(e, n), np.degrees(np.arctan2(e, n)) % 360


def test_la_minima_calculada_pasa_los_cerros():
    ne, se, so, no = relieve.por_sector(*_terreno(), 25, [0, 90, 180, 270])
    assert (ne["cerro"], ne["ft"]) == (9000, 11000)
    assert (se["cerro"], se["ft"]) == (500, 1500)                              # tierra plana: solo 1.000
    assert (no["cerro"], no["ft"]) == (500, 6000) and so["ft"] == 6000          # el de afuera también cuenta
    assert relieve.por_sector(*_terreno(), 25, [0])[0]["ft"] == 11000


@pytest.fixture
def con_relieve(tmp_path, monkeypatch):
    monkeypatch.setattr(relieve, "ARCHIVO", str(tmp_path / "relieve.json"))
    monkeypatch.setattr(relieve, "_hechos", None)
    monkeypatch.setattr(relieve, "_en_curso", {})
    hilos = []
    monkeypatch.setattr(relieve.threading, "Thread", lambda target, args, daemon: type("H", (), {"start": lambda self: hilos.append(lambda: target(*args))})())
    return hilos


def test_sin_ninguna_carta_se_calcula_y_se_dice(bases, con_relieve, monkeypatch):
    (bases / "little_navmap_navigraph.sqlite").unlink()
    monkeypatch.setattr(tierra, "_oficiales", lambda: {})
    monkeypatch.setattr(relieve, "_zona", lambda *a: _terreno())
    s = tierra.seguridad("SKRG")
    assert s["calculando"] and s["msa"] == []          # mientras tanto, nada inventado
    assert tierra.decir_minima("SKRG", "Medellín", 6.2, -75.3) is None
    con_relieve[0]()
    s = tierra.seguridad("SKRG")
    assert not s["calculando"] and tierra.minima(s, 6.2, -75.3) == 11000
    t = tierra.decir_minima("SKRG", "Medellín", 6.2, -75.3)
    assert "no es de una carta" in t and "9.000" in t
    monkeypatch.setattr(relieve, "_hechos", None)       # queda guardado para la próxima vez
    assert tierra.minima(tierra.seguridad("SKRG"), 6.2, -75.3) == 11000 and len(con_relieve) == 1


def test_sin_internet_queda_la_cifra_de_la_carta(bases, con_relieve):
    s = tierra.seguridad("SKRG")
    con_relieve[0]()                                    # en las pruebas urlopen falla
    s = tierra.seguridad("SKRG")
    assert tierra.minima(s, 6.2, -75.2) == 12100 and "cerro" not in s["msa"][0]["sectores"][0]
    assert len(con_relieve) == 1                        # y no se insiste enseguida


def test_un_punto_danado_en_la_costa_no_es_un_cerro():
    a = np.array([[26, 131, -196, -748, -488, 59, 42], [32, 295, -524, -1899, -1246, 124, 75], [-3, -341, 705, 2454, 1617, 6, 6],
                  [-45, -1105, 2191, 7723, 5088, 13, 13], [-45, -1151, 2293, 3, 6, 9, -639]], dtype=float)      # Cartagena, tal como llega
    assert relieve._sin_picos(a).max() < 300
    sierra = np.array([[16148, 16276, 16496, 16742], [16683, 16742, 16870, 17057]], dtype=float)
    assert (relieve._sin_picos(sierra) == sierra).all()


def test_las_cartas_de_colombia_estan_bien_copiadas():
    of = tierra._oficiales()
    assert len(of) == 35
    for icao, a in of.items():
        for c in a["msa"]:
            des = [x["de"] for x in c["sectores"]]
            assert des == sorted(des) and len(set(des)) == len(des) and -13 <= c["lat"] <= 13, icao
            for x in c["sectores"]:
                assert 1500 <= x["ft"] <= 19500 and x["ft"] % 100 == 0, icao
                assert all(ft < x["ft"] and nm < c["nm"] for nm, ft in x.get("anillos", ())), icao


def test_cerca_de_la_radioayuda_la_carta_deja_bajar_mas():
    cali = {"msa": tierra._oficiales()["SKCL"]["msa"]}
    assert tierra.minima(cali, 3.40, -76.15) == 16000 and tierra.minima(cali, 3.40, -76.30) == 10600      # al este del CLO, a 15 y a 6 millas


def test_simbrief_acepta_el_numero_de_piloto_y_explica_si_no_lo_conoce():
    urls = []

    def abrir(req, timeout):
        urls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 400, "x", {}, io.BytesIO(b'{"fetch":{"status":"Error: Unknown UserID"}}'))
    for u in ("123456", "Juan Perez"):
        with pytest.raises(simbrief.SimbriefError, match="Pilot ID"):
            simbrief.pedir(u, abrir)
    assert "userid=123456" in urls[0] and "username=Juan%20Perez" in urls[1]
