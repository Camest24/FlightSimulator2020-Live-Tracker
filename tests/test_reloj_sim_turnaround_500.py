"""Fase 8: Suite parametrizada determinista (576 casos + prueba de integración)
de reloj dual (sim_time_s vs. monotónico), turnaround de 30 min y protección ante saltos."""
import math
import pytest

from server import pasajeros


def _hhmm(h, m):
    return float(h * 3600 + m * 60)


_HORAS_INICIO = (
    ("2330", _hhmm(23, 30)),
    ("2355", _hhmm(23, 55)),
    ("2359", _hhmm(23, 59)),
    ("0000", _hhmm(0, 0)),
    ("0005", _hhmm(0, 5)),
    ("0559", _hhmm(5, 59)),
    ("1800", _hhmm(18, 0)),
    ("2159", _hhmm(21, 59)),
)

# 18 deltas numéricos + 6 entradas corruptas = 24 entradas
_DELTAS_Y_CORRUPTOS = (
    ("neg_3600", -3600),
    ("neg_300", -300),
    ("neg_1", -1),
    ("cero", 0),
    ("d_1", 1),
    ("d_10", 10),
    ("d_60", 60),
    ("d_299", 299),
    ("d_1499", 1499),
    ("d_1500", 1500),
    ("d_1799", 1799),
    ("d_1800", 1800),
    ("d_2100", 2100),
    ("d_2700", 2700),
    ("d_3600", 3600),
    ("d_7200", 7200),
    ("d_21600", 21600),
    ("ext_43201", 43201),
    ("ext_86400", 86400),
    ("ext_999999", 999999),
    ("bad_none", None),
    ("bad_empty", ""),
    ("bad_str", "abc"),
    ("bad_nan", float("nan")),
)

_ESTADOS_OP = (
    ("parking", True, True),
    ("tierra_sin_pk", True, False),
    ("vuelo", False, False),
)


# 8 horas x 24 deltas/corruptos x 3 estados = 576 casos deterministas
def _generar_576_casos():
    casos = []
    idx = 0
    for h_lbl, h_seg in _HORAS_INICIO:
        for d_lbl, delta in _DELTAS_Y_CORRUPTOS:
            for e_lbl, en_tierra, parking in _ESTADOS_OP:
                idx += 1
                casos.append(pytest.param(
                    idx, h_seg, d_lbl, delta, en_tierra, parking,
                    id=f"r{idx:03d}_{h_lbl}_{d_lbl}_{e_lbl}",
                ))
    return casos


CASOS_576 = _generar_576_casos()
assert len(CASOS_576) == 576


