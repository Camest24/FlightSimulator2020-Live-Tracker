"""Lo que se lee de la base de Little Navmap (server/lnm.py), con una base chiquita hecha aquí."""
import sqlite3

import pytest

from server import lnm, navdata

_LEG = ("is_missed int, type text, alt_descriptor text, fix_type text, fix_ident text, fix_laty real, fix_lonx real, altitude1 real,"
        " altitude2 real, speed_limit int, speed_limit_type text, turn_direction text, recommended_fix_laty real, recommended_fix_lonx real,"
        " fix_region text, fix_airport_ident text, recommended_fix_ident text, recommended_fix_region text")


def _leg(ident, la, lo, a1=0, desc="+", tipo="TF", a2=0, kt=None, perdida=0, ftipo="W", giro=None, centro=(None, None),
         sitio=("SK", None, None, None)):
    return (perdida, tipo, desc, ftipo, ident, la, lo, a1, a2, kt, None, giro) + centro + sitio


@pytest.fixture
def base(datos_temporales):
    con = sqlite3.connect(str(datos_temporales / "little_navmap_msfs.sqlite"))
    con.executescript("""
      create table airport(airport_id integer primary key, ident text, laty real, lonx real, mag_var real);
      create table waypoint(waypoint_id integer primary key, ident text, region text, airport_ident text, laty real, lonx real);
      create table ndb(ident text, region text, airport_ident text, laty real, lonx real);
      create table airway(from_waypoint_id int, to_waypoint_id int, from_laty real, from_lonx real, to_laty real, to_lonx real, airway_name text, direction text);
      create table vor(ident text, name text, laty real, lonx real, frequency int, dme_only int, type text, region text, airport_ident text);
      create table runway(airport_id int, primary_end_id int, secondary_end_id int, primary_laty real, primary_lonx real, secondary_laty real, secondary_lonx real, length real, width real);
      create table runway_end(runway_end_id integer primary key, name text, heading real);
      create table ils(loc_airport_ident text, loc_runway_name text, ident text, frequency int, loc_heading real, mag_var real);
      create table approach(approach_id integer primary key, airport_ident text, arinc_name text, type text, suffix text, fix_ident text, runway_name text);
      create table transition(transition_id integer primary key, approach_id int, fix_ident text);
      create table approach_leg(approach_leg_id integer primary key, approach_id int, %s);
      create table transition_leg(transition_leg_id integer primary key, transition_id int, %s);
      insert into airport values (1, 'SKRG', 6.16, -75.42, -7);
      insert into vor values ('MRN', 'MARINILLA', 6.18, -75.32, 113000, 0, 'H', 'SK', null), ('MRN', 'MORON', 37.18, -5.62, 115500, 1, 'H', 'LE', null), ('XXX', 'SOLO DME', 6, -75, 113000, 1, 'H', 'SK', null);
      insert into runway_end values (1, '01', 359.6), (2, '19', 179.6);
      insert into runway values (1, 1, 2, 6.149, -75.423, 6.180, -75.423, 11286, 148);
      insert into ils values ('SKRG', '01', 'IMDE', 110900, -1, -7);
      insert into approach values (1, 'SKRG', 'RW01', 'GPS', 'D', 'DABI1A', '01'), (2, 'SKRG', 'ALL', 'GPS', 'A', 'AKPE1C', null),
        (3, 'SKRG', 'I01-Z', 'ILS', 'Z', 'FI01', '01'), (4, 'SKRG', 'VORA', 'VOR', 'A', 'MRN', null), (5, 'SKRG', 'RW13B', 'GPS', 'D', 'PAR1', null);
      insert into transition values (1, 1, 'OPSAL'), (2, 3, 'RNG');
    """ % (_LEG, _LEG))
    con.executemany("insert into waypoint (waypoint_id, ident) values (?, ?)", [(i, "W%03d" % i) for i in range(1, 160)])
    con.executemany("insert into airway values (?,?,?,?,?,?,?,?)",
                    [(i, i + 1, i * .1, 0, (i + 1) * .1, 0, "UA1", "F" if i == 1 else "B" if i == 2 else "N") for i in range(1, 159)])

    def poner(tabla, dueno, legs):
        con.executemany("insert into %s values (null, %d, %s)" % (tabla, dueno, ",".join("?" * 18)), legs)
    poner("approach_leg", 1, [(0, "CA", "+", None, None, None, None, 7430, 0, None, None, None, None, None, None, None, None, None),
                              _leg("MRN", 6.18, -75.32, 11000), _leg("MRN", 6.18, -75.32, 12000, kt=185), _leg("DABID", 6.0, -75.81, 14000)])
    poner("transition_leg", 1, [_leg("DABID", 6.0, -75.81, 14000), _leg("OPSAL", 5.85, -76.22, 0, "A")])
    poner("approach_leg", 2, [_leg("AKPEK", 7.99, -75.82, 15000, "B", a2=12000)])
    poner("approach_leg", 3, [_leg("CI01", 5.9, -75.42, 11000, "A"), _leg("RW01", 6.149, -75.423, ftipo="R"), _leg("MRN", 6.18, -75.32, 9000, perdida=1)])
    poner("transition_leg", 2, [_leg("RNG", 5.9, -75.2), _leg("CI01", 5.9, -75.42, 11000, "-", tipo="AF", giro="R", centro=(6.0, -75.31))])
    poner("approach_leg", 5, [_leg("PARAL", 6.5, -75.4)])
    # Como viene de verdad en la base de MSFS: el punto sin coordenadas
    con.execute("insert into approach values (6, 'SKRG', 'RW19', 'GPS', 'A', 'SOLO1A', '19')")
    con.executemany("insert into waypoint (ident, region, airport_ident, laty, lonx) values (?,?,?,?,?)",
                    [("CF19", "SK", "SKCL", 3.5, -76.4), ("CF19", "SK", "SKRG", 6.4, -75.4), ("LEJOS", "ZZ", None, -40, 100)])
    poner("approach_leg", 6, [_leg("MRN", None, None), _leg("CF19", None, None, 9000, sitio=("SK", "SKRG", None, None)),
                              _leg("LEJOS", None, None, sitio=("ZZ", None, None, None))])
    con.commit()
    con.close()


