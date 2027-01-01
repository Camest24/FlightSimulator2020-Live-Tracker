"""El menú de iniciar-prueba.bat (tools/iniciar_prueba.py): que cada opción lleve a algo que existe y que no cierre la app de verdad sin permiso."""
import os
import sys

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "tools"))
import iniciar_prueba as ip  # noqa: E402

ULTIMO, PRUEBAS = ip.leer()


@pytest.mark.parametrize("p", [ULTIMO] + PRUEBAS, ids=lambda p: p.get("id", "ultimo"))
def test_cada_opcion_lleva_a_algo_que_existe(p):
    camino = p["pagina"].split("?")[0]
    if camino.startswith("/static/"):
        assert os.path.isfile(RAIZ + camino)
    else:
        assert camino in ("/", "/ipad")
    assert os.path.isfile(os.path.join(RAIZ, (p.get("programa") or ip.PRUEBA)[0]))
    if "?abre=" in p["pagina"] and "#" not in p["pagina"]:
        with open(os.path.join(RAIZ, "templates", "index.html"), encoding="utf-8") as f:
            assert 'data-p="%s"' % p["pagina"].split("?abre=")[1] in f.read()


def test_se_escoge_por_numero_por_nombre_o_con_enter():
    assert ip.escoger("", ULTIMO, PRUEBAS) is ULTIMO
    assert ip.escoger(" 1 ", ULTIMO, PRUEBAS) is PRUEBAS[0]
    assert ip.escoger("Spotting", ULTIMO, PRUEBAS)["id"] == "spotting"
    assert ip.escoger("", None, PRUEBAS) is PRUEBAS[0]
    assert ip.escoger("99", ULTIMO, PRUEBAS) is None and ip.escoger("hola", ULTIMO, PRUEBAS) is None
    assert len({p["id"] for p in PRUEBAS}) == len(PRUEBAS)


def test_la_direccion_aguanta_tildes_y_espacios():
    assert ip.enlace("https://localhost:5001", "/a.html?s=Rotación&x=Fin de pista") == "https://localhost:5001/a.html?s=Rotaci%C3%B3n&x=Fin%20de%20pista"


@pytest.mark.parametrize("linea, responde, cierra, pregunta", [
    ('python "C:/x/tools/prueba_cabina.py"', None, True, False),
    ("python app.py --debug", None, True, False),
    ("python app.py", "n", False, True),          # MSFS volando: sin permiso no se cierra
    ("python app.py", "s", True, True),
    ("otra-cosa.exe", "", False, True),
])
def test_no_cierra_la_app_de_verdad_sin_permiso(monkeypatch, linea, responde, cierra, pregunta):
    matados, preguntas = [], []
    monkeypatch.setattr(ip, "ocupantes", lambda _p: [(77, linea)])
    monkeypatch.setattr(ip.subprocess, "run", lambda c, **_k: matados.append(c))
    assert ip.despejar(5001, lambda t: preguntas.append(t) or responde) is cierra
    assert bool(matados) is cierra and bool(preguntas) is pregunta


def test_lo_que_el_modo_prueba_cambia_en_la_pagina_sigue_ahi():
    # prueba_cabina lo cambia con un replace: si la plantilla cambia, «¿Quién vuela hoy?» volvería a salir sin avisar
    with open(os.path.join(RAIZ, "templates", "index.html"), encoding="utf-8") as f:
        assert f.read().count('<div id="perfil-picker">') == 1
    with open(os.path.join(RAIZ, "tools", "prueba_cabina.py"), encoding="utf-8") as f:
        panel = f.read()
    # Yendo directo a un menú, el tutorial no arranca: devolvía el avión a la puerta
    assert "let paso = abre ? 'fin'" in panel
