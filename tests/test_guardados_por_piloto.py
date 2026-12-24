"""Guardados de jornada: de cada piloto, sin pisarse, y sobreviven a la vuelta del bucle."""
import json
import os

import pytest

from server import cabina, core, despacho, perfiles, permanencia, servicio


def _est(**k):
    tramos = [{"vuelo": "AV1", "origen": "SKRG", "destino": "SKCL", "nm": 170, "dist_nm": 170, "estado": "pendiente",
               "std": 36000, "sta": 40000},
              {"vuelo": "AV2", "origen": "SKCL", "destino": "SKSP", "nm": 600, "dist_nm": 600, "estado": "pendiente",
               "std": 43000, "sta": 50000}]
    est = dict(despacho.estado_vacio(), aerolinea="avianca", viaje={
        "aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N",
        "modo_jornada": "dia_normal", "tramos": tramos}, **k)
    despacho.guardar(est)
    return est


def _sim(**k):
    return dict({"connected": True, "lat": 6.1645, "lon": -75.4231, "alt": 7000, "agl": 0, "gs": 0, "vs": 0,
                 "on_ground": True, "parking_brake": True, "ac_icao": "A20N", "local_time": 36000.0}, **k)


@pytest.fixture
def dos_pilotos():
    datos = perfiles.cargar(None, "2026-12-01")
    perfiles.guardar(perfiles.crear(datos, "Otro", "2026-12-01")[0])


def _elegir(cliente, pid):
    assert cliente.post("/api/perfiles/elegir", json={"id": pid}).get_json()["ok"]


def _ids(cliente):
    return [s["slot_id"] for s in cliente.get("/api/jornada/saves?perfil=carrera").get_json()["slots"]]


def test_cada_piloto_ve_solo_sus_guardados(cliente, dos_pilotos):
    _est()
    assert cliente.post("/api/jornada/guardar", json={"perfil": "carrera"}).get_json()["ok"]
    # Los del primer piloto quedan donde siempre: los guardados viejos no se mueven
    assert os.path.exists(os.path.join(permanencia.SAVES_DIR, "carrera", "slot_1.json"))
    _elegir(cliente, "p2")
    assert _ids(cliente) == []
    assert cliente.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1}).status_code == 404
    assert despacho.cargar()["viaje"] is None
    _elegir(cliente, "p1")
    assert _ids(cliente) == [1]


def test_un_piloto_nuevo_no_hereda_los_guardados_de_uno_borrado(cliente, dos_pilotos):
    _elegir(cliente, "p2")
    _est()
    cliente.post("/api/jornada/guardar", json={"perfil": "carrera"})
    _elegir(cliente, "p1")
    assert cliente.post("/api/perfiles/borrar", json={"id": "p2"}).get_json()["ok"]
    nuevo = cliente.post("/api/perfiles/crear", json={"nombre": "Nuevo"}).get_json()["perfiles"][-1]["id"]
    _elegir(cliente, nuevo)
    assert _ids(cliente) == []
    assert len(os.listdir(os.path.join(permanencia.SAVES_DIR, "pilotos"))) == 1     # apartados, no borrados


def test_lo_cargado_sobrevive_a_la_vuelta_del_bucle(cliente):
    est = _est()
    p = cabina._pasajeros
    p.humor, p.nivel_fatiga, p.numero_tramo = 88.0, 0.6, 2
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=est)
    cabina.reiniciar()
    with core.lock:
        core.state.update(_sim())
    assert cliente.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1}).get_json()["ok"]
    for t in range(3):
        cabina.procesar(_sim(), 1000.0 + t, despacho.cargar())
    assert cabina.cabina["fase"] == "puerta"
    assert round(p.humor) == 88 and p.nivel_fatiga == 0.6 and p.numero_tramo == 2


def test_no_se_carga_en_pleno_vuelo(cliente):
    est = _est()
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=est)
    with core.lock:
        core.state.update(_sim(on_ground=False, gs=300))
    r = cliente.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1})
    assert r.status_code == 409 and r.get_json()["codigo"] == "vuelo_en_curso"
    r = cliente.post("/api/jornada/cargar", json={"perfil": "carrera", "slot_id": 1, "solo_lectura": True})
    assert r.status_code == 200


def test_cargar_no_borra_lo_volado_despues_ni_devuelve_el_cambio_del_dia():
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=_est())
    despacho.guardar(dict(despacho.cargar(), completados=[{"id": 7}], cambios_usados=1, dia="2026-12-20"))
    assert permanencia.cargar_slot(1, perfil="carrera")["ok"]
    est = despacho.cargar()
    assert est["completados"] == [{"id": 7}] and est["cambios_usados"] == 1 and est["viaje"]


def _otro_viaje(orig="SKCL", dest="SKSP", vuelo="AV77"):
    est = _est()
    v = json.loads(json.dumps(est["viaje"]))
    v["tramos"] = v["tramos"][:1]
    v["tramos"][0].update(origen=orig, destino=dest, vuelo=vuelo)
    return v


def test_cargar_un_guardado_no_borra_el_viaje_en_pausa():
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=_est())
    pausa = {"viaje": _otro_viaje(), "tramo": 0, "aerolinea": "avianca"}
    despacho.guardar(dict(despacho.estado_vacio(), piloto="p1", pausado=pausa))
    assert permanencia.cargar_slot(1, perfil="carrera")["ok"]
    est = despacho.cargar()
    assert est["pausado"] == pausa and est["piloto"] == "p1" and despacho.clave_viaje(est) == despacho.clave_viaje(_est())


