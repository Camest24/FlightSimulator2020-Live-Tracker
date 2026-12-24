"""Que ningún vuelo se pierda ni se pegue con el siguiente (revisión del 2026-12-24).

El rastro y el historial ya se guardaban, pero la app olvidaba por dónde iba el vuelo al cerrarse, y
todo lo que pasaba en los 45 s que tarda en cerrar el vuelo (cerrar el juego, volver al menú, cambiar
de avión) lo borraba."""
import json

import pytest

from server import core, flight_store
from server.flight_store import leer_traza, read_history
from server.geo import _haversine_nm
from volar import MENU, P, cerrar_y_abrir, guion, jornada, parado, viajes, volar

pytestmark = pytest.mark.usefixtures("nav_colombia")


# ---------------------------------------------------------------------------
# Cerrar la app entre un vuelo y el siguiente
# ---------------------------------------------------------------------------
def test_al_dia_siguiente_el_vuelo_nuevo_no_se_pega_al_anterior(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    primero = read_history()[0]
    reloj.avanzar(86400)
    cerrar_y_abrir()
    volar(monkeypatch, reloj, guion("SKBO", "SKCL"))
    assert viajes() == ([("SKRG", "SKBO"), ("SKBO", "SKCL")], ["hecho", "hecho"])
    assert read_history()[0] == primero and leer_traza(primero["id"])


def test_un_archivo_de_antes_sin_la_marca_se_reconoce_por_el_historial(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    with open(flight_store.CURRENT_FILE, encoding="utf-8") as f:
        d = json.load(f)
    viejo = {k: d[k] for k in ("route", "distance_nm", "max_alt", "flight_start", "elapsed_min", "despegue", "fuel_despegue", "guardado_t")}
    with open(flight_store.CURRENT_FILE, "w", encoding="utf-8") as f:
        json.dump(viejo, f)
    cerrar_y_abrir()
    volar(monkeypatch, reloj, guion("SKBO", "SKCL"))
    assert viajes()[0] == [("SKRG", "SKBO"), ("SKBO", "SKCL")]


@pytest.mark.parametrize("espera", [20, 86400])
def test_cerrar_el_juego_antes_de_los_45_segundos_guarda_el_vuelo(monkeypatch, reloj, espera):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO", quieto=30))
    assert read_history() == []
    cerrar_y_abrir(cerrando=True)
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])
    reloj.avanzar(espera)
    volar(monkeypatch, reloj, guion("SKBO", "SKCL"))
    assert viajes() == ([("SKRG", "SKBO"), ("SKBO", "SKCL")], ["hecho", "hecho"])


def test_cerrar_el_juego_volando_no_inventa_un_aterrizaje(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO")[:120])
    cerrar_y_abrir(cerrando=True)
    assert viajes() == ([], ["pendiente", "pendiente"])


# ---------------------------------------------------------------------------
# La app se corta de golpe (se apaga el PC, se cierra la ventana)
# ---------------------------------------------------------------------------
def test_si_se_corta_recien_aterrizado_el_vuelo_se_guarda_al_volver(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO", quieto=30))
    cortado = reloj.t
    cerrar_y_abrir()
    reloj.avanzar(86400)
    volar(monkeypatch, reloj, guion("SKBO", "SKCL"))
    assert viajes() == ([("SKRG", "SKBO"), ("SKBO", "SKCL")], ["hecho", "hecho"])
    v = read_history()[0]
    assert v["end_time"] == pytest.approx(cortado, abs=15), "la llegada es de cuando se cortó, no de hoy"
    assert v["landing_fpm"] == -200 and v["avion"] == "Airbus A320 Neo Avianca"


def test_si_se_corta_y_vuelve_enseguida_se_guarda_una_sola_vez(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO", quieto=30))
    cerrar_y_abrir()
    reloj.avanzar(30)
    volar(monkeypatch, reloj, parado("SKBO", 90))
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])


def test_si_el_juego_no_vuelve_el_vuelo_se_guarda_igual(monkeypatch, reloj):
    """Se cortó recién aterrizado y al otro día se abre la app sola, para mirar el historial."""
    volar(monkeypatch, reloj, guion("SKRG", "SKBO", quieto=30))
    cerrar_y_abrir()
    reloj.avanzar(86400)
    volar(monkeypatch, reloj, [MENU] * 3)
    assert viajes()[0] == [("SKRG", "SKBO")]


# ---------------------------------------------------------------------------
# Lo que pasa en los 45 segundos
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("medio", [[MENU] * 20, []], ids=["por el menú", "de un salto"])
def test_abrir_otro_vuelo_antes_de_los_45_segundos_guarda_el_que_termino(monkeypatch, reloj, medio):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO", quieto=30) + medio + parado("SKBQ", 120))
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])
    assert _haversine_nm(*core.route[0][:2], *P["SKBQ"]) < 1


