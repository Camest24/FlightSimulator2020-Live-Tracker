"""Plan de vuelo (server/plan_vuelo.py): cuentas de combustible y peso, firma y guardado."""
import copy

import pytest

from server import core, despacho, flota, plan_vuelo
from server.pasajeros import asientos_de

HOY = "2026-12-22"
AP = despacho.aeropuerto


def _est(tipo="A20N", origen="SKRG", destino="MMUN", **viaje):
    fl = {"avianca": {"nombre": "Avianca", "tipos": {tipo: ["Airbus A320 Neo Avianca"]}}}
    est = despacho.asignar(despacho.estado_vacio(), "avianca", origen, fl, HOY, 7, hora_sim=30000,
                           destino=destino, tipo_viaje="charter")
    est["viaje"].update(viaje)
    return est


def _datos(est):
    return plan_vuelo.datos(est, AP, plan_vuelo.candidatos_alterno())


def test_los_datos_salen_del_tramo_y_del_avion():
    d = _datos(_est())
    assert 1100 <= d["nm"] <= 1250 and d["mtow"] == 79000 and d["alterno"]["icao"] not in ("MMUN", "SKRG")
    assert d["alterno"]["nm"] >= 20 and 0 < d["pax"] <= len(asientos_de("A20N"))
    assert _datos(_est()) == d          # reabrir no cambia la cuenta


def test_la_respuesta_esta_bien_y_cerca_de_lo_que_gasto_de_verdad():
    d = _datos(_est())
    r = plan_vuelo.respuesta(d)
    assert plan_vuelo.revisar(d, r)["todo_bien"]
    assert 4500 < r["viaje"] < 5800     # el SKRG-MMUN del 2026-12-22 gastó unos 4.970 kg
    assert r["tot"] == pytest.approx(r["viaje"] * 1.05 + r["alt"] + r["res"] + d["rodaje_kg"], abs=3)


@pytest.mark.parametrize("tipo", sorted(flota.TIPOS))
def test_todo_avion_tiene_una_respuesta_que_se_puede_firmar(tipo):
    """Hasta en el límite del alcance: ahí se dejan asientos vacíos."""
    for nm in (flota.TIPOS[tipo]["min_nm"], 500, flota.TIPOS[tipo]["alcance_nm"]):
        est = _est()
        est["viaje"]["tipo"], est["viaje"]["tramos"][0]["dist_nm"] = tipo, nm
        d = _datos(est)
        r = plan_vuelo.respuesta(d)
        assert plan_vuelo.revisar(d, r)["todo_bien"], (tipo, nm, plan_vuelo.revisar(d, r))
        assert d["pax"] >= len(asientos_de(tipo)) * .3 or nm > 500, (tipo, nm, d["pax"])


def test_dice_que_esta_mal_y_no_arrastra_el_error():
    d = _datos(_est())
    r = plan_vuelo.respuesta(d)
    malo = plan_vuelo.revisar(d, dict(r, impr=900, zfw=70000, res=None))["casillas"]
    assert malo["zfw"]["estado"] == "excede" and "64.300" in malo["zfw"]["texto"]
    assert malo["res"]["estado"] == "falta" and "30 minutos" in malo["res"]["texto"]
    assert malo["viaje"]["estado"] == malo["alt"]["estado"] == malo["impr"]["estado"] == "bien"
    assert malo["tot"]["estado"] == malo["tow"]["estado"] == "falta"        # esperan a la reserva


def test_corregir_una_casilla_no_dana_las_otras():
    """Lo que pasaba: cambiabas el alterno y se ponían rojas otras que ya estaban bien."""
    d = _datos(_est())
    r = plan_vuelo.respuesta(d)
    tuyas = {k: r[k] for k in ("viaje", "alt", "res", "zfw")}
    for k in tuyas:
        mal = plan_vuelo.revisar(d, dict(tuyas, **{k: tuyas[k] * 3}))["casillas"]
        assert [q for q in tuyas if mal[q]["estado"] != "bien"] == [k]
        assert all(mal[q]["estado"] in ("bien", "falta") for q in plan_vuelo.SUMAS)
    x = plan_vuelo.revisar(d, dict(tuyas, viaje=int(r["viaje"] * 1.02)))
    v = x["valores"]
    assert x["todo_bien"] and v["tot"] == pytest.approx(v["viaje"] + v["impr"] + v["alt"] + v["res"] + d["rodaje_kg"], abs=1)


