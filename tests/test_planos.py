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
