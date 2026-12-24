"""Dos copias de la app no pueden escribir en la misma carpeta ni quedarse con el mismo puerto.

Pasaba con iniciar.bat abierto y MSFS lanzando la suya (auditoría del 2026-12-24): Windows dejaba a las dos en el
5001, y las dos anotaban el mismo vuelo en los mismos archivos."""
import http.client
import os
import re
import socket
import subprocess
import sys
import threading
import time

import pytest
from flask import Flask

from server import archivos, entrega

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def soltar():
    antes = len(archivos._tomadas)
    yield
    while len(archivos._tomadas) > antes:
        archivos._tomadas.pop().close()


def _otra_copia(carpeta):
    codigo = ("import sys; sys.path.insert(0, sys.argv[1]); from server import archivos; "
              "print(archivos.tomar(sys.argv[2], 0), flush=True); sys.stdin.read()")
    p = subprocess.Popen([sys.executable, "-c", codigo, RAIZ, str(carpeta)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True)
    return p, p.stdout.readline().strip()


def test_la_carpeta_de_datos_es_de_una_sola_copia(tmp_path):
    otra, tomo = _otra_copia(tmp_path)
    try:
        assert tomo == "True"
        assert archivos.tomar(str(tmp_path), 0) is False
        aparte = tmp_path / "prueba"            # la de prueba usa su propia carpeta: no se estorban
        assert archivos.tomar(str(aparte), 0) is True
    finally:
        otra.kill()                              # como taskkill /F: sin poder despedirse
        otra.wait()
    assert archivos.tomar(str(tmp_path), 5) is True


def test_espera_a_la_que_se_esta_cerrando(tmp_path):
    otra, tomo = _otra_copia(tmp_path)
    assert tomo == "True"
    threading.Timer(.6, otra.kill).start()
    try:
        assert archivos.tomar(str(tmp_path), 10) is True
    finally:
        otra.wait()


@pytest.mark.parametrize("ruta,antes_de", [
    ("app.py", ["_cuadrar_piloto()", "load_current_flight()", "telemetry_loop)", "entrega.servir("]),
    ("tools/prueba_cabina.py", ["appmod._cuadrar_piloto()", "despacho.cargar()", "load_current_flight()", "entrega.servir("])])
def test_se_toma_antes_de_leer_o_escribir_nada(ruta, antes_de):
    with open(os.path.join(RAIZ, ruta), encoding="utf-8") as f:
        fuente = f.read()
    principal = fuente[re.search(r'^(if __name__ == "__main__":|def main\(\):)', fuente, re.M).start():]
    toma = principal.index("archivos.tomar(")
    assert all(toma < principal.index(x) for x in antes_de)


# ---------------------------------------------------------------------------
# El puerto
# ---------------------------------------------------------------------------
@pytest.fixture
def pagina():
    app = Flask("prueba")
    app.add_url_rule("/", "raiz", lambda: "hola")
    return app


def test_dos_servidores_no_comparten_el_puerto(pagina):
    uno = entrega.crear(pagina, "127.0.0.1", 0)
    try:
        with pytest.raises(OSError):
            entrega.crear(pagina, "127.0.0.1", uno.server_port)
        with socket.socket() as viejo:           # tampoco uno que lo pida «compartido», como hace Flask solo
            viejo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with pytest.raises(OSError):
                viejo.bind(("127.0.0.1", uno.server_port))
    finally:
        uno.server_close()


def test_con_el_puerto_ocupado_sigue_viva_y_entra_cuando_se_libera(pagina, monkeypatch, capsys):
    monkeypatch.setattr(entrega, "REINTENTO_S", .05)
    creados, crear = [], entrega.crear
    monkeypatch.setattr(entrega, "crear", lambda *a: creados.append(crear(*a)) or creados[-1])
    ocupa = entrega.crear(pagina, "127.0.0.1", 0)
    puerto = ocupa.server_port
    hilo = threading.Thread(target=entrega.servir, args=(pagina, "127.0.0.1", puerto), daemon=True)
    hilo.start()
    time.sleep(.4)
    assert hilo.is_alive() and len(creados) == 1
    ocupa.server_close()
    for _ in range(100):
        if len(creados) > 1:
            break
        time.sleep(.05)
    c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    c.request("GET", "/")
    assert c.getresponse().read() == b"hola"
    creados[-1].shutdown()
    hilo.join(5)
    assert capsys.readouterr().out.count(str(puerto)) == 1       # lo dice una vez, no en cada intento


def test_otro_error_del_puerto_no_se_calla(pagina):
    with pytest.raises(OSError):
        entrega.servir(pagina, "203.0.113.9", 5001)              # una dirección que no es de este equipo
