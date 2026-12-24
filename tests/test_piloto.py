"""El piloto automático que sigue la ruta (server/piloto.py), volando un avión de mentira."""
import math

import pytest

import app as appmod
from server import piloto
from simfalso import SimFalso, conectar_sin_bucle


def _mover(lat, lon, rumbo, nm):
    r = math.radians(rumbo)
    return lat + nm / 60 * math.cos(r), lon + nm / 60 * math.sin(r) / math.cos(math.radians(lat))


class Avion:
    """Obedece los eventos de siempre: gira a 25°, sube a 2.000 y baja a lo que diga la perilla."""
    def __init__(self, lat, lon, alt=6000.0, hdg=90.0, gs=300.0, viento=(0, 0), magvar=-8.0, suelo=0.0, sordo=()):
        self.lat, self.lon, self.alt, self.hdg, self.tas = lat, lon, alt, hdg, gs
        self.viento, self.magvar, self.suelo, self.sordo = viento, magvar, suelo, sordo
        self.ap = {"on": 0, "alt": alt, "hdg": 0, "vs": 0, "flc": 0, "vsh": 0, "hdgon": 0}
        self.vs, self.gs, self.minimo, self.track = 0.0, gs, alt, hdg

    def leer(self, n):
        return {"AUTOPILOT_MASTER": self.ap["on"], "AUTOPILOT_ALTITUDE_LOCK_VAR": self.ap["alt"], "AUTOPILOT_HEADING_LOCK_DIR": self.ap["hdg"],
                "AUTOPILOT_VERTICAL_HOLD_VAR": self.ap["vs"], "AUTOPILOT_AIRSPEED_HOLD_VAR": 250, "AUTOPILOT_VERTICAL_HOLD": self.ap["vsh"],
                "AUTOPILOT_FLIGHT_LEVEL_CHANGE": self.ap["flc"]}.get(n)

    def enviar(self, ev, x=0):
        a = self.ap
        if ev in self.sordo:
            return
        if ev == "AUTOPILOT_ON":
            a["on"] = 1
        elif ev == "HEADING_BUG_SET":
            a["hdg"] = x
        elif ev == "AP_PANEL_HEADING_ON":
            a["hdgon"] = 1
        elif ev == "AP_ALT_VAR_SET_ENGLISH":
            a["alt"] = x
        elif ev == "AP_VS_HOLD":
            a.update(vsh=1 - a["vsh"], flc=0)
        elif ev == "AP_VS_VAR_SET_ENGLISH":
            a["vs"] = x
        elif ev == "FLIGHT_LEVEL_CHANGE":
            a.update(flc=1 - a["flc"], vsh=0)

    def cerrar(self):
        pass

    def volar(self, dt=1.0):
        a = self.ap
        if a["on"] and a["hdgon"]:
            dif = (a["hdg"] + self.magvar - self.hdg + 540) % 360 - 180
            tasa = 1091 * math.tan(math.radians(25)) / self.tas * dt
            self.hdg = (self.hdg + max(-tasa, min(tasa, dif))) % 360
        obj = 0.0
        if a["on"] and (a["flc"] or a["vsh"]):
            falta = a["alt"] - self.alt
            obj = a["vs"] if a["vsh"] else math.copysign(2000, falta)
            if abs(falta) < 60 and obj * falta >= 0:
                self.alt, obj = float(a["alt"]), 0.0
                a.update(flc=0, vsh=0)                     # captura la altura y cambia de modo, como los de verdad
        self.vs += max(-100 * dt, min(100 * dt, obj - self.vs)) if obj else -self.vs
        self.alt += self.vs / 60 * dt
        if self.alt < 8000 and self.ap["vsh"]:
            self.tas = max(190.0, self.tas - .5 * dt)      # el piloto va frenando para la final
        w, de = self.viento
        vx = self.tas * math.sin(math.radians(self.hdg)) - w * math.sin(math.radians(de))
        vy = self.tas * math.cos(math.radians(self.hdg)) - w * math.cos(math.radians(de))
        self.gs, self.track = math.hypot(vx, vy), math.degrees(math.atan2(vx, vy)) % 360
        self.lat, self.lon = _mover(self.lat, self.lon, self.track, self.gs / 3600 * dt)

    def h(self, **k):
        agl = self.alt - self.suelo
        return dict({"connected": True, "sin_posicion": False, "pausado": False, "lat": self.lat, "lon": self.lon, "alt": self.alt, "agl": agl,
                     "gs": self.gs, "on_ground": agl < 5, "magvar": self.magvar, "wind_kt": self.viento[0], "wind_dir": self.viento[1],
                     "sim_rate": 1, "aircraft": "Asobo A320", "ac_icao": "A20N"}, **k)


