"""app.py — telemetry_loop() contra un simulador falso (ver simfalso.py).

Acá corre el bucle REAL de la app, vuelta por vuelta, mientras la prueba "vuela" el avión.
Cada vuelta dura 0,1 s del reloj falso (el sleep del final del bucle).
"""
import math

import pytest

import app as appmod
from server import core
from server.flight_store import read_history
from server.geo import _haversine_nm
from simfalso import SimFalso, correr_telemetria


def correr(monkeypatch, reloj, sim, vueltas, al_avanzar=None):
    return correr_telemetria(monkeypatch, reloj, sim, vueltas, al_avanzar)


# ---------------------------------------------------------------------------
# Lo que llega al panel
# ---------------------------------------------------------------------------
def test_con_el_sim_respondiendo_la_app_se_marca_conectada(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(), 2)
    assert core.state["connected"] is True


def test_la_posicion_del_avion_llega_tal_cual(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(PLANE_LATITUDE=4.7016, PLANE_LONGITUDE=-74.1469), 2)
    assert (core.state["lat"], core.state["lon"]) == (4.7016, -74.1469)


@pytest.mark.parametrize("grados", [0, 1, 45, 90, 135, 180, 225, 270, 315, 359])
def test_el_rumbo_llega_en_radianes_y_se_muestra_en_grados(monkeypatch, reloj, grados):
    correr(monkeypatch, reloj, SimFalso(PLANE_HEADING_DEGREES_TRUE=math.radians(grados)), 2)
    assert core.state["heading"] == pytest.approx(grados % 360, abs=1e-6)


@pytest.mark.parametrize("radianes,grados", [(-0.5, 270 + 1.35211), (2 * math.pi, 0), (7.0, 41.07)])
def test_rumbos_fuera_de_rango_se_normalizan_entre_0_y_360(monkeypatch, reloj, radianes, grados):
    correr(monkeypatch, reloj, SimFalso(PLANE_HEADING_DEGREES_TRUE=radianes), 2)
    assert core.state["heading"] == pytest.approx(math.degrees(radianes) % 360, abs=1e-6)
    assert 0 <= core.state["heading"] < 360


@pytest.mark.parametrize("grados", [-30, -10, 0, 10, 25, 45])
def test_el_banqueo_llega_en_radianes_y_se_muestra_en_grados(monkeypatch, reloj, grados):
    correr(monkeypatch, reloj, SimFalso(PLANE_BANK_DEGREES=math.radians(grados)), 2)
    assert core.state["bank"] == pytest.approx(grados)


@pytest.mark.parametrize("valor,esperado", [(1, True), (0, False), (1.0, True), (0.0, False)])
def test_en_tierra_se_convierte_a_verdadero_o_falso(monkeypatch, reloj, valor, esperado):
    correr(monkeypatch, reloj, SimFalso(SIM_ON_GROUND=valor), 2)
    assert core.state["on_ground"] is esperado


def test_velocidades_altura_y_vs_llegan_al_panel(monkeypatch, reloj):
    sim = SimFalso(INDICATED_ALTITUDE=35000.0, GROUND_VELOCITY=460.0, AIRSPEED_INDICATED=280.0,
                   VERTICAL_SPEED=-1500.0, AIRSPEED_MACH=0.78, SIM_ON_GROUND=0)
    correr(monkeypatch, reloj, sim, 2)
    s = core.state
    assert (s["alt"], s["gs"], s["ias"], s["vs"], s["mach"]) == (35000.0, 460.0, 280.0, -1500.0, 0.78)


def test_las_luces_llegan_como_verdadero_o_falso(monkeypatch, reloj):
    sim = SimFalso(LIGHT_LANDING=1, LIGHT_BEACON=0, LIGHT_STROBE=1, LIGHT_NAV=0, LIGHT_TAXI=1)
    correr(monkeypatch, reloj, sim, 2)
    assert core.state["lights"] == {"landing": True, "beacon": False, "strobe": True, "nav": False, "taxi": True}


