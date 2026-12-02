"""server/routing.py — generador de rutas por VOR.

Lo que promete el README: "encadena VOR reales entre tu posición y el destino, buscando el
camino más corto que no se aparte del rumbo directo".
"""
import random

import pytest

from server import navdata
from server.routing import (generate_route, generate_route_auto, _path_len,
                            _resumen_aerovias, _comprimir)
from server.geo import _haversine_nm, _cross_track_nm, _bearing
from conftest import armar_nav, AEROPUERTOS


def _red_vor(semilla=1, n=400, lat=(-2, 14), lon=(-82, -66)):
    rnd = random.Random(semilla)
    return [("V%03d" % i, "VOR %d" % i, rnd.uniform(*lat), rnd.uniform(*lon), "110.00") for i in range(n)]


def _cadena_ecuador(paso_grados=1.0, desde=-80, hasta=-60):
    """VOR en fila sobre el ecuador: la ruta obvia de oeste a este."""
    n = int((hasta - desde) / paso_grados) + 1
    return [("E%02d" % i, "Ecuador %d" % i, 0.0, desde + i * paso_grados, "110.00") for i in range(n)]


# Viajes entre aeropuertos reales de Colombia
APTS = {a[0]: (a[2], a[3]) for a in AEROPUERTOS}
VIAJES = [("SKRG", "SKBO"), ("SKBO", "SKRG"), ("SKRG", "SKBQ"), ("SKCL", "SKCG"), ("SKBO", "SKCC"),
          ("SKCL", "SKBQ"), ("SKPE", "SKSM"), ("SKBG", "SKCL"), ("SKCG", "SKBO"), ("SKAR", "SKCC")]


# ---------------------------------------------------------------------------
# generate_route (A* sobre los VOR)
# ---------------------------------------------------------------------------
def test_sin_ningun_vor_no_hay_ruta():
    armar_nav(vors=[])
    assert generate_route(0, -80, 0, -60) is None


def test_con_vor_en_fila_la_ruta_los_usa_en_orden():
    armar_nav(vors=_cadena_ecuador())
    ruta = generate_route(0, -80.5, 0, -59.5, max_leg=150)
    lons = [p["lon"] for p in ruta]
    assert lons == sorted(lons), "la ruta tiene que avanzar siempre hacia el destino"


@pytest.mark.parametrize("max_leg", [70, 100, 150, 250, 400])
def test_ningun_salto_es_mas_largo_que_el_maximo_permitido(max_leg):
    armar_nav(vors=_cadena_ecuador())
    ruta = generate_route(0, -80.5, 0, -59.5, max_leg=max_leg)
    puntos = [(0, -80.5)] + [(p["lat"], p["lon"]) for p in ruta]
    for a, b in zip(puntos, puntos[1:]):
        assert _haversine_nm(*a, *b) <= max_leg + 1e-6


@pytest.mark.parametrize("close_nm", [40, 60, 90, 150])
def test_la_ruta_termina_a_tiro_del_destino(close_nm):
    armar_nav(vors=_cadena_ecuador())
    ruta = generate_route(0, -80.5, 0, -59.5, max_leg=150, close_nm=close_nm)
    assert _haversine_nm(ruta[-1]["lat"], ruta[-1]["lon"], 0, -59.5) <= close_nm


def test_un_vor_fuera_del_pasillo_nunca_se_usa():
    vors = _cadena_ecuador() + [("LEJOS", "Muy al norte", 5.0, -70.0, "110.00")]
    armar_nav(vors=vors)
    ruta = generate_route(0, -80.5, 0, -59.5, max_leg=150, corridor_nm=60)
    assert "LEJOS" not in [p["id"] for p in ruta]


@pytest.mark.parametrize("semilla", range(1, 16))
@pytest.mark.parametrize("corredor", [60, 120])
def test_ningun_vor_de_la_ruta_queda_fuera_del_pasillo(semilla, corredor):
    armar_nav(vors=_red_vor(semilla))
    ruta = generate_route(2, -80, 12, -68, max_leg=200, corridor_nm=corredor)
    for p in ruta or []:
        assert _cross_track_nm(2, -80, 12, -68, p["lat"], p["lon"]) <= corredor + 1e-6


def test_un_vor_pegado_al_avion_no_cuenta_como_salto():
    vors = [("PEGADO", "A 0.3 NM", 0.0, -80.495, "110.00")] + _cadena_ecuador()
    armar_nav(vors=vors)
    ruta = generate_route(0, -80.5, 0, -59.5, max_leg=150)
    assert "PEGADO" not in [p["id"] for p in ruta]


def test_cada_punto_trae_identificador_y_coordenadas_redondeadas():
    armar_nav(vors=_cadena_ecuador())
    for p in generate_route(0, -80.5, 0, -59.5, max_leg=150):
        assert set(p) == {"id", "lat", "lon"}
        assert p["lat"] == round(p["lat"], 6)


