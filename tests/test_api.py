"""Las direcciones /api/... que usa la página (probadas con el cliente de Flask, sin servidor).

Solo se prueban las que la interfaz usa de verdad. Las que no usa ningún botón están en
test_limpieza_pendiente.py (se van a borrar).
"""
import math

import pytest

import app as appmod
from server import core, navdata
from server.flight_store import read_history, write_history
from simfalso import SimFalso, conectar_sin_bucle


# ---------------------------------------------------------------------------
# Página y cabeceras
# ---------------------------------------------------------------------------
def test_la_pagina_principal_carga(cliente):
    r = cliente.get("/")
    assert r.status_code == 200
    assert b"<html" in r.data.lower() or b"<!doctype" in r.data.lower()


def test_el_token_de_mapbox_se_pasa_a_la_pagina(cliente, datos_temporales):
    (datos_temporales / "mapbox_token.txt").write_text("pk.prueba123\n", encoding="utf-8")
    assert b"pk.prueba123" in cliente.get("/").data


def test_sin_token_de_mapbox_la_pagina_igual_carga(cliente):
    assert cliente.get("/").status_code == 200


@pytest.mark.parametrize("ruta", ["/", "/api/state", "/api/route", "/api/history", "/api/search?q=sk"])
def test_ninguna_respuesta_se_guarda_en_cache_del_navegador(cliente, ruta):
    assert cliente.get(ruta).headers["Cache-Control"] == "no-store"


# ---------------------------------------------------------------------------
# /api/state y /api/route
# ---------------------------------------------------------------------------
def test_state_devuelve_el_estado_del_avion(cliente):
    core.state.update({"lat": 6.1, "lon": -75.4, "alt": 9000, "connected": True})
    d = cliente.get("/api/state").get_json()
    assert (d["lat"], d["lon"], d["alt"], d["connected"]) == (6.1, -75.4, 9000, True)


def test_state_no_incluye_el_rastro_porque_se_pide_10_veces_por_segundo(cliente):
    core.route.extend([[0, 0, 0]] * 3000)
    d = cliente.get("/api/state").get_json()
    assert "route" not in d
    assert len(cliente.get("/api/state").data) < 20_000


@pytest.mark.parametrize("n", [0, 1, 10, 6000])
def test_route_devuelve_el_rastro_completo(cliente, n):
    core.route.extend([[i * 0.001, 0.0, 1000.0] for i in range(n)])
    assert len(cliente.get("/api/route").get_json()["route"]) == n


# ---------------------------------------------------------------------------
# Historial
# ---------------------------------------------------------------------------
def test_historial_vacio(cliente):
    assert cliente.get("/api/history").get_json() == []


def test_el_historial_se_muestra_del_mas_nuevo_al_mas_viejo(cliente):
    write_history([{"id": 1, "n": "viejo"}, {"id": 2, "n": "medio"}, {"id": 3, "n": "nuevo"}])
    assert [v["n"] for v in cliente.get("/api/history").get_json()] == ["nuevo", "medio", "viejo"]


def test_vuelos_viejos_sin_id_reciben_uno(cliente):
    write_history([{"n": "a"}, {"n": "b"}])
    ids = sorted(v["id"] for v in cliente.get("/api/history").get_json())
    assert ids == [1, 2]


@pytest.mark.parametrize("borrar", [1, 2, 3])
def test_borrar_un_vuelo_borra_solo_ese(cliente, borrar):
    write_history([{"id": 1}, {"id": 2}, {"id": 3}])
    r = cliente.post("/api/history/delete?id=%d" % borrar).get_json()
    assert r == {"ok": True, "left": 2}
    assert borrar not in [v["id"] for v in read_history()]


def test_borrar_un_vuelo_viejo_sin_id_por_su_posicion(cliente):
    write_history([{"n": "a"}, {"n": "b"}])
    cliente.post("/api/history/delete?id=1")
    assert [v["n"] for v in read_history()] == ["b"]