@pytest.mark.parametrize("modelo,esperado", [
    (b"A20N", "A20N"), (b"B738", "B738"), (b"TT:ATCCOM.AC_MODEL A320.0.text", "A320"),
    (b"TT:ATCCOM.AC_MODEL_B748.0.text", "B748"), (b"ATCCOM.AC_MODEL C172.0.text", "C172"),
    (b"a20n", "A20N"), (b"A20N\x00\x00\x00", "A20N"), (b"cualquier cosa larga", None), (b"", None),
])
def test_el_codigo_icao_del_avion_sale_de_atc_model(monkeypatch, reloj, modelo, esperado):
    correr(monkeypatch, reloj, SimFalso(ATC_MODEL=modelo), 2)
    assert core.state["ac_icao"] == esperado


def test_el_nombre_del_avion_llega_sin_bytes_ni_relleno(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(TITLE=b"Boeing 747-8i Lufthansa\x00\x00"), 2)
    assert core.state["aircraft"] == "Boeing 747-8i Lufthansa"


@pytest.mark.parametrize("motor,cantidad", [(0, 1), (1, 2), (1, 4), (5, 2), (3, 1)])
def test_tipo_y_cantidad_de_motores_son_enteros(monkeypatch, reloj, motor, cantidad):
    correr(monkeypatch, reloj, SimFalso(ENGINE_TYPE=float(motor), NUMBER_OF_ENGINES=float(cantidad)), 2)
    assert core.state["eng_type"] == motor and core.state["eng_count"] == cantidad


@pytest.mark.parametrize("combustible,consumo_motor,motores,autonomia", [
    (2000.0, 300.0, 2, 200.0), (600.0, 300.0, 2, 60.0), (100.0, 10.0, 1, 600.0), (5000.0, 1250.0, 4, 60.0),
])
def test_la_autonomia_es_combustible_dividido_consumo(monkeypatch, reloj, combustible, consumo_motor,
                                                      motores, autonomia):
    v = {"FUEL_TOTAL_QUANTITY": combustible, "NUMBER_OF_ENGINES": motores}
    for i in range(1, 5):
        v["ENG_FUEL_FLOW_GPH:%d" % i] = consumo_motor if i <= motores else 999.0
    correr(monkeypatch, reloj, SimFalso(**v), 2)
    assert core.state["fuel_flow_gph"] == pytest.approx(consumo_motor * motores)
    assert core.state["endurance_min"] == pytest.approx(autonomia)


def test_con_motores_apagados_no_hay_autonomia(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(**{"ENG_FUEL_FLOW_GPH:1": 0.0, "ENG_FUEL_FLOW_GPH:2": 0.0}), 2)
    assert core.state["endurance_min"] is None and core.state["fuel_flow_gph"] is None


def test_la_altura_maxima_solo_sube(monkeypatch, reloj):
    alturas = [8000, 15000, 31000, 33000, 20000, 9000]

    def mover(sim, r, n):
        sim.v["INDICATED_ALTITUDE"] = float(alturas[min(n, len(alturas) - 1)])
    correr(monkeypatch, reloj, SimFalso(INDICATED_ALTITUDE=8000.0), len(alturas), mover)
    assert core.state["max_alt"] == 33000


# ---------------------------------------------------------------------------
# Conexión
# ---------------------------------------------------------------------------
def test_en_el_menu_sin_posicion_no_se_da_por_desconectado(monkeypatch, reloj):
    core.state["connected"] = True
    sim = SimFalso(PLANE_LATITUDE=None, PLANE_LONGITUDE=None)
    correr(monkeypatch, reloj, sim, 20)
    assert core.state["connected"] is True
    assert sim.conexiones == 1                          # no reconectó
    assert core.state["sin_posicion"] is True           # y la cabina sabe que no hay avión


def test_al_cargar_un_vuelo_deja_de_estar_sin_posicion(monkeypatch, reloj):
    core.state["sin_posicion"] = True
    correr(monkeypatch, reloj, SimFalso(), 2)
    assert core.state["sin_posicion"] is False


