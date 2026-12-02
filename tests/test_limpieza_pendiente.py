"""Lista de chequeo de la limpieza: cada prueba describe algo que tiene que DESAPARECER.

Hoy fallan (todavía está todo), por eso van con xfail(strict=True). A medida que se borra
cada cosa, su prueba pasa, pytest avisa "XPASS(strict)" y hay que borrar la línea
@pytest.mark.xfail de esa prueba. Cuando no quede ningún xfail acá, la limpieza terminó.

IMPORTANTE: el botón 3D NO se borra (ver test_protecciones.py).
"""
import os

import pytest

import app as appmod
from server import core

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _existe(ruta):
    return os.path.exists(os.path.join(RAIZ, ruta))


def _limpieza(motivo):
    return pytest.mark.xfail(strict=True, reason="LIMPIEZA PENDIENTE: " + motivo)


# ---- Clima (METAR): se consulta cada 2 min pero ninguna pantalla lo muestra ----
@_limpieza("borrar server/weather.py")
def test_no_existe_el_modulo_del_clima():
    assert not _existe("server/weather.py")


@_limpieza("sacar 'weather' de state en server/core.py y de telemetry_loop")
def test_el_estado_no_tiene_clima():
    assert "weather" not in core.state


@_limpieza("borrar _update_weather, last_weather_fetch y el import de fetch_nearest_metar en app.py")
@pytest.mark.parametrize("nombre", ["_update_weather", "fetch_nearest_metar", "last_weather_fetch"])
def test_app_ya_no_tiene_nada_del_clima(nombre):
    assert not hasattr(appmod, nombre)


# ---- Órdenes al simulador que ningún botón usa ----
@_limpieza("borrar la ruta y la función que no usa ningún botón")
@pytest.mark.parametrize("ruta,metodo", [
    ("/api/ap", "post"),            # piloto automático (set_autopilot)
    ("/api/set", "post"),           # ajuste manual de altura/rumbo (set_aircraft)
    ("/api/camera_test", "get"),    # experimento viejo de cámara (camera_jump_to, función obsoleta)
    ("/api/parseroute", "post"),    # pegar una ruta escrita: ya no hay pantalla para eso
])
def test_rutas_sin_uso_ya_no_existen(cliente, ruta, metodo):
    assert getattr(cliente, metodo)(ruta).status_code == 404


@_limpieza("borrar set_autopilot, set_aircraft, camera_jump_to y la variable global sim_raw")
@pytest.mark.parametrize("nombre", ["set_autopilot", "set_aircraft", "camera_jump_to", "sim_raw"])
def test_funciones_sin_uso_ya_no_existen(nombre):
    assert not hasattr(appmod, nombre)


@_limpieza("sacar de state los campos que ya nadie llena ni muestra")
@pytest.mark.parametrize("campo", ["flaps_pct", "flaps_index", "spoilers_pct", "parking_brake"])
def test_el_estado_no_tiene_campos_muertos(campo):
    assert campo not in core.state


# ---- Tráfico IA, AIG, JetPhotos y SimBridge ----
@_limpieza("borrar el tráfico IA y todo lo que colgaba de él")
@pytest.mark.parametrize("archivo", [
    "server/traffic.py", "server/aig_fp.py", "server/jetphotos.py", "server/simbridge.py",
    "static/js/traffic.js", "tools/aig_modo.py", "tools/jetphotos-api", "docs/TRAFFIC-UPDATE.md",
])
def test_archivos_del_trafico_ya_no_existen(archivo):
    assert not _existe(archivo)


@_limpieza("borrar las rutas del tráfico y de las fotos en app.py")
@pytest.mark.parametrize("ruta", ["/api/traffic", "/api/jetphoto", "/api/jetphoto_status"])
def test_rutas_del_trafico_ya_no_existen(cliente, ruta):
    assert cliente.get(ruta).status_code == 404


@_limpieza("sacar el <script> de traffic.js de templates/index.html")
def test_la_pagina_ya_no_carga_traffic_js():
    with open(os.path.join(RAIZ, "templates", "index.html"), encoding="utf-8") as f:
        assert "traffic.js" not in f.read()


# ---- Archivos sobrantes ----
@_limpieza("borrar el modelo 3D que ya nada usa (15 MB)")
def test_no_queda_el_modelo_3d_del_avion():
    assert not _existe("static/assets/a320_fixed.glb")


@_limpieza("borrar la copia vieja del HTML")
def test_no_queda_la_copia_vieja_del_html():
    # En la PC del usuario la copia se renombró a .bak-prediseno.html: cuentan los dos nombres.
    assert not _existe("templates/index.html.bak-prediseno")
    assert not _existe("templates/index.html.bak-prediseno.html")