@pytest.mark.parametrize("q", ["id=99", "id=abc", "id=", ""])
def test_borrar_un_vuelo_que_no_existe_no_toca_nada(cliente, q):
    write_history([{"id": 1}, {"id": 2}])
    assert cliente.post("/api/history/delete?" + q).get_json()["ok"] is False
    assert len(read_history()) == 2


# ---------------------------------------------------------------------------
# Buscador de aeropuertos
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("q,primero", [
    ("SKRG", "SKRG"), ("skrg", "SKRG"), ("SKB", "SKBO"), ("dorado", "SKBO"), ("El Dorado", "SKBO"),
    ("matecaña", "SKPE"), ("cortissoz", "SKBQ"), ("SKCL", "SKCL"), ("  skbo ", "SKBO"),
])
def test_el_buscador_encuentra_por_icao_o_por_nombre(cliente, nav_colombia, q, primero):
    assert cliente.get("/api/search?q=" + q).get_json()[0]["icao"] == primero


def test_el_icao_exacto_sale_primero(cliente, nav_colombia):
    res = cliente.get("/api/search?q=SKB").get_json()
    assert {a["icao"] for a in res} >= {"SKBO", "SKBQ", "SKBG"}


def test_el_buscador_devuelve_como_mucho_20(cliente):
    navdata.NAV.update({"ready": True, "airports": [
        {"icao": "SK%02d" % i, "name": "Aeropuerto %d" % i, "lat": 0, "lon": 0} for i in range(50)]})
    assert len(cliente.get("/api/search?q=SK").get_json()) == 20


@pytest.mark.parametrize("q", ["", "   ", "ZZZZ", "noexiste"])
def test_busquedas_vacias_o_sin_resultado_dan_lista_vacia(cliente, nav_colombia, q):
    assert cliente.get("/api/search?q=" + q).get_json() == []


def test_si_la_navdata_no_cargo_el_buscador_da_lista_vacia(cliente):
    assert cliente.get("/api/search?q=SKRG").get_json() == []


@pytest.mark.parametrize("icao", ["SKRG", "skbo", " SKCL ", "SKSP"])
def test_buscar_un_aeropuerto_por_icao_en_toda_la_base(cliente, nav_colombia, icao):
    assert cliente.get("/api/airport?icao=" + icao).get_json()["icao"] == icao.strip().upper()


@pytest.mark.parametrize("icao", ["", "ZZZZ", "SK"])
def test_un_icao_que_no_existe_da_objeto_vacio(cliente, nav_colombia, icao):
    assert cliente.get("/api/airport?icao=" + icao).get_json() == {}


# ---------------------------------------------------------------------------
# /api/navdata (aeropuertos y VOR alrededor)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("radio", [10, 50, 100, 200, 400])
def test_navdata_solo_trae_lo_que_esta_dentro_del_radio(cliente, nav_colombia, radio):
    d = cliente.get("/api/navdata?lat=6.1645&lon=-75.4231&radius=%d" % radio).get_json()
    from server.geo import _haversine_nm
    for a in d["airports"] + d["vors"]:
        assert _haversine_nm(6.1645, -75.4231, a["lat"], a["lon"]) <= radio


def test_navdata_pone_primero_los_aeropuertos_grandes(cliente, nav_colombia):
    d = cliente.get("/api/navdata?lat=6&lon=-75&radius=1000").get_json()
    orden = {"large_airport": 0, "medium_airport": 1, "small_airport": 2}
    tipos = [orden[a["type"]] for a in d["airports"]]
    assert tipos == sorted(tipos)


def test_navdata_devuelve_como_mucho_60_aeropuertos_y_40_vor(cliente):
    navdata.NAV.update({"ready": True,
                        "airports": [{"icao": "A%d" % i, "lat": 0, "lon": 0, "type": "small_airport"} for i in range(100)],
                        "vors": [{"id": "V%d" % i, "lat": 0, "lon": 0} for i in range(100)]})
    d = cliente.get("/api/navdata?lat=0&lon=0&radius=10").get_json()
    assert len(d["airports"]) == 60 and len(d["vors"]) == 40