def test_cargar_otro_avion_antes_de_los_45_segundos_no_le_cambia_el_avion_al_vuelo(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    sim = volar(monkeypatch, reloj, guion("SKRG", "SKBO", quieto=30))
    sim.v.update(TITLE=b"Pilatus PC-12", ATC_MODEL=b"PC12", MAX_GROSS_WEIGHT=10450.0)
    volar(monkeypatch, reloj, parado("SKBO", 90), sim)
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])
    assert read_history()[0]["avion"] == "Airbus A320 Neo Avianca"
    assert core.state["aircraft"] == "Pilatus PC-12"


def test_estrellarse_y_salir_al_menu_no_es_haber_llegado(monkeypatch, reloj):
    """Sin los 45 s solo vale lo que parece un aterrizaje: un choque contaba como desvío y cancelaba el día."""
    jornada("SKRG", "SKBO", "SKCL")
    g = guion("SKRG", "SKBO")[:120]
    la, lo = g[-1][:2]
    choque = [(la, lo, 200, 0, -4000, 1.0)] * 3 + [(la, lo, 0, 1, 0, 1.0)] * 4
    volar(monkeypatch, reloj, g + choque + [MENU] * 20 + parado("SKRG", 60))
    assert viajes() == ([], ["pendiente", "pendiente"])


def test_un_hueco_corto_sin_posicion_rodando_no_corta_el_vuelo(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    g = guion("SKRG", "SKBO", quieto=0)
    sim = volar(monkeypatch, reloj, g + [MENU] * 4 + [(*P["SKBO"], 60, 1, 0, 1.0)] * 5 + parado("SKBO", 20))
    assert read_history() == []
    volar(monkeypatch, reloj, parado("SKBO", 60), sim)
    assert viajes()[0] == [("SKRG", "SKBO")]


# ---------------------------------------------------------------------------
# Cambiar la hora del juego
# ---------------------------------------------------------------------------
def _atrasar(en, horas=6):
    def cada(s, r, n):
        if n == en:
            s.v["ABSOLUTE_TIME"] -= horas * 3600
            s.v["LOCAL_TIME"] = (s.v["LOCAL_TIME"] - horas * 3600) % 86400
    return cada


def test_atrasar_la_hora_en_vuelo_no_borra_de_donde_saliste(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"), cada=_atrasar(120))
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])
    v = read_history()[0]
    assert v["distance_nm"] == pytest.approx(116, abs=3) and v["takeoff_real"]


def test_atrasar_la_hora_recien_aterrizado_no_pierde_el_vuelo(monkeypatch, reloj):
    g = guion("SKRG", "SKBO")
    volar(monkeypatch, reloj, g, cada=_atrasar(len(g) - 40))
    assert viajes()[0] == [("SKRG", "SKBO")]


def test_reiniciar_el_vuelo_desde_el_juego_cerca_de_la_salida_empieza_de_cero(monkeypatch, reloj):
    """El salto es muy corto para notarlo: lo delata el reloj hacia atrás con el avión otra vez parado en la pista."""
    g = guion("SKRG", "SKBO")[:24] + parado("SKRG", 60)
    volar(monkeypatch, reloj, g, cada=_atrasar(24, horas=0.2))
    assert len(core.route) == 1 and core.state["elapsed_min"] < 1.5
    assert read_history() == []


