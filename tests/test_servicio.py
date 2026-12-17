"""Hoja de servicio (Etapa D): lo volado para las aerolíneas del despacho."""
import json

from server import flight_store, servicio


def vuelo(i, aerolinea="satena", nombre="Satena", a_tiempo=True, retraso=3, fpm=-180, minutos=60,
          desviado=False, tipo="AT76", origen="SKBO", destino="SKUI", **extra):
    v = {"id": i, "end_time": 1_800_000_000 + i * 86400, "flight_min": minutos, "distance_nm": 200,
         "landing_fpm": fpm, "from_icao": origen, "to_icao": destino, "avion": "ATR 72-600 Satena",
         "despacho": {"aerolinea": aerolinea, "aerolinea_nombre": nombre, "vuelo": "9R %d" % (1000 + i),
                      "tramo": "1/2", "a_tiempo": a_tiempo, "retraso_min": retraso,
                      "desviado": desviado, "tipo": tipo}}
    v.update(extra)
    return v


def test_sin_vuelos_de_aerolinea():
    h = servicio.hoja([{"id": 1, "flight_min": 30}])   # vuelo libre: no cuenta
    assert h["totales"]["vuelos"] == 0 and h["rango"]["nombre"] == "Primer oficial en entrenamiento"
    assert h["ultimos"] == [] and h["desde"] is None


def test_totales_puntualidad_y_aterrizajes():
    hist = [vuelo(1), vuelo(2, a_tiempo=False, retraso=40, fpm=-450), vuelo(3, fpm=-90),
            vuelo(4, aerolinea="avianca", nombre="Avianca", tipo="A20N", minutos=90, destino="SKCL"),
            {"id": 99, "flight_min": 500}]                       # libre
    h = servicio.hoja(hist)
    t = h["totales"]
    assert t["vuelos"] == 4 and t["horas"] == 4.5
    assert t["puntualidad_pct"] == 75 and t["a_tiempo"] == 3
    assert t["fpm_prom"] == -225 and t["fpm_mejor"] == -90
    assert t["suaves"] == 3 and t["duros"] == 1
    assert t["aeropuertos"] == 3
    assert h["racha_a_tiempo"] == 2
    assert [a["nombre"] for a in h["aerolineas"]] == ["Satena", "Avianca"]
    assert h["aerolineas"][0]["puntualidad_pct"] == 67
    assert [a["tipo"] for a in h["aviones"]] == ["AT76", "A20N"]
    assert h["ultimos"][0]["vuelo"] == "9R 1004"          # el más nuevo primero


def test_desvio_corta_la_racha_y_duplicados_no_cuentan():
    hist = [vuelo(1), vuelo(2, desviado=True, a_tiempo=None, retraso=None), vuelo(3),
            vuelo(4, duplicado=True)]
    h = servicio.hoja(hist)
    assert h["totales"]["vuelos"] == 3 and h["totales"]["desviados"] == 1
    assert h["racha_a_tiempo"] == 1


def test_vuelos_viejos_sin_tipo_en_el_despacho_lo_sacan_del_titulo():
    v = vuelo(1)
    del v["despacho"]["tipo"]
    v["avion"] = "Asobo Airbus A320 Neo Avianca"
    assert servicio.hoja([v])["aviones"][0]["tipo"] == "A20N"


def test_rangos_por_horas():
    assert servicio.rango(0)["nombre"] == "Primer oficial en entrenamiento"
    assert servicio.rango(4.9)["faltan_h"] == 0.1
    assert servicio.rango(80) == {"nombre": "Capitán", "siguiente": "Capitán sénior", "faltan_h": 70}
    assert servicio.rango(1000)["siguiente"] is None


def test_api_servicio(cliente):
    with open(flight_store.HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump([vuelo(1), vuelo(2)], f)
    h = cliente.get("/api/servicio").get_json()
    assert h["totales"]["vuelos"] == 2 and h["totales"]["horas"] == 2.0
