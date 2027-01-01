"""El árbol de prioridad de las cabinas y qué fotos se escogen (tools/fotos_cabina.py). Sin internet."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import fotos_cabina as f  # noqa: E402


def _vuelo(aero=None, avion="", minutos=60):
    return {"despacho": {"aerolinea": aero} if aero else None, "avion": avion, "flight_min": minutos}


def test_arbol_por_lo_que_se_vuela():
    vuelos = [_vuelo("avianca")] * 6 + [_vuelo(avion="PMDG 737-800 WINGO (HP-1715CMP)")] * 3 + [_vuelo("latam"), _vuelo()]
    libreas = [{"aerolinea": "lufthansa", "aerolinea_nombre": "Lufthansa", "librea": "L%d" % i} for i in range(6)]
    libreas += [{"aerolinea": "klm", "aerolinea_nombre": "KLM", "librea": "K"},
                {"aerolinea": "pmdg", "aerolinea_nombre": "PMDG", "librea": "de fabrica"}]
    a = f.arbol(vuelos, libreas)
    assert [(x["slug"], x["nivel"]) for x in a] == [("avianca", 1), ("wingo", 1), ("latam", 2), ("lufthansa", 2), ("klm", 3)]
    assert "NIVEL 1" in f.texto_arbol(a) and "Wingo" in f.texto_arbol(a)
    # Donde trabajas va arriba aunque todavía no la hayas volado
    assert f.arbol([], libreas, {"klm"})[0]["slug"] == "klm"


def test_elige_cabinas_y_no_otra_cosa():
    def foto(titulo, texto="", ancho=1024):
        return {"titulo": titulo, "texto": texto, "ancho": ancho, "url": titulo}
    r = f.elegir([foto("Lufthansa cockpit A320", "cabin"), foto("Swiss A319", "cabin seat"), foto("Lufthansa chica cabin", ancho=300),
                  foto("Lufthansa A380", "frankfurt"), foto("View from my seat", "lufthansa cabin"),
                  foto("Lufthansa Economy Class Cabin", "seats")], "Lufthansa")
    assert [x["titulo"] for x in r] == ["Lufthansa Economy Class Cabin", "View from my seat"]


def test_wingo_no_es_un_ala_y_dos_por_persona():
    def foto(titulo, texto="", autor="?"):
        return {"titulo": titulo, "texto": texto, "ancho": 1024, "url": titulo, "autor": autor}
    r = f.elegir([foto("Wingo cabin"), foto("Wingo seat, wing view"), foto("HP-1520", "wingo cabin seat cockpit"),
                  foto("Wingo seat 1", autor="a"), foto("Wingo seat 2", autor="a"), foto("Wingo seat 3", autor="a")], "Wingo")
    assert [x["titulo"] for x in r] == ["Wingo cabin", "Wingo seat 1", "Wingo seat 2"]


def test_una_fuente_agotada_no_frena_y_no_pisa_lo_del_usuario(tmp_path, monkeypatch):
    from PIL import Image

    def agotada(*a, **k):
        raise f.Agotado(9999)
    for x in ("_de_categoria", "_openverse", "_commons"):
        monkeypatch.setattr(f, x, agotada)
    monkeypatch.setattr(f, "SALIDA", str(tmp_path))
    monkeypatch.setattr(f, "_flickr", lambda n: [
        {"titulo": "Wingo cabin %d" % i, "texto": "", "ancho": 1024, "url": "u%d" % i, "autor": "?", "licencia": "?",
         "pagina": "http://p/%d" % i} for i in range(9)])
    muestra = tmp_path / "m.png"
    Image.new("RGB", (64, 40), "#2255aa").save(muestra)
    monkeypatch.setattr(f, "_pide", lambda url: muestra.read_bytes())
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    c = tmp_path / "wingo"
    c.mkdir()
    Image.new("RGB", (64, 40), "#ff0000").save(c / "1.jpg")
    mia = (c / "1.jpg").read_bytes()
    x = {"slug": "wingo", "nombre": "Wingo"}
    assert f.bajar(x) == "5 fotos"
    assert (c / "1.jpg").read_bytes() == mia and f.bajar(x) == "ya estaba"
    # La que se borra se cambia por otra distinta
    (c / "2.jpg").unlink()
    assert f.bajar(x) == "5 fotos"
    paginas = [l.split()[-1] for l in (c / "creditos.txt").read_text(encoding="utf-8").splitlines()]
    assert len(paginas) == 5 == len(set(paginas))
