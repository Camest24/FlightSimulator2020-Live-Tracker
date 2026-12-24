"""Transbordos en la vista de pasajero: al pasar de un tramo a otro cambia TODO lo que habla del destino (papeles,
fotos, pantalla, mapa, comida y gente), y un desvío cambia el destino sin bajar a nadie ni cambiar la comida."""
import json

import pytest

from server import cabina, core, despacho, destinos, navdata, ventanilla
from tests.test_ciclo_de_vuelo import POS, Vuelo, _escala, _jornada

CIUDAD = {"SKRG": "Medellín", "SKBO": "Bogotá", "SKSP": "San Andrés", "SKCL": "Cali", "SKCG": "Cartagena"}


@pytest.fixture
def v(nav_colombia):
    for a in navdata.NAV["airports"]:
        a["city"] = CIUDAD.get(a["icao"], a["name"])
    return Vuelo()


def _vista(cliente):
    d = cliente.get("/api/ventanilla?cabina=1").get_json()
    f, w = d["folleto"], d["viaje"]
    return {"de": (f["origen"] or {}).get("icao"), "a": (f["destino"] or {}).get("icao"), "ciudad": (f["destino"] or {}).get("ciudad"),
            "vuelo": w["vuelo"], "dice": w["destino"], "pos": w["destino_pos"], "sale": w["origen_pos"], "nm": w["nm"],
            "n": d["cabina"]["vuelo_n"], "gente": [g[0] for g in d["cabina"]["gente"]], "fuera": d["cabina"]["fuera"], "idioma": f["idioma"]}


def _cuadra(x, de, a):
    """Los papeles, la pantalla y el mapa dicen lo mismo, y es lo de este tramo."""
    assert (x["de"], x["a"], x["ciudad"], x["dice"]) == (de, a, CIUDAD[a], CIUDAD[a])
    assert x["pos"] == pytest.approx(POS[a], abs=.01) and x["sale"] == pytest.approx(POS[de], abs=.01)


def _nombrada(*icaos):
    est = _jornada(*icaos)
    for t in est["viaje"]["tramos"]:
        t.update(origen_nombre=CIUDAD[t["origen"]], destino_nombre=CIUDAD[t["destino"]])
    despacho.guardar(est)


def test_tres_tramos_seguidos_cada_uno_con_lo_suyo(cliente, v):
    _nombrada("SKRG", "SKBO", "SKSP", "SKCL")
    vistos = []
    for i, (a, b) in enumerate((("SKRG", "SKBO"), ("SKBO", "SKSP"), ("SKSP", "SKCL"))):
        v.en(a, 3)
        x = _vista(cliente)
        _cuadra(x, a, b)
        assert x["vuelo"] == "AV%d" % i and x["gente"] and not x["fuera"]
        assert x["n"] not in [n for n, _ in vistos]            # la página lo nota y arma la cabina de nuevo
        vistos.append((x["n"], x["gente"]))
        v.volar(a, b)
        _cuadra(_vista(cliente), a, b)                         # al llegar sigue siendo este vuelo
        v.archivar(a, b)
        if i < 2:
            assert _escala(cliente).status_code == 200


def test_mientras_se_baja_la_gente_los_papeles_no_se_adelantan(cliente, v):
    _nombrada("SKRG", "SKBO", "SKSP")
    v.volar("SKRG", "SKBO")
    antes = _vista(cliente)
    v.archivar("SKRG", "SKBO")
    v.en("SKBO", 5)
    assert cliente.post("/api/cabina/desembarcar", json={}).status_code == 200
    v.en("SKBO", 3)
    x = _vista(cliente)
    assert x["n"] == antes["n"] and x["fuera"]
    _cuadra(x, "SKRG", "SKBO")


