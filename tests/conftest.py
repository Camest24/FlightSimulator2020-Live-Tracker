"""Configuración común de las pruebas.

Reglas que valen para TODAS las pruebas (las aplican los fixtures `autouse` de abajo):

  1. Nunca se toca la carpeta data/ real: el vuelo actual, el historial y la navdata
     van a una carpeta temporal distinta en cada prueba. Tu historial de vuelos está a salvo.
  2. Nunca se sale a internet: urllib.request.urlopen lanza un error. Si una prueba
     necesita datos de aeropuertos o VOR, los arma ella misma (ver `nav_colombia`).
  3. Cada prueba arranca con el estado del servidor limpio (state, route, NAV, y las
     variables globales de app.py como fue_al_aire o vuelo_archivado).
  4. No hace falta MSFS ni la librería SimConnect: el simulador es falso (ver simfalso.py).

Correr todo:      python -m pytest
Solo un archivo:  python -m pytest tests/test_fin_de_vuelo.py -v
"""
import copy
import os
import sys
import urllib.request

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)
TESTS = os.path.dirname(os.path.abspath(__file__))
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)

import app as appmod                      # noqa: E402
from server import cabina, core, despacho, flight_store, navdata, msfs_plan, perfiles, permanencia, simbrief   # noqa: E402

# Foto del estado tal como queda al importar app.py: cada prueba vuelve a esto.
_STATE_INICIAL = copy.deepcopy(core.state)

# Variables globales de app.py que se reasignan con `global`. Se resetean solo si existen,
# así las pruebas siguen andando cuando la limpieza borre alguna (ej. last_weather_fetch).
_GLOBALES_APP = {
    "fue_al_aire": False, "quieto_desde": None, "vuelo_archivado": False, "salida_pos": None,
    "en_tierra_antes": None, "sim_aq": None, "sim_events": None, "sim_raw": None,
    "prev_sim_clock": None, "prev_wall_clock": None, "prev_time_source": None,
    "last_pos_t": None, "last_known_sim_rate": 1.0, "last_save": 0,
    "last_weather_fetch": 0,
}


class SalidaAInternet(Exception):
    pass


def _sin_internet(*a, **k):
    raise SalidaAInternet("las pruebas no pueden salir a internet")


