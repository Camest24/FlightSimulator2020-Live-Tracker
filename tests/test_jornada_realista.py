"""Paso 2: Pruebas de turnos diarios realistas (`vuelo_rapido` vs. `dia_normal`) y límite de servicio."""
import pytest

from server import cabina, despacho, pasajeros

_SLUG = {"AVA": "avianca", "ARE": "latam", "EFY": "clic", "NSE": "satena"}


def _dia(modo, hora, avion, aero, origen, seed=None):
    slug = _SLUG[aero]
    flota = {slug: {"nombre": slug, "tipos": {avion: ["x"]}}}
    return despacho.generar_viaje(slug, origen, flota, semilla=seed, hora_sim=hora, modo=modo)


def test_vuelo_rapido_siempre_genera_un_solo_tramo():
    casos = [
        ("AVA", "A320", "SKBO"),
        ("ARE", "A320", "SKRG"),
        ("EFY", "AT46", "SKMD"),
        ("NSE", "AT46", "SKMD"),
        ("AVA", "B788", "SKBO"),
    ]
    for aero, avion, orig in casos:
        for seed in (1, 7, 42, 99):
            res = _dia("vuelo_rapido", 8 * 3600, avion, aero, orig, seed=seed)
            assert res["modo_jornada"] == "vuelo_rapido"
            assert len(res["tramos"]) == 1
            assert res["fin_jornada"] is True
            assert res["resumen_jornada"]["motivo_fin_jornada"] == "vuelo_unico"
            rj = res["resumen_jornada"]
            assert rj["tramos_asignados"] == 1
            assert rj["horas_servicio_estimadas"] > 0
            assert 0.0 < rj["nivel_fatiga_final"] <= 0.45
            t0 = res["tramos"][0]
            assert {t0["origen"], t0["destino"]} != {"SKBO", "LEMD"}


def test_dia_normal_varia_segun_clase_de_avion_y_semilla():
    reg_counts = [
        len(_dia("dia_normal", 7 * 3600, "AT46", "NSE", "SKMD", seed=s)["tramos"])
        for s in range(1, 31)
    ]
    trc_counts = [
        len(_dia("dia_normal", 7 * 3600, "A320", "AVA", "SKBO", seed=s)["tramos"])
        for s in range(1, 31)
    ]
    wb_counts = [
        len(_dia("dia_normal", 7 * 3600, "B788", "AVA", "SKBO", seed=s)["tramos"])
        for s in range(1, 31)
    ]

    # Tipos de día (2026-12-21): corto 1-2, típico 3-4, pesado 5-6 (regional), ida y vuelta 2
    # (troncal), largo radio 1 (widebody); la red puede cortar antes
    assert len(set(reg_counts)) >= 3
    assert len(set(trc_counts)) >= 2
    assert min(reg_counts) >= 1 and max(reg_counts) <= 6
    assert min(trc_counts) >= 1 and max(trc_counts) <= 4
    assert min(wb_counts) >= 1 and max(wb_counts) <= 2

    # Regional >= Troncal >= Largo alcance en promedio
    avg_reg = sum(reg_counts) / len(reg_counts)
    avg_trc = sum(trc_counts) / len(trc_counts)
    avg_wb = sum(wb_counts) / len(wb_counts)
    assert avg_reg >= avg_trc >= avg_wb

    # Inicio tarde reduce tramos en regional
    tarde = _dia("dia_normal", 18 * 3600, "AT46", "NSE", "SKMD", seed=5)
    assert 1 <= len(tarde["tramos"]) <= 2


def test_dia_normal_respeta_limite_servicio_y_reglas_paso1():
    # A320 en día normal nunca asigna SKNQ/SKUI ni SKBO-LEMD ni excede límite de servicio
    for seed in range(1, 25):
        res = _dia("dia_normal", 9 * 3600, "A320", "AVA", "SKBO", seed=seed)
        rj = res["resumen_jornada"]
        assert rj["horas_servicio_estimadas"] <= rj["limite_servicio_horas"] + 0.01
        assert res["fin_jornada"] is True
        assert res["resumen_jornada"]["motivo_fin_jornada"] in ("jornada_completa", "limite_servicio")
        for t in res["tramos"]:
            assert t["destino"] not in ("SKNQ", "SKUI")
            assert {t["origen"], t["destino"]} != {"SKBO", "LEMD"}
            ev = despacho.evaluar_asignacion_ruta("AVA", "A320", t["origen"], t["destino"])
            assert ev["compatible"] is True

    # Widebody nunca recibe salto doméstico corto (< 350 NM)
    for seed in range(1, 15):
        res_wb = _dia("dia_normal", 10 * 3600, "B788", "AVA", "SKBO", seed=seed)
        for t in res_wb["tramos"]:
            ev = despacho.evaluar_asignacion_ruta("AVA", "B788", t["origen"], t["destino"])
            assert ev["compatible"] is True
            assert ev["motivo_asignacion"] != "posicionamiento"

    # Modo inválido lanza DespachoError
    with pytest.raises(despacho.DespachoError):
        _dia("maraton_99", 8 * 3600, "A320", "AVA", "SKBO", seed=1)


