"""server/navdata.py — lectura de aeropuertos, pistas, VOR, intersecciones y aerovías.

Los CSV se escriben acá mismo en la carpeta temporal (con el formato real de OurAirports),
así que no se descarga nada. Si el archivo pesa más de 1000 bytes, la app no intenta bajarlo.
"""
import csv
import math
import random

import pytest

from server import navdata
from server.navdata import (NAV, AWY, load_navdata, nearest_airport, _vors_near, _vor_key,
                            _awy_near, load_airways, load_waypoints, route_by_airways)
from server.geo import _haversine_nm
from conftest import armar_nav


# ---------------------------------------------------------------------------
# Archivos de prueba
# ---------------------------------------------------------------------------
def _csv(path, cabecera, filas):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cabecera)
        w.writeheader()
        for r in filas:
            w.writerow({k: r.get(k, "") for k in cabecera})


CAB_AP = ["id", "ident", "type", "name", "latitude_deg", "longitude_deg", "elevation_ft",
          "continent", "iso_country", "municipality"]
CAB_RW = ["id", "airport_ref", "airport_ident", "length_ft", "width_ft", "surface", "le_ident",
          "le_latitude_deg", "le_longitude_deg", "he_ident", "he_latitude_deg", "he_longitude_deg"]
CAB_NV = ["id", "filename", "ident", "name", "type", "frequency_khz", "latitude_deg", "longitude_deg"]


def _relleno(n, tipo):
    """Filas de relleno para pasar los 1000 bytes (y de paso probar que se filtran)."""
    return [{"ident": "XX%02d" % i, "type": tipo, "name": "Relleno %d" % i,
             "latitude_deg": "1.0", "longitude_deg": "1.0"} for i in range(n)]


@pytest.fixture
def csv_ourairports(datos_temporales):
    d = datos_temporales
    aeropuertos = [
        {"ident": "SKRG", "type": "large_airport", "name": "José María Córdova", "latitude_deg": "6.1645",
         "longitude_deg": "-75.4231", "elevation_ft": "7031", "municipality": "Rionegro"},
        {"ident": "SKBO", "type": "large_airport", "name": "El Dorado", "latitude_deg": "4.7016",
         "longitude_deg": "-74.1469", "elevation_ft": "8361", "municipality": "Bogotá"},
        {"ident": "SKMD", "type": "medium_airport", "name": "Olaya Herrera", "latitude_deg": "6.2205",
         "longitude_deg": "-75.5906", "elevation_ft": "4949"},
        {"ident": "SKAR", "type": "small_airport", "name": "El Edén", "latitude_deg": "4.4528",
         "longitude_deg": "-75.7664", "elevation_ft": ""},
        {"ident": "HELI", "type": "heliport", "name": "Helipuerto", "latitude_deg": "6.0", "longitude_deg": "-75.0"},
        {"ident": "CERR", "type": "closed", "name": "Cerrado", "latitude_deg": "6.0", "longitude_deg": "-75.0"},
        {"ident": "AGUA", "type": "seaplane_base", "name": "Hidro", "latitude_deg": "6.0", "longitude_deg": "-75.0"},
        {"ident": "MALO", "type": "small_airport", "name": "Sin coordenadas", "latitude_deg": "abc", "longitude_deg": ""},
    ] + _relleno(30, "heliport")
    _csv(d / "airports.csv", CAB_AP, aeropuertos)

    pistas = [
        # SKRG 01/19: de sur a norte, 11483 ft x 148 ft
        {"airport_ident": "SKRG", "length_ft": "11483", "width_ft": "148", "le_ident": "01",
         "le_latitude_deg": "6.1500", "le_longitude_deg": "-75.4230",
         "he_ident": "19", "he_latitude_deg": "6.1800", "he_longitude_deg": "-75.4230"},
        # SKBO 13L/31R sin largo ni ancho: se calculan
        {"airport_ident": "SKBO", "length_ft": "", "width_ft": "", "le_ident": "13L",
         "le_latitude_deg": "4.7200", "le_longitude_deg": "-74.1600",
         "he_ident": "31R", "he_latitude_deg": "4.6900", "he_longitude_deg": "-74.1300"},
        {"airport_ident": "SKBO", "length_ft": "12467", "width_ft": "148", "le_ident": "13R",
         "le_latitude_deg": "4.7100", "le_longitude_deg": "-74.1500",
         "he_ident": "31L", "he_latitude_deg": "4.6800", "he_longitude_deg": "-74.1200"},
        # Pista sin coordenadas: se descarta
        {"airport_ident": "SKMD", "length_ft": "8202", "le_ident": "02", "he_ident": "20"},
    ] + [{"airport_ident": "XX%02d" % i, "length_ft": "1000", "le_latitude_deg": "1", "le_longitude_deg": "1",
          "he_latitude_deg": "1.01", "he_longitude_deg": "1"} for i in range(20)]
    _csv(d / "runways.csv", CAB_RW, pistas)

    navaids = [
        {"ident": "RNG", "name": "Rionegro", "type": "VOR-DME", "frequency_khz": "114300",
         "latitude_deg": "6.17", "longitude_deg": "-75.43"},
        {"ident": "BOG", "name": "Bogotá", "type": "VOR", "frequency_khz": "115900",
         "latitude_deg": "4.70", "longitude_deg": "-74.13"},
        {"ident": "VTC", "name": "Vortac", "type": "VORTAC", "frequency_khz": "112000",
         "latitude_deg": "5.0", "longitude_deg": "-75.0"},
        {"ident": "DVR", "name": "Doppler", "type": "DVOR", "frequency_khz": "abc",
         "latitude_deg": "5.5", "longitude_deg": "-75.5"},
        {"ident": "NDB1", "name": "Un NDB", "type": "NDB", "frequency_khz": "350",
         "latitude_deg": "5.0", "longitude_deg": "-75.0"},
        {"ident": "TAC", "name": "Solo TACAN", "type": "TACAN", "latitude_deg": "5", "longitude_deg": "-75"},
    ] + _relleno(30, "NDB")
    _csv(d / "navaids.csv", CAB_NV, navaids)
    return d


