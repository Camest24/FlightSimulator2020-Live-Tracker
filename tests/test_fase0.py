"""Pruebas de las herramientas de la Fase 0 del plan de cabina (tools/fase0/).

No tocan la app ni el simulador: el grabador se prueba con un `obtener` falso y un reloj
de mentira, y el servidor de voz solo por sus funciones (los sonidos que genera).
"""

import importlib.util
import io
import os
import urllib.error
import wave

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cargar(nombre):
    # tools/fase0 no es un paquete (son scripts sueltos): se cargan por ruta.
    ruta = os.path.join(RAIZ, "tools", "fase0", nombre + ".py")
    spec = importlib.util.spec_from_file_location("fase0_" + nombre, ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


grabador = _cargar("grabador")
voz = _cargar("voz_ipad")


# ----------------------------------------------------------------------------
# Grabador (0.3a)
# ----------------------------------------------------------------------------

ESTADO = {
    "connected": True, "pausado": False, "sim_rate": 1.0, "lat": 6.16, "lon": -75.42,
    "alt": 7000.5, "gs": 0.0, "vs": -12.0, "on_ground": True,
    "lights": {"landing": True, "beacon": False},
    "aterrizaje": {"fpm": -143, "ias": 132, "t": 1},
    "route": "no debería aparecer",
}


def test_fila_mapea_claves_y_booleanos():
    f = grabador.fila_desde_estado(ESTADO, 110.0, 100.0)
    assert f["t_rel"] == 10.0
    assert f["on_ground"] == 1 and f["pausado"] == 0 and f["connected"] == 1
    assert f["alt"] == 7000.5 and f["vs"] == -12.0
    assert f["luz_landing"] == 1 and f["luz_beacon"] == 0 and f["luz_taxi"] == ""
    assert f["aterrizaje_fpm"] == -143
    assert set(f) == set(grabador.COLUMNAS)


def test_fila_con_estado_vacio_no_falla():
    # Menú del sim / pantalla de carga: casi todo en None.
    f = grabador.fila_desde_estado({"lights": None, "aterrizaje": None}, 1.0, 1.0)
    assert f["lat"] == "" and f["luz_nav"] == "" and f["aterrizaje_fpm"] == ""


class _Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.t += s


def test_grabar_frecuencia_y_duracion():
    r = _Reloj()
    salida = io.StringIO()
    n = grabador.grabar(lambda: ESTADO, salida, hz=4, segundos=5, reloj=r, dormir=r.dormir,
                        avisar=lambda m: None)
    assert n == 20  # 4 por segundo durante 5 s
    lineas = salida.getvalue().strip().splitlines()
    assert lineas[0].split(",") == grabador.COLUMNAS
    assert len(lineas) == 21


def test_grabar_sigue_si_la_app_se_cae():
    r = _Reloj()
    llamadas = {"n": 0}
    avisos = []

    def obtener():
        llamadas["n"] += 1
        if 3 <= llamadas["n"] <= 6:
            raise urllib.error.URLError("conexión rechazada")
        return ESTADO

    n = grabador.grabar(obtener, io.StringIO(), hz=4, segundos=3, reloj=r, dormir=r.dormir,
                        avisar=avisos.append)
    assert n == 12 - 4
    assert len(avisos) == 2  # "no responde" una sola vez, y "volvió"


# ----------------------------------------------------------------------------
# Servidor de voz (0.7)
# ----------------------------------------------------------------------------

def test_sonidos_son_wav_validos():
    for datos in (voz.campanita_wav(), voz.silencio_wav(1)):
        with wave.open(io.BytesIO(datos)) as w:
            assert w.getnchannels() == 1 and w.getframerate() == 22050
            assert w.getnframes() > 0


def test_pagina_de_voz_no_usa_la_app():
    # Es una prueba aparte: no tiene que pedirle nada a la app (puerto 5001).
    assert "5001" not in voz.PAGINA and "/api/" not in voz.PAGINA
    assert "Activar sonido" in voz.PAGINA


# ----------------------------------------------------------------------------
# Variables de los aviones, aerolínea y GSX (0.4, 0.5, 0.10)
# ----------------------------------------------------------------------------

varav = _cargar("variables_avion")


def test_buscar_lvars_gsx_lee_texto_y_binario(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.ini").write_text("x = (L:FSDT_GSX_BOARDING_STATE, number)\n", encoding="utf-8")
    (tmp_path / "sub" / "b.bin").write_bytes(b"\x00\x01FSDT_GSX_DEBOARDING_STATE\x00FSDT_GSX_BOARDING_STATE")
    nombres, donde = varav.buscar_lvars_gsx([str(tmp_path), str(tmp_path / "no-existe"), ""])
    assert nombres == ["FSDT_GSX_BOARDING_STATE", "FSDT_GSX_DEBOARDING_STATE"]
    assert donde["FSDT_GSX_DEBOARDING_STATE"].endswith("b.bin")


def test_leer_lista_lvars(tmp_path):
    f = tmp_path / "l.txt"
    f.write_text("L:UNO\n# comentario\nDOS  # al lado\n\nUNO\n", encoding="utf-8")
    assert varav.leer_lista_lvars(str(f)) == ["UNO", "DOS"]


def test_registro_anota_cambios_y_sin_respuesta():
    r = varav.Registro(["titulo", "cinturones", "luz_nav", "L:X"])
    assert r.actualizar(0, {"titulo": b"PMDG 737\x00\x00", "cinturones": 0.0, "luz_nav": None}) == []
    assert r.actualizar(1, {"cinturones": 0.0}) == []
    assert r.actualizar(2, {"cinturones": 1.0}) == [[2, "cinturones", 0.0, 1.0]]
    assert r.inicial["titulo"] == "PMDG 737"
    res = r.resumen()
    assert res["cambiaron"] == ["cinturones"]
    assert res["fijas"] == ["titulo"]
    assert res["sin_respuesta"] == ["L:X", "luz_nav"]


class _PedidoFalso:
    def __init__(self, nombre):
        self.nombre = nombre
        self.outData = None
        self.pedidos = 0

    def _deff_test(self):
        return True


class _SMFalso:
    def __init__(self, valores):
        self.valores = valores

    def request_data(self, r):
        # Como la librería: borra outData al pedir y la respuesta llega "después".
        r.outData = None
        r.pedidos += 1
        r.respuesta = self.valores.get(r.nombre)

    def entregar(self, lector):
        for r in lector.pedidos.values():
            r.outData = getattr(r, "respuesta", None)


def test_lector_no_espera_y_usa_la_vuelta_anterior():
    sm = _SMFalso({"CABIN SEATBELTS ALERT SWITCH": 1.0})
    lector = varav.Lector(sm, [("cinturones", "CABIN SEATBELTS ALERT SWITCH", "Bool"),
                               ("motor_1", "GENERAL ENG COMBUSTION:1", "Bool")],
                          lambda n, u: _PedidoFalso(n))
    assert lector.vuelta() == {"cinturones": None, "motor_1": None}  # recién pedido
    sm.entregar(lector)
    assert lector.vuelta() == {"cinturones": 1.0, "motor_1": None}
    # Cada variable tiene su propio pedido (las ":índice" no comparten uno).
    assert lector.pedidos["motor_1"] is not lector.pedidos["cinturones"]


def test_grabar_variables_con_reloj_falso():
    class Lec:
        n = 0

        def vuelta(self):
            Lec.n += 1
            return {"cinturones": 1.0 if Lec.n > 3 else 0.0}

    r = _Reloj()
    reg = varav.Registro(["cinturones"])
    avisos = []
    varav.grabar(Lec(), reg, segundos=5, cada=1, avisar=avisos.append, reloj=r, dormir=r.dormir)
    assert reg.resumen()["cambiaron"] == ["cinturones"]
    assert len(avisos) == 1 and "cinturones" in avisos[0]


def test_matriz_markdown():
    inf = {"identidad": {"titulo": "ATR 72 Satena", "atc_airline": "SATENA"},
           "etiquetas": ["titulo", "cinturones", "luz_nav", "L:FSDT_GSX_BOARDING_STATE"],
           "resumen": {"cambiaron": ["cinturones"], "fijas": ["luz_nav", "titulo"],
                       "sin_respuesta": ["L:FSDT_GSX_BOARDING_STATE"]}}
    t = varav.matriz_markdown([inf])
    assert "| ATR 72 Satena | SATENA | ✔ | = | ✖ |" in t
    assert "titulo" not in t.splitlines()[0].split("|", 3)[3]  # la identidad no es columna
    assert "No hay pruebas" in varav.matriz_markdown([])


def test_nombre_archivo_seguro():
    from datetime import datetime
    n = varav.nombre_archivo('PMDG 737-800 "Avianca" / HK', datetime(2026, 12, 17, 1, 2, 3))
    assert n == "PMDG_737-800_Avianca_HK-20261217-010203.json"


# ----------------------------------------------------------------------------
# Vuelos simulados (reemplazo provisional de 0.3a / 0.6)
# ----------------------------------------------------------------------------

sim = _cargar("simular_vuelo")


def _secuencia(filas):
    fases = []
    for f in filas:
        if not fases or fases[-1] != f["fase_verdad"]:
            fases.append(f["fase_verdad"])
    return fases


def _veces_que_cambia(filas, col):
    v = [f[col] for f in filas]
    return sum(1 for a, b in zip(v, v[1:]) if a != b)


def test_simulado_normal_pasa_por_todas_las_fases_en_orden():
    filas = sim.simular("normal", toque_fpm=-160)
    assert _secuencia(filas) == ["parqueado", "taxi_salida", "despegue", "ascenso", "crucero",
                                 "descenso", "aproximacion", "toque", "frenado",
                                 "taxi_llegada", "parqueado_llegada"]
    assert abs(filas[-1]["aterrizaje_fpm"] - (-160)) <= 15
    assert _veces_que_cambia(filas, "on_ground") == 2  # despega y aterriza, nada más
    assert set(filas[0]) == set(sim.COLUMNAS)


def test_simulado_4x_solo_en_crucero_y_lo_acorta():
    a = sim.simular("normal", rate_crucero=1, destino=sim.SKCG, crucero_ft=33000, semilla=2)
    b = sim.simular("normal", rate_crucero=4, destino=sim.SKCG, crucero_ft=33000, semilla=2)
    assert {f["sim_rate"] for f in b if f["fase_verdad"] != "crucero"} == {1.0}
    assert {f["sim_rate"] for f in b if f["fase_verdad"] == "crucero"} == {4}
    crucero = lambda fs: sum(1 for f in fs if f["fase_verdad"] == "crucero")  # noqa: E731
    assert crucero(b) < crucero(a) / 3


def test_simulado_motor_y_al_aire_y_rebote():
    ga = sim.simular("motor_y_al_aire", semilla=3)
    s = _secuencia(ga)
    i = s.index("motor_y_al_aire")
    assert s[i - 1] == "aproximacion" and s[i + 1] == "aproximacion"
    reb = sim.simular("rebote", toque_fpm=-480, semilla=4)
    assert _veces_que_cambia(reb, "on_ground") == 4  # toca, se despega, vuelve a tocar
    assert abs(reb[-1]["aterrizaje_fpm"] - (-480)) <= 20


def test_simulado_es_reproducible():
    assert sim.simular("normal", semilla=7)[-50:] == sim.simular("normal", semilla=7)[-50:]


# ----------------------------------------------------------------------------
# Libreas en disco (0.5 sin el juego)
# ----------------------------------------------------------------------------

lib = _cargar("libreas_disco")

CFG = """[VERSION]
major = 1
[GENERAL]
ui_type = "A320neo" ; tipo
ui_manufacturer = Airbus
[FLTSIM.1]
title = "FBW A320 Avianca N765AV"
atc_airline = "Avianca" ; nombre
atc_flight_number = "8424"
atc_id = "N765AV"
atc_id = "repetida"
[FLTSIM.0]
title = ATR 72 Satena // comentario
atc_airline = ; airline name
[FLTSIM.10]
title = "Raro"
atc_airline = "SATENA72"
atc_flight_number = "SATENA72"
atc_id = "SATENA72"
"""


def test_leer_cfg_tolerante():
    ls = lib.libreas_de_cfg(CFG)
    assert [x["title"] for x in ls] == ["ATR 72 Satena", "FBW A320 Avianca N765AV", "Raro"]
    av = ls[1]
    assert av["atc_airline"] == "Avianca" and av["atc_id"] == "N765AV"  # la primera gana
    assert av["ui_type"] == "A320neo" and av["ui_manufacturer"] == "Airbus"  # de [GENERAL]
    assert ls[0]["atc_airline"] == ""  # el comentario no es una aerolínea


def test_clasificar_librea():
    ls = lib.libreas_de_cfg(CFG)
    assert [lib.clasificar(x) for x in ls] == ["sin_dato", "ok", "sospechosa"]
    assert lib.clasificar({"atc_airline": "TT:ATCCOM.AIRLINE"}) == "sospechosa"


def test_buscar_libreas_y_markdown(tmp_path):
    d = tmp_path / "Community" / "fbw-avianca" / "SimObjects" / "Airplanes" / "x"
    d.mkdir(parents=True)
    (d / "aircraft.cfg").write_text(CFG, encoding="cp1252")
    ls = lib.buscar([str(tmp_path / "Community"), str(tmp_path / "no-existe")])
    assert len(ls) == 3 and {x["paquete"] for x in ls} == {"fbw-avianca"}
    md = lib.informe_markdown(ls)
    assert "Total: **3**" in md and "| Avianca | 1 |" in md
