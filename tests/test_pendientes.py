"""Fallos y funciones incompletas encontrados al escribir las pruebas.

Cada prueba dice cómo DEBERÍA comportarse la app. Hoy fallan, por eso están marcadas
`xfail(strict=True)`: pytest las cuenta como "falla esperada" y el conjunto sigue en verde.

Cuando se arregla uno, su prueba empieza a pasar y pytest la marca como error ("XPASS
strict"): eso es la señal para BORRAR la línea @pytest.mark.xfail de esa prueba. Así el
arreglo queda protegido para siempre.

(El del antimeridiano está en test_navdata.py, junto a las demás pruebas de VOR.)
"""
import pytest

from simfalso import SimFalso, conectar_sin_bucle


@pytest.mark.parametrize("radio", ["abc", "", "1e", "nan", "-5"])
def test_navdata_con_radio_ilegible_usa_el_de_por_defecto(cliente, nav_colombia, radio):
    r = cliente.get("/api/navdata?lat=6.16&lon=-75.42&radius=" + radio)
    assert r.status_code == 200 and r.get_json()["ready"] is True


@pytest.mark.parametrize("q", ["lat=95&lon=0", "lat=-91&lon=0", "lat=0&lon=181", "lat=0&lon=-200",
                               "lat=nan&lon=0", "lat=inf&lon=0"])
def test_el_teletransporte_rechaza_coordenadas_imposibles(cliente, monkeypatch, q):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/teleport?" + q).get_json()["ok"] is False
    assert not any(n == "PLANE_LATITUDE" for n, _v in sim.escritos)


@pytest.mark.parametrize("extra", ["hdg=nan", "alt=inf", "spd=nan"])
def test_un_rumbo_altura_o_velocidad_no_finitos_se_ignoran(cliente, monkeypatch, extra):
    """La posición sí se manda; el valor raro no llega al simulador."""
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/teleport?lat=4.7&lon=-74.1&" + extra).get_json()["ok"] is True
    assert any(n == "PLANE_LATITUDE" for n, _v in sim.escritos)
    assert all(v == v and v not in (float("inf"), float("-inf"))
               for _n, v in sim.escritos if isinstance(v, float))
