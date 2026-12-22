"""server/flight_store.py — vuelo actual (autosave) e historial en data/*.json.

README: "Los vuelos con menos de 5 puntos o sin distancia real (teletransportes) no se
guardan en el historial". "El vuelo actual se autoguarda en data/current_flight.json".
"""
import json
import os

import pytest

from server import core, flight_store
from server.flight_store import (load_current_flight, save_current_flight, read_history,
                                 write_history, archive_flight_to_history, _gastado)
from server.geo import _haversine_nm


def _trazo(desde=(6.1645, -75.4231), hasta=(4.7016, -74.1469), n=200, alt=10000):
    """Rastro en línea recta con n puntos (tramos cortos, como los de verdad)."""
    return [[desde[0] + (hasta[0] - desde[0]) * i / (n - 1),
             desde[1] + (hasta[1] - desde[1]) * i / (n - 1), alt] for i in range(n)]


# ---------------------------------------------------------------------------
# _gastado: combustible usado
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("ini,fin,esperado", [
    (1000, 600, 400.0), (1000, 1000, 0.0), (500.55, 100.0, 400.6), (10, 0, 10.0),
    (1000, 1200, None),        # cargaste combustible en el medio: no se puede saber
    (None, 500, None), (500, None, None), (None, None, None),
])
def test_combustible_usado(ini, fin, esperado):
    assert _gastado(ini, fin) == esperado


# ---------------------------------------------------------------------------
# Vuelo actual
# ---------------------------------------------------------------------------
def test_guardar_y_cargar_el_vuelo_actual_devuelve_lo_mismo():
    core.route.extend(_trazo(n=50))
    core.state.update({"distance_nm": 116.3, "max_alt": 31000, "flight_start": 123.0,
                       "elapsed_min": 42.5, "despegue": {"real": 100.0, "sim_local": 3600}})
    save_current_flight()
    guardado = list(core.route)
    core.route.clear()
    core.state.update({"distance_nm": 0, "max_alt": 0, "flight_start": None, "elapsed_min": 0, "despegue": None})
    load_current_flight()
    assert core.route == guardado
    assert core.state["distance_nm"] == 116.3
    assert core.state["max_alt"] == 31000
    assert core.state["elapsed_min"] == 42.5
    assert core.state["despegue"] == {"real": 100.0, "sim_local": 3600}


def test_si_no_hay_vuelo_guardado_cargar_no_hace_nada():
    load_current_flight()
    assert core.route == []


@pytest.mark.parametrize("contenido", ["{roto", "", "null", "[]", '"texto"'])
def test_un_vuelo_actual_corrupto_no_rompe_el_arranque(contenido):
    with open(flight_store.CURRENT_FILE, "w", encoding="utf-8") as f:
        f.write(contenido)
    load_current_flight()          # no tiene que lanzar excepción
    assert core.route == []


def test_un_vuelo_viejo_sin_campo_despegue_carga_igual():
    with open(flight_store.CURRENT_FILE, "w", encoding="utf-8") as f:
        json.dump({"route": [[1, 2, 3]], "distance_nm": 5}, f)
    load_current_flight()
    assert core.route == [[1, 2, 3]] and core.state["despegue"] is None


# ---------------------------------------------------------------------------
# Historial
# ---------------------------------------------------------------------------
def test_sin_archivo_el_historial_esta_vacio():
    assert read_history() == []


@pytest.mark.parametrize("contenido", ["{roto", "", '{"a": 1}', "42", "null"])
def test_un_historial_corrupto_o_que_no_es_lista_se_lee_vacio(contenido):
    with open(flight_store.HISTORY_FILE, "w", encoding="utf-8") as f:
        f.write(contenido)
    assert read_history() == []


@pytest.mark.parametrize("n", [0, 1, 5, 50])
def test_escribir_y_leer_el_historial(n):
    h = [{"id": i, "distance_nm": i * 10.0} for i in range(n)]
    assert write_history(h) is True
    assert read_history() == h