def _por_icao(icao):
    return next((a for a in NAV["airports"] if a["icao"] == icao), None)


# ---------------------------------------------------------------------------
# Aeropuertos
# ---------------------------------------------------------------------------
def test_con_los_csv_presentes_la_navdata_queda_lista_sin_internet(csv_ourairports):
    load_navdata()
    assert NAV["ready"] is True


@pytest.mark.parametrize("icao", ["SKRG", "SKBO", "SKMD", "SKAR"])
def test_los_aeropuertos_chicos_medianos_y_grandes_se_cargan(csv_ourairports, icao):
    load_navdata()
    assert _por_icao(icao) is not None


@pytest.mark.parametrize("icao", ["HELI", "CERR", "AGUA", "XX00", "XX29"])
def test_helipuertos_cerrados_e_hidropuertos_no_se_cargan(csv_ourairports, icao):
    load_navdata()
    assert _por_icao(icao) is None


def test_un_aeropuerto_con_coordenadas_rotas_se_salta_sin_romper_nada(csv_ourairports):
    load_navdata()
    assert _por_icao("MALO") is None
    assert len(NAV["airports"]) == 4


def test_cada_aeropuerto_trae_nombre_ciudad_coordenadas_y_elevacion(csv_ourairports):
    load_navdata()
    a = _por_icao("SKRG")
    assert a["name"] == "José María Córdova"
    assert a["city"] == "Rionegro"
    assert a["lat"] == pytest.approx(6.1645) and a["lon"] == pytest.approx(-75.4231)
    assert a["elev_ft"] == "7031"
    assert a["type"] == "large_airport"


# ---------------------------------------------------------------------------
# Pistas
# ---------------------------------------------------------------------------
def test_las_pistas_se_pegan_a_su_aeropuerto(csv_ourairports):
    load_navdata()
    assert len(_por_icao("SKRG")["runways"]) == 1
    assert len(_por_icao("SKBO")["runways"]) == 2


def test_una_pista_sin_coordenadas_se_descarta(csv_ourairports):
    load_navdata()
    assert _por_icao("SKMD")["runways"] == []


def test_una_pista_de_sur_a_norte_tiene_rumbo_cero(csv_ourairports):
    load_navdata()
    assert _por_icao("SKRG")["runways"][0]["hdg"] == pytest.approx(0, abs=0.1)