# Sale al este, dobla al norte, y da la vuelta para una pista 180 a nivel del mar
def _ruta():
    a = _mover(0, 0, 90, 40)
    b = _mover(*a, 30, 60)
    pista = _mover(*b, 0, 25)
    f10, f20 = _mover(*pista, 0, 5.4), _mover(*pista, 0, 10.8)
    base = _mover(*f20, 90, 5)
    P = lambda i, p, ft, baja=False, tuyo=False: {"id": i, "lat": p[0], "lon": p[1], "ft": ft, "baja": baja, "tuyo": tuyo}  # noqa: E731
    return [P("A", a, 10000), P("B", b, 11000, True), P("BASE", base, 4500, True), P("FINAL 20", f20, 3000, True),
            P("FINAL 10", f10, 1700, True), P("PISTA", pista, None)]


def _lejos(p, a, b):
    return abs(piloto._tramo(a, b, p)[1])


def _volar(av, s, segundos=4000, cada=None):
    dichos, pasos = [], []
    for t in range(segundos):
        x = s.paso(av.h(), float(t))
        if x:
            dichos.append(x)
        if s.fin:
            break
        av.volar()
        pasos.append((av.lat, av.lon, av.alt, s.g.i, av.vs))
        if cada:
            cada(t, av)
    return dichos, pasos


@pytest.mark.parametrize("viento,gs", [((0, 0), 300.0), ((70, 0), 300.0), ((60, 200), 250.0), ((90, 270), 420.0)])
def test_vuela_la_ruta_entera_con_viento_y_llega_alineado(viento, gs):
    pts = _ruta()
    av = Avion(0.0, 0.0, viento=viento, gs=gs)
    s = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av)
    dichos, pasos = _volar(av, s)
    assert s.fin and "La pista está al frente" in dichos[-1], dichos
    xy = [(p["lat"], p["lon"]) for p in pts]
    # En los tramos largos, pegado a la línea; al final, alineado con la pista y a la altura del FINAL
    medio = [p for p in pasos if p[3] == 1 and 20 < piloto._nm(p[:2], xy[1]) < 40]
    assert medio and max(_lejos(p[:2], xy[0], xy[1]) for p in medio) < .3
    assert _lejos((av.lat, av.lon), xy[4], xy[5]) < .15 and abs((av.track - 180 + 540) % 360 - 180) < 5
    assert abs(av.alt - 1700) < 200
    assert max(p[2] for p in pasos) == pytest.approx(16000, abs=150)
    assert min(p[4] for p in pasos) >= -2600
    # Nunca por debajo de la altura de un punto antes de pasarlo
    for i in (1, 2, 3, 4):
        assert min(p[2] for p in pasos if p[3] == i) > pts[i]["ft"] - 250


class AvionReal(Avion):
    """Se inclina según lo que le falte para el rumbo de la perilla, hasta 27°, como el Airbus."""
    ganancia = 1.6
    bank = 0.0

    def volar(self, dt=1.0):
        if self.ap["on"] and self.ap["hdgon"]:
            dif = (self.ap["hdg"] + self.magvar - self.hdg + 540) % 360 - 180
            quiere = max(-27.0, min(27.0, dif * self.ganancia))
            self.bank += max(-4 * dt, min(4 * dt, quiere - self.bank))
            self.hdg = (self.hdg + 1091 * math.tan(math.radians(self.bank)) / self.tas * dt) % 360
        on, self.ap["hdgon"] = self.ap["hdgon"], 0
        super().volar(dt)
        self.ap["hdgon"] = on

    def h(self, **k):
        return super().h(**dict({"heading": self.hdg, "bank": self.bank}, **k))


