"""Cosas que la limpieza NO puede romper. Si alguna de estas falla, se borró de más.
"""
import os
import re

import pytest

import app as appmod

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding="utf-8") as f:
        return f.read()


# ---- El botón 3D se usa mucho: se queda ----
def test_el_boton_3d_sigue_en_la_pagina():
    assert 'id="btn-3d"' in _leer("templates/index.html")


def test_el_boton_3d_sigue_inclinando_el_mapa():
    js = "\n".join(_leer("static/js/" + f) for f in os.listdir(os.path.join(RAIZ, "static", "js")))
    assert "btn-3d" in js and "function tiltTo" in js


# ---- La demo de Medellín usa estos atributos de app.py ----
@pytest.mark.parametrize("nombre", ["state", "lock", "route", "app"])
def test_la_demo_sigue_encontrando_lo_que_usa_en_app(nombre):
    assert hasattr(appmod, nombre)


# ---- El frontend son scripts clásicos que comparten variables: orden fijo, sin módulos ----
def _scripts():
    return re.findall(r'<script src="/static/js/([^"]+)"', _leer("templates/index.html"))


def test_ningun_script_propio_es_type_module():
    assert 'type="module"' not in _leer("templates/index.html")


def test_cada_script_de_la_pagina_existe():
    for s in _scripts():
        assert os.path.exists(os.path.join(RAIZ, "static", "js", s)), s


@pytest.mark.parametrize("antes,despues", [
    ("map-setup.js", "plane-3d.js"), ("plane-3d.js", "geo-utils.js"), ("geo-utils.js", "flight-progress.js"),
    ("flight-progress.js", "flightplan.js"), ("flightplan.js", "telemetry.js"),
    ("telemetry.js", "graph-panel.js"), ("graph-panel.js", "tools-ui.js"),
    ("tools-ui.js", "despacho.js"),   # usa genRoute, cur y showToast de los de antes
    ("despacho.js", "cabina.js"), ("cabina.js", "pasajeros.js"),
    ("pasajeros.js", "perfiles.js"), ("perfiles.js", "copiloto.js"), ("copiloto.js", "pasaporte.js"), ("pasaporte.js", "avion.js"), ("avion.js", "plan.js"), ("plan.js", "tierra.js"), ("tierra.js", "asiento.js"), ("asiento.js", "vistas.js"), ("vistas.js", "ventanilla.js"), ("ventanilla.js", "partir.js"), ("partir.js", "suelo.js"), ("suelo.js", "puestos.js"),
])
def test_los_scripts_se_cargan_en_el_orden_de_siempre(antes, despues):
    """Si se renombra un archivo (ej. plane-3d.js), actualizar esta lista también."""
    s = _scripts()
    assert s.index(antes) < s.index(despues)


# ---- Rutas que la interfaz usa: tienen que seguir respondiendo ----
@pytest.mark.parametrize("ruta,metodo", [
    ("/", "get"), ("/api/state", "get"), ("/api/route", "get"), ("/api/history", "get"),
    ("/api/history/delete?id=1", "post"), ("/api/search?q=x", "get"), ("/api/airport?icao=x", "get"),
    ("/api/navdata?lat=0&lon=0", "get"), ("/api/genroute", "get"), ("/api/genroute_awy", "get"),
    ("/api/msfs_plan", "get"), ("/api/teleport", "post"), ("/api/set_time", "post"),
    ("/api/cmd", "post"), ("/api/gear", "post"),
])
def test_las_rutas_que_usa_la_interfaz_siguen_vivas(cliente, ruta, metodo):
    assert getattr(cliente, metodo)(ruta).status_code == 200