def test_el_nombre_de_la_pista_junta_las_dos_cabeceras(csv_ourairports):
    load_navdata()
    assert _por_icao("SKRG")["runways"][0]["name"] == "01/19"


def test_el_largo_de_la_pista_pasa_de_pies_a_metros(csv_ourairports):
    load_navdata()
    assert _por_icao("SKRG")["runways"][0]["len_m"] == round(11483 * 0.3048)
    assert _por_icao("SKRG")["runways"][0]["wid_m"] == round(148 * 0.3048)


def test_sin_largo_en_el_csv_se_calcula_con_las_coordenadas(csv_ourairports):
    load_navdata()
    pista = next(r for r in _por_icao("SKBO")["runways"] if r["name"] == "13L/31R")
    esperado = round(_haversine_nm(4.72, -74.16, 4.69, -74.13) * 1852)
    assert pista["len_m"] == esperado


def test_sin_ancho_en_el_csv_se_asumen_45_metros(csv_ourairports):
    load_navdata()
    pista = next(r for r in _por_icao("SKBO")["runways"] if r["name"] == "13L/31R")
    assert pista["wid_m"] == 45


def test_el_centro_de_la_pista_es_el_punto_medio(csv_ourairports):
    load_navdata()
    c = _por_icao("SKRG")["runways"][0]["center"]
    assert c[0] == pytest.approx(6.165) and c[1] == pytest.approx(-75.423)


# ---------------------------------------------------------------------------
# VOR
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("ident", ["RNG", "BOG", "VTC", "DVR"])
def test_vor_vordme_vortac_y_dvor_se_cargan(csv_ourairports, ident):
    load_navdata()
    assert any(v["id"] == ident for v in NAV["vors"])


@pytest.mark.parametrize("ident", ["NDB1", "TAC", "XX00"])
def test_ndb_y_tacan_no_son_vor_y_no_se_cargan(csv_ourairports, ident):
    load_navdata()
    assert not any(v["id"] == ident for v in NAV["vors"])


@pytest.mark.parametrize("ident,freq", [("RNG", "114.30"), ("BOG", "115.90"), ("VTC", "112.00")])
def test_la_frecuencia_pasa_de_khz_a_mhz_con_dos_decimales(csv_ourairports, ident, freq):
    load_navdata()
    assert next(v for v in NAV["vors"] if v["id"] == ident)["freq"] == freq


def test_una_frecuencia_ilegible_se_deja_como_vino(csv_ourairports):
    load_navdata()
    assert next(v for v in NAV["vors"] if v["id"] == "DVR")["freq"] == "abc"


def test_sin_archivos_y_sin_internet_la_navdata_queda_vacia_pero_no_explota(datos_temporales):
    load_navdata()
    assert NAV["airports"] == [] and NAV["vors"] == []


# ---------------------------------------------------------------------------
# Aeropuerto más cercano (se usa para el origen y destino del historial)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("lat,lon,esperado", [
    (6.1645, -75.4231, "SKRG"), (6.20, -75.43, "SKRG"), (6.2205, -75.5906, "SKMD"),
    (6.21, -75.58, "SKMD"), (4.70, -74.15, "SKBO"), (4.75, -74.10, "SKBO"),
    (3.55, -76.38, "SKCL"), (10.89, -74.78, "SKBQ"), (10.44, -75.51, "SKCG"),
    (12.58, -81.71, "SKSP"), (7.13, -73.18, "SKBG"), (7.93, -72.51, "SKCC"),
])
def test_el_aeropuerto_mas_cercano_es_el_correcto(nav_colombia, lat, lon, esperado):
    assert nearest_airport(lat, lon)["icao"] == esperado


@pytest.mark.parametrize("lat,lon", [(0.0, -80.0), (15.0, -70.0), (2.0, -70.0), (-4.0, -75.0)])
def test_si_no_hay_aeropuerto_a_25_nm_devuelve_none(nav_colombia, lat, lon):
    assert nearest_airport(lat, lon) is None


