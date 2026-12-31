"""Las vueltas del piloto automático cuando va muy alto (server/vueltas.py y piloto.Guia), con un avión de mentira."""
import math

import numpy as np
import pytest

import app as appmod
from server import piloto, relieve, tierra, vueltas
from test_piloto import AvionReal, _mover, _pereira


@pytest.fixture(autouse=True)
def _limpio(monkeypatch):
    monkeypatch.setattr(vueltas, "_cerros", {})


def _ruta():
    """Al norte 60 millas y una pista al frente, a nivel del mar."""
    P = lambda i, nm, ft: {"id": i, "lat": nm / 60.0, "lon": 0.0, "ft": ft, "baja": True}  # noqa: E731
    return P("UNO", 15, 6000), P("DOS", 28, 4500), P("FINAL", 50, 2500), P("PISTA", 60, None)


def _puntos():
    pts = piloto.limpiar([*_ruta()])
    pts[-1]["elev"] = 0.0
    return pts


def _zona(q, piso, lado=1, rumbo=0.0, publicada=False, cerro=1000):
    return {(q["lat"], q["lon"]): [{"id": q["id"], "lat": q["lat"], "lon": q["lon"], "rumbo": rumbo, "lado": lado, "cerro": cerro,
                                    "publicada": publicada, "piso": piso}]}


def _volar(zonas, alt=33000.0, gs=280.0, viento=(0, 0), rate=1, cada=None, pts=None, **k):
    av = AvionReal(0.0, 0.0, alt=alt, hdg=0.0, gs=gs, viento=viento, **k)
    av.ap["on"] = 1
    s = piloto.Seguidor(pts or _puntos(), 34000.0, av.h(), av)
    s.g.zonas = zonas
    dichos, pasos = [], []
    for n in range(6000):
        x = s.paso(av.h(sim_rate=rate), n / float(rate))
        if x:
            dichos.append(x)
        if s.fin:
            break
        if cada:
            cada(n, av, s)
        v = s.g.vuelta
        pasos.append((av.lat, av.lon, av.alt, dict(v) if v and v["fase"] else None))
        av.volar()
        av.tas = max(200.0, av.tas - .1)
    return av, s, dichos, pasos


@pytest.mark.parametrize("lado", [1, -1])
@pytest.mark.parametrize("viento,gs", [((0, 0), 280.0), ((50, 270), 280.0), ((50, 90), 250.0), ((40, 0), 330.0)])
def test_da_vueltas_y_llega_a_la_altura_de_la_pista(lado, viento, gs):
    pts = _puntos()
    av, s, dichos, pasos = _volar(_zona(pts[1], 6000, lado), viento=viento, gs=gs)
    assert any("Voy a dar vueltas en DOS" in x for x in dichos) and any("Terminé las vueltas" in x for x in dichos), dichos
    assert "La pista está al frente" in dichos[-1] and av.alt < 1700, (dichos, av.alt)
    en = [p for p in pasos if p[3]]
    # Siempre dentro de lo que se revisó, girando para el lado que es, y sin bajar del piso
    z = _zona(pts[1], 6000, lado)[(pts[1]["lat"], 0.0)][0]
    assert en and all(vueltas.dentro(z, p[0], p[1], 0.0) for p in en)
    assert max(abs(p[1]) for p in en if p[1] * lado > 0) > 2 / 60
    assert min(p[2] for p in en) >= 6000 - 60
    # Las vueltas se dan una sola vez y se sigue por la ruta
    assert sum("Empiezo la vuelta" in x for x in dichos) == 1 and s.g.vuelta is None


def test_a_4x_tambien():
    pts = _puntos()
    av, _, dichos, pasos = _volar(_zona(pts[1], 6000), rate=4)
    assert "La pista está al frente" in dichos[-1] and av.alt < 1700, dichos
    assert min(p[2] for p in pasos if p[3]) >= 6000 - 60


