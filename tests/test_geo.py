"""server/geo.py — distancias, rumbos y desvío lateral.

La Tierra se modela como esfera de radio 3440.065 NM, así que hay valores exactos
conocidos: 1 grado de meridiano = 60,04 NM, del ecuador al polo = 5403,4 NM, etc.
"""
import math
import random

import pytest

from server.geo import _haversine_nm, _bearing, _cross_track_nm, _flat_distance

R = 3440.065
NM_POR_GRADO = 2 * math.pi * R / 360.0          # 60.0405...

# Puntos al azar pero siempre los mismos (semilla fija): mismas pruebas en cada corrida
_rnd = random.Random(2026)
PUNTOS = [(_rnd.uniform(-80, 80), _rnd.uniform(-179, 179)) for _ in range(40)]
PARES = [(PUNTOS[i], PUNTOS[(i * 7 + 3) % len(PUNTOS)]) for i in range(len(PUNTOS))]


# ---- Distancia: valores exactos ----
@pytest.mark.parametrize("grados", [1, 2, 5, 10, 15, 30, 45, 60, 75, 89])
def test_si_me_muevo_n_grados_por_un_meridiano_recorro_n_por_60_nm(grados):
    assert _haversine_nm(0, 0, grados, 0) == pytest.approx(grados * NM_POR_GRADO, rel=1e-9)


@pytest.mark.parametrize("grados", [1, 2, 5, 10, 45, 90, 135, 179])
def test_si_me_muevo_n_grados_por_el_ecuador_recorro_n_por_60_nm(grados):
    assert _haversine_nm(0, 0, 0, grados) == pytest.approx(grados * NM_POR_GRADO, rel=1e-9)


def test_del_ecuador_al_polo_hay_un_cuarto_de_vuelta():
    assert _haversine_nm(0, 0, 90, 0) == pytest.approx(math.pi * R / 2, rel=1e-9)


def test_dos_puntos_antipodas_estan_a_media_vuelta():
    assert _haversine_nm(10, 20, -10, -160) == pytest.approx(math.pi * R, rel=1e-6)


@pytest.mark.parametrize("lat", [-60, -30, 0, 30, 60])
def test_un_grado_de_longitud_se_achica_con_la_latitud(lat):
    esperado = NM_POR_GRADO * math.cos(math.radians(lat))
    assert _haversine_nm(lat, 0, lat, 1) == pytest.approx(esperado, rel=1e-3)


def test_rionegro_a_bogota_son_unas_116_nm():
    assert _haversine_nm(6.1645, -75.4231, 4.7016, -74.1469) == pytest.approx(116, abs=2)


def test_cruzar_el_antimeridiano_no_da_la_vuelta_al_mundo():
    # 179.5 E a 179.5 O son 1 grado, no 359
    assert _haversine_nm(0, 179.5, 0, -179.5) == pytest.approx(NM_POR_GRADO, rel=1e-6)


# ---- Distancia: propiedades que valen para cualquier par de puntos ----
@pytest.mark.parametrize("p", PUNTOS)
def test_la_distancia_de_un_punto_a_si_mismo_es_cero(p):
    assert _haversine_nm(p[0], p[1], p[0], p[1]) == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("a,b", PARES)
def test_la_distancia_de_a_a_b_es_igual_a_la_de_b_a_a(a, b):
    assert _haversine_nm(*a, *b) == pytest.approx(_haversine_nm(*b, *a), rel=1e-12)


@pytest.mark.parametrize("a,b", PARES)
def test_ninguna_distancia_supera_media_vuelta_al_mundo(a, b):
    assert 0 <= _haversine_nm(*a, *b) <= math.pi * R + 1e-6


@pytest.mark.parametrize("i", range(30))
def test_desigualdad_triangular_ir_por_un_tercer_punto_nunca_es_mas_corto(i):
    a, b, c = PUNTOS[i], PUNTOS[(i + 11) % 40], PUNTOS[(i + 23) % 40]
    assert _haversine_nm(*a, *c) <= _haversine_nm(*a, *b) + _haversine_nm(*b, *c) + 1e-6


# ---- Rumbo ----
@pytest.mark.parametrize("lat", [-60, -20, 0, 6, 45, 70])
def test_si_el_destino_esta_al_norte_el_rumbo_es_0(lat):
    assert _bearing(lat, -75, lat + 1, -75) == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("lat", [-60, -20, 0, 6, 45, 70])
def test_si_el_destino_esta_al_sur_el_rumbo_es_180(lat):
    assert _bearing(lat, -75, lat - 1, -75) == pytest.approx(180, abs=1e-6)


def test_por_el_ecuador_hacia_el_este_el_rumbo_es_90():
    assert _bearing(0, 0, 0, 1) == pytest.approx(90, abs=1e-6)


def test_por_el_ecuador_hacia_el_oeste_el_rumbo_es_270():
    assert _bearing(0, 0, 0, -1) == pytest.approx(270, abs=1e-6)


@pytest.mark.parametrize("a,b", PARES)
def test_el_rumbo_siempre_esta_entre_0_y_360(a, b):
    assert 0 <= _bearing(*a, *b) < 360


@pytest.mark.parametrize("rumbo", [0, 30, 45, 90, 135, 180, 225, 270, 315, 350])
def test_en_el_ecuador_la_vuelta_es_el_rumbo_opuesto(rumbo):
    # Saliendo del ecuador un tramo corto, el rumbo de vuelta es el de ida + 180
    d = 0.5
    lat2 = d * math.cos(math.radians(rumbo))
    lon2 = d * math.sin(math.radians(rumbo))
    ida = _bearing(0, 0, lat2, lon2)
    vuelta = _bearing(lat2, lon2, 0, 0)
    diff = abs(((vuelta - ida) % 360) - 180)
    assert diff < 0.5


def test_rionegro_a_bogota_es_rumbo_sureste():
    assert 130 < _bearing(6.1645, -75.4231, 4.7016, -74.1469) < 150


# ---- Desvío lateral (cross-track) ----
@pytest.mark.parametrize("lon", [1, 2, 3, 5, 7, 9])
def test_un_punto_sobre_la_linea_no_tiene_desvio(lon):
    assert _cross_track_nm(0, 0, 0, 10, 0, lon) == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("desvio_grados", [0.1, 0.5, 1, 2])
def test_un_punto_al_costado_del_ecuador_se_desvia_lo_que_dice_su_latitud(desvio_grados):
    xtk = _cross_track_nm(0, 0, 0, 10, desvio_grados, 5)
    assert xtk == pytest.approx(desvio_grados * NM_POR_GRADO, rel=1e-3)


def test_el_desvio_no_depende_del_lado_izquierdo_o_derecho():
    assert _cross_track_nm(0, 0, 0, 10, 1, 5) == pytest.approx(_cross_track_nm(0, 0, 0, 10, -1, 5))


def test_si_el_punto_es_el_origen_el_desvio_es_cero():
    assert _cross_track_nm(5, 5, 6, 6, 5, 5) == 0.0


@pytest.mark.parametrize("a,b", PARES[:20])
def test_el_desvio_nunca_es_negativo(a, b):
    assert _cross_track_nm(0, 0, *a, *b) >= 0


# ---- Distancia plana (solo para decidir si el avión se movió) ----
@pytest.mark.parametrize("a,b,esperado", [
    ((0, 0), (3, 4), 5.0), ((1, 1), (1, 1), 0.0), ((-1, -1), (2, 3), 5.0), ((0, 0), (0, 0.00005), 0.00005),
])
def test_distancia_plana_es_pitagoras(a, b, esperado):
    assert _flat_distance(a, b) == pytest.approx(esperado)
