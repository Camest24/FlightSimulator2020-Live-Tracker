"""Por dónde va pasando el avión (GET /api/lugar, para la pantalla de pasajero)."""
from server import cabina, navdata


def test_lugar(cliente, monkeypatch):
    monkeypatch.setitem(cabina._ciudades, "n", -1)
    navdata.NAV["airports"] = [{"icao": "SKCL", "city": "Cali", "name": "Bonilla", "type": "large_airport", "lat": 3.54, "lon": -76.38}]
    d = cliente.get("/api/lugar?lat=3.8&lon=-76.4").get_json()
    assert d["ok"] and d["ciudad"] == "Cali" and 14 < d["nm"] < 17
    assert cliente.get("/api/lugar?lat=10&lon=-60").get_json() == {"ok": False}
    assert cliente.get("/api/lugar?lat=x").status_code == 400
