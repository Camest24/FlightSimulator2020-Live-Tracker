"""Volar con el tiempo acelerado (x2, x4, x8): lo mismo que a x1, sin emergencias ni turbulencias inventadas."""
import math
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


def _golpe(ritmos, en, g=2.8):
    """Una sola lectura disparada en el segundo `en`; `ritmos` es la velocidad del tiempo en cada segundo."""
    p = pasajeros.Pasajeros()
    for i, r in enumerate(ritmos):
        p.paso(dict(AIRE, sim_rate=r, g_force=g if i == en else 1.0), float(i), "descenso")
    return p


def test_a_x1_un_golpe_de_g_cuenta_aunque_dure_una_lectura():
    p = _golpe([1] * 6, 1)
    assert p.estado_emergencia == "EMERGENCIA_ACTIVA" and "g=2.8" in p.incidentes[0]["detalle"]


@pytest.mark.parametrize("en", [3, 4, 5, 6, 7])
def test_el_golpe_de_g_al_cambiar_de_velocidad_no_es_una_emergencia(en):
    """La fuerza y la velocidad del tiempo se leen aparte: la app puede creer que va a x1 un momento más."""
    assert _golpe([1] * 5 + [4] * 6, en).estado_emergencia == "NORMAL"
    assert _golpe([4] * 5 + [1] * 6, en).estado_emergencia == "NORMAL"


# Lo que se cuenta por segundos seguidos: un instante de antes y otro de ahora no son «seguidos»
SEGUIDOS = {"30°": (dict(bank=32), dict(alt=24000, agl=18000)), "45°": (dict(bank=47), dict(alt=24000, agl=18000)),
            "250 kt": (dict(ias=265), dict(alt=9500, agl=6000)), "3000": (dict(vs=-3200), dict(alt=9500, agl=6000))}


@pytest.mark.parametrize("ritmo", [1, 2, 4])
@pytest.mark.parametrize("que", list(SEGUIDOS))
def test_dos_instantes_sueltos_no_son_un_castigo(que, ritmo):
    malo, base = SEGUIDOS[que]
    base = dict(AIRE, ias=240, vs=0, bank=0, **base)
    p, t = pasajeros.Pasajeros(), 0.0
    for r, m in [(1, base)] * 5 + [(1, dict(base, **malo))] + [(ritmo, base)] * 30 + [(1, dict(base, **malo))]:
        t += 1
        p.paso(dict(m, sim_rate=r), t, "crucero")
    assert p.puntos == []


@pytest.mark.parametrize("que", list(SEGUIDOS))
def test_lo_que_si_dura_si_se_castiga(que):
    malo, base = SEGUIDOS[que]
    base = dict(AIRE, ias=240, vs=0, bank=0, **base)
    p = pasajeros.Pasajeros()
    for t in range(16):
        p.paso(dict(base, sim_rate=1, **(malo if t > 2 else {})), float(t), "crucero")
    assert [m for _, m, _ in p.puntos if que in m]


def test_pasarse_de_250_subiendo_y_otra_vez_bajando_no_se_suma():
    p, t = pasajeros.Pasajeros(), 0.0
    tramos = [dict(alt=9900 + i * 40, agl=6000, ias=262, vs=2000) for i in range(6)] + [dict(alt=24000, agl=18000, ias=290)] * 600 \
        + [dict(alt=9990, agl=7000, ias=262, vs=-1500)] + [dict(alt=9900, agl=7000, ias=249, vs=-1500)] * 5
    for m in tramos:
        t += 1
        p.paso(dict(AIRE, vs=0, bank=0, sim_rate=1, **m) if "vs" not in m else dict(AIRE, bank=0, sim_rate=1) | m, t, "crucero")
    assert p.puntos == []


