"""El viaje tiene una sola verdad (data/despacho.json) y nadie lo pisa por su cuenta."""
import builtins

import pytest

from server import cabina, core, despacho, perfiles

FLOTA = "Avianca | A20N | Avianca neo\nAvianca | B788 | Avianca 787\nLATAM | A320 | Latam\n"


@pytest.fixture
def flota_lista(datos_temporales):
    (datos_temporales / "flota.txt").write_text(FLOTA, encoding="utf-8")


def _tramo(o, d, estado="pendiente"):
    return {"vuelo": "AV1", "origen": o, "destino": d, "estado": estado}


def _viaje(*tramos, tramo=0):
    return dict(despacho.estado_vacio(), aerolinea="avianca", tramo=tramo, viaje={
        "aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N",
        "modo_jornada": "dia_normal", "tramos": list(tramos)})


def _muestra(o, d, **k):
    return dict({"on_ground": True, "ac_icao": "A20N", "aircraft": "Airbus A320 Avianca",
                 "fplan": {"from_icao": o, "to_icao": d}}, **k)


def _vueltas(muestra, n=4):
    return [cabina.sincronizar_plan_msfs(muestra)[1] for _ in range(n)]


def test_el_plan_del_tramo_ya_volado_no_borra_la_jornada():
    despacho.guardar(_viaje(_tramo("SKRG", "SKCL", "hecho"), _tramo("SKCL", "SKSP"), tramo=1))
    assert set(_vueltas(_muestra("SKRG", "SKCL"))) <= {"sin_cambio", "esperando_debounce"}
    est = despacho.cargar()
    assert est["tramo"] == 1 and len(est["viaje"]["tramos"]) == 2


def test_un_viaje_cancelado_no_vuelve_solo_pero_se_puede_pedir(cliente):
    despacho.guardar(_viaje(_tramo("SKRG", "SKCL")))
    with core.lock:
        core.state.update(_muestra("SKRG", "SKCL"))
    r = cliente.post("/api/despacho/cancelar").get_json()
    assert r["plan_msfs_sugerido"] == {"origen": "SKRG", "destino": "SKCL"}
    _vueltas(_muestra("SKRG", "SKCL"))
    assert despacho.cargar()["viaje"] is None
    r = cliente.post("/api/despacho/usar_plan_msfs", json={}).get_json()
    assert r["ok"] and r["estado"]["viaje"]["tramos"][0]["destino"] == "SKCL"
    assert r["plan_msfs_sugerido"] is None


def test_vuelo_libre_vive_en_el_servidor(cliente):
    with core.lock:
        core.state.update(_muestra("SKRG", "SKCL"))
    assert cliente.post("/api/despacho/vuelo_libre", json={"activo": True}).get_json()["vuelo_libre"] is True
    _vueltas(_muestra("SKRG", "SKCL"))
    assert despacho.cargar()["viaje"] is None
    assert cliente.post("/api/despacho/vuelo_libre", json={"activo": False}).get_json()["vuelo_libre"] is False
    _vueltas(_muestra("SKRG", "SKCL"))
    assert despacho.cargar()["viaje"]["tramos"][0]["destino"] == "SKCL"


def test_una_avioneta_no_hereda_la_aerolinea_anterior():
    despacho.guardar(dict(despacho.estado_vacio(), aerolinea="avianca"))
    _vueltas(_muestra("UUDD", "UKOO", ac_icao="DA62", aircraft="DA62 Asobo"))
    assert despacho.cargar()["viaje"]["aerolinea"] is None


def test_usar_plan_de_msfs_no_se_puede_en_vuelo_ni_sin_plan(cliente):
    with core.lock:
        core.state.update(_muestra("SKRG", "SKCL", on_ground=False))
    assert cliente.post("/api/despacho/usar_plan_msfs", json={}).status_code == 409
    with core.lock:
        core.state.update(on_ground=True, fplan=None)
    assert cliente.post("/api/despacho/usar_plan_msfs", json={}).get_json()["codigo"] == "sin_plan_msfs"


def test_el_bucle_no_pisa_un_viaje_asignado_mientras_tanto(monkeypatch):
    """Otro hilo asigna entre que el bucle arranca y guarda: gana el viaje asignado."""
    real, veces = despacho.cargar, []

    def cargar(ruta=None):
        assert despacho.lock_despacho.locked()      # leer sin candado era la carrera
        veces.append(1)
        return real(ruta)
    monkeypatch.setattr(despacho, "cargar", cargar)
    _vueltas(_muestra("SKRG", "SKCL"), 2)
    assert veces


def test_no_poder_leer_no_es_no_tener_viaje(monkeypatch):
    despacho.guardar(_viaje(_tramo("SKRG", "SKCL")))
    real, fallos = builtins.open, [0]

    def abrir(f, *a, **k):
        if str(f) == despacho.ESTADO_FILE and fallos[0] > 0:
            fallos[0] -= 1
            raise PermissionError("en uso")
        return real(f, *a, **k)
    monkeypatch.setattr(builtins, "open", abrir)
    fallos[0] = 2                                  # fallo pasajero: reintenta
    assert despacho.cargar()["viaje"] is not None
    fallos[0] = 99                                 # sigue fallando: avisa, no inventa vacío
    with pytest.raises(PermissionError):
        despacho.cargar()