@pytest.mark.parametrize("zonas", [{}, "alta", "al_reves"])
def test_sin_donde_solo_avisa_como_antes(zonas):
    """Sin relieve, con el piso tan alto que no sirve, o llegando al revés de la espera."""
    pts = _puntos()
    if zonas == "alta":
        zonas = _zona(pts[1], 24000)
    elif zonas == "al_reves":
        zonas = _zona(pts[1], 6000, rumbo=180.0)
    _, _, dichos, pasos = _volar(zonas, alt=36500.0)
    assert not any("vueltas en" in x for x in dichos) and not any(p[3] for p in pasos)
    assert any("Vamos altos" in x for x in dichos) and "Vas muy alto" in dichos[-1], dichos


def test_a_buena_altura_no_da_vueltas():
    pts = _puntos()
    _, _, dichos, pasos = _volar(_zona(pts[1], 5000), alt=17000.0)
    assert not any(p[3] for p in pasos) and "La pista está al frente" in dichos[-1], dichos


def test_prefiere_la_publicada_y_despues_el_terreno_mas_bajo():
    pts = _puntos()
    for a, b, gana in ((dict(cerro=900), dict(cerro=300), "DOS"), (dict(cerro=900, publicada=True), dict(cerro=300), "UNO")):
        _, _, dichos, _ = _volar({**_zona(pts[0], 9000, **a), **_zona(pts[1], 6000, **b)}, alt=33000.0)
        assert any("dar vueltas en " + gana in x for x in dichos), (gana, dichos)


def test_muy_rapido_no_entra():
    pts = _puntos()

    def rapido(n, av, s):
        if av.lat < pts[1]["lat"] + .1:
            av.tas = 400.0
    _, _, dichos, _ = _volar(_zona(pts[1], 6000), gs=400.0, cada=rapido)
    assert any("Vamos muy rápido para dar la vuelta" in x for x in dichos) and not any("Empiezo" in x for x in dichos), dichos


def test_quitarlas_a_mitad_vuelve_primero_al_punto():
    pts, corte = _puntos(), []

    def quita(n, av, s):
        if s.g.vuelta and s.g.vuelta["fase"] == "vuelta" and not corte:
            s.g.sin_vueltas(nunca=True)
            corte.append(n)
    _, s, dichos, pasos = _volar(_zona(pts[1], 6000), cada=quita)
    fin = next(i for i in range(corte[0], len(pasos)) if not pasos[i][3])
    assert piloto._nm(pasos[fin][:2], (pts[1]["lat"], 0.0)) < 2 and max(p[3]["n"] for p in pasos if p[3]) == 1
    assert not any("Voy a dar vueltas" in x for x in dichos[2:]) and s.fin


def test_fuera_de_la_caja_deja_de_bajar():
    pts, corte = _puntos(), []

    def empuja(n, av, s):
        if s.g.vuelta and s.g.vuelta["fase"] and not corte:
            av.lon -= 2.5 / 60
            corte.append(av.alt)
    _, _, dichos, pasos = _volar(_zona(pts[1], 6000), cada=empuja)
    assert any("Nos abrimos" in x for x in dichos), dichos
    assert min(p[2] for p in pasos if p[3]) > corte[0] - 700


@pytest.mark.parametrize("mueve,dice", [(dict(alt=15000), "Cambiaste la altura"), (dict(hdg=70), "Moviste el rumbo")])
def test_lo_que_mueves_en_la_vuelta_queda_tuyo(mueve, dice):
    pts, cuando = _puntos(), []

    def toca(n, av, s):
        if s.g.vuelta and s.g.vuelta["fase"] and av.alt < 17000 and not cuando:
            av.ap.update(mueve)
            cuando.append(n)
        elif cuando and n < cuando[0] + 300:
            assert all(av.ap[k] == v for k, v in mueve.items() if k != "hdg" or "rumbo" in s.tuyo)
    _, _, dichos, _ = _volar(_zona(pts[1], 6000), cada=toca)
    assert cuando and any(dice in x for x in dichos), dichos


def test_una_ruta_nueva_a_mitad_de_la_vuelta():
    pts = _puntos()

    def igual(n, av, s):
        if n % 50 == 0 and s.g.vuelta:
            s.cambiar_ruta([dict(p) for p in pts if piloto.clave(p) not in s.g.hechos], 34000.0, av.h())
    av, _, dichos, _ = _volar(_zona(pts[1], 6000), cada=igual)
    assert sum("Empiezo la vuelta" in x for x in dichos) == 1 and "La pista está al frente" in dichos[-1], dichos
    # Sin el punto de la vuelta, no hay vuelta
    av, s, _, _ = _volar(_zona(pts[1], 6000), cada=lambda n, a, s: s.g.vuelta and s.cambiar_ruta(pts[2:], 34000.0, a.h()))
    assert s.g.vuelta is None


