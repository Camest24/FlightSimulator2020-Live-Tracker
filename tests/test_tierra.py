"""Puerta, rodaje, radio y frustrada (server/tierra.py) sobre un aeropuerto inventado."""
import pytest

from server import despacho, lnm, tierra

# Pista 01/19 de sur a norte en lon 0; calle A paralela al oeste, con entradas A1 (sur) y A2 (norte); puertas más al oeste
_G = 0.001          # unos 111 m
C = lambda n, a, b, t1="N", t2="N", tipo="T": (tipo, n, t1, a[0] * _G, a[1] * _G, t2, b[0] * _G, b[1] * _G)
CALLES = [C("A1", (0, -1), (0, -2), "HS"), C("A", (0, -2), (10, -2)), C("A", (10, -2), (20, -2)), C("A2", (20, -2), (20, -1), "N", "HS"),
          C("B", (10, -2), (10, -4)), C(None, (10, -4), (10, -5)), C(None, (10, -5), (11, -5), "N", "P", "P"), C(None, (10, -5), (9, -5), "N", "P", "P"),
          C("R", (0, -1), (20, -1), tipo="R"), C("Z", (0, -2), (10, -4), tipo="C")]
PUESTOS = [("GM", "GC", 3, None, None, 72.0, 11 * _G, -5 * _G, 0), ("GH", "G", 9, "A", None, 115.0, 9 * _G, -5 * _G, 0),
           ("RC", "NONE", 1, None, None, 105.0, 10 * _G, -4 * _G, 0), ("FUEL", "NONE", 0, None, None, 200.0, 0, 0, 0), ("RGAS", "P", 5, None, None, 20.0, 0, -.01, 0)]
RADIO = [("T", "X", 118350000), ("T", "X", 118600000), ("T", "X", 118350000), ("UC", "X", 122800000), ("ATIS", "X", 127675000), ("G", "X", 121900000)]


@pytest.fixture
def aeropuerto(monkeypatch):
    d = {"puestos": PUESTOS, "calles": CALLES, "radio": RADIO, "cabeceras": {"01": (0, 0), "19": (20 * _G, 0)}, "sitio": (0, 0)}
    monkeypatch.setattr(lnm, "marca", lambda: ("prueba", 1))
    monkeypatch.setattr(lnm, "archivo", lambda: "prueba")
    monkeypatch.setattr(lnm, "por_tierra", lambda icao: d if icao in ("SKRG", "SKCL") else None)
    tierra._memo.clear()
    yield d
    tierra._memo.clear()


def test_sin_base_no_hay_nada(datos_temporales):
    tierra._memo.clear()
    assert tierra.puerta("SKRG", "A20N") is None and tierra.radio("SKRG") == [] and tierra.rodaje("SKRG", (0, 0), pista="01") is None


def test_la_puerta_existe_le_cabe_al_avion_y_no_cambia(aeropuerto):
    assert {tierra.puerta("SKRG", "A20N", False, s)["nombre"] for s in range(20)} == {"Puerta C3"}     # la 9A es para uno más grande
    assert tierra.puerta("SKRG", "A339")["nombre"] == "Puerta 9A"
    assert tierra.puerta("SKRG", "A339", carga=True)["nombre"] == "Parqueo 1"
    assert tierra.puerta("SKRG", "A388") is None                    # nada de mandarlo donde no cabe, ni a la bomba de combustible


def test_una_puerta_sin_letra_es_puerta_y_no_parqueo():
    assert tierra.nombre_puesto("NONE", 41, None, "GM") == "Puerta 41" and tierra.nombre_puesto("NONE", 41, None, "RGAM") == "Parqueo 41"


def test_rueda_por_las_calles_a_la_espera_de_su_cabecera(aeropuerto):
    puerta = tierra.puerta("SKRG", "A20N")
    r = tierra.rodaje("SKRG", puerta["sitio"], pista="01")
    assert r["calles"] == ["B", "A", "A1"] and r["puntos"][-1] == [0, -1 * _G]        # la Z está cerrada
    assert tierra.rodaje("SKRG", puerta["sitio"], pista="19")["calles"] == ["B", "A", "A2"]
    vuelta = tierra.rodaje("SKRG", (20 * _G, 0), puesto=puerta)
    assert vuelta["calles"] == ["A2", "A", "B"] and vuelta["puntos"][-1] == [pytest.approx(x) for x in puerta["sitio"]]