@pytest.mark.parametrize("ganancia", [1.0, 1.6, 3.0])
@pytest.mark.parametrize("gs,viento", [(300.0, (0, 0)), (440.0, (80, 200))])
def test_lejos_gira_tendido_y_sigue_en_la_ruta(ganancia, gs, viento):
    pts = _ruta()
    av = AvionReal(0.0, 0.0, alt=12000.0, gs=gs, viento=viento)
    av.ganancia = ganancia
    s = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av)
    lejos, manda, cerca = [], set(), []

    def cada(t, a):
        if s.g.con_calma(a.h()) and s.g.banqueo < piloto.BANQUEO:
            lejos.append(abs(a.bank))
            if s.g.i == 1:
                manda.add(a.ap["hdg"])
        else:
            cerca.append(abs(a.bank))
    dichos, pasos = _volar(av, s, cada=cada)
    assert "La pista está al frente" in dichos[-1], dichos
    assert 8 < max(lejos) < 21                       # antes: los 27 completos
    assert len(manda) < 60                            # la perilla se mueve de a pocos, no cada grado
    xy = [(p["lat"], p["lon"]) for p in pts]
    medio = [p for p in pasos if p[3] == 1 and 12 < piloto._nm(p[:2], xy[1]) < 25]
    assert medio and max(_lejos(p[:2], xy[0], xy[1]) for p in medio) < .5
    assert _lejos((av.lat, av.lon), xy[4], xy[5]) < .25


def test_mover_el_rumbo_en_pleno_giro_suave_sigue_siendo_tuyo():
    pts = _ruta()
    av = AvionReal(0.0, 0.0, alt=12000.0)
    s, dichos = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av), []
    for t in range(1500):
        x = s.paso(av.h(), float(t))
        dichos += [x] if x else []
        if s.g.i == 1 and abs(av.bank) > 9 and "rumbo" not in s.tuyo and av.ap["hdg"] != 200:
            av.ap["hdg"] = 200
        av.volar()
        if "rumbo" in s.tuyo:
            break
    assert av.ap["hdg"] == 200 and "Moviste el rumbo" in dichos[-1]


def test_una_altura_tuya_frena_la_subida_hasta_pasar_ese_punto():
    pts = _ruta()
    pts[0].update(ft=9000, tuyo=True)
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av)
    _, pasos = _volar(av, s)
    assert max(p[2] for p in pasos if p[3] == 0) < 9100 and max(p[2] for p in pasos) > 15800


def test_subiendo_respeta_el_techo_de_la_carta_y_avisa_si_no_alcanza_el_minimo():
    pts = _ruta()
    pts[0].update(ft=9000, max=9000)
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av)
    dichos, pasos = _volar(av, s)
    assert max(p[2] for p in pasos if p[3] == 0) < 9100 and max(p[2] for p in pasos) > 15800
    assert not any("Vamos bajos" in x for x in dichos)
    # El mismo punto pidiendo 15.500 o más: a ese ritmo y tan cerca no se llega, y se dice una sola vez
    lat, lon = _mover(pts[0]["lat"], pts[0]["lon"], 270, 12)
    pts[0].update(ft=15500, max=None, min=15500)
    av = Avion(lat, lon)
    s, dichos = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av), []
    for t in range(200):
        dichos.append(s.paso(av.h(vs=av.vs), float(t)) or "")
        av.volar()
    assert sum("Vamos bajos para A: la carta pide" in x for x in dichos) == 1, dichos


def test_en_tierra_queda_armado_y_toma_la_ruta_a_los_mil_pies():
    av = Avion(0.0, 0.0, alt=0.0, gs=150.0)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    assert s.paso(av.h(), 0) is None and s.paso(av.h(), 60) is None and not av.ap["on"] and s.estado == "armado"
    av.alt = 1200.0
    s.paso(av.h(), 61)
    dicho = [s.paso(av.h(lat=av.lat + i * 1e-4), 61.0 + i) for i in range(1, 4)]
    assert av.ap["on"] and av.ap["alt"] == 16000 and av.ap["flc"] and "Voy a A" in "".join(x or "" for x in dicho)


@pytest.mark.parametrize("sordo,dice", [(("AUTOPILOT_ON",), "no lo puso"), (("HEADING_BUG_SET",), "el rumbo y no hizo caso"),
                                        (("AP_ALT_VAR_SET_ENGLISH",), "la altura y no hizo caso")])
def test_un_avion_que_no_hace_caso_se_dice(sordo, dice):
    av = Avion(0.0, 0.0, sordo=sordo)
    dichos, _ = _volar(av, piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), 60)
    assert dichos[-1].startswith("No puedo controlar este avión") and dice in dichos[-1]


