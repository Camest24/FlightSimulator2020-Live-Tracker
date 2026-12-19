"""Paso 2: Pruebas de turnos diarios realistas (`vuelo_rapido` vs. `dia_normal`) y límite de servicio."""
import pytest

from server import cabina, despacho, pasajeros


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
            res = despacho.planificar_jornada("vuelo_rapido", 8 * 3600, avion, aero, orig, seed=seed)
            assert res["modo"] == "vuelo_rapido"
            assert len(res["tramos"]) == 1
            assert res["fin_jornada"] is True
            assert res["motivo_fin_jornada"] == "vuelo_unico"
            rj = res["resumen_jornada"]
            assert rj["tramos_asignados"] == 1
            assert rj["horas_servicio_estimadas"] > 0
            assert 0.0 < rj["nivel_fatiga_final"] <= 0.45
            t0 = res["tramos"][0]
            assert {t0["origen"], t0["destino"]} != {"SKBO", "LEMD"}


def test_dia_normal_varia_segun_clase_de_avion_y_semilla():
    reg_counts = [
        len(despacho.planificar_jornada("dia_normal", 7 * 3600, "AT46", "NSE", "SKMD", seed=s)["tramos"])
        for s in range(1, 31)
    ]
    trc_counts = [
        len(despacho.planificar_jornada("dia_normal", 7 * 3600, "A320", "AVA", "SKBO", seed=s)["tramos"])
        for s in range(1, 31)
    ]
    wb_counts = [
        len(despacho.planificar_jornada("dia_normal", 7 * 3600, "B788", "AVA", "SKBO", seed=s)["tramos"])
        for s in range(1, 31)
    ]

    # No siempre 3: hay variación real
    assert len(set(reg_counts)) >= 2
    assert len(set(trc_counts)) >= 2
    assert min(reg_counts) >= 2 and max(reg_counts) <= 4
    assert min(trc_counts) >= 1 and max(trc_counts) <= 4
    assert sum(1 for c in trc_counts if c in (2, 3)) >= len(trc_counts) * 0.7
    assert min(wb_counts) >= 1 and max(wb_counts) <= 2

    # Regional >= Troncal >= Largo alcance en promedio
    avg_reg = sum(reg_counts) / len(reg_counts)
    avg_trc = sum(trc_counts) / len(trc_counts)
    avg_wb = sum(wb_counts) / len(wb_counts)
    assert avg_reg >= avg_trc >= avg_wb

    # Inicio tarde reduce tramos en regional
    tarde = despacho.planificar_jornada("dia_normal", 18 * 3600, "AT46", "NSE", "SKMD", seed=5)
    assert 1 <= len(tarde["tramos"]) <= 2


def test_dia_normal_respeta_limite_servicio_y_reglas_paso1():
    # A320 en día normal nunca asigna SKNQ/SKUI ni SKBO-LEMD ni excede límite de servicio
    for seed in range(1, 25):
        res = despacho.planificar_jornada("dia_normal", 9 * 3600, "A320", "AVA", "SKBO", seed=seed)
        rj = res["resumen_jornada"]
        assert rj["horas_servicio_estimadas"] <= rj["limite_servicio_horas"] + 0.01
        assert res["fin_jornada"] is True
        assert res["motivo_fin_jornada"] in ("jornada_completa", "limite_servicio")
        for t in res["tramos"]:
            assert t["destino"] not in ("SKNQ", "SKUI")
            assert {t["origen"], t["destino"]} != {"SKBO", "LEMD"}
            ev = despacho.evaluar_asignacion_ruta("AVA", "A320", t["origen"], t["destino"])
            assert ev["compatible"] is True

    # Widebody nunca recibe salto doméstico corto (< 350 NM)
    for seed in range(1, 15):
        res_wb = despacho.planificar_jornada("dia_normal", 10 * 3600, "B788", "AVA", "SKBO", seed=seed)
        for t in res_wb["tramos"]:
            ev = despacho.evaluar_asignacion_ruta("AVA", "B788", t["origen"], t["destino"])
            assert ev["compatible"] is True
            assert ev["motivo_asignacion"] != "posicionamiento"

    # Modo inválido lanza DespachoError
    with pytest.raises(despacho.DespachoError):
        despacho.planificar_jornada("maraton_99", 8 * 3600, "A320", "AVA", "SKBO", seed=1)


def test_integracion_jornada_en_generar_viaje_cabina_y_pasajeros():
    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    v_rap = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=11, hora_sim=8 * 3600, modo="vuelo_rapido")
    assert v_rap["modo_jornada"] == "vuelo_rapido"
    assert len(v_rap["tramos"]) == 1
    assert v_rap["resumen_jornada"]["tramos_asignados"] == 1

    v_dia = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=11, hora_sim=8 * 3600, modo="dia_normal")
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
