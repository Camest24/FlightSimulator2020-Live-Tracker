"""app.py — con cuánto tocó la pista y si rebotó, leyendo como llega del juego (tarde) y a x1, x2 y x4.

Lo que se pide sin esperar llega una vuelta después y se pide cada segundo: el aviso de que tocó
tierra podía llegar 1,8 s tarde. Entonces uno de cada tres toques salía en 0 ft/min, y a x4 uno
de −160 salía como −290 (la vertical de la aproximación, no la del toque).
"""
import math

import pytest

import app as appmod
from server import core, fases
from simfalso import SimFalso, correr_telemetria

VUELTA = 0.43            # s reales que tarda una vuelta de verdad (ver SIMVARS_CADA_1S en app.py)
SENDA = -750.0


class Aterrizaje:
    """La final, el quiebre de los últimos 6 s, el toque y, si se pide, un rebote (segundos de sim)."""

    def __init__(self, fpm=-160.0, ritmo=1.0, corrido=0.0, rebote=0.0, normal=True, antes=-2.0, quieto=8.0):
        self.fpm, self.ritmo, self.rebote, self.normal, self.antes = fpm, ritmo, rebote, normal, antes
        self.toca = 12.0 * ritmo + corrido * VUELTA * ritmo
        self.fin = self.toca + rebote + quieto * ritmo
        self.t, self.seguido = 0.0, False

    def vs(self, t):
        falta = self.toca - t
        if falta > 6:
            return SENDA
        if falta > 0:
            return self.fpm + (SENDA - self.fpm) * falta / 6
        if t < self.toca + 1.0 + self.rebote and self.rebote and t >= self.toca + 1.0:
            return 200.0 * math.cos(math.pi * (t - self.toca - 1.0) / self.rebote)
        return 0.0

    def suelo(self, t):
        return t >= self.toca and not (self.rebote and self.toca + 1.0 <= t < self.toca + 1.0 + self.rebote)

    def poner(self, sim):
        t = self.t
        agl = 0.0
        if t < self.toca:
            pasos = [t + (self.toca - t) * i / 40 for i in range(41)]
            agl = -sum(self.vs((a + b) / 2) * (b - a) / 60 for a, b in zip(pasos, pasos[1:]))
        sim.v.update(VERTICAL_SPEED=self.vs(t), SIM_ON_GROUND=1 if self.suelo(t) else 0, SIMULATION_RATE=self.ritmo,
                     GROUND_VELOCITY=138.0, AIRSPEED_INDICATED=138.0, PLANE_ALT_ABOVE_GROUND=agl,
                     INDICATED_ALTITUDE=7000.0 + agl)
        if self.normal:
            segundo = self.rebote and t >= self.toca + 1.0 + self.rebote
            sim.v["PLANE_TOUCHDOWN_NORMAL_VELOCITY"] = (self.antes if t < self.toca else -90.0 / 60 if segundo else self.fpm / 60)

    def volar(self, monkeypatch, reloj, cada=None):
        reloj.avanzar(600)                   # otro vuelo: que no parezca un rebote del anterior
        if not self.seguido:                 # la app se abrió de nuevo
            core.state.update(aterrizaje=None, agl=None)
            appmod.toque.update(antes=None, pendiente=None, aire=None)
        sim = SimFalso()
        sim.atraso = True
        self.poner(sim)

        def avanzar(s, r, n):
            r.avanzar(VUELTA - 0.1)
            self.t += VUELTA * self.ritmo
            s.v["ABSOLUTE_TIME"] += VUELTA * self.ritmo
            s.mover_nm(138 / 3600 * VUELTA * self.ritmo, 90)
            self.poner(s)
            if cada:
                cada(r)
        correr_telemetria(monkeypatch, reloj, sim, int(self.fin / self.ritmo / VUELTA), avanzar)
        return core.state["aterrizaje"]


CORRIDOS = [i / 2 for i in range(6)]     # en vueltas: en qué momento cae el toque entre dos pedidos


@pytest.mark.parametrize("ritmo", [1.0, 2.0, 4.0])
@pytest.mark.parametrize("fpm", [-160.0, -450.0])
def test_el_toque_sale_como_fue_a_cualquier_velocidad(monkeypatch, reloj, ritmo, fpm):
    vistos = [Aterrizaje(fpm, ritmo, c).volar(monkeypatch, reloj)["fpm"] for c in CORRIDOS]
    assert vistos == [fpm] * len(CORRIDOS)


@pytest.mark.parametrize("ritmo,peor", [(1.0, -210), (2.0, -260), (4.0, -340)])
def test_si_el_juego_no_dice_con_cuanto_toco_vale_la_ultima_vertical_en_el_aire(monkeypatch, reloj, ritmo, peor):
    vistos = [Aterrizaje(-160.0, ritmo, c, normal=False).volar(monkeypatch, reloj)["fpm"] for c in CORRIDOS]
    assert all(peor <= v <= -160 for v in vistos), vistos


def test_el_toque_del_aterrizaje_anterior_no_se_usa(monkeypatch, reloj):
    """El juego guarda el último toque hasta el siguiente: si no cambió, no es de este."""
    vuelo = Aterrizaje(-160.0, antes=-9.0)
    poner = vuelo.poner

    def igual(sim):
        poner(sim)
        sim.v["PLANE_TOUCHDOWN_NORMAL_VELOCITY"] = -9.0
    vuelo.poner = igual
    assert -210 <= vuelo.volar(monkeypatch, reloj)["fpm"] <= -160