@pytest.mark.parametrize("fallos", [1, 2, 3, 4])
def test_menos_de_5_fallos_seguidos_no_desconecta(monkeypatch, reloj, fallos):
    sim = SimFalso()

    def caer(s, r, n):
        s.fallar = 2 <= n < 2 + fallos
    correr(monkeypatch, reloj, sim, 2 + fallos + 2, caer)
    assert core.state["connected"] is True
    assert sim.conexiones == 1


@pytest.mark.parametrize("fallos", [5, 6, 10])
def test_5_fallos_seguidos_dan_por_cerrado_el_sim_y_reconecta(monkeypatch, reloj, fallos):
    sim = SimFalso(TITLE=b"A320")

    def caer(s, r, n):
        s.fallar = 2 <= n < 2 + fallos
    correr(monkeypatch, reloj, sim, 2 + 5, caer)           # justo después del 5º fallo
    assert core.state["connected"] is False
    assert core.state["aircraft"] is None                  # al volver puede haber otro avión


def test_despues_de_caerse_vuelve_a_conectar_solo(monkeypatch, reloj):
    sim = SimFalso()

    def caer(s, r, n):
        s.fallar = 2 <= n < 7
    correr(monkeypatch, reloj, sim, 12, caer)
    assert core.state["connected"] is True
    assert sim.conexiones == 2


def test_sin_libreria_simconnect_la_app_queda_desconectada_sin_romper(monkeypatch, reloj):
    from simfalso import Basta
    monkeypatch.setattr(appmod, "SIMCONNECT_AVAILABLE", False)
    cuenta = {"n": 0}

    def sleep(s):
        cuenta["n"] += 1
        if cuenta["n"] > 2:
            raise Basta()
    reloj.sleep = sleep
    with pytest.raises(Basta):
        appmod.telemetry_loop()
    assert core.state["connected"] is False


# ---------------------------------------------------------------------------
# Rastro y distancia
# ---------------------------------------------------------------------------
def _volar_recto(nm_por_vuelta, rumbo=90):
    def mover(sim, r, n):
        sim.mover_nm(nm_por_vuelta, rumbo)
    return mover


@pytest.mark.parametrize("vueltas", [5, 20, 100])
def test_si_el_avion_no_se_mueve_el_rastro_no_crece(monkeypatch, reloj, vueltas):
    correr(monkeypatch, reloj, SimFalso(), vueltas)
    assert len(core.route) == 1


@pytest.mark.parametrize("vueltas", [10, 50, 200])
def test_si_el_avion_se_mueve_cada_lectura_suma_un_punto(monkeypatch, reloj, vueltas):
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), vueltas, _volar_recto(0.0125))
    assert len(core.route) == vueltas


@pytest.mark.parametrize("nm_por_vuelta,rumbo", [(0.0125, 90), (0.0125, 0), (0.01, 45), (0.005, 200)])
def test_la_distancia_volada_es_la_suma_del_rastro(monkeypatch, reloj, nm_por_vuelta, rumbo):
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 200,
           _volar_recto(nm_por_vuelta, rumbo))
    r = core.route
    suma = sum(_haversine_nm(r[i][0], r[i][1], r[i + 1][0], r[i + 1][1]) for i in range(len(r) - 1))
    assert core.state["distance_nm"] == pytest.approx(suma, rel=1e-9)
    assert core.state["distance_nm"] == pytest.approx(nm_por_vuelta * 199, rel=0.02)


def test_moverse_menos_de_5_metros_no_agrega_punto(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(), 30, _volar_recto(0.0001))     # 0.18 m por vuelta
    assert len(core.route) == 1


def test_un_teletransporte_reinicia_el_vuelo(monkeypatch, reloj):
    def mover(sim, r, n):
        if n < 30:
            sim.mover_nm(0.0125, 90)
        elif n == 30:
            sim.v["PLANE_LATITUDE"], sim.v["PLANE_LONGITUDE"] = 10.44, -75.51    # a Cartagena
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 32, mover)
    assert len(core.route) == 1
    assert core.route[0][:2] == [10.44, -75.51]
    assert core.state["distance_nm"] == 0.0


