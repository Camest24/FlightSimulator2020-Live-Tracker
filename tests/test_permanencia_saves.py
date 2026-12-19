"""Paso 5: Pruebas de Modo Permanencia, Save States (5 slots JSON), preparativo en menú y QOF."""
import app as app_mod
from server import cabina, core, despacho, permanencia


def _jornada_cuatro_tramos():
    flota_reg = {"satena": {"nombre": "Satena", "tipos": {"AT46": ["ATR 42-600 Satena"]}}}
    v = despacho.generar_viaje("satena", "SKMD", flota_reg, semilla=3, tramos=4, hora_sim=7 * 3600, modo="dia_normal")
    assert len(v["tramos"]) == 4
    return {"aerolinea": "satena", "posicion": v["tramos"][1]["destino"], "viaje": v, "tramo": 1}


def test_guardar_tramo_2_de_4_dormir_y_restaurar_sin_penalizacion(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=10)
    cabina._pasajeros.perfil_vuelo = "carrera"
    cabina._pasajeros.nivel_fatiga = 0.42
    cabina._pasajeros.humor = 77.0
    est = _jornada_cuatro_tramos()

    # Guardar en tramo 2 de 4 (índice 1 -> en turnaround hacia tramo 3)
    cabina.avanzar_turnaround("desembarque", est_despacho=est)
    g = permanencia.guardar_slot(
        perfil="carrera", slot_id=1, etiqueta="Noche en Medellín",
        estado_sim={"on_ground": True, "gs": 0, "fuel_gal": 400.0, "ac_icao": "AT46"},
        est_despacho=est, base_dir=str(tmp_path),
    )
    assert g["ok"] is True and g["slot_id"] == 1
    assert g["slot"]["reloj_congelado"]["nota_reloj"] == "congelado_sin_penalizacion"
    assert g["slot"]["turnaround_y_pesos"]["delta_combustible_kg"] is not None

    # Simular dormir / reinicio completo de sesión
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    cabina._pasajeros.reiniciar(semilla=99)
    cabina._pasajeros.nivel_fatiga = 0.0
    cabina._pasajeros.humor = 50.0

    # Conflicto de avión: intentar cargar con B788 -> bloqueado (409) sin mutar estado
    bad = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="B788", guardar_despacho=False, base_dir=str(tmp_path))
    assert bad["ok"] is False and bad["status"] == 409 and bad["conflicto_avion"] is True
    assert cabina._pasajeros.nivel_fatiga == 0.0

    # Inspección solo lectura funciona sin mutar
    insp = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="B788", solo_lectura=True, base_dir=str(tmp_path))
    assert insp["ok"] is True and insp["solo_lectura"] is True

    # Cargar con el mismo avión (AT46) -> restaura fatiga, humor, reloj congelado y ultimo_slot_abierto
    ok = permanencia.cargar_slot(1, perfil="carrera", avion_icao_actual="AT46", guardar_despacho=False, base_dir=str(tmp_path))
    assert ok["ok"] is True and ok["ultimo_slot_abierto"] == 1
    assert cabina._pasajeros.nivel_fatiga == 0.42
    assert cabina._pasajeros.humor == 77.0
    assert ok["reloj_congelado"]["nota_reloj"] == "congelado_sin_penalizacion"

    lista = permanencia.listar_slots(perfil="carrera", base_dir=str(tmp_path))
    assert lista["ultimo_slot_abierto"] == 1
    assert lista["slots"][0]["tramo_pendiente"] == 3
    assert lista["slots"][0]["delta_combustible_kg"] is not None


