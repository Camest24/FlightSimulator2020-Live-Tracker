"""Paso 3: Desembarque manual de respaldo + motor determinista de comandos por voz con candados."""
import app as app_mod
from server import cabina, core, despacho


def test_cargar_comandos_voz_desde_txt():
    cmds = cabina.cargar_comandos_voz(recargar=True)
    for esperado in (
        "DESEMBARCAR", "FINALIZAR_DESEMBARQUE", "INICIAR_EMBARQUE", "EMBARQUE_COMPLETADO",
        "CINTURONES_ON", "CINTURONES_OFF", "PREPARAR_DESPEGUE", "PREPARAR_ATERRIZAJE",
        "AVISO_TURBULENCIA", "AVISO_DEMORA", "AVISO_DESVIO",
        "ESTADO_CABINA", "ESTADO_JORNADA", "CANCELAR_ULTIMO",
    ):
        assert esperado in cmds
        assert cmds[esperado]["frases_clave"]


def test_desembarque_manual_respaldo_libera_cabina_y_respeta_casual_hermano():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=7)
    cabina._pasajeros.perfil_vuelo = "casual_hermano"
    humor_antes = cabina._pasajeros.humor
    assert len(cabina._pasajeros.asientos) > 0

    # Bloqueo físico en aire o movimiento rápido
    blq_aire = cabina.forzar_desembarque(motivo="manual_respaldo", estado_sim={"on_ground": False, "gs": 180})
    assert blq_aire["ok"] is False
    assert blq_aire["motivo_rechazo"] == "condicion_insegura_desembarque"
    assert cabina._pasajeros.desembarque is None

    blq_vel = cabina.forzar_desembarque(motivo="manual_respaldo", estado_sim={"on_ground": True, "gs": 20})
    assert blq_vel["ok"] is False
    assert cabina._pasajeros.desembarque is None

    # En tierra detenido -> libera cabina sin penalizar casual_hermano
    ok_res = cabina.forzar_desembarque(motivo="manual_respaldo", estado_sim={"on_ground": True, "gs": 0}, ahora_mono=100.0)
    assert ok_res["ok"] is True
    assert ok_res["motivo_desembarque"] == "manual_respaldo"
    assert cabina._pasajeros.desembarque["activo"] is True
    assert cabina._pasajeros.motivo_desembarque == "manual_respaldo"
    assert cabina._pasajeros.humor == humor_antes


def test_comando_desembarcar_en_tierra_vs_bloqueado_en_aire_y_velocidad():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=11)
    cabina.cabina["fase"] = "crucero"

    # A 5,000 m (~16,400 ft) en vuelo -> RECHAZADO sin mutar fase ni desembarque
    r5k = cabina.evaluar_comando_voz(
        "Ya pueden desembarcar",
        estado_sim={"on_ground": False, "gs": 280, "alt": 16400, "agl": 16400},
        fase="crucero", ahora_mono=200.0,
    )
    assert r5k["intencion"] == "DESEMBARCAR"
    assert r5k["aceptado"] is False
    assert r5k["motivo_rechazo"] == "condicion_insegura_desembarque"
    assert "en el aire" in r5k["respuesta_tts"].lower()
    assert cabina.cabina["fase"] == "crucero"
    assert cabina._pasajeros.desembarque is None

    # A 10,000 m (~32,800 ft) en vuelo -> RECHAZADO sin mutar fase
    r10k = cabina.evaluar_comando_voz(
        "Procedan a desembarcar",
        estado_sim={"on_ground": False, "gs": 440, "alt": 32800, "agl": 32800},
        fase="crucero", ahora_mono=220.0,
    )
    assert r10k["aceptado"] is False
    assert r10k["motivo_rechazo"] == "condicion_insegura_desembarque"
    assert cabina.cabina["fase"] == "crucero"

    # En tierra con ground_speed >= 15 kt -> RECHAZADO
    r_vel = cabina.evaluar_comando_voz(
        "ya pueden desembarcar",
        estado_sim={"on_ground": True, "gs": 18, "agl": 0},
        fase="llegada", ahora_mono=240.0,
    )
    assert r_vel["aceptado"] is False
    assert r_vel["motivo_rechazo"] == "condicion_insegura_desembarque"
    assert "movimiento" in r_vel["respuesta_tts"].lower()
    assert cabina._pasajeros.desembarque is None

    # En tierra detenido (< 15 kt, agl < 100 ft) -> ACEPTADO y expuesto en contexto/snapshot
    cabina.cabina["fase"] = "llegada"
    r_ok = cabina.evaluar_comando_voz(
        "Ya pueden desembarcar",
        estado_sim={"on_ground": True, "gs": 0, "agl": 0},
        fase="llegada", ahora_mono=260.0,
    )
    assert r_ok["intencion"] == "DESEMBARCAR"
    assert r_ok["aceptado"] is True
    assert r_ok["motivo_rechazo"] is None
    assert cabina._pasajeros.motivo_desembarque == "voz_confirmada"
    assert cabina._pasajeros.desembarque["activo"] is True

    ctx = cabina.contexto({"on_ground": True, "gs": 0, "alt": 0}, {})
    assert ctx["ultimo_comando_voz"]["intencion"] == "DESEMBARCAR"
    assert ctx["ultimo_comando_voz"]["aceptado"] is True
    snap = cabina._pasajeros.snapshot_situacional("llegada", {"gs": 0, "alt": 0, "vs": 0}, "llegada", ctx=ctx)
    assert snap["cabina"]["ultimo_comando_voz"]["intencion"] == "DESEMBARCAR"
    assert snap["cabina"]["motivo_desembarque"] == "voz_confirmada"


