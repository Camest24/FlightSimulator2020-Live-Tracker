"""Paso 1: Batería de pruebas para rutas_colombia_2026.txt, prioridad colombiana y validación avión-pista."""
from server import cabina, despacho, pasajeros


def test_catalogo_rutas_colombia_formato_e_indices():
    cat = despacho.cargar_rutas_colombia(recargar=True)
    assert cat["errores"] == []
    assert len(cat["rutas"]) >= 350

    # Todas las 7 aerolíneas colombianas/conectadas presentes en el catálogo
    aeros = set(cat["por_aerolinea"])
    for cod in ("AVA", "ARE", "RPB", "JEC", "CMP", "EFY", "NSE"):
        assert cod in aeros

    # Índices rápidos consistentes
    assert cat["por_aerolinea_origen"].get(("AVA", "SKBO"))
    assert cat["por_aerolinea_origen"].get(("EFY", "SKMD"))
    assert cat["por_aerolinea_origen"].get(("NSE", "SKMD"))
    assert cat["por_origen_destino"].get(("SKBO", "SKRG"))
    assert cat["por_origen_destino"].get(("MPTO", "SKBO"))

    # SKBO <-> LEMD no está en el catálogo
    assert not cat["por_origen_destino"].get(("SKBO", "LEMD"))
    assert not cat["por_origen_destino"].get(("LEMD", "SKBO"))


def test_prioridad_siete_aerolineas_hubs_colombia():
    casos = [
        ("AVA", "A320", "SKBO", "SKRG", "domestica_troncal"),
        ("ARE", "A320", "SKRG", "SKCL", "domestica_troncal"),
        ("RPB", "B738", "SKBO", "SKCG", "domestica_troncal"),
        ("JEC", "A320", "SKCL", "SKBO", "domestica_troncal"),
        ("CMP", "B738", "MPTO", "SKBO", "internacional_corta"),
        ("EFY", "AT46", "SKMD", "SKBO", "domestica_regional"),
        ("NSE", "AT46", "SKMD", "SKNQ", "domestica_regional"),
    ]
    for aero, equipo, orig, dest, tipo_esp in casos:
        ev = despacho.evaluar_asignacion_ruta(aero, equipo, orig, dest)
        assert ev["compatible"] is True
        assert ev["motivo_asignacion"] == "red_real_colombia"
        assert ev["tipo_ruta_catalogo"] == tipo_esp
        assert ev["equipo_tipico"] == equipo


def test_bloqueo_b788_salto_domestico_corto_y_propuesta_hub():
    ev = despacho.evaluar_asignacion_ruta("AVA", "B788", "SKBO", "SKRG")
    assert ev["compatible"] is False
    assert ev["motivo_asignacion"] == "posicionamiento"
    assert ev["hub_sugerido"] is not None
    assert ev["hub_sugerido"]["hub_icao"] == "SKBO"
    assert ev["hub_sugerido"]["tipo_ruta_catalogo"] in ("internacional_media", "internacional_larga")

    # En ruta internacional media real sí es compatible
    ev_ok = despacho.evaluar_asignacion_ruta("AVA", "B788", "SKBO", "KMIA")
    assert ev_ok["compatible"] is True
    assert ev_ok["motivo_asignacion"] == "red_real_colombia"
    assert ev_ok["tipo_ruta_catalogo"] == "internacional_media"


def test_bloqueo_a320_pista_corta_sknq_skui_y_propuesta_hub():
    # SKNQ tiene pista de 1200 m (< 1900 m requeridos por A320)
    ev_nq = despacho.evaluar_asignacion_ruta("AVA", "A320", "SKMD", "SKNQ")
    assert ev_nq["compatible"] is False
    assert ev_nq["motivo_asignacion"] == "incompatibilidad_pista"
    assert ev_nq["hub_sugerido"] is not None
    assert ev_nq["hub_sugerido"]["hub_icao"] in ("SKRG", "SKBO", "SKCL", "SKPE", "SKBG")

    # SKUI también tiene pista corta (< 1900 m) si su pista_max_m real es menor a 1900 m
    ap_ui = despacho.aeropuerto("SKUI")
    if ap_ui and (ap_ui.get("pista_max_m") or 0) < 1900:
        ev_ui = despacho.evaluar_asignacion_ruta("AVA", "A320", "SKBO", "SKUI")
        assert ev_ui["compatible"] is False
        assert ev_ui["motivo_asignacion"] == "incompatibilidad_pista"
        assert ev_ui["hub_sugerido"] is not None


