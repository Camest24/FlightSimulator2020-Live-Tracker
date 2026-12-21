"""El avión que está cargado en MSFS manda (lo que pasó el 2026-12-21).

Después de un viaje de Avianca en el 787, un 747 de carga de Atlas Air y un Pilatus seguían
saliendo como vuelos de Avianca, con la cabina de pasajeros de un A320, y un "AV123 de
Avianca en Icon A5" quedó guardado para siempre. Además, la pantalla de carga de MSFS (que
pone el avión en 0,0) dejó un vuelo de 3,7 min en el historial.
"""
from server import cabina, despacho, pasajeros
from server.flight_store import read_history
from simfalso import SimFalso, correr_telemetria

PILATUS = {"aircraft": "Pilatus PC-6 Porter", "ac_icao": "PC6T", "ac_mtow_lb": 6100}
ATLAS = {"aircraft": "Boeing 747-4 Atlas Air", "ac_icao": "B744", "ac_mtow_lb": 875000}


def _muestra(o=None, d=None, **k):
    m = {"on_ground": True, "lat": 6.1645, "lon": -75.4231, "alt": 7000, "gs": 0, "vs": 0,
         "local_time": 36000, "ac_icao": "A20N", "aircraft": "FBW A320 Neo Avianca",
         "fplan": {"from_icao": o, "to_icao": d} if o else None}
    m.update(k)
    return m


def _vueltas(muestra, n=4):
    return [cabina.sincronizar_plan_msfs(muestra)[1] for _ in range(n)]


def _terminado_con_avianca():
    """Como quedó data/despacho.json: viaje terminado, pero la aerolínea anotada."""
    despacho.guardar(dict(despacho.estado_vacio(), aerolinea="avianca", posicion="SKBO"))


def _viaje_asignado():
    despacho.guardar(dict(despacho.estado_vacio(), aerolinea="avianca", tramo=0, viaje={
        "aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N",
        "modo_jornada": "dia_normal", "tramos": [
            {"vuelo": "AV1", "origen": "SKRG", "destino": "SKBO", "estado": "pendiente"}]}))


# ---------------------------------------------------------------------------
# La aerolínea sale de la librea, no del viaje anterior
# ---------------------------------------------------------------------------
def test_el_747_de_atlas_air_no_sale_como_vuelo_de_avianca():
    _terminado_con_avianca()
    _vueltas(_muestra("SKBO", "KMIA", **ATLAS))
    v = despacho.cargar()["viaje"]
    assert v["aerolinea"] == "atlas_air" and v["aerolinea_nombre"] == "Atlas Air"


def test_un_avion_con_librea_desconocida_no_hereda_la_aerolinea_anterior():
    _terminado_con_avianca()
    _vueltas(_muestra("LEMD", "EGLL", aircraft="Boeing 787-8 House Livery", ac_icao="B788"))
    assert despacho.cargar()["viaje"]["aerolinea"] is None


def test_el_catalogo_de_colombia_no_le_da_aerolinea_a_otro_equipo():
    # Un 747 sin librea en una ruta del catálogo no es de Avianca (nadie vuela 747 ahí)
    _vueltas(_muestra("SKBO", "SKRG", aircraft="Boeing 747-400 House Livery", ac_icao="B744"))
    assert despacho.cargar()["viaje"]["aerolinea"] is None


def test_cargar_un_pilatus_sobre_un_vuelo_rapido_de_avianca_lo_deja_sin_aerolinea():
    _vueltas(_muestra("SKRG", "SKBO"))
    assert despacho.cargar()["viaje"]["aerolinea"] == "avianca"
    _vueltas(_muestra("SKRG", "SKBO", aircraft="Pilatus PC-12 NGX", ac_icao="PC12"))
    v = despacho.cargar()["viaje"]
    assert v["aerolinea"] is None and v["tipo"] == "PC12"


# ---------------------------------------------------------------------------
# Un vuelo rápido de MSFS no queda para siempre
# ---------------------------------------------------------------------------
def _fantasma_icon_a5():
    _vueltas(_muestra("UUDD", "LGSO", aircraft="Icon A5 Asobo", ac_icao="", lat=55.41, lon=37.90))
    assert despacho.cargar()["viaje"]["aeronave"] == "Icon A5 Asobo"


def test_el_viaje_de_msfs_se_suelta_al_cambiar_de_avion_sin_plan():
    _fantasma_icon_a5()
    _vueltas(_muestra(**PILATUS), n=cabina.MSFS_SOLTAR_HITS + 1)
    assert despacho.cargar()["viaje"] is None


def test_unos_segundos_sin_plan_no_sueltan_nada():
    _fantasma_icon_a5()
    _vueltas(_muestra(**PILATUS), n=cabina.MSFS_SOLTAR_HITS - 2)
    assert despacho.cargar()["viaje"] is not None


def test_el_mismo_avion_en_el_origen_sin_plan_conserva_el_viaje():
    _fantasma_icon_a5()
    _vueltas(_muestra(aircraft="Icon A5 Asobo", ac_icao="", lat=55.41, lon=37.90), n=15)
    assert despacho.cargar()["viaje"] is not None


