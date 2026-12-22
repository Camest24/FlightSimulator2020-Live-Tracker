"""Paso 5F: Batería exhaustiva de /api/despacho/rutas_aerolinea y regresión /api/jornada/*."""
import math

import pytest

import app as app_mod
from server import cabina, core, despacho, permanencia


@pytest.mark.parametrize("entrada,esperado", [
    ("AVA", "AVA"),
    (" ava ", "AVA"),
    ("AV", "AVA"),
    ("avianca", "AVA"),
    ("ARE", "ARE"),
    ("LA", "ARE"),
    ("latam", "ARE"),
    ("RPB", "RPB"),
    ("P5", "RPB"),
    ("JEC", "JEC"),
    ("CMP", "CMP"),
    ("copa_airlines", "CMP"),
    ("EFY", "EFY"),
    ("NSE", "NSE"),
    ("9R", "NSE"),
])
def test_rutas_aerolinea_validas_normalizacion_y_coordenadas(entrada, esperado):
    client = app_mod.app.test_client()
    r = client.get(f"/api/despacho/rutas_aerolinea?aerolinea={entrada}")
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True
    assert d["aerolinea_icao"] == esperado
    assert d["sin_rutas"] is False
    assert len(d["aeropuertos"]) >= 2
    assert len(d["rutas"]) >= 1

    # Aeropuertos únicos con coordenadas numéricas finitas válidas
    icaos = [a["icao"] for a in d["aeropuertos"]]
    assert len(icaos) == len(set(icaos))
    aps = {a["icao"]: a for a in d["aeropuertos"]}
    for ap in d["aeropuertos"]:
        assert isinstance(ap["lat"], (int, float)) and math.isfinite(ap["lat"]) and -90 <= ap["lat"] <= 90
        assert isinstance(ap["lon"], (int, float)) and math.isfinite(ap["lon"]) and -180 <= ap["lon"] <= 180

    # Sin pares duplicados rotos y coherencia total con aeropuertos
    vistos = set()
    for ruta in d["rutas"]:
        par = (ruta["origen_icao"], ruta["destino_icao"])
        assert par not in vistos
        vistos.add(par)
        assert par[0] in aps and par[1] in aps


def test_rutas_aerolinea_vacia_invalida_y_sin_rutas_en_catalogo():
    client = app_mod.app.test_client()

    # Vacía o solo espacios -> 400 JSON limpio
    assert client.get("/api/despacho/rutas_aerolinea").status_code == 400
    assert client.get("/api/despacho/rutas_aerolinea?aerolinea=%20%20%20").status_code == 400

    # Desconocida / inválida -> 404 JSON limpio
    r404 = client.get("/api/despacho/rutas_aerolinea?aerolinea=ZZZ_INEXISTENTE")
    assert r404.status_code == 404 and r404.get_json()["ok"] is False

    # Aerolínea válida en flota.AEROLINEAS pero sin rutas en catálogo local -> 200 estado vacío controlado (nunca 500)
    # (era lufthansa, pero ya tiene red desde 6dd78c5; aces es histórica y no tiene)
    r_vacia = client.get("/api/despacho/rutas_aerolinea?aerolinea=aces")
    assert r_vacia.status_code == 200
    dv = r_vacia.get_json()
    assert dv["ok"] is True and dv["sin_rutas"] is True and dv["rutas"] == [] and dv["aeropuertos"] == []


def test_paso5f_regresion_jornada_saves_cargar_preparativo_permanencia(tmp_path, monkeypatch):
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(tmp_path))
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()
    flota_m = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    v = despacho.generar_viaje("avianca", "SKBO", flota_m, semilla=11, tramos=3, hora_sim=8 * 3600, modo="dia_normal")
    despacho.guardar({"aerolinea": "avianca", "posicion": "SKBO", "viaje": v, "tramo": 0})
    client = app_mod.app.test_client()

    with core.lock:
        core.state.update(connected=True, ac_icao="A320", fuel_gal=700.0)

    assert client.post("/api/jornada/preparativo", json={"origen_icao": "SKBO", "destino_icao": "SKRG", "aerolinea_icao": "AVA", "avion_icao": "A320"}).status_code == 200
    assert client.post("/api/jornada/guardar", json={"perfil": "carrera", "slot_id": 1, "etiqueta": "Reg 5F"}).status_code == 200
    assert len(client.get("/api/jornada/saves?perfil=carrera").get_json()["slots"]) == 1
    assert client.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1, "avion_icao_actual": "B788"}).status_code == 409
    assert client.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1, "avion_icao_actual": "A320"}).status_code == 200
    assert client.post("/api/jornada/permanencia", json={"editado_en_menu": True}).status_code == 200
    assert client.delete("/api/jornada/saves/1?perfil=carrera").status_code == 200