# ---------------------------------------------------------------------------
# Vuelos largos
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("horas,ritmo", [(3, 1), (10, 1), (10, 4)])
def test_un_vuelo_largo_guarda_la_distancia_y_el_trazo_enteros(reloj, horas, ritmo):
    dt = 1 / 2.3                                       # lecturas de posición por segundo, medidas
    paso, n = 480 / 3600 * dt * ritmo, int(horas * 3600 / ritmo / dt)
    core.state["flight_start"] = reloj.time()
    for i in range(n):
        flight_store.sumar_punto(-40, -170 + i * paso / 60 / 0.7660444, 35000)
        assert len(core.route) <= core.MAX_ROUTE_POINTS
    assert flight_store.archive_flight_to_history()
    v = read_history()[-1]
    assert v["distance_nm"] == pytest.approx(480 * horas, rel=0.005)
    tramos = leer_traza(v["id"])["tramos"]
    assert len(tramos) == 1 and tramos[0][0][:2] == [-40, -170]


def test_adelgazar_el_rastro_conserva_las_curvas_y_las_alturas():
    import math
    lat = lon = 0.0
    for i in range(9000):                              # una espera en óvalo, subiendo
        rumbo = math.radians(i * 3 % 360)
        lat, lon = lat + math.cos(rumbo) * 0.0008, lon + math.sin(rumbo) * 0.0008 + 0.0001
        flight_store.sumar_punto(lat, lon, i * 4)
    r = core.route
    assert len(r) <= core.MAX_ROUTE_POINTS
    assert max(b[2] - a[2] for a, b in zip(r, r[1:])) <= 1100      # el color del trazo va por altura
    vuelta = 120 * 0.0008 * 60 / (2 * math.pi)                      # radio de cada vuelta en NM
    assert max(_haversine_nm(a[0], a[1], b[0], b[1]) for a, b in zip(r, r[1:])) < vuelta


# ---------------------------------------------------------------------------
# La app se cae en pleno vuelo
# ---------------------------------------------------------------------------
def _caida_en_vuelo(monkeypatch, reloj, minutos, sim_nuevo=None):
    """Vuela 80 pasos, la app se cae y cuando vuelve el avión ya avanzó. La ruta es corta: va a la velocidad justa."""
    g = guion("SKRG", "SKBO")
    sim = volar(monkeypatch, reloj, g[:80])
    reloj.avanzar(minutos * 60)
    cerrar_y_abrir()
    if sim_nuevo:
        sim.v.update(sim_nuevo)
    volar(monkeypatch, reloj, g[120:], sim)


@pytest.mark.parametrize("minutos", [2, 20, 90])
def test_la_app_caida_en_vuelo_no_olvida_de_donde_saliste(monkeypatch, reloj, minutos):
    jornada("SKRG", "SKBO", "SKCL")
    _caida_en_vuelo(monkeypatch, reloj, minutos)
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])
    assert read_history()[0]["distance_nm"] == pytest.approx(116, abs=3), "lo volado con la app caída también cuenta"


