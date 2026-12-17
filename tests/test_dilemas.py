# Dilemas (Fase 5): aparecen en su fase, se contestan o se aplica el defecto, y mueven
# humor y puntaje.
import pytest

from server import cabina, dilemas, pasajeros


def _pax():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=2)
    p.paso({"lat": 6.0, "lon": -75.0, "on_ground": True}, 0.0, "puerta", ctx={"idioma": "es"})
    return p


def test_contestar_mueve_humor_y_puntos_y_el_pasajero_responde():
    p, d = _pax(), dilemas.Dilemas(semilla=1)
    abierto = d.abrir(dilemas.POR_ID["enfermo"], p)
    assert abierto["nombre"] in abierto["texto"] and abierto["asiento"] in abierto["texto"]
    humor = p.humor
    c = d.elegir(p, abierto["id"], "medico")
    assert p.humor > humor and ("dilemas", "Atendiste a un pasajero enfermo", 4) in p.puntos
    assert c["asiento"] == abierto["asiento"] and c["nombre"] == abierto["nombre"]
    with pytest.raises(ValueError):
        d.elegir(p, abierto["id"], "medico")              # ya no está pendiente


def test_sin_respuesta_se_aplica_el_defecto():
    p, d = _pax(), dilemas.Dilemas(semilla=1)
    d.abrir(dilemas.POR_ID["molesto"], p)
    p.t_sim += dilemas.PLAZO_S + 1
    d.paso(p, "crucero", 999)
    assert d.pendiente is None and d.hechos[0]["opcion"] == "nada"
    assert any(m == "Un pasajero conflictivo molestó todo el vuelo" for _, m, _ in p.puntos)


def test_aparece_solo_en_su_fase_con_tope_por_vuelo(monkeypatch):
    monkeypatch.setattr(dilemas, "PROB_POR_MIN", 0.06)
    p, d = _pax(), dilemas.Dilemas(semilla=4)
    abiertos = []
    for _ in range(3000):                   # ~50 h de crucero a pasos de 60 s
        p.t_sim += 60
        x = d.paso(p, "crucero", 999)
        if x:
            assert dilemas.POR_ID[x["dilema"]]["fases"].count("crucero")
            abiertos.append(x)
            d.elegir(p, x["id"], x["opciones"][0]["id"])
    assert 1 <= len(abiertos) <= dilemas.MAX_POR_VUELO
    q = dilemas.Dilemas(semilla=4)
    q.reiniciar()
    q.paso(p, "descenso", 999)
    p.t_sim += 6000
    assert q.paso(p, "descenso", 999) is None                # no hay dilemas de descenso
    p.sin_pasajeros = True
    p.t_sim += 6000
    assert dilemas.Dilemas(semilla=4).paso(p, "crucero", 999) is None


def test_api_dilema(cliente):
    with cabina.lock_cabina:
        cabina._pasajeros.paso({"lat": 6.0, "lon": -75.0}, 0.0, "puerta", ctx={"idioma": "es"})
        abierto = cabina._dilemas.abrir(dilemas.POR_ID["cumpleanos"], cabina._pasajeros)
    r = cliente.get("/api/cabina").get_json()
    assert r["pasajeros"]["dilema"]["id"] == abierto["id"]
    r = cliente.post("/api/cabina/dilema", json={"id": abierto["id"], "opcion": "si"}).get_json()
    assert r["ok"] and r["pasajeros"]["dilema"] is None and "cantó" in r["comentario"]["texto"]
    assert cliente.post("/api/cabina/dilema", json={"id": 99, "opcion": "si"}).get_json()["ok"] is False