def test_prioridad_cancelar_ultimo_y_anti_rebote_monotonico():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=19)

    # Inicia desembarque en t_mono = 500.0
    r_des = cabina.evaluar_comando_voz(
        "ya pueden desembarcar",
        estado_sim={"on_ground": True, "gs": 0, "agl": 0},
        fase="llegada", ahora_mono=500.0,
    )
    assert r_des["aceptado"] is True and cabina._pasajeros.desembarque["activo"] is True

    # Anti-rebote: repetir en +3 s (< 10 s) debe rechazarse con anti_rebote
    r_reb = cabina.evaluar_comando_voz(
        "ya pueden desembarcar",
        estado_sim={"on_ground": True, "gs": 0, "agl": 0},
        fase="llegada", ahora_mono=503.0,
    )
    assert r_reb["aceptado"] is False
    assert r_reb["motivo_rechazo"] == "anti_rebote"

    # Prioridad: "cancela desembarque" coincide con CANCELAR_ULTIMO (no DESEMBARCAR) y revierte en < 15 s
    r_can = cabina.evaluar_comando_voz(
        "cancela desembarque, no desembarquen",
        estado_sim={"on_ground": True, "gs": 0, "agl": 0},
        fase="llegada", ahora_mono=505.0,
    )
    assert r_can["intencion"] == "CANCELAR_ULTIMO"
    assert r_can["aceptado"] is True
    assert cabina._pasajeros.desembarque is None
    assert cabina._pasajeros.motivo_desembarque is None

    # Después de pasar el anti-rebote (>= 10 s -> t_mono = 512.0), DESEMBARCAR vuelve a aceptarse
    r_des2 = cabina.evaluar_comando_voz(
        "pueden desembarcar",
        estado_sim={"on_ground": True, "gs": 0, "agl": 0},
        fase="llegada", ahora_mono=512.0,
    )
    assert r_des2["aceptado"] is True


def test_consultas_estado_no_mutan_fase_y_rutas_flask():
    cabina.reiniciar()
    cabina._pasajeros.reiniciar(semilla=23)
    cabina.cabina["fase"] = "crucero"

    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    v_dia = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=11, hora_sim=8 * 3600, modo="dia_normal")
    est_dsp = {"viaje": v_dia, "tramo": 0}

    r_cab = cabina.evaluar_comando_voz(
        "¿Cómo van los pasajeros?",
        estado_sim={"on_ground": False, "gs": 420, "alt": 31000, "agl": 31000},
        est_despacho=est_dsp, fase="crucero", ahora_mono=600.0,
    )
    assert r_cab["intencion"] == "ESTADO_CABINA"
    assert r_cab["aceptado"] is True
    assert "satisfacción" in r_cab["respuesta_tts"].lower()
    assert cabina.cabina["fase"] == "crucero"

    r_jor = cabina.evaluar_comando_voz(
        "¿Cuántos vuelos faltan?",
        estado_sim={"on_ground": False, "gs": 420, "alt": 31000, "agl": 31000},
        est_despacho=est_dsp, fase="crucero", ahora_mono=601.0,
    )
    assert r_jor["intencion"] == "ESTADO_JORNADA"
    assert r_jor["aceptado"] is True
    assert "día normal" in r_jor["respuesta_tts"].lower()
    assert cabina.cabina["fase"] == "crucero"

    # Endpoints Flask: /api/cabina/desembarcar y /api/anuncio_voz con comando de desembarque
    client = app_mod.app.test_client()
    with core.lock:
        core.state.update(on_ground=False, gs=300, alt=25000, agl=25000)
    resp_blq = client.post("/api/cabina/desembarcar", json={})
    assert resp_blq.status_code == 400
    assert resp_blq.get_json()["ok"] is False

    cabina.cabina["fase"] = "llegada"
    with core.lock:
        core.state.update(on_ground=True, gs=0, alt=0, agl=0)
    resp_ok = client.post("/api/cabina/desembarcar", json={})
    assert resp_ok.status_code == 200
    assert resp_ok.get_json()["motivo_desembarque"] == "manual_respaldo"