def test_integracion_jornada_en_generar_viaje_cabina_y_pasajeros():
    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    v_rap = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=11, hora_sim=8 * 3600, modo="vuelo_rapido")
    assert v_rap["modo_jornada"] == "vuelo_rapido"
    assert len(v_rap["tramos"]) == 1
    assert v_rap["resumen_jornada"]["tramos_asignados"] == 1

    v_dia = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=13, hora_sim=8 * 3600, modo="dia_normal",
                                tipo_dia="tipico")  # varios tramos (tipos de día, 2026-12-21)
    assert v_dia["modo_jornada"] == "dia_normal"
    assert len(v_dia["tramos"]) >= 2
    assert v_dia["resumen_jornada"]["horas_servicio_estimadas"] > 0

    # Último tramo de día normal refleja cansancio suave en carrera, pero no en casual_hermano
    ult_idx = len(v_dia["tramos"]) - 1
    ctx = cabina.contexto({"alt": 32000, "gs": 430, "on_ground": False}, {"viaje": v_dia, "tramo": ult_idx})
    assert ctx["modo_jornada"] == "dia_normal"
    assert ctx["indice_tramo_jornada"] == len(v_dia["tramos"])
    assert ctx["total_tramos_jornada"] == len(v_dia["tramos"])
    assert ctx["horas_servicio_estimadas"] == v_dia["resumen_jornada"]["horas_servicio_estimadas"]
    assert ctx["fin_jornada"] is True

    p_car = pasajeros.Pasajeros()
    p_car.perfil_vuelo = "carrera"
    snap_car = p_car.snapshot_situacional("crucero_estable", {"alt": 32000, "gs": 430, "vs": 0}, "crucero", ctx=ctx)
    assert snap_car["cabina"]["modo_jornada"] == "dia_normal"
    assert snap_car["cabina"]["cansancio_jornada"] is True
    assert snap_car["cabina"]["nivel_fatiga"] >= 0.35

    p_cas = pasajeros.Pasajeros()
    p_cas.perfil_vuelo = "casual_hermano"
    snap_cas = p_cas.snapshot_situacional("crucero_estable", {"alt": 32000, "gs": 430, "vs": 0}, "crucero", ctx=ctx)
    assert snap_cas["cabina"]["cansancio_jornada"] is False


# ---------------------------------------------------------------------------
# Paso 2B: Vuelo preplaneado desde menú, auto-detección y casos borde
# ---------------------------------------------------------------------------

def test_paso2b_preplaneado_menu_y_plan_incompleto():
    # Sin jornada previa: plan válido desde menú -> vuelo_rapido 1/1
    est, acc = despacho.sincronizar_msfs_auto(
        {}, {"from_icao": "SKBO", "to_icao": "SKRG"},
        {"on_ground": True, "ac_icao": "A320", "atc_airline": "Avianca", "atc_flight_number": "9312", "local_time": 9 * 3600},
    )
    assert acc == "creado"
    v = est["viaje"]
    assert v["modo_jornada"] == "vuelo_rapido"
    assert v["origen_plan"] == "menu_aerolinea"
    assert v["fin_jornada"] is True
    assert v["motivo_asignacion"] == "asignacion_aerolinea_menu"
    assert len(v["tramos"]) == 1
    assert v["resumen_jornada"]["tramos_asignados"] == 1
    assert v["resumen_jornada"]["horas_servicio_estimadas"] > 0

    # Propagación a cabina.contexto y pasajeros.snapshot_situacional
    ctx = cabina.contexto({"on_ground": True, "alt": 8360, "gs": 0, "local_time": 9 * 3600}, est)
    assert ctx["origen_plan"] == "menu_aerolinea"
    assert ctx["modo_jornada"] == "vuelo_rapido"
    assert ctx["indice_tramo_jornada"] == 1
    assert ctx["total_tramos_jornada"] == 1
    assert ctx["fin_jornada"] is True
    assert ctx["motivo_asignacion"] == "asignacion_aerolinea_menu"
    assert ctx["aviso_compatibilidad"] is None

    p = pasajeros.Pasajeros()
    snap = p.snapshot_situacional("embarque", {"alt": 8360, "gs": 0, "vs": 0}, "puerta", ctx=ctx)
    assert snap["cabina"]["origen_plan"] == "menu_aerolinea"
    assert snap["cabina"]["modo_jornada"] == "vuelo_rapido"
    assert snap["cabina"]["aviso_compatibilidad"] is None

    # Plan incompleto (sin destino o origen == destino) -> degradación segura
    est_sin_dest, acc_sd = despacho.sincronizar_msfs_auto({}, {"from_icao": "SKBO", "to_icao": ""}, {"on_ground": True})
    assert acc_sd == "sin_cambio" and not est_sin_dest.get("viaje")
    est_igual, acc_ig = despacho.sincronizar_msfs_auto({}, {"from_icao": "SKBO", "to_icao": "SKBO"}, {"on_ground": True})
    assert acc_ig == "sin_cambio" and not est_igual.get("viaje")