def test_volver_con_otro_avion_es_otro_vuelo(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    _caida_en_vuelo(monkeypatch, reloj, 20, {"TITLE": b"Pilatus PC-12", "ATC_MODEL": b"PC12", "MAX_GROSS_WEIGHT": 10450.0})
    assert viajes()[1] == ["pendiente", "pendiente"]
    assert _haversine_nm(*core.route[0][:2], *P["SKRG"]) > 20


def test_dejar_un_vuelo_a_medias_no_se_pega_al_del_dia_siguiente(monkeypatch, reloj):
    """Se cerró todo a 2 millas de Bogotá; al otro día sale de Bogotá."""
    jornada("SKBO", "SKCL")
    g = guion("SKRG", "SKBO")
    volar(monkeypatch, reloj, g[:-68])
    assert 0.5 < _haversine_nm(*core.route[-1][:2], *P["SKBO"]) < 2.6
    cerrar_y_abrir(cerrando=True)
    reloj.avanzar(86400)
    volar(monkeypatch, reloj, guion("SKBO", "SKCL"))
    assert viajes() == ([("SKBO", "SKCL")], ["hecho"])


def test_la_espera_en_la_puerta_de_ayer_no_cuenta_en_el_vuelo_de_hoy(monkeypatch, reloj):
    volar(monkeypatch, reloj, parado("SKRG", 1800))
    cerrar_y_abrir(cerrando=True)
    reloj.avanzar(86400)
    abierta = reloj.t
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    v = read_history()[0]
    assert v["start_time"] >= abierta - 1 and v["flight_min"] < 20


# ---------------------------------------------------------------------------
# Archivos ocupados por otro programa en el momento de guardar
# ---------------------------------------------------------------------------
def _en_disco():
    with open(flight_store.HISTORY_FILE, encoding="utf-8") as f:
        return [(v.get("from_icao"), v.get("to_icao")) for v in json.load(f)]


def test_con_el_historial_abierto_en_otro_programa_el_vuelo_no_se_pierde(monkeypatch, reloj):
    """En Windows se puede leer pero no reemplazar: la app decía «guardado» y el vuelo no estaba."""
    flight_store.write_history([{"id": 1, "from_icao": "SKCG", "to_icao": "SKBO", "distance_nm": 350}])
    jornada("SKRG", "SKBO", "SKCL")
    with open(flight_store.HISTORY_FILE, "rb"):
        sim = volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
        assert _en_disco() == [("SKCG", "SKBO")]
        assert viajes() == ([("SKCG", "SKBO"), ("SKRG", "SKBO")], ["hecho", "pendiente"])
        assert core.state["guardado_en"]
        assert leer_traza(read_history()[-1]["id"])
    volar(monkeypatch, reloj, parado("SKBO", 15), sim)
    assert _en_disco() == [("SKCG", "SKBO"), ("SKRG", "SKBO")]
    assert read_history()[-1]["despacho"]["vuelo"] == "AV1"


def test_lo_que_no_entro_al_historial_sigue_ahi_despues_de_cerrar_la_app(monkeypatch, reloj):
    flight_store.write_history([])
    with open(flight_store.HISTORY_FILE, "rb"):
        volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    assert _en_disco() == []
    cerrar_y_abrir()
    assert _en_disco() == [("SKRG", "SKBO")]


def test_borrar_un_vuelo_que_estaba_esperando_no_lo_deja_volver(monkeypatch, reloj, cliente):
    flight_store.write_history([])
    with open(flight_store.HISTORY_FILE, "rb"):
        volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    fid = read_history()[0]["id"]
    assert cliente.post("/api/history/delete?id=%d" % fid).get_json()["ok"] is True
    assert read_history() == [] and _en_disco() == []


def _despacho_ocupado(monkeypatch, reloj, segundos):
    """despacho.json no se deja leer mientras dure (contado desde que se llama)."""
    from server import archivos
    hasta, leer = reloj.t + segundos, archivos.leer_json

    def falla(ruta, *a):
        if ruta.endswith("despacho.json") and reloj.t < hasta:
            raise PermissionError("en uso")
        return leer(ruta, *a)
    monkeypatch.setattr(archivos, "leer_json", falla)


def test_si_el_viaje_no_se_deja_leer_un_momento_el_tramo_cuenta_igual(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    g = guion("SKRG", "SKBO", quieto=80)
    volar(monkeypatch, reloj, g, cada=lambda s, r, n: _despacho_ocupado(monkeypatch, r, 60) if n == len(g) - 78 else None)
    assert viajes() == ([("SKRG", "SKBO")], ["hecho", "pendiente"])


def test_si_el_viaje_no_se_deja_leer_nunca_el_vuelo_se_guarda_igual(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    g = guion("SKRG", "SKBO", quieto=200)
    with monkeypatch.context() as m:
        volar(m, reloj, g, cada=lambda s, r, n: _despacho_ocupado(m, r, 9e9) if n == len(g) - 198 else None)
    assert viajes()[0] == [("SKRG", "SKBO")]
