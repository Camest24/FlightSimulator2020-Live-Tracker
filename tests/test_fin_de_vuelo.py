"""app.py — cierre automático del vuelo, despegue y nota del aterrizaje.

README: "El vuelo se guarda solo cuando termina: una vez que despegaste, aterrizaste y
quedaste detenido unos 45 segundos, pasa al historial [...] El rastro queda en pantalla;
solo se borra cuando despegás de nuevo".

Estas funciones se prueban sueltas, con un reloj falso (no hay que esperar 45 s de verdad).
"""
import pytest

import app as appmod
from server import core
from server.flight_store import read_history


def _trazo_corto():
    """Rastro válido: 40 puntos de ~0.6 NM (unas 24 NM entre SKRG y SKMD)."""
    return [[6.1645 + 0.0015 * i, -75.4231 - 0.004 * i, 8000] for i in range(40)]


@pytest.fixture
def con_rastro(nav_colombia):
    core.route.extend(_trazo_corto())


def _paso(reloj, en_tierra, gs, segundos=1.0):
    appmod._revisar_fin_de_vuelo(en_tierra, gs)
    reloj.avanzar(segundos)


def _volar_y_aterrizar(reloj):
    _paso(reloj, True, 0)            # en plataforma
    _paso(reloj, False, 250)         # despegó
    _paso(reloj, True, 120)          # tocó pista, frenando
    _paso(reloj, True, 60)


def _quedarse_quieto(reloj, segundos, gs=0):
    for _ in range(int(segundos)):
        _paso(reloj, True, gs)


# ---------------------------------------------------------------------------
# Cuándo se guarda
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("segundos", [0, 1, 10, 30, 44])
def test_detenido_menos_de_45_segundos_todavia_no_se_guarda(reloj, con_rastro, segundos):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, segundos)
    assert read_history() == []


@pytest.mark.parametrize("segundos", [47, 60, 120, 600])
def test_detenido_45_segundos_o_mas_se_guarda_solo(reloj, con_rastro, segundos):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, segundos)
    assert len(read_history()) == 1


@pytest.mark.parametrize("gs", [0, 3, 10, 24.9, 25])
def test_hasta_25_nudos_cuenta_como_detenido(reloj, con_rastro, gs):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60, gs=gs)
    assert len(read_history()) == 1


@pytest.mark.parametrize("gs", [25.1, 30, 60, 120])
def test_rodando_a_mas_de_25_nudos_no_se_guarda_aunque_pase_el_tiempo(reloj, con_rastro, gs):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 300, gs=gs)
    assert read_history() == []


def test_si_vuelve_a_rodar_el_conteo_de_45_segundos_empieza_de_nuevo(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 40)
    _paso(reloj, True, 15)                  # rodando a plataforma (no cuenta como detenido? 15<25)
    _paso(reloj, True, 30)                  # ahora sí rueda rápido: reinicia
    _quedarse_quieto(reloj, 40)
    assert read_history() == []
    _quedarse_quieto(reloj, 10)
    assert len(read_history()) == 1


@pytest.mark.parametrize("segundos", [10, 60, 600])
def test_si_nunca_despego_no_hay_nada_que_guardar(reloj, con_rastro, segundos):
    _quedarse_quieto(reloj, segundos)
    assert read_history() == []


def test_sin_dato_de_tierra_o_aire_no_hace_nada(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    for _ in range(100):
        _paso(reloj, None, 0)
    assert read_history() == []


def test_al_guardarse_solo_avisa_en_pantalla_con_la_hora(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60)
    assert core.state["guardado_en"] is not None


def test_despues_de_guardado_el_rastro_queda_en_pantalla(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60)
    assert len(core.route) == 40


def test_quedarse_mas_tiempo_quieto_no_lo_guarda_dos_veces(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60)
    _quedarse_quieto(reloj, 600)
    assert len(read_history()) == 1


# ---------------------------------------------------------------------------
# Despegar de nuevo
# ---------------------------------------------------------------------------
def test_al_despegar_otra_vez_se_borra_el_rastro_viejo(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60)
    _paso(reloj, False, 200)
    assert core.route == []
    assert core.state["distance_nm"] == 0.0
    assert core.state["max_alt"] == 0
    assert core.state["elapsed_min"] == 0
    assert core.state["guardado_en"] is None
    assert core.state["aterrizaje"] is None


def test_el_segundo_vuelo_tambien_se_guarda(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60)
    _paso(reloj, False, 200)
    core.route.extend(_trazo_corto())
    _paso(reloj, True, 100)
    _quedarse_quieto(reloj, 60)
    assert len(read_history()) == 2


def test_un_touch_and_go_no_corta_el_vuelo(reloj, con_rastro):
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 10, gs=100)       # rodando rápido sobre la pista
    _paso(reloj, False, 150)                  # vuelve a despegar
    assert read_history() == []
    assert len(core.route) == 40              # el rastro sigue entero


