"""El dibujo de la punta del ala que traen las liveries (server/sharklets.py)."""
import json

import app as appmod
from server import sharklets


def _g(aero, n, titulo):
    return {"aerolinea": aero, "avion": "a320", "variante": n, "titulo": titulo,
            "archivos": {"izq": f"{aero}{n}i.png", "der": f"{aero}{n}d.png"}}


def test_sharklets(tmp_path, monkeypatch):
    monkeypatch.setattr(sharklets, "CARPETA", str(tmp_path))
    c = appmod.app.test_client()
    assert c.get("/api/sharklet/a320/viva_aerobus").get_json() == {}      # nadie corrió el .bat: sin error
    (tmp_path / "indice.json").write_text("{roto", encoding="utf-8")
    assert sharklets.de("a320", "viva_aerobus") == {}
    (tmp_path / "indice.json").write_text(json.dumps([_g("viva_aerobus", 1, "Verde"), _g("viva_aerobus", 2, "Roja")]), encoding="utf-8")
    assert sharklets.de("a320", "viva_aerobus")["izq"] == "viva_aerobus1i.png"
    assert sharklets.de("a320", "viva_aerobus", "Roja")["der"] == "viva_aerobus2d.png"   # la que está en el simulador
    assert sharklets.de("a330neo", "viva_aerobus") == {} and sharklets.de("a320", "avianca") == {}
    # El A330-300 y el neo se prestan el dibujo, y el 737 de punta partida trae el color de la aletica
    tap = {**_g("tap", 1, "x"), "avion": "a330neo"}
    copa = {**_g("copa_airlines", 1, "y"), "avion": "737", "cimitarra": "#cac8ca"}
    (tmp_path / "indice.json").write_text(json.dumps([tap, copa]), encoding="utf-8")
    assert sharklets.de("a330", "tap")["izq"] == "tap1i.png" and sharklets.de("a320", "tap") == {}
    assert sharklets.de("737", "copa_airlines")["cimitarra"] == "#cac8ca" and sharklets.de("a330", "tap")["cimitarra"] is None
    (tmp_path / "viva_aerobus1i.png").write_bytes(b"x")
    assert c.get("/api/sharklet/img/viva_aerobus1i.png").status_code == 200
    assert c.get("/api/sharklet/img/..%2Findice.png").status_code == 404