@pytest.mark.parametrize("caso_id,h_seg,d_lbl,delta,en_tierra,parking", CASOS_576)
def test_reloj_sim_576_casos(caso_id, h_seg, d_lbl, delta, en_tierra, parking):
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=3000 + caso_id)
    p.modo = "comercial"
    p.asientos = {"1A": 2, "4C": -4}
    p.nombres = {"1A": "Ana Torres", "4C": "Luis Mejía"}
    p.perfiles = {"1A": "frecuente", "4C": "nervioso"}
    p.parking_confirmado = parking
    p.nivel_fatiga = 0.45
    p._esp_ult_t = 500.0
    p._hito_ult_t = 500.0

    # Inicializar reloj del simulador en h_seg
    ev0, _ = p.procesar_reloj_sim(h_seg, en_tierra=en_tierra, parking_confirmado=parking, t_mono=500.0)
    assert ev0["aceptar"] is True and p.sim_time_s == h_seg

    # Construir sim_nuevo según tipo de entrada
    if d_lbl.startswith("bad_"):
        sim_nuevo = delta
    elif d_lbl.startswith("ext_"):
        sim_nuevo = h_seg + delta
    elif delta < 0:
        sim_nuevo = (h_seg + delta) % 86400.0
    else:
        sim_nuevo = (h_seg + delta) % 86400.0

    ev, com = p.procesar_reloj_sim(sim_nuevo, en_tierra=en_tierra, parking_confirmado=parking, t_mono=505.0)

    # Invariantes globales: cero excepciones, cero duraciones negativas o NaN, fatiga acotada
    assert math.isfinite(ev["delta_s"]) and ev["delta_s"] >= 0.0
    assert math.isfinite(p.nivel_fatiga) and 0.0 <= p.nivel_fatiga <= 1.0
    assert p.sim_time_s is not None and 0.0 <= p.sim_time_s < 86400.0

    if d_lbl.startswith("bad_"):
        assert ev["tipo"] == "invalido" and ev["aceptar"] is False
        assert p.sim_time_s == h_seg
        assert p._esp_ult_t == 500.0
    elif d_lbl.startswith("ext_"):
        assert ev["tipo"] == "salto_extremo" and ev["aceptar"] is False
        assert p.sim_time_s == h_seg
        assert p._esp_ult_t == 500.0
    elif delta < 0:
        assert ev["tipo"] == "salto_atras" and ev["aceptar"] is False
        assert p.sim_time_s == h_seg
        assert p.alerta_reloj_sim is not None
        assert p._esp_ult_t == 500.0
    elif not en_tierra and delta > pasajeros.DELTA_NORMAL_MAX_S:
        # En vuelo jamás marca escala ni parking_confirmado, ni rompe cooldowns monotónicos
        assert ev["tipo"] == "adelanto_en_vuelo" and ev["escala_cumplida"] is False
        assert p.escala_cumplida is False
        assert p.parking_confirmado is False
        assert p._esp_ult_t == 500.0
        assert com is None
    elif en_tierra and parking and 1500 <= delta <= 21600:
        # Escala válida (+25 min a +6 h), incluyendo TODOS los cruces de medianoche
        assert ev["tipo"] == "escala_completada" and ev["escala_cumplida"] is True
        assert p.escala_cumplida is True
        assert p.ultima_escala_min == round(delta / 60.0, 1)
        assert p.nivel_fatiga < 0.45
        assert com is not None and "Escala cumplida." in com["texto"]
        # Cooldowns monotónicos anclados al t_mono actual (505.0) -> cero avalancha de mensajes
        assert p._esp_ult_t == 505.0 and p._hito_ult_t == 505.0
    elif en_tierra and not parking and delta > pasajeros.DELTA_NORMAL_MAX_S:
        assert ev["tipo"] == "adelanto_en_tierra_sin_parking" and ev["escala_cumplida"] is False
        assert p.escala_cumplida is False
        assert com is None

    # resumen() siempre es consistente y expone los campos de Fase 8
    res = p.resumen()
    assert res["escala_min_s"] == pasajeros.ESCALA_MIN_SIM_S
    assert isinstance(res["escala_cumplida"], bool)


def test_cruce_medianoche_corruptos_extra_y_no_avalancha(monkeypatch):
    monkeypatch.setattr(pasajeros, "ESPONTANEO_ESCALA", 1.0)
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=99)
    p.modo = "comercial"
    p.asientos = {"1A": 0, "2B": 4}
    p.nombres = {"1A": "Sofía Mesa", "2B": "Carlos Paz"}
    p.perfiles = {"1A": "frecuente", "2B": "turista"}
    p.parking_confirmado = True
    p.nivel_fatiga = 0.50

    # Entradas corruptas extra: float("inf") y -999999
    p.procesar_reloj_sim(_hhmm(23, 45), en_tierra=True, parking_confirmado=True, t_mono=100.0)
    for bad in (float("inf"), -999999):
        ev_b, com_b = p.procesar_reloj_sim(bad, en_tierra=True, parking_confirmado=True, t_mono=101.0)
        assert ev_b["tipo"] == "invalido" and ev_b["aceptar"] is False and com_b is None
        assert p.sim_time_s == _hhmm(23, 45)

    # Cruce de medianoche 23:45 -> 00:20 (+35 min = 2100 s)
    ev, com = p.procesar_reloj_sim(_hhmm(0, 20), en_tierra=True, parking_confirmado=True, t_mono=105.0)
    assert ev["tipo"] == "escala_completada" and ev["delta_s"] == 2100.0 and ev["escala_min"] == 35.0
    assert p.escala_cumplida is True and p.ultima_escala_min == 35.0
    assert p.nivel_fatiga < 0.50 and com is not None

    # Inmediatamente después (t_mono=106.0) NO dispara avalancha de espontáneos gracias al reloj monotónico
    esp = p._evaluar_espontaneo(
        {"lat": 6.17, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 0, "vs": 0, "on_ground": True, "local_time": _hhmm(0, 20)},
        106.0, "llegada", {}, 1.0,
    )
    assert esp == []
