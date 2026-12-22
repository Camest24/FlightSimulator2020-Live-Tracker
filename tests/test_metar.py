"""Traductor del METAR (server/metar.py). Sin internet: el pedido se reemplaza."""
from server import metar


def _d(raw):
    return {p["t"]: p["d"] for p in metar.decodificar(raw)}


def test_metar_de_rionegro_pedazo_por_pedazo():
    d = _d("METAR SKRG 220400Z 31003KT 260V070 9999 SCT020 16/15 Q1026")
    assert d["SKRG"] == "Aeropuerto que informa"
    assert "22" in d["220400Z"] and "04:00 UTC" in d["220400Z"]
    assert d["31003KT"] == "Viento del noroeste (310°) a 3 nudos"
    assert "260° y 070°" in d["260V070"]
    assert d["9999"] == "Visibilidad de 10 km o más"
    assert d["SCT020"].startswith("Nubes dispersas") and "2.000 ft" in d["SCT020"]
    assert "16 °C" in d["16/15"] and "rocío 15" in d["16/15"] and "niebla" in d["16/15"]
    assert "1026 hPa" in d["Q1026"]


def test_tiempo_rafagas_tormenta_y_estados_unidos():
    d = _d("KMIA 221553Z 09015G25KT 1 1/2SM -TSRA BKN015CB OVC040 M02/M05 A2992 RMK AO2")
    assert "ráfagas de 25" in d["09015G25KT"] and "del este" in d["09015G25KT"]
    assert d["1 1/2SM"] == "Visibilidad de 1.5 millas"
    assert d["-TSRA"].startswith("Lluvia con tormenta") and "débil" in d["-TSRA"]
    assert "cumulonimbos" in d["BKN015CB"]
    assert "-2 °C" in d["M02/M05"]
    assert "29.92 inHg" in d["A2992"]
    assert d["AO2"] is None          # lo que sigue a RMK no se traduce


def test_calma_cavok_y_niebla():
    d = _d("SKBO 220500Z 00000KT CAVOK 08/07 Q1030 NOSIG")
    assert d["00000KT"] == "Viento en calma" and d["CAVOK"].startswith("CAVOK")
    assert "2 horas" in d["NOSIG"]
    assert _d("SKBO 220500Z 0300 FG VV002")["FG"] == "Niebla"


def test_por_icao_y_cercano_sin_internet(monkeypatch):
    monkeypatch.setattr(metar, "_pedir", lambda params: [
        {"icaoId": "SKMD", "rawOb": "METAR SKMD 220400Z 00000KT 9999 FEW030 20/15 Q1025", "name": "Medellín", "lat": 6.22, "lon": -75.59, "obsTime": 0},
        {"icaoId": "SKRG", "rawOb": "METAR SKRG 220400Z 31003KT 9999 SCT020 16/15 Q1026", "name": "Rionegro", "lat": 6.17, "lon": -75.43, "obsTime": 0}])
    r = metar.cercano(6.16, -75.42)
    assert r["ok"] and r["icao"] == "SKRG" and r["dist_nm"] == 1 and r["partes"]
    assert metar.por_icao("SKRG")["ok"]
    assert not metar.por_icao("no vale!")["ok"]
    assert not metar.cercano(0, 0)["ok"]           # pantalla de carga: no es una posición


def test_sin_conexion(monkeypatch):
    def falla(params):
        raise OSError("sin red")
    monkeypatch.setattr(metar, "_pedir", falla)
    assert metar.por_icao("SKRG") == {"ok": False, "motivo": "Sin conexión con el servicio del METAR."}
