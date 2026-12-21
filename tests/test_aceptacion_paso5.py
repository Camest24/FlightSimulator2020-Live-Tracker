"""Batería de aceptación de 50 casos — Paso 5 (casos backend/API/integración 1–26, 30–31, 37–39, 42–47)."""
import os

import pytest

import app as app_mod
from server import cabina, core, despacho, pasajeros, permanencia


def _jornada_4(tipo="A320", slug="avianca", origen="SKBO", tramo_idx=1):
    flota_m = {slug: {"nombre": slug.title(), "tipos": {tipo: [f"{slug} {tipo}"]}}}
    v = despacho.generar_viaje(slug, origen, flota_m, semilla=7, tramos=4, hora_sim=7 * 3600, modo="dia_normal")
    assert len(v["tramos"]) == 4
    return {"aerolinea": slug, "posicion": v["tramos"][tramo_idx]["origen"], "viaje": v, "tramo": tramo_idx}


# ---------------------------------------------------------------------------
# A. Save state y slots JSON (1–10)
# ---------------------------------------------------------------------------

def test_a01_a02_guardar_tramo2_y_restaurar_tramo3_de_4(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=1)
    cabina._pasajeros.perfil_vuelo = "carrera"
    est_t3 = _jornada_4(tramo_idx=2)  # tramo 3 de 4 (índice 2)

    g = permanencia.guardar_slot(
        perfil="carrera", slot_id=1, etiqueta="Escala noche",
        estado_sim={"on_ground": True, "gs": 0, "ac_icao": "A320", "fuel_gal": 700.0},
        est_despacho=est_t3, base_dir=str(tmp_path),
    )
    assert g["ok"] is True
    assert os.path.isfile(os.path.join(str(tmp_path), "carrera", "slot_1.json"))

    ok = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="A320", guardar_despacho=False, base_dir=str(tmp_path))
    assert ok["ok"] is True
    j = ok["slot"]["jornada"]
    assert j["indice_tramo_jornada"] == 3
    assert j["total_tramos_jornada"] == 4
    assert j["fin_jornada"] is False


def test_a03_a04_cinco_slots_y_rotacion_autosave(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    est = _jornada_4()
    for i in range(1, 6):
        permanencia.guardar_slot(
            perfil="carrera", slot_id=i, etiqueta=f"S{i}", es_autosave=(i == 3),
            estado_sim={"ac_icao": "A320"}, est_despacho=est, base_dir=str(tmp_path), ahora_mono=100.0 + i * 30.0,
        )
    r6 = permanencia.guardar_slot(
        perfil="carrera", etiqueta="S6", estado_sim={"ac_icao": "A320"},
        est_despacho=est, base_dir=str(tmp_path),
    )
    assert r6["ok"] is True and r6["slot_rotado"] == 3 and r6["slot_id"] == 3
    assert len(permanencia.listar_slots("carrera", base_dir=str(tmp_path))["slots"]) == 5


def test_a05_a06_aislamiento_perfiles_y_cero_penalizacion_casual_hermano(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=2)
    est = _jornada_4()
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim={"ac_icao": "A320"}, est_despacho=est, base_dir=str(tmp_path))
    assert permanencia.listar_slots("casual_hermano", base_dir=str(tmp_path))["slots"] == []
    assert permanencia.cargar_slot(1, perfil="casual_hermano", base_dir=str(tmp_path))["status"] == 404

    cabina._pasajeros.perfil_vuelo = "casual_hermano"
    cabina._pasajeros.humor = 82.0
    permanencia.guardar_slot(perfil="casual_hermano", slot_id=1, estado_sim={"ac_icao": "A320"}, est_despacho=est, base_dir=str(tmp_path))
    r = permanencia.cargar_slot(1, perfil="casual_hermano", avion_icao_actual="A320", guardar_despacho=False, base_dir=str(tmp_path))
    assert r["ok"] is True and cabina._pasajeros.humor == 82.0
    cabina._pasajeros.perfil_vuelo = "carrera"


