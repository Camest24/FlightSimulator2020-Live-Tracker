"""tools/sacar_sharklets.py: de qué aerolínea es cada livery y lectura de las texturas."""

import json
import struct

import numpy as np
import pytest

from tools import sacar_sharklets as s


@pytest.fixture(scope="module")
def tabla():
    with open(s.AEROLINEAS, encoding="utf-8") as f:
        return s.nombres(json.load(f))


@pytest.mark.parametrize("texto, icao, slug", [
    ("Airbus A320 Neo (FBW) Viva Neo", "", "viva_air"),
    ("CAFS_A320N_VivaAerobus", "", "viva_aerobus"),
    ("Airbus A320 Neo Sky Express Airlines", "", "sky_express"),
    ("Airbus A320 Neo Virgin America C", "VIR", "virgin_america"),  # no es Virgin Atlantic
    ("Airbus A320neo South African ZS-SZO", "THY", "south_african_airways"),  # el código miente
    ("sin nombre", "DAL", "delta_air_lines"),
    ("Airbus A320 Neo FlyByWire", "", None),
])
def test_aerolinea(tabla, texto, icao, slug):
    assert s.aerolinea((texto,), icao, tabla, {"DAL": "delta_air_lines"}) == slug


def _cabecera(lado, copias, tipo, bits=0, mascaras=(0, 0, 0)):
    c = bytearray(128)
    c[:4] = b"DDS "
    struct.pack_into("<7I", c, 4, 124, 0x1007, lado, lado, 0, 0, copias)
    struct.pack_into("<2I", c, 76, 32, 4 if tipo.strip(b"\0") else 0x40)
    c[84:88] = tipo
    struct.pack_into("<4I", c, 88, bits, *mascaras)
    struct.pack_into("<I", c, 108, 0x1000)
    return bytes(c)


def test_lee_la_copia_reducida(tmp_path):
    # Copia grande azul y reducida roja: tiene que salir la roja, que es la que cabe en ancho_max.
    azul, rojo = (struct.pack("<HHI", color, color, 0) for color in (0x001f, 0xf800))
    ruta = tmp_path / "a.dds"
    ruta.write_bytes(_cabecera(64, 2, b"DXT1") + azul * 256 + rojo * 64)
    im = s.leer_zona(str(ruta), (0, .5, .5, 1), 32)
    assert im.shape == (16, 16, 3) and (im == (255, 0, 0)).all()


def test_lee_sin_comprimir(tmp_path):
    a = np.zeros((16, 16, 4), np.uint8)
    a[8:] = (10, 20, 30, 255)  # en disco va azul, verde, rojo
    ruta = tmp_path / "b.dds"
    ruta.write_bytes(_cabecera(16, 1, b"\0\0\0\0", 32, (0xff0000, 0xff00, 0xff)) + a.tobytes())
    assert (s.leer_zona(str(ruta), (0, .5, 1, 1), 2048) == (30, 20, 10)).all()


def _livery(base, avion, textura, archivos, modelo="", extra=""):
    carpeta = base / "paquete" / "SimObjects" / "Airplanes" / avion
    (carpeta / f"Texture.{textura}").mkdir(parents=True)
    (carpeta / "aircraft.cfg").write_text(
        f"[FLTSIM.0]\ntitle={avion}\nmodel={modelo}\ntexture={textura}\n{extra}", encoding="utf-8")
    for a in archivos:
        (carpeta / f"Texture.{textura}" / a).write_bytes(b"x")


def test_recorrer_escoge_la_forma(tmp_path):
    cola = "PMDG_NG3_TAIL_ALBD.PNG.dds"
    _livery(tmp_path, "Copa", "CMP", [cola], "SSW")
    _livery(tmp_path, "Aerolineas", "ARG", [cola], "BW")
    _livery(tmp_path, "FAC", "FAC", [cola], "BBJBW")
    _livery(tmp_path, "Embraer", "klm", ["VCOL_EJ17X_WING_L.PNG.DDS", "VCOL_EJ17X_WING_R.PNG.DDS"])
    _livery(tmp_path, "Cojo", "xx", ["VCOL_EJ17X_WING_L.PNG.DDS"])          # falta un ala: no sirve
    suelta = tmp_path / "_respaldo" / "Texture.UA"                           # copia de respaldo: no es un avión
    suelta.mkdir(parents=True)
    (suelta / cola).write_bytes(b"x")
    liveries, _ = s.recorrer(str(tmp_path))
    hay = sorted((f, s.datos_livery(donde)[0]) for f, _, donde in liveries)
    assert hay == [("737bw", "Aerolineas"), ("737bw", "FAC"), ("737ssw", "Copa"), ("e170", "Embraer")]
    embraer = next(c for f, c, _ in liveries if f == "e170")
    assert embraer["izq"].endswith("_L.PNG.DDS") and embraer["der"].endswith("_R.PNG.DDS")


def test_textura_en_una_carpeta_comun(tmp_path):
    # El pack del A330-900 de Avianca guarda el sharklet en «AVA Base» y sus dos liveries lo nombran
    for v in ("AVA 2013", "AVA 2023"):
        _livery(tmp_path, v, "AVA", [])
        (tmp_path / "paquete" / "SimObjects" / "Airplanes" / v / "Texture.AVA" / "texture.CFG").write_text(
            "[fltsim]\nfallback.1=..\\..\\AVA Base\n", encoding="utf-8")
    base = tmp_path / "paquete" / "SimObjects" / "Airplanes" / "AVA Base"
    base.mkdir()
    (base / "A339_AIRFRAME_SHARKLET_ALBD.PNG.DDS").write_bytes(b"x")
    liveries, _ = s.recorrer(str(tmp_path))
    assert [(f, s.datos_livery(d)[0]) for f, _, d in liveries] == [("a330neo", "AVA 2013"), ("a330neo", "AVA 2023")]


def _molde(monkeypatch, varilla):
    """Punta de 1 x 1 parada (uv = lugar), con o sin una varilla fina que sale del borde de atrás."""
    def cuadro(y0, y1, z0, z1, u):
        a, b, c, d = (18., y0, z0), (18., y0, z1), (18., y1, z1), (18., y1, z0)
        return [(a, c, b), (a, d, c)], [[(u, 0)] * 3] * 2
    P, U = cuadro(0, 1, 0, 1, .2)
    if varilla:
        p, u = cuadro(.5, .51, -1, 0, .9)
        P, U = P + p, U + u
    monkeypatch.setattr(s, "_triangulos", lambda *a: (np.array(P, float), np.array(U, float)))
    return s.molde("x", s._forma("a320", "T", ("M",), 1, 0, 17), 1)


def test_la_varilla_no_raya_el_dibujo(monkeypatch):
    assert np.allclose(_molde(monkeypatch, False)[..., 0], .2)
    assert np.allclose(_molde(monkeypatch, True)[..., 0], .2)


def test_la_mugre_no_cuenta_como_dibujo():
    assert s.pintado(np.full((8, 8, 3), 60, np.uint8)) == 0
    assert s.pintado(np.full((8, 8, 3), (6, 16, 64), np.uint8)) == 1  # el azul oscuro de Delta sí
