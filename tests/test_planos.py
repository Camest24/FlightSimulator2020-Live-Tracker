"""Aeropuertos planos en el paisaje de la vista de pasajero (server/planos.py)."""
import sqlite3

import pytest

import app as appmod
from server import planos
from server.navdata import NAV

CUADRO = (74, 123)           # el de Rionegro


def test_contorno():
    assert sorted(planos.contorno([(0, 0), (0, 2), (2, 0), (2, 2), (1, 1), (1, 0)])) == [(0, 0), (0, 2), (2, 0), (2, 2)]
    assert planos.contorno([(1, 1), (1, 1), (2, 2)]) == [(1, 1), (2, 2)]


def test_con_la_base_del_juego(datos_temporales):
    con = sqlite3.connect(str(datos_temporales / "little_navmap_msfs.sqlite"))
    con.executescript("""
      create table airport (airport_id, ident, laty, lonx, num_runways);
      create table runway (airport_id, altitude, length, primary_laty, primary_lonx, secondary_laty, secondary_lonx);
      create table parking (airport_id, laty, lonx);
      create table taxi_path (airport_id, start_laty, start_lonx);
      insert into airport values (1, 'SKRG', 6.16, -75.42, 1), (2, 'LEJOS', 40, -3, 1);
      insert into runway values (1, 6978, 11252, 6.149, -75.423, 6.180, -75.4232), (2, 100, 9000, 40, -3, 40.1, -3);
      insert into parking values (1, 6.17, -75.430);
      insert into taxi_path values (1, 6.16, -75.424);""")
    con.commit()
    con.close()
    r = appmod.app.test_client().get("/api/planos/%d/%d" % CUADRO).get_json()
    assert len(r) == 1 and r[0][0] == 6978
    assert [6.17, -75.43] in r[0][1] and len(r[0][1]) == 3          # la calle de rodaje queda adentro


def test_sin_la_base_van_las_pistas(monkeypatch):
    monkeypatch.setitem(NAV, "ready", True)
    monkeypatch.setitem(NAV, "airports", [
        {"lat": 6.16, "lon": -75.42, "elev_ft": "7025", "runways": [{"center": [6.165, -75.423], "len_m": 3400, "hdg": 0.0}]},
        {"lat": 6.2, "lon": -75.5, "elev_ft": "", "runways": [{"center": [6.2, -75.5], "len_m": 900, "hdg": 0.0}]}])
    r = planos.de_cuadro(*CUADRO)
    assert len(r) == 1 and r[0][0] == 7025
    assert r[0][1][1][0] - r[0][1][0][0] == pytest.approx(3400 / 111320, abs=1e-4)
    monkeypatch.setitem(NAV, "ready", False)
    assert appmod.app.test_client().get("/api/planos/74/123").status_code == 503


def test_planta_de_un_aeropuerto(datos_temporales):
    con = sqlite3.connect(str(datos_temporales / "little_navmap_msfs.sqlite"))
    con.executescript("""
      create table airport (airport_id, ident, laty, lonx);
      create table runway (airport_id, width, edge_light, primary_end_id, secondary_end_id, primary_laty, primary_lonx, secondary_laty, secondary_lonx);
      create table runway_end (runway_end_id, name, offset_threshold, app_light_system_type);
      create table apron (airport_id, surface, vertices);
      create table taxi_path (airport_id, type, width, start_type, start_laty, start_lonx, end_type, end_laty, end_lonx);
      create table parking (airport_id, type, radius, heading, laty, lonx);
      insert into airport values (1, 'SKRG', 6.16, -75.42);
      insert into runway values (1, 148, null, 1, 2, 6.15, -75.42, 6.17, -75.42);
      insert into runway_end values (1, '01', 100, 'ALSF2'), (2, '19', 0, null);
      insert into taxi_path values (1, 'T', 148, 'N', 6.16, -75.421, 'HSND', 6.16, -75.4205), (1, 'P', 39, 'N', 6.161, -75.421, 'P', 6.161, -75.422),
        (1, 'T', 148, 'N', 6.161, -75.421, 'N', 6.1605, -75.421), (1, 'V', 20, 'N', 6.1, -75.4, 'N', 6.2, -75.4);
      insert into parking values (1, 'GM', 72, 345, 6.161, -75.422), (1, 'FUEL', 30, 0, 6.16, -75.42);""")
    import struct
    con.execute("insert into apron values (1, 'CE', ?)", (struct.pack(">I6f", 3, -75.42, 6.16, -75.419, 6.16, -75.42, 6.161),))
    con.execute("insert into apron values (1, 'A', ?)", (b"\x00\x00\x00\x09roto",))
    con.commit()
    con.close()
    r = appmod.app.test_client().get("/api/planta/SKRG").get_json()
    p = r["pistas"][0]
    assert p["luz"] and p["cab"][0]["n"] == "01" and p["cab"][0]["corr"] == pytest.approx(30.5, abs=0.1)
    assert p["cab"][0]["p"][1] == pytest.approx(1113, abs=1) and p["w"] == pytest.approx(45.1, abs=0.1)      # el sur es positivo
    assert len(r["losas"]) == 1 and r["losas"][0][0] == 0 and len(r["losas"][0][1]) == 6
    assert [c[4:] for c in r["calles"]] == [[23.0, 2], [36.0, 0], [36.0, 0]]      # la plataforma va más ancha
    assert len(r["puestos"]) == 1 and r["puestos"][0][4] == 1
    assert appmod.app.test_client().get("/api/planta/NADA").status_code == 404