def test_escribir_en_una_carpeta_que_no_existe_devuelve_false(monkeypatch, tmp_path):
    monkeypatch.setattr(flight_store, "HISTORY_FILE", str(tmp_path / "no" / "existe.json"))
    assert write_history([]) is False


# ---------------------------------------------------------------------------
# Archivar un vuelo
# ---------------------------------------------------------------------------
def test_sin_rastro_no_se_archiva_nada():
    assert archive_flight_to_history() is False
    assert read_history() == []


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_con_menos_de_5_puntos_no_va_al_historial(n):
    core.route.extend(_trazo(n=200)[:n])
    assert archive_flight_to_history() is False
    assert read_history() == []


@pytest.mark.parametrize("n", [5, 6, 50, 200, 2000])
def test_con_5_puntos_o_mas_y_distancia_real_si_va(n, nav_colombia):
    # tramos de ~0.6 NM, como los de un vuelo de verdad
    core.route.extend(_trazo(desde=(6.0, -75.0), hasta=(6.0 + (n - 1) * 0.01, -75.0), n=n))
    assert archive_flight_to_history() is True
    assert len(read_history()) == 1


def test_un_vuelo_de_menos_de_1_nm_no_va_al_historial():
    core.route.extend(_trazo(desde=(6.0, -75.0), hasta=(6.01, -75.0), n=20))   # 0.6 NM
    assert archive_flight_to_history() is False


def test_un_teletransporte_no_suma_distancia():
    # Dos tramos con un salto de 100 NM en el medio: el salto no cuenta
    a = _trazo(desde=(6.0, -75.0), hasta=(6.1, -75.0), n=30)
    b = _trazo(desde=(8.0, -75.0), hasta=(8.1, -75.0), n=30)
    core.route.extend(a + b)
    archive_flight_to_history()
    esperado = _haversine_nm(6.0, -75.0, 6.1, -75.0) * 2
    assert read_history()[0]["distance_nm"] == pytest.approx(esperado, abs=0.2)


def test_solo_teletransportes_no_cuentan_como_vuelo():
    core.route.extend([[0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0], [4, 0, 0], [5, 0, 0]])
    assert archive_flight_to_history() is False


def test_la_distancia_se_recalcula_con_el_rastro_y_no_con_el_acumulador(nav_colombia):
    core.route.extend(_trazo())
    core.state["distance_nm"] = 99999          # acumulador "contaminado"
    archive_flight_to_history()
    assert read_history()[0]["distance_nm"] == pytest.approx(116, abs=2)


def test_el_vuelo_guardado_dice_de_donde_salio_y_adonde_llego(nav_colombia):
    core.route.extend(_trazo())
    archive_flight_to_history()
    v = read_history()[0]
    assert (v["from_icao"], v["to_icao"]) == ("SKRG", "SKBO")
    assert v["from_name"] == "José María Córdova" and v["to_name"] == "El Dorado"


def test_si_aterriza_lejos_de_todo_aeropuerto_el_destino_queda_vacio(nav_colombia):
    core.route.extend(_trazo(hasta=(2.0, -70.0)))
    archive_flight_to_history()
    assert read_history()[0]["to_icao"] is None


def test_el_vuelo_guarda_altura_maxima_tiempo_aterrizaje_y_combustible(nav_colombia):
    core.route.extend(_trazo())
    core.state.update({"max_alt": 32000, "elapsed_min": 41.26, "aterrizaje": {"fpm": -142, "ias": 138, "t": 1},
                       "fuel_despegue": 1500.0, "fuel_gal": 1100.0,
                       "despegue": {"real": 1000.0, "sim_local": 30000}})
    archive_flight_to_history()
    v = read_history()[0]
    assert v["max_alt_ft"] == 32000
    assert v["flight_min"] == 41.3
    assert v["landing_fpm"] == -142
    assert v["fuel_used_gal"] == 400.0
    assert v["takeoff_real"] == 1000.0 and v["takeoff_sim_local"] == 30000
    assert v["points"] == 200


