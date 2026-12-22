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


def test_charter_fuera_de_alcance():
    f = {"avianca": {"nombre": "Avianca", "tipos": {"AT76": ["ATR Avianca"]}}}
    est0 = despacho.estado_vacio()
    with pytest.raises(despacho.DespachoError, match="alcance"):
        despacho.asignar(est0, "avianca", "SKBO", f, "2026-12-21", 7, hora_sim=8 * 3600,
                         tipo_viaje="charter", destino="LEMD")
    assert not est0.get("viaje")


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
