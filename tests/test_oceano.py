"""Cruzar un océano por lo directo (server/oceano.py): Toulouse-Bogotá salía con 1.300 millas de rodeo."""
import pytest

from server import oceano
from server.geo import _haversine_nm
from server.routing import _comprimir, _path_len

LFBO, SKBO, KLAX, RJAA = (43.63, 1.36), (4.70, -74.15), (33.94, -118.41), (35.76, 140.39)


@pytest.fixture
def mundo(monkeypatch):
    def poner(*aeropuertos):
        monkeypatch.setitem(oceano.NAV, "airports", [{"type": "large_airport", "lat": a, "lon": o} for a, o in aeropuertos])

    def aerovia(la1, lo1, la2, lo2):
        return [{"id": "A", "lat": la1, "lon": lo1, "via": None}, {"id": "B", "lat": la2, "lon": lo2, "via": "UN1"}]
    monkeypatch.setattr(oceano, "route_by_airways", aerovia)
    monkeypatch.setattr(oceano, "_awy_near", lambda la, lo, r: [(0.0, (la, lo))])
    monkeypatch.setattr(oceano, "_pos", lambda k: k)
    return poner


def _largo(a, r, b):
    return _path_len(*a, r, *b)


def test_toulouse_bogota_casi_directo_con_un_punto_cada_diez_grados(mundo):
    mundo(LFBO, SKBO, (42.0, -5.0), (37.0, -25.2), (13.0, -61.0), (9.0, -68.0))      # con las Azores en medio
    r = oceano.ruta(*LFBO, *SKBO)
    assert _largo(LFBO, r, SKBO) < _haversine_nm(*LFBO, *SKBO) * 1.03
    mar = [p for p in r if p.get("oceano")]
    lons = [p["lon"] for p in mar]
    assert {-20.0, -30.0, -40.0, -50.0} <= set(lons) and all(a - b == 10 for a, b in zip(lons, lons[1:]))
    assert all(p["id"].endswith("W") and p["lat"] == int(p["lat"]) for p in mar)
    assert r[-1]["id"] == "B" and r[len(r) - 2]["via"] is None                        # llega directo al primer punto de la red


def test_el_pacifico_cruza_la_linea_de_fecha(mundo):
    mundo(KLAX, RJAA)
    r = oceano.ruta(*KLAX, *RJAA)
    assert _largo(KLAX, r, RJAA) < _haversine_nm(*KLAX, *RJAA) * 1.03
    assert {p["id"][-1] for p in r if p.get("oceano")} == {"E", "W"}
    assert max(_haversine_nm(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(r, r[1:])) < 700


def test_sin_mar_o_corto_no_propone_nada(mundo):
    mundo(*[oceano._entre(LFBO, SKBO, i / 60.0) for i in range(61)])                      # aeropuertos todo el camino
    assert oceano.ruta(*LFBO, *SKBO) is None
    mundo(LFBO, SKBO)
    assert oceano.ruta(4.7, -74.1, 6.2, -75.4) is None
    mundo()
    assert oceano.ruta(*LFBO, *SKBO) is None


def test_al_resumir_la_lista_no_se_pierden_los_puntos_del_mar():
    pts = [{"id": "P%d" % i, "lat": 40, "lon": -i, "via": "UN1"} for i in range(60)]
    pts[20:24] = [{"id": "40N0%d0W" % i, "lat": 40, "lon": -i * 10, "via": None, "oceano": True} for i in range(2, 6)]
    assert len([p for p in _comprimir(pts, 4.7, -74.1) if p.get("oceano")]) == 4