def test_auditoria_asignar_con_destino_opcional_y_errores_controlados():
    flota_m = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    est = despacho.estado_vacio()
    # Destino explícito en red -> primer tramo exactamente SKBO -> SKRG
    est_ok = despacho.asignar(
        est, "avianca", "SKBO", flota_m, "2026-12-19", 42,
        modo="vuelo_rapido", destino="SKRG",
    )
    assert est_ok["viaje"]["tramos"][0]["origen"] == "SKBO"
    assert est_ok["viaje"]["tramos"][0]["destino"] == "SKRG"

    # Destino igual al origen -> DespachoError claro
    try:
        despacho.asignar(est, "avianca", "SKBO", flota_m, "2026-12-19", 42, modo="vuelo_rapido", destino="SKBO")
        assert False, "Debió fallar cuando destino == origen"
    except despacho.DespachoError as e:
        assert "igual al origen" in str(e).lower()

    # Destino desconocido -> DespachoError claro
    try:
        despacho.asignar(est, "avianca", "SKBO", flota_m, "2026-12-19", 42, modo="vuelo_rapido", destino="ZZZZ")
        assert False, "Debió fallar con destino inexistente"
    except despacho.DespachoError as e:
        assert "destino" in str(e).lower()


def test_paso6_turnaround_permanencia_y_perfil_separado(tmp_path, monkeypatch):
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(tmp_path / "saves_p6"))
    cabina.reiniciar()
    permanencia.reiniciar_permanencia()

    flota_m = {"avianca": {"nombre": "Avianca", "tipos": {"A320": ["Avianca A320"]}}}
    v = despacho.generar_viaje("avianca", "SKBO", flota_m, semilla=7, tramos=3, hora_sim=8 * 3600, modo="dia_normal")
    despacho.guardar({"aerolinea": "avianca", "posicion": "SKBO", "viaje": v, "tramo": 0})
    client = app_mod.app.test_client()

    with core.lock:
        core.state.update(connected=True, ac_icao="A320", fuel_gal=680.0, on_ground=True, gs_kt=0.0)

    # 1. Permanencia: menu_sim, pausa_sim y editado_en_menu sin romper viaje activo
    r_menu = client.post("/api/jornada/permanencia", json={
        "estado_sim": {"connected": True, "paused": False, "on_ground": True, "in_menu": True},
        "perfil": "carrera",
    })
    assert r_menu.status_code == 200 and r_menu.get_json()["ok"] is True

    r_pausa = client.post("/api/jornada/permanencia", json={
        "estado_sim": {"connected": True, "paused": True, "on_ground": False, "in_menu": False},
        "perfil": "carrera",
    })
    assert r_pausa.status_code == 200 and r_pausa.get_json()["ok"] is True

    r_edit = client.post("/api/jornada/permanencia", json={
        "estado_sim": {"connected": True, "paused": False, "on_ground": True, "in_menu": True},
        "perfil": "carrera",
        "editado_en_menu": True,
    })
    assert r_edit.status_code == 200 and r_edit.get_json()["ok"] is True

    # 2. Turnaround responde estado estructurado para Viaje
    r_tr = client.get("/api/cabina/turnaround")
    assert r_tr.status_code == 200
    d_tr = r_tr.get_json()
    assert d_tr["ok"] is True and isinstance(d_tr.get("turnaround"), dict)

    # 3. Perfil carrera vs casual_hermano aislado en saves y /api/cabina/perfil_vuelo
    assert client.post("/api/jornada/guardar", json={"perfil": "carrera", "slot_id": 1, "etiqueta": "Carrera P6"}).status_code == 200
    r_p = client.post("/api/cabina/perfil_vuelo", json={"perfil": "casual_hermano"})
    assert r_p.status_code == 200 and r_p.get_json()["perfil_vuelo"] == "casual_hermano"
    assert len(client.get("/api/jornada/saves?perfil=casual_hermano").get_json()["slots"]) == 0
    assert len(client.get("/api/jornada/saves?perfil=carrera").get_json()["slots"]) == 1
    assert client.post("/api/cabina/perfil_vuelo", json={"perfil": "carrera"}).status_code == 200