def test_el_radio_maximo_se_puede_agrandar(nav_colombia):
    assert nearest_airport(6.1645, -76.3) is None                 # SKMD queda a ~42 NM
    assert nearest_airport(6.1645, -76.3, max_nm=60)["icao"] == "SKMD"


def test_si_la_navdata_no_esta_lista_no_hay_aeropuerto_cercano():
    NAV["ready"] = False
    assert nearest_airport(6.16, -75.42) is None


def test_sin_posicion_no_hay_aeropuerto_cercano(nav_colombia):
    assert nearest_airport(None, None) is None


# ---------------------------------------------------------------------------
# VOR cercanos (índice por celdas): tiene que dar lo MISMO que revisar uno por uno
# ---------------------------------------------------------------------------
_rnd = random.Random(7)
VORS_AL_AZAR = [("V%03d" % i, "VOR %d" % i, _rnd.uniform(-10, 15), _rnd.uniform(-85, -65), "110.00")
                for i in range(300)]
CONSULTAS = [(_rnd.uniform(-8, 13), _rnd.uniform(-83, -67), _rnd.choice([20, 50, 100, 150, 250]))
             for _ in range(40)]


@pytest.mark.parametrize("lat,lon,radio", CONSULTAS)
def test_vors_cercanos_por_celdas_da_lo_mismo_que_revisar_todos(lat, lon, radio):
    armar_nav(aeropuertos=[], vors=VORS_AL_AZAR)
    rapido = sorted(_vor_key(v) for _d, v in _vors_near(lat, lon, radio))
    lento = sorted(_vor_key(v) for v in NAV["vors"]
                   if _haversine_nm(lat, lon, v["lat"], v["lon"]) <= radio)
    assert rapido == lento


def test_vors_cercanos_devuelve_la_distancia_correcta(nav_colombia):
    for d, v in _vors_near(6.1645, -75.4231, 100):
        assert d == pytest.approx(_haversine_nm(6.1645, -75.4231, v["lat"], v["lon"]))


def test_dos_vor_con_el_mismo_nombre_en_distinto_lugar_tienen_claves_distintas():
    a = {"id": "ABC", "lat": 1.0, "lon": 2.0}
    b = {"id": "ABC", "lat": 40.0, "lon": -3.0}
    assert _vor_key(a) != _vor_key(b)


def test_un_vor_cruzando_el_antimeridiano_tambien_aparece_cerca():
    armar_nav(aeropuertos=[], vors=[("FIJ", "Al otro lado", 0.0, -179.9, "110.00")])
    assert len(_vors_near(0.0, 179.9, 50)) == 1          # están a 12 NM


def test_un_vor_justo_en_lon_180_aparece_desde_los_dos_lados():
    armar_nav(aeropuertos=[], vors=[("ANT", "En el antimeridiano", 0.0, 180.0, "110.00")])
    assert len(_vors_near(0.0, 179.9, 50)) == 1
    assert len(_vors_near(0.0, -179.9, 50)) == 1


def test_con_un_radio_enorme_no_se_repiten_vors():
    armar_nav(aeropuertos=[], vors=[("POL", "Cerca del polo", 89.0, 10.0, "110.00")])
    assert len(_vors_near(89.5, 0.0, 3000)) == 1         # el rango de celdas da la vuelta entera


def test_un_punto_de_aerovia_cruzando_el_antimeridiano_tambien_aparece_cerca():
    k = navdata._awy_key("PAC", 0.0, -179.9)
    AWY.update({"graph": {k: []}, "pos": {k: ("PAC", 0.0, -179.9)},
                "cells": {(0, navdata._celda_lon(-179.9)): [k]}, "ready": True})
    assert [kk for _d, kk in _awy_near(0.0, 179.9, 50)] == [k]


# ---------------------------------------------------------------------------
# Intersecciones (waypoints de 5 letras)
# ---------------------------------------------------------------------------
def _waypoints_csv(d, filas):
    _csv(d / "waypoints.csv", ["IDENT", "LATITUDE", "LONGITUDE", "COUNTRY_CODE"], filas)


def test_las_intersecciones_se_indexan_por_nombre_en_mayusculas(datos_temporales):
    _waypoints_csv(datos_temporales, [{"IDENT": "isvon", "LATITUDE": "5.5", "LONGITUDE": "-75.1",
                                       "COUNTRY_CODE": "CO"}])
    load_waypoints()
    assert NAV["waypoints"]["ISVON"][0]["lat"] == 5.5


