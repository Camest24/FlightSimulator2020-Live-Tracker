"""Reiniciar la app volando no cambia a los pasajeros (server/en_vuelo.py)."""
import pickle

import pytest

from server import cabina, en_vuelo

VOLANDO = {"connected": True, "aircraft": "A320 Avianca", "lat": 14.0, "lon": -83.0, "sim_rate": 8.0}


@pytest.fixture
def archivo(tmp_path, monkeypatch):
    monkeypatch.setattr(en_vuelo, "ARCHIVO", str(tmp_path / "v.bin"))
    en_vuelo._reloj.update(guardado=0.0, pendiente=None)
    cabina.reiniciar()
    yield
    en_vuelo._reloj.update(guardado=0.0, pendiente=None)
    cabina.reiniciar()


def _vuelo_a_medias():
    p = cabina._pasajeros
    p.humor, p.nombres, p.especial_dichos = 74, {"1A": "Ana"}, {"tierra"}
    p.puntos = [("vuelo", "Curva brusca", -9)]
    cabina._detector.fase = "crucero"
    cabina._crucero.servicio = True
    cabina.cabina.update(fase="crucero", ultimo_id=15)
    gente = dict(p.asientos)
    en_vuelo.guardar(VOLANDO, 1000.0)
    cabina.reiniciar()
    en_vuelo.abrir(1020.0)
    return gente


def test_vuelve_igual(archivo):
    gente = _vuelo_a_medias()
    assert en_vuelo.retomar({"connected": False}, 1021.0) is True        # todavía sin avión: esperar
    assert en_vuelo.retomar(dict(VOLANDO, lat=14.3), 1022.0) is False
    p = cabina._pasajeros
    assert (p.asientos, p.humor, p.nombres, p.resumen()["puntaje"]) == (gente, 74, {"1A": "Ana"}, 91)
    assert cabina._detector.fase == "crucero" and cabina._crucero.servicio and cabina.cabina["ultimo_id"] == 15
    assert cabina._detector.en_pista is cabina.en_pista


@pytest.mark.parametrize("cambio", [{"aircraft": "Otro"}, {"lat": 40.0}])
def test_otro_vuelo_empieza_de_cero(archivo, cambio):
    _vuelo_a_medias()
    assert en_vuelo.retomar(dict(VOLANDO, **cambio), 1022.0) is False
    assert cabina._pasajeros.humor != 74 and cabina._detector.fase is None


def test_viejo_roto_o_con_otras_clases_se_ignora(archivo):
    _vuelo_a_medias()
    en_vuelo.abrir(1000.0 + en_vuelo.VIGENCIA_S + 1)
    assert en_vuelo._reloj["pendiente"] is None
    for malo in (b"xx", pickle.dumps(pytest.raises)):
        with open(en_vuelo.ARCHIVO, "wb") as f:
            f.write(malo)
        en_vuelo.abrir(1001.0)
        assert en_vuelo._reloj["pendiente"] is None