@pytest.mark.parametrize("sim_rate", [1, 2, 4, 8, 16])
def test_volar_rapido_con_sim_rate_alto_no_parece_teletransporte(monkeypatch, reloj, sim_rate):
    # A 500 kt con sim rate N, en 0,1 s reales se recorren 500/3600*N*0,1 NM
    nm = 500 / 3600.0 * sim_rate * 0.1
    sim = SimFalso(GROUND_VELOCITY=500.0, SIMULATION_RATE=float(sim_rate), SIM_ON_GROUND=0)
    correr(monkeypatch, reloj, sim, 300, _volar_recto(nm))
    assert len(core.route) == 300


@pytest.mark.parametrize("sim_rate,segundos_sin_respuesta", [(4, 3), (8, 3), (16, 4), (16, 2)])
def test_si_el_sim_no_responde_unos_segundos_con_sim_rate_alto_no_se_reinicia_el_vuelo(
        monkeypatch, reloj, sim_rate, segundos_sin_respuesta):
    """Al volver, el avión está varias millas más adelante: es vuelo acelerado, no un salto."""
    sim = SimFalso(GROUND_VELOCITY=500.0, SIMULATION_RATE=float(sim_rate), SIM_ON_GROUND=0)
    ultimo = {"t": reloj.t}

    def mover(s, r, n):
        dt = r.t - ultimo["t"]
        ultimo["t"] = r.t
        s.mover_nm(500 / 3600.0 * sim_rate * dt, 90)       # lo que avanzó de verdad
        s.fallar = 20 <= n < 20 + segundos_sin_respuesta     # cada fallo duerme 1 s
    correr(monkeypatch, reloj, sim, 40, mover)
    assert len(core.route) > 20, "el rastro se borró: tomó el vuelo acelerado por un teletransporte"


def test_si_falla_una_lectura_del_sim_rate_se_usa_la_ultima_buena(monkeypatch, reloj):
    nm = 500 / 3600.0 * 8 * 0.1
    sim = SimFalso(GROUND_VELOCITY=500.0, SIMULATION_RATE=8.0, SIM_ON_GROUND=0)

    def mover(s, r, n):
        s.mover_nm(nm, 90)
        s.v["SIMULATION_RATE"] = None if 20 <= n < 40 else 8.0
    correr(monkeypatch, reloj, sim, 60, mover)
    assert len(core.route) == 60


def test_el_rastro_nunca_pasa_de_6000_puntos(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 9000, _volar_recto(0.0125))
    assert len(core.route) <= core.MAX_ROUTE_POINTS


def test_al_recortar_el_rastro_lo_reciente_queda_entero(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 6500, _volar_recto(0.0125))
    ultimos = core.route[-500:]
    pasos = [_haversine_nm(a[0], a[1], b[0], b[1]) for a, b in zip(ultimos, ultimos[1:])]
    assert max(pasos) == pytest.approx(0.0125, rel=0.05)    # sin huecos en lo reciente


def test_al_recortar_el_rastro_se_conservan_el_primer_y_el_ultimo_punto(monkeypatch, reloj):
    sim = SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0)
    inicio = (sim.v["PLANE_LATITUDE"], sim.v["PLANE_LONGITUDE"])
    correr(monkeypatch, reloj, sim, 6500, _volar_recto(0.0125))
    assert tuple(core.route[0][:2]) == inicio
    assert core.route[-1][:2] == [sim.v["PLANE_LATITUDE"], sim.v["PLANE_LONGITUDE"]] or \
        _haversine_nm(*core.route[-1][:2], sim.v["PLANE_LATITUDE"], sim.v["PLANE_LONGITUDE"]) < 0.02


# ---------------------------------------------------------------------------
# Tiempo de vuelo (reloj del simulador)
# ---------------------------------------------------------------------------
def _reloj_sim(seg_por_vuelta):
    def mover(sim, r, n):
        sim.v["ABSOLUTE_TIME"] += seg_por_vuelta
    return mover


@pytest.mark.parametrize("vueltas,seg", [(60, 1.0), (120, 0.5), (100, 4.0), (30, 10.0)])
def test_el_tiempo_de_vuelo_sigue_al_reloj_del_simulador(monkeypatch, reloj, vueltas, seg):
    correr(monkeypatch, reloj, SimFalso(), vueltas, _reloj_sim(seg))
    # la primera vuelta solo ancla el reloj; las demás suman
    assert core.state["elapsed_min"] == pytest.approx((vueltas - 1) * seg / 60.0, rel=0.05)


