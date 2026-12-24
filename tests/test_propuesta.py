"""Lo que contó el usuario en PROPUESTRA.txt (2026-12-23): sin desembarque por rodar ligero, opinar de la
comida antes de tenerla, el avión "lleno" a medias y los horarios que no seguían al reloj del juego."""
import pytest

from server import despacho, fases, pasajeros, plan_vuelo
from test_plan_vuelo import AP, _est

LEJOS = {"lat": 4.71, "lon": -74.14, "alt": 8000, "agl": 0, "vs": 0.0, "on_ground": True}


def _det(fase):
    d = fases.DetectorFases()
    d.fase, d.desde, d.t_real, d.ultimo_pos, d.ultimo_t = fase, 0.0, 0.0, (4.71, -74.14), 0.0
    return d


def _pasar(d, desde, n, **m):
    return [e for s in range(desde, desde + n) for e in d.paso(dict(LEJOS, **m), float(s))]


def test_rodar_ligero_a_la_puerta_termina_en_llegada():
    d = _det("rodaje_llegada")
    assert not _pasar(d, 1, 30, gs=48.0, motores=2)
    assert any(e.get("fase") == "llegada" and e["parking_confirmado"] for e in _pasar(d, 31, 25, gs=0.0, motores=0))


def test_parar_en_la_calle_de_rodaje_y_seguir_no_es_otro_vuelo():
    d = _det("rodaje_llegada")
    _pasar(d, 1, 25, gs=0.0, motores=2)
    assert d.fase == "rodaje_llegada"         # un ratico quieto no es la puerta (2026-12-24)
    _pasar(d, 26, 60, gs=0.0, motores=2)
    assert d.fase == "llegada" and d.vuelos == 1
    evs = _pasar(d, 86, 12, gs=15.0, motores=2)
    assert d.fase == "rodaje_llegada" and not any(e.get("nuevo_vuelo") for e in evs)
    evs = _pasar(d, 100, 25, gs=0.0, motores=0)
    assert d.fase == "llegada" and d.vuelos == 1 and not any(e.get("silencioso") for e in evs)
    _pasar(d, 126, 190, gs=0.0, motores=0)
    assert d.fase == "puerta"


def test_la_comida_se_comenta_cuando_ya_llego():
    p = pasajeros.Pasajeros()
    m = {"lat": 4.7, "lon": -74.1, "on_ground": False, "alt": 35000, "agl": 35000, "gs": 440, "ias": 280, "vs": 0, "sim_rate": 1, "ac_icao": "A20N"}
    ctx = {"tipo": "A20N", "idioma": "es"}
    dichos = []
    for s in range(1, 420):
        for c in p.paso(m, float(s), "crucero", [], ["servicio"] if s == 10 else [], ctx) or []:
            if c.get("clave") == "servicio":
                dichos.append(s)
    assert len(dichos) == 1 and dichos[0] >= 360


def test_en_navidad_el_plan_llena_el_avion_y_no_cambia_despues():
    est = _est(destino="SKSP")
    cand = plan_vuelo.candidatos_alterno()
    d = plan_vuelo.datos(est, AP, cand, {"clave": "navidad"})
    assert d["pax"] >= .92 * len(pasajeros.asientos_de("A20N"))
    est = plan_vuelo.guardar(est, {"respuesta": True}, d)
    assert plan_vuelo.datos(est, AP, cand)["pax"] == d["pax"]


@pytest.fixture
def reloj():
    despacho._reloj_horario.update(hora=None, t=None)
    yield
    despacho._reloj_horario.update(hora=None, t=None)


def _std():
    t = despacho.cargar()["viaje"]["tramos"][0]
    return t["std"], t["sta"], t["bloque_min"]


def test_el_horario_sigue_al_reloj_del_juego(cliente, reloj):
    m = dict(LEJOS, connected=True, sim_rate=1.0)
    est = _est()
    for t in est["viaje"]["tramos"]:
        t["std"] = t["sta"] = None              # pedido en el menú: sin hora
    despacho.guardar(est)
    assert despacho.horario_al_dia(dict(m, local_time=54000), "puerta", 1.0)
    std, sta, blq = _std()
    assert std == 54600 and sta == std + blq * 60
    # Esperar en la puerta no lo corre: salir tarde es tarde
    assert not any(despacho.horario_al_dia(dict(m, local_time=54000 + s), "puerta", 1.0 + s) for s in range(1, 4000, 5))
    assert _std()[0] == 54600
    # Cambiar la hora del juego sí
    assert despacho.horario_al_dia(dict(m, local_time=30000), "puerta", 4001.0)
    assert _std()[0] == 30600
    # Rodando ya no
    assert not despacho.horario_al_dia(dict(m, local_time=60000), "rodaje_salida", 4002.0)
    assert _std()[0] == 30600


def test_empezando_en_la_pista_se_sale_ya(cliente, reloj):
    m = dict(LEJOS, connected=True, sim_rate=1.0)
    despacho.guardar(_est())
    assert despacho.horario_al_dia(dict(m, local_time=54030), "rodaje_salida", 1.0, en_pista=True)
    assert _std()[0] == 54000
    # Quedarse en la pista no lo vuelve a correr
    assert not any(despacho.horario_al_dia(dict(m, local_time=54030 + s), "rodaje_salida", 1.0 + s, en_pista=True)
                   for s in range(1, 2000, 5))
    # Un viaje pedido estando en la pista nace para dentro de 10 minutos: también sale ya
    est = despacho.cargar()
    despacho.poner_en_hora(est, 56100)
    despacho.guardar(est)
    assert despacho.horario_al_dia(dict(m, local_time=56040), "rodaje_salida", 2011.0, en_pista=True)
    assert _std()[0] == 56040