def test_rodar_rapido_antes_de_despegar_no_se_cobra_al_aterrizar():
    p, t = pasajeros.Pasajeros(), 0.0
    suelo = dict(AIRE, on_ground=True, agl=0, vs=0, bank=0, sim_rate=1)
    for fase, m, n in (("rodaje_salida", dict(suelo, gs=15), 30), ("rodaje_salida", dict(suelo, gs=33), 3), ("despegue", dict(suelo, gs=90), 10),
                       ("crucero", dict(AIRE, vs=0, bank=0, alt=24000, agl=18000), 60),
                       ("rodaje_llegada", dict(suelo, gs=33), 1), ("rodaje_llegada", dict(suelo, gs=15), 5)):
        for _ in range(n):
            t += 1
            p.paso(m, t, fase)
    assert not [x for x in p.puntos if "30 kt" in x[1]]


def _turbulencia(ritmo, salto):
    azar, cv, dichos = random.Random(5), crucero.CruceroVivo(), []
    for i, m in enumerate(crucero_recto(20, rate=ritmo)):
        m = m[1] if isinstance(m, tuple) else m
        dichos += [k for k, _ in cv.paso(dict(m, sim_rate=ritmo, vs=azar.uniform(-salto, salto)), float(i), "crucero", None, None, "es")]
    return dichos.count("turbulencia")


def test_el_aire_quieto_a_x4_no_es_turbulencia_y_el_movido_si():
    assert _turbulencia(1, 250) == 0 and _turbulencia(1, 900) >= 1
    assert _turbulencia(4, 1000) == 0 and _turbulencia(4, 4000) >= 1


def _aire_movido(ritmo, sigma, semilla, minutos=20):
    """El mismo aire leído una vez por segundo de verdad: rachas de ~3 s y la fuerza que dan."""
    r, v, serie = random.Random(semilla), 0.0, []
    a = math.exp(-1 / 3.0)
    for _ in range(minutos * 60):
        antes, v = v, a * v + math.sqrt(1 - a * a) * r.gauss(0, sigma)
        serie.append((v, 1 + (v - antes) * 0.00508 / 9.81))
    cv, dichos = crucero.CruceroVivo(), []
    for i in range(0, len(serie), ritmo):
        dichos += [k for k, _ in cv.paso(dict(AIRE, bank=0, sim_rate=ritmo, vs=serie[i][0], g_force=serie[i][1]), i / ritmo, "crucero")]
    return "turbulencia" in dichos


@pytest.mark.parametrize("ritmo", [1, 2, 4, 8])
def test_el_mismo_aire_movido_se_avisa_a_cualquier_velocidad(ritmo):
    assert sum(_aire_movido(ritmo, 700, s) for s in range(10)) >= 9
    assert sum(_aire_movido(ritmo, 250, s) for s in range(10)) == 0


@pytest.mark.parametrize("ritmo", [2, 4, 8])
def test_el_piloto_automatico_meciendose_al_acelerar_no_es_turbulencia(ritmo):
    """Acelerado, el automático se pasa y corrige: la vertical va y viene parejo, y la fuerza casi no cambia."""
    cv, dichos, w, amplitud = crucero.CruceroVivo(), [], 2 * math.pi / 16.0, 900.0
    for i in range(600):
        s = i * ritmo
        dichos += [k for k, _ in cv.paso(dict(AIRE, bank=0, sim_rate=ritmo, vs=amplitud * math.sin(w * s),
                                              g_force=1 + amplitud * w * math.cos(w * s) * 0.00508 / 9.81), float(i), "crucero")]
    assert "turbulencia" not in dichos


def test_la_fuerza_de_la_curva_no_es_turbulencia():
    cv, dichos, azar = crucero.CruceroVivo(), [], random.Random(3)
    for i in range(200):
        dichos += [k for k, _ in cv.paso(dict(AIRE, bank=33, sim_rate=4, vs=azar.uniform(-900, 900), g_force=1 / math.cos(math.radians(33))),
                                         float(i), "crucero")]
    assert "turbulencia" not in dichos