def test_un_desvio_cambia_el_destino_pero_no_la_gente_ni_la_comida(cliente, v, monkeypatch):
    _nombrada("SKRG", "SKBO", "SKSP")
    v.en("SKRG", 2)
    aire = dict(gs=400.0, ias=300.0, alt=20000.0, agl=13000.0, on_ground=False, parking_brake=False)
    v.en("SKRG", 40, gs=15.0, parking_brake=False)
    v.en("SKRG", 5, **dict(aire, gs=180.0, ias=160.0, agl=2000.0, vs=2000.0))
    v.en("SKRG", 30, **aire)
    monkeypatch.setattr(cabina._pasajeros, "reparto", lambda: {"pasa": .5, "servido": .5})
    antes, comida = _vista(cliente), cabina.comida()["vuelo"]
    r = cliente.post("/api/cabina/desviar", json={"icao": "SKCL", "motivo": "clima"})
    assert r.status_code == 200, r.get_json()
    v.en("SKRG", 3, **aire)
    x = _vista(cliente)
    _cuadra(x, "SKRG", "SKCL")
    assert x["n"] == antes["n"] and x["gente"] == antes["gente"] and cabina.comida()["vuelo"] == comida
    assert cliente.post("/api/cabina/desvio_cancelar", json={}).status_code == 200
    v.en("SKRG", 3, **aire)
    _cuadra(_vista(cliente), "SKRG", "SKBO")


def test_la_comida_del_tramo_nuevo_es_otra(cliente, v, monkeypatch):
    _nombrada("SKRG", "SKBO", "SKSP")
    claves = []
    monkeypatch.setattr(type(cabina._pasajeros), "reparto", lambda self: {"pasa": .5, "servido": .5})
    for a, b in (("SKRG", "SKBO"), ("SKBO", "SKSP")):
        v.en(a, 3)
        claves.append(cabina.comida()["vuelo"])
        v.volar(a, b)
        v.archivar(a, b)
        if a == "SKRG":
            _escala(cliente)
    assert claves[0] != claves[1]


def test_sin_viaje_el_destino_sale_del_plan_de_msfs_y_cambia_con_el(cliente, v):
    despacho.guardar(despacho.estado_vacio())
    v.en("SKRG", 3, fplan={"from_icao": "SKRG", "to_icao": "SKBO"})
    x = _vista(cliente)
    assert (x["de"], x["a"], x["ciudad"]) == ("SKRG", "SKBO", "Bogotá")
    v.en("SKBO", 3, fplan={"from_icao": "SKBO", "to_icao": "SKSP"})
    x = _vista(cliente)
    assert (x["de"], x["a"], x["ciudad"]) == ("SKBO", "SKSP", "San Andrés")


def test_sin_nada_no_se_inventa_un_destino():
    ap = {"SKRG": {"icao": "SKRG", "city": "Medellín"}}.get
    aire = {"lat": 6.1, "lon": -75.4, "on_ground": False}
    assert ventanilla.completar({}, aire, ap) == {}
    c = ventanilla.completar({}, dict(aire, on_ground=True), ap, lambda p: ap("SKRG"))
    assert c == {"origen_icao": "SKRG", "origen": "Medellín"}
    lleno = {"origen_icao": "SKBO", "destino_icao": "SKSP", "destino": "San Andrés"}
    assert ventanilla.completar(lleno, dict(aire, fplan={"to_icao": "SKRG", "from_icao": "SKRG"}), ap) == lleno      # manda el viaje


# ---- Las fotos de la ciudad

@pytest.fixture
def ciudades(monkeypatch, tmp_path):
    monkeypatch.setattr(destinos, "CARPETA", str(tmp_path / "destinos"))
    monkeypatch.setattr(destinos, "PAUSA_S", 0)
    destinos._fallo.clear()
    return monkeypatch


def test_cada_ciudad_guarda_su_foto_y_se_adelantan_las_que_siguen(cliente, v, ciudades):
    _nombrada("SKRG", "SKBO", "SKSP")
    ciudades.setattr(destinos, "buscar", lambda c, pos: [{"url": c, "autor": c, "licencia": "CC0", "ancha": False}])
    ciudades.setattr(destinos, "_pedir", lambda u: b"\xff\xd8" + u.encode())
    ciudades.setattr(destinos.threading, "Thread", lambda target, daemon: type("H", (), {"start": lambda s: target()})())
    assert cliente.get("/api/destino/SKBO").get_json()[0]["autor"] == "Bogotá"
    ciudades.setattr(destinos, "buscar", lambda c, pos: pytest.fail("la de San Andrés ya tenía que estar"))
    assert cliente.get("/api/destino/SKSP").get_json()[0]["autor"] == "San Andrés"
    assert cliente.get("/api/destino/SKSP/0.jpg").data.endswith("San Andrés".encode())
    assert cliente.get("/api/destino/SKBO/0.jpg").data.endswith("Bogotá".encode())