def test_sin_base_todo_sigue_como_antes(cliente):
    assert lnm.archivo() is None and lnm.marca() is None
    assert lnm.aerovias() == [] and lnm.vors() == [] and lnm.pistas() == {}
    assert cliente.get("/api/procedimientos?icao=SKRG").get_json() == {"ok": False, "falta": True}


def test_una_base_danada_no_rompe(cliente, datos_temporales):
    (datos_temporales / "little_navmap_msfs.sqlite").write_text("esto no es sqlite")
    assert cliente.get("/api/procedimientos?icao=SKRG").get_json() == {"ok": False, "falta": False}
    navdata.load_airways()
    assert navdata.AWY["fuente"] is None


def test_la_salida_trae_sus_puntos_en_orden_con_las_alturas_de_la_carta(cliente, base):
    d = cliente.get("/api/procedimientos?icao=skrg").get_json()
    assert d["ok"]
    sola, con, _par = [s for s in d["salidas"] if s["nombre"].startswith("DABID")] + [d["salidas"][-1]]
    assert (sola["nombre"], sola["pistas"]) == ("DABID 1A", ["01"]) and "trans" not in sola
    assert [(p["id"], p.get("min"), p.get("kt")) for p in sola["puntos"]] == [("MRN", 12000, 185), ("DABID", 14000, None)]
    assert con["trans"] == "OPSAL" and [p["id"] for p in con["puntos"]] == ["MRN", "DABID", "OPSAL"]
    assert "min" not in con["puntos"][-1] and "max" not in con["puntos"][-1]


def test_all_sirve_para_todas_y_b_para_las_paralelas(base):
    d = lnm.procedimientos("SKRG")
    assert d["llegadas"][0]["pistas"] == [] and d["llegadas"][0]["nombre"] == "AKPEK 1C"
    assert (d["llegadas"][0]["puntos"][0]["min"], d["llegadas"][0]["puntos"][0]["max"]) == (12000, 15000)
    assert [s["pistas"] for s in d["salidas"] if s["nombre"] == "PAR 1"] == [["13L", "13R", "13C"]]


def test_la_aproximacion_no_trae_ni_la_pista_ni_la_frustrada_y_dice_el_ils(base):
    a = lnm.procedimientos("SKRG")["aproximaciones"]
    assert [x["nombre"] for x in a] == ["ILS Z 01"] * 2            # la VOR A es circular: no lleva a una pista
    assert [p["id"] for p in a[0]["puntos"]] == ["CI01"]
    assert a[0]["ils"] == {"id": "IMDE", "frec": "110.90", "curso": 6}


def test_un_arco_se_vuela_en_arco(base):
    ps = lnm.procedimientos("SKRG")["aproximaciones"][1]["puntos"]
    assert ps[0]["id"] == "RNG" and ps[-1]["id"] == "CI01" and len(ps) > 2 and {p["id"] for p in ps[1:-1]} == {"ARCO"}
    assert ps[-1]["min"] == ps[-1]["max"] == 11000
    r = navdata._haversine_nm(6.0, -75.31, ps[-1]["lat"], ps[-1]["lon"])
    assert all(abs(navdata._haversine_nm(6.0, -75.31, p["lat"], p["lon"]) - r) < .1 for p in ps[1:])


def test_un_aeropuerto_que_no_esta_en_el_juego(base):
    assert lnm.procedimientos("XXXX") is None