def test_paso2b_autodeteccion_aerolinea_por_catalogo_y_cambio_en_tierra():
    cabina.reiniciar()
    # Sin callsign/livery explícito en SKMD -> SKNQ con AT46: elige EFY o NSE del catálogo colombiano
    est, acc = despacho.sincronizar_msfs_auto(
        {}, {"from_icao": "SKMD", "to_icao": "SKNQ"},
        {"on_ground": True, "ac_icao": "AT46", "aircraft": "ATR 42-600", "local_time": 8 * 3600},
    )
    assert acc == "creado"
    assert est["viaje"]["aerolinea"] in ("clic", "satena")
    assert est["viaje"]["aerolinea_icao"] in ("EFY", "NSE")
    assert est["viaje"]["origen_plan"] == "menu_aerolinea"

    # Cambio automático de aerolínea en tierra: actualiza aerolínea, pack_audio y limpia memoria de anuncios
    m_av = {"on_ground": True, "ac_icao": "A320", "atc_airline": "Avianca", "aircraft": "A320 Avianca",
            "fplan": {"from_icao": "SKBO", "to_icao": "SKRG"}}
    est1, acc1 = cabina.sincronizar_plan_msfs(m_av, {}, guardar=False, hits_min=1)
    assert acc1 == "creado" and est1["viaje"]["aerolinea"] == "avianca"
    cabina._pasajeros.memoria_anuncios.append({"texto": "Bienvenidos con Avianca", "intencion": "saludo_despedida", "t": 1.0})
    cabina.cabina["anuncios"].append({"id": 1, "texto": "Bienvenidos a Avianca", "obsoleto": False})

    m_la = {"on_ground": True, "ac_icao": "A320", "atc_airline": "LATAM", "aircraft": "A320 LATAM",
            "fplan": {"from_icao": "SKBO", "to_icao": "SKRG"}}
    est2, acc2 = cabina.sincronizar_plan_msfs(m_la, est1, guardar=False, hits_min=1)
    assert acc2 == "actualizado_aerolinea"
    assert est2["viaje"]["aerolinea"] == "latam"
    assert est2["viaje"]["modo_jornada"] == "vuelo_rapido"
    assert est2["viaje"]["origen_plan"] == "menu_aerolinea"
    assert est2["viaje"]["tramos"][0]["pack_audio_aerolinea"] is None
    assert cabina._pasajeros.memoria_anuncios == []
    assert all(a.get("obsoleto") for a in cabina.cabina["anuncios"])