def test_un_no_hay_no_se_guarda_para_siempre(ciudades, tmp_path):
    reloj = [1000.0]
    ciudades.setattr(destinos.time, "monotonic", lambda: reloj[0])
    ciudades.setattr(destinos, "buscar", lambda c, pos: [])
    (tmp_path / "destinos").mkdir()
    (tmp_path / "destinos" / "SKCL.json").write_text("[]")           # como el que quedó guardado con Cali
    assert destinos.fotos("SKCL", "Cali", POS["SKCL"]) == []
    ciudades.setattr(destinos, "buscar", lambda c, pos: [{"url": "x", "autor": "Ana", "licencia": "CC0", "ancha": False}])
    ciudades.setattr(destinos, "_pedir", lambda u: b"\xff\xd8x")
    assert destinos.fotos("SKCL", "Cali", POS["SKCL"]) == []          # todavía no: no se insiste a cada rato
    reloj[0] += destinos.REINTENTO_S + 1
    assert destinos.fotos("SKCL", "Cali", POS["SKCL"])[0]["autor"] == "Ana"
    assert json.loads((tmp_path / "destinos" / "SKCL.json").read_text(encoding="utf-8"))


def test_si_wikimedia_pide_esperar_se_prueba_pronto(ciudades):
    class E(Exception):
        code = 429
    reloj = [1000.0]
    ciudades.setattr(destinos.time, "monotonic", lambda: reloj[0])
    n = []
    ciudades.setattr(destinos, "buscar", lambda c, pos: n.append(c) or (_ for _ in ()).throw(E()))
    destinos.fotos("SKBO", "Bogotá", POS["SKBO"])
    destinos.fotos("SKBO", "Bogotá", POS["SKBO"])
    assert len(n) == 1
    reloj[0] += destinos.REINTENTO_429_S + 1
    destinos.fotos("SKBO", "Bogotá", POS["SKBO"])
    assert len(n) == 2


def test_la_vista_no_toca_el_estado(cliente, v):
    v.en("SKRG", 2)
    antes = dict(cabina.cabina["contexto"])
    _vista(cliente)
    assert cabina.cabina["contexto"] == antes and "destino_icao" not in core.state


# ---- De tripulación: bajan todos, se avisa y suben los del tramo que sigue

def test_la_tripulacion_llama_a_los_del_tramo_que_sigue(cliente, v):
    _nombrada("SKRG", "SKBO", "SKSP")
    v.en("SKRG", 3)
    cab = lambda: cliente.get("/api/ventanilla?cabina=1").get_json()["cabina"]
    assert cab()["embarca"] and not cab()["puede_embarcar"]
    v.volar("SKRG", "SKBO")
    assert cliente.post("/api/cabina/embarcar").status_code == 409            # con la gente a bordo, no
    v.archivar("SKRG", "SKBO")
    antes = _vista(cliente)
    assert cliente.post("/api/cabina/desembarcar", json={}).status_code == 200
    v.en("SKBO", 3)
    assert not cab()["embarca"] and not cab()["puede_embarcar"]
    v.en("SKBO", 200)
    assert len(cab()["fuera"]) == len(cab()["gente"]) and cab()["puede_embarcar"]
    assert cliente.post("/api/cabina/embarcar").status_code == 200
    v.en("SKBO", 5)
    x = _vista(cliente)
    assert x["n"] != antes["n"] and x["gente"] and not x["fuera"]
    _cuadra(x, "SKBO", "SKSP")
    assert cab()["embarca"] and not cab()["puede_embarcar"]
    assert cliente.post("/api/cabina/embarcar").status_code == 409            # una sola vez
    v.volar("SKBO", "SKSP")
    y = _vista(cliente)
    assert y["gente"] == x["gente"]                                          # viajan los mismos que subieron
    _cuadra(y, "SKBO", "SKSP")


def test_en_el_ultimo_tramo_no_hay_a_quien_llamar(cliente, v):
    _nombrada("SKRG", "SKBO")
    v.volar("SKRG", "SKBO")
    v.archivar("SKRG", "SKBO")
    cliente.post("/api/cabina/desembarcar", json={})
    v.en("SKBO", 200)
    assert not cliente.get("/api/ventanilla?cabina=1").get_json()["cabina"]["puede_embarcar"]
    assert cliente.post("/api/cabina/embarcar").status_code == 409