def _tarda(av, nombre, cuales):
    """La lectura número n de `nombre` llega vacía si `cuales(n)`: el juego tardó más de 100 ms."""
    leer, n = av.leer, [0]

    def tarde(x):
        if x == nombre:
            n[0] += 1
            if cuales(n[0]):
                return None
        return leer(x)
    av.leer = tarde
    return n


@pytest.mark.parametrize("nombre", ["AUTOPILOT_MASTER", "AUTOPILOT_HEADING_LOCK_DIR"])
def test_el_panel_vacio_al_enganchar_no_suelta_la_ruta(nombre):
    av = Avion(0.0, 0.0, alt=1200.0)
    _tarda(av, nombre, lambda n: n <= 3)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    dichos, _ = _volar(av, s, 40)
    assert av.ap["on"] and not s.fin and any("Voy a A" in x for x in dichos), dichos
    av = Avion(0.0, 0.0, alt=1200.0)
    _tarda(av, nombre, lambda n: True)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    dichos, _ = _volar(av, s, 40)
    assert s.fin and "no me deja ver" in dichos[-1] and not av.ap["on"]


@pytest.mark.parametrize("cual", range(2, 14, 2))
def test_una_lectura_vacia_no_apaga_la_bajada(cual):
    """El botón V/S prende y apaga: antes 3 de cada 9 veces entregaba el avión 3.000 pies más arriba."""
    av = Avion(0.0, 0.0)
    _tarda(av, "AUTOPILOT_VERTICAL_HOLD", lambda n: n == cual)
    dichos, _ = _volar(av, piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av))
    assert "La pista está al frente" in dichos[-1] and abs(av.alt - 1700) < 200


def test_si_no_se_ve_el_modo_se_insiste_hasta_que_se_vea():
    av = Avion(0.0, 0.0)
    _tarda(av, "AUTOPILOT_FLIGHT_LEVEL_CHANGE", lambda n: n <= 25)
    _volar(av, piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), 120)
    assert av.alt > 8000                              # antes, o lo apagaba o no volvía a intentarlo


@pytest.mark.parametrize("clase", ["Avion", "AvionReal"])
@pytest.mark.parametrize("rate", [1, 4])
def test_la_perilla_que_mueves_en_un_giro_nunca_se_pisa(clase, rate):
    """A 4x la pisaba casi la mitad de las veces: la giraba sin haber mirado en esa vuelta (2026-12-24)."""
    for espera in range(3, 43, 1 if rate == 1 else 3):
        av = globals()[clase](0.0, 0.0, alt=12000.0)
        s, giro, puesto = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), 0, False
        for k in range(1500 * rate):
            s.paso(av.h(sim_rate=rate), k / float(rate))
            if s.g.i == 1 and not puesto:
                giro += 1
                if giro == espera:
                    av.ap["hdg"], puesto = 200, True
            elif puesto and (av.ap["hdg"] != 200 or "rumbo" in s.tuyo):
                break
            av.volar()
        assert puesto and av.ap["hdg"] == 200 and "rumbo" in s.tuyo, (clase, rate, espera, av.ap["hdg"])


@pytest.mark.parametrize("evento,k,mio", [("AP_VS_VAR_SET_ENGLISH", "vs", -700), ("AP_ALT_VAR_SET_ENGLISH", "alt", 9000)])
def test_la_altura_y_el_ritmo_que_mueves_no_se_pisan_aunque_justo_tocara_cambiarlos(evento, k, mio):
    """Mueves la perilla un segundo antes de que el piloto la fuera a cambiar: tiene que mirar antes de escribir."""
    def vuelo(mueve=None):
        av, veces, t0 = Avion(0.0, 0.0, viento=(60, 200)), [], [0]
        normal = av.enviar
        av.enviar = lambda ev, x=0: (veces.append(t0[0]) if ev == evento else None, normal(ev, x))[1]
        s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
        for t in range(3000):
            t0[0] = t
            s.paso(av.h(), float(t))
            if s.fin or (mueve and t > mueve + 20):
                break
            if t == mueve:
                av.ap[k] = mio
            elif mueve and t > mueve:
                assert av.ap[k] == mio, (mueve, t, av.ap[k])
            av.volar()
        return veces
    tocan = vuelo()[1:]
    assert len(tocan) >= 3
    for t in tocan:
        vuelo(t - 1)


