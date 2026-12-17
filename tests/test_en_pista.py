"""Vuelos empezados en la pista (casi todos los del usuario: a los 10 s ya despegan)."""
from server import cabina, navdata
from server.fases import DetectorFases

# Pista de mentira: 3000 m × 45 m, rumbo 90°, centrada en (6, -75)
AP = {"icao": "SKXX", "lat": 6.0, "lon": -75.0, "type": "large_airport", "city": "X",
      "runways": [{"center": [6.0, -75.0], "hdg": 90.0, "len_m": 3000, "wid_m": 45, "name": "09/27"}]}


def test_en_pista_geometria(monkeypatch):
    monkeypatch.setitem(navdata.NAV, "airports", [AP])
    assert cabina.en_pista(6.0, -75.0)
    assert cabina.en_pista(6.0, -75.0 + 1400 / 110700)          # cerca de la cabecera
    assert not cabina.en_pista(6.0 + 100 / 111320, -75.0)        # 100 m al costado: calle de rodaje
    assert not cabina.en_pista(6.0, -75.0 + 1700 / 110700)       # pasada la cabecera


def test_detector_empieza_en_la_pista():
    d = DetectorFases()
    d.en_pista = lambda lat, lon: True
    ev = d.paso({"lat": 6.0, "lon": -75.0, "on_ground": True, "gs": 0, "alt": 7000}, 0.0)
    assert d.fase == "rodaje_salida" and ev[0].get("en_pista") and ev[0].get("silencioso")
    d2 = DetectorFases()
    d2.en_pista = lambda lat, lon: False
    d2.paso({"lat": 6.0, "lon": -75.0, "on_ground": True, "gs": 0, "alt": 7000}, 0.0)
    assert d2.fase == "puerta"


def test_anuncios_al_empezar_en_la_pista():
    vuelo = {"embarque": False, "cinturones": False, "fase_desde": None, "senal": None, "senal_vista": False}
    claves = cabina.claves_de_eventos([{"evento": "fase", "fase": "rodaje_salida", "t": 0,
                                        "silencioso": True, "en_pista": True}], 0, vuelo)
    assert claves == ["despegue"] and vuelo["embarque"] and vuelo["en_pista"]
    # La carrera de despegue ya no lo repite
    assert cabina.claves_de_eventos([{"evento": "fase", "fase": "despegue", "t": 5}], 5, vuelo) == []
    assert "bienvenida_aire" in cabina.TEXTOS["es"] and "bienvenida_aire" in cabina.TEXTOS["en"]
    assert cabina.armar("bienvenida_aire", {"idioma": "es", "estilo": "*", "saludo": "Buenas tardes"})