def test_con_el_juego_en_pausa_el_tiempo_no_avanza(monkeypatch, reloj):
    sim = SimFalso()

    def mover(s, r, n):
        s.paused = n >= 10
        s.v["ABSOLUTE_TIME"] += 1.0                # aunque el reloj del sim siguiera
    correr(monkeypatch, reloj, sim, 100, mover)
    assert core.state["elapsed_min"] == pytest.approx(9 / 60.0, abs=0.02)
    assert core.state["pausado"] is True


def test_si_el_reloj_del_sim_se_congela_el_tiempo_no_avanza(monkeypatch, reloj):
    correr(monkeypatch, reloj, SimFalso(), 100, _reloj_sim(0.0))
    assert core.state["elapsed_min"] == 0


@pytest.mark.parametrize("salto", [120, 600, 3600])
def test_adelantar_la_hora_del_sim_no_suma_ese_salto(monkeypatch, reloj, salto):
    def mover(s, r, n):
        s.v["ABSOLUTE_TIME"] += salto if n == 10 else 1.0
    correr(monkeypatch, reloj, SimFalso(), 20, mover)
    assert core.state["elapsed_min"] < 1


@pytest.mark.parametrize("atras", [301, 600, 3600])
def test_si_el_reloj_vuelve_mas_de_5_minutos_atras_y_aparece_parado_es_un_vuelo_reiniciado(monkeypatch, reloj, atras):
    def mover(s, r, n):
        if n < 30:
            s.mover_nm(0.0125, 90)
        s.v["ABSOLUTE_TIME"] += -atras if n == 30 else 1.0
        if n == 30:
            s.v.update(SIM_ON_GROUND=1, GROUND_VELOCITY=0.0)
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 35, mover)
    assert len(core.route) < 10
    assert core.state["elapsed_min"] < 0.1


def test_atrasar_la_hora_volando_no_es_reiniciar_el_vuelo(monkeypatch, reloj):
    """Desde el menú de la hora del juego: antes borraba el rastro y de dónde habías salido (2026-12-24)."""
    def mover(s, r, n):
        s.mover_nm(0.0125, 90)
        s.v["ABSOLUTE_TIME"] += -3600 if n == 30 else 1.0
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 35, mover)
    assert len(core.route) == 35
    assert core.state["elapsed_min"] == pytest.approx(33 / 60, abs=0.05)


@pytest.mark.parametrize("atras", [10, 60, 299])
def test_un_retroceso_chico_del_reloj_no_reinicia_el_vuelo(monkeypatch, reloj, atras):
    def mover(s, r, n):
        s.mover_nm(0.0125, 90)
        s.v["ABSOLUTE_TIME"] += -atras if n == 30 else 1.0
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIM_ON_GROUND=0), 35, mover)
    assert len(core.route) == 35


def test_sin_absolute_time_se_usa_la_hora_local_y_cruza_medianoche(monkeypatch, reloj):
    sim = SimFalso(ABSOLUTE_TIME=None, LOCAL_TIME=86400.0 - 30)

    def mover(s, r, n):
        s.v["LOCAL_TIME"] = (s.v["LOCAL_TIME"] + 1.0) % 86400
    correr(monkeypatch, reloj, sim, 61, mover)
    assert core.state["elapsed_min"] == pytest.approx(1.0, rel=0.05)


def test_si_absolute_time_falla_un_rato_no_se_reinicia_el_vuelo(monkeypatch, reloj):
    """Bug viejo ya arreglado: mezclar ABSOLUTE_TIME con LOCAL_TIME daba un 'salto atrás'."""
    def mover(s, r, n):
        s.mover_nm(0.05, 90)
        s.v["ABSOLUTE_TIME"] = None if 20 <= n < 25 else 63_000_000_000.0 + n
        s.v["LOCAL_TIME"] = 36000.0 + n
    correr(monkeypatch, reloj, SimFalso(GROUND_VELOCITY=450.0, SIMULATION_RATE=4.0, SIM_ON_GROUND=0), 40, mover)
    assert len(core.route) == 40