def test_aislamiento_perfiles_y_rotacion_cinco_slots(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    est = _jornada_cuatro_tramos()

    # Guardar 5 slots en carrera (slot 2 es autosave)
    for i in range(1, 6):
        permanencia.guardar_slot(
            perfil="carrera", slot_id=i, etiqueta=f"Slot {i}",
            es_autosave=(i == 2), estado_sim={"ac_icao": "AT46"}, est_despacho=est, base_dir=str(tmp_path),
        )
    # 6.º guardado sin slot_id rota el autosave más antiguo (slot 2)
    r6 = permanencia.guardar_slot(
        perfil="carrera", etiqueta="Nuevo 6", estado_sim={"ac_icao": "AT46"}, est_despacho=est, base_dir=str(tmp_path),
    )
    assert r6["slot_rotado"] == 2 and r6["slot_id"] == 2
    assert len(permanencia.listar_slots("carrera", base_dir=str(tmp_path))["slots"]) == 5

    # Perfil casual_hermano completamente aislado (0 slots)
    assert permanencia.listar_slots("casual_hermano", base_dir=str(tmp_path))["slots"] == []
    not_found = permanencia.cargar_slot(1, perfil="casual_hermano", base_dir=str(tmp_path))
    assert not_found["ok"] is False and not_found["status"] == 404


def test_permanencia_pausa_vs_tolerancia_vs_menu_autosave(tmp_path):
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    est = _jornada_cuatro_tramos()

    # 1. En vuelo
    e1 = permanencia.actualizar_permanencia(
        {"connected": True, "lat": 6.22, "lon": -75.59, "paused": False},
        ahora_mono=100.0, est_despacho=est, perfil="carrera", base_dir=str(tmp_path),
    )
    assert e1["estado"] == "en_vuelo" and e1["autosave"] is None

    # 2. Pausa en simulador -> NO cuenta como menú ni dispara autosave
    e2 = permanencia.actualizar_permanencia(
        {"connected": True, "lat": 6.22, "lon": -75.59, "paused": True},
        ahora_mono=110.0, est_despacho=est, perfil="carrera", base_dir=str(tmp_path),
    )
    assert e2["estado"] == "pausa_sim" and e2["badge"] == "Pausa en simulador"
    assert e2["autosave"] is None
    assert permanencia.listar_slots("carrera", base_dir=str(tmp_path))["slots"] == []

    # 3. Volver a vuelo y luego micro-desconexión < 20 s -> desconectado_tolerancia (no menú aún)
    permanencia.actualizar_permanencia(
        {"connected": True, "lat": 6.22, "lon": -75.59, "paused": False},
        ahora_mono=120.0, est_despacho=est, perfil="carrera", base_dir=str(tmp_path),
    )
    e3 = permanencia.actualizar_permanencia(
        {"connected": False, "lat": 0.0, "lon": 0.0},
        ahora_mono=125.0, tolerancia_seg=20.0, est_despacho=est, perfil="carrera", base_dir=str(tmp_path),
    )
    assert e3["estado"] == "desconectado_tolerancia" and e3["autosave"] is None

    # 4. Superada la ventana de tolerancia (>= 20 s) -> menu_sim + auto-save automático
    e4 = permanencia.actualizar_permanencia(
        {"connected": False, "lat": 0.0, "lon": 0.0},
        ahora_mono=150.0, tolerancia_seg=20.0, est_despacho=est, perfil="carrera", base_dir=str(tmp_path),
    )
    assert e4["estado"] == "menu_sim" and e4["badge"] == "En menú / Permanencia"
    assert e4["autosave"] is not None and e4["autosave"]["ok"] is True


def test_preparativo_menu_y_endpoints_flask(tmp_path, monkeypatch):
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(tmp_path))
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    est = _jornada_cuatro_tramos()
    despacho.guardar(est)
    client = app_mod.app.test_client()

    # Preparativo en menú sin telemetría -> estimado=True y 4 ítems de checklist
    r_prep = client.post("/api/jornada/preparativo", json={
        "perfil": "carrera", "origen_icao": "SKBO", "destino_icao": "SKRG",
        "aerolinea_icao": "AVA", "avion_icao": "A320", "modo_jornada": "dia_normal",
    })
    assert r_prep.status_code == 200
    prep = r_prep.get_json()["preparativo"]
    assert prep["estimado"] is True
    assert len(prep["checklist"]) == 4
    assert prep["compatible_pista"] is True

    # Guardar, listar y cargar vía endpoints Flask
    with core.lock:
        core.state.update(connected=True, ac_icao="AT46", fuel_gal=350.0)
    r_g = client.post("/api/jornada/guardar", json={"perfil": "carrera", "slot_id": 1, "etiqueta": "Turno Test"})
    assert r_g.status_code == 200

    r_l = client.get("/api/jornada/saves?perfil=carrera")
    assert r_l.status_code == 200 and len(r_l.get_json()["slots"]) == 1

    # Conflicto de avión vía endpoint -> 409
    r_conf = client.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1, "avion_icao_actual": "B788"})
    assert r_conf.status_code == 409 and r_conf.get_json()["conflicto_avion"] is True

    # Carga correcta con AT46 -> 200
    r_ok = client.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1, "avion_icao_actual": "AT46"})
    assert r_ok.status_code == 200 and r_ok.get_json()["ultimo_slot_abierto"] == 1

    # Permanencia POST
    r_perm = client.post("/api/jornada/permanencia", json={"editado_en_menu": True, "campos_editados": ["combustible"]})
    assert r_perm.status_code == 200 and r_perm.get_json()["permanencia"]["editado_en_menu"] is True