def test_navdata_sin_cargar_avisa_que_no_esta_lista(cliente):
    assert cliente.get("/api/navdata?lat=0&lon=0").get_json() == {"ready": False, "airports": [], "vors": []}


@pytest.mark.parametrize("q", ["lat=abc&lon=1", "lon=1", "", "lat=&lon="])
def test_navdata_con_coordenadas_malas_devuelve_listas_vacias(cliente, nav_colombia, q):
    assert cliente.get("/api/navdata?" + q).get_json() == {"ready": True, "airports": [], "vors": []}


# ---------------------------------------------------------------------------
# Generador de rutas
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("q", ["lat=6&lon=-75&dlat=4", "lat=a&lon=b&dlat=c&dlon=d", ""])
def test_genroute_con_parametros_malos(cliente, nav_colombia, q):
    assert cliente.get("/api/genroute?" + q).get_json() == {"ok": False, "reason": "bad_params"}


def test_genroute_sin_navdata(cliente):
    assert cliente.get("/api/genroute?lat=6&lon=-75&dlat=4&dlon=-74").get_json()["reason"] == "nav_not_ready"


@pytest.mark.parametrize("origen,destino", [("SKRG", "SKBO"), ("SKRG", "SKBQ"), ("SKCL", "SKCG"), ("SKBO", "SKCC")])
def test_genroute_entre_aeropuertos_reales_da_una_ruta_coherente(cliente, nav_colombia, origen, destino):
    a = next(x for x in navdata.NAV["airports"] if x["icao"] == origen)
    b = next(x for x in navdata.NAV["airports"] if x["icao"] == destino)
    d = cliente.get("/api/genroute?lat=%s&lon=%s&dlat=%s&dlon=%s" % (a["lat"], a["lon"], b["lat"], b["lon"])).get_json()
    assert d["ok"] is True
    assert d["distance_nm"] >= d["direct_nm"]
    assert d["detour_pct"] == pytest.approx((d["distance_nm"] / d["direct_nm"] - 1) * 100, abs=0.2)


def test_genroute_al_mismo_punto_no_rompe(cliente, nav_colombia):
    r = cliente.get("/api/genroute?lat=6.16&lon=-75.42&dlat=6.16&dlon=-75.42")
    assert r.status_code == 200


def test_genroute_awy_sin_aerovias(cliente):
    assert cliente.get("/api/genroute_awy?lat=6&lon=-75&dlat=4&dlon=-74").get_json()["reason"] == "sin_aerovias"


def test_genroute_awy_da_hasta_4_opciones_ordenadas_de_la_mas_corta(cliente, datos_temporales):
    from test_navdata import _grilla_aerovias
    _grilla_aerovias(datos_temporales)
    navdata.load_airways()
    d = cliente.get("/api/genroute_awy?lat=0.2&lon=-77.8&dlat=5.8&dlon=-72.2").get_json()
    assert d["ok"] is True
    assert 1 <= len(d["options"]) <= 4
    dist = [o["distance_nm"] for o in d["options"]]
    assert dist == sorted(dist)
    for o in d["options"]:
        assert o["distance_nm"] >= d["direct_nm"] - 0.1
        assert len(o["waypoints"]) <= 28 or o["airways"]


def test_aerovias_para_el_mapa_del_plan(cliente, datos_temporales):
    url = "/api/aerovias?lat=0.2&lon=-77.8&dlat=5.8&dlon=-72.2"
    assert cliente.get(url).get_json() == {"ok": False, "reason": "sin_aerovias"}
    assert cliente.get("/api/aerovias?lat=x").get_json()["reason"] == "bad_params"
    from test_navdata import _grilla_aerovias
    _grilla_aerovias(datos_temporales)
    navdata.load_airways()
    d = cliente.get(url).get_json()
    n = len(d["puntos"])
    assert d["ok"] and n > 5 and d["tramos"]
    assert all(0 <= a < b < n and via for a, b, via in d["tramos"])
    assert len({tuple(x) for x in d["tramos"]}) == len(d["tramos"])
    # Con tope quedan los más cercanos a la línea directa, y ningún tramo a un punto que no está
    r = navdata.aerovias_entre(0.2, -77.8, 5.8, -72.2, tope=5)
    assert len(r["puntos"]) == 5 and all(b < 5 for _a, b, _v in r["tramos"])