def test_a07_a08_a09_a10_esquema_json_corrupto_reloj_congelado_y_ultimo_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(tmp_path))
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=3)
    cabina._pasajeros.nivel_fatiga = 0.37
    est = _jornada_4()

    g = permanencia.guardar_slot(perfil="carrera", slot_id=2, estado_sim={"ac_icao": "A320"}, est_despacho=est, base_dir=str(tmp_path))
    sl = g["slot"]
    assert sl["schema_version"] == 1
    for bloque in ("jornada", "aeronave_y_ruta", "cabina_y_pasajeros", "turnaround_y_pesos", "reloj_congelado"):
        assert bloque in sl

    # Caso 8: JSON corrupto/truncado en slot 4 no tumba GET /api/jornada/saves
    corrupto = os.path.join(str(tmp_path), "carrera", "slot_4.json")
    with open(corrupto, "w", encoding="utf-8") as f:
        f.write("{corrupto_sin_cerrar")
    client = app_mod.app.test_client()
    resp = client.get("/api/jornada/saves?perfil=carrera")
    assert resp.status_code == 200 and len(resp.get_json()["slots"]) == 1

    # Caso 9 y 10: reloj congelado y ultimo_slot_abierto
    srv_antes = sl["reloj_congelado"]["servicio_acumulado_seg"]
    cabina._pasajeros.nivel_fatiga = 0.0
    ok = permanencia.cargar_slot(2, perfil="carrera", avion_icao_actual="A320", guardar_despacho=False, base_dir=str(tmp_path))
    assert ok["ok"] is True
    assert ok["reloj_congelado"]["servicio_acumulado_seg"] == srv_antes
    assert cabina._pasajeros.nivel_fatiga == 0.37
    assert ok["ultimo_slot_abierto"] == 2
    assert permanencia.listar_slots("carrera", base_dir=str(tmp_path))["ultimo_slot_abierto"] == 2


# ---------------------------------------------------------------------------
# B. Candado de avión y continuidad (11–18)
# ---------------------------------------------------------------------------

def test_b11_b18_candado_avion_inspeccion_antirebote_conexion_turnaround_y_menu(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=5)
    cabina._pasajeros.perfil_vuelo = "carrera"
    est = _jornada_4(tipo="A320")

    # Preparar carga_y_pesos con listas y pasajeros en conexión
    cabina._pasajeros.asientos_conexion = list(cabina._pasajeros.asientos)[:12]
    cabina.avanzar_turnaround("desembarque", est_despacho=est)
    cabina.forzar_desembarque(motivo="manual_respaldo", estado_sim={"on_ground": True, "gs": 0}, ahora_mono=10.0)
    cabina.avanzar_turnaround("carga_y_pesos", listas_verificacion={"puertas_ok": True, "combustible_ok": True}, est_despacho=est)
    cabina._ultimos_comandos_mono["DESEMBARCAR"] = 999999.0  # simular cooldown viejo

    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim={"ac_icao": "A320"}, est_despacho=est, base_dir=str(tmp_path))

    # 12. Conflicto A320 vs B788 -> 409 sin mutar
    cabina._pasajeros.humor = 41.0
    c409 = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="B788", guardar_despacho=False, base_dir=str(tmp_path))
    assert c409["status"] == 409 and c409["conflicto_avion"] is True and cabina._pasajeros.humor == 41.0

    # 13. Solo lectura no altera vuelo activo ni ultimo_slot_abierto
    permanencia._guardar_meta("carrera", {"ultimo_slot_abierto": 5}, base_dir=str(tmp_path))
    insp = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="B788", solo_lectura=True, base_dir=str(tmp_path))
    assert insp["ok"] is True and permanencia.listar_slots("carrera", base_dir=str(tmp_path))["ultimo_slot_abierto"] == 5

    # 11, 14, 15, 16. Cargar con A320 -> 200, limpia anti-rebote, conserva conexión y carga_y_pesos
    c200 = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="A320", guardar_despacho=False, base_dir=str(tmp_path))
    assert c200["ok"] is True
    assert cabina._ultimos_comandos_mono == {}
    assert c200["slot"]["cabina_y_pasajeros"]["pasajeros_conexion"] == 12
    assert c200["slot"]["cabina_y_pasajeros"]["pasajeros_desembarcan"] > 0
    assert c200["slot"]["turnaround_y_pesos"]["etapa_turnaround"] == "carga_y_pesos"
    assert c200["slot"]["turnaround_y_pesos"]["listas_verificacion"]["puertas_ok"] is True

    # 17. Slot en vuelo_rapido con origen_plan=menu_aerolinea
    est_menu, _ = despacho.sincronizar_msfs_auto({}, {"from_icao": "SKBO", "to_icao": "SKRG"}, {"on_ground": True, "ac_icao": "A320", "atc_airline": "Avianca"})
    permanencia.guardar_slot(perfil="carrera", slot_id=2, estado_sim={"ac_icao": "A320"}, est_despacho=est_menu, base_dir=str(tmp_path))
    r_m = permanencia.cargar_slot(2, perfil="carrera", avion_icao_actual="A320", guardar_despacho=False, base_dir=str(tmp_path))
    assert r_m["slot"]["jornada"]["modo_jornada"] == "vuelo_rapido"
    assert r_m["slot"]["aeronave_y_ruta"]["origen_plan"] == "menu_aerolinea"
    assert r_m["slot"]["aeronave_y_ruta"]["motivo_asignacion"] == "asignacion_aerolinea_menu"

    # 18. slot_id inválido (0, 6, "abc") -> error limpio sin mutación
    for bad_id in (0, 6, "abc"):
        rb = permanencia.cargar_slot(bad_id, perfil="carrera", base_dir=str(tmp_path))
        assert rb["ok"] is False and rb["status"] == 400


