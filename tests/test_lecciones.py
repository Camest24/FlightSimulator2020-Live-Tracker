"""Clases del copiloto (server/lecciones.py): un paso por mensaje y sin robarse otras preguntas."""
import pytest

import app as appmod
from server import copiloto, lecciones

VUELO = {"origen": "SKRG", "destino": "SKBO", "crucero_ft": 21000}


@pytest.fixture(autouse=True)
def sin_clase():
    lecciones.actual.update(clave=None, paso=0)
    yield
    lecciones.actual.update(clave=None, paso=0)


def di(texto, tipo="A20N", titulo="Airbus A320 Neo Avianca"):
    return lecciones.responder(texto, tipo, titulo, VUELO)


def test_clase_entera_con_los_datos_del_vuelo():
    assert "Paso 1 de" in di("enséñame a usar el MCDU")["texto"]
    assert "SKRG/SKBO" in di("siguiente")["texto"]
    assert "NOT ALLOWED" in di("no me sale")["texto"]
    assert "Paso 2" in di("repite")["texto"]                 # preguntar no movió el paso
    di("listo")
    assert "210" in di("siguiente")["texto"]
    assert "Paso 3" in di("atrás")["texto"]
    assert di("¿a qué altura voy?") is None                  # se contesta como siempre, sin perder el lugar
    assert "Paso 4" in di("siguiente")["texto"]
    di("paso 14")
    assert "todo" in di("ya")["texto"] and di("siguiente") is None


@pytest.mark.parametrize("frase", [
    "¿cómo pongo la ruta?", "¿cómo pongo la ruta en el mcdu?", "cómo borro una discontinuidad", "¿cómo meto la SID?",
    "me sale not allowed", "¿cómo pongo el combustible en el MCDU?", "no sé usar el m c d u", "cómo cargo simbrief"])
def test_dudas_del_mcdu(frase):
    assert di(frase)


@pytest.mark.parametrize("frase", [
    "¿cómo va la ruta?", "¿cómo está el combustible?", "¿cómo vamos?", "¿cómo está la pista de llegada?",
    "dice que hay turbulencia en la ruta", "¿cuánto falta para la llegada?", "¿qué es el cost index?",
    "cómo activo el autopiloto", "cómo preparo el ILS", "cómo enciendo los motores", "sube a 12000", "siguiente", "listo"])
def test_no_se_roba_otras_preguntas(frase):
    assert di(frase) is None


def test_cada_clase_con_su_avion():
    assert "Paso 1" in di("cómo prendo el avión desde cero", "B738", "PMDG 737-800")["texto"]
    lecciones.actual["clave"] = None
    assert "A320" in di("cómo uso el FMC", "B738", "PMDG 737-800")["texto"]
    assert "otro avión" in di("cómo prendo el 737 desde cero")["texto"]
    assert lecciones.actual["clave"] is None


def test_datos_completos():
    for lec in lecciones.datos()["lecciones"].values():
        assert all(p["haz"] and p["sale"] and p["falla"] for p in lec["pasos"])


def test_la_voz_del_copiloto_va_con_su_nombre():
    voces = {}
    for d in range(1, 31):
        q = copiloto.de_hoy("p1", "2026-12-%02d" % d, [])
        voces[q["nombre"].split()[0]] = q["voz"]
    assert set(voces.values()) == {"Male", "Female"}


def test_por_la_ruta(cliente):
    with appmod.lock:
        antes = {k: appmod.state.get(k) for k in ("ac_icao", "aircraft")}
        appmod.state.update(ac_icao="A20N", aircraft="Airbus A320 Neo Avianca")
    try:
        d = cliente.post("/api/copiloto", json={"texto": "enséñame el MCDU", "guia": {"techo_ft": "x"}}).get_json()
    finally:
        with appmod.lock:
            appmod.state.update(antes)
    assert d["ok"] and d["botones"][0] == "Siguiente" and "Debe salir" in d["texto"] and "Debe salir" not in d["voz"]


@pytest.mark.parametrize("frase,clase", [
    ("enséñame el FCU", "El FCU"), ("cómo funciona el fcu", "El FCU"), ("¿Cómo cargo simBrief en el avión?", "Cargar simBrief"),
    ("enséñame a cargar el plan de simbrief en el mcdu", "Cargar simBrief"), ("enséñame el MCDU", "Preparar el MCDU")])
def test_clases_nuevas(frase, clase):
    assert di(frase)["texto"].startswith(clase)


def test_traer_simbrief_sigue_siendo_una_orden():
    assert di("trae mi plan de simbrief")["accion"] == "simbrief"


def test_se_acuerda_de_donde_iba(cliente):
    di("enséñame el FCU")
    di("siguiente")
    di("siguiente")
    di("salir")
    r = di("enséñame el FCU")                                # otro día
    assert "paso 3" in r["texto"] and r["botones"][0] == "Sí, sigamos"
    assert "Paso 3" in cliente.post("/api/copiloto", json={"texto": r["botones"][0]}).get_json()["texto"]
    di("salir")
    di("enséñame el FCU")
    assert "Paso 1" in di("Desde el principio")["texto"]
    # Cada piloto va por su lado, y al terminarla empieza de nuevo
    assert "Paso 1" in lecciones.responder("enséñame el FCU", "A20N", "", dict(VUELO, perfil="p2"))["texto"]
    di("paso 10")
    assert "todo" in di("listo")["texto"] and "Paso 1" in di("enséñame el FCU")["texto"]