def test_cada_fetch_del_frontend_apunta_a_una_ruta_que_existe():
    """Si se borra una ruta del servidor que algún JS todavía pide, esto lo detecta."""
    js = "\n".join(_leer("static/js/" + f) for f in os.listdir(os.path.join(RAIZ, "static", "js")))
    pedidas = set(re.findall(r"""['"](/api/[a-z_/]+)""", js))
    existentes = {r.rule for r in appmod.app.url_map.iter_rules()}

    def _existe(p):
        p = p.rstrip("?")
        if p in existentes:
            return True
        # '/api/history/' + id + '/traza' llega cortado en '/api/history/': vale si hay una
        # ruta con parámetro que empiece así (/api/history/<int:fid>/traza, /api/noche/<capa>/...).
        return p.endswith("/") and any(r.startswith(p) and "<" in r[len(p):] for r in existentes)

    faltan = sorted(p for p in pedidas if not _existe(p))
    assert faltan == [], "el frontend pide rutas que el servidor no tiene: %s" % faltan


# ---------------------------------------------------------------------------
# Modo aerolínea encerrado en su botón
# ---------------------------------------------------------------------------
# El usuario lo pidió así (2026-12-17): TODO el modo aerolínea vive en el botón de la
# esquina (#aero-btn) y su panel, sin mezclarse con la barra, el engranaje, el resumen del
# vuelo ni los avisos del mapa (showToast).

def _bloque(html, id_):
    i = html.index('id="' + id_ + '"')
    ini = html.rfind("<div", 0, i)
    prof, j = 0, ini
    for m in re.finditer(r"<(/?)div\b", html[ini:]):
        prof += -1 if m.group(1) else 1
        if prof == 0:
            j = ini + m.end()
            break
    return html[ini:j]


def test_el_modo_aerolinea_vive_en_un_solo_boton():
    html = _leer("templates/index.html")
    assert html.count('id="aero-btn"') == 1
    for id_ in ("toolbar", "ajustes"):
        bloque = _bloque(html, id_)
        for marca in ("aero-", "despacho", "pasajeros", "anuncios", "btn-cab", "pax-"):
            assert marca not in bloque, (id_, marca)


def test_los_scripts_del_modo_no_usan_los_avisos_del_mapa():
    for js in ("despacho.js", "cabina.js", "pasajeros.js", "copiloto.js", "pasaporte.js", "avion.js", "plan.js", "tierra.js", "asiento.js", "vistas.js", "ventanilla.js", "partir.js", "suelo.js", "puestos.js"):
        codigo = re.sub(r"//[^\n]*", "", _leer("static/js/" + js))
        assert "showToast(" not in codigo, js
    assert "f.cabina" not in _leer("static/js/tools-ui.js")      # el resumen del vuelo, como antes


def test_ningun_nombre_global_se_declara_en_dos_scripts():
    # Los 11 scripts comparten el scope global: una función con el mismo nombre en dos
    # archivos pisa a la otra sin ningún error (pasó con fmtCoord, revisión del 2026-12-21),
    # y un let/const repetido rompe la carga del segundo script entero.
    carpeta = os.path.join(RAIZ, "static", "js")
    visto = {}
    repetidos = []
    for nombre in sorted(os.listdir(carpeta)):
        if not nombre.endswith(".js"):
            continue
        for m in re.finditer(r"^(?:async\s+)?(?:function\s+([A-Za-z_$][\w$]*)|(?:let|const|var)\s+([A-Za-z_$][\w$]*))",
                             _leer("static/js/" + nombre), re.M):
            n = m.group(1) or m.group(2)
            if n in visto and visto[n] != nombre:
                repetidos.append("%s (%s y %s)" % (n, visto[n], nombre))
            visto.setdefault(n, nombre)
    assert repetidos == []


def test_la_app_no_arranca_en_modo_de_desarrollo():
    """Ese modo muestra el código por dentro a toda la red, y su servidor se congelaba entero con una conexión muda
    (server/entrega.py)."""
    import pathlib
    raiz = pathlib.Path(__file__).resolve().parent.parent
    for f in ("app.py", "tools/prueba_cabina.py"):
        t = (raiz / f).read_text(encoding="utf-8")
        assert "entrega.servir(" in t and "debug=True" not in t, f
