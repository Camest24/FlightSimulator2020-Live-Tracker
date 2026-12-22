"""Paso 4: Batería de pruebas de Turnaround integral, carga/pesos, combustible, conexión y despacho guiado."""
import pytest

import app as app_mod
from server import cabina, core, despacho, pasajeros


def _viaje_dos_tramos():
    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    # Un día típico de varios tramos (tipos de día, 2026-12-21): la primera semilla que lo da
    for semilla in range(11, 80):
        v = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=semilla, hora_sim=8 * 3600,
                                   modo="dia_normal", tipo_dia="tipico")
        if len(v["tramos"]) >= 2:
            break
    assert len(v["tramos"]) >= 2
    return {"aerolinea": "avianca", "posicion": v["tramos"][0]["destino"], "viaje": v, "tramo": 0}


def test_transicion_ordenada_cinco_etapas_y_rechazo_saltos_invalidos():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=15)
    est = _viaje_dos_tramos()

    snap0 = cabina.obtener_turnaround(estado_sim={"on_ground": True, "gs": 0, "fuel_gal": 800}, est_despacho=est)
    assert snap0["etapa"] == "llegada_cerrada"
    assert snap0["fin_jornada"] is False

    # Salto directo llegada_cerrada -> listo_despacho RECHAZADO sin mutar estado
    with pytest.raises(ValueError, match="Transición inválida"):
        cabina.avanzar_turnaround("listo_despacho", est_despacho=est)
    assert cabina.obtener_turnaround(est_despacho=est)["etapa"] == "llegada_cerrada"

    # 1. llegada_cerrada -> desembarque
    s1 = cabina.avanzar_turnaround("desembarque", est_despacho=est)
    assert s1["etapa"] == "desembarque" and s1["tramo_cerrado"] is True

    # Sin liberar pasajeros, NO puede pasar a carga_y_pesos
    with pytest.raises(ValueError, match="desembarque"):
        cabina.avanzar_turnaround("carga_y_pesos", est_despacho=est)
    assert cabina.obtener_turnaround(est_despacho=est)["etapa"] == "desembarque"

    # Libera desembarque vía forzar_desembarque -> pasa a carga_y_pesos
    cabina.forzar_desembarque(motivo="manual_respaldo", estado_sim={"on_ground": True, "gs": 0}, ahora_mono=100.0)
    s2 = cabina.avanzar_turnaround("carga_y_pesos", est_despacho=est)
    assert s2["etapa"] == "carga_y_pesos"

    # Sin combustible_ok / listas completas, NO puede pasar a embarque
    with pytest.raises(ValueError, match="combustible_ok"):
        cabina.avanzar_turnaround("embarque", listas_verificacion={"puertas_ok": True}, est_despacho=est)
    assert cabina.obtener_turnaround(est_despacho=est)["etapa"] == "carga_y_pesos"

    # Combustible fuera de límites físicos seguros -> rechazado sin mutar
    with pytest.raises(ValueError, match="límites seguros"):
        cabina.avanzar_turnaround("embarque", combustible_objetivo_kg=999999, est_despacho=est)
    assert cabina.obtener_turnaround(est_despacho=est)["etapa"] == "carga_y_pesos"

    # 3. carga_y_pesos -> embarque con listas completas y combustible válido
    listas_ok = {"puertas_ok": True, "combustible_ok": True, "manifiesto_ok": True, "meteorologia_ok": True}
    s3 = cabina.avanzar_turnaround("embarque", combustible_objetivo_kg=4500, listas_verificacion=listas_ok, est_despacho=est)
    assert s3["etapa"] == "embarque"
    assert s3["combustible"]["combustible_objetivo_kg"] == 4500

    # 4. embarque -> listo_despacho renueva manifiesto y ánimo base (quita resentimiento previo)
    cabina._pasajeros.humor = 22.0
    s4 = cabina.avanzar_turnaround("listo_despacho", est_despacho=est)
    assert s4["etapa"] == "listo_despacho" and s4["embarque_ok"] is True
    assert cabina._pasajeros.humor == pasajeros.HUMOR_BASE

    # 5. Despachar siguiente tramo rota indice_tramo_jornada y limpia escala
    res_d = cabina.despachar_turnaround(estado_sim={"on_ground": True, "gs": 0}, est_despacho=est, guardar=False)
    assert res_d["ok"] is True
    assert res_d["despacho"]["tramo"] == 1
    assert res_d["turnaround"]["despachado"] is True


