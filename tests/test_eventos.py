"""Eventos especiales (server/eventos.py): entrega de un avión nuevo, inaugural..."""
import pytest

import app as appmod
from server import cabina, cargar_avion, despacho, especiales, eventos, flota, imprevistos, pasajeros, perfiles, piloto, plan_vuelo

FLOTA = {"avianca": {"nombre": "Avianca", "tipos": {"A339": ["Headwind A330-900 Avianca"], "A20N": ["x"], "B788": ["y"]}},
         "clic": {"nombre": "Clic", "tipos": {"AT76": ["z"]}}}
MUESTRA = {"on_ground": True, "lat": 43.63, "lon": 1.36, "alt": 499, "gs": 0, "local_time": 36000, "ac_icao": "A339",
           "aircraft": "Headwind A330-900 Avianca", "carga_util_lb": 60000}


def _pedir(clave="entrega", slug="avianca", origen="LFBO", destino="SKBO", tipo=None, est=None, **k):
    f = dict(FLOTA, **{slug: dict(FLOTA[slug], tipos={tipo: ["x"]})}) if tipo else FLOTA
    return despacho.asignar(est or despacho.estado_vacio(), slug, origen, f, "2026-12-31", 7, hora_sim=10 * 3600,
                            destino=destino, tipo_viaje="evento", evento=dict(k, clave=clave))


def test_la_entrega_del_a330_va_directa_vacia_y_con_su_numero():
    v = _pedir(vuelo="900", nivel="350")["viaje"]
    t, = v["tramos"]
    assert (v["tipo"], t["vuelo"], t["origen"], t["destino"]) == ("A339", "AV 900", "LFBO", "SKBO")
    assert t["pax_evento"] == 0 and t["carga"]["kg"] == 1000 and t["origen_nombre"] == "Toulouse"
    assert 4400 < t["dist_nm"] < 4800 and t["crucero_ft"] == 35000
    assert [ft for _, ft in t["escalones"]] == [37000, 39000] and v["fuera_de_regla"] is None


def test_un_avion_que_no_llega_para_en_el_camino():
    v = _pedir(tipo="A20N")["viaje"]
    ts = v["tramos"]
    assert len(ts) > 1 and ts[0]["origen"] == "LFBO" and ts[-1]["destino"] == "SKBO"
    assert all(a["destino"] == b["origen"] for a, b in zip(ts, ts[1:]))
    assert all(t["dist_nm"] <= flota.TIPOS["A20N"]["alcance_nm"] for t in ts)
    assert [t["vuelo"] for t in ts] == ["AV %d" % (900 + i) for i in range(len(ts))]
    assert all(b["std"] == despacho._redondear5(a["sta"] + 40 * 60) % 86400 for a, b in zip(ts, ts[1:]))
    assert v["escalas_tecnicas"] and v["fuera_de_regla"] is None


@pytest.mark.parametrize("clave", sorted(eventos.CATALOGO))
def test_cada_evento_se_puede_volar_con_y_sin_gente(clave):
    e = eventos.CATALOGO[clave]
    for pax in (None, 0, 30):
        est = _pedir(clave, origen="SKBO", destino="LEMD", pasajeros=pax)
        t = est["viaje"]["tramos"][0]
        assert 0 <= t["pax_evento"] <= eventos.asientos(est["viaje"]["tipo"], "avianca")
        ctx = cabina.contexto(MUESTRA, est)
        assert (ctx["estilo"] == "carga") is (t["pax_evento"] == 0)
        d = plan_vuelo.datos(est, despacho.aeropuerto, [])
        assert d["carga_kg"] == t["pax_evento"] * plan_vuelo.KG_PAX + (t["carga"] or {"kg": 0})["kg"]
        assert cargar_avion.pedido(est, d) is None      # sin firmar no hay nada que cargar
    assert set(e["gente"]["mezcla"]) <= set(pasajeros.PERSONALIDADES)
    for idioma in ("es", "en"):
        assert all(eventos.dice_copiloto(clave, m, idioma) for m in eventos.MOMENTOS)


def test_lo_que_no_puede_ser_se_dice():
    for k, texto in ((dict(clave="tren"), "desconocido"), (dict(destino=""), "a dónde"), (dict(destino="LFBO"), "igual"),
                     (dict(destino="ZZZZ"), "ZZZZ"), (dict(carga_t="90"), "No caben"), (dict(nivel="900"), "nivel"), (dict(pasajeros="-3"), "menos")):
        with pytest.raises(despacho.DespachoError, match=texto):
            _pedir(**k)
    assert _pedir(pasajeros="9999")["viaje"]["tramos"][0]["pax_evento"] == eventos.asientos("A339", "avianca")
    assert _pedir(pasajeros="hola", vuelo="x", nivel="")["viaje"]["tramos"][0]["vuelo"] == "AV 900"


def test_vacio_no_sienta_a_nadie_en_el_avion():
    est = _pedir()
    d = plan_vuelo.datos(est, despacho.aeropuerto, [])
    est = plan_vuelo.guardar(est, {"respuesta": True, "pistas": {"salida": "32L", "llegada": "14L"}, "firmar": True}, d)
    p = cargar_avion.pedido(est, d)
    assert p["pax"] == 0 and p["carga_kg"] == 1000