def test_cargar_el_mismo_viaje_que_esta_en_pausa_no_lo_deja_dos_veces():
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=_est())
    despacho.guardar(despacho.pausar(_est()))
    assert permanencia.cargar_slot(1, perfil="carrera")["ok"]
    assert "pausado" not in despacho.cargar()


def test_un_guardado_viejo_no_revive_lo_que_estaba_en_pausa_ni_borra_lo_que_seguiste():
    # guardado: un vuelo con el día de aerolínea en pausa, en el tramo 0
    dia = _est()
    guardado = dict(despacho.pausar(dia), viaje=_otro_viaje(), tramo=0)
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=guardado)
    # después seguiste ese día y vas por el tramo 1: al cargar, queda en pausa por donde va hoy
    despacho.guardar(_est(tramo=1))
    assert permanencia.cargar_slot(1, perfil="carrera")["ok"]
    est = despacho.cargar()
    assert est["viaje"]["tramos"][0]["vuelo"] == "AV77" and est["pausado"]["tramo"] == 1 and "antes" not in est["pausado"]
    # y si ese día ya se terminó, no vuelve
    despacho.guardar(despacho.estado_vacio())
    assert permanencia.cargar_slot(1, perfil="carrera")["ok"]
    assert "pausado" not in despacho.cargar()


def test_cargar_corre_los_horarios_lo_que_paso_en_el_sim():
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=_est(tramo=1))
    assert permanencia.cargar_slot(1, perfil="carrera", hora_sim=39600.0)["ok"]     # una hora después
    t1, t2 = despacho.cargar()["viaje"]["tramos"]
    assert (t1["std"], t2["std"], t2["sta"]) == (36000, 46600, 53600)


def test_combustible_calculado_no_vuelve_como_fijado_a_mano():
    est = _est()
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(fuel_gal=900), est_despacho=est)
    assert permanencia.cargar_slot(1, perfil="carrera")["ok"]
    assert cabina.obtener_turnaround(_sim(fuel_gal=900))["combustible"]["estimado"] is True


def test_guardado_de_otra_aerolinea_no_se_carga_en_carrera():
    permanencia.guardar_slot(perfil="carrera", slot_id=1, estado_sim=_sim(), est_despacho=_est())
    perfiles.guardar(perfiles.contratar_si_libre(perfiles.cargar(None, "2026-12-01"), "latam", "LATAM", "2026-12-01"))
    r = permanencia.cargar_slot(1, perfil="carrera")
    assert r["ok"] is False and r["codigo"] == "otra_aerolinea"


def test_cinco_manuales_no_se_pisan(cliente):
    est = _est()
    for i in range(1, 6):
        permanencia.guardar_slot(perfil="carrera", slot_id=i, etiqueta="M%d" % i, estado_sim=_sim(), est_despacho=est)
    auto = permanencia.guardar_slot(perfil="carrera", es_autosave=True, estado_sim=_sim(), est_despacho=est)
    assert auto["ok"] is False
    r = cliente.post("/api/jornada/guardar", json={"perfil": "carrera"})
    assert r.status_code == 409 and r.get_json()["codigo"] == "slots_llenos"
    assert [s["etiqueta"] for s in permanencia.listar_slots("carrera")["slots"]] == ["M1", "M2", "M3", "M4", "M5"]


def test_autoguardado_al_volver_al_menu_sin_ipad_y_en_un_solo_slot():
    """La secuencia real que ve el bucle: volando, y MSFS vuelve al menú (posición casi 0,0)."""
    est = _est()
    paso = lambda t, **k: permanencia.actualizar_permanencia(_sim(**k), ahora_mono=t, est_despacho=est)  # noqa: E731
    for base in (0.0, 1000.0):
        assert paso(base)["estado"] == "en_vuelo"
        assert paso(base + 1, pausado=True)["estado"] == "pausa_sim"
        assert paso(base + 2)["estado"] == "en_vuelo"
        assert paso(base + 3, lat=0.0004, lon=0.01)["estado"] == "desconectado_tolerancia"
        assert paso(base + 30, lat=0.0004, lon=0.01)["autosave"]["ok"] is True
    assert len(permanencia.listar_slots("carrera")["slots"]) == 1


def test_la_pagina_no_puede_inventar_el_estado_del_simulador(cliente):
    permanencia.actualizar_permanencia(_sim(), ahora_mono=1.0)
    r = cliente.post("/api/jornada/permanencia", json={
        "estado_sim": {"connected": True, "in_menu": True}, "editado_en_menu": True, "campos_editados": ["origen"]})
    p = r.get_json()["permanencia"]
    assert p["estado"] == "en_vuelo" and p["editado_en_menu"] is True and p["campos_editados"] == ["origen"]


def test_cerrar_msfs_guarda_la_jornada_pendiente():
    assert permanencia.guardar_al_cerrar(_sim()) is None
    _est()
    assert permanencia.guardar_al_cerrar(_sim())["ok"] is True


def test_un_vuelo_casual_no_suma_horas_de_carrera():
    v = {"end_time": 1, "flight_min": 60, "despacho": {"aerolinea": "avianca", "perfil": "p1"}}
    hist = [v, dict(v, end_time=2, perfil_vuelo="casual_hermano")]
    assert servicio.hoja(hist, perfil="p1", primero="p1")["totales"]["vuelos"] == 1