def test_el_toque_se_anota_enseguida(monkeypatch, reloj):
    visto = {}

    def mirar(r):
        if (core.state["aterrizaje"] or {}).get("fpm") is not None and not visto:
            visto["tarde"] = (vuelo.t - vuelo.toca) / vuelo.ritmo
    vuelo = Aterrizaje(-160.0, 1.0)
    vuelo.volar(monkeypatch, reloj, mirar)
    assert visto["tarde"] <= 2 * VUELTA + 0.01


def test_aparecer_en_la_final_despues_de_aterrizar_no_es_un_toque(monkeypatch, reloj):
    """Al cargar otro vuelo el juego puede cambiar el toque que tenía anotado, sin que nadie toque nada."""
    Aterrizaje(-300.0).volar(monkeypatch, reloj)
    antes = core.state["aterrizaje"]
    otro = Aterrizaje(-160.0, antes=-1.0)

    def lejos(sim):
        sim.v["PLANE_LATITUDE"] = 10.44
    lejos_y = otro.poner
    otro.poner = lambda sim: (lejos_y(sim), lejos(sim))
    otro.fin = 9.0                        # sin llegar a tocar
    otro.seguido = True
    otro.volar(monkeypatch, reloj)
    assert core.state["aterrizaje"] in (None, antes)


@pytest.mark.parametrize("ritmo", [1.0, 2.0, 4.0])
def test_un_rebote_se_cuenta_una_vez_a_cualquier_velocidad(monkeypatch, reloj, ritmo):
    vistos = [Aterrizaje(-450.0, ritmo, c, rebote=3.5).volar(monkeypatch, reloj) for c in CORRIDOS]
    assert [v["rebotes"] for v in vistos] == [1] * len(CORRIDOS)
    assert [v["fpm"] for v in vistos] == [-450.0] * len(CORRIDOS)       # manda el primer toque


def test_un_aterrizaje_normal_no_tiene_rebotes(monkeypatch, reloj):
    assert [Aterrizaje(-160.0, r).volar(monkeypatch, reloj)["rebotes"] for r in (1.0, 4.0)] == [0, 0]


def test_levantar_una_rueda_un_instante_no_es_un_rebote(monkeypatch, reloj):
    """Al tocar, la señal de tierra puede parpadear una lectura mientras el tren se asienta."""
    vuelo = Aterrizaje(-160.0, 1.0)
    suelo = vuelo.suelo
    vuelo.suelo = lambda t: suelo(t) and not 0.6 < t - vuelo.toca < 1.0
    assert vuelo.volar(monkeypatch, reloj)["rebotes"] == 0


def test_un_rebote_no_es_otro_despegue(monkeypatch, reloj):
    """Con el rebote contado como despegue, el vuelo «empezaba» al aterrizar."""
    core.state["despegue"] = {"real": 123.0, "sim_local": 30000}
    Aterrizaje(-450.0, 1.0, rebote=3.5).volar(monkeypatch, reloj)
    assert core.state["despegue"]["real"] == 123.0


def test_si_el_juego_se_traba_al_tocar_no_parece_que_siga_en_el_aire(monkeypatch, reloj):
    """Una lectura vacía es que el juego no alcanzó a contestar: queda lo último que se supo."""
    vistos = []

    def mirar(r):
        if vuelo.t > vuelo.toca + 1.5:
            sim = appmod.sim_aq.sim
            sim.v["SIM_ON_GROUND"] = None if len(vistos) % 2 else 1
            vistos.append(core.state["on_ground"])
    vuelo = Aterrizaje(-160.0, 1.0)
    vuelo.volar(monkeypatch, reloj, mirar)
    assert len(vistos) > 5 and all(vistos[2:])


# ---------------------------------------------------------------------------
# El detector mira una vez por segundo: el rebote que no alcanzó a ver se lo cuenta la telemetría
# ---------------------------------------------------------------------------
def _tocar(rebotes_antes, rebotes, segundos=6):
    d = fases.DetectorFases()
    base = {"lat": 6.16, "lon": -75.42, "gs": 140, "ias": 140, "sim_rate": 4.0}
    eventos, t = [], 0.0
    for i in range(20):
        eventos += d.paso(dict(base, alt=9000 - 100 * i, agl=2000 - 100 * i, vs=-700, on_ground=False,
                               rebotes=rebotes_antes, toque_id=1.0), t)
        t += 1
    for i in range(segundos):
        eventos += d.paso(dict(base, alt=7000, agl=0, vs=0, on_ground=True, rebotes=rebotes, toque_id=2.0), t)
        t += 1
    return [e["evento"] for e in eventos]


def test_el_rebote_que_cabe_entre_dos_miradas_se_avisa_una_vez():
    evs = _tocar(0, 1)
    assert evs.count("rebote") == 1 and evs.index("toque") < evs.index("rebote")


def test_el_rebote_del_aterrizaje_de_antes_no_cuenta_en_este():
    assert "rebote" not in _tocar(1, 0)


def test_tocar_y_despegar_otra_vez_no_es_un_rebote():
    d = fases.DetectorFases()
    base = {"lat": 6.16, "lon": -75.42, "gs": 140, "ias": 140, "sim_rate": 1.0, "toque_id": 2.0, "rebotes": 0}
    evs, t = [], 0.0
    for i in range(20):
        evs += d.paso(dict(base, alt=9000 - 100 * i, agl=2000 - 100 * i, vs=-700, on_ground=False), t)
        t += 1
    for i in range(6):
        evs += d.paso(dict(base, alt=7000, agl=0, vs=0, on_ground=True), t)
        t += 1
    for i in range(30):
        evs += d.paso(dict(base, alt=7000 + 30 * i, agl=30 * i, vs=1800, on_ground=False), t)
        t += 1
    assert "rebote" not in [e["evento"] for e in evs] and d.fase == "ascenso"