@pytest.mark.parametrize("como", ["avianca", "AVA", "AV", "Avianca"])
def test_asignar_acepta_slug_o_icao(cliente, flota_lista, como):
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": como, "posicion": "SKRG"}).get_json()
    assert r["ok"] and r["estado"]["viaje"]["aerolinea"] == "avianca"


def test_asignar_no_cambia_el_avion_en_silencio(cliente, flota_lista):
    pedir = lambda t, **k: cliente.post("/api/despacho/asignar", json=dict(  # noqa: E731
        {"aerolinea": "avianca", "posicion": "SKRG", "tipo": t}, **k)).get_json()
    r = pedir("B738")
    assert r["ok"] is False and r["codigo"] == "avion_no_disponible"
    assert r["tipos_disponibles"] == ["A20N", "B788"] and despacho.cargar()["viaje"] is None
    assert perfiles.activo(perfiles.cargar())["aerolinea"] is None      # tampoco lo contrata
    r = pedir("A320")
    assert r["ok"] and r["estado"]["viaje"]["tipo"] == "A20N" and "neo" in r["aviso"]


def test_asignar_guarda_combustible_y_carga_o_dice_por_que_no(cliente, flota_lista):
    base = {"aerolinea": "avianca", "posicion": "SKRG", "tipo": "A20N"}
    mal = cliente.post("/api/despacho/asignar", json=dict(base, combustible_objetivo_kg=999999)).get_json()
    assert mal["ok"] is False and mal["motivo"] and despacho.cargar()["viaje"] is None
    r = cliente.post("/api/despacho/asignar", json=dict(base, combustible_objetivo_kg=6000, peso_carga_kg=9000))
    t = r.get_json()["estado"]["viaje"]["tramos"][0]
    assert t["combustible_objetivo_kg"] == 6000 and t["peso_carga_kg"] == 9000


def test_la_revision_cambia_solo_al_escribir(cliente):
    a = cliente.get("/api/state").get_json()["despacho_rev"]
    assert cliente.get("/api/state").get_json()["despacho_rev"] == a
    despacho.guardar(despacho.estado_vacio())
    assert cliente.get("/api/state").get_json()["despacho_rev"] != a


def test_otra_ruta_en_msfs_se_ofrece_y_no_borra_el_viaje(cliente):
    despacho.guardar(_viaje(_tramo("SKRG", "SKCL"), _tramo("SKCL", "SKSP")))
    otra = _muestra("SKBO", "SKCG")
    with core.lock:
        core.state.update(otra)
    _vueltas(otra)
    r = cliente.get("/api/despacho").get_json()
    assert len(r["estado"]["viaje"]["tramos"]) == 2
    assert r["plan_msfs_sugerido"] == {"origen": "SKBO", "destino": "SKCG"}
    r = cliente.post("/api/despacho/usar_plan_msfs", json={}).get_json()
    assert [t["destino"] for t in r["estado"]["viaje"]["tramos"]] == ["SKCG"]
    # Ese viaje vino de MSFS: si allá se cambia la ruta, la sigue
    _vueltas(_muestra("SKBO", "SKPE"))
    assert despacho.cargar()["viaje"]["tramos"][0]["destino"] == "SKPE"


def test_otra_ruta_en_msfs_tampoco_cambia_el_viaje_al_despegar():
    # En tierra se respetaba, pero en el aire el destino pasaba a ser el del plan: al aterrizar
    # donde decía el viaje contaba como desvío y cancelaba el resto del día (2026-12-24)
    despacho.guardar(_viaje(_tramo("SKRG", "SKBO"), _tramo("SKBO", "SKCL")))
    for en_tierra in (True, False):
        assert set(_vueltas(_muestra("SKRG", "SKBQ", on_ground=en_tierra))) <= {"sin_cambio", "esperando_debounce"}
    est = despacho.cargar()
    assert est["viaje"]["tramos"][0]["destino"] == "SKBO"
    est, info = despacho.al_archivar(est, {"from_icao": "SKRG", "to_icao": "SKBO", "avion": "Airbus A320 Avianca"})
    assert info["desviado"] is False and est["tramo"] == 1 and est["viaje"]["tramos"][1]["estado"] == "pendiente"


def test_la_revision_avisa_cuando_msfs_carga_otro_plan(cliente):
    rev = lambda: cliente.get("/api/state").get_json()["despacho_rev"]  # noqa: E731
    antes = rev()
    with core.lock:
        core.state.update(_muestra("SKBO", "SKCG"))
    con_plan = rev()
    assert con_plan != antes and rev() == con_plan