def test_el_alterno_no_es_una_base_militar():
    """Cancún-Medellín daba La Dorada: la base de Palanquero, con pista larga y sin aerolíneas."""
    pq = {"icao": "SKPQ", "name": "German Olano Air Base", "city": "La Dorada", "lat": 5.48361, "lon": -74.6574,
          "type": "medium_airport", "runways": [{"len_m": 3044}], "comercial": False}
    assert "SKPQ" not in {a["icao"] for a in plan_vuelo.candidatos_alterno([pq])}
    assert "SKPQ" in {a["icao"] for a in plan_vuelo.candidatos_alterno([dict(pq, comercial=True)])}
    assert "SKPQ" not in despacho.destinos_respaldo("SKRG", [pq])
    c = plan_vuelo.candidatos_alterno([pq])
    assert plan_vuelo.alterno(AP("SKRG"), "MMUN", "A20N", c, internacional=True)["icao"] == "SKBO"
    assert plan_vuelo.alterno(AP("SKRG"), "SKCG", "A20N", c)["icao"] == "SKPE"
    assert _datos(_est(origen="MMUN", destino="SKRG"))["alterno"]["icao"] == "SKBO"


def test_dice_si_es_mucho_o_poco_y_explica_las_vacias():
    est = _est()
    est["viaje"]["tramos"][0]["dist_nm"] = 167          # el Medellín-Cali donde el usuario puso 33000
    d = _datos(est)
    r = plan_vuelo.respuesta(d)
    dice = lambda **v: plan_vuelo.revisar(d, v)["casillas"]      # noqa: E731
    assert dice(viaje=33000)["viaje"]["texto"].startswith("Muchísimo: unas 35 veces")
    for f, txt in ((1.6, "Es mucho"), (1.1, "Un poco alto"), (.9, "Un poco bajo"), (.7, "Es poco"), (.2, "Poquísimo")):
        assert dice(viaje=r["viaje"] * f)["viaje"]["texto"].startswith(txt), f
    assert dice(zfw=r["zfw"] * 1.02)["zfw"]["texto"].startswith("Un poco alto")
    assert "máximo es 64.300 kg" in dice(zfw=70000)["zfw"]["texto"]
    a = plan_vuelo.ayudas(d)
    assert set(a) == {k for k, _ in plan_vuelo.CASILLAS} and "175 NM" in a["viaje"]
    assert dice()["impr"]["texto"] == a["impr"]


def test_las_cuentas_siguen_desde_tu_numero():
    d = _datos(_est())
    r = plan_vuelo.respuesta(d)
    v = {"viaje": int(r["viaje"] * 1.025)}
    v["impr"] = round(v["viaje"] * .05)
    v["alt"], v["res"] = r["alt"], r["res"]
    v["tot"] = sum(v.values()) + d["rodaje_kg"]
    v["zfw"] = r["zfw"]
    v["tow"] = v["zfw"] + v["tot"] - d["rodaje_kg"]
    v["ldw"] = v["tow"] - v["viaje"]
    assert plan_vuelo.revisar(d, {k: "%d kg" % x for k, x in v.items()})["todo_bien"]


def test_carga_sin_pasajeros():
    est = _est()
    est["viaje"]["tramos"][0]["carga"] = {"nombre": "Flores", "kg": 90000}
    d = _datos(est)
    assert "pax" not in d and 0 < d["carga_kg"] <= d["mzfw"] - d["vacio_kg"]
    assert plan_vuelo.revisar(d, plan_vuelo.respuesta(d))["todo_bien"]


def test_firmar_pide_peso_y_pistas_y_un_cambio_quita_la_firma():
    est = _est()
    d = _datos(est)
    with pytest.raises(plan_vuelo.PlanError, match="el peso y las pistas"):
        plan_vuelo.guardar(est, {"firmar": True}, d)
    antes = copy.deepcopy(est)
    pt = [{"id": "RNG", "lat": 6.1, "lon": -75.4, "ft": 12000, "kt": 250, "tuyo": True}]
    f = plan_vuelo.guardar(est, {"respuesta": True, "pistas": {"salida": "01", "llegada": "12R"}, "puntos": pt,
                                 "crucero": 34000, "firmar": True}, d)
    p = plan_vuelo.del_tramo(plan_vuelo.tramo_actual(f))
    assert est == antes and p["firmado"] and p["con_ayuda"] and p["puntos"] == pt and p["crucero"] == 34000
    assert "firmado" in plan_vuelo.tramo_actual(plan_vuelo.guardar(f, {"crucero": 34000}, d))["plan"]
    assert "firmado" not in plan_vuelo.tramo_actual(plan_vuelo.guardar(f, {"crucero": 33000}, d))["plan"]


@pytest.mark.parametrize("malo", [{"puntos": [{"id": "A"}]}, {"puntos": ["x"]}, {"crucero": 90000}, {"crucero": "x"},
                                  {"puntos": [{"id": "A", "lat": 1, "lon": 1, "ft": 99000, "kt": 200}]},
                                  {"puntos": [{"id": "A", "lat": 1, "lon": float("nan"), "ft": 1000, "kt": 200}]}])