# ---------------------------------------------------------------------------
# generate_route_auto (prueba varias opciones y elige)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("origen,destino", VIAJES)
def test_entre_aeropuertos_de_colombia_siempre_hay_ruta(nav_colombia, origen, destino):
    wps, total, leg = generate_route_auto(*APTS[origen], *APTS[destino])
    assert wps is not None


@pytest.mark.parametrize("origen,destino", VIAJES)
def test_la_ruta_nunca_es_mas_corta_que_la_linea_recta(nav_colombia, origen, destino):
    wps, total, _leg = generate_route_auto(*APTS[origen], *APTS[destino])
    assert total >= _haversine_nm(*APTS[origen], *APTS[destino]) - 1e-6


@pytest.mark.parametrize("origen,destino", VIAJES)
def test_el_total_informado_es_la_suma_de_los_tramos(nav_colombia, origen, destino):
    wps, total, _leg = generate_route_auto(*APTS[origen], *APTS[destino])
    assert total == pytest.approx(_path_len(*APTS[origen], wps, *APTS[destino]))


@pytest.mark.parametrize("semilla", range(1, 21))
def test_con_muchos_vor_el_desvio_no_pasa_del_15_por_ciento(semilla):
    armar_nav(vors=_red_vor(semilla, n=600))
    wps, total, _leg = generate_route_auto(1, -80, 12, -68)
    directo = _haversine_nm(1, -80, 12, -68)
    assert wps is not None
    assert total <= directo * 1.15 + 1e-6


@pytest.mark.parametrize("semilla", range(1, 21))
def test_con_varios_puntos_ninguno_queda_pegado_a_la_salida_o_la_llegada(semilla):
    armar_nav(vors=_red_vor(semilla, n=600))
    wps, _total, _leg = generate_route_auto(1, -80, 12, -68)
    if len(wps) > 1:
        for p in wps:
            assert _haversine_nm(1, -80, p["lat"], p["lon"]) >= 12
            assert _haversine_nm(12, -68, p["lat"], p["lon"]) >= 12


@pytest.mark.parametrize("semilla", range(1, 11))
def test_la_ruta_no_da_volantazos_de_mas_de_90_grados(semilla):
    armar_nav(vors=_red_vor(semilla, n=600))
    wps, _total, _leg = generate_route_auto(1, -80, 12, -68)
    la, lo = 1, -80
    for p in wps:
        diff = abs((_bearing(la, lo, p["lat"], p["lon"]) - _bearing(la, lo, 12, -68) + 180) % 360 - 180)
        assert diff <= 90
        la, lo = p["lat"], p["lon"]


def test_sin_vor_generate_route_auto_devuelve_none():
    armar_nav(vors=[])
    assert generate_route_auto(0, -80, 0, -60) == (None, 0.0, None)


# ---------------------------------------------------------------------------
# _path_len
# ---------------------------------------------------------------------------
def test_largo_de_ruta_sin_puntos_es_la_recta():
    assert _path_len(0, 0, [], 0, 1) == pytest.approx(_haversine_nm(0, 0, 0, 1))


def test_largo_de_ruta_suma_cada_tramo():
    wps = [{"lat": 0, "lon": 1}, {"lat": 0, "lon": 2}]
    assert _path_len(0, 0, wps, 0, 3) == pytest.approx(3 * _haversine_nm(0, 0, 0, 1))


# ---------------------------------------------------------------------------
# _resumen_aerovias y _comprimir
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("vias,esperado", [
    ([None, "UA1", "UA1", "UB2", "UB2", "UA1"], ["UA1", "UB2", "UA1"]),
    ([None, None], []),
    (["J1"], ["J1"]),
    (["J1", None, "J1"], ["J1"]),
    ([], []),
])
def test_resumen_de_aerovias_sin_repetidos_seguidos(vias, esperado):
    assert _resumen_aerovias([{"via": v} for v in vias]) == esperado


def _pts(n, cambios_cada=0):
    out = []
    for i in range(n):
        via = "UA%d" % (i // cambios_cada) if cambios_cada else "UA1"
        out.append({"id": "P%d" % i, "lat": 0.0, "lon": i * 0.1, "via": via})
    return out


@pytest.mark.parametrize("n", [0, 1, 2, 10, 28])
def test_una_ruta_corta_no_se_comprime(n):
    p = _pts(n)
    assert _comprimir(p, 0, 0) == p


@pytest.mark.parametrize("n", [29, 40, 100, 500])
@pytest.mark.parametrize("cambios", [0, 7, 20])
def test_al_comprimir_se_conservan_extremos_orden_y_cambios_de_aerovia(n, cambios):
    p = _pts(n, cambios)
    c = _comprimir(p, 0, 0)
    assert c[0] is p[0] and c[-1] is p[-1]
    idx = [p.index(x) for x in c]
    assert idx == sorted(idx)
    for i in range(1, n):
        if p[i]["via"] != p[i - 1]["via"]:
            assert p[i] in c


@pytest.mark.parametrize("n", [29, 40, 100, 500])
def test_sin_cambios_de_aerovia_la_ruta_comprimida_tiene_a_lo_sumo_28_puntos(n):
    assert len(_comprimir(_pts(n), 0, 0)) <= 28
