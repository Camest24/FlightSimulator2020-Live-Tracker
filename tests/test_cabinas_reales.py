"""Cabinas reales de los aviones instalados (server/datos/cabinas.json): el mapa de asientos
de cada avión sale de ahí y, si el avión no está, de una genérica de su tamaño."""
from server import pasajeros as px
from server import core


def _total(zonas):
    return sum(f * len(l.replace("_", "")) for f, l, _ in zonas)


def test_todos_los_planos_suman_bien():
    assert len(px.PLANOS) >= 49
    for icao, p in px.PLANOS.items():
        if not p.get("pasajeros"):
            continue
        esperado = sum(z["filas"] * len(z["letras"].replace("_", "")) for z in p["zonas"])
        assert esperado > 0, icao
        assert px.cabina_para(icao) == icao
        assert len(px.asientos_de(icao)) == esperado, icao


def test_b788_viene_del_plano_real():
    clases = [c for _, _, c in px.CABINAS[px.cabina_para("B788")]]
    assert clases == ["j", "y"]
    assert px.plano_para("B788")["generica"] is False
    assert px.plano_para("B788")["familia"] == "widebody"


def test_desconocido_sin_peso_es_narrowbody():
    p = px.plano_para("ZZZZ")
    assert p["generica"] is True and p["familia"] == "narrowbody"
    total = sum(z["filas"] * len(z["letras"].replace("_", "")) for z in p["zonas"])
    assert total == 174


def test_generica_por_peso_es_avioneta():
    p = px.plano_para("ZZZZ", "privado", 3000)
    assert p["generica"] is True and p["familia"] == "avioneta"


def test_sin_pasajeros():
    p = px.plano_para("FA18")
    assert p["pasajeros"] is False
    c = px.Pasajeros()
    c.paso({}, 0, "puerta", ctx={"tipo": "FA18"})
    assert c.sin_pasajeros is True


def test_api_plano(cliente):
    with core.lock:
        core.state["ac_icao"] = "AT76"
    r = cliente.get("/api/cabina/plano")
    assert r.status_code == 200
    d = r.get_json()
    assert d["tipo"] == "AT76" and d["plano"]["familia"] == "turbohelice"


def test_el_747_tiene_piso_de_arriba_con_su_numeracion():
    """El usuario vio que la app nunca mostraba el segundo piso (2026-12-23)."""
    for tipo, ultima in (("B748", 88), ("B744", 87)):
        a = px.asientos_de(tipo)
        assert len(a) == len(set(a))
        arriba = [x for x in a if int(x[:-1]) >= 81]
        assert arriba[0] == "81A" and arriba[-1] == "%dK" % ultima
        abajo = sorted({int(x[:-1]) for x in a} - {int(x[:-1]) for x in arriba})
        assert abajo == list(range(1, len(abajo) + 1))
        c = px.Pasajeros()
        c.paso({}, 0, "puerta", ctx={"tipo": tipo})
        assert c.resumen()["zonas"] == px.plano_para(tipo)["zonas"]


def test_el_a3neo_es_chiquito():
    from server import flota, plan_vuelo
    assert flota.normalizar_tipo("A03N", "Kuro A3neo") == "A03N"
    assert flota.normalizar_tipo("A20N", "Airbus A320 Neo") == "A20N"
    assert len(px.asientos_de("A03N")) == 30
    assert "A03N" in plan_vuelo.PESOS
    entradas, _ = flota.leer_texto("Airbus | A20N | Kuro A3neo\nAvianca | A20N | Avianca N1")
    assert [e["tipo"] for e in entradas] == ["A03N", "A20N"]