def test_compatibilidad_at46_efy_nse_regional():
    for aero in ("EFY", "NSE"):
        for dest in ("SKNQ", "SKUI"):
            ev = despacho.evaluar_asignacion_ruta(aero, "AT46", "SKMD", dest)
            assert ev["compatible"] is True
            assert ev["motivo_asignacion"] == "red_real_colombia"
            assert ev["tipo_ruta_catalogo"] == "domestica_regional"
            assert ev["equipo_tipico"] == "AT46"


def test_exclusion_skbo_lemd_automatica_y_degradacion_segura():
    # Automático bloquea SKBO -> LEMD
    ev_auto = despacho.evaluar_asignacion_ruta("AVA", "B788", "SKBO", "LEMD", manual=False)
    assert ev_auto["compatible"] is False
    assert ev_auto["motivo_asignacion"] == "posicionamiento"
    # Manual sí permite si cumple pista y alcance
    ev_man = despacho.evaluar_asignacion_ruta("AVA", "B788", "SKBO", "LEMD", manual=True)
    assert ev_man["compatible"] is True

    # Aeropuerto fuera del catálogo o sin metadatos de pista degrada seguro sin excepción
    ev_ext = despacho.evaluar_asignacion_ruta("lufthansa", "A320", "EDDF", "LFPG")
    assert ev_ext["compatible"] is True
    assert ev_ext["motivo_asignacion"] == "fallback_general"
    assert ev_ext["equipo_tipico"] is None and ev_ext["tipo_ruta_catalogo"] is None

    ev_sin_pista = despacho.evaluar_asignacion_ruta(
        "AVA", "A320", "XXXX", "YYYY",
        buscar_ap=lambda c: {"icao": c, "lat": 5.0 if c == "XXXX" else 7.0, "lon": -75.0, "pais": "CO"},
    )
    assert ev_sin_pista["compatible"] is True
    assert ev_sin_pista["motivo_asignacion"] == "fallback_general"


def test_contrato_despacho_hacia_cabina_y_pasajeros():
    flota_av = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    viaje = despacho.generar_viaje("avianca", "SKBO", flota_av, semilla=42, tramos=2)
    assert viaje["tramos"]
    t0 = viaje["tramos"][0]
    assert t0["destino"] != "LEMD"
    assert t0["motivo_asignacion"] in ("red_real_colombia", "prioridad_colombia", "fallback_general")
    assert "pack_audio_aerolinea" in t0 and t0["pack_audio_aerolinea"] is None

    # Propagación a cabina.contexto() y pasajeros.snapshot_situacional()
    est_dsp = {"viaje": viaje, "tramo": 0}
    ctx = cabina.contexto({"alt": 32000, "gs": 430, "on_ground": False}, est_dsp)
    assert ctx["motivo_asignacion"] == t0["motivo_asignacion"]
    assert ctx["equipo_tipico"] == t0["equipo_tipico"]
    assert ctx["tipo_ruta_catalogo"] == t0["tipo_ruta_catalogo"]
    assert ctx["pack_audio_aerolinea"] is None

    p = pasajeros.Pasajeros()
    snap = p.snapshot_situacional("crucero_estable", {"alt": 32000, "gs": 430, "vs": 0}, "crucero", ctx=ctx)
    assert snap["telemetria"]["motivo_asignacion"] == t0["motivo_asignacion"]
    assert snap["telemetria"]["tipo_ruta_catalogo"] == t0["tipo_ruta_catalogo"]
    assert snap["telemetria"]["pack_audio_aerolinea"] is None