def test_paso5c_eliminar_slot_aislamiento_meta_y_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(tmp_path))
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    est = _jornada_cuatro_tramos()
    despacho.guardar(est)
    client = app_mod.app.test_client()

    # Crear slots 1 y 2 en carrera, y slot 1 en casual_hermano
    permanencia.guardar_slot(perfil="carrera", slot_id=1, etiqueta="C1", estado_sim={"ac_icao": "AT46"}, est_despacho=est, base_dir=str(tmp_path))
    permanencia.guardar_slot(perfil="carrera", slot_id=2, etiqueta="C2", estado_sim={"ac_icao": "AT46"}, est_despacho=est, base_dir=str(tmp_path))
    permanencia.guardar_slot(perfil="casual_hermano", slot_id=1, etiqueta="H1", estado_sim={"ac_icao": "AT46"}, est_despacho=est, base_dir=str(tmp_path))
    assert permanencia.listar_slots("carrera", base_dir=str(tmp_path))["ultimo_slot_abierto"] == 2

    # Validaciones de error (400 / 404)
    assert client.post("/api/jornada/eliminar", json={"perfil": "carrera", "slot_id": 0}).status_code == 400
    assert client.post("/api/jornada/eliminar", json={"perfil": "carrera", "slot_id": 6}).status_code == 400
    assert client.post("/api/jornada/eliminar", json={"perfil": "invalido", "slot_id": 1}).status_code == 400
    assert client.delete("/api/jornada/saves/5?perfil=carrera").status_code == 404

    # Eliminar slot 2 (ultimo_slot_abierto) en carrera vía DELETE -> reasigna ultimo_slot_abierto a 1
    r_del2 = client.delete("/api/jornada/saves/2?perfil=carrera")
    assert r_del2.status_code == 200
    d2 = r_del2.get_json()
    assert d2["ok"] is True and d2["slot_eliminado"] == 2 and d2["ultimo_slot_abierto"] == 1

    # Eliminar slot 1 en carrera vía POST -> ultimo_slot_abierto queda None y casual_hermano intacto
    r_del1 = client.post("/api/jornada/eliminar", json={"perfil": "carrera", "slot_id": 1})
    assert r_del1.status_code == 200 and r_del1.get_json()["ultimo_slot_abierto"] is None
    assert permanencia.listar_slots("carrera", base_dir=str(tmp_path))["slots"] == []
    assert len(permanencia.listar_slots("casual_hermano", base_dir=str(tmp_path))["slots"]) == 1

