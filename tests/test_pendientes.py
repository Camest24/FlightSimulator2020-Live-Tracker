"""Fallos y funciones incompletas encontrados al escribir las pruebas.

Cada prueba dice cómo DEBERÍA comportarse la app. Hoy fallan, por eso están marcadas
`xfail(strict=True)`: pytest las cuenta como "falla esperada" y el conjunto sigue en verde.

Cuando se arregla uno, su prueba empieza a pasar y pytest la marca como error ("XPASS
strict"): eso es la señal para BORRAR la línea @pytest.mark.xfail de esa prueba. Así el
arreglo queda protegido para siempre.

(El del antimeridiano está en test_navdata.py, junto a las demás pruebas de VOR.)
"""
import pytest

from server import core
from simfalso import SimFalso, correr_telemetria, conectar_sin_bucle


@pytest.mark.xfail(strict=True, reason="INCOMPLETO: la guía de vuelo (altAP() en flight-progress.js) usa "
                   "la altura del piloto automático como crucero ('Crucero (tu AP)'), pero desde el commit "
                   "95fae2b (30-oct) telemetry_loop ya no lee el AP: state['ap'] queda siempre en None. "
                   "Opción A: leer AUTOPILOT_ALTITUDE_LOCK_VAR cada 3 s (SIMVARS_CADA_3S) y publicar "
                   "state['ap'] = {'alt': ...}. Opción B: borrar altAP() y la fuente 'ap' del JS.")
def test_la_altura_del_piloto_automatico_llega_a_la_guia_de_vuelo(monkeypatch, reloj):
    sim = SimFalso(AUTOPILOT_ALTITUDE_LOCK_VAR=35000.0, SIM_ON_GROUND=0)
    correr_telemetria(monkeypatch, reloj, sim, 40)
    assert core.state["ap"] is not None and core.state["ap"].get("alt") == 35000.0


@pytest.mark.xfail(strict=True, reason="BUG: /api/navdata?radius=abc revienta con error 500 "
                   "(float() sin try). Debería usar el radio por defecto (120).")
@pytest.mark.parametrize("radio", ["abc", "", "1e"])
def test_navdata_con_radio_ilegible_usa_el_de_por_defecto(cliente, nav_colombia, radio):
    r = cliente.get("/api/navdata?lat=6.16&lon=-75.42&radius=" + radio)
    assert r.status_code == 200 and r.get_json()["ready"] is True


@pytest.mark.xfail(strict=True, reason="ROBUSTEZ: el teletransporte acepta latitudes y longitudes "
                   "imposibles y se las manda al simulador.")
@pytest.mark.parametrize("q", ["lat=95&lon=0", "lat=-91&lon=0", "lat=0&lon=181", "lat=0&lon=-200",
                               "lat=nan&lon=0", "lat=inf&lon=0"])
def test_el_teletransporte_rechaza_coordenadas_imposibles(cliente, monkeypatch, q):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/teleport?" + q).get_json()["ok"] is False
    assert not any(n == "PLANE_LATITUDE" for n, _v in sim.escritos)
