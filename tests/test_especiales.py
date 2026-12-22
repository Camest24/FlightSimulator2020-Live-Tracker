"""Vuelos especiales (server/especiales.py): Navidad, hinchas y primer vuelo a un destino."""
import pytest

import app as appmod
from server import cabina, despacho, especiales, flight_store

SEMILLAS = ["2026-12-22|%d|0" % i for i in range(3000)]
VISTOS = {"SKBO", "SKRG", "SKCL"}
TIERRA = {"lat": 6.16, "lon": -75.42, "alt": 7030, "gs": 0, "on_ground": True, "local_time": 36000,
          "aircraft": "Airbus A320 Neo Avianca", "ac_icao": "A20N", "zulu_dia": 356}


def _del(semilla="x", dia=200, nacional=False, destino="SKBO", vistos=VISTOS):
    e = especiales.del_vuelo(semilla, dia, nacional, destino, "Ciudad", vistos)
    return e and e["clave"]


@pytest.mark.parametrize("dia,si", [(349, False), (350, True), (366, True), (1, True), (6, True), (7, False), (0, False), (None, False)])
def test_fechas_de_navidad(dia, si):
    assert especiales.es_navidad(dia) is si
    assert (_del(dia=dia) == "navidad") is si


def test_hinchas_uno_de_cuarenta_y_solo_en_nacionales():
    n = sum(_del(s, nacional=True) == "hinchas" for s in SEMILLAS)
    assert 0.7 * len(SEMILLAS) / 40 < n < 1.3 * len(SEMILLAS) / 40
    assert not any(_del(s) for s in SEMILLAS[:300])


def test_primer_vuelo_necesita_un_pasaporte_con_sellos():
    assert _del(destino="LEMD") == "primer_vuelo"
    assert _del(destino="LEMD", vistos={"SKBO"}) is None and _del(destino=None) is None
    # En fiestas salen los dos
    assert {_del(s, dia=360, destino="LEMD") for s in SEMILLAS[:50]} == {"navidad", "primer_vuelo"}


def test_el_mismo_tramo_da_siempre_lo_mismo():
    assert [_del(s, nacional=True) for s in SEMILLAS[:200]] == [_del(s, nacional=True) for s in SEMILLAS[:200]]


def test_frases_sin_destino_no_quedan_a_medias():
    for clave in especiales.CATALOGO:
        assert set(especiales.CATALOGO[clave]["mezcla"]) <= set(cabina.pasajeros.PERSONALIDADES)
        for momento in especiales.MOMENTOS:
            for idioma in ("es", "en"):
                assert especiales.frases(especiales.armar(clave, "Cali"), momento, idioma)
                assert not any("{" in t for t in especiales.frases(especiales.armar(clave), momento, idioma))


def _viaje(**mas):
    t = {"vuelo": "AV 1", "origen": "SKRG", "origen_nombre": "Rionegro", "destino": "SKBO", "destino_nombre": "Bogotá",
         "std": 36000, "sta": 40000, "dist_nm": 120, "bloque_min": 50, "estado": "pendiente"}
    return dict(despacho.estado_vacio(), dia="2026-12-22", tramo=0, viaje=dict(
        {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N", "tipo_nombre": "A320neo",
         "tipo_viaje": "aerolinea", "tramos": [t, dict(t, vuelo="AV 2", origen="SKBO", destino="SKRG")]}, **mas))


@pytest.fixture
def cab():
    cabina.reiniciar()
    cabina._pasajeros.perfil_vuelo = "carrera"
    yield cabina
    cabina.reiniciar()


def test_nunca_en_carga_ni_modo_hermano_ni_sin_viaje(cab):
    assert cab.vuelo_especial(TIERRA, _viaje())
    assert cab.vuelo_especial(TIERRA, _viaje(tipo_viaje="carga")) is None
    assert cab.vuelo_especial(TIERRA, despacho.estado_vacio()) is None
    assert cab.vuelo_especial(dict(TIERRA, aircraft="Boeing 747-8F Cargolux", ac_icao="B748"), _viaje()) is None
    cab._pasajeros.perfil_vuelo = "casual_hermano"
    assert cab.vuelo_especial(TIERRA, _viaje()) is None


def test_la_cabina_se_llena_anuncia_y_comenta(cab):
    cab._especial["forzado"] = "hinchas"
    p, est = cab._pasajeros, _viaje()
    for t in range(200):
        cab.procesar(TIERRA, float(t), est)
    assert p.especial["clave"] == "hinchas" and len(p.especial_grupo) == int(len(p.asientos) * 0.55)
    assert len(p.asientos) >= 0.87 * len(cabina.pasajeros.asientos_de(p.tipo))
    claves = [a["clave"] for a in cab.cabina["anuncios"]]
    assert claves.count("especial_hinchas") == 1 and claves.index("embarque") < claves.index("especial_hinchas")
    p.fase_desde = p.t_sim - 60
    for _ in range(3):
        p.comentar_especial("rodaje_salida")
    c, = [c for c in p.comentarios if c["clave"] == "especial"]
    assert c["asiento"] in p.especial_grupo
    assert cab.resumen_pasajeros()["especial"]["asientos"] == p.especial_grupo
    assert p.calcular_resena()["especial"] == "hinchas"


def test_en_el_aire_y_en_la_escala_no_cambia_la_gente(cab):
    p, ctx = cab._pasajeros, {"tipo": "A20N", "hora_seg": 36000}
    p.paso(TIERRA, 0.0, "puerta", ctx=ctx)
    gente = dict(p.nombres)
    p.en_el_aire = True
    p.paso(dict(TIERRA, on_ground=False), 1.0, "crucero", ctx=dict(ctx, especial=especiales.armar("navidad")))
    assert p.especial is None and p.nombres == gente
    p.en_el_aire, p.numero_tramo = False, 2       # ya embarcados en la escala: se marca, no se cambian
    p.paso(TIERRA, 2.0, "puerta", ctx=dict(ctx, especial=especiales.armar("navidad")))
    assert p.especial["clave"] == "navidad" and p.nombres == gente


def test_antes_de_salir_lo_dice(cliente, cab):
    despacho.guardar(_viaje())
    appmod.state.update(TIERRA)
    d = cliente.get("/api/despacho").get_json()
    assert d["especial"]["clave"] in ("navidad", "hinchas") and d["especial"]["titulo"]


def test_primer_vuelo_sale_del_pasaporte(cab):
    flight_store.write_history([{"id": i, "from_icao": "SKPE", "to_icao": x, "landing_fpm": -150, "end_time": i}
                                for i, x in enumerate(("SKCL", "SKCG", "SKSP"), 1)])
    dia = dict(TIERRA, zulu_dia=200)
    e = cab.vuelo_especial(dia, _viaje())
    assert e["clave"] in ("primer_vuelo", "hinchas")
    if e["clave"] == "primer_vuelo":
        assert e["titulo"] == "Tu primer vuelo a Bogotá"