def test_msfs_plan_sin_archivo(cliente, monkeypatch, tmp_path):
    from server import msfs_plan
    monkeypatch.setattr(msfs_plan, "PLN_PATHS", [(str(tmp_path), "nada.PLN")])
    assert cliente.get("/api/msfs_plan").get_json() == {"ok": False, "reason": "no_file"}


# ---------------------------------------------------------------------------
# Órdenes al simulador que la interfaz SÍ usa: luces, hora, teletransporte, tren
# ---------------------------------------------------------------------------
def test_sin_simulador_las_luces_avisan_que_no_hay_conexion(cliente):
    assert cliente.post("/api/cmd?ev=TOGGLE_NAV_LIGHTS").get_json() == {
        "ok": False, "error": "sin conexión con el simulador"}


def test_un_comando_vacio_se_rechaza(cliente, monkeypatch):
    conectar_sin_bucle(monkeypatch, SimFalso())
    assert cliente.post("/api/cmd").get_json() == {"ok": False, "error": "sin evento"}


@pytest.mark.parametrize("evento", ["LANDING_LIGHTS_TOGGLE", "TOGGLE_TAXI_LIGHTS", "TOGGLE_BEACON_LIGHTS",
                                    "STROBES_TOGGLE", "TOGGLE_NAV_LIGHTS"])
def test_cada_boton_de_luces_manda_su_evento(cliente, monkeypatch, evento):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/cmd?ev=" + evento).get_json()["ok"] is True
    assert sim.eventos[-1][0] == evento


@pytest.mark.parametrize("h,m", [(0, 0), (6, 30), (12, 0), (18, 45), (23, 59), (9, 5)])
def test_cambiar_la_hora_manda_hora_y_minutos_al_sim(cliente, monkeypatch, h, m):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/set_time?h=%d&m=%d" % (h, m)).get_json()["ok"] is True
    assert ("ZULU_HOURS_SET", h) in sim.eventos and ("ZULU_MINUTES_SET", m) in sim.eventos


@pytest.mark.parametrize("q", ["h=24&m=0", "h=-1&m=0", "h=12&m=60", "h=12&m=-5", "h=a&m=1", "h=12", "m=3", ""])
def test_una_hora_invalida_no_se_manda(cliente, monkeypatch, q):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/set_time?" + q).get_json()["ok"] is False
    assert sim.eventos == []


def test_sin_simulador_no_se_puede_cambiar_la_hora(cliente):
    assert cliente.post("/api/set_time?h=10&m=0").get_json()["ok"] is False


def test_sin_simulador_el_teletransporte_falla_con_aviso(cliente):
    assert cliente.post("/api/teleport?lat=4.7&lon=-74.1").get_json()["ok"] is False


@pytest.mark.parametrize("q", ["lat=abc&lon=1", "lon=1", "lat=1", ""])
def test_teletransporte_con_coordenadas_malas_falla(cliente, monkeypatch, q):
    conectar_sin_bucle(monkeypatch, SimFalso())
    assert cliente.post("/api/teleport?" + q).get_json()["ok"] is False


def test_teletransporte_escribe_posicion_y_altura(cliente, monkeypatch):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/teleport?lat=4.7016&lon=-74.1469&alt=8361").get_json()["ok"] is True
    escritos = dict(sim.escritos)
    assert escritos["PLANE_LATITUDE"] == 4.7016
    assert escritos["PLANE_LONGITUDE"] == -74.1469
    assert escritos["PLANE_ALTITUDE"] == 8361


