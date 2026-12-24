"""Tipos de viaje (2026-12-21): Aerolínea (lo de siempre), Chárter (destino que elige el
usuario, sin red), Carga (manifiesto, sin pasajeros) y Libre (vuelo_libre, sin viaje)."""
import pytest

from server import cabina, despacho, flota, servicio

from test_despacho import FLOTA_TXT


@pytest.fixture
def mi_flota():
    entradas, _ = flota.leer_texto(FLOTA_TXT)
    return flota.resumen(entradas)


def _asignar(mi_flota, **k):
    return despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", mi_flota, "2026-12-21", 7,
                            hora_sim=8 * 3600, **k)


def test_charter_destino_elegido(mi_flota):
    est = _asignar(mi_flota, tipo_viaje="charter", destino="SKSP")
    v = est["viaje"]
    assert v["tipo_viaje"] == "charter" and len(v["tramos"]) == 1
    assert v["tramos"][0]["destino"] == "SKSP"


def test_charter_sin_destino(mi_flota):
    with pytest.raises(despacho.DespachoError, match="destino"):
        _asignar(mi_flota, tipo_viaje="charter")


@pytest.mark.parametrize("tipos,destino,sale,motivo", [
    (["AT76"], "LEMD", "AT76", "alcance"),            # no llega: sale igual y lo dice
    (["AT76", "A20N"], "LEMD", "A20N", "alcance"),    # de los que no llegan, el que más se acerca
    (["A333"], "SKRG", "A333", "corto"),              # el caso del usuario: un A330 en un vuelo corto
    (["A333", "A20N"], "SKRG", "A20N", None),         # si uno sí cumple, va ese y no hay aviso
])
def test_el_charter_no_tiene_limites(tipos, destino, sale, motivo):
    f = {"avianca": {"nombre": "Avianca", "tipos": {t: ["x"] for t in tipos}}}
    v = despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", f, "2026-12-21", 7, hora_sim=8 * 3600,
                         tipo_viaje="charter", destino=destino)["viaje"]
    assert v["tipo"] == sale and [t["destino"] for t in v["tramos"]] == [destino]
    assert motivo in v["fuera_de_regla"] if motivo else v["fuera_de_regla"] is None


def test_el_charter_no_gasta_el_cambio_del_dia(mi_flota):
    est = dict(_asignar(mi_flota), cambios_usados=despacho.LIMITE_CAMBIOS)
    nuevo = despacho.asignar(est, "avianca", "SKBO", mi_flota, "2026-12-21", 8, hora_sim=8 * 3600,
                             tipo_viaje="charter", destino="SKSP")
    assert nuevo["viaje"]["tipo_viaje"] == "charter" and nuevo["cambios_usados"] == despacho.LIMITE_CAMBIOS


def test_carga_sin_pasajeros(mi_flota):
    est = _asignar(mi_flota, tipo_viaje="carga")
    v = est["viaje"]
    assert v["tipo_viaje"] == "carga"
    assert all(t.get("carga") and t["carga"]["kg"] > 0 for t in v["tramos"])
    muestra = {"on_ground": True, "lat": 4.70, "lon": -74.14, "local_time": 36000,
               "ac_icao": v["tipo"], "aircraft": v.get("librea") or "Avianca"}
    assert cabina.contexto(muestra, est)["estilo"] == "carga"


def test_tipo_desconocido_y_libre(mi_flota):
    with pytest.raises(despacho.DespachoError):
        _asignar(mi_flota, tipo_viaje="tren")
    with pytest.raises(despacho.DespachoError, match="libre"):
        _asignar(mi_flota, tipo_viaje="libre")


def test_libre_no_cuenta():
    historial = [{"id": 1, "from": "SKBO", "to": "SKRG", "duracion_min": 50}]
    assert servicio.hoja(historial)["totales"]["vuelos"] == 0


