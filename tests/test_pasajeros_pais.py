"""Pasajeros con país (2026-12-21): cada uno con su bandera y frases de su país, y "parce" con
mesura (salía en casi todas las respuestas a la voz del capitán)."""
import random

from server import pasajeros as px

PAISES_CON_FRASES = {"co", "ar", "mx", "es", "cl", "pe", "ve", "us", "br"}


def _cabina(origen="SKBO", destino="SKRG", semilla=5):
    p = px.Pasajeros()
    p.reiniciar(semilla=semilla)
    p.paso({"lat": 4.7, "lon": -74.1, "on_ground": True}, 0.0, "puerta",
           ctx={"idioma": "es", "slug": "avianca", "aerolinea": "Avianca",
                "origen_icao": origen, "destino_icao": destino})
    return p


def test_cada_pasajero_tiene_pais():
    p = _cabina()
    assert set(p.paises) == set(p.asientos)
    assert all(len(v) == 2 and v.islower() for v in p.paises.values())
    assert sum(v == "co" for v in p.paises.values()) > 0.6 * len(p.paises)
    assert p.resumen()["paises"] == p.paises


def test_internacional_mezcla_origen_y_destino():
    p = _cabina("SKBO", "SAEZ")
    n = len(p.paises)
    assert sum(v == "co" for v in p.paises.values()) > 0.25 * n
    assert sum(v == "ar" for v in p.paises.values()) > 0.25 * n


def test_frase_de_pais():
    rng = random.Random(1)
    assert px.frase_de_pais("ar", "turbulencia", "es", rng) in px.FRASES["paises"]["AR"]["frases"]["turbulencia"]
    # Brasil sin esa clave: cae al español (fallback_idioma)
    assert px.frase_de_pais("br", "caida", "es", rng) in px.FRASES["es"]["caida"]
    assert px.frase_de_pais("xx", "turbulencia", "es", rng) is None
    assert px.frase_de_pais(None, "turbulencia", "es", rng) is None


def test_comentario_con_la_voz_de_su_pais():
    p = _cabina()
    for a in p.asientos:
        p.paises[a] = "ar"
    c = p._comentar("turbulencia", 0.0, grande=True)
    assert c["texto"] in px.FRASES["paises"]["AR"]["frases"]["turbulencia"]
    assert c["pais"] == "ar"


def test_parce_con_mesura():
    region = px.resolver_region_modismo({"pais": "CO"})
    rng = random.Random(7)
    salidas = [px._aplicar_modismo_suave("Qué vuelo tan tranquilo", region, "broma_cabina", rng) for _ in range(200)]
    assert sum("parce" in s.lower() for s in salidas) <= 20
    # Sin rng no se agrega nada (antes caía siempre en pool[0], que era "parce")
    assert px._aplicar_modismo_suave("Qué vuelo tan tranquilo", region, "broma_cabina") == "Qué vuelo tan tranquilo"


def test_modismo_segun_el_pais_del_que_habla():
    p = _cabina()
    a = next(iter(p.asientos))
    p.paises[a] = "us"
    assert p._region_modismo_de(a, px.resolver_region_modismo({"pais": "CO"}))["clave"] == "brasil_eeuu"
    p.paises[a] = "co"
    assert p._region_modismo_de(a, None)["clave"] == "colombia"


def test_servicio_dice_cuando_empieza():
    # 2026-12-21: el usuario no sabía cuándo se podía dar el servicio
    p = px.Pasajeros()
    p.reiniciar(semilla=1)
    m = {"lat": 4.7, "lon": -74.1, "on_ground": False, "alt": 9000}
    p.paso(dict(m, on_ground=True), 0.0, "puerta", ctx={"idioma": "es"})
    assert "crucero" in p.servicio["motivo"].lower()
    p.paso(m, 10.0, "ascenso", ctx={"idioma": "es"})
    assert "crucero" in p.servicio["motivo"].lower()
    p.paso(m, 20.0, "descenso", ctx={"idioma": "es"})
    assert "bajando" in p.servicio["motivo"].lower()
