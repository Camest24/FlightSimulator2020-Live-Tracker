"""Cómo salen las respuestas (server/entrega.py): conexión que se reusa, compresión y qué guarda el navegador."""
import gzip
import http.client
import json
import socket
import ssl
import threading
import time

import pytest
from flask import Flask, jsonify, request

from server import entrega


@pytest.fixture
def servidor(tmp_path):
    (tmp_path / "a.js").write_text("// hola\n" * 900, encoding="utf-8")
    (tmp_path / "f.bin").write_bytes(b"\x01\x02" * 4000)
    app = Flask("prueba", static_folder=str(tmp_path), static_url_path="/static")
    app.after_request(entrega.preparar)
    app.add_url_rule("/datos", "datos", lambda: jsonify(lista=["pasajero"] * 600))
    app.add_url_rule("/chico", "chico", lambda: jsonify(ok=True))
    app.add_url_rule("/eco", "eco", lambda: jsonify(n=len(request.get_data())), methods=["POST"])
    app.add_url_rule("/sordo", "sordo", lambda: "no leí nada", methods=["POST"])
    app.add_url_rule("/falla", "falla", lambda: 1 / 0)
    prendidos = []

    def prender(ssl_context=None):
        s = entrega.crear(app, "127.0.0.1", 0, ssl_context)
        s.log = lambda *a: None
        threading.Thread(target=s.serve_forever, daemon=True).start()
        prendidos.append(s)
        return s.server_port
    prender.carpeta = tmp_path
    yield prender
    for s in prendidos:
        s.shutdown()
        s.server_close()


def pide(c, ruta, metodo="GET", cuerpo=None, **cab):
    c.request(metodo, ruta, cuerpo, {k.replace("_", "-"): v for k, v in cab.items()})
    r = c.getresponse()
    return r, r.read()


def test_la_misma_conexion_sirve_para_todo(servidor):
    c = http.client.HTTPConnection("127.0.0.1", servidor(), timeout=5)
    pide(c, "/chico")
    enchufe = c.sock
    assert json.loads(pide(c, "/eco", "POST", b"x" * 5000)[1]) == {"n": 5000}
    assert pide(c, "/sordo", "POST", b"GET /chico HTTP/1.1\r\n\r\n" * 50)[1].decode() == "no leí nada"
    assert pide(c, "/nada")[0].status == 404 and pide(c, "/falla")[0].status == 500
    assert pide(c, "/chico", "HEAD")[1] == b""
    assert json.loads(pide(c, "/chico")[1]) == {"ok": True} and c.sock is enchufe


def test_muchos_a_la_vez_y_sin_demoras_raras(servidor):
    puerto, malas = servidor(), []

    def uno():
        c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=10)
        for n in range(40):
            if json.loads(pide(c, "/eco", "POST", b"y" * n)[1]) != {"n": n}:
                malas.append(n)
    hilos = [threading.Thread(target=uno) for _ in range(12)]
    t = time.monotonic()
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert not malas and time.monotonic() - t < 10


def test_una_conexion_muda_no_congela_a_los_demas(servidor):
    puerto = servidor("adhoc")
    muda = socket.create_connection(("127.0.0.1", puerto))
    try:
        c = http.client.HTTPSConnection("127.0.0.1", puerto, timeout=5, context=ssl._create_unverified_context())
        assert json.loads(pide(c, "/chico")[1]) == {"ok": True}
        enchufe = c.sock
        assert pide(c, "/datos")[0].status == 200 and c.sock is enchufe
    finally:
        muda.close()


def test_comprime_lo_que_vale_la_pena(servidor):
    c = http.client.HTTPConnection("127.0.0.1", servidor(), timeout=5)
    for ruta in ("/datos", "/static/a.js", "/static/a.js"):
        entero, comprimido = pide(c, ruta), pide(c, ruta, Accept_Encoding="gzip")
        assert comprimido[0].headers["Content-Encoding"] == "gzip" and "Content-Encoding" not in entero[0].headers
        assert gzip.decompress(comprimido[1]) == entero[1] and len(comprimido[1]) * 4 < len(entero[1])
    for ruta in ("/chico", "/static/f.bin"):
        assert "Content-Encoding" not in pide(c, ruta, Accept_Encoding="gzip")[0].headers
    r, d = pide(c, "/static/f.bin", Range="bytes=2-5")
    assert r.status == 206 and d == b"\x01\x02\x01\x02"


def test_no_baja_dos_veces_lo_mismo_ni_muestra_algo_viejo(servidor):
    c = http.client.HTTPConnection("127.0.0.1", servidor(), timeout=5)
    r, _ = pide(c, "/static/a.js", Accept_Encoding="gzip")
    assert "no-store" not in r.headers["Cache-Control"] and "max-age" not in r.headers["Cache-Control"]
    igual, d = pide(c, "/static/a.js", Accept_Encoding="gzip", If_None_Match=r.headers["ETag"])
    assert igual.status == 304 and d == b""
    (servidor.carpeta / "a.js").write_text("// nuevo\n" * 700, encoding="utf-8")
    otro, d = pide(c, "/static/a.js", Accept_Encoding="gzip", If_None_Match=r.headers["ETag"])
    assert otro.status == 200 and gzip.decompress(d).startswith(b"// nuevo")
    assert pide(c, "/datos")[0].headers["Cache-Control"] == "no-store"