@pytest.mark.parametrize("evento", ["HEADING_BUG_SET", "AP_ALT_VAR_SET_ENGLISH"])
def test_a_4x_tambien_se_da_cuenta_de_que_el_avion_no_obedece(evento):
    """Llegan unas 2,3 posiciones por segundo y se piensa 4 veces: una repetida no es que el juego esté quieto."""
    av = Avion(0.0, 0.0, sordo=(evento,))
    s, t, prox, dicho = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), 0.0, 0.0, None
    while t < 30 and not s.fin:
        if t >= prox:
            vista, prox = av.h(sim_rate=4), prox + 1 / 2.3
        dicho = s.paso(vista, t)
        av.volar()
        t += .25
    assert s.fin and t < 15 and "no hizo caso" in dicho


def test_un_corte_corto_no_suelta_la_ruta_a_ninguna_velocidad():
    for rate in (1, 2, 4):
        av = Avion(0.0, 0.0)
        s, t = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), 0.0
        for _ in range(40 * rate):
            s.paso(av.h(sim_rate=rate), t)
            av.volar()
            t += 1.0 / rate
        corte = t
        while t < corte + 8:                          # reconectar tarda al menos 3 s
            assert s.paso(av.h(sim_rate=rate, connected=False), t) is None and not s.fin, (rate, t - corte)
            t += 1.0 / rate
        assert s.paso(av.h(sim_rate=rate), t) is None and not s.fin
        while not s.fin:
            t += 1.0 / rate
            dicho = s.paso(av.h(sim_rate=rate, connected=False), t)
            assert t < corte + 60
        assert "Perdí la conexión" in dicho


@pytest.mark.parametrize("rate,tope", [(1, 4.5), (4, 2.5)])
def test_si_quitas_el_piloto_lo_nota_enseguida(rate, tope):
    for espera in range(12):
        av = Avion(0.0, 0.0)
        s, t = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av), 0.0
        for _ in range(100 * rate + espera):
            s.paso(av.h(sim_rate=rate), t)
            av.volar()
            t += 1.0 / rate
        av.ap["on"], fuera = 0, t
        while not s.fin:
            s.paso(av.h(sim_rate=rate), t)
            av.volar()
            t += 1.0 / rate
        assert t - fuera <= tope, (rate, espera, t - fuera)


def test_con_el_juego_quieto_no_se_juzga_al_avion():
    """Congelado sin avisar que está en pausa (un cuadro cargando): ese rato no cuenta para contestar."""
    av = Avion(0.0, 0.0, sordo=("HEADING_BUG_SET",))
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    for t in range(4):
        s.paso(av.h(), float(t))
        av.volar()
    for t in range(4, 60):
        assert s.paso(av.h(), float(t)) is None and not s.fin, t
    av.sordo = ()
    av.ap["hdg"] = s.puesto["rumbo"][0]
    dichos, _ = [], av.volar()
    for t in range(60, 90):
        dichos.append(s.paso(av.h(), float(t)))
        av.volar()
    assert not s.fin and not any(x and "Moviste" in x for x in dichos), dichos


def test_si_mueves_el_panel_mandas_tu():
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    dichos, _ = _volar(av, s, 120, lambda t, a: a.ap.update(alt=8000) if t == 60 else None)
    assert "Cambiaste la altura" in dichos[-1] and not s.fin and av.ap["alt"] == 8000
    # En medio de un giro, cuando la perilla cambia a cada rato, tampoco se la pelea
    for cuando in (90, 480):
        av = Avion(0.0, 0.0)
        s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
        dichos, _ = _volar(av, s, cuando + 30, lambda t, a: a.ap.update(hdg=200) if t == cuando else None)
        assert "Moviste el rumbo" in dichos[-1] and av.ap["hdg"] == 200 and not s.fin, cuando
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    dichos, _ = _volar(av, s, 120, lambda t, a: a.ap.update(on=0) if t == 60 else None)
    assert "el avión es tuyo" in dichos[-1] and s.fin and not av.ap["on"]


