"""La mezcla del motor de cada avión (tools/sonidos_avion.py). No necesita los addons: arma un paquete de mentira."""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import sonidos_avion as sa  # noqa: E402


def _curva(variable, que, puntos):
    return (struct.pack("<I", sa.hash_wwise("SIMVAR_" + variable)) + bytes([0, 0, que]) + struct.pack("<I", 77) + b"\x02"
            + struct.pack("<H", len(puntos)) + b"".join(struct.pack("<ffI", x, y, 4) for x, y in puntos))


def _sonido(num, alcance, curvas):
    nodo = bytes([0, 0, 0]) + struct.pack("<II", 0, 0) + bytes([0, 1, 0]) + struct.pack("<f", 0) + struct.pack("<I", alcance)
    return 2, struct.pack("<IBIIB", 1, 0, num, 0, 0) + nodo + b"".join(curvas)


def _alcance(metros):
    return 14, b"\x02" + struct.pack("<H", 2) + struct.pack("<ffI", 0, 0, 4) + struct.pack("<ffI", metros, -1, 4)


def test_solo_entra_lo_de_afuera_y_a_su_potencia():
    obj = {900001: _alcance(15), 900002: _alcance(2000),
           11: _sonido(501, 900001, [_curva("TURB_ENG_N1", 0, [(0, 0), (100, 0)])]),            # de cabina: nunca
           12: _sonido(502, 900002, [_curva("TURB_ENG_N1", 0, [(0, 0), (60, 0), (80, -1)])]),   # aproximando
           13: _sonido(503, 900002, [_curva("TURB_ENG_N1", 0, [(0, -1), (70, -1), (90, 0)]),    # despegando, y más aguda
                                     _curva("TURB_ENG_N1", 2, [(0, 0), (100, 1000)])]),
           14: _sonido(504, 900002, [_curva("AIRSPEED_TRUE", 0, [(0, 0), (400, 0)])])}          # el viento no es motor
    assert [x[0] for x in sa.receta(obj, sa.BAJA)] == [502]
    alta = sa.receta(obj, sa.ALTA)
    assert [x[0] for x in alta] == [503] and abs(alta[0][2] - 920) < 1


def test_correr_sube_el_tono_y_repetir_no_deja_hueco():
    t = np.arange(sa.HZ) / sa.HZ
    x = np.stack([np.sin(2 * np.pi * 440 * t)] * 2, 1)
    y = sa.correr(x, 2)
    f = np.abs(np.fft.rfft(y[:, 0])).argmax() * sa.HZ / len(y)
    assert abs(f - 880) < 4 and abs(len(y) * 2 - len(x)) < 8
    z = sa.repetir(np.random.default_rng(1).normal(0, .1, (sa.HZ, 2)), sa.HZ * 4)
    v = [z[i:i + 2205].std() for i in range(0, len(z) - 2205, 2205)]
    assert len(z) == sa.HZ * 4 and min(v) > .08 and max(v) < .12


def test_helice_todas_en_la_misma_nota():
    obj = {900002: _alcance(5000),
           21: _sonido(601, 900002, [_curva("PROP_RPM", 0, [(0, 0), (970, 0), (1090, -1)])]),
           22: _sonido(602, 900002, [_curva("PROP_RPM", 0, [(0, -1), (1100, -1), (1200, 0)])])}
    assert [(x[0], x[5]) for x in sa.receta(obj, sa.HELICE_BAJA)] == [(601, True)]
    assert [x[0] for x in sa.receta(obj, sa.HELICE_ALTA)] == [602]
    assert sa.receta(obj, sa.BAJA) == []                 # a un jet no se le cuela una hélice
    t = np.arange(sa.HZ * 10) / sa.HZ                    # el segundo motor se grabó a 1.005 vueltas
    x = np.stack([np.sin(2 * np.pi * 100.5 * t)] * 2, 1)
    assert abs(sa.afinar(x, 97) * 100.5 - 97) < .02


def test_un_objeto_cortado_no_tumba_la_lectura():
    # dice traer doce propiedades y se acaba antes: pasa en el paquete del ATR
    assert sa.cabeza(5, bytes(12) + b"\x0c" + bytes(7), {}) == (0, {})


def test_todos_los_aviones_tienen_su_sonido():
    import sacar_avion as av
    assert all(a.get("sonido") for a in av.AVIONES.values())
    de = {n[:4]: a["sonido"] for n, a in av.AVIONES.items()}
    assert len(set(de.values())) == len(de)          # ningún modelo le presta el motor a otro
