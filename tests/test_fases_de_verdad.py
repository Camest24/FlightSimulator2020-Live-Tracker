"""Paradas y escalones de un vuelo real que no son lo que parecen: detenerse en una calle de rodaje no es llegar,
un bajón no es el descenso y una parada en la subida no es el crucero. Lo mismo a x1, x2 y x4 (revisión del 2026-12-24)."""
import pytest

from server import cabina, despacho, fases, plan_vuelo

AIRE = {"connected": True, "lat": 6.0, "lon": -75.0, "alt": 24000, "agl": 18000, "gs": 440, "ias": 290, "vs": 0, "bank": 0,
        "on_ground": False, "g_force": 1.0, "ac_icao": "A20N", "aircraft": "A320", "local_time": 40000}
SUELO = dict(AIRE, alt=8360, agl=0, ias=0, vs=0, on_ground=True)


@pytest.fixture(autouse=True)
def cabina_limpia(monkeypatch):
    cabina.reiniciar()
    monkeypatch.setattr(cabina._detector, "en_puesto", None, raising=False)
    yield
    cabina.reiniciar()


class Vuelo:
    """Una muestra por segundo de verdad, como el hilo de la cabina. Guarda en qué segundo se dijo cada anuncio."""

    def __init__(self, ritmo=1, est=None):
        self.ritmo, self.est, self.t, self.dichos = ritmo, est or {}, 1000.0, []

    def pasar(self, n, m, **cambios):
        for i in range(int(n)):
            self.t += 1.0
            extra = {k: (v(i) if callable(v) else v) for k, v in cambios.items()}
            for a in cabina.procesar(dict(m, sim_rate=self.ritmo, **extra), self.t, self.est):
                self.dichos.append((a["clave"], self.t, a["texto"]))
        return self

    def veces(self, clave):
        return [d[0] for d in self.dichos].count(clave)

    def sim(self, segundos, m, **cambios):
        """Tantos segundos del juego, a este ritmo."""
        return self.pasar(max(1, round(segundos / self.ritmo)), m, **cambios)

    def aterrizar(self, motores=2):
        self.motores = motores
        self.pasar(10, AIRE, alt=9500, agl=1500, vs=-700, gs=140, motores=motores)
        for gs in (130, 100, 70, 45, 30, 20):
            self.pasar(1, SUELO, gs=gs, motores=motores)
        return self.pasar(10, SUELO, gs=15, motores=motores)


def _viaje(*tramos):
    return dict(despacho.estado_vacio(), viaje={"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N", "tramos": [
        dict({"vuelo": "AV%d" % (i + 1), "origen": a, "destino": b, "origen_nombre": a, "destino_nombre": n, "nm": nm, "estado": "pendiente",
              "destino_lat": la, "destino_lon": lo}, **k) for i, (a, b, n, nm, la, lo, k) in enumerate(tramos)]}, tramo=0)


# ---------------------------------------------------------------------------
# Llegar es estar en la puerta, no parar un momento
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ritmo,parado", [(1, 40), (2, 40), (4, 40)])
def test_parar_en_una_calle_de_rodaje_no_es_llegar(ritmo, parado):
    v = Vuelo(ritmo).aterrizar()
    v.pasar(parado, SUELO, gs=0, motores=2)              # esperando a que cruce otro avión
    assert cabina._detector.fase == "rodaje_llegada" and v.veces("llegada") == 0
    assert cabina.resumen_pasajeros()["desembarque"] is None
    v.sim(120, SUELO, gs=15, motores=2)
    antes = v.t
    v.sim(200, SUELO, gs=0, motores=0)                   # la puerta: ya apagó los motores
    assert [d[1] > antes for d in v.dichos if d[0] == "llegada"] == [True]
    assert cabina.resumen_pasajeros()["desembarque"]


def test_en_un_puesto_del_aeropuerto_o_con_los_motores_apagados_se_llega_enseguida():
    for apaga in (True, False):
        cabina.reiniciar()
        v = Vuelo().aterrizar()
        cabina._detector.en_puesto = lambda lat, lon: not apaga
        v.pasar(25, SUELO, gs=0, motores=0 if apaga else 2)
        assert v.veces("llegada") == 1, apaga


def test_un_avion_que_nunca_dice_si_los_motores_van_prendidos_no_parece_apagado():
    v = Vuelo().aterrizar(motores=0)
    v.pasar(40, SUELO, gs=0, motores=0)
    assert v.veces("llegada") == 0
    v.pasar(60, SUELO, gs=0, motores=0)                  # sin más pistas: quieto un buen rato
    assert v.veces("llegada") == 1


def test_a_x4_la_llegada_pide_segundos_de_los_de_verdad():
    v = Vuelo(4).aterrizar()
    v.pasar(6, SUELO, gs=0, motores=0)                   # 24 s del juego, 6 para el que mira
    assert v.veces("llegada") == 0


