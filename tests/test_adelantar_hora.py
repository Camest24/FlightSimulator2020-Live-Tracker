"""Adelantar el reloj del juego hasta el tramo que sigue, y las fotos que se bajan al asignar el viaje."""
import pytest

import app as appmod
from server import cabina, core, despacho
from tests.test_ciclo_de_vuelo import _jornada

LOCAL = 8 * 3600


@pytest.fixture
def puesto(nav_colombia, monkeypatch):
    est = _jornada("SKRG", "SKBO", "SKSP")
    est["viaje"]["tramos"][0].update(std=LOCAL + 5400, sta=LOCAL + 9000)
    despacho.guardar(est)
    core.state.update(connected=True, on_ground=True, gs=0, local_time=LOCAL, zulu_time=LOCAL + 5 * 3600, zulu_dia=358)
    puestas = []
    monkeypatch.setattr(appmod, "set_sim_time", lambda h, m, dia=None: puestas.append((h, m, dia)) or True)
    return puestas


def test_deja_el_reloj_diez_minutos_antes_de_salir(cliente, puesto):
    assert cliente.get("/api/despacho").get_json()["adelanto"] == LOCAL + 4800          # 9:20 para salir a las 9:30
    r = cliente.post("/api/despacho/adelantar")
    assert r.status_code == 200 and r.get_json()["hora_nueva"] == LOCAL + 4800 and puesto == [(14, 20, None)]


def test_pasada_la_medianoche_utc_cambia_tambien_el_dia(cliente, puesto):
    core.state.update(local_time=18.5 * 3600, zulu_time=23.5 * 3600)
    est = despacho.cargar()
    est["viaje"]["tramos"][0].update(std=20 * 3600, sta=21 * 3600)
    despacho.guardar(est)
    cliente.post("/api/despacho/adelantar")
    assert puesto == [(0, 50, 359)]


@pytest.mark.parametrize("cambio,std", [({"on_ground": False}, 5400), ({"gs": 12}, 5400), ({"local_time": None}, 5400), ({}, 900), ({}, -1800)])
def test_cuando_no_se_puede_o_no_hace_falta_no_toca_el_reloj(cliente, puesto, cambio, std):
    est = despacho.cargar()
    est["viaje"]["tramos"][0].update(std=LOCAL + std)
    despacho.guardar(est)
    core.state.update(cambio)
    r = cliente.post("/api/despacho/adelantar")
    assert r.status_code == 409 and r.get_json()["motivo"] and not puesto


def test_no_mientras_baja_la_gente(cliente, puesto, monkeypatch):
    monkeypatch.setattr(cabina, "bajando", lambda: True)
    assert cliente.post("/api/despacho/adelantar").status_code == 409 and not puesto


def test_si_el_juego_no_deja_se_dice(cliente, puesto, monkeypatch):
    monkeypatch.setattr(appmod, "set_sim_time", lambda *a: False)
    assert cliente.post("/api/despacho/adelantar").status_code == 503


def test_con_el_viaje_asignado_ya_se_bajan_las_fotos_una_sola_vez(cliente, puesto, monkeypatch):
    pedidas = []

    class Hilo:
        def __init__(self, target, daemon=None):
            self.start = target
    monkeypatch.setattr(appmod.destinos.threading, "Thread", Hilo)
    monkeypatch.setattr(appmod.destinos, "fotos", lambda icao, *a: pedidas.append(icao) or [])
    cliente.get("/api/despacho")
    cliente.get("/api/despacho")
    assert pedidas == ["SKBO", "SKSP"]


def test_la_gente_sube_solo_en_la_puerta_de_salida(monkeypatch):
    monkeypatch.setitem(cabina.cabina, "fase", "puerta")
    monkeypatch.setattr(cabina._pasajeros, "toco", False)
    monkeypatch.setattr(cabina._pasajeros, "desembarque", None)
    assert cabina.embarcando()
    monkeypatch.setattr(cabina._pasajeros, "desembarque", {"completado": True})
    assert not cabina.embarcando()