def test_paso2b_cambio_avion_aviso_no_bloqueante_y_skbo_lemd_manual():
    # Cambio de avión en tierra: A320 -> B788 en SKBO->SKRG (doméstico corto) NO bloquea, adjunta aviso
    est1, _ = despacho.sincronizar_msfs_auto(
        {}, {"from_icao": "SKBO", "to_icao": "SKRG"},
        {"on_ground": True, "ac_icao": "A320", "atc_airline": "Avianca", "local_time": 10 * 3600},
    )
    assert est1["viaje"]["aviso_compatibilidad"] is None

    est2, acc2 = despacho.sincronizar_msfs_auto(
        est1, {"from_icao": "SKBO", "to_icao": "SKRG"},
        {"on_ground": True, "ac_icao": "B788", "aircraft": "Boeing 787-8 Avianca", "atc_airline": "Avianca", "local_time": 10 * 3600},
    )
    assert acc2 == "actualizado_avion"
    assert est2["viaje"]["modo_jornada"] == "vuelo_rapido"
    assert est2["viaje"]["tipo"] == "B788"
    av = est2["viaje"]["aviso_compatibilidad"]
    assert av is not None and av["bloqueante"] is False and av["codigo"] == "posicionamiento"

    # A320 en pista corta SKNQ desde menú: NO bloquea, adjunta aviso incompatibilidad_pista
    est_nq, acc_nq = despacho.sincronizar_msfs_auto(
        {}, {"from_icao": "SKMD", "to_icao": "SKNQ"},
        {"on_ground": True, "ac_icao": "A320", "atc_airline": "Avianca", "local_time": 10 * 3600},
    )
    assert acc_nq == "creado" and est_nq["viaje"]["modo_jornada"] == "vuelo_rapido"
    av_nq = est_nq["viaje"]["aviso_compatibilidad"]
    assert av_nq is not None and av_nq["bloqueante"] is False and av_nq["codigo"] == "incompatibilidad_pista"

    # SKBO -> LEMD cargado manualmente desde menú con B788: permitido sin bloqueo ni aviso
    est_mad, acc_mad = despacho.sincronizar_msfs_auto(
        {}, {"from_icao": "SKBO", "to_icao": "LEMD"},
        {"on_ground": True, "ac_icao": "B788", "atc_airline": "Avianca", "local_time": 22 * 3600},
    )
    assert acc_mad == "creado"
    assert est_mad["viaje"]["modo_jornada"] == "vuelo_rapido"
    assert est_mad["viaje"]["tramos"][0]["destino"] == "LEMD"
    assert est_mad["viaje"]["aviso_compatibilidad"] is None


def test_paso2b_proteccion_dia_normal_invalidacion_y_microcorte_en_vuelo():
    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    viaje_dia = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=13, hora_sim=8 * 3600, modo="dia_normal",
                                tipo_dia="tipico")  # varios tramos (tipos de día, 2026-12-21)
    assert len(viaje_dia["tramos"]) >= 2
    est_dia = {"aerolinea": "avianca", "posicion": viaje_dia["tramos"][1]["origen"], "viaje": viaje_dia, "tramo": 1}
    t1 = viaje_dia["tramos"][1]

    # 1. Refresco/reconexión con el MISMO tramo del dia_normal -> NO pisa ni degrada
    est_ref, acc_ref = despacho.sincronizar_msfs_auto(
        est_dia, {"from_icao": t1["origen"], "to_icao": t1["destino"]},
        {"on_ground": True, "ac_icao": "A320", "atc_airline": "Avianca"},
    )
    assert acc_ref == "sin_cambio"
    assert est_ref["viaje"]["modo_jornada"] == "dia_normal"
    assert est_ref["tramo"] == 1
    assert len(est_ref["viaje"]["tramos"]) == len(viaje_dia["tramos"])

    # 2. En vuelo (on_ground=False), un micro-corte o cambio de callsign NO resetea jornada ni aerolínea
    est_aire, acc_aire = despacho.sincronizar_msfs_auto(
        est_dia, {"from_icao": t1["origen"], "to_icao": t1["destino"]},
        {"on_ground": False, "ac_icao": "A320", "atc_airline": "LATAM"},
    )
    assert acc_aire == "sin_cambio"
    assert est_aire["viaje"]["aerolinea"] == "avianca"
    assert est_aire["viaje"]["modo_jornada"] == "dia_normal"
    assert est_aire["tramo"] == 1

    # 3. En tierra, si el usuario carga un par origen-destino completamente distinto -> conserva dia_normal; con el botón adopta vuelo_rapido
    otra = ({"from_icao": "SKCL", "to_icao": "SKCG"},
            {"on_ground": True, "ac_icao": "A320", "atc_airline": "LATAM"})
    assert despacho.sincronizar_msfs_auto(est_dia, *otra)[1] == "sin_cambio"
    est_rep, acc_rep = despacho.sincronizar_msfs_auto(est_dia, *otra, forzar=True)
    assert acc_rep == "reemplazado"
    assert est_rep["viaje"]["modo_jornada"] == "vuelo_rapido"
    assert est_rep["viaje"]["origen_plan"] == "menu_aerolinea"
    assert est_rep["viaje"]["motivo_asignacion"] == "asignacion_aerolinea_menu"
    assert est_rep["viaje"]["aerolinea"] == "latam"
    assert est_rep["tramo"] == 0 and len(est_rep["viaje"]["tramos"]) == 1