def test_un_nombre_repetido_en_varios_paises_guarda_todos(datos_temporales):
    _waypoints_csv(datos_temporales, [
        {"IDENT": "MATRO", "LATITUDE": "5", "LONGITUDE": "-75", "COUNTRY_CODE": "CO"},
        {"IDENT": "MATRO", "LATITUDE": "40", "LONGITUDE": "-3", "COUNTRY_CODE": "ES"},
    ])
    load_waypoints()
    assert len(NAV["waypoints"]["MATRO"]) == 2


@pytest.mark.parametrize("fila", [
    {"IDENT": "", "LATITUDE": "5", "LONGITUDE": "-75"},
    {"IDENT": "MALO1", "LATITUDE": "x", "LONGITUDE": "-75"},
    {"IDENT": "MALO2", "LATITUDE": "5", "LONGITUDE": ""},
])
def test_intersecciones_sin_nombre_o_coordenadas_se_saltan(datos_temporales, fila):
    _waypoints_csv(datos_temporales, [fila, {"IDENT": "BIENN", "LATITUDE": "1", "LONGITUDE": "1"}])
    load_waypoints()
    assert list(NAV["waypoints"]) == ["BIENN"]


# ---------------------------------------------------------------------------
# Aerovías (formato earth_awy.dat de X-Plane)
# ---------------------------------------------------------------------------
def _grilla_aerovias(d, extra=()):
    """Red cuadriculada de puntos cada 0.5 grados entre (0..6, -78..-72). Las filas son
    aerovías 'UAxx' (este-oeste) y las columnas 'UBxx' (norte-sur)."""
    lineas = []
    pasos_lat = [i * 0.5 for i in range(13)]
    pasos_lon = [-78 + j * 0.5 for j in range(13)]
    for i, la in enumerate(pasos_lat):
        for j, lo in enumerate(pasos_lon):
            nombre = "P%02d%02d" % (i, j)
            if j + 1 < len(pasos_lon):
                lineas.append("%s %.4f %.4f P%02d%02d %.4f %.4f 11 245 460 UA%d"
                              % (nombre, la, lo, i, j + 1, la, pasos_lon[j + 1], 300 + i))
            if i + 1 < len(pasos_lat):
                lineas.append("%s %.4f %.4f P%02d%02d %.4f %.4f 11 245 460 UB%d"
                              % (nombre, la, lo, i + 1, j, pasos_lat[i + 1], lo, 500 + j))
    lineas.extend(extra)
    (d / "airways.dat").write_text("I\n1100 Version\n" + "\n".join(lineas) + "\n99\n", encoding="utf-8")


def test_con_mas_de_100_tramos_la_red_de_aerovias_queda_lista(datos_temporales):
    _grilla_aerovias(datos_temporales)
    load_airways()
    assert AWY["ready"] is True


def test_con_pocos_tramos_la_red_no_se_da_por_lista(datos_temporales):
    (datos_temporales / "airways.dat").write_text(
        "A 1 1 B 1 2 11 245 460 UA1\nB 1 2 C 1 3 11 245 460 UA1\n", encoding="utf-8")
    load_airways()
    assert AWY["ready"] is False


def test_las_aerovias_se_vuelan_en_los_dos_sentidos(datos_temporales):
    _grilla_aerovias(datos_temporales)
    load_airways()
    for a, vecinos in AWY["graph"].items():
        for b, d, via in vecinos:
            assert any(x == a for x, _d, _v in AWY["graph"][b]), (a, b)


def test_un_tramo_de_mas_de_600_nm_se_descarta(datos_temporales):
    _grilla_aerovias(datos_temporales, extra=["LEJ1 0 0 LEJ2 0 20 11 245 460 UZ1"])
    load_airways()
    assert navdata._awy_key("LEJ1", 0, 0) not in AWY["graph"]


def test_las_lineas_rotas_del_archivo_se_ignoran(datos_temporales):
    _grilla_aerovias(datos_temporales, extra=["linea rota", "A x y B 1 2 11 245 460 UQ1"])
    load_airways()
    assert AWY["ready"] is True