@pytest.mark.parametrize("ritmo", [1, 4])
def test_si_despues_de_la_llegada_sigue_rodando_se_deshace_y_se_anuncia_en_la_puerta(ritmo):
    v = Vuelo(ritmo, _viaje(("SKRG", "SKBO", "Bogotá", 115, 4.7, -74.1, {"sta": 40000}))).aterrizar()
    v.pasar(max(60, 90 / ritmo), SUELO, gs=0, motores=2)       # tanto rato que parecía la puerta
    r = cabina.resumen_pasajeros()
    assert v.veces("llegada") == 1 and r["desembarque"] and r["resena"]
    a_bordo = len(r["asientos"])
    v.sim(60, SUELO, gs=15, motores=2)
    r = cabina.resumen_pasajeros()
    assert cabina._detector.fase == "rodaje_llegada" and r["desembarque"] is None and r["resena"] is None
    assert not any(c == "puntualidad" for c, _, _ in cabina._pasajeros.puntos)
    v.sim(60, SUELO, gs=0, motores=0)
    r = cabina.resumen_pasajeros()
    assert v.veces("llegada") == 2 and cabina._detector.vuelos == 1
    assert r["desembarque"]["inicial"] == a_bordo and r["resena"]
    assert [c for c, _, _ in cabina._pasajeros.puntos].count("puntualidad") == 1


def test_acomodarse_en_la_puerta_no_devuelve_a_los_que_ya_bajaron():
    v = Vuelo().aterrizar()
    v.pasar(60, SUELO, gs=0, motores=0)
    bajaron = cabina.resumen_pasajeros()["desembarque"]["bajados"]
    assert bajaron > 0
    v.pasar(12, SUELO, gs=4, motores=0).pasar(40, SUELO, gs=0, motores=0)       # lo remolcan un poco
    assert v.veces("llegada") == 1 and cabina.resumen_pasajeros()["desembarque"]["bajados"] >= bajaron


def test_en_la_puerta_hablan_del_tramo_que_se_volo_aunque_ya_este_guardado():
    """El vuelo se archiva solo a los 45 s por debajo de 25 nudos, casi siempre rodando: ahí el despacho ya
    apunta al tramo que sigue, y en Bogotá se despedían en Cali y medían la puntualidad con su horario."""
    est = _viaje(("SKRG", "SKBO", "Bogotá", 115, 4.7, -74.1, {"sta": 36000}), ("SKBO", "SKCL", "Cali", 150, 3.5, -76.4, {"sta": 50000}))
    v = Vuelo(1, est).aterrizar()
    est["viaje"]["tramos"][0]["estado"], est["tramo"] = "hecho", 1
    v.pasar(60, SUELO, gs=15, motores=2).pasar(60, SUELO, gs=0, motores=0)
    texto = [d[2] for d in v.dichos if d[0] == "llegada"][0]
    assert "Cali" not in texto and "AV2" not in texto
    assert cabina.resumen_pasajeros()["resena"]["retraso_min"] == round((40000 - 36000) / 60)


# ---------------------------------------------------------------------------
# Bajar de verdad es perder altura
# ---------------------------------------------------------------------------

def _crucero(v, **k):
    v.pasar(3, AIRE, vs=1500, **k)
    return v.sim(240, AIRE, **k).pasar(30, AIRE, **k)


@pytest.mark.parametrize("ritmo,bajando", [(1, 30), (2, 15), (4, 8)])
def test_un_bajon_corto_en_crucero_no_es_el_descenso(ritmo, bajando):
    v = _crucero(Vuelo(ritmo))
    v.pasar(bajando, AIRE, vs=-700, alt=lambda i: 24000 - (i + 1) * 700 / 60 * ritmo)
    abajo = 24000 - bajando * 700 / 60 * ritmo
    v.pasar(60, AIRE, alt=abajo)
    assert v.veces("descenso") == 0 and cabina._detector.fase == "crucero"
    v.sim(120, AIRE, vs=-1800, alt=lambda i: abajo - (i + 1) * 30 * ritmo)
    assert v.veces("descenso") == 1 and cabina._detector.fase == "descenso"


def test_bajar_de_nivel_lejos_del_destino_sigue_siendo_crucero():
    # A 900 NM de Miami lo mandan 2.000 pies abajo: no hay que guardar las mesitas
    est = _viaje(("SKRG", "KMIA", "Miami", 1200, 21.0, -75.0, {}))
    v = _crucero(Vuelo(2, est), alt=36000, agl=30000)
    v.sim(120, AIRE, vs=-1000, alt=lambda i: 36000 - (i + 1) * 1000 / 60 * 2, agl=28000)
    v.sim(300, AIRE, alt=34000, agl=28000)
    assert v.veces("descenso") == 0 and cabina._detector.fase == "crucero"


def test_si_solo_bajo_de_nivel_vuelve_al_crucero_y_el_descenso_se_anuncia_cuando_es():
    v = _crucero(Vuelo())                                # sin destino: no hay cómo saber si está lejos
    v.pasar(120, AIRE, vs=-1000, alt=lambda i: 24000 - (i + 1) * 1000 / 60)
    assert v.veces("descenso") == 1
    v.pasar(300, AIRE, alt=22000)
    assert cabina._detector.fase == "crucero" and v.veces("crucero") == 1       # sin repetir el anuncio
    v.pasar(120, AIRE, vs=-1800, alt=lambda i: 22000 - (i + 1) * 30)
    assert v.veces("descenso") == 2 and cabina._detector.fase == "descenso"


