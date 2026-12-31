"""El piloto automático con el juego portándose mal: botones que se pierden, panel atrasado, lecturas vacías (2026-12-31).

Lo pidió el usuario: «haz más pruebas, me da un miedo conociendo el juego». Antes de esto, de 600 vuelos así fallaban 275."""
import pytest

import app as appmod
from avion_malcriado import Malcriado, mover, volar, vuelo
from server import control, piloto
from test_piloto import Avion, _ruta

MODO = {"std": "AP_VS_HOLD", "737": "#%d" % (69632 + 395), "fbw": "A32NX.FCU_VS_PULL"}


@pytest.mark.parametrize("mal", [0, .5, 1])
def test_vuelos_enteros_con_el_juego_portandose_mal(mal):
    malos = {}
    for k in range(0, 24):
        av, _, _, _, fallas = vuelo(k, mal)
        # Al que no frena no se le puede llevar derecho: se le avisa, y eso es todo
        fallas = [x for x in fallas if "sin frenar" not in x]
        if fallas:
            malos[k] = (av.f, fallas)
    assert not malos


def _recta(familia, mal=0.0, alt=20000.0):
    """Al norte 90 millas, ya en crucero, y una pista a nivel del mar."""
    fin = mover(0, 0, 0, 90)
    pts = [dict(zip(("lat", "lon"), mover(0, 0, 0, nm)), id="A%d" % nm, ft=min(alt, (90 - nm) * 300), baja=nm > 30) for nm in (15, 50, 70, 80)]
    return Malcriado(familia, 0, 0, alt, 0, mal=mal, meta=fin), pts + [{"id": "PISTA", "lat": fin[0], "lon": fin[1], "ft": None}], alt


def _pierde(av, evento, veces):
    """Los primeros `veces` mensajes de ese botón no llegan al avión."""
    normal, n = av.enviar, [0]

    def enviar(ev, x=0):
        if ev == evento and x != 0x00020000 and n[0] < veces:
            n[0] += 1
            return True
        return normal(ev, x)
    av.enviar = enviar
    return n


@pytest.mark.parametrize("familia", ["std", "737", "fbw"])
@pytest.mark.parametrize("veces", [1, 2])
def test_si_se_pierde_el_boton_de_bajar_lo_vuelve_a_oprimir(familia, veces):
    """El panel quedaba perfecto (altura y ritmo) y el avión seguía nivelado hasta la pista."""
    av, pts, cru = _recta(familia)
    n = _pierde(av, MODO[familia], veces)
    s, dichos, pasos = volar(av, pts, cru, 0.0)
    assert n[0] == veces and "La pista está al frente" in dichos[-1][1], dichos
    assert pasos[-1]["real"] < 1400 and not any("Cambiaste" in x or "Paraste" in x for _, x in dichos)


@pytest.mark.parametrize("familia", ["std", "737", "fbw"])
def test_si_no_hay_como_que_baje_lo_dice_y_sigue_con_el_rumbo(familia):
    av, pts, cru = _recta(familia)
    _pierde(av, MODO[familia], 999)
    s, dichos, _ = volar(av, pts, cru, 0.0, tope_s=700)
    aviso = [(t, x) for t, x in dichos if "Hazlo tú" in x or "no me toma" in x]
    empieza = next(t for t, x in dichos if "Empiezo a bajar" in x)
    assert len(aviso) == 1 and aviso[0][0] - empieza < 60 and s.tuyo == {"alt"}, dichos


@pytest.mark.parametrize("familia,evento", [("std", "AP_PANEL_HEADING_ON"), ("737", "#%d" % (69632 + 392)), ("fbw", "A32NX.FCU_HDG_PULL")])
def test_si_se_pierde_el_modo_rumbo_lo_vuelve_a_oprimir(familia, evento):
    av, pts, cru = _recta(familia)
    _pierde(av, evento, 2)
    s, _, pasos = volar(av, pts, cru, 0.0, tope_s=60)
    assert pasos[-1]["lado"] == "HDG" and not s.tuyo


@pytest.mark.parametrize("familia,evento", [("std", "AUTOPILOT_ON"), ("737", "#%d" % (69632 + 402)), ("fbw", "A32NX.FCU_AP_1_PUSH")])
def test_si_se_pierde_el_boton_del_piloto_lo_vuelve_a_oprimir(familia, evento):
    av, pts, cru = _recta(familia)
    _pierde(av, evento, 2)
    s, _, pasos = volar(av, pts, cru, 0.0, tope_s=60)
    assert pasos[-1]["ap"] and s.estado == "sigue"