@pytest.fixture(autouse=True)
def sin_internet(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", _sin_internet)


@pytest.fixture(autouse=True)
def sin_esperar_al_disco(monkeypatch):
    # Son 3 ms por archivo y las pruebas escriben miles; si se corta la luz aquí no se pierde nada
    monkeypatch.setattr(os, "fsync", lambda fd: None)


@pytest.fixture(autouse=True)
def datos_temporales(tmp_path, monkeypatch):
    """Redirige data/ a una carpeta temporal. Devuelve esa carpeta."""
    d = tmp_path / "data"
    d.mkdir()
    actual = str(d / "current_flight.json")
    historial = str(d / "flights_history.json")
    for mod in (core, flight_store, appmod):
        monkeypatch.setattr(mod, "CURRENT_FILE", actual, raising=False)
        monkeypatch.setattr(mod, "HISTORY_FILE", historial, raising=False)
    for mod in (core, navdata, appmod):
        monkeypatch.setattr(mod, "DATA_DIR", str(d), raising=False)
    # Las trazas iban a la carpeta de verdad: 3.000 archivos de vuelos inventados (2026-12-23)
    monkeypatch.setattr(flight_store, "TRAZAS_DIR", str(d / "vuelos"))
    # La base de Little Navmap de esta PC no entra en las pruebas
    monkeypatch.setattr(navdata.lnm, "LUGARES", [str(d / "little_navmap_msfs.sqlite")])
    # Nunca se fotografía el juego de verdad, ni se toca por dónde va en las clases
    monkeypatch.setattr(appmod.vista, "foto", lambda *a: pytest.fail("se tomó una foto sin pedirla"))
    monkeypatch.setattr(appmod.lecciones, "AVANCE", str(d / "lecciones.json"))
    # Ni las claves de verdad del usuario
    monkeypatch.setattr(appmod.pasajeros, "API_KEYS_FILE", str(d / "api_keys.env"))
    # Los remates del copiloto salen al azar: aquí no
    monkeypatch.setattr(appmod.copiloto, "CHISPA", 0)
    # El despacho de aerolínea (rotación y flota) también va a la carpeta temporal.
    monkeypatch.setattr(despacho, "ESTADO_FILE", str(d / "despacho.json"))
    monkeypatch.setattr(despacho, "FLOTA_FILE", str(d / "flota.txt"))
    monkeypatch.setattr(cabina, "CONFIG_FILE", str(d / "cabina.json"))
    monkeypatch.setattr(simbrief, "CONFIG_FILE", str(d / "simbrief.json"))
    monkeypatch.setattr(permanencia, "SAVES_DIR", str(d / "saves"))
    permanencia.reiniciar_permanencia()
    monkeypatch.setattr(appmod.destinos, "CARPETA", str(d / "destinos"))
    monkeypatch.setattr(appmod.destinos, "_pedidas", {})
    monkeypatch.setattr(appmod.edificios, "CARPETA", str(d / "edificios"))
    monkeypatch.setattr(appmod.edificios, "_fallo", {})
    monkeypatch.setattr(appmod.youtube, "ARCHIVO", str(d / "youtube.json"))
    monkeypatch.setattr(appmod.fotos, "CARPETA", str(d / "fotos"))
    monkeypatch.setattr(appmod.spotify, "ARCHIVO", str(d / "spotify.json"))
    # La repetición escribía estos vuelos inventados en el respaldo de verdad (2026-12-30)
    monkeypatch.setattr(appmod.repeticion, "CARPETA", str(d / "repeticiones"))
    monkeypatch.setattr(appmod.repeticion, "grabador", appmod.repeticion.Grabador())
    monkeypatch.setattr(cabina, "AUDIO_DIR", str(d / "audio"))
    monkeypatch.setattr(perfiles, "PERFILES_FILE", str(d / "perfiles.json"))
    monkeypatch.setattr(perfiles, "AVATARES_DIR", str(d / "avatares"))
    # Eventos raros y comentarios espontáneos salen al azar: en pruebas, solo donde se piden
    from server import pasajeros
    monkeypatch.setattr(pasajeros, "EVENTO_RARO_ESCALA", 0.0)
    monkeypatch.setattr(pasajeros, "ESPONTANEO_ESCALA", 0.0)
    monkeypatch.setattr(pasajeros, "API_KEYS_FILE", str(d / "api_keys.env"))
    cabina.reiniciar()   # la cabina es estado de módulo: que no pase de una prueba a otra
    return d


@pytest.fixture(autouse=True)
def estado_limpio(monkeypatch):
    core.state.clear()
    core.state.update(copy.deepcopy(_STATE_INICIAL))
    core.route.clear()
    flight_store.reanudado.clear()
    flight_store.ciclo.update(avion=None, extra_nm=0.0)
    flight_store._sin_escribir.clear()
    appmod._archivado_falla["desde"] = None
    navdata.NAV.update({"airports": [], "vors": [], "waypoints": {}, "ready": False})
    navdata.AWY.update({"graph": {}, "pos": {}, "cells": {}, "ready": False, "fuente": None})
    navdata._MSFS.update({"marca": None, "cargando": False})
    navdata.VOR_GRID.update({"built": False, "cells": {}})
    msfs_plan.PLN_CACHE.update({"mtime": None, "data": None})
    for nombre, valor in _GLOBALES_APP.items():
        if hasattr(appmod, nombre):
            monkeypatch.setattr(appmod, nombre, valor)
    if hasattr(appmod, "vs_en_el_aire"):
        appmod.vs_en_el_aire.clear()
    if hasattr(appmod, "toque"):
        appmod.toque.update(antes=None, pendiente=None, aire=None)
    # El clima (si todavía existe) nunca sale a internet ni crea hilos en las pruebas
    for nombre in ("_update_weather", "fetch_nearest_metar"):
        if hasattr(appmod, nombre):
            monkeypatch.setattr(appmod, nombre, lambda *a, **k: None)
    yield
    core.route.clear()


@pytest.fixture
def cliente():
    """Cliente HTTP de Flask: pide /api/... sin levantar el servidor de verdad."""
    appmod.app.config["TESTING"] = True
    return appmod.app.test_client()


# ---------------------------------------------------------------------------
# Datos de navegación de prueba (aeropuertos y VOR de Colombia, coordenadas aproximadas)
# ---------------------------------------------------------------------------
AEROPUERTOS = [
    # icao, nombre, lat, lon, elevación ft, tipo
    ("SKRG", "José María Córdova", 6.1645, -75.4231, 7031, "large_airport"),
    ("SKBO", "El Dorado", 4.7016, -74.1469, 8361, "large_airport"),
    ("SKCL", "Alfonso Bonilla Aragón", 3.5432, -76.3816, 3162, "large_airport"),
    ("SKBQ", "Ernesto Cortissoz", 10.8896, -74.7808, 98, "medium_airport"),
    ("SKCG", "Rafael Núñez", 10.4424, -75.5130, 4, "large_airport"),
    ("SKMD", "Olaya Herrera", 6.2205, -75.5906, 4949, "medium_airport"),
    ("SKPE", "Matecaña", 4.8127, -75.7395, 4416, "medium_airport"),
    ("SKSP", "Gustavo Rojas Pinilla", 12.5836, -81.7112, 19, "medium_airport"),
    ("SKBG", "Palonegro", 7.1265, -73.1848, 3897, "medium_airport"),
    ("SKCC", "Camilo Daza", 7.9276, -72.5115, 1096, "medium_airport"),
    ("SKSM", "Simón Bolívar", 11.1196, -74.2306, 22, "medium_airport"),
    ("SKAR", "El Edén", 4.4528, -75.7664, 3990, "small_airport"),
]

VORS = [
    # id, nombre, lat, lon, frecuencia
    ("RNG", "Rionegro", 6.1700, -75.4300, "114.30"),
    ("BOG", "Bogotá", 4.7000, -74.1300, "115.90"),
    ("CLO", "Cali", 3.5500, -76.3800, "115.50"),
    ("BAQ", "Barranquilla", 10.8900, -74.7700, "113.70"),
    ("CTG", "Cartagena", 10.4500, -75.5100, "112.70"),
    ("PEI", "Pereira", 4.8100, -75.7300, "113.90"),
    ("ABL", "Abejorral", 5.8000, -75.4300, "116.70"),
    ("MQU", "Mariquita", 5.2100, -74.8900, "117.30"),
    ("BUC", "Bucaramanga", 7.1300, -73.1900, "116.30"),
    ("MTR", "Montería", 8.8200, -75.8300, "113.30"),
]


def armar_nav(aeropuertos=AEROPUERTOS, vors=VORS):
    navdata.NAV["airports"] = [
        {"icao": i, "name": n, "city": "", "lat": la, "lon": lo, "elev_ft": str(e),
         "type": t, "runways": []}
        for i, n, la, lo, e, t in aeropuertos]
    navdata.NAV["vors"] = [{"id": i, "name": n, "lat": la, "lon": lo, "freq": f}
                           for i, n, la, lo, f in vors]
    navdata.NAV["waypoints"] = {}
    navdata.NAV["ready"] = True
    navdata.VOR_GRID.update({"built": False, "cells": {}})


@pytest.fixture
def nav_colombia():
    armar_nav()
    return navdata.NAV


# ---------------------------------------------------------------------------
# Reloj falso: controla time.time() y time.sleep() de app.py y de flight_store
# ---------------------------------------------------------------------------
class RelojFalso:
    def __init__(self, inicio=1_800_000_000.0):
        self.t = inicio

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def avanzar(self, s):
        self.t += s

    def __getattr__(self, nombre):            # monotonic, strftime, etc.: los del módulo real
        import time as _t
        return getattr(_t, nombre)


@pytest.fixture
def reloj(monkeypatch):
    r = RelojFalso()
    monkeypatch.setattr(appmod, "time", r)
    monkeypatch.setattr(flight_store, "time", r)
    return r
