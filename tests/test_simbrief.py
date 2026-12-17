# SimBrief (Fase 5): el OFP se convierte en un viaje de un tramo con la ruta para el mapa.
# Nunca sale a internet: `abrir` es falso.
import io
import json
import urllib.error

import pytest

from server import cabina, despacho, perfiles, simbrief

OFP = {
    "fetch": {"status": "Success"},
    "general": {"icao_airline": "AVA", "flight_number": "9361", "initial_altitude": "36000",
                "route": "DCT ABL UL780 BOG", "route_distance": "1340"},
    "origin": {"icao_code": "SKBO"}, "destination": {"icao_code": "KMIA"},
    "aircraft": {"icaocode": "A320", "name": "A320-200"},
    "times": {"est_block": "13200"}, "weights": {"pax_count": "152"},
    "navlog": {"fix": [
        {"ident": "SKBO", "type": "apt", "pos_lat": "4.70", "pos_long": "-74.14"},
        {"ident": "ABL", "type": "vor", "pos_lat": "5.5", "pos_long": "-74.9"},
        {"ident": "TOC", "type": "ltlg", "pos_lat": "5.6", "pos_long": "-75.0"},
        {"ident": "BOGAL", "type": "wpt", "pos_lat": "12.0", "pos_long": "-77.5"},
        {"ident": "KMIA", "type": "apt", "pos_lat": "25.79", "pos_long": "-80.29"}]},
}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_convertir_el_ofp():
    p = simbrief.convertir(simbrief.pedir("piloto", abrir=lambda req, timeout: _Resp(json.dumps(OFP).encode())))
    assert (p["origen"], p["destino"], p["vuelo"], p["pax"], p["crucero_ft"]) == ("SKBO", "KMIA", "AVA 9361", 152, 36000)
    assert [w["id"] for w in p["waypoints"]] == ["ABL", "BOGAL"] and p["bloque_min"] == 220
    assert p["tipo"] == "A320"


def test_errores_claros():
    with pytest.raises(simbrief.SimbriefError, match="usuario"):
        simbrief.pedir("  ")

    def no_existe(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 400, "x", {}, None)
    with pytest.raises(simbrief.SimbriefError, match="no encontró"):
        simbrief.pedir("nadie", abrir=no_existe)

    def sin_red(req, timeout):
        raise urllib.error.URLError("x")
    with pytest.raises(simbrief.SimbriefError, match="internet"):
        simbrief.pedir("x", abrir=sin_red)
    with pytest.raises(simbrief.SimbriefError, match="origen"):
        simbrief.convertir({"general": {}})


def test_api_simbrief_arma_el_viaje_y_contrata(cliente, monkeypatch):
    monkeypatch.setattr(simbrief, "pedir", lambda u: OFP)
    r = cliente.post("/api/simbrief", json={"usuario": "piloto", "aerolinea": "avianca"}).get_json()
    assert r["ok"], r
    v = r["estado"]["viaje"]
    assert v["simbrief"] and v["tramos"][0]["vuelo"] == "AVA 9361" and v["tramos"][0]["pax"] == 152
    assert r["simbrief"]["destino"] == "KMIA" and len(r["simbrief"]["waypoints"]) == 2
    assert r["perfil"]["aerolinea"] == "avianca" and r["simbrief_usuario"] == "piloto"
    assert perfiles.activo(perfiles.cargar())["aerolinea"] == "avianca"
    # La cabina se llena con los 152 del plan
    est = despacho.cargar()
    cabina.procesar({"lat": 4.7, "lon": -74.14, "on_ground": True, "alt": 8300, "gs": 0}, 0.0, est)
    assert len(cabina._pasajeros.asientos) == 152
    # Sin aerolínea elegida y sin empleo: error claro
    perfiles.guardar(perfiles.renunciar(perfiles.cargar(), "h"))
    r = cliente.post("/api/simbrief", json={"usuario": "piloto"}).get_json()
    assert r["ok"] is False and "aerolínea" in r["motivo"]
