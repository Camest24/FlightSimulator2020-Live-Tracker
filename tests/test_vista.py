"""El copiloto mira la pantalla (server/vista.py): solo cuando se lo piden, y sin guardar la foto."""
import io
import json
import urllib.error
import urllib.request

import pytest

from server import copiloto, lecciones, pasajeros, vista


@pytest.mark.parametrize("frase", [
    "Mira mi pantalla", "mira la pantalla y dime que boton toco", "que ves?", "Mira", "oye mira el panel de arriba", "¿ves el FCU?",
    "échale un ojo al tablero", "puedes ver mi cabina", "tómale una foto al panel"])
def test_pide_mirar(frase):
    assert vista.pide_mirar(frase)


@pytest.mark.parametrize("frase", [
    "¿cómo la ves?", "como ves el vuelo", "¿qué botón es?", "a que altura voy", "mira el METAR", "¿cómo activo el autopiloto?",
    "sube a 12000", "revisa el combustible", "¿cómo está el avión?", "mira a ver cuanto falta", "Siguiente", "cuantas veces has volado"])
def test_sin_pedirlo_no_hay_foto(cliente, monkeypatch, frase):
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: (None, None))
    assert not vista.pide_mirar(frase)
    assert cliente.post("/api/copiloto", json={"texto": frase}).get_json()["intencion"] != "mirar"   # conftest falla si hay foto


def _gemini(monkeypatch, respuestas):
    pedidos = []

    def abrir(req, timeout=None):
        pedidos.append(req)
        r = respuestas[len(pedidos) - 1]
        if isinstance(r, int):
            raise urllib.error.HTTPError(req.full_url, r, "x", {}, None)
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": r}]}}]}).encode())
    monkeypatch.setenv("GEMINI_API_KEY", "clave-x")
    monkeypatch.setattr(vista, "foto", lambda *a: b"jpg")
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    return pedidos


def test_si_el_grande_esta_ocupado_contesta_el_otro(cliente, monkeypatch):
    pedidos = _gemini(monkeypatch, [503, "Toca **AP1**, arriba al centro."])
    d = cliente.post("/api/copiloto", json={"texto": "mira mi pantalla, ¿qué toco?"}).get_json()
    assert (d["intencion"], d["texto"]) == ("mirar", "Toca AP1, arriba al centro.") and len(pedidos) == 2
    assert all("clave-x" not in p.full_url for p in pedidos)


@pytest.mark.parametrize("codigos,dice", [([429, 429], "cupo"), ([400, 400], "clave"), ([503, 503], "ocupado")])
def test_si_no_contesta_dice_por_que(cliente, monkeypatch, codigos, dice):
    _gemini(monkeypatch, codigos)
    d = cliente.post("/api/copiloto", json={"texto": "mira mi pantalla"}).get_json()
    assert d["ok"] and dice in d["texto"]


def test_sin_clave_ni_siquiera_toma_la_foto(cliente, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert "poner-clave" in cliente.post("/api/copiloto", json={"texto": "mira mi pantalla"}).get_json()["texto"]


def test_ofrece_mirar_cuando_no_sabe_el_boton(cliente, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(copiloto, "preguntar_ia", lambda *a: copiloto.NO_SE_CABINA)
    d = cliente.post("/api/copiloto", json={"texto": "y eso amarillo para que es"}).get_json()
    assert d["botones"] == [vista.MIRA] and vista.pide_mirar(vista.MIRA)


def test_en_una_clase_sabe_el_paso(cliente, monkeypatch):
    pedidos = _gemini(monkeypatch, ["Vas bien."])
    lecciones.actual.update(clave="fcu", paso=2)
    try:
        d = cliente.post("/api/copiloto", json={"texto": "mira mi pantalla"}).get_json()
    finally:
        lecciones.actual.update(clave=None, paso=0)
    assert "anillo de afuera" in json.loads(pedidos[0].data)["contents"][0]["parts"][1]["text"]
    assert d["botones"] == lecciones.BOTONES
