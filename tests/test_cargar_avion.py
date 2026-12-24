"""El combustible y la carga del plan firmado, puestos en el avión (server/cargar_avion.py)."""
import pytest

import app as appmod
from server import cargar_avion as ca, despacho, plan_vuelo
from simfalso import SimFalso, conectar_sin_bucle, correr_telemetria
from test_plan_vuelo import AP, _est

GAL = {"LEFT_AUX": 228, "RIGHT_AUX": 228, "LEFT_MAIN": 1816, "RIGHT_MAIN": 1816, "CENTER": 2180}
A320 = {"connected": True, "sin_posicion": False, "lat": 6.1645, "lon": -75.4231, "on_ground": True, "gs": 0,
        "aircraft": "Airbus A320 Neo Avianca", "ac_icao": "A20N", "ac_mtow_lb": 174165}


def _sim(obedece=lambda n: True, estaciones=(170, 170, 1000, 3000, 2000), **v):
    sim = SimFalso(FUEL_TOTAL_CAPACITY=float(sum(GAL.values())), FUEL_WEIGHT_PER_GALLON=6.7, **v)
    for t, c in GAL.items():
        sim.v["FUEL_TANK_%s_CAPACITY" % t] = c
        sim.v["FUEL_TANK_%s_QUANTITY" % t] = c / 4
    sim.v["PAYLOAD_STATION_COUNT"] = len(estaciones)
    for i, x in enumerate(estaciones, 1):
        sim.v["PAYLOAD_STATION_WEIGHT:%d" % i] = x
    sim.obedece = obedece
    return sim


class Mando:
    def __init__(self, sim):
        self.sim = sim

    def leer(self, n):
        if n == "FUEL_TOTAL_QUANTITY":
            return sum(self.sim.v["FUEL_TANK_%s_QUANTITY" % t] for t in GAL)
        return self.sim.v.get(n)

    def escribir(self, n, x):
        self.sim.escritos.append((n, x))
        if self.sim.obedece(n):
            self.sim.v[n] = x
        return True


def _cargar(sim, comb=7000, carga=15000):
    return ca.cargar(Mando(sim), {"comb_kg": comb, "carga_kg": carga}, dormir=lambda s: None)


def test_pone_alas_primero_y_mantiene_el_reparto_de_la_carga():
    sim = _sim()
    r = _cargar(sim)
    assert r["comb"] == r["carga"] == "bien"
    gal = {t: sim.v["FUEL_TANK_%s_QUANTITY" % t] for t in GAL}
    assert sum(gal.values()) * 6.7 / ca.LB_KG == pytest.approx(7000)
    assert gal["CENTER"] == 0 and gal["LEFT_MAIN"] == gal["RIGHT_MAIN"]
    w = [sim.v["PAYLOAD_STATION_WEIGHT:%d" % i] for i in range(1, 6)]
    assert w[:2] == [170, 170] and sum(w[2:]) == pytest.approx(15000 * ca.LB_KG) and w[3] == pytest.approx(w[2] * 3)
    _cargar(sim, comb=15000)
    assert sim.v["FUEL_TANK_LEFT_MAIN_QUANTITY"] == 1816 and sim.v["FUEL_TANK_CENTER_QUANTITY"] > 500


def test_si_el_avion_lo_ignora_lo_dice_y_deja_todo_como_estaba():
    # Un avión con su propio sistema: acepta un ala y las demás no
    sim = _sim(obedece=lambda n: "LEFT_MAIN" in n or n.endswith(":3"))
    antes = dict(sim.v)
    r = _cargar(sim)
    assert r["comb"] == r["carga"] == "no" and sim.v == antes


def test_no_toca_nada_si_no_ve_todos_los_tanques_o_no_cabe():
    sim = _sim()
    del sim.v["FUEL_TANK_RIGHT_AUX_CAPACITY"]
    assert ca._combustible(Mando(sim), 7000, None) == "no" and not sim.escritos
    sim = _sim()
    assert ca._combustible(Mando(sim), 60000, None) == "no_cabe" and not sim.escritos


def test_devuelve_la_carga_si_queda_sin_balance():
    sim = _sim(CG_PERCENT=.25, CG_FWD_LIMIT=.15, CG_AFT_LIMIT=.4)
    m, antes = Mando(sim), sim.v["PAYLOAD_STATION_WEIGHT:4"]
    assert ca._carga(m, 15000, lambda s: sim.v.update(CG_PERCENT=.6)) == "balance"
    assert sim.v["PAYLOAD_STATION_WEIGHT:4"] == antes


def _firmado(**cambios):
    est = _est()
    d = plan_vuelo.datos(est, AP, plan_vuelo.candidatos_alterno())
    return plan_vuelo.guardar(est, dict({"respuesta": True, "pistas": {"salida": "01", "llegada": "12R"}, "firmar": True}, **cambios), d)