def test_lo_que_mueves_queda_tuyo_hasta_volver_a_la_ruta():
    av, pts = Avion(0.0, 0.0), piloto.limpiar(_ruta())
    s = piloto.Seguidor(pts, 16000.0, av.h(), av)
    _volar(av, s, 90, lambda t, a: a.ap.update(hdg=130, alt=9000) if t == 60 else None)
    assert s.resumen(av.h())["tuyo"] == ["rumbo"] and av.ap["on"]
    # Ni el paso del tiempo ni una ruta nueva le quitan lo suyo
    s.cambiar_ruta(pts, 15000.0, av.h())
    dichos = [s.paso(av.h(), 90.0 + i) for i in range(300) if not av.volar()]
    assert not any(dichos) and (av.ap["hdg"], av.ap["alt"]) == (130, 9000) and not s.fin
    # «Volver a la ruta»: se activa otra vez y sigue donde iba
    s = piloto.Seguidor(pts, 16000.0, av.h(), av, s.g.hechos)
    dichos, _ = _volar(av, s)
    assert s.fin and "La pista está al frente" in dichos[-1], dichos


def test_el_ritmo_de_bajada_que_pones_no_se_pisa():
    av, puesto = Avion(0.0, 0.0), []
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)

    def mueve(t, a):
        if s.g.bajando and not puesto and a.alt < 14500:
            a.ap["vs"] = -900
            puesto.append(t)
        elif puesto and t < puesto[0] + 120:
            assert a.ap["vs"] == -900, t - puesto[0]
    dichos, _ = _volar(av, s, 4000, mueve)
    assert puesto and sum("Cambiaste el ritmo" in x for x in dichos) == 1, dichos


def test_si_pones_otro_modo_no_te_lo_quita():
    av = Avion(0.0, 0.0)
    leer, av.leer = av.leer, lambda n: av.ap["hdgon"] if n == "AUTOPILOT_HEADING_LOCK" else leer(n)
    s = piloto.Seguidor(piloto.limpiar(_ruta()), 16000.0, av.h(), av)
    dichos, _ = _volar(av, s, 90, lambda t, a: a.ap.update(hdgon=0) if t == 60 else None)
    assert "Cambiaste el modo" in dichos[-1] and not s.fin and not av.ap["hdgon"]


@pytest.mark.parametrize("elev", [0.0, 900.0])
def test_en_la_final_sigue_bajando_y_entrega_a_mil_pies(elev):
    pts = piloto.limpiar(_ruta())
    del pts[4]
    pts[3]["ft"] = 2600.0 + elev                  # el último punto con altura, a 11 millas: como en Cali
    pts[-1]["elev"] = elev
    av = Avion(0.0, 0.0, suelo=elev)
    s = piloto.Seguidor(pts, 16000.0, av.h(), av)
    dichos, _ = _volar(av, s)
    assert "La pista está al frente" in dichos[-1] and av.alt - elev == pytest.approx(1000, abs=250)


def test_la_bajada_es_pareja_y_mas_suave_cerca_del_suelo():
    """En el primer vuelo real clavaba el avión cerca de cada punto y después nivelaba (2026-12-22)."""
    pts, ritmos = piloto.limpiar(_ruta()), []
    del pts[4]
    pts[3]["ft"], pts[-1]["elev"] = 2600.0, 0.0
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(pts, 16000.0, av.h(), av)
    _, pasos = _volar(av, s, 4000, lambda t, a: ritmos.append((a.alt, a.ap["vs"])) if s.g.bajando else None)
    vs = [v for _, v in ritmos]
    assert min(vs) >= -1700 and max(abs(a - b) for a, b in zip(vs, vs[1:])) <= 300
    assert all(v >= -1300 for alt, v in ritmos if alt < 3000)
    baja = [p[4] for p in pasos if 1500 < p[2] < 15000 and p[3] >= 1][-900:]
    assert max(baja) < -700                                     # sin nivelar por el camino


def test_la_pendiente_respeta_minimos_y_techos():
    f = piloto.pendiente
    assert f(10000, [(30, 1000, 1000)])[0] == 300
    assert f(10000, [(10, 9000, math.inf), (30, 1000, 1000)])[0] == 100           # no antes de pasar el mínimo
    assert f(10000, [(10, 5000, 6000), (30, 1000, 1000)])[0] == 400               # «a 6.000 o menos» de la carta
    assert [piloto.vs_tope(x, 180) for x in (2000, 4000, 9000, 14000, 30000)] == [1200, 1400, 1800, 2200, 2500]