@pytest.mark.parametrize("radio", [20, 40, 80, 120])
def test_puntos_de_aerovia_cercanos_estan_dentro_del_radio_y_ordenados(datos_temporales, radio):
    _grilla_aerovias(datos_temporales)
    load_airways()
    cerca = _awy_near(3.0, -75.0, radio)
    assert cerca, "tiene que haber puntos cerca del centro de la grilla"
    assert all(d <= radio for d, _k in cerca)
    assert [d for d, _k in cerca] == sorted(d for d, _k in cerca)


RUTAS_AEROVIA = [((0.2, -77.8), (5.8, -72.2)), ((5.8, -77.8), (0.2, -72.2)), ((3.0, -77.9), (3.0, -72.1)),
                 ((0.1, -75.0), (5.9, -75.0)), ((1.0, -76.0), (4.0, -73.0)), ((5.5, -72.5), (0.5, -77.5))]


@pytest.mark.parametrize("origen,destino", RUTAS_AEROVIA)
def test_una_ruta_por_aerovias_solo_salta_entre_puntos_unidos(datos_temporales, origen, destino):
    _grilla_aerovias(datos_temporales)
    load_airways()
    ruta = route_by_airways(*origen, *destino)
    assert ruta and len(ruta) >= 2
    for a, b in zip(ruta, ruta[1:]):
        ka = navdata._awy_key(a["id"], a["lat"], a["lon"])
        kb = navdata._awy_key(b["id"], b["lat"], b["lon"])
        assert any(x == kb for x, _d, _v in AWY["graph"][ka]), (a["id"], b["id"])


@pytest.mark.parametrize("origen,destino", RUTAS_AEROVIA)
def test_una_ruta_por_aerovias_empieza_cerca_del_origen_y_termina_cerca_del_destino(
        datos_temporales, origen, destino):
    _grilla_aerovias(datos_temporales)
    load_airways()
    ruta = route_by_airways(*origen, *destino)
    assert _haversine_nm(*origen, ruta[0]["lat"], ruta[0]["lon"]) <= 80
    assert _haversine_nm(*destino, ruta[-1]["lat"], ruta[-1]["lon"]) <= 80


@pytest.mark.parametrize("origen,destino", RUTAS_AEROVIA)
def test_penalizar_las_aerovias_usadas_cambia_la_ruta(datos_temporales, origen, destino):
    _grilla_aerovias(datos_temporales)
    load_airways()
    primera = route_by_airways(*origen, *destino)
    usadas = {p["via"] for p in primera if p["via"]}
    segunda = route_by_airways(*origen, *destino, penal=usadas)
    assert segunda is not None
    assert [p["via"] for p in segunda] != [p["via"] for p in primera]


def test_sin_red_de_aerovias_no_hay_ruta():
    assert route_by_airways(0, 0, 1, 1) is None


def test_si_el_destino_esta_lejos_de_toda_aerovia_no_hay_ruta(datos_temporales):
    _grilla_aerovias(datos_temporales)
    load_airways()
    assert route_by_airways(3.0, -75.0, 40.0, -3.0) is None


def test_un_aeropuerto_que_cambio_de_codigo_sale_con_el_nuevo():
    """OurAirports guarda Lima como SPIM; el juego, las redes y el METAR dicen SPJC (2026-12-22)."""
    f, ids = navdata._codigo, {"SPIM", "SKRG", "SKBO"}
    lima = {"ident": "SPIM", "icao_code": "SPJC"}
    assert f(lima, ids, {}) == f(lima, ids, {"SPJC": []}) == "SPJC"
    assert f(lima, ids, {"SPIM": []}) == "SPIM"                         # el juego todavía usa el viejo
    assert f({"ident": "SKRG", "icao_code": "SKBO"}, ids, {}) == "SKRG"      # ese código ya es de otro
    assert f({"ident": "SKRG"}, ids, {}) == f({"ident": "SKRG", "icao_code": "X1"}, ids, {}) == "SKRG"
    from server import despacho
    a = {"icao": "SPJC", "viejo": "SPIM"}
    assert despacho.indice_nav([a]) == {"SPJC": a, "SPIM": a}