@pytest.mark.parametrize("familia,evento", [("std", "AP_ALT_VAR_SET_ENGLISH"), ("737", "#%d" % (69632 + 14505)), ("fbw", "A32NX.FCU_ALT_SET")])
def test_nunca_baja_sin_una_altura_que_lo_frene(familia, evento):
    """Si la perilla de la altura no entra, el avión en V/S bajaría sin parar: se nivela y se dice."""
    av, pts, cru = _recta(familia)
    normal = av.enviar
    av.enviar = lambda ev, x=0: True if ev == evento and x < 15000 else normal(ev, x)
    _, dichos, _ = volar(av, pts, cru, 0.0, tope_s=500)
    assert any("no me toma la altura" in x or "no hizo caso" in x for _, x in dichos), dichos
    for _ in range(80):                               # lo último que se le mandó alcanza a llegar
        av.volar()
    assert abs(av.vs) < 100 and av.marca > 17000


@pytest.mark.parametrize("familia", ["std", "737", "fbw"])
def test_si_paras_la_bajada_se_respeta(familia):
    """Oprimir otra vez el botón (o ALT HOLD) en plena bajada es decisión del piloto: no se pelea."""
    av, pts, cru = _recta(familia)

    def para(t, a, s):
        if a.vs < -900 and a.marca < 17000 and not s.tuyo and a.alto == "VS":
            a._modo("VS")
    s, dichos, pasos = volar(av, pts, cru, 0.0, tope_s=500, cada=para)
    assert any("Paraste la bajada" in x for _, x in dichos) and s.tuyo == {"alt"}, dichos
    assert pasos[-1]["marca"] > 14500


def test_un_avion_sin_cambio_de_nivel_sube_con_ritmo_fijo():
    av, pts, _ = _recta("std", alt=3000.0)
    _pierde(av, "FLIGHT_LEVEL_CHANGE", 999)
    _, dichos, pasos = volar(av, [dict(p, ft=p["ft"] and 9000, baja=False) for p in pts], 9000.0, 0.0, tope_s=420)
    assert max(p["marca"] for p in pasos) == pytest.approx(9000, abs=80), dichos


@pytest.mark.parametrize("dato", ["gs", "vs", "magvar", "heading", "alt_real"])
def test_una_lectura_vacia_no_mueve_las_perillas(dato):
    """Sin la velocidad pedía bajar a 500 pies por minuto; sin la diferencia con el norte giraba 8 grados."""
    def ritmos(falta):
        av = Avion(0.0, 0.0, alt=16000.0)
        s, out = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), []
        for t in range(1500):
            h = av.h(vs=av.vs, heading=av.hdg, alt_real=av.alt)
            if falta and t % 11 == 5:
                h[dato] = None
            s.paso(h, float(t))
            av.volar()
            out.append((av.ap["hdg"], av.ap["vs"], av.ap["alt"]))
        return out
    bien, mal = ritmos(False), ritmos(True)
    assert bien[-1][1] < 0 and sum(a != b for a, b in zip(bien, mal)) < 40


def test_avisa_si_llega_rapido_o_con_el_tiempo_acelerado():
    av, pts, cru = _recta("std")
    av.lento = False
    av.rate = 4
    _, dichos, _ = volar(av, pts, cru, 0.0)
    assert sum("Pon el tiempo normal" in x for _, x in dichos) == 1


def test_si_algo_se_rompe_por_dentro_suelta_la_ruta_y_lo_dice(monkeypatch):
    """La página seguía diciendo «siguiendo la ruta» y el avión volaba solo con lo último que se le puso."""
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    monkeypatch.setitem(appmod._piloto, "s", s)
    monkeypatch.setitem(appmod._piloto, "mando", av)
    monkeypatch.setitem(appmod.state, "piloto", None)
    n = 0
    for _ in range(4):
        n = appmod._soltar_por_falla(n + 1)
    assert n == 4 and not s.fin
    assert appmod._soltar_por_falla(n + 1) == 0 and s.fin and appmod._piloto["s"] is None
    assert "Tuve una falla" in appmod.state["piloto"]["texto"]


def test_el_modo_de_la_altura_en_cada_familia():
    for familia, clase in (("std", control.Estandar), ("737", control.Pmdg737), ("fbw", control.FlyByWire)):
        av = Malcriado(familia, 0, 0, 10000, 0, mal=0)
        for modo, dice in (("VS", "vs"), ("FLC", "flc"), ("ALT", ""), ("CAP", "")):
            av.alto = modo
            assert clase(av).vertical() == dice, (familia, modo)
        av.vacio = 1.1
        assert clase(av).vertical() is None