def test_lejos_de_las_calles_o_sin_pista_no_se_inventa_ruta(aeropuerto):
    assert tierra.rodaje("SKRG", (1, 1), pista="01") is None
    assert tierra.rodaje("SKRG", (0, -2 * _G), pista="27") is None


def test_la_radio_sale_en_orden_y_sin_repetir(aeropuerto):
    assert tierra.radio("SKRG") == [{"que": "ATIS", "frec": ["127.675"]}, {"que": "Tierra", "frec": ["121.90"]}, {"que": "Torre", "frec": ["118.35", "118.60"]}]
    assert tierra.decir_radio("frecuencia de la torre", "SKRG", "Medellín") == "En Medellín: torre 118.35 o 118.60."
    assert "no trae frecuencia de salida" in tierra.decir_radio("frecuencia de salida", "SKRG", "Medellín")


def test_la_frustrada_se_dice_en_palabras():
    f = lambda tipo, ident, alto, desc="+", giro=None, kt=None, perdida=1: [perdida, tipo, desc, "W", ident, None, None, alto, 0, kt, "-", giro, None, None]
    assert lnm._frustrada([f("TF", "FF01", 9700, perdida=0), f("CA", None, 7430), f("DF", "MRN", 10300, giro="R", kt=185), f("HM", "MRN", 11000, "A", "L")]) \
        == "Sube derecho a 7.430 pies o más; gira a la derecha a MRN a 10.300 pies o más y no pases de 185 nudos; espera en MRN, con virajes a la izquierda a 11.000 pies."
    assert lnm._frustrada([f("TF", "FF01", 9700, perdida=0)]) == ""


@pytest.mark.parametrize("texto,que", [
    ("cual es la frecuencia de la torre", "radio"), ("dame la torre", "radio"), ("que es el atis", None), ("por donde ruedo", "rodaje"),
    ("a que puerta vamos", "rodaje"), ("a donde voy si me voy al aire", "frustrada"), ("que dice la carta de la frustrada", "frustrada"),
    ("como hago motor y al aire", None), ("cuanto combustible tengo", None), ("que altura me recomiendas", None)])
def test_que_pregunta(texto, que):
    assert tierra.que_pregunta(texto) == que


def _viaje(monkeypatch, plan):
    t = {"vuelo": "AV1", "origen": "SKRG", "destino": "SKCL", "origen_nombre": "Medellín", "destino_nombre": "Cali", "std": 1, "plan": plan}
    monkeypatch.setattr(despacho, "cargar", lambda *a: {"tramo": 0, "viaje": {"tipo": "A20N", "tramos": [t]}})


def test_el_api_y_el_copiloto_dicen_lo_mismo(cliente, aeropuerto, monkeypatch):
    from server import core
    _viaje(monkeypatch, {"par": "SKRG-SKCL", "pista_salida": "01", "aprox": "ILS 01 por X"})
    monkeypatch.setattr(lnm, "procedimientos", lambda i: {"aproximaciones": [{"nombre": "ILS 01", "frustrada": "Sigue a MRN."}]})
    core.state.update(lat=11 * _G, lon=-5 * _G, on_ground=True)
    d = cliente.get("/api/tierra?modo=salida&tramo=0").get_json()
    assert (d["puesto"], d["dice"]) == ("Puerta C3", "Rueda por B, A y A1 hasta la pista 01.")
    d = cliente.get("/api/tierra?modo=llegada&tramo=0").get_json()
    assert d["puesto"] == "Puerta C3" and d["frustrada"] == "Sigue a MRN."
    assert cliente.get("/api/tierra?tramo=7").get_json() == {"ok": False}
    core.state.update(on_ground=False)
    r = cliente.post("/api/copiloto", json={"texto": "¿a dónde voy si me voy al aire?"}).get_json()
    assert r["texto"] == "Si nos vamos al aire en Cali: sigue a MRN."
    assert "puerta C3" in cliente.post("/api/copiloto", json={"texto": "¿qué puerta nos toca?"}).get_json()["texto"]


def test_un_plan_de_otra_ruta_no_cuenta(aeropuerto, monkeypatch):
    _viaje(monkeypatch, {"par": "SKRG-SKBO", "pista_salida": "01"})
    d = tierra.de_tramo(despacho.cargar()["viaje"], 0, "salida", 11 * _G, -5 * _G)
    assert "dice" not in d and d["puesto"] == "Puerta C3"