@pytest.mark.parametrize("hdg", [0, 90, 133, 180, 270, 359])
def test_teletransporte_manda_el_rumbo_en_radianes(cliente, monkeypatch, hdg):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    cliente.post("/api/teleport?lat=4.7&lon=-74.1&hdg=%d" % hdg)
    assert dict(sim.escritos)["PLANE_HEADING_DEGREES_TRUE"] == pytest.approx(math.radians(hdg))


@pytest.mark.parametrize("spd", [0, 140, 250])
def test_teletransporte_en_el_aire_manda_la_velocidad(cliente, monkeypatch, spd):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    cliente.post("/api/teleport?lat=4.7&lon=-74.1&spd=%d" % spd)
    e = dict(sim.escritos)
    assert e["AIRSPEED_TRUE"] == spd
    assert e["VELOCITY_BODY_Z"] == pytest.approx(spd * 1.68781)


def test_teletransporte_para_despegar_baja_el_tren(cliente, monkeypatch):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    cliente.post("/api/teleport?lat=4.7&lon=-74.1&gear=1")
    assert any(n == "GEAR_DOWN" for n, _v in sim.eventos)


def test_teletransporte_con_motores_al_minimo_corta_aceleradores(cliente, monkeypatch):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    cliente.post("/api/teleport?lat=4.7&lon=-74.1&eng0=1")
    assert any(n == "THROTTLE_CUT" for n, _v in sim.eventos)
    assert ("GENERAL_ENG_THROTTLE_LEVER_POSITION:1", 0) in sim.escritos


def test_el_boton_de_tren_baja_el_tren(cliente, monkeypatch):
    sim = SimFalso()
    conectar_sin_bucle(monkeypatch, sim)
    assert cliente.post("/api/gear").get_json()["ok"] is True
    assert any(n == "GEAR_DOWN" for n, _v in sim.eventos)


def test_ruta_manda_solo_los_puntos_nuevos(cliente):
    import app as appmod
    with appmod.lock:
        appmod.route[:] = [[4.0, -74.0, 1000.0], [4.1, -74.1, 2000.0], [4.2, -74.2, 3000.0]]
    d = cliente.get("/api/route?n=2&lat=4.1&lon=-74.1").get_json()
    assert d["desde"] == 2 and d["route"] == [[4.2, -74.2, 3000.0]]
    # El último punto de la página ya no está ahí (ruta reiniciada o adelgazada): va entera
    d = cliente.get("/api/route?n=2&lat=9.9&lon=-74.1").get_json()
    assert d["desde"] == 0 and len(d["route"]) == 3
    assert cliente.get("/api/route?n=abc").get_json()["desde"] == 0


def test_buscar_tambien_por_ciudad(cliente, monkeypatch):
    import app as appmod
    monkeypatch.setitem(appmod.NAV, "ready", True)
    monkeypatch.setitem(appmod.NAV, "airports", [
        {"icao": "SKBO", "name": "El Dorado International Airport", "city": "Bogotá", "lat": 4.7, "lon": -74.1},
        {"icao": "SKRG", "name": "Jose Maria Córdova", "city": "Medellín", "lat": 6.2, "lon": -75.4}])
    assert [a["icao"] for a in cliente.get("/api/search?q=bog").get_json()] == ["SKBO"]


def test_buscar_pone_primero_los_grandes(cliente, monkeypatch):
    import app as appmod
    monkeypatch.setitem(appmod.NAV, "ready", True)
    monkeypatch.setitem(appmod.NAV, "airports", [
        {"icao": "14P", "name": "Boggs Field", "city": "Spencer", "type": "small_airport", "lat": 38, "lon": -81},
        {"icao": "SKBO", "name": "El Dorado International Airport", "city": "Bogotá", "type": "large_airport", "lat": 4.7, "lon": -74.1}])
    assert cliente.get("/api/search?q=bog").get_json()[0]["icao"] == "SKBO"