def test_no_guarda_datos_imposibles(malo):
    est = _est()
    with pytest.raises(plan_vuelo.PlanError):
        plan_vuelo.guardar(est, malo, _datos(est))


def test_si_cambia_el_destino_el_plan_viejo_no_vale():
    est = _est()
    f = plan_vuelo.guardar(est, {"respuesta": True}, _datos(est))
    t = plan_vuelo.tramo_actual(f)
    assert plan_vuelo.del_tramo(t)["valores"]
    t["destino"] = "SKBO"
    assert plan_vuelo.del_tramo(t) == {}


def test_al_archivar_compara_solo_con_plan_firmado():
    est = _est()
    vuelo = {"from_icao": "SKRG", "to_icao": "MMUN", "fuel_used_gal": 1635, "aircraft": "Airbus A320 Neo Avianca"}
    assert "plan_contra" not in despacho.al_archivar(est, vuelo)[0]["viaje"]["tramos"][0]
    f = plan_vuelo.guardar(est, {"respuesta": True, "pistas": {"salida": "01", "llegada": "12R"}, "firmar": True}, _datos(est))
    c = despacho.al_archivar(f, vuelo)[0]["viaje"]["tramos"][0]["plan_contra"]
    assert c["gastado_kg"] == 4970 and c["viaje_kg"] == plan_vuelo.respuesta(_datos(est))["viaje"]


def test_la_api_firma_el_papel_guarda_y_rechaza_un_tramo_viejo(cliente):
    assert cliente.get("/api/despacho/plan").get_json()["datos"] is None
    despacho.guardar(_est())
    d = cliente.get("/api/despacho/plan").get_json()
    assert d["ok"] and d["datos"]["alterno"] and d["revision"] is None and d["copiloto"]
    cliente.post("/api/despacho/plan", json={"papel": True})
    assert despacho.cargar()["viaje"]["papel"]["firmado"] is True
    r = cliente.post("/api/despacho/plan", json={"clave": d["clave"], "valores": {"viaje": "1"}}).get_json()
    assert r["revision"]["casillas"]["viaje"]["estado"] == "bajo" and r["plan"]["valores"]["viaje"] == 1
    r = cliente.post("/api/despacho/plan", json={"clave": "otro", "respuesta": True})
    assert r.status_code == 409 and despacho.cargar()["viaje"]["tramos"][0]["plan"]["valores"]["viaje"] == 1
    r = cliente.post("/api/despacho/plan", json={"clave": d["clave"], "firmar": True})
    assert r.status_code == 400 and "te falta" in r.get_json()["motivo"]
    assert cliente.post("/api/despacho/plan", json=[1]).status_code == 400


def test_planear_no_cambia_el_simulador_ni_el_estado(cliente):
    despacho.guardar(_est())
    antes = copy.deepcopy(core.state)
    k = cliente.get("/api/despacho/plan").get_json()["clave"]
    cliente.post("/api/despacho/plan", json={"clave": k, "respuesta": True})
    assert core.state == antes


def test_cambiar_de_pista_no_quita_la_firma():
    """En pleno vuelo el viento cambia: otra pista trae otros puntos, pero el peso es el mismo."""
    est = _est()
    d = _datos(est)
    f = plan_vuelo.guardar(est, {"respuesta": True, "pistas": {"salida": "01", "llegada": "12R"}, "crucero": 34000, "firmar": True}, d)
    pt = [{"id": "FINAL 30L · 20 km", "lat": 21.1, "lon": -86.7, "ft": 3000, "kt": 200, "alt": 4000}]
    p = plan_vuelo.tramo_actual(plan_vuelo.guardar(f, {"pistas": {"llegada": "30L"}, "puntos": pt, "cambio_pista": True}, d))["plan"]
    assert p["firmado"] and p["pista_llegada"] == "30L" and p["puntos"][0]["id"] == "FINAL 30L · 20 km" and p["puntos"][0]["alt"] == 4000
    p = plan_vuelo.tramo_actual(plan_vuelo.guardar(f, {"crucero": 30000, "cambio_pista": True}, d))["plan"]
    assert "firmado" not in p


def test_los_puntos_movidos_a_mano_quedan_marcados():
    p = {"id": "BASE 02", "lat": 3.4, "lon": -76.3, "ft": 6000, "kt": 210}
    assert plan_vuelo._limpiar_puntos([dict(p, mio=True), p])[0]["mio"] is True
    assert "mio" not in plan_vuelo._limpiar_puntos([dict(p, mio=False)])[0]


def test_los_puntos_de_una_carta_se_reconocen_al_reabrir():
    p = {"id": "MRN", "lat": 6.18, "lon": -75.32, "ft": 11000, "kt": 185}
    assert [q.get("proc") for q in plan_vuelo._limpiar_puntos([dict(p, proc="s"), dict(p, proc="l"), dict(p, proc="x"), p])] == ["s", "l", None, None]
