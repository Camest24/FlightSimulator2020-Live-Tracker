"""Cambiar de piloto nunca puede perder el viaje de ninguno, venga de donde venga el cambio.

Cada piloto tiene su viaje: el del que está volando vive en despacho.json y los demás dentro de su perfil. Al
cambiar se escriben los dos archivos (auditoría del 2026-12-24)."""
import pytest

import app as appmod
from server import despacho, flight_store, perfiles, permanencia
from volar import guion, jornada, volar


@pytest.fixture
def dos(cliente):
    """Piloto (p1) con un viaje y Ana (p2) con otro. Queda p1."""
    perfiles.guardar(perfiles.crear(perfiles.cargar(None, "2026-12-01"), "Ana", "2026-12-01")[0])
    _elegir(cliente, "p2")
    jornada("SKBQ", "SKCL")
    _elegir(cliente, "p1")
    jornada("SKRG", "SKBO", "SKCL")
    appmod._cuadrar_piloto()                # como al abrir la app: despacho.json dice de quién es


def _elegir(cliente, pid):
    return cliente.post("/api/perfiles/elegir", json={"id": pid})


def _viaje(cliente, pid):
    assert _elegir(cliente, pid).get_json()["ok"]
    v = despacho.cargar()["viaje"]
    return v and [v["tramos"][0]["origen"]] + [t["destino"] for t in v["tramos"]]


def _de_los_dos(cliente):
    return _viaje(cliente, "p1"), _viaje(cliente, "p2")


LOS_DOS = (["SKRG", "SKBO", "SKCL"], ["SKBQ", "SKCL"])


# ---- 1. El cambio se corta o un archivo está ocupado ----
class Corte(BaseException):
    pass


@pytest.mark.parametrize("cual", ["perfiles", "despacho"])
def test_un_corte_en_medio_del_cambio_no_pierde_ningun_viaje(cliente, dos, monkeypatch, cual):
    def corta(*a, **k):
        raise Corte()
    with monkeypatch.context() as m:
        m.setattr({"perfiles": perfiles, "despacho": despacho}[cual], "guardar", corta)
        with pytest.raises(Corte):
            _elegir(cliente, "p2")
    appmod._cuadrar_piloto()                # lo primero que hace la app al abrirse
    activo = perfiles.cargar()["activo"]
    v = despacho.cargar()["viaje"]
    assert v["tramos"][0]["origen"] == {"p1": "SKRG", "p2": "SKBQ"}[activo]
    assert _de_los_dos(cliente) == LOS_DOS


@pytest.mark.parametrize("cual", ["perfiles", "despacho"])
def test_con_un_archivo_ocupado_no_cambia_nada_y_lo_dice(cliente, dos, monkeypatch, cual):
    def ocupado(*a, **k):
        raise PermissionError("en uso")
    with monkeypatch.context() as m:
        m.setattr({"perfiles": perfiles, "despacho": despacho}[cual], "guardar", ocupado)
        r = _elegir(cliente, "p2")
    assert r.status_code == 503 and "otra vez" in r.get_json()["motivo"]
    assert perfiles.cargar()["activo"] == "p1"
    assert despacho.cargar()["viaje"]["tramos"][0]["origen"] == "SKRG"
    assert _de_los_dos(cliente) == LOS_DOS


def test_los_datos_de_antes_no_dicen_de_quien_son(cliente, dos):
    # despacho.json escrito por la versión anterior: es del piloto activo, como siempre
    est = despacho.cargar()
    est.pop("piloto", None)
    despacho.guardar(est)
    appmod._cuadrar_piloto()
    assert _de_los_dos(cliente) == LOS_DOS


# ---- 2. En pleno vuelo, desde otra pantalla ----
def _en_el_paso(monkeypatch, reloj, n, hacer, a="SKRG", b="SKBO", **k):
    g = guion(a, b, **k)
    return volar(monkeypatch, reloj, g, cada=lambda s, r, i: hacer() if i == n else None)


def test_volando_el_tramo_de_uno_no_se_cambia_a_otro(cliente, dos, monkeypatch, reloj, nav_colombia):
    r = []
    _en_el_paso(monkeypatch, reloj, 120, lambda: r.append(_elegir(cliente, "p2")))
    assert r[0].status_code == 409 and r[0].get_json()["codigo"] == "vuelo_en_curso"
    assert "AV1" in r[0].get_json()["motivo"] and "Piloto" in r[0].get_json()["motivo"]
    v, = flight_store.read_history()
    assert v["despacho"]["perfil"] == "p1" and v["despacho"]["vuelo"] == "AV1"