def test_al_despegar_se_anota_el_combustible_para_el_resumen(reloj, con_rastro):
    core.state["fuel_gal"] = 1234.0
    _paso(reloj, True, 0)
    _paso(reloj, False, 200)
    assert core.state["fuel_despegue"] == 1234.0


def test_un_vuelo_demasiado_corto_no_se_guarda_ni_se_reintenta(reloj, nav_colombia):
    core.route.extend(_trazo_corto()[:3])
    _volar_y_aterrizar(reloj)
    _quedarse_quieto(reloj, 60)
    assert read_history() == []
    assert appmod.vuelo_archivado is True


# ---------------------------------------------------------------------------
# Despegue y aterrizaje (_registrar_despegue_y_aterrizaje)
# ---------------------------------------------------------------------------
def _reg(reloj, en_tierra, vs=0, ias=0, s=0.25):
    appmod._registrar_despegue_y_aterrizaje(en_tierra, vs, ias)
    reloj.avanzar(s)


def test_pasar_de_tierra_a_aire_anota_la_hora_del_despegue(reloj):
    core.state["local_time"] = 30000
    _reg(reloj, True)
    t = reloj.t
    _reg(reloj, False, vs=1500, ias=150)
    assert core.state["despegue"] == {"real": t, "sim_local": 30000}


def test_si_la_app_arranca_con_el_avion_ya_volando_no_es_un_despegue(reloj):
    _reg(reloj, False, vs=0, ias=250)
    _reg(reloj, False, vs=0, ias=250)
    assert core.state["despegue"] is None


@pytest.mark.parametrize("vs_final,esperado", [
    # Sin el toque que anota el juego vale la última vertical en el aire. La peor del último
    # segundo era la de la recogida, no la del toque (2026-12-24; ver test_toque_de_pista.py)
    ([-700, -400, -200, -150], -150),
    ([-120, -110, -100, -95], -95),
    ([-55, -50, -45, -40], -40),
    ([-1200, -900, -600, -400], -400),
    ([-90, -300, -120, -60], -60),
    ([-300, -250, -200, 0, 0, 0], -200),        # el aviso de tierra llegó tarde: esos ceros son rodando
    ([-60, -30, -12, -8], -30),
])
def test_la_nota_del_aterrizaje_es_la_ultima_vertical_en_el_aire(reloj, vs_final, esperado):
    _reg(reloj, True)
    _reg(reloj, False, vs=1500)
    reloj.avanzar(600)
    _reg(reloj, False, vs=-2000, ias=160, s=1.0)     # más de 1,2 s antes: no cuenta
    for vs in vs_final:
        _reg(reloj, False, vs=vs, ias=140)
    _reg(reloj, True, vs=0, ias=138)
    assert core.state["aterrizaje"]["fpm"] == esperado
    assert core.state["aterrizaje"]["ias"] == 138


def test_el_vs_de_la_aproximacion_de_hace_rato_no_cuenta(reloj):
    _reg(reloj, True)
    _reg(reloj, False, vs=1500)
    _reg(reloj, False, vs=-1500, s=5)         # bajando fuerte, pero hace 5 s
    for vs in (-150, -140, -130, -120):
        _reg(reloj, False, vs=vs)
    _reg(reloj, True, vs=0, ias=130)
    assert core.state["aterrizaje"]["fpm"] == -120


def test_un_rebote_enseguida_no_cambia_la_nota(reloj):
    _reg(reloj, True)
    _reg(reloj, False, vs=1500)
    for vs in (-200, -180):
        _reg(reloj, False, vs=vs)
    _reg(reloj, True, vs=0, ias=130)          # primer toque: -180
    _reg(reloj, False, vs=50, s=1)            # rebote
    _reg(reloj, False, vs=-60)
    _reg(reloj, True, vs=0, ias=120)          # segundo toque, más suave
    assert core.state["aterrizaje"]["fpm"] == -180


def test_un_aterrizaje_nuevo_despues_de_30_segundos_si_cuenta(reloj):
    _reg(reloj, True)
    _reg(reloj, False, vs=1500)
    _reg(reloj, False, vs=-300)
    _reg(reloj, True, vs=0, ias=130)
    _reg(reloj, False, vs=1000, s=60)         # touch and go, otra vuelta
    _reg(reloj, False, vs=-100)
    _reg(reloj, True, vs=0, ias=125)
    assert core.state["aterrizaje"]["fpm"] == -100


def test_sin_dato_de_tierra_no_cambia_nada(reloj):
    _reg(reloj, None)
    _reg(reloj, None)
    assert core.state["despegue"] is None and core.state["aterrizaje"] is None