# ---------------------------------------------------------------------------
# C. Modo permanencia y telemetría (19–26)
# ---------------------------------------------------------------------------

def test_c19_c26_permanencia_pausa_tolerancia_edicion_y_transiciones(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    est = _jornada_4(tipo="A320", tramo_idx=1)

    # 19. pausa_sim en vuelo NO es menu_sim ni dispara autosave
    permanencia.actualizar_permanencia({"connected": True, "lat": 4.7, "lon": -74.1, "paused": False}, ahora_mono=10.0, est_despacho=est, base_dir=str(tmp_path))
    pausa = permanencia.actualizar_permanencia({"connected": True, "lat": 4.7, "lon": -74.1, "paused": True}, ahora_mono=15.0, est_despacho=est, base_dir=str(tmp_path))
    assert pausa["estado"] == "pausa_sim" and pausa["autosave"] is None

    # 21. Micro-corte < ventana de tolerancia -> desconectado_tolerancia sin pasar a menu_sim
    permanencia.actualizar_permanencia({"connected": True, "lat": 4.7, "lon": -74.1, "paused": False}, ahora_mono=20.0, est_despacho=est, base_dir=str(tmp_path))
    mc = permanencia.actualizar_permanencia({"connected": False}, ahora_mono=25.0, tolerancia_seg=20.0, est_despacho=est, base_dir=str(tmp_path))
    assert mc["estado"] == "desconectado_tolerancia" and mc["autosave"] is None

    # 20. Superada ventana -> menu_sim + autosave conservando tramo
    menu = permanencia.actualizar_permanencia({"connected": False}, ahora_mono=50.0, tolerancia_seg=20.0, est_despacho=est, base_dir=str(tmp_path))
    assert menu["estado"] == "menu_sim" and menu["autosave"]["ok"] is True

    # 22 y 23. Editar en menu_sim marca editado_en_menu=True y NO inventa lat/alt/gs
    prep = permanencia.crear_preparativo_menu("SKBO", "SKRG", "AVA", "A320", combustible_objetivo_kg=4000, perfil="carrera")
    assert prep["editado_en_menu"] is True and prep["combustible_estimado"] is True
    assert "lat" not in prep and "alt" not in prep and "gs" not in prep

    # 24. menu_sim -> ruta distinta conserva dia_normal; solo la reemplaza si el usuario lo pide
    otra = ({"from_icao": "SKCL", "to_icao": "SKCG"}, {"on_ground": True, "ac_icao": "A320", "atc_airline": "LATAM"})
    est_igual, acc_i = despacho.sincronizar_msfs_auto(est, *otra)
    assert acc_i == "sin_cambio" and est_igual["viaje"] == est["viaje"]
    est_dist, acc_d = despacho.sincronizar_msfs_auto(est, *otra, forzar=True)
    assert acc_d == "reemplazado" and est_dist["viaje"]["modo_jornada"] == "vuelo_rapido"

    # 25. menu_sim -> reconexión mismo tramo de dia_normal NO degrada
    t1 = est["viaje"]["tramos"][1]
    est_mis, acc_m = despacho.sincronizar_msfs_auto(est, {"from_icao": t1["origen"], "to_icao": t1["destino"]}, {"on_ground": True, "ac_icao": "A320"})
    assert acc_m == "sin_cambio" and est_mis["viaje"]["modo_jornada"] == "dia_normal" and est_mis["tramo"] == 1

    # 26. En vuelo (on_ground=False), reconexión no resetea aerolínea ni tramo
    est_air, acc_a = despacho.sincronizar_msfs_auto(est, {"from_icao": t1["origen"], "to_icao": t1["destino"]}, {"on_ground": False, "ac_icao": "A320", "atc_airline": "LATAM"})
    assert acc_a == "sin_cambio" and est_air["viaje"]["aerolinea"] == "avianca" and est_air["tramo"] == 1


# ---------------------------------------------------------------------------
# D/E. API, voz, turnaround y regresión (30–31, 37–39, 42–47)
# ---------------------------------------------------------------------------

def test_e30_e47_api_antirebote_voz_y_turnaround(tmp_path, monkeypatch):
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(tmp_path))
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=8)
    cabina._pasajeros.perfil_vuelo = "carrera"
    est = _jornada_4(tipo="A320", tramo_idx=0)
    despacho.guardar(est)
    client = app_mod.app.test_client()

    # 30, 31. Preparativo SKBO -> SKRG sin telemetría -> checklist + combustible_estimado=True
    rp = client.post("/api/jornada/preparativo", json={"origen_icao": "SKBO", "destino_icao": "SKRG", "combustible_objetivo_kg": 4100})
    assert rp.status_code == 200
    assert rp.get_json()["preparativo"]["combustible_estimado"] is True
    assert len(rp.get_json()["preparativo"]["checklist"]) == 4

    # 37, 38. GET saves capacidad 5 + autosave anti-rebote en POST /api/jornada/guardar
    r_as1 = client.post("/api/jornada/guardar", json={"perfil": "carrera", "es_autosave": True})
    assert r_as1.status_code == 200 and not r_as1.get_json().get("omitido_anti_rebote")
    r_as2 = client.post("/api/jornada/guardar", json={"perfil": "carrera", "es_autosave": True})
    assert r_as2.status_code == 200 and r_as2.get_json().get("omitido_anti_rebote") is True
    r_sv = client.get("/api/jornada/saves?perfil=carrera")
    assert r_sv.status_code == 200 and r_sv.get_json()["capacidad_maxima"] == 5

    # 39. POST /api/jornada/permanencia rechaza payloads inválidos con 400
    assert client.post("/api/jornada/permanencia", json={"estado_sim": "invalido"}).status_code == 400
    assert client.post("/api/jornada/permanencia", json={"perfil": "otro"}).status_code == 400

    # 42, 43, 44. Voz: desembarcar bloqueado en vuelo (5k/10k m), aceptado en tierra, CANCELAR_ULTIMO + anti-rebote
    cabina.cabina["fase"] = "crucero"
    with core.lock:
        core.state.update(on_ground=False, gs=300, alt=32800, agl=32800)
    r42 = client.post("/api/cabina/comando_voz", json={"texto": "ya pueden desembarcar"})
    assert r42.status_code == 200 and r42.get_json()["comando"]["aceptado"] is False
    assert cabina.cabina["fase"] == "crucero"

    cabina.cabina["fase"] = "llegada"
    with core.lock:
        core.state.update(on_ground=True, gs=0, alt=0, agl=0)
    r43 = client.post("/api/cabina/comando_voz", json={"texto": "ya pueden desembarcar"})
    assert r43.status_code == 200 and r43.get_json()["comando"]["aceptado"] is True
    r44_can = client.post("/api/cabina/comando_voz", json={"texto": "cancela desembarque"})
    assert r44_can.status_code == 200 and r44_can.get_json()["comando"]["intencion"] == "CANCELAR_ULTIMO"

    # 45. forzar_desembarque respeta casual_hermano y pasajeros_conexion
    cabina._pasajeros.perfil_vuelo = "casual_hermano"
    cabina._pasajeros.asientos_conexion = list(cabina._pasajeros.asientos)[:5]
    r45 = client.post("/api/cabina/desembarcar", json={})
    assert r45.status_code == 200 and r45.get_json()["desembarque"]["en_conexion"] == 5

    # 46, 47. Turnaround: rechazo salto directo y bloqueo fin_jornada en carrera
    cabina._pasajeros.perfil_vuelo = "carrera"
    with pytest.raises(ValueError):
        cabina.avanzar_turnaround("listo_despacho", est_despacho=est)
    est_fin = dict(est, tramo=3)
    with pytest.raises(PermissionError):
        cabina.despachar_turnaround(est_despacho=est_fin, guardar=False)