def test_archivar_agrega_al_final_sin_borrar_los_vuelos_anteriores(nav_colombia):
    write_history([{"id": 1}, {"id": 2}])
    core.route.extend(_trazo())
    archive_flight_to_history()
    h = read_history()
    assert [e["id"] for e in h[:2]] == [1, 2] and len(h) == 3


def test_al_archivar_se_borra_el_vuelo_actual(nav_colombia):
    core.route.extend(_trazo())
    save_current_flight()
    assert os.path.exists(flight_store.CURRENT_FILE)
    archive_flight_to_history()
    assert not os.path.exists(flight_store.CURRENT_FILE)


def test_un_vuelo_descartado_por_corto_tambien_borra_el_vuelo_actual():
    core.route.extend(_trazo(n=200)[:3])
    save_current_flight()
    archive_flight_to_history()
    assert not os.path.exists(flight_store.CURRENT_FILE)


def test_el_id_del_vuelo_es_la_hora_de_fin_en_milisegundos(nav_colombia, reloj):
    core.route.extend(_trazo())
    archive_flight_to_history()
    assert read_history()[0]["id"] == int(reloj.t * 1000)


# ---------------------------------------------------------------------------
# Que un tropiezo al leer o escribir nunca borre el historial (revisión del 2026-12-21)
# ---------------------------------------------------------------------------
def _leer_falla(*a, **k):
    raise PermissionError("otro hilo está reemplazando el archivo")


def test_si_leer_el_historial_falla_un_momento_archivar_no_lo_pisa(nav_colombia, monkeypatch):
    # Antes read_history devolvía [] ante cualquier error, y archivar escribía [vuelo nuevo]:
    # se perdían todos los vuelos anteriores.
    write_history([{"id": 1}, {"id": 2}, {"id": 3}])
    core.route.extend(_trazo())
    # context(): undo() a secas también desharía el aislamiento de conftest (apuntaría a data/)
    with monkeypatch.context() as m:
        m.setattr(flight_store.archivos, "leer_json", _leer_falla)
        with pytest.raises(OSError):
            archive_flight_to_history()
    assert [e["id"] for e in read_history()] == [1, 2, 3]


def test_borrar_con_la_lectura_fallando_no_vacia_el_historial(cliente, monkeypatch):
    write_history([{"id": 1}, {"id": 2}])
    with monkeypatch.context() as m:
        m.setattr(flight_store.archivos, "leer_json", _leer_falla)
        assert cliente.post("/api/history/delete?id=1").get_json()["ok"] is False
    assert len(read_history()) == 2


def test_un_corte_a_mitad_de_escribir_deja_el_historial_anterior(monkeypatch):
    write_history([{"id": 1}, {"id": 2}])
    def dump_roto(datos, f, **k):
        f.write('[{"id": 1')
        raise OSError("se cortó la luz")
    with monkeypatch.context() as m:
        m.setattr(flight_store.archivos.json, "dump", dump_roto)
        assert write_history([{"id": 9}]) is False
    assert [e["id"] for e in read_history()] == [1, 2]


def test_un_corte_a_mitad_de_guardar_el_vuelo_actual_deja_el_anterior(monkeypatch):
    core.route.extend(_trazo(n=10))
    save_current_flight()
    core.route.extend(_trazo(n=10))
    with monkeypatch.context() as m:
        m.setattr(flight_store.archivos.json, "dump", lambda *a, **k: (_ for _ in ()).throw(OSError("corte")))
        save_current_flight()
    with open(flight_store.CURRENT_FILE, encoding="utf-8") as f:
        assert len(json.load(f)["route"]) == 10


def test_un_historial_danado_se_aparta_antes_de_archivar_encima(nav_colombia):
    with open(flight_store.HISTORY_FILE, "w", encoding="utf-8") as f:
        f.write("{roto")
    core.route.extend(_trazo())
    assert archive_flight_to_history() is True
    assert len(read_history()) == 1
    carpeta = os.path.dirname(flight_store.HISTORY_FILE)
    assert any(".danado-" in n for n in os.listdir(carpeta))
