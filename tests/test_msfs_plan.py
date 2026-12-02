"""server/msfs_plan.py — lectura del plan que armaste en el mapa del mundo de MSFS (.PLN).

README: "Si armaste un plan de vuelo en el mapa del mundo de MSFS, la app lo detecta y
adopta el destino sola".
"""
import os

import pytest

from server import msfs_plan
from server.msfs_plan import _parse_world_position, read_msfs_plan, _num


# ---------------------------------------------------------------------------
# Coordenadas en el formato de MSFS: N10° 26' 30.00",W75° 30' 45.00",+000035.00
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("texto,lat,lon", [
    ('N10° 26\' 30.00",W75° 30\' 45.00",+000035.00', 10.441667, -75.5125),
    ('S33° 56\' 49.00",E151° 10\' 38.00",+000021.00', -33.946944, 151.177222),
    ('N6° 9\' 52.20",W75° 25\' 23.16",+007031.00', 6.1645, -75.4231),
    ('N0° 0\' 0.00",E0° 0\' 0.00",+000000.00', 0.0, 0.0),
    ('S0° 30\' 0.00",W0° 30\' 0.00",+000000.00', -0.5, -0.5),
    ('N51° 28\' 39.00",W0° 27\' 41.00",+000083.00', 51.4775, -0.461389),
    ('N40° 38\' 23.00",W73° 46\' 44.00",+000013.00', 40.639722, -73.778889),
    ('S34° 49\' 20.00",W58° 32\' 8.00",+000067.00', -34.822222, -58.535556),
    ('N35° 33\' 12.00",E139° 46\' 52.00",+000035.00', 35.553333, 139.781111),
    ('N89° 59\' 59.99",E179° 59\' 59.99",+000000.00', 89.999997, 179.999997),
])
def test_coordenadas_de_msfs_pasan_a_grados_decimales(texto, lat, lon):
    la, lo = _parse_world_position(texto)
    assert la == pytest.approx(lat, abs=1e-5)
    assert lo == pytest.approx(lon, abs=1e-5)


@pytest.mark.parametrize("texto", [None, "", "basura", "10,20", "X10° 0' 0\",W75° 0' 0\"",
                                   'N10° 26\' 30.00"', "N, W"])
def test_coordenadas_ilegibles_dan_none(texto):
    assert _parse_world_position(texto) is None


@pytest.mark.parametrize("texto,esperado", [
    ("35000", 35000), ("35000.00", 35000), ("12500.6", 12501), ("0", None), ("-100", None),
    ("", None), (None, None), ("abc", None),
])
def test_altitud_de_crucero_del_plan(texto, esperado):
    assert _num(texto) == esperado


# ---------------------------------------------------------------------------
# Archivo .PLN completo
# ---------------------------------------------------------------------------
PLN = """<?xml version="1.0" encoding="UTF-8"?>
<SimBase.Document Type="AceXML" version="1,0">
  <FlightPlan.FlightPlan>
    <Title>{titulo}</Title>
    <FPType>IFR</FPType>
    <CruisingAlt>{crucero}</CruisingAlt>
    <DepartureID>{salida}</DepartureID>
    <DestinationID>{destino}</DestinationID>
    {waypoints}
  </FlightPlan.FlightPlan>
</SimBase.Document>
"""


def _wp(ident, tipo, pos):
    return ('<ATCWaypoint id="%s"><ATCWaypointType>%s</ATCWaypointType>'
            '<WorldPosition>%s</WorldPosition></ATCWaypoint>' % (ident, tipo, pos))


WPS_SKRG_SKBO = [
    _wp("SKRG", "Airport", 'N6° 9\' 52.20",W75° 25\' 23.16",+007031.00'),
    _wp("TIMECLIMB", "User", 'N5° 50\' 0.00",W75° 10\' 0.00",+020000.00'),
    _wp("RNG", "VOR", 'N6° 10\' 12.00",W75° 25\' 48.00",+000000.00'),
    _wp("TIMECRUIS", "User", 'N5° 30\' 0.00",W74° 50\' 0.00",+030000.00'),
    _wp("MQU", "VOR", 'N5° 12\' 36.00",W74° 53\' 24.00",+000000.00'),
    _wp("TIMEDSCNT", "User", 'N5° 0\' 0.00",W74° 30\' 0.00",+030000.00'),
    _wp("SKBO", "Airport", 'N4° 42\' 5.76",W74° 8\' 48.84",+008361.00'),
]


