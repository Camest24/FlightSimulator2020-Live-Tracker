"""Radio y TV en vivo según por dónde vuela el avión (server/ondas.py). Nunca sale a internet."""
import pytest

import app as appmod
from server import cabina, ondas


def emisora(nombre, lat, lon, **k):
    return dict({"name": nombre, "url_resolved": "https://x.co/" + nombre, "codec": "MP3", "hls": 0, "geo_lat": lat, "geo_long": lon, "countrycode": "CO", "state": "Antioquia", "stationuuid": nombre, "tags": "salsa,pop,x"}, **k)


@pytest.fixture(autouse=True)
def limpio(monkeypatch):
    monkeypatch.setattr(ondas, "_cache", {})
    monkeypatch.setattr(cabina, "ciudades", lambda: [{"lat": 6.2, "lon": -75.6, "city": "Medellín", "country": "CO", "icao": "SKMD"}])


def pide(lat, lon, alt=35000):
    return appmod.app.test_client().get("/api/ondas?lat=%s&lon=%s&alt=%s" % (lat, lon, alt))


def test_entre_mas_alto_mas_lejos_se_oye(monkeypatch):
    monkeypatch.setattr(ondas, "_pedir", lambda *a: [emisora("Cerca", 6.2, -75.5), emisora("Lejos", 8.5, -75.5)])
    assert [r["titulo"] for r in pide(6.2, -75.6, 0).get_json()["radios"]] == ["Cerca"]
    assert [r["titulo"] for r in pide(6.2, -75.6).get_json()["radios"]] == ["Cerca", "Lejos"]


def test_solo_lo_que_la_pantalla_puede_tocar(monkeypatch):
    monkeypatch.setattr(ondas, "_pedir", lambda *a: [
        emisora("Buena", 6.2, -75.5), emisora("Buena ", 6.2, -75.5), emisora("SinS", 6.2, -75.5, url_resolved="http://x.co"), emisora("Ogg", 6.2, -75.5, codec="OGG"),
        emisora("Hls", 6.2, -75.5, hls=1), emisora("SinLugar", None, None), emisora("", 6.2, -75.5), "basura", None])
    assert [r["titulo"] for r in pide(6.2, -75.6).get_json()["radios"]] == ["Buena"]


def test_no_se_pregunta_otra_vez_por_la_misma_zona(monkeypatch):
    veces = []
    monkeypatch.setattr(ondas, "_pedir", lambda *a: veces.append(a) or [])
    for i in range(20):
        assert pide(6.01 + i * .01, -75.6).get_json()["radios"] == []
    assert len(veces) == 1


def test_sin_internet_lo_dice_y_lo_intenta_despues(monkeypatch):
    monkeypatch.setattr(ondas, "_pedir", lambda *a: None)
    d = pide(6.2, -75.6).get_json()
    assert d["radios"] is None and len(d["tv"]) == 6
    monkeypatch.setattr(ondas, "_pedir", lambda *a: [emisora("Cerca", 6.2, -75.5)])
    assert len(pide(6.2, -75.6).get_json()["radios"]) == 1


def test_la_tv_cambia_con_la_zona():
    def n(lat, lon):
        return [c["nombre"] for c in ondas.tv(lat, lon)]
    assert n(6.2, -75.6)[0] == "Noticias Caracol" and n(-34, -58)[0] == "TN" and n(48, 2)[0] == "FRANCE 24" and n(36, 139)[0] == "NHK World"
    for lat in range(-80, 81, 20):
        for lon in range(-180, 180, 30):
            l = ondas.tv(lat, lon)
            assert len(l) == 6 and len({c["id"] for c in l}) == 6


def test_se_pierde_mar_adentro_y_cerca_de_los_polos(monkeypatch):
    monkeypatch.setattr(ondas, "_pedir", lambda *a: [])
    assert pide(6.2, -75.6).get_json()["satelite"] is True
    d = pide(30, -40).get_json()
    assert d["satelite"] is False and d["ciudad"] is None
    assert not ondas.hay_satelite(82, 10)


def test_nombres_cortos_y_nada_mar_adentro(monkeypatch):
    assert ondas._nombre("Caracol Radio (Bogotá) - 100.9 FM / 810 AM - HJGL") == "Caracol Radio" and ondas._nombre("La FM Plus 96.9 - Medellín") == "La FM Plus 96.9"
    assert ondas._nombre("(X)") == "(X)" and ondas._nombre("Ñ - Radio") == "Ñ - Radio" and len(ondas._nombre("a" * 80)) == 30
    monkeypatch.setattr(ondas, "_pedir", lambda *a: [emisora("Perdida", 20, -40)])
    assert pide(20, -40).get_json()["radios"] == []


@pytest.mark.parametrize("lat,lon,alt", [("nan", 0, 0), (95, 0, 0), ("x", 0, 0), (0, 200, 0), (0, 0, "inf")])
def test_datos_malos(lat, lon, alt):
    assert pide(lat, lon, alt).status_code == 400