def test_terreno_pausa_y_teletransporte():
    av = Avion(0.0, 0.0, alt=16000.0)
    pts = _ruta()
    s = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av)

    def sube_el_suelo(t, a):
        a.suelo = a.alt - 1000 if s.g.bajando and s.g.i <= 2 and a.alt < 15000 else 0.0
    dichos, _ = _volar(av, s, 4000, sube_el_suelo)
    assert any("¡Terreno!" in x for x in dichos) and av.alt > 11500

    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(piloto.limpiar(pts), 16000.0, av.h(), av)
    _volar(av, s, 30)
    av.ap["hdg"] = 10                       # en pausa no se juzga nada
    assert all(s.paso(av.h(pausado=True), 30.0 + i) is None for i in range(60)) and not s.fin
    assert "Cambiaste de lugar" in s.paso(av.h(lat=av.lat + 3), 95.0)


def test_cambiar_la_pista_en_vuelo_no_devuelve_al_punto_que_ya_paso():
    pts = piloto.limpiar(_ruta())
    av = Avion(0.0, 0.0)
    s = piloto.Seguidor(pts, 16000.0, av.h(), av)
    _volar(av, s, 520)
    assert s.g.i == 1 and len(s.g.hechos) == 1
    s.cambiar_ruta(pts, 16000.0, av.h())                  # la página todavía no quitó el A
    assert s.g.meta["id"] == "B" and s.g.desde != (av.lat, av.lon)
    s.cambiar_ruta([dict(pts[3], id="OTRA", lat=pts[3]["lat"] + .5), pts[5]], 16000.0, av.h())
    assert s.g.meta["id"] == "OTRA" and not s.fin


def test_empezar_a_mitad_de_la_ruta():
    pts = piloto.limpiar(_ruta())
    lat, lon = _mover(pts[0]["lat"], pts[0]["lon"], 30, 25)
    g = piloto.Guia(pts, 16000, {"lat": lat, "lon": lon})
    assert g.meta["id"] == "B"
    assert piloto.Guia(pts, 16000, {"lat": 0, "lon": -.2}).meta["id"] == "A"
    # Volver desde 20 millas al lado de la ruta: al punto que seguía, no al primero
    lat, lon = _mover(lat, lon, 120, 20)
    assert piloto.Guia(pts, 16000, {"lat": lat, "lon": lon}, g.hechos).meta["id"] == "B"


# La llegada de Pereira por la 08: pasa de largo, da la vuelta y vuelve. Vuelo real del 2026-12-24
_PEREIRA = [("MATRO", 5.14111, -75.71056, 14000, 14000, 12000), ("URANO", 4.94272, -75.79897, 13900, None, 12000),
            ("PE800", 4.86361, -75.85413, 12100, 13000, 11000), ("PE801", 4.84304, -75.91767, 11000, None, 11000),
            ("PE802", 4.81731, -75.9971, 10000, None, 9000), ("DONBI", 4.73761, -75.97147, 8500, None, 8000),
            ("SURVA", 4.76334, -75.89204, 7000, 7000, 7000), ("PULBO", 4.78391, -75.82849, 6000, 6000, 6000)]


def _pereira():
    pts = [{"id": i, "lat": la, "lon": lo, "ft": ft, "max": hi, "min": lo_, "baja": True} for i, la, lo, ft, hi, lo_ in _PEREIRA]
    pts = piloto.limpiar(pts + [{"id": "la pista 08", "lat": 4.81267, "lon": -75.7395, "ft": None}])
    pts[-1]["elev"] = 4416.0
    return pts


@pytest.mark.parametrize("radio", [2.5, 4.5])
def test_si_el_mapa_quita_el_punto_al_que_iba_sigue_con_el_que_viene(radio):
    """Quitaba PE800 a 2,5 millas y el piloto saltaba al final de la ruta: giro brusco y altísimo a la pista."""
    pts, lat, lon = _pereira(), 5.4, -75.62
    av = Avion(lat, lon, alt=19000.0, hdg=200.0, gs=270.0, suelo=4416.0)
    av.ap["on"] = 1
    s, queda, metas = piloto.Seguidor(pts, 20000.0, av.h(heading=av.hdg), av), list(pts), []
    for t in range(3000):
        s.paso(av.h(heading=av.hdg), float(t))
        if s.fin:
            break
        if s.g.meta["id"] not in metas:
            metas.append(s.g.meta["id"])
        av.volar()
        av.tas = max(170.0, av.tas - (.25 if av.alt < 14500 else 0))
        if len(queda) > 1 and piloto._nm((av.lat, av.lon), (queda[0]["lat"], queda[0]["lon"])) <= radio:
            queda = queda[1:]
            s.cambiar_ruta(queda, 20000.0, av.h(heading=av.hdg))
    assert metas == [q["id"] for q in pts]
    assert s.fin and av.alt - 4416 < 1100, av.alt


