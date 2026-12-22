"""El avión con historia (server/aviones.py): matrícula, horas y reportes de mantenimiento."""
import pytest

import app as appmod
from server import aviones, copiloto, flight_store

ATR = "Microsoft ATR 42-600 SATENA"


def _h(*fpms, avion=ATR, **mas):
    return [dict({"id": i, "avion": avion, "landing_fpm": f, "flight_min": 30, "end_time": i, "from_icao": "SKMD",
                  "to_icao": "SKUI"}, **mas) for i, f in enumerate(fpms, 1)]


@pytest.mark.parametrize("titulo,atc,sale", [
    ("PMDG 737-800 WINGO (HP-1715CMP)", "ASXGS", "HP-1715CMP"), ("B787 10 British Airways G-ZBLA", None, "G-ZBLA"),
    ("PMDG 737-800 AAL (N816NN)", None, "N816NN"), (ATR, "HK-5190", "HK-5190"), (ATR, "ASXGS", None), (ATR, None, None),
    ("Airbus A320 Neo CFM-LEAP", None, None), ("Boeing 787-8 Legacy Hybrid Avianca", "", None), (None, None, None)])
def test_matricula(titulo, atc, sale):
    assert aviones.matricula(titulo, atc) == sale


@pytest.mark.parametrize("fpms,nivel,faltan", [
    ((-200,), None, None), ((-627,), "revision", 2), ((-1533,), "inspeccion", 2), ((-627, -127), "revision", 1),
    ((-627, -127, -200), None, None), ((-627, -500, -127), "revision", 1), ((-1533, -127, -627), "inspeccion", 2),
    ((0, -14390), None, None), ((-599,), None, None), ((-600,), "revision", 2), ((-1000,), "inspeccion", 2)])
def test_el_reporte_abre_y_cierra(fpms, nivel, faltan):
    r = aviones.ficha(_h(*fpms), ATR)["reporte"]
    assert (r and r["nivel"], r and r["faltan"]) == (nivel, faltan)


def test_no_se_mezclan_libreas_ni_cuentan_duplicados_o_el_modo_hermano():
    h = _h(-900, avion="Airbus A330-300 Air Greenland") + _h(-900, duplicado=True) + _h(-900, perfil_vuelo="casual_hermano")
    f = aviones.ficha(h + _h(-200), ATR)
    assert (f["vuelos"], f["minutos"], f["reporte"]) == (1, 30, None)


def test_sin_avion_o_sin_vuelos():
    assert aviones.ficha([], None) is None
    f = aviones.ficha(None, ATR)
    assert f["vuelos"] == 0 and f["ultimo"] is None and f["reporte"] is None


def test_rutas_y_copiloto(cliente):
    flight_store.write_history(_h(-200, -627))
    appmod.state.update(aircraft=ATR, atc_id="HK-5190")
    f = cliente.get("/api/avion").get_json()["ficha"]
    assert f["matricula"] == "HK-5190" and f["reporte"]["vuelo"] == f["ultimo"]["id"]
    assert cliente.get("/api/despacho").get_json()["ficha_avion"] == f
    d = cliente.post("/api/copiloto", json={"texto": "¿cómo está el avión?"}).get_json()
    assert "HK-5190" in d["texto"] and "627 ft/min" in d["texto"] and "627 pies por minuto" in d["voz"]
    assert "todavía" in copiloto.responder("avion", {})["texto"].lower()


def test_el_vuelo_guarda_la_matricula():
    appmod.state.update(flight_start=1797000000.0, max_alt=9000, aircraft=ATR, atc_id="HK-5190")
    appmod.route[:] = [[6.0 + i * 0.02, -75.0, 9000] for i in range(20)]
    assert flight_store.archive_flight_to_history()
    assert flight_store.read_history()[-1]["matricula"] == "HK-5190"