def test_en_el_aire_nunca_se_suelta():
    _fantasma_icon_a5()
    _vueltas(_muestra(on_ground=False, **PILATUS), n=15)
    assert despacho.cargar()["viaje"] is not None


def test_un_viaje_asignado_por_el_usuario_no_se_suelta():
    _viaje_asignado()
    _vueltas(_muestra(**PILATUS), n=15)
    assert despacho.cargar()["viaje"]["tramos"][0]["destino"] == "SKBO"


# ---------------------------------------------------------------------------
# Con otro avión, el viaje asignado espera: ni manda en la cabina ni se cierra
# ---------------------------------------------------------------------------
def test_un_pilatus_no_muestra_a_avianca_ni_la_cabina_del_a320():
    _viaje_asignado()
    est = despacho.cargar()
    ctx = cabina.contexto(_muestra(**PILATUS), est)
    assert ctx["slug"] is None and ctx["categoria"] == "privado"
    cabina.procesar(_muestra(**PILATUS), 1000.0, est)
    r = cabina.resumen_pasajeros()
    assert r["cabina"] == "Avioneta" and sum(z["filas"] for z in r["zonas"]) == 2


def test_con_el_avion_del_viaje_la_cabina_es_la_de_avianca():
    _viaje_asignado()
    ctx = cabina.contexto(_muestra(), despacho.cargar())
    assert ctx["slug"] == "avianca" and ctx["vuelo"] == "AV1"


def test_salir_del_origen_en_un_pilatus_no_hace_ni_desvia_el_tramo():
    _viaje_asignado()
    est = despacho.cargar()
    vuelo = {"from_icao": "SKRG", "to_icao": "SKMD", "avion": PILATUS["aircraft"],
             "ac_mtow_lb": PILATUS["ac_mtow_lb"]}
    nuevo, info = despacho.al_archivar(est, vuelo)
    assert info is None and nuevo["viaje"]["tramos"][0]["estado"] == "pendiente"


def test_con_el_avion_del_viaje_el_tramo_si_se_cierra():
    _viaje_asignado()
    vuelo = {"from_icao": "SKRG", "to_icao": "SKBO", "avion": "FBW A320 Neo Avianca", "ac_icao": "A20N"}
    _, info = despacho.al_archivar(despacho.cargar(), vuelo)
    assert info is not None and info["tramo"] == "1/1"


# ---------------------------------------------------------------------------
# Cargueros y cabinas
# ---------------------------------------------------------------------------
def test_un_carguero_va_sin_pasajeros():
    for m in (_muestra(**ATLAS), _muestra(aircraft="Airbus A330-200F", ac_icao="A332")):
        assert cabina.contexto(m, {})["estilo"] == "carga"
    cabina.procesar(_muestra(**ATLAS), 1000.0, {})
    assert cabina.resumen_pasajeros()["sin_pasajeros"] is True


def test_cabinas_genericas_por_tamano():
    assert pasajeros.cabina_para("PC12") == "PC12"
    assert pasajeros.cabina_para(None, "privado", 6100) == "_avioneta"
    assert pasajeros.cabina_para(None, "privado", 30000) == "_ejecutivo"
    assert pasajeros.cabina_para(None, "widebody", 500000) == "_ancho"
    assert pasajeros.cabina_para(None, None, None) is None      # sin saber nada: la del A320


def test_otro_avion_en_tierra_rearma_la_cabina_aunque_el_anterior_haya_aterrizado():
    cabina.procesar(_muestra(**ATLAS), 1000.0, {})
    cabina._pasajeros.toco = True          # el vuelo anterior ya aterrizó
    cabina.procesar(_muestra(**PILATUS), 1001.0, {})
    assert cabina._pasajeros.toco is False
    assert cabina.resumen_pasajeros()["cabina"] == "Avioneta"


# ---------------------------------------------------------------------------
# La pantalla de carga no es un vuelo
# ---------------------------------------------------------------------------
def test_la_pantalla_de_carga_en_0_0_no_deja_un_vuelo(monkeypatch, reloj):
    sim = SimFalso(PLANE_LATITUDE=0.0, PLANE_LONGITUDE=0.0, SIM_ON_GROUND=0)

    def deriva(s, r, n):                    # MSFS mueve el avión un poquito mientras carga
        s.v["PLANE_LONGITUDE"] = 0.0002 * n
        s.v["SIM_ON_GROUND"] = n % 2
    correr_telemetria(monkeypatch, reloj, sim, 300, deriva)
    import app as appmod
    assert appmod.route == [] and appmod.fue_al_aire is False
    assert read_history() == []


def test_la_pagina_sabe_que_el_avion_cargado_no_es_el_del_viaje(cliente):
    from server import core
    _viaje_asignado()
    with core.lock:
        core.state.update(_muestra(**PILATUS))
    aj = cliente.get("/api/despacho").get_json()["avion_ajeno"]
    assert aj == {"cargado": "Pilatus PC-6 Porter", "viaje": "A20N"}
    with core.lock:
        core.state.update(_muestra(ac_mtow_lb=None))
    assert cliente.get("/api/despacho").get_json()["avion_ajeno"] is None
