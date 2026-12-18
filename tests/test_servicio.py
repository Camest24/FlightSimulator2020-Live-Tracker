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


def test_fase2_rep_1_primer_vuelo_limpio_y_vacio_sin_div0():
    rep_vacio = servicio.hoja([])["reputacion"]
    assert rep_vacio["vuelos_totales"] == 0 and rep_vacio["tasa_sin_emergencias"] == 100
    v1 = vuelo(1, fpm=-120, a_tiempo=True)
    v1["cabina"] = {"humor_prom": 88, "estrellas": 5, "estado_emergencia": "NORMAL"}
    rep = servicio.hoja([v1])["reputacion"]
    assert rep["vuelos_totales"] == 1 and rep["puntualidad_pct"] == 100
    assert rep["suavidad_media_fpm"] == -120 and rep["satisfaccion_media"] == 88.0
    assert rep["indice"] >= 88 and rep["rango"] == "Top Aerolínea"


def test_fase2_rep_2_secuencia_5_vuelos_mix_msfs_auto_y_manual():
    vs = []
    for i, (fpm, ok, sat, fuente) in enumerate([
        (-150, True, 85, "msfs_auto"), (-200, True, 80, "despacho"),
        (-250, False, 70, "msfs_auto"), (-180, True, 90, "despacho"), (-220, True, 75, "msfs_auto"),
    ], start=1):
        v = vuelo(i, fpm=fpm, a_tiempo=ok)
        v["despacho"]["origen_fuente"] = fuente
        v["cabina"] = {"humor_prom": sat, "estado_emergencia": "NORMAL"}
        vs.append(v)
    rep = servicio.hoja(vs)["reputacion"]
    assert rep["vuelos_totales"] == 5 and rep["puntualidad_pct"] == 80
    assert rep["suavidad_media_fpm"] == -200 and rep["satisfaccion_media"] == 80.0
    assert rep["tasa_sin_emergencias"] == 100


def test_fase2_rep_3_toque_duro_baja_suavidad_sin_corromper():
    v_ok = vuelo(1, fpm=-140, a_tiempo=True)
    v_ok["cabina"] = {"humor_prom": 85, "estado_emergencia": "NORMAL"}
    v_duro = vuelo(2, fpm=-680, a_tiempo=True)
    v_duro["cabina"] = {"humor_prom": 65, "estado_emergencia": "PRECAUCION"}
    rep_ok = servicio.hoja([v_ok])["reputacion"]
    rep_mix = servicio.hoja([v_ok, v_duro])["reputacion"]
    assert rep_mix["toques_duros"] == 1 and rep_mix["accidentes"] == 0
    assert abs(rep_mix["suavidad_media_fpm"]) > abs(rep_ok["suavidad_media_fpm"])
    assert rep_mix["puntualidad_pct"] == 100 and rep_mix["indice"] < rep_ok["indice"]


def test_fase2_rep_4_accidente_penaliza_y_marca_bajo_revision():
    v_em = vuelo(1, fpm=-220, a_tiempo=True)
    v_em["cabina"] = {"humor_prom": 60, "estado_emergencia": "EMERGENCIA_ACTIVA"}
    v_acc = vuelo(2, fpm=-1500, a_tiempo=False)
    v_acc["cabina"] = {
        "humor_prom": 20, "estado_emergencia": "EVACUACION_IMPACTO",
        "consecuencias": {"ilesos": 60, "heridos_leves": 30, "heridos_graves": 8, "fallecidos": 2},
    }
    rep_em = servicio.hoja([v_em])["reputacion"]
    rep_acc = servicio.hoja([v_acc])["reputacion"]
    assert rep_em["incidentes_graves"] == 1 and rep_em["accidentes"] == 0 and rep_em["bajo_revision"] is False
    assert rep_acc["accidentes"] == 1 and rep_acc["bajo_revision"] is True
    assert rep_acc["rango"] == "Bajo Revisión" and rep_acc["indice"] < rep_em["indice"]


def test_fase2_rep_5_multiples_aerolineas_independientes():
    v_av = vuelo(1, aerolinea="avianca", nombre="Avianca", fpm=-130, a_tiempo=True)
    v_av["cabina"] = {"humor_prom": 92, "estado_emergencia": "NORMAL"}
    v_wn = vuelo(2, aerolinea="wingo", nombre="Wingo", fpm=-1450, a_tiempo=False)
    v_wn["cabina"] = {"humor_prom": 25, "estado_emergencia": "EVACUACION_IMPACTO"}
    h = servicio.hoja([v_av, v_wn])
    por = {a["slug"]: a["reputacion"] for a in h["aerolineas"]}
    assert por["avianca"]["rango"] == "Top Aerolínea" and por["avianca"]["accidentes"] == 0
    assert por["wingo"]["rango"] == "Bajo Revisión" and por["wingo"]["accidentes"] == 1
    assert h["reputacion"]["vuelos_totales"] == 2 and h["reputacion"]["accidentes"] == 1


def test_fase2_rep_6_compatibilidad_historial_viejo_sin_campos_nuevos():
    v_viejo = {"id": "old1", "from_icao": "SKBO", "to_icao": "SKRG", "flight_min": 45,
               "distance_nm": 116, "end_time": 1700000000,
               "despacho": {"aerolinea": "satena", "aerolinea_nombre": "Satena", "vuelo": "9R100"}}
    rep = servicio.hoja([v_viejo])["reputacion"]
    assert rep["vuelos_totales"] == 1 and rep["accidentes"] == 0 and rep["bajo_revision"] is False
    assert 0 <= rep["indice"] <= 100 and rep["rango"] in ("Novata", "Confiable", "Referente Regional", "Top Aerolínea")
