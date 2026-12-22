"""La torre asigna otra pista en vuelo: entender la orden y leer la que da el ATC del juego."""
import types

import pytest

import app as appmod
from server import copiloto


@pytest.mark.parametrize("texto,pista", [
    ("la torre me asignó la pista 02", "02"), ("me dieron la 02", "02"), ("cambia a la pista 2", "02"), ("cámbiame a la pista uno nueve", "19"),
    ("me asignaron la 14 izquierda", "14L"), ("cambia a la pista 14R", "14R"), ("vamos a aterrizar por la pista cero dos", "02"), ("Cambia a la pista 20", "20"),
    ("me toca la pista veinte", "20"),
    ("qué pista me toca", None), ("cuál pista uso", None), ("cambia la altura a 12000", None), ("cambia a la 10 mil", None), ("pon rumbo 020", None),
    ("cambia el rumbo a 20", None), ("cuánto mide la pista 02", None), ("vamos a 12 mil pies", None), ("cambia a la pista 45", None), ("faltan 20 minutos", None)])
def test_entiende_la_pista(texto, pista):
    assert copiloto.pista_asignada(texto) == pista


def test_el_copiloto_le_pasa_la_pista_a_la_pagina(cliente):
    d = cliente.post("/api/copiloto", json={"texto": "me asignaron la 02"}).get_json()
    assert (d["accion"], d["pista"]) == ("pista", "02")


def test_la_pista_del_atc():
    assert appmod._pista_atc(1.0, 372.4, 18520.3) == {"rumbo": 12.4, "m": 18520}
    assert appmod._pista_atc(0.0, 12.0, 100.0) is None and appmod._pista_atc(None, None, None) is None and appmod._pista_atc(1.0, 0.0, -1) is None


def test_las_que_no_trae_la_libreria_se_piden_por_su_nombre(monkeypatch):
    pedidas = []

    class R:
        outData = 1.0

        def __init__(self, deff, sm):
            self.deff, self.sm = deff, sm

        def _deff_test(self):
            return True
    monkeypatch.setattr(appmod, "Request", R, raising=False)
    aq = types.SimpleNamespace(find=lambda n: None, sm=types.SimpleNamespace(request_data=lambda r: pedidas.append(r.deff)))
    assert appmod._leer_sin_esperar(aq, "ATC_RUNWAY_DISTANCE", 3) == 1.0
    assert pedidas == [(b"ATC RUNWAY DISTANCE", b"meters")]
    assert appmod._leer_sin_esperar(aq, "NO_EXISTE", 3) is None