def test_sin_gente_no_hay_anuncios_y_habla_el_copiloto(monkeypatch):
    cabina.reiniciar()
    cabina._evento_dicho.clear()
    est = _pedir()
    fase = [{"evento": "fase", "fase": "rodaje_salida"}]
    ctx = cabina.contexto(MUESTRA, est)
    assert cabina.vuelo_especial(MUESTRA, est, ctx) is None and eventos.tarjeta(est)["titulo"] == "Recién salido de fábrica"
    assert cabina._dice_el_copiloto(fase, est, ctx) == ["evento_entrega_salida"]
    assert cabina._dice_el_copiloto(fase, est, ctx) == []             # una vez
    a = cabina._agregar("evento_entrega_salida", ctx, 0.0)
    assert a["quien"] == "copiloto" and a["texto"] and cabina.armar("embarque", ctx) is None
    # En las escalas no repite; la llegada es la del último tramo
    est = _pedir(tipo="A20N", vuelo=100)
    assert cabina._dice_el_copiloto([{"evento": "fase", "fase": "llegada"}], est, ctx) == []
    cabina.reiniciar()


def test_con_gente_van_los_que_pediste_y_comentan_lo_suyo():
    cabina.reiniciar()
    cabina._pasajeros.perfil_vuelo = "carrera"
    est = _pedir("equipo", origen="SKBO", destino="LEMD", tipo="A339")
    m = dict(MUESTRA, lat=4.70, lon=-74.14, alt=8361)
    for t in range(200):
        cabina.procesar(m, float(t), est)
    p = cabina._pasajeros
    assert len(p.asientos) == 52 and p.especial["clave"] == "evento_equipo"
    assert "especial_evento_equipo" in [a["clave"] for a in cabina.cabina["anuncios"]]
    r = p.calcular_contabilidad_turnaround(destino_siguiente="LEMD", misma_gente=True)
    assert r["pasajeros_desembarcan"] == r["pasajeros_embarcan_nuevos"] == 0 and r["total_manifiesto_siguiente"] == 52
    cabina.reiniciar()


def test_es_por_fuera_como_el_charter_pero_se_puede_pausar():
    dia = despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", FLOTA, "2026-12-31", 3, hora_sim=36000)
    dia["cambios_usados"] = despacho.LIMITE_CAMBIOS
    est = _pedir(est=dia)
    assert est["cambios_usados"] == despacho.LIMITE_CAMBIOS and est["pausado"]["viaje"] == dia["viaje"]
    p = despacho.pausar(est)
    assert [x["viaje"].get("evento") for x in despacho.pausados(p)] == ["entrega", None]
    assert imprevistos.proponer(dict(est, tramo=0), "2026-12-31", forzar="cambio_destino").get("imprevisto") is None


def test_queda_en_el_historial():
    est, info = despacho.al_archivar(_pedir(), {"from_icao": "LFBO", "to_icao": "SKBO", "avion": "Headwind A330-900 Avianca"})
    assert info["evento"] == "Recién salido de fábrica" and est["posicion"] == "SKBO" and not despacho.viaje_activo(est)


def test_por_la_pagina(cliente, monkeypatch):
    monkeypatch.setattr(despacho, "flota_actual", lambda: (FLOTA, [], True))
    perfiles.guardar(perfiles.contratar_si_libre(perfiles.cargar(None, "2026-12-01"), "clic", "Clic", "2026-12-01"))
    x = cliente.get("/api/despacho").get_json()["eventos"]
    assert x["fabricas"]["A339"]["icao"] == "LFBO" and x["bases"]["avianca"] == "SKBO" and len(x["lista"]) == 7
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": "avianca", "tipo": "A339", "posicion": "LFBO", "destino": "SKBO",
                                                    "tipo_viaje": "evento", "evento": {"clave": "entrega", "nivel": 350}}).get_json()
    assert r["ok"] and r["estado"]["viaje"]["evento"] == "entrega" and r["especial"]["titulo"] == "Recién salido de fábrica"
    assert perfiles.activo(perfiles.cargar(None, "2026-12-01"))["aerolinea"] == "clic"      # el contrato no se toca
    assert cliente.get("/api/despacho/plan").get_json()["plan"]["crucero"] == 35000
    assert appmod._escalones("SKBO") and appmod._escalones("SKRG") == []
    cliente.post("/api/despacho/cancelar", json={})
    assert perfiles.activo(perfiles.cargar(None, "2026-12-01"))["aerolinea"] == "clic"
    assert cliente.post("/api/despacho/asignar", json={"aerolinea": "avianca", "posicion": "LFBO", "destino": "SKBO",
                                                       "tipo_viaje": "evento", "evento": "x"}).get_json()["ok"] is False


def test_sube_por_escalones_solo_en_crucero():
    def guia(lon, alt):
        pts = piloto.limpiar([{"lat": 0, "lon": x, "ft": 35000} for x in (30, 60) if x > lon] + [{"lat": 0, "lon": 70}])
        h = {"lat": 0.0, "lon": float(lon), "alt": float(alt), "gs": 460.0, "vs": 0.0, "heading": 90.0}
        g = piloto.Guia(pts, 35000.0, h)
        g.escalones = [(3000, 37000), (1500, 39000)]
        g.p[-1]["elev"] = 0.0
        v = g.vertical(h)
        return v and v["alt"], g.aviso
    assert guia(0, 35000) == (None, None)                    # faltan 4.200 millas
    alt, aviso = guia(25, 35000)                             # 2.700
    assert alt == 37000 and "más livianos" in aviso
    assert guia(25, 37000) == (None, None)
    assert guia(50, 35000)[0] == 37000                       # 1.200: de a un escalón
    assert guia(50, 37000)[0] == 39000
    assert guia(50, 20000) == (35000, None)                  # todavía subiendo


def test_la_gente_de_los_eventos_no_le_toca_a_un_vuelo_normal():
    normales = {k for k in especiales.CATALOGO if not k.startswith("evento_")}
    vistos = {(especiales.del_vuelo("s|%d" % i, 200, True, "LEMD", "Madrid", {"a", "b", "c"}) or {}).get("clave") for i in range(800)}
    assert vistos - {None} <= normales
