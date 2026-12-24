"""Fotos del destino (server/destinos.py) y películas de la pantalla del asiento (server/cine.py)."""
import io
import json

import pytest
from PIL import Image

import app as appmod
from server import cine, destinos

POS = (9.07, -79.38)


def _jpg(gris):
    b = io.BytesIO()
    Image.new("RGB", (40, 30), (gris,) * 3).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def wiki(monkeypatch, tmp_path):
    """Wikimedia de mentira: una ciudad con dos fotos, la primera de noche."""
    monkeypatch.setattr(destinos, "CARPETA", str(tmp_path / "destinos"))
    destinos._fallo.clear()
    pedidos = []

    def pedir(url):
        pedidos.append(url)
        if "es.wikipedia" in url:
            return json.dumps({"query": {"pages": [
                {"title": "Panamá", "index": 1, "coordinates": [{"lat": 41.0, "lon": 2.0}]},
                {"title": "Ciudad de Panamá", "index": 2, "coordinates": [{"lat": 8.98, "lon": -79.52}],
                 "pageimage": "Noche.jpg", "pageprops": {"wikibase_item": "Q1"}}]}}).encode()
        if "wikidata" in url:
            return json.dumps({"entities": {"Q1": {"claims": {"P18": [
                {"mainsnak": {"datavalue": {"value": n}}} for n in ("Dia.jpg", "Bandera.jpg")]}}}}).encode()
        if "commons" in url:
            i = {"mime": "image/jpeg", "width": 2000, "height": 1300}
            m = {"Artist": {"value": "<a href='x'>Ana &amp; Luis</a>"}, "LicenseShortName": {"value": "CC BY 4.0"}}
            return json.dumps({"query": {"pages": [
                {"title": "File:" + n, "imageinfo": [dict(i, url="http://f/" + n, extmetadata=m)]}
                for n in ("Noche.jpg", "Dia.jpg")]}}).encode()
        return _jpg(5 if "Noche" in url else 180)

    monkeypatch.setattr(destinos, "_pedir", pedir)
    return pedidos


def test_la_ciudad_se_comprueba_por_distancia_y_la_foto_de_dia_va_primero(wiki, tmp_path):
    f = destinos.fotos("MPTO", "Ciudad de Panamá", POS)
    assert [x["autor"] for x in f] == ["Ana & Luis"] * 2 and f[0]["licencia"] == "CC BY 4.0"
    assert Image.open(tmp_path / "destinos" / "MPTO-0.jpg").convert("L").getpixel((5, 5)) > 100
    n = len(wiki)
    assert destinos.fotos("MPTO", "Ciudad de Panamá", POS) == f and len(wiki) == n      # guardadas: no se vuelven a pedir


def test_sin_internet_no_hay_foto_ni_se_insiste(monkeypatch, tmp_path):
    monkeypatch.setattr(destinos, "CARPETA", str(tmp_path / "d"))
    destinos._fallo.clear()
    n = []
    monkeypatch.setattr(destinos, "_pedir", lambda u: n.append(u) or (_ for _ in ()).throw(OSError()))
    assert destinos.fotos("SKBO", "Bogotá", (4.7, -74.1)) == [] and destinos.fotos("SKBO", "Bogotá", (4.7, -74.1)) == []
    assert len(n) == 1 and not (tmp_path / "d").exists()
    assert destinos.fotos("../x", "Bogotá", (4.7, -74.1)) == []


def test_el_cine_solo_sirve_lo_de_la_lista_y_respeta_el_rango(monkeypatch):
    class R:
        status, headers = 206, {"Content-Type": "video/mp4", "Content-Range": "bytes 0-3/9", "Set-Cookie": "x"}

        def __init__(self):
            self.l = [b"abcd", b""]

        def read(self, n):
            return self.l.pop(0)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    pedido = []
    monkeypatch.setattr(cine.urllib.request, "urlopen", lambda q, timeout: pedido.append(q) or R())
    c = appmod.app.test_client()
    r = c.get("/api/cine/bunny", headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.data == b"abcd" and "Set-Cookie" not in r.headers
    assert pedido[0].get_header("Range") == "bytes=0-3" and pedido[0].full_url.startswith("https://archive.org/download/")
    assert c.get("/api/cine/otra").status_code == 404 and len(pedido) == 1
    assert len(c.get("/api/cine").json["peliculas"]) == len(cine.PELICULAS)
