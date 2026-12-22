"""Jornadas realistas y variadas (2026-12-21, el usuario las encontraba cortas): tipos de día
con límites inspirados en el FDP de EASA, sin repetir el mismo tres días seguidos, y pernocta
cuando el día termina fuera de base."""
import random

import pytest

from server import despacho, flota

from test_despacho import FLOTA_TXT


@pytest.fixture
def mi_flota():
    entradas, _ = flota.leer_texto(FLOTA_TXT)
    return flota.resumen(entradas)


def test_fdp():
    f = despacho.limite_fdp_min
    assert (f(1), f(2), f(4), f(10)) == (780, 780, 720, 540)


def test_no_tres_iguales():
    for s in range(50):
        rnd = random.Random(s)
        assert despacho.elegir_tipo_dia("troncal", 8, rnd, ["tipico", "tipico"]) != "tipico"
        assert despacho.elegir_tipo_dia("troncal", 8, rnd, []) in despacho.TIPOS_DIA


def test_tipos_por_clase():
    vistos = {c: {despacho.elegir_tipo_dia(c, 8, random.Random(s), []) for s in range(200)}
              for c in ("regional", "troncal", "largo_alcance")}
    assert vistos["regional"] == {"corto", "tipico", "pesado"}
    assert vistos["troncal"] == {"corto", "tipico", "ida_vuelta"}
    assert vistos["largo_alcance"] == {"corto", "largo_radio"}
    # Empezar de noche: nada de días largos
    assert {despacho.elegir_tipo_dia("regional", 19, random.Random(s), []) for s in range(50)} == {"corto"}


def test_ida_vuelta_vuelve(mi_flota):
    v = despacho.generar_viaje("avianca", "SKBO", mi_flota, 3, hora_sim=8 * 3600, tipo_dia="ida_vuelta")
    assert v["tipo_dia"] == "ida_vuelta" and len(v["tramos"]) == 2
    assert v["tramos"][1]["destino"] == v["tramos"][0]["origen"] == "SKBO"
    assert v["pernocta"] is False


def test_largo_radio_un_tramo(mi_flota):
    v = despacho.generar_viaje("avianca", "SKBO", mi_flota, 4, hora_sim=8 * 3600, tipo_dia="largo_radio")
    assert len(v["tramos"]) == 1 and v["tramos"][0]["bloque_min"] <= 840


def test_variacion(mi_flota):
    tipos = {despacho.generar_viaje("avianca", "SKBO", mi_flota, s, hora_sim=8 * 3600)["tipo_dia"]
             for s in range(60)}
    assert len(tipos) >= 3


def test_pernocta(mi_flota):
    for s in range(80):
        v = despacho.generar_viaje("avianca", "SKBO", mi_flota, s, hora_sim=8 * 3600)
        fuera = v["tramos"][-1]["destino"] not in despacho.bases("avianca")
        assert v["pernocta"] is fuera
        if fuera:
            return
    pytest.fail("ningún día terminó fuera de base")


def test_asignar_recuerda_los_tipos_de_dia(mi_flota):
    est = despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", mi_flota, "2026-12-21", 5, hora_sim=8 * 3600)
    assert est["tipos_dia_recientes"] == [est["viaje"]["tipo_dia"]]


def test_tramos_con_coordenadas_de_origen(mi_flota):
    # Para "Ver ruta" de cada tramo en el panel (2026-12-21)
    v = despacho.generar_viaje("avianca", "SKBO", mi_flota, 3, hora_sim=8 * 3600)
    for t in v["tramos"]:
        assert isinstance(t["origen_lat"], float) and isinstance(t["origen_lon"], float)
