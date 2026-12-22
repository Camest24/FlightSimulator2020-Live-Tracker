"""El día se complica (server/imprevistos.py): esperar conexiones y cambio del último destino."""
import copy

import pytest

import app as appmod
from server import cabina, despacho, imprevistos

HOY = "2026-12-22"


def _est(tramo=1, tramos=2, tipo="A20N", **viaje):
    flota = {"avianca": {"nombre": "Avianca", "tipos": {tipo: ["Airbus A320 Neo Avianca"]}}}
    for semilla in range(1, 400):
        v = despacho.generar_viaje("avianca", "SKBO", flota, semilla, hora_sim=30000, tramos=tramos, alcance="nacional")
        if len(v["tramos"]) == tramos:
            break
    v.update(viaje)
    for t in v["tramos"][:tramo]:
        t["estado"] = "hecho"
    return dict(despacho.estado_vacio(), dia=HOY, aerolinea="avianca", viaje=v, tramo=tramo)


def _con(clave, **k):
    est = imprevistos.proponer(_est(**k), HOY, forzar=clave)
    assert imprevistos.vigente(est)["clave"] == clave
    return est


def test_esperar_corre_el_horario_que_queda_y_no_lo_volado():
    est = _con("conexion", tramo=1, tramos=3)
    antes, p = copy.deepcopy(est), est["imprevisto"]
    r = imprevistos.resolver(est, True)
    assert est == antes and "imprevisto" not in r
    a, b = antes["viaje"]["tramos"], r["viaje"]["tramos"]
    assert b[0] == a[0] and b[1]["espero_conexion"] == p["pasajeros"]
    for i in (1, 2):
        assert [(b[i][k] - a[i][k]) % 86400 for k in ("std", "sta")] == [p["minutos"] * 60] * 2


def test_cambio_de_destino_respeta_las_reglas():
    vistos = 0
    for dia in range(30):
        est = imprevistos.proponer(dict(_est(), dia=str(dia)), HOY, forzar="cambio_destino")
        if not est.get("imprevisto"):
            continue
        vistos += 1
        viejo, r = est["viaje"]["tramos"][1], imprevistos.resolver(est, True)
        n = r["viaje"]["tramos"][1]
        assert n["destino_nombre"] not in ("Bogota", "Medellin", "Cucuta")
        assert n["destino"] not in (viejo["destino"], n["origen"])
        assert (n["vuelo"], n["origen"], n["std"], n["estado"]) == (viejo["vuelo"], viejo["origen"], viejo["std"], "pendiente")
        assert despacho.puede_volar("A20N", despacho.aeropuerto(n["origen"]), despacho.aeropuerto(n["destino"]))[0]
        assert n["bloque_min"] <= viejo["bloque_min"] + 60 and (n["sta"] - n["std"]) % 86400 == n["bloque_min"] * 60
        assert sum(t["bloque_min"] for t in r["viaje"]["tramos"]) <= despacho.MAX_BLOQUE_DIA_MIN
        assert despacho.clave_viaje(r) == despacho.clave_viaje(est)      # la escala sigue siendo la misma
    assert vistos >= 20


def test_el_destino_solo_cambia_en_el_ultimo_tramo_y_la_carga_no_tiene_conexiones():
    est = _est(tramo=1, tramos=3)
    assert imprevistos.proponer(est, HOY, forzar="cambio_destino") is est
    est = _est()
    est["viaje"]["tramos"][1]["carga"] = {"nombre": "Flores", "kg": 1000}
    assert imprevistos.proponer(est, HOY, forzar="conexion") is est


def test_decir_que_no_deja_el_viaje_igual():
    for clave in imprevistos.CLAVES:
        est = _con(clave)
        assert imprevistos.resolver(est, False) == {k: v for k, v in est.items() if k != "imprevisto"}


def _muchos(**k):
    return [imprevistos.proponer(dict(_est(), dia=str(i), **k), HOY) for i in range(300)]


def test_poco_frecuente_y_como_mucho_uno_cada_tres_dias():
    assert 30 < sum(bool(e.get("imprevisto")) for e in _muchos()) < 90
    assert not any(e.get("imprevisto") for e in _muchos(imprevisto_dia="2026-12-20"))
    assert any(e.get("imprevisto") for e in _muchos(imprevisto_dia="2026-12-19"))
    assert [e.get("imprevisto") for e in _muchos()] == [e.get("imprevisto") for e in _muchos()]


def test_nunca_en_el_primer_tramo_ni_con_plan_de_msfs(monkeypatch):
    monkeypatch.setattr(imprevistos, "PROB", 1.0)
    assert imprevistos.proponer(_est(), HOY).get("imprevisto")
    for est in (_est(tramo=0), _est(origen_plan="menu_aerolinea"), _est(tramo=2), despacho.estado_vacio()):
        assert imprevistos.proponer(est, HOY) is est


def test_vence_al_cambiar_de_tramo_o_de_viaje():
    est = _con("conexion")
    assert imprevistos.vigente(dict(est, tramo=2)) is None
    otro = copy.deepcopy(est)
    otro["viaje"]["tramos"][0]["vuelo"] = "XX 1"
    assert imprevistos.vigente(otro) is None and imprevistos.resolver(otro, True) is None


def _archivar(monkeypatch, **mas):
    monkeypatch.setattr(imprevistos, "PROB", 1.0)
    est = _est(tramo=0)
    despacho.guardar(est)
    t = est["viaje"]["tramos"][0]
    info = despacho.registrar_vuelo(dict({"from_icao": t["origen"], "to_icao": t["destino"], "flight_min": 50, "id": 1}, **mas))
    assert info and despacho.cargar()["tramo"] == 1
    return despacho.cargar()


def test_sale_al_archivar_el_tramo(monkeypatch):
    assert imprevistos.vigente(_archivar(monkeypatch))


def test_no_en_modo_hermano_ni_si_algo_falla_se_pierde_el_tramo(monkeypatch):
    assert not _archivar(monkeypatch, perfil_vuelo="casual_hermano").get("imprevisto")
    monkeypatch.setattr(imprevistos, "proponer", lambda *a, **k: 1 / 0)
    assert not _archivar(monkeypatch).get("imprevisto")


def test_api(cliente):
    est = _con("conexion")
    despacho.guardar(est)
    appmod.state["on_ground"] = False
    assert cliente.get("/api/despacho").get_json()["imprevisto"] is None
    assert cliente.post("/api/despacho/imprevisto", json={"acepta": True}).status_code == 409
    assert despacho.cargar() == est
    appmod.state["on_ground"] = True
    assert cliente.get("/api/despacho").get_json()["imprevisto"]["clave"] == "conexion"
    assert cliente.post("/api/despacho/imprevisto", json={}).status_code == 400
    d = cliente.post("/api/despacho/imprevisto", json={"acepta": True}).get_json()
    assert d["ok"] and d["imprevisto"] is None and d["estado"]["viaje"]["tramos"][1]["espero_conexion"]
    assert cliente.post("/api/despacho/imprevisto", json={"acepta": True}).status_code == 409


def test_los_que_esperaste_lo_agradecen_una_vez():
    cabina.reiniciar()
    p = cabina._pasajeros
    p.perfil_vuelo = "carrera"
    p.t_sim, p.fase_desde, humor = 100.0, 0.0, p.humor
    for _ in range(3):
        p.agradecer_espera(9, "rodaje_salida")
    assert [c["clave"] for c in p.comentarios] == ["conexion"] and p.humor > humor