def test_nivelarse_cerca_del_destino_no_devuelve_al_crucero():
    est = _viaje(("SKRG", "SKBO", "Bogotá", 115, 6.4, -75.0, {}))        # a 24 NM
    v = _crucero(Vuelo(1, est))
    v.pasar(150, AIRE, vs=-1800, alt=lambda i: 24000 - (i + 1) * 30, agl=13000).pasar(400, AIRE, alt=19500, agl=13000)
    assert cabina._detector.fase == "descenso" and v.veces("descenso") == 1


def test_un_crucero_bajito_tambien_tiene_descenso():
    # SKRG a SKMD en turbohélice: crucero a 4.500 pies del suelo, no hay mil pies para perder antes de la aproximación
    v = Vuelo()
    v.pasar(3, AIRE, vs=1500, alt=12000, agl=4500).pasar(240, AIRE, alt=12000, agl=4500)
    assert cabina._detector.fase == "crucero"
    v.pasar(60, AIRE, vs=-800, alt=lambda i: 12000 - (i + 1) * 13.3, agl=lambda i: 4500 - (i + 1) * 13.3)
    assert v.veces("descenso") == 1


# ---------------------------------------------------------------------------
# El crucero es arriba
# ---------------------------------------------------------------------------

def _subir(v, desde, hasta, **k):
    n = (hasta - desde) / (1800 / 60 * v.ritmo)
    return v.pasar(n, AIRE, vs=1800, alt=lambda i: desde + (i + 1) * 30 * v.ritmo, agl=lambda i: desde - 7000 + i * 30 * v.ritmo, **k)


@pytest.mark.parametrize("ritmo,nivelado", [(1, 100), (2, 50), (4, 40)])
def test_una_parada_en_la_subida_no_es_el_crucero(ritmo, nivelado):
    v = _subir(Vuelo(ritmo), 9000, 12000)
    v.pasar(nivelado, AIRE, alt=12000, agl=6000)
    assert v.veces("crucero") == 0 and cabina._detector.fase == "ascenso"
    _subir(v, 12000, 36000).sim(120, AIRE, alt=36000, agl=30000)
    assert v.veces("crucero") == 1 and cabina._detector.fase == "crucero"


@pytest.mark.parametrize("ritmo", [1, 4])
def test_si_la_parada_fue_larga_y_sigue_subiendo_el_crucero_de_verdad_tambien_se_anuncia(ritmo):
    v = _subir(Vuelo(ritmo), 9000, 12000)
    v.pasar(max(60, 240 / ritmo), AIRE, alt=12000, agl=6000)
    assert v.veces("crucero") == 1                       # tanto rato que parecía el crucero
    _subir(v, 12000, 36000)
    assert cabina._detector.fase == "ascenso"
    v.sim(120, AIRE, alt=36000, agl=30000)
    assert v.veces("crucero") == 2 and cabina._detector.fase == "crucero"


def test_subir_de_nivel_en_un_vuelo_largo_no_repite_el_crucero():
    v = _subir(Vuelo(4), 20000, 31000).sim(1200, AIRE, alt=31000, agl=30000)
    for a, b in ((31000, 35000), (35000, 39000)):        # con el combustible que se va gastando
        _subir(v, a, b).sim(1200, AIRE, alt=b, agl=b)
    assert v.veces("crucero") == 1 and cabina._detector.fase == "crucero"


def test_a_la_altura_del_plan_el_crucero_se_anuncia_sin_esperar():
    est = _viaje(("SKRG", "SKMD", "Medellín", 200, 9.0, -75.0, {}))
    t = est["viaje"]["tramos"][0]
    t["plan"] = {"par": plan_vuelo.par(t), "crucero": 12000}
    v = _subir(Vuelo(1, est), 9000, 12000).pasar(60, AIRE, alt=12000, agl=6000)
    assert v.veces("crucero") == 1


def test_un_vuelo_cortico_llega_a_su_crucero_aunque_sea_bajo():
    est = _viaje(("SKRG", "SKMZ", "Manizales", 40, 6.6, -75.0, {}))
    v = _subir(Vuelo(1, est), 9000, 13500).pasar(60, AIRE, alt=13500, agl=6000)
    assert v.veces("crucero") == 1


def test_las_fotos_viejas_del_detector_siguen_sirviendo():
    # data/cabina-en-vuelo.bin de una versión anterior no trae los datos nuevos
    d = fases.DetectorFases()
    viejo = {"fase": "crucero", "desde": 0.0, "cond": None, "cond_desde": None, "max_alt": 24000, "t_sim": 100.0, "t_real": 1000.0,
             "ultimo_pos": (6.0, -75.0), "ultimo_t": 1000.0, "vuelos": 0, "sigue_rodando": False}
    vars(d).update(viejo)
    for i in range(200):
        d.paso(dict(AIRE, vs=-1800, alt=24000 - i * 30), 1001.0 + i)
    assert d.fase == "descenso"