@pytest.fixture
def pln(tmp_path, monkeypatch):
    """Escribe un CustomFlight.PLN en la carpeta temporal y hace que la app lo encuentre."""
    ruta = tmp_path / "CustomFlight.PLN"
    monkeypatch.setattr(msfs_plan, "PLN_PATHS", [(str(tmp_path), "CustomFlight.PLN")])

    def escribir(titulo="SKRG a SKBO", crucero="30000.000", salida="SKRG", destino="SKBO", wps=None):
        wps = WPS_SKRG_SKBO if wps is None else wps
        ruta.write_text(PLN.format(titulo=titulo, crucero=crucero, salida=salida, destino=destino,
                                   waypoints="\n".join(wps)), encoding="utf-8")
        return ruta
    return escribir


def test_sin_archivo_dice_no_file(monkeypatch, tmp_path):
    monkeypatch.setattr(msfs_plan, "PLN_PATHS", [(str(tmp_path), "no-existe.PLN")])
    assert read_msfs_plan() == {"ok": False, "reason": "no_file"}


def test_sin_appdata_no_busca_en_ningun_lado(monkeypatch):
    monkeypatch.setattr(msfs_plan, "PLN_PATHS", [("", "algo.PLN")])
    assert read_msfs_plan()["reason"] == "no_file"


def test_un_plan_normal_da_salida_destino_y_titulo(pln):
    pln()
    p = read_msfs_plan()
    assert p["ok"] is True
    assert (p["departure"], p["destination"], p["title"]) == ("SKRG", "SKBO", "SKRG a SKBO")


def test_los_puntos_time_que_mete_msfs_se_filtran(pln):
    pln()
    ids = [w["id"] for w in read_msfs_plan()["waypoints"]]
    assert ids == ["SKRG", "RNG", "MQU", "SKBO"]


def test_un_punto_de_usuario_que_no_es_time_se_conserva(pln):
    pln(wps=WPS_SKRG_SKBO[:2] + [_wp("MIPUNTO", "User", 'N5° 0\' 0.00",W75° 0\' 0.00",+0.00')] + WPS_SKRG_SKBO[-1:])
    assert "MIPUNTO" in [w["id"] for w in read_msfs_plan()["waypoints"]]


def test_las_coordenadas_del_destino_son_las_de_su_waypoint(pln):
    pln()
    p = read_msfs_plan()
    assert p["dest_lat"] == pytest.approx(4.7016, abs=1e-3)
    assert p["dest_lon"] == pytest.approx(-74.1469, abs=1e-3)
    assert p["dep_lat"] == pytest.approx(6.1645, abs=1e-3)


@pytest.mark.parametrize("crucero,esperado", [("30000.000", 30000), ("0", None), ("", None), ("37000", 37000)])
def test_la_altitud_de_crucero_del_plan_llega_a_la_app(pln, crucero, esperado):
    pln(crucero=crucero)
    assert read_msfs_plan()["cruise_alt"] == esperado


def test_si_el_destino_no_esta_en_la_lista_usa_el_ultimo_punto(pln):
    pln(destino="SKCL")
    p = read_msfs_plan()
    assert p["dest_lat"] == pytest.approx(4.7016, abs=1e-3)       # el último (SKBO)


def test_sin_salida_o_destino_el_plan_no_vale(pln):
    pln(destino="")
    assert read_msfs_plan()["ok"] is False


def test_un_xml_sin_flightplan_es_bad_file(pln):
    ruta = pln()
    ruta.write_text("<SimBase.Document></SimBase.Document>", encoding="utf-8")
    assert read_msfs_plan()["reason"] == "bad_file"


@pytest.mark.parametrize("contenido", ["no es xml", "<a><b></a>", ""])
def test_un_archivo_roto_es_parse_error(pln, contenido):
    ruta = pln()
    ruta.write_text(contenido, encoding="utf-8")
    assert read_msfs_plan()["reason"] == "parse_error"


def test_la_antiguedad_del_plan_se_informa_en_horas(pln):
    ruta = pln()
    hace_3h = os.path.getmtime(ruta) - 3 * 3600
    os.utime(ruta, (hace_3h, hace_3h))
    assert read_msfs_plan()["age_h"] == pytest.approx(3, abs=0.05)


def test_si_el_archivo_no_cambio_se_usa_lo_ya_leido(pln):
    pln()
    assert read_msfs_plan()["title"] == "SKRG a SKBO"
    msfs_plan.PLN_CACHE["data"]["title"] = "marcado"         # si relee, esto se pierde
    assert read_msfs_plan()["title"] == "marcado"


def test_si_el_archivo_cambio_se_vuelve_a_leer(pln):
    ruta = pln()
    read_msfs_plan()
    pln(titulo="Otro vuelo")
    t = os.path.getmtime(ruta) + 10
    os.utime(ruta, (t, t))
    assert read_msfs_plan()["title"] == "Otro vuelo"