def test_las_aerovias_del_juego_mandan_y_respetan_el_sentido(base):
    navdata.load_airways()
    assert navdata.AWY["ready"] and navdata.AWY["fuente"] == "msfs"
    k = {v[0]: c for c, v in navdata.AWY["pos"].items()}
    va = lambda a, b: any(x[0] == k[b] for x in navdata.AWY["graph"].get(k[a], ()))
    assert va("W001", "W002") and not va("W002", "W001")
    assert va("W003", "W002") and not va("W002", "W003")
    assert va("W003", "W004") and va("W004", "W003")


def test_pistas_y_vor_son_los_del_juego(base):
    p = lnm.pistas()["SKRG"][0]
    assert (p["name"], p["len_m"], p["wid_m"]) == ("01/19", 3440, 45) and abs(p["center"][0] - 6.1645) < 1e-6 and p["hdg"] in (0.0, 360.0)
    assert lnm.vors() == [{"id": "MRN", "name": "Marinilla", "lat": 6.18, "lon": -75.32, "freq": "113.00"}]


def test_si_la_base_aparece_con_la_app_abierta_se_carga_sola(base, monkeypatch):
    hechas = []
    monkeypatch.setattr(navdata, "load_navdata", lambda: hechas.append(1))
    monkeypatch.setattr(navdata.threading, "Thread", lambda target, daemon: type("T", (), {"start": staticmethod(target)}))
    navdata.refrescar_msfs()
    assert hechas == []                      # todavía está arrancando: load_navdata ya la va a leer
    navdata.NAV["ready"] = True
    navdata.refrescar_msfs()
    assert hechas == [1] and navdata._MSFS["cargando"] is False
    navdata._MSFS["marca"] = lnm.marca()
    navdata.refrescar_msfs()
    assert hechas == [1]


def test_los_puntos_sin_coordenadas_se_buscan_por_region_y_aeropuerto(base):
    ps = [x for x in lnm.procedimientos("SKRG")["llegadas"] if x["pistas"] == ["19"]][0]["puntos"]
    assert [(p["id"], p["lat"], p["lon"]) for p in ps] == [("MRN", 6.18, -75.32), ("CF19", 6.4, -75.4)]


def test_un_ils_sin_rumbo_usa_el_de_la_pista(base, datos_temporales):
    con = sqlite3.connect(str(datos_temporales / "little_navmap_msfs.sqlite"))
    con.execute("update ils set loc_heading = 0, mag_var = 0")
    con.commit()
    con.close()
    assert lnm.procedimientos("SKRG")["aproximaciones"][0]["ils"]["curso"] == 7


def test_que_es_cada_punto_de_la_ruta(datos_temporales, monkeypatch):
    """Cada punto con su símbolo de carta: el que está ahí mismo, no su tocayo del otro lado del mundo."""
    con = sqlite3.connect(str(datos_temporales / "little_navmap_msfs.sqlite"))
    con.executescript("""
      create table airport(ident text, name text, laty real, lonx real);
      create table waypoint(ident text, laty real, lonx real, type text);
      create table ndb(ident text, name text, laty real, lonx real, frequency int);
      create table vor(ident text, name text, laty real, lonx real, frequency int, dme_only int, dme_lonx real, type text);
      insert into vor values ('RNG','RIONEGRO',5.98,-75.42,115100,0,-75.42,'H'), ('CTG','LEJOS',22.2,91.8,113000,0,null,'L'), ('CTG','CARTAGENA',10.2,-75.5,113400,0,null,'H'), ('ZZV','TAC',1,1,112000,0,1,'VTH');
      insert into ndb values ('SFX','SAN FELIX',5.3,-75.36,23400); insert into airport values ('SKBO','El Dorado',4.7,-74.14);
      insert into waypoint values ('RNG',5.98,-75.42,'V'), ('MUGOP',5.84,-75.05,'WN'), ('GEMLI',5.87,-75.42,'RNAV');""")
    con.commit()
    con.close()
    monkeypatch.setattr(lnm, "LUGARES", [str(datos_temporales / "little_navmap_msfs.sqlite")])
    r = lnm.que_son([("RNG", 5.98, -75.42), ("CTG", 10.2, -75.5), ("ZZV", 1, 1), ("SFX", 5.3, -75.36), ("SKBO", 4.7, -74.14),
                     ("MUGOP", 5.84, -75.05), ("GEMLI", 5.87, -75.42), ("MUGOP", 40, 2), ("NADA", 1, 1)])
    assert [x and x["tipo"] for x in r] == ["vordme", "vor", "vortac", "ndb", "aeropuerto", "fijo", "rnav", None, None]
    assert r[1]["nombre"] == "Cartagena" and r[0]["freq"] == "115.10" and r[3]["freq"] == "234"
