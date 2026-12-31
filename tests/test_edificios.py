"""Los edificios de los aeropuertos, para la vista de pasajero (server/edificios.py). Sin internet: Overpass va fingido."""
import io
import json

import pytest

import app as appmod
from server import edificios

LAT, LON = 6.0, -75.0
PLANTA = {"lat": LAT, "lon": LON, "puestos": [[-300, 0, 0, 20, 1]],
          "pistas": [{"w": 45, "luz": True, "cab": [{"n": "01", "p": [0, 1000]}, {"n": "19", "p": [0, -1000]}]}]}


def _caja(x, z, w, h, **tags):
    """Un edificio rectangular con su esquina en (x, z) metros al este y al sur."""
    k = 111320 * 0.9945218953682733
    pts = [(x, z), (x + w / 2, z), (x + w, z), (x + w, z + h), (x, z + h), (x, z)]
    return {"type": "way", "tags": tags, "geometry": [{"lat": LAT - b / 111320, "lon": LON + a / k} for a, b in pts]}


@pytest.fixture
def overpass(monkeypatch):
    llamadas, sale = [], {"elements": []}

    def abrir(pedido, timeout=0):
        llamadas.append(pedido)
        if isinstance(sale.get("falla"), Exception):
            raise sale["falla"]
        return io.BytesIO(json.dumps(sale).encode())
    monkeypatch.setattr(edificios.urllib.request, "urlopen", abrir)
    monkeypatch.setattr(edificios.planos, "planta", lambda i: PLANTA if i == "SKRG" else None)
    return llamadas, sale


def test_ordena_y_deja_afuera_lo_que_no_va(overpass):
    e = [_caja(-500, 0, 120, 40, building="yes"), _caja(-400, 200, 90, 60, building="hangar", height="17 m"),
         _caja(-600, -300, 100, 50, aeroway="terminal", building="transportation", **{"building:levels": "3"}),
         _caja(-700, 0, 10, 10, building="house"), _caja(-20, 0, 60, 60, building="yes"),             # chica; sobre la pista
         _caja(-900, 0, 60, 60, building="construction"), _caja(-350, 90, 6, 6, aeroway="tower")]
    r = edificios.ordenar(e, PLANTA)
    assert [q[0] for q in r] == [edificios.TERMINAL, edificios.TORRE, edificios.HANGAR, edificios.GENERAL]
    assert r[0][1] == 13.8 and r[2][1] == 17
    assert len(r[0][2]) == 8                                    # el punto de la mitad de la pared sobra
    assert r[0][2][:2] == [pytest.approx(-600, abs=.2), pytest.approx(-300, abs=.2)]


def test_un_contorno_abierto_no_se_inventa():
    e = _caja(-500, 0, 120, 40, building="yes")
    e["geometry"].pop()
    assert edificios.ordenar([e], PLANTA) == []
    rel = {"type": "relation", "tags": {"building": "yes"}, "members": [
        {"role": "outer", "geometry": _caja(-500, 0, 120, 40)["geometry"]}, {"role": "inner", "geometry": _caja(-480, 10, 20, 20)["geometry"]}]}
    assert len(edificios.ordenar([rel], PLANTA)) == 1


def test_se_pide_una_sola_vez(overpass):
    llamadas, sale = overpass
    sale["elements"] = [_caja(-500, 0, 120, 40, building="yes")]
    c = appmod.app.test_client()
    assert len(c.get("/api/edificios/skrg").get_json()) == 1
    assert len(c.get("/api/edificios/SKRG").get_json()) == 1
    assert len(llamadas) == 1
    assert "@" not in str(llamadas[0].headers) and llamadas[0].headers["User-agent"] == "msfs-live-tracker"


def test_sin_internet_no_hay_edificios_ni_se_insiste(overpass):
    llamadas, sale = overpass
    sale["falla"] = OSError("sin red")
    c = appmod.app.test_client()
    assert c.get("/api/edificios/SKRG").status_code == 404
    assert c.get("/api/edificios/SKRG").status_code == 404
    assert len(llamadas) == len(edificios.SITIOS)
    assert c.get("/api/edificios/NADA").status_code == 404
    assert c.get("/api/edificios/..%2Fdespacho").status_code == 404


def test_una_respuesta_vacia_por_demora_no_se_guarda(overpass):
    _llamadas, sale = overpass
    sale["remark"] = "runtime error: Query timed out"
    assert edificios.de_aeropuerto("SKRG") is None