def test_el_piso_es_lo_mas_alto_de_todo(monkeypatch):
    pts, s = _puntos(), {"msa": [], "esperas": []}
    monkeypatch.setattr(tierra, "seguridad", lambda icao: s)
    monkeypatch.setattr(relieve, "cerro_en_caja", lambda la, lo, r, lado, *_: 7000 if lado == 1 else 5010)
    z = vueltas.zonas(pts, "SKPE")
    assert (0.0 + pts[-1]["lat"], 0.0) not in z and len(z[(pts[0]["lat"], 0.0)] if (pts[0]["lat"], 0.0) in z else ()) == 0
    dos = z[(pts[1]["lat"], 0.0)]
    assert [(x["lado"], x["piso"]) for x in dos] == [(-1, 7100), (1, 9000)]           # primero el lado bajo
    s["msa"] = [{"de": "", "lat": 1.0, "lon": 0.0, "nm": 60.0, "sectores": [{"de": 0.0, "ft": 11000}, {"de": 180.0, "ft": 12300}]}]
    assert vueltas.zonas(pts, "SKPE")[(pts[1]["lat"], 0.0)][0]["piso"] == 12300
    s["esperas"] = [{"lat": pts[0]["lat"], "lon": 0.0, "cierto": 10.0, "giro": "L", "ft": 13000}]
    uno = vueltas.zonas(pts, "SKPE")[(pts[0]["lat"], 0.0)][0]
    assert uno["publicada"] and uno["lado"] == -1 and uno["piso"] == 13000
    monkeypatch.setattr(relieve, "cerro_en_caja", lambda *_: None)
    vueltas._cerros.clear()
    assert vueltas.zonas(pts, "SKPE") == {}


def test_el_cerro_se_mira_en_la_caja_y_no_al_otro_lado(monkeypatch):
    e, n = np.meshgrid(np.arange(-20, 20.5, .5), np.arange(20, -20.5, -.5))
    pies = np.full(e.shape, 100.0)
    pies[(e == 8) & (n == -5)] = 9000                                   # al este y atrás: adentro solo girando a la derecha
    pies[(e == -8) & (n == 0)] = 15000                                  # al oeste
    monkeypatch.setattr(relieve, "ARCHIVO", "x")
    monkeypatch.setattr(relieve, "_zona", lambda *_: (pies, np.hypot(e, n), np.degrees(np.arctan2(e, n)) % 360))
    caja = (vueltas.ADELANTE, vueltas.ATRAS, vueltas.AL_LADO, vueltas.COLCHON)
    assert relieve.cerro_en_caja(0, 0, 0, 1, *caja) == 9000 and relieve.cerro_en_caja(0, 0, 0, -1, *caja) == 15000
    monkeypatch.setattr(relieve, "ARCHIVO", None)
    assert relieve.cerro_en_caja(0, 0, 0, 1, *caja) is None


def test_boton_no_des_vueltas(monkeypatch):
    c = appmod.app.test_client()
    monkeypatch.setitem(appmod._piloto, "s", None)
    assert c.post("/api/piloto", json={"vueltas": False}).status_code == 409
    av = AvionReal(0.0, 0.0, alt=20000.0, hdg=0.0)
    s = piloto.Seguidor(_puntos(), 34000.0, av.h(), av)
    monkeypatch.setitem(appmod._piloto, "s", s)
    monkeypatch.setitem(appmod.state, "piloto", None)
    monkeypatch.setitem(appmod.state, "lat", 0.0)
    monkeypatch.setitem(appmod.state, "lon", 0.0)
    d = c.post("/api/piloto", json={"vueltas": False}).get_json()
    assert d["ok"] and "sin vueltas" in d["piloto"]["texto"] and not s.g.con_vueltas and d["piloto"]["vuelta"] is None