def test_activarlo_antes_de_una_vuelta_no_se_salta_la_vuelta():
    h = {"lat": 4.927, "lon": -75.813, "alt": 13252.0, "gs": 250, "heading": 212.0}
    assert piloto.Guia(_pereira()[2:], 20000, h).meta["id"] == "PE800"


def test_si_te_entrega_la_pista_muy_alto_lo_dice():
    pts = _pereira()[-2:]
    av = Avion(4.79, -75.80, alt=11000.0, hdg=72.0, gs=220.0, suelo=4416.0)
    av.ap["on"] = 1
    s = piloto.Seguidor(pts, 20000.0, av.h(), av)
    dichos, _ = _volar(av, s, 600)
    assert s.fin and "Vas muy alto" in dichos[-1] and "da una vuelta" in dichos[-1]


def test_limpiar_y_ordenes_por_voz():
    assert piloto.limpiar([{"lat": 1, "lon": "x"}, None, {"lat": 99, "lon": 1}, {"lat": 1, "lon": 2, "ft": -5}, "a"]) == [] == piloto.limpiar({})
    for t in ("sigue la ruta", "Sigue el plan de vuelo, por favor", "oye vuela el plan"):
        assert piloto.es_orden(t) is True, t
    for t in ("deja de seguir la ruta", "no sigas el plan", "suelta la ruta"):
        assert piloto.es_orden(t) is False, t
    for t in ("¿cuál es la ruta?", "no sé qué dice el plan", "díctame la ruta", "¿sigue la ruta por BOG?", "sube a 12000", "trae mi plan de simbrief"):
        assert piloto.es_orden(t) is None, t


def test_rutas_de_la_app(monkeypatch):
    c, post = appmod.app.test_client(), lambda **d: c.post("/api/piloto", json=d)
    monkeypatch.setitem(appmod._piloto, "s", None)
    monkeypatch.setitem(appmod.state, "piloto", None)
    assert post(prender=True).status_code == 400 and post(puntos=_ruta()).status_code == 409
    assert post(prender=False).get_json()["piloto"] is None
    sim = SimFalso(AUTOPILOT_MASTER=0, AUTOPILOT_HEADING_LOCK_DIR=0, AUTOPILOT_ALTITUDE_LOCK_VAR=5000)
    conectar_sin_bucle(monkeypatch, sim)
    for k, v in Avion(0.0, 0.0).h().items():
        monkeypatch.setitem(appmod.state, k, v)
    assert post(prender=True, puntos=_ruta(), control=False).status_code == 409
    monkeypatch.setitem(appmod.NAV, "airports", [{"icao": "SKCL", "elev_ft": "3162"}])
    assert post(prender=True, puntos=_ruta(), crucero=16000, destino="XXXX").get_json()["ok"]
    d = post(prender=True, puntos=_ruta(), crucero=16000, destino="SKCL").get_json()
    assert appmod._piloto["s"].g.p[-1]["elev"] == 3162
    assert d["ok"] and d["piloto"]["estado"] == "armado"
    appmod._paso_piloto(0)
    assert ("AUTOPILOT_ON", 0) in sim.eventos and appmod.state["piloto"]["estado"] == "enganchando"
    assert post(puntos=_ruta()[1:], crucero=16000).get_json()["ok"]
    d = post(prender=False).get_json()
    assert d["piloto"]["estado"] == "fin" and "Dejé de seguir" in d["piloto"]["texto"] and appmod._piloto["s"] is None
    r = c.post("/api/copiloto", json={"texto": "sigue la ruta"}).get_json()
    assert r["accion"] == "piloto_on"


def test_una_altura_vacia_no_sale_como_nivel_del_mar():
    from server import flight_store
    t = flight_store._simplificar_traza([[5.0, -75.0, 9000.0], [5.01, -75.01, None], [5.02, -75.0, 9010.0]])
    assert min(p[2] for x in t for p in x) >= 9000