def test_api_asignar_pasa_el_tipo(cliente, monkeypatch):
    visto = {}

    def falso(est, *a, **k):
        visto.update(k)
        raise despacho.DespachoError("prueba")
    monkeypatch.setattr(despacho, "asignar", falso)
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": "avianca", "posicion": "SKBO",
                                                    "tipo_viaje": "charter", "destino": "SKSP"})
    assert r.get_json()["ok"] is False and visto.get("tipo_viaje") == "charter"


def test_charter_con_otra_aerolinea_sin_tocar_el_contrato(cliente, mi_flota, monkeypatch):
    from server import perfiles
    monkeypatch.setattr(despacho, "flota_actual", lambda: (mi_flota, [], True))
    perfiles.guardar(perfiles.contratar_si_libre(perfiles.cargar(None, "2026-12-01"), "avianca", "Avianca", "2026-12-01"))

    def pedir(tipo):
        return cliente.post("/api/despacho/asignar", json={"aerolinea": "latam", "posicion": "SKBO", "destino": "SKRG",
                                                           "tipo_viaje": tipo}).get_json()

    def empleo():
        return perfiles.activo(perfiles.cargar(None, "2026-12-01"))["aerolinea"]
    assert pedir("aerolinea")["codigo"] == "otra_aerolinea"
    r = pedir("charter")
    assert r["ok"] and r["estado"]["viaje"]["aerolinea"] == "latam" and empleo() == "avianca"
    assert [t["destino"] for t in r["estado"]["viaje"]["tramos"]] == ["SKRG"]
    cliente.post("/api/despacho/cancelar", json={})
    assert empleo() == "avianca"        # cancelar un chárter no te deja sin empleo


def _a_medias(mi_flota):
    """Día de aerolínea con el primer tramo volado y otros por volar."""
    est = next(e for e in (despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", mi_flota, "2026-12-21", s,
                                            hora_sim=8 * 3600, alcance="nacional") for s in range(1, 50))
               if len(e["viaje"]["tramos"]) >= 3)
    t = est["viaje"]["tramos"][0]
    est, info = despacho.al_archivar(est, {"from_icao": t["origen"], "to_icao": t["destino"], "avion": "Avianca"})
    assert info and est["tramo"] == 1
    return est


def test_pausar_volar_un_charter_y_seguir_donde_iba(mi_flota):
    est = _a_medias(mi_flota)
    toca = est["viaje"]["tramos"][1]
    p = despacho.pausar(est)
    assert p["viaje"] is None and p["pausado"]["tramo"] == 1
    p = despacho.asignar(p, "avianca", "SKBO", mi_flota, "2026-12-21", 3, hora_sim=50000, tipo_viaje="charter", destino="SKCL")
    with pytest.raises(despacho.DespachoError):
        despacho.retomar(p)             # primero el chárter
    p, info = despacho.al_archivar(p, {"from_icao": "SKBO", "to_icao": "SKCL", "avion": "Avianca"})
    assert info["tramo"] == "1/1" and p["pausado"]
    r = despacho.retomar(p, hora_sim=60000)
    assert r["tramo"] == 1 and r["posicion"] == toca["origen"] and "pausado" not in r
    t = r["viaje"]["tramos"][1]
    assert (t["origen"], t["destino"]) == (toca["origen"], toca["destino"])
    assert t["std"] == 60600 and (t["sta"] - t["std"]) % 86400 == t["bloque_min"] * 60      # sale en 10 min


def test_pedir_un_charter_a_medias_no_borra_el_dia(mi_flota):
    est = _a_medias(mi_flota)
    n = despacho.asignar(est, "avianca", "SKBO", mi_flota, "2026-12-21", 3, tipo_viaje="charter", destino="SKCL")
    assert n["pausado"]["viaje"] == est["viaje"]
    # y otro viaje de aerolínea sí lo reemplaza, gastando el cambio
    m = despacho.asignar(despacho.pausar(est), "avianca", "SKBO", mi_flota, "2026-12-21", 4)
    assert "pausado" not in m and m["cambios_usados"] == 1


def _dos_en_pausa(mi_flota):
    """El día de aerolínea en pausa y, encima, un vuelo de carga también en pausa."""
    dia = _a_medias(mi_flota)
    est = despacho.asignar(despacho.pausar(dia), "avianca", "SKBO", mi_flota, "2026-12-21", 5, hora_sim=50000, tipo_viaje="carga")
    return dia, est, despacho.pausar(est)