# ---------------------------------------------------------------------------
# Un vuelo completo de punta a punta: SKRG -> SKBO, y se guarda solo
# ---------------------------------------------------------------------------
def test_vuelo_completo_rionegro_bogota_queda_en_el_historial(monkeypatch, reloj, nav_colombia):
    skrg, skbo = (6.1645, -75.4231), (4.7016, -74.1469)
    rumbo = 138.0
    sim = SimFalso(PLANE_LATITUDE=skrg[0], PLANE_LONGITUDE=skrg[1], SIM_ON_GROUND=1,
                   FUEL_TOTAL_QUANTITY=2000.0)
    fase = {"aterrizo_en": None}

    def volar(s, r, n):
        s.v["ABSOLUTE_TIME"] += 0.1 * 8          # sim rate x8
        s.v["SIMULATION_RATE"] = 8.0
        la, lo = s.v["PLANE_LATITUDE"], s.v["PLANE_LONGITUDE"]
        falta = _haversine_nm(la, lo, *skbo)
        if n < 20:                                # en plataforma
            return
        if fase["aterrizo_en"] is None and falta > 1.0:
            s.v["SIM_ON_GROUND"] = 0
            s.v["GROUND_VELOCITY"] = 450.0
            s.v["INDICATED_ALTITUDE"] = 25000.0
            s.v["VERTICAL_SPEED"] = -150.0 if falta < 5 else 0.0
            s.v["FUEL_TOTAL_QUANTITY"] -= 0.05
            paso = min(falta, 450 / 3600.0 * 8 * 0.1)
            from server.geo import _bearing
            s.mover_nm(paso, _bearing(la, lo, *skbo))
        else:                                     # en tierra en Bogotá, frenando y quieto
            if fase["aterrizo_en"] is None:
                fase["aterrizo_en"] = n
            s.v["SIM_ON_GROUND"] = 1
            s.v["VERTICAL_SPEED"] = 0.0
            s.v["GROUND_VELOCITY"] = 0.0

    # ~116 NM a 450 kt x8 = 0,1 NM por vuelta -> ~1170 vueltas; + 60 s quieto = 600 vueltas
    correr(monkeypatch, reloj, sim, 2000, volar)
    h = read_history()
    assert len(h) == 1, "el vuelo tenía que guardarse solo al quedar quieto en Bogotá"
    v = h[0]
    assert (v["from_icao"], v["to_icao"]) == ("SKRG", "SKBO")
    assert v["distance_nm"] == pytest.approx(116, abs=3)
    assert v["max_alt_ft"] == 25000
    assert v["landing_fpm"] == -150
    assert v["fuel_used_gal"] is not None and v["fuel_used_gal"] > 0
    assert v["flight_min"] > 0
    assert core.state["guardado_en"] is not None


def test_reiniciar_la_app_en_pleno_vuelo_no_borra_el_rastro(monkeypatch, reloj):
    """2026-12-22: al volver a abrirla volando a 8x, el avance normal parecía un teletransporte."""
    from server import flight_store
    sim = SimFalso(GROUND_VELOCITY=490.0, SIMULATION_RATE=8.0, SIM_ON_GROUND=0)
    lat, lon = sim.v["PLANE_LATITUDE"], sim.v["PLANE_LONGITUDE"]
    core.route[:] = [[lat - 0.02 * i, lon, 34000] for i in range(50, 0, -1)]
    core.state.update(distance_nm=749.0, flight_start=123.0)
    monkeypatch.setattr(flight_store, "reanudado", {"guardado_t": reloj.t - 20, "fuel_despegue": 3433.0})
    sim.mover_nm(490 / 3600.0 * 8 * 20, 0)
    correr(monkeypatch, reloj, sim, 10, _volar_recto(0.1))
    assert len(core.route) > 50 and core.state["distance_nm"] > 749.0
    assert core.state["flight_start"] == 123.0 and core.state["fuel_despegue"] == 3433.0