def test_volver_a_elegir_el_mismo_piloto_en_vuelo_no_molesta(cliente, dos, monkeypatch, reloj, nav_colombia):
    r = []
    _en_el_paso(monkeypatch, reloj, 120, lambda: r.append(_elegir(cliente, "p1")))
    assert r[0].get_json()["ok"] is True


def test_si_no_vuela_ningun_tramo_suyo_si_se_puede(cliente, dos, monkeypatch, reloj, nav_colombia):
    # Se le olvidó cambiar de piloto antes de salir: el tramo que vuela es el de Ana
    r = []
    _en_el_paso(monkeypatch, reloj, 120, lambda: r.append(_elegir(cliente, "p2")), a="SKBQ", b="SKCL")
    assert r[0].get_json()["ok"] is True
    v, = flight_store.read_history()
    assert v["despacho"]["perfil"] == "p2"


def test_recien_parqueado_el_vuelo_se_guarda_antes_de_cambiar(cliente, dos, monkeypatch, reloj, nav_colombia):
    g = guion("SKRG", "SKBO", quieto=60)
    r = []
    volar(monkeypatch, reloj, g, cada=lambda s, rl, i: r.append(_elegir(cliente, "p2")) if i == len(g) - 50 else None)
    assert r[0].get_json()["ok"] is True
    v, = flight_store.read_history()
    assert v["despacho"]["perfil"] == "p1" and v["despacho"]["vuelo"] == "AV1"
    _elegir(cliente, "p1")
    assert [t["estado"] for t in despacho.cargar()["viaje"]["tramos"]] == ["hecho", "pendiente"]


# ---- 3. Una pantalla que se quedó con el piloto de antes ----
@pytest.mark.parametrize("ruta", ["/api/despacho/cancelar", "/api/despacho/pausa", "/api/despacho/vuelo_libre",
                                  "/api/despacho/asignar", "/api/perfiles/renunciar", "/api/jornada/guardar"])
def test_una_pantalla_vieja_no_toca_el_viaje_del_otro(cliente, dos, ruta):
    _elegir(cliente, "p2")
    antes = despacho.cargar()
    r = cliente.post(ruta, json={}, headers={"X-Piloto": "p1"})
    assert r.status_code == 409 and r.get_json()["codigo"] == "otro_piloto"
    assert "Ana" in r.get_json()["motivo"]
    assert despacho.cargar() == antes


def test_con_el_piloto_que_es_todo_sigue_igual(cliente, dos):
    r = cliente.post("/api/despacho/cancelar", json={}, headers={"X-Piloto": "p1"})
    assert r.get_json()["ok"] and despacho.cargar()["viaje"] is None


# ---- 4. El número de un piloto borrado no se vuelve a usar ----
def _vuelo_de(pid):
    return {"id": 1, "start_time": 1.7e9, "end_time": 1.7e9 + 5000, "from_icao": "SKRG", "to_icao": "SKBO", "flight_min": 60,
            "landing_fpm": -100, "distance_nm": 120, "avion": "A320",
            "despacho": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "perfil": pid, "vuelo": "AV1", "a_tiempo": True}}


def _crear(cliente, nombre):
    d = cliente.post("/api/perfiles/crear", json={"nombre": nombre}).get_json()
    return d["perfiles"][-1]["id"]


def test_un_piloto_nuevo_no_hereda_los_vuelos_de_uno_borrado(cliente, dos, nav_colombia):
    flight_store.write_history([_vuelo_de("p2")])
    assert cliente.post("/api/perfiles/borrar", json={"id": "p2"}).get_json()["ok"]
    luis = _crear(cliente, "Luis")
    assert luis != "p2"
    _elegir(cliente, luis)
    assert cliente.get("/api/servicio").get_json()["totales"]["vuelos"] == 0
    assert cliente.get("/api/pasaporte").get_json()["sellos"] == []


def test_tampoco_los_de_uno_que_se_borro_hace_tiempo(cliente, nav_colombia):
    # Con la versión anterior se borró p2 y nadie apuntó que ese número ya se había usado
    flight_store.write_history([_vuelo_de("p2")])
    assert _crear(cliente, "Luis") == "p3"


def test_ni_los_guardados_ni_las_fotos(cliente):
    import os
    os.makedirs(os.path.join(permanencia.SAVES_DIR, "pilotos", "p4-borrado-1700000000"))
    from server import fotos
    fotos._escribir([{"id": "1", "perfil": "p6"}])
    assert _crear(cliente, "Luis") == "p7"