def test_contabilidad_pasajeros_combustible_estimado_y_delta():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=9)
    est = _viaje_dos_tramos()

    # Con fuel_gal presente -> delta exacto calculado
    s_con = cabina.obtener_turnaround(estado_sim={"fuel_gal": 1000.0}, est_despacho=est)
    comb_con = s_con["combustible"]
    assert comb_con["combustible_actual_kg"] == 3040
    assert comb_con["delta_combustible_kg"] == comb_con["combustible_objetivo_kg"] - 3040
    assert comb_con["peso_estimado_kg"] > 40000

    # Sin telemetría de fuel_gal -> actual=None, delta=None, estimado=True
    s_sin = cabina.obtener_turnaround(estado_sim={}, est_despacho=est)
    comb_sin = s_sin["combustible"]
    assert comb_sin["combustible_actual_kg"] is None
    assert comb_sin["delta_combustible_kg"] is None
    assert comb_sin["estimado"] is True

    # Contabilidad exacta: bajan + conexion == total anterior; conexion + suben == manifiesto siguiente
    pax = s_con["pasajeros"]
    assert pax["pasajeros_desembarcan"] + pax["pasajeros_conexion"] == len(cabina._pasajeros.asientos)
    assert pax["pasajeros_conexion"] + pax["pasajeros_embarcan_nuevos"] == pax["total_manifiesto_siguiente"]

    # En vuelo_rapido, pasajeros_conexion == 0
    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    v_rap = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=5, modo="vuelo_rapido")
    s_rap = cabina.obtener_turnaround(estado_sim={}, est_despacho={"viaje": v_rap, "tramo": 0})
    assert s_rap["pasajeros"]["pasajeros_conexion"] == 0
    assert s_rap["fin_jornada"] is True


def test_cierre_jornada_bloquea_carrera_pero_permite_casual_hermano():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=12)
    est = _viaje_dos_tramos()
    # Situarse en el último tramo -> fin_jornada == True
    est["tramo"] = len(est["viaje"]["tramos"]) - 1

    cabina._pasajeros.perfil_vuelo = "carrera"
    snap = cabina.obtener_turnaround(est_despacho=est)
    assert snap["fin_jornada"] is True
    with pytest.raises(PermissionError, match="Fin de jornada"):
        cabina.despachar_turnaround(est_despacho=est, guardar=False)

    # En casual_hermano: permite salto con advertencia y despacho sin bloqueo duro ni castigo
    cabina._pasajeros.perfil_vuelo = "casual_hermano"
    humor_antes = cabina._pasajeros.humor
    s_salto = cabina.avanzar_turnaround("listo_despacho", est_despacho=est)
    assert s_salto["etapa"] == "listo_despacho"
    assert s_salto["advertencia"] is not None
    res_h = cabina.despachar_turnaround(est_despacho=est, guardar=False)
    assert res_h["ok"] is True
    assert cabina._pasajeros.humor >= humor_antes or cabina._pasajeros.humor == pasajeros.HUMOR_BASE
    cabina._pasajeros.perfil_vuelo = "carrera"


def test_endpoints_flask_turnaround_validacion_y_no_mutacion():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=31)
    cabina._pasajeros.perfil_vuelo = "carrera"
    est = _viaje_dos_tramos()
    despacho.guardar(est)
    client = app_mod.app.test_client()
    with core.lock:
        core.state.update(on_ground=True, gs=0, fuel_gal=750.0)

    r_get = client.get("/api/cabina/turnaround")
    assert r_get.status_code == 200
    assert r_get.get_json()["turnaround"]["etapa"] == "llegada_cerrada"

    # Salto inválido -> 400 sin mutar
    r_bad = client.post("/api/cabina/turnaround/avanzar", json={"etapa": "embarque"})
    assert r_bad.status_code == 400
    assert r_bad.get_json()["ok"] is False
    assert cabina.obtener_turnaround()["etapa"] == "llegada_cerrada"

    # Despachar antes de listo_despacho -> 400
    r_desp_bad = client.post("/api/cabina/turnaround/despachar", json={})
    assert r_desp_bad.status_code == 400

    # Flujo completo con modo_rapido_debug -> 200
    r_ok = client.post("/api/cabina/turnaround/avanzar", json={"etapa": "listo_despacho", "modo_rapido_debug": True})
    assert r_ok.status_code == 200
    assert r_ok.get_json()["turnaround"]["etapa"] == "listo_despacho"

    r_desp_ok = client.post("/api/cabina/turnaround/despachar", json={})
    assert r_desp_ok.status_code == 200
    assert r_desp_ok.get_json()["ok"] is True
