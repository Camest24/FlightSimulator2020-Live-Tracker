"""Volar con el tiempo acelerado (x2, x4, x8): lo mismo que a x1, sin emergencias ni turbulencias inventadas."""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "fase0"))
import simular_vuelo as sv  # noqa: E402

from server import cabina, crucero, pasajeros  # noqa: E402
from tests.test_cabina import SECUENCIA, VIAJE, claves, crucero_recto  # noqa: E402

AIRE = {"lat": 6.16, "lon": -75.42, "alt": 9000, "agl": 5000, "gs": 250, "ias": 230, "vs": -1200, "bank": 5, "on_ground": False, "g_force": 1.0}


@pytest.fixture(autouse=True)
def cabina_limpia():
    cabina.reiniciar()
    yield
    cabina.reiniciar()


def acelerado(ritmo, cambiar=lambda i, f: f):
    """El vuelo entero visto como lo ve la app a ese ritmo: una muestra por segundo de verdad."""
    filas, dichos, ult = sv.simular(), [], None
    t0 = float(filas[0]["t_pc"])
    for i, f in enumerate(filas):
        t = float(f["t_pc"])
        if ult is not None and t - ult < ritmo:
            continue
        ult = t
        dichos += cabina.procesar(cambiar(i, dict(f, sim_rate=ritmo, local_time=36000 + (t - t0))), t0 + (t - t0) / ritmo, VIAJE)
    return dichos


@pytest.mark.parametrize("ritmo", [1, 2, 4, 8])
def test_el_vuelo_entero_dice_lo_mismo_a_cualquier_ritmo(ritmo):
    c = claves(acelerado(ritmo))
    fijas = [k for k in c if k in SECUENCIA]
    assert fijas == [k for k in SECUENCIA if k in fijas] and {"embarque", "seguridad", "despegue", "descenso", "aproximacion", "llegada"} <= set(fijas)
    r = cabina.resumen_pasajeros()
    assert r["estado_emergencia"] == "NORMAL" and "turbulencia" not in c


@pytest.mark.parametrize("ritmo", [2, 4, 8])
def test_un_dato_suelto_de_fuerza_g_no_arma_una_emergencia(ritmo):
    # Al acelerar, el simulador da de vez en cuando una lectura disparada
    acelerado(ritmo, lambda i, f: dict(f, g_force=2.8) if i % 97 == 0 and not f["on_ground"] else f)
    assert cabina.resumen_pasajeros()["estado_emergencia"] == "NORMAL"


def test_una_emergencia_de_verdad_si_se_nota_a_x4():
    for malo in ({"vs": -6000}, {"g_force": 3.0}):
        p = pasajeros.Pasajeros()
        p.paso(dict(AIRE, sim_rate=4), 0.0, "descenso")
        for t in range(1, 7):
            p.paso(dict(AIRE, sim_rate=4, **malo), float(t), "descenso")
        assert p.estado_emergencia == "EMERGENCIA_ACTIVA", malo


def test_a_x1_un_golpe_de_g_sigue_contando_de_una():
    p = pasajeros.Pasajeros()
    p.paso(dict(AIRE, sim_rate=1), 0.0, "descenso")
    p.paso(dict(AIRE, sim_rate=1, g_force=2.8), 1.0, "descenso")
    assert p.estado_emergencia == "EMERGENCIA_ACTIVA"


def _turbulencia(ritmo, salto):
    azar, cv, dichos = random.Random(5), crucero.CruceroVivo(), []
    for i, m in enumerate(crucero_recto(20, rate=ritmo)):
        m = m[1] if isinstance(m, tuple) else m
        dichos += [k for k, _ in cv.paso(dict(m, sim_rate=ritmo, vs=azar.uniform(-salto, salto)), float(i), "crucero", None, None, "es")]
    return dichos.count("turbulencia")


def test_el_aire_quieto_a_x4_no_es_turbulencia_y_el_movido_si():
    assert _turbulencia(1, 250) == 0 and _turbulencia(1, 900) >= 1
    assert _turbulencia(4, 1000) == 0 and _turbulencia(4, 4000) >= 1