def test_pausar_un_segundo_viaje_no_borra_el_primero(mi_flota):
    dia, carga, p = _dos_en_pausa(mi_flota)
    assert p["viaje"] is None and [x["viaje"] for x in despacho.pausados(p)] == [carga["viaje"], dia["viaje"]]
    r = despacho.retomar(p)             # vuelve el último, y el otro sigue esperando
    assert r["viaje"]["tipo_viaje"] == "carga" and [x["viaje"] for x in despacho.pausados(r)] == [dia["viaje"]]
    r = despacho.retomar(despacho.cancelar(r))
    assert r["tramo"] == 1 and despacho.clave_viaje(r) == despacho.clave_viaje(dia) and "pausado" not in r


def test_se_puede_seguir_cualquiera_de_los_que_estan_en_pausa(mi_flota):
    dia, carga, p = _dos_en_pausa(mi_flota)
    r = despacho.retomar(p, cual=1)
    assert despacho.clave_viaje(r) == despacho.clave_viaje(dia) and r["tramo"] == 1
    assert [x["viaje"] for x in despacho.pausados(r)] == [carga["viaje"]]
    for malo in (2, -1):
        with pytest.raises(despacho.DespachoError):
            despacho.retomar(p, cual=malo)


def test_otro_dia_de_aerolinea_reemplaza_solo_el_dia_de_aerolinea(mi_flota):
    dia, carga, p = _dos_en_pausa(mi_flota)
    n = despacho.asignar(p, "avianca", "SKBO", mi_flota, "2026-12-21", 4)
    assert [x["viaje"] for x in despacho.pausados(n)] == [carga["viaje"]] and n["cambios_usados"] == 1
    # con solo la carga en pausa no se reemplaza nada: no gasta el cambio del día
    solo = despacho.pausar(despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", mi_flota, "2026-12-21", 5, tipo_viaje="carga"))
    n = despacho.asignar(solo, "avianca", "SKBO", mi_flota, "2026-12-21", 4)
    assert despacho.pausados(n) and n["cambios_usados"] == 0


def test_con_dos_en_pausa_el_plan_de_msfs_no_revive_ninguno(mi_flota):
    dia, carga, p = _dos_en_pausa(mi_flota)
    p.pop("planes_descartados", None)
    for t in (dia["viaje"]["tramos"][0], dia["viaje"]["tramos"][1], carga["viaje"]["tramos"][0]):
        assert despacho.sincronizar_msfs_auto(p, {"from_icao": t["origen"], "to_icao": t["destino"]}, {"on_ground": True})[1] == "sin_cambio"


def test_en_pausa_el_plan_de_msfs_no_revive_lo_volado_ni_lo_pendiente(mi_flota):
    est = despacho.pausar(_a_medias(mi_flota))
    for t in est["pausado"]["viaje"]["tramos"][:2]:
        plan = {"from_icao": t["origen"], "to_icao": t["destino"]}
        assert despacho.sincronizar_msfs_auto(est, plan, {"on_ground": True})[1] == "sin_cambio"


def test_api_pausa(cliente, mi_flota):
    from server import core
    est = _a_medias(mi_flota)
    despacho.guardar(est)
    r = cliente.post("/api/despacho/pausa", json={"seguir": False}).get_json()
    assert r["estado"]["viaje"] is None and r["estado"]["pausado"]
    assert cliente.post("/api/despacho/pausa", json={"seguir": False}).status_code == 409
    assert cliente.post("/api/despacho/pausa", json={"seguir": True, "cual": 7}).status_code == 409
    assert cliente.post("/api/despacho/pausa", json={"seguir": True, "cual": "x"}).get_json()["estado"]["tramo"] == 1
    core.state["on_ground"] = False
    try:
        assert cliente.post("/api/despacho/pausa", json={"seguir": False}).status_code == 409
    finally:
        core.state["on_ground"] = None
