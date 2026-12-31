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


def test_la_mugre_no_cuenta_como_dibujo():
    assert s.pintado(np.full((8, 8, 3), 60, np.uint8)) == 0
    assert s.pintado(np.full((8, 8, 3), (6, 16, 64), np.uint8)) == 1  # el azul oscuro de Delta sí