@pytest.fixture
def vuelo(monkeypatch):
    """El juego con el avión en la puerta de SKRG y el plan firmado; `hechas` cuenta las cargas."""
    sim = _sim()
    conectar_sin_bucle(monkeypatch, sim)
    monkeypatch.setattr(appmod, "_vigia_carga", {"nuevo": False, "quieto": 0, "hecho": None})
    hechas = []
    monkeypatch.setattr(ca, "cargar", lambda m, p, dormir, s=None: hechas.append(p) or dict(p, comb="bien", carga="bien", t=1))
    appmod.state.update(A320)
    despacho.guardar(_firmado())
    return sim, hechas


def _pasadas(n=4):
    for _ in range(n):
        appmod._revisar_carga()


def test_carga_solo_una_vez_y_otra_si_empiezas_el_vuelo_de_nuevo(vuelo):
    _, hechas = vuelo
    _pasadas(2)
    assert not hechas                    # recién aparecido se le da un momento
    _pasadas(6)
    assert len(hechas) == 1
    assert despacho.cargar()["viaje"]["tramos"][0]["plan"]["cargado"]["comb"] == "bien"
    appmod._vigia_carga.update(hecho=None, quieto=0)     # reiniciaste la app: no se repite
    _pasadas(6)
    assert len(hechas) == 1
    appmod.state["sin_posicion"] = True                  # volviste al menú
    _pasadas(1)
    appmod.state["sin_posicion"] = False
    _pasadas(6)
    assert len(hechas) == 2


@pytest.mark.parametrize("vacias, veces", [(range(0), 1), (range(70, 71), 1), (range(70, 90), 2)],
                         ids=["seguido", "un tirón rodando", "el menú de verdad"])
def test_un_tiron_rodando_no_vuelve_a_cargar_el_avion(vuelo, monkeypatch, reloj, vacias, veces):
    """Una sola lectura sin posición es el juego que va lento, no el menú: tomada por menú, el avión se volvía
    a cargar esperando antes de la pista y borraba lo que hubieras echado a mano."""
    sim, hechas = vuelo

    def avanza(sim, r, n):
        sim.v["PLANE_LATITUDE"] = None if n in vacias else 6.1645
        sim.v["GROUND_VELOCITY"] = 15.0 if 60 <= n < 80 else 0.0
        appmod._revisar_carga(dormir=lambda s: None)
    correr_telemetria(monkeypatch, reloj, sim, 130, avanza)
    assert len(hechas) == veces


@pytest.mark.parametrize("cambio", [{"on_ground": False}, {"gs": 12}, {"connected": False}, {"sin_posicion": True},
                                    {"lat": 4.7, "lon": -74.14}, {"aircraft": "PMDG 737-800", "ac_icao": "B738"},
                                    {"aircraft": "Pilatus PC-12", "ac_icao": "PC12", "ac_mtow_lb": 10450}])
def test_no_carga_en_vuelo_ni_rodando_ni_en_otro_avion_o_aeropuerto(vuelo, cambio):
    appmod.state.update(cambio)
    _pasadas(6)
    assert not vuelo[1]


def test_no_carga_en_el_menu_ni_sin_firma_ni_en_modo_hermano(vuelo, monkeypatch):
    sim, hechas = vuelo
    monkeypatch.setattr(ca, "en_el_avion", lambda m: False)
    _pasadas(6)
    assert not hechas
    monkeypatch.setattr(ca, "en_el_avion", lambda m: True)
    monkeypatch.setattr(appmod.cabina._pasajeros, "perfil_vuelo", "casual_hermano")
    _pasadas(6)
    assert not hechas
    monkeypatch.setattr(appmod.cabina._pasajeros, "perfil_vuelo", "carrera")
    despacho.guardar(_est())
    _pasadas(6)
    assert not hechas


def test_el_boton_carga_o_dice_por_que_no(vuelo, cliente):
    _, hechas = vuelo
    r = cliente.post("/api/despacho/cargar").get_json()
    assert r["ok"] and r["plan"]["cargado"]["carga"] == "bien" and len(hechas) == 1
    appmod.state["on_ground"] = False
    r = cliente.post("/api/despacho/cargar")
    assert r.status_code == 409 and "quieto en tierra" in r.get_json()["motivo"]
    despacho.guardar(_est())
    assert "firma el plan" in cliente.post("/api/despacho/cargar").get_json()["motivo"]
    assert len(hechas) == 1


def test_el_mando_escribe_y_lee_la_camara(monkeypatch):
    sim = SimFalso(**{"CAMERA STATE": 12})
    conectar_sin_bucle(monkeypatch, sim)
    m = appmod._Mando()
    assert m.escribir("FUEL_TANK_CENTER_QUANTITY", 5.0) and sim.escritos == [("FUEL_TANK_CENTER_QUANTITY", 5.0)]
    assert ca.en_el_avion(m) is False
    sim.v["CAMERA STATE"] = 2
    assert ca.en_el_avion(m) is True


def test_en_la_pantalla_de_carga_una_lectura_vacia_no_cuenta_como_estar_en_el_avion():
    # Justo ahí es cuando el juego contesta tarde
    vistas = iter([None, 12, 12])
    m = Mando(_sim())
    m.leer = lambda n: next(vistas)
    assert ca.en_el_avion(m) is False
    m.leer = lambda n: None              # un juego que no la da: se cree que sí
    assert ca.en_el_avion(m) is True
