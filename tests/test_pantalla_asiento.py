"""Lo que el servidor le da a la pantalla del asiento: Spotify, las ciudades por la ventana y la hora para el cielo."""
import io
import json
import urllib.error
import urllib.request

import pytest

import app as appmod
from server import spotify, ventanilla

L = "37i9dQZF1DX10zKzsJ2jva"


@pytest.fixture
def api():
    return appmod.app.test_client()


@pytest.mark.parametrize("enlace,cual", [
    ("https://open.spotify.com/playlist/%s?si=abc" % L, "playlist-" + L), ("https://open.spotify.com/intl-es/track/" + L, "track-" + L),
    ("mira https://open.spotify.com/album/%s jaja" % L, "album-" + L), ("spotify:playlist:" + L, "playlist-" + L), ("open.spotify.com/embed/show/" + L, "show-" + L),
    ("https://open.spotify.com/user/yo", None), ("https://malo.com/open.spotify.com/playlist/" + L, None), ("https://xopen.spotify.com/playlist/" + L, None),
    ("https://open.spotify.com/playlist/corto", None), ("hola", None), (None, None)])
def test_entiende_los_enlaces_de_spotify(enlace, cual):
    assert spotify.entender(enlace) == cual


def test_spotify_trae_unas_puestas_y_se_agregan_y_quitan(api, monkeypatch):
    pedidos = []

    def abrir(req, timeout=0):
        pedidos.append(req.full_url)
        if "scdn" in req.full_url:
            return io.BytesIO(b"foto")
        return io.BytesIO(json.dumps({"title": "Mi lista", "thumbnail_url": "https://i.scdn.co/image/x"}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    monkeypatch.setattr(spotify, "_portadas", {})
    assert len(api.get("/api/spotify").get_json()["lista"]) == len(spotify.DE_FABRICA)
    r = api.post("/api/spotify", json={"enlace": "https://open.spotify.com/album/" + L}).get_json()["lista"]
    assert r[0] == {"id": "album-" + L, "titulo": "Mi lista"} and len(r) == len(spotify.DE_FABRICA) + 1
    assert api.get("/api/spotify/album-%s.jpg" % L).data == b"foto" and api.get("/api/spotify/album-%s.jpg" % L).data == b"foto" and len(pedidos) == 3
    assert api.post("/api/spotify", json={"quitar": "album-" + L}).get_json()["lista"][0]["id"].startswith("playlist-")
    assert api.get("/api/spotify/otra-cosa.jpg").status_code == 404
    assert api.post("/api/spotify", json={"enlace": "hola"}).status_code == 400


def test_la_portada_solo_sale_de_spotify(monkeypatch):
    monkeypatch.setattr(spotify, "_portadas", {})
    monkeypatch.setattr(spotify, "_oembed", lambda c: {"thumbnail_url": "http://127.0.0.1/secreto"})
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("no debía pedirla"))
    assert spotify.portada("album-" + L) is None


def test_sin_internet_lo_dice(api, monkeypatch):
    def abrir(req, timeout=0):
        raise urllib.error.URLError("x")
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    r = api.post("/api/spotify", json={"enlace": "https://open.spotify.com/album/" + L})
    assert r.status_code == 400 and "conexión" in r.get_json()["motivo"]


def test_las_ciudades_por_la_ventana(api):
    def ap(n, lat, lon, tipo="medium_airport"):
        return {"icao": "X" + n[:3], "name": n, "city": n, "pais": "CO", "lat": lat, "lon": lon, "type": tipo}
    l = [ap("Norte", 6.0, -75.0), ap("Este", 5.0, -74.0, "large_airport"), ap("Este", 5.1, -74.0), ap("Lejos", 9.0, -75.0), ap("Encima", 5.0, -75.0)]
    r = ventanilla.lugares(l, 5.0, -75.0)
    assert [x["ciudad"] for x in r] == ["Este", "Norte"]
    assert abs(r[0]["hacia"] - 90) < 1 and (r[1]["hacia"] < 1 or r[1]["hacia"] > 359) and 105 < r[0]["km"] < 115
    assert len(ventanilla.lugares([ap("C%d" % i, 5 + i / 50, -75.2) for i in range(40)], 5.0, -75.0)) == 14
    assert api.get("/api/lugares?lat=5&lon=-75").get_json()["ok"] is True
    assert api.get("/api/lugares?lat=nan&lon=-75").status_code == 400 and api.get("/api/lugares").status_code == 400


def test_el_paquete_lleva_la_hora_del_cielo():
    est = {"connected": True, "lat": 5.0, "lon": -75.0, "zulu_time": 18000.0, "zulu_dia": 355}
    v = ventanilla.vuelo(est, {})
    assert v["zulu"] == 18000.0 and v["dia"] == 355
    assert ventanilla.vuelo({"connected": True, "lat": 5.0, "lon": -75.0}, {})["zulu"] is None
