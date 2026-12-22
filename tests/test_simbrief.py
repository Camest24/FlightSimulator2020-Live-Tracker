"""Plan de simBrief (server/simbrief.py): puntos para el mapa y dictado para el FMC. Nunca sale a internet."""
import io
import json
import urllib.error

import pytest

from server import lecciones, simbrief


def fijo(ident, via, sid=0, tipo="wpt"):
    return {"ident": ident, "type": tipo, "pos_lat": "5.5", "pos_long": "-74.9", "via_airway": via, "is_sid_star": str(sid)}


OFP = {"general": {"icao_airline": "AVA", "flight_number": "9361", "initial_altitude": "36000", "costindex": "20"},
       "params": {"airac": "2601"},
       "origin": {"icao_code": "SKRG", "plan_rwy": "19"},
       "destination": {"icao_code": "SKBO", "plan_rwy": "14L", "pos_lat": "4.70", "pos_long": "-74.14"},
       "navlog": {"fix": [fijo("MRN", "SID1A", 1), fijo("TOC", "W9", tipo="ltlg"), fijo("AAA", "W9"), fijo("BBB", "W9"),
                          fijo("CCC", "DCT"), fijo("DDD", "STAR2B", 1), fijo("SKBO", "STAR2B", 1, "apt")]}}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _abre(d):
    return lambda req, timeout: _Resp(json.dumps(d).encode())


@pytest.fixture(autouse=True)
def sin_clase():
    lecciones.actual.update(clave=None, paso=0)
    yield
    lecciones.actual.update(clave=None, paso=0)


def test_convertir():
    p = simbrief.convertir(OFP)
    assert [w["id"] for w in p["waypoints"]] == ["MRN", "AAA", "BBB", "CCC", "DDD"]
    assert (p["origen"], p["destino"], p["crucero_ft"], p["airac"]) == ("SKRG", "SKBO", 36000, "2601")


def test_dictado_agrupa_por_aerovia():
    haz = [x["haz"] for x in simbrief.dictado(simbrief.convertir(OFP))]
    assert haz[1] == "Altura de crucero: 360. Cost index: 20."
    assert haz[2:] == ["Salida de SKRG: pista 19, SID SID1A, hasta MRN.", "Aerovía W9 hasta BBB.", "Directo a CCC.",
                       "Llegada a SKBO: pista 14L, STAR STAR2B, desde DDD."]


@pytest.mark.parametrize("ofp", [{}, {"origin": [], "destination": []}, {"navlog": []}])
def test_plan_raro_avisa(ofp):
    with pytest.raises(simbrief.SimbriefError):
        simbrief.convertir(ofp)


def test_ruta_entera_y_el_copiloto_la_dicta(cliente, monkeypatch):
    monkeypatch.setattr(simbrief.urllib.request, "urlopen", _abre(OFP))
    di = lambda t: cliente.post("/api/copiloto", json={"texto": t}).get_json()  # noqa: E731
    assert "simBrief" in di("díctame la ruta")["texto"]            # todavía no hay plan
    assert di("trae mi plan de simbrief")["accion"] == "simbrief"
    assert cliente.post("/api/simbrief", json={}).status_code == 400
    d = cliente.post("/api/simbrief", json={"usuario": "piloto"}).get_json()
    assert d["ok"] and len(d["plan"]["waypoints"]) == 5
    assert cliente.get("/api/simbrief").get_json()["usuario"] == "piloto"
    assert "SKRG" in di("díctame la ruta")["texto"]
    d = di("paso 4")
    assert "W9 hasta BBB" in d["texto"] and "W, 9 hasta B, B, B" in d["voz"]


def test_si_falla_no_borra_el_plan_anterior(cliente, monkeypatch):
    simbrief.guardar("piloto", simbrief.convertir(OFP))

    def no_existe(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 400, "x", {}, None)
    monkeypatch.setattr(simbrief.urllib.request, "urlopen", no_existe)
    r = cliente.post("/api/simbrief", json={"usuario": "nadie"})
    assert r.status_code == 400 and "no encontró" in r.get_json()["motivo"]
    assert simbrief.leer()["usuario"] == "piloto"
