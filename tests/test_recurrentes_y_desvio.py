"""Pasajeros que vuelven a volar contigo y desvío decidido por el capitán (2026-12-22)."""
import copy

import pytest

from server import cabina, despacho, flight_store, pasajeros

TIERRA = {"lat": 6.16, "lon": -75.42, "alt": 7030, "gs": 0, "on_ground": True}


def _vuelo(nombre="Sofía Herrera", **mas):
    v = {"id": 1, "to_icao": "SKCG", "landing_fpm": -150,
         "despacho": {"aerolinea": "avianca", "retraso_min": 0},
         "cabina": {"humor_prom": 90, "manifiesto_muestra": [{"nombre": nombre, "perfil": "frecuente", "pais": "co"}]}}
    v.update(mas)
    return v


@pytest.fixture
def embarcados(monkeypatch):
    cabina.reiniciar()
    monkeypatch.setattr(pasajeros, "PROB_RECURRENTES", 1.0)
    cabina._pasajeros.perfil_vuelo = "carrera"
    cabina._pasajeros.paso(TIERRA, 0.0, "puerta")
    return cabina._pasajeros


def test_vuelve_a_subir_quien_ya_volo_contigo_y_habla_una_vez_por_momento(embarcados):
    p = embarcados
    flight_store.write_history([_vuelo()])
    cabina._traer_recurrentes({"slug": "avianca"}, "puerta")
    (asiento, rec), = p.recurrentes.items()
    assert p.nombres[asiento] == "Sofía Herrera" and rec["ultimo_destino_ciudad"]
    assert p.comentarios == []
    for _ in range(3):
        cabina._traer_recurrentes({"slug": "avianca"}, "rodaje_salida")
    assert [c["clave"] for c in p.comentarios] == ["recurrente_vip"]
    assert rec["ultimo_destino_ciudad"] in p.comentarios[0]["texto"]


@pytest.mark.parametrize("ctx,perfil", [({"slug": "latam"}, "carrera"), ({"slug": None}, "carrera"),
                                        ({"slug": "avianca"}, "casual_hermano")])
def test_no_vuelve_nadie_en_otra_aerolinea_ni_en_modo_hermano(embarcados, ctx, perfil):
    embarcados.perfil_vuelo = perfil
    flight_store.write_history([_vuelo()])
    cabina._traer_recurrentes(ctx, "puerta")
    assert embarcados.recurrentes == {}


def test_los_de_otro_piloto_no_te_conocen(embarcados):
    v = _vuelo()
    v["despacho"]["perfil"] = "otro"
    flight_store.write_history([v])
    cabina._traer_recurrentes({"slug": "avianca"}, "puerta")
    assert embarcados.recurrentes == {}


def test_un_aterrizaje_duro_se_recuerda_y_llega_nervioso(embarcados):
    flight_store.write_history([_vuelo(landing_fpm=-650)])
    cabina._traer_recurrentes({"slug": "avianca"}, "rodaje_salida")
    a = next(iter(embarcados.recurrentes))
    assert embarcados.comentarios[-1]["tono"] == "mal" and embarcados.asientos[a] < 0


def test_cuenta_los_vuelos_que_ya_hizo_contigo():
    recs = pasajeros.extraer_recurrentes([_vuelo(), _vuelo()], "avianca", prob=1.0)
    assert len(recs) == 1 and recs[0]["vuelos_previos"] == 2


def test_en_la_escala_suben_nombres_nuevos_y_el_conocido_llega_hasta_el_despegue(embarcados):
    p = embarcados
    viejos = p.nombres
    p.toco = True
    p.renovar_cabina_para_tramo(60)
    p.paso(TIERRA, 1.0, "llegada")
    assert set(p.nombres) == set(p.asientos) and p.nombres is not viejos
    p.inyectar_recurrentes([{"nombre": "Carlos Vega", "ultimo_destino": "SKCL"}])
    p.nuevo_tramo(renovada=True, t=2.0)
    assert [r["nombre"] for r in p.recurrentes.values()] == ["Carlos Vega"]


# ---- Desvío ----
def _viaje():
    t = [{"vuelo": "AV1", "origen": "SKRG", "destino": "SKCL", "destino_nombre": "Cali", "destino_lat": 3.54,
          "destino_lon": -76.38, "estado": "pendiente"},
         {"vuelo": "AV2", "origen": "SKCL", "destino": "SKRG", "estado": "pendiente"}]
    return {"tramo": 0, "viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tramos": t}}


def test_desviar_y_arrepentirse_deja_el_viaje_como_estaba(cliente):
    cabina.reiniciar()
    antes = _viaje()
    despacho.guardar(copy.deepcopy(antes))
    r = cliente.post("/api/cabina/desviar", json={"icao": "SKPE", "motivo": "clima"}).get_json()
    assert r["ok"] and r["lat"] is not None and despacho.cargar()["viaje"]["tramos"][0]["destino"] == "SKPE"
    r = cliente.post("/api/cabina/desvio_cancelar").get_json()
    assert r["ok"] and r["icao"] == "SKCL" and r["nombre"] == "Cali"
    assert despacho.cargar()["viaje"]["tramos"] == antes["viaje"]["tramos"]
    assert cabina._pasajeros.desvio is None


def test_cancelar_sin_desvio_no_toca_nada(cliente):
    cabina.reiniciar()
    despacho.guardar(_viaje())
    r = cliente.post("/api/cabina/desvio_cancelar")
    assert r.status_code == 400 and despacho.cargar()["viaje"]["tramos"] == _viaje()["viaje"]["tramos"]


def test_sin_emergencia_el_pasajero_no_dice_que_alivio(embarcados):
    c = embarcados.registrar_desvio("SKCL", "SKPE", "Pereira", motivo="combustible")
    assert "por combustible" in c["texto"] and "tranquilidad" not in c["texto"]


def test_tras_aterrizar_en_el_alterno_el_resto_del_dia_no_sale_de_donde_no_estas():
    est = _viaje()
    est["viaje"]["tramos"][0].update(destino="SKPE", destino_original="SKCL", desvio_emergencia=True)
    fin, info = despacho.al_archivar(est, {"from_icao": "SKRG", "to_icao": "SKPE", "flight_min": 40})
    assert info["desviado"] and fin["posicion"] == "SKPE"
    assert fin["viaje"]["tramos"][1]["estado"] == "cancelado" and not despacho.viaje_activo(fin)
