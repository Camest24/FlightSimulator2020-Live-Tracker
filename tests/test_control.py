"""El copiloto mueve el avión (server/control.py): qué se entiende, qué se niega y qué se comprueba."""
import struct
import threading

import pytest

import app as appmod
import simfalso
from server import control, copiloto, navdata, pmdg

H = {"alt": 14200, "agl": 9000, "ias": 286, "on_ground": False, "rumbo_avion": 100, "suelo_ft": 8361,
     "avion": "Airbus A330", "tipo": "A333"}


def _ordenes(frase, h=H):
    r = control.entender(frase, h)
    assert r and r["que"] == "ordenes", (frase, r)
    return {k: v for k, v in r["ordenes"].items() if k != "sentido"}


# ---- Entender ----
@pytest.mark.parametrize("frase,o", [
    ("activa el piloto automatrico y establece una altura de 5000ft , y así", {"ap": True, "alt": 5000}),
    ("prende el ap", {"ap": True}), ("pon el autopliloto a 12 mil pies", {"ap": True, "alt": 12000}),
    ("¿puedes activar el piloto automático?", {"ap": True}), ("quiero que actives el piloto", {"ap": True}),
    ("quita el piloto automatico", {"ap": False}), ("desactiva el ap", {"ap": False}),
    ("sube a 18000", {"alt": 18000}), ("sube a cinco mil pies", {"alt": 5000}), ("sube a FL210", {"alt": 21000}),
    ("sube a nivel dos uno cero", {"alt": 21000}), ("sube a diez mil quinientos", {"alt": 10500}),
    ("sube a treinta y cinco mil pies", {"alt": 35000}), ("quiero que bajes a 9.000", {"alt": 9000}),
    ("desciende a 8 mil", {"alt": 8000}), ("mantén la altura", {"alt": 14200}), ("altura 5000", {"alt": 5000}),
    ("baja a 9.000 pies a 1500 pies por minuto", {"alt": 9000, "vs": -1500}), ("sube a 2000 pies por minuto", {"vs": 2000}),
    ("gira a la derecha rumbo 270", {"rumbo": 270}), ("gira 20 grados a la derecha", {"rumbo": 120}),
    ("gira 120 grados a la izquierda", {"rumbo": 340}), ("rumbo norte", {"rumbo": 360}), ("rumbo 090", {"rumbo": 90}),
    ("pon rumbo al sur y velocidad 250", {"rumbo": 180, "vel": 250}), ("baja la velocidad a 200", {"vel": 200}),
    ("reduce a 210 nudos", {"vel": 210}), ("acelera a 280", {"vel": 280}),
    ("establece rumbo 090, altura 11000 y velocidad 240", {"rumbo": 90, "alt": 11000, "vel": 240})])
def test_entiende(frase, o):
    assert _ordenes(frase) == o


@pytest.mark.parametrize("frase,dice", [
    ("sube a 250", "nivel 250"), ("pon 5000", "¿es altura"), ("sube un poco", "¿Hasta qué altura"),
    ("gira a la izquierda", "¿Hasta qué rumbo"), ("gira a la izquierda 90", "¿Al rumbo 090"),
    ("sube a 5000 y luego a 10000", "10.000"), ("sube a 3000 metros", "en pies"), ("pon mach 0.78", "nudos"),
    ("cambia la altura", "¿A cuánto?"), ("quita el piloto y baja a 9000", "¿Lo quito"), ("baja el tren", "todavía no"),
    ("pon los flaps en 2", "todavía no"), ("prende las luces y sube a 20000", "todavía no"), ("no subas a 20000", "no toco nada"),
    ("no actives el piloto", "no toco nada")])
def test_si_duda_pregunta_y_no_manda_nada(frase, dice):
    r = control.entender(frase, H)
    assert r["que"] != "ordenes" and dice in r["texto"], r


@pytest.mark.parametrize("frase", ["¿puedo subir a 35000?", "¿cómo activo el autopiloto?", "el autopiloto no prende",
                                   "¿a qué velocidad bajo a 5000?", "pon la música", "hola", "", "¿cuándo bajo a 3000?",
                                   "¿subo a 35000?", "¿qué altura pongo?"])
def test_una_pregunta_no_es_una_orden(frase):
    assert control.entender(frase, H) is None


def test_ninguna_pregunta_de_siempre_mueve_el_avion():
    from test_copiloto import PREGUNTAS
    for frase, _que, _dice in PREGUNTAS:
        assert control.entender(frase, H) is None, frase


# ---- Revisar ----
@pytest.mark.parametrize("o,cambia,no,duda", [
    ({"alt": 20000}, {}, None, None),
    ({"alt": 5000}, {}, "está el suelo", None),
    ({"alt": 9000}, {}, None, "montañas"),
    ({"alt": 12000, "sentido": 1}, {}, None, "hay que bajar"),
    ({"alt": 99000}, {}, "no es una altura", None),
    ({"ap": True}, {"on_ground": True}, "En tierra", None),
    ({"ap": True}, {"agl": 200}, "cerca del suelo", None),
    ({"ap": True}, {"on_ground": None}, "En tierra", None),
    ({"ap": False}, {}, None, "en tus manos"),
    ({"vel": 150}, {}, None, "lento"), ({"vel": 600}, {}, "no es una velocidad", None),
    ({"rumbo": 400}, {}, "de 1 a 360", None), ({"vs": -9000}, {}, "por minuto", None),
    ({"alt": 5000}, {"on_ground": True, "alt": 7000, "agl": 0}, None, None)])
def test_revisar(o, cambia, no, duda):
    a, b = control.revisar(dict(o), dict(H, **cambia))
    assert (no in a if no else a is None) and (duda in b if duda else b is None), (a, b)


# ---- La subida o la bajada va siempre hacia la altura pedida ----
MAR = {"alt": 10000, "agl": 10000, "ias": 286, "on_ground": False, "rumbo_avion": 100, "avion": "Airbus A330", "tipo": "A333"}


@pytest.mark.parametrize("frase,alt,vs", [
    ("baja a 12000 a 1500 pies por minuto", 10000, 1500), ("sube a 5000 a 1500 pies por minuto", 12000, -1500),
    ("baja a 12000 a 1500 pies por minuto y rumbo 270", 10000, 1500),
    ("pon 12000 pies a 1500 por minuto y baja la velocidad a 250", 10000, 1500),
    ("baja a 8000 a 1500 pies por minuto", 10000, -1500)])
def test_el_regimen_nunca_aleja_de_la_altura_pedida(frase, alt, vs):
    h = dict(MAR, alt=alt, agl=alt)
    r = control.entender(frase, h)
    assert r["que"] == "ordenes", r
    control.revisar(r["ordenes"], h)
    assert r["ordenes"]["vs"] == vs


@pytest.mark.parametrize("frase,pregunta", [
    ("baja a 12000 a 1500 pies por minuto y rumbo 270", True), ("rumbo 270 y sube a 8000", True),
    ("baja la velocidad a 250 y pon 12000 pies", False), ("sube a 280 nudos y altura 9000 pies", False)])
def test_si_el_verbo_dice_lo_contrario_pregunta_aunque_haya_rumbo_o_velocidad(frase, pregunta):
    o = control.entender(frase, MAR)["ordenes"]
    no, duda = control.revisar(o, MAR)
    assert no is None and bool(duda and "hay que" in duda) is pregunta, duda


def test_ya_en_la_altura_no_se_le_pone_regimen():
    o = control.entender("sube a 10000 a 1500 pies por minuto", dict(MAR, alt=10080))["ordenes"]
    control.revisar(o, dict(MAR, alt=10080))
    assert o["alt"] == 10000 and "vs" not in o


def test_menos_regimen_hacia_una_altura_mas_alta_se_pregunta():
    r = control.entender("altura 12000 a menos 1500 pies por minuto", MAR)
    assert r is None or r["que"] == "preguntar"
    r = control.entender("pon altura 12000 y menos 1500 pies por minuto", MAR)
    assert r["que"] == "preguntar" and "hay que subir" in r["texto"]


@pytest.mark.parametrize("vs,panel,alt,agl,dice", [
    (-1500, 14000, 10000, 10000, "¿Hasta qué altura bajo?"),        # la del panel queda arriba: no frena la bajada
    (-1500, 10000, 10000, 10000, "¿Hasta qué altura bajo?"),        # la del panel es esta misma
    (-1500, None, 10000, 10000, "¿Hasta qué altura bajo?"),         # no se ve
    (2000, 8000, 10000, 10000, "¿Hasta qué altura subo?"),
    (-1500, 5000, 10000, 5200, "está el suelo")])
def test_subir_o_bajar_sin_altura_solo_si_algo_lo_frena(vs, panel, alt, agl, dice):
    no, duda = control.revisar({"vs": vs}, dict(MAR, alt=alt, agl=agl, panel={"ap": True, "alt": panel}))
    assert no and dice in no and duda is None, (no, duda)


def test_subir_o_bajar_hasta_la_altura_del_panel():
    assert control.revisar({"vs": -1500}, dict(MAR, panel={"ap": True, "alt": 6000})) == (None, None)
    assert control.revisar({"vs": 2000}, dict(MAR, panel={"ap": True, "alt": 20000})) == (None, None)
    no, duda = control.revisar({"vs": -1500}, dict(MAR, panel={"ap": True, "alt": 6000}, suelo_ft=5000))
    assert no is None and "6.000 pies queda bajo" in duda
    no, _ = control.revisar({"vs": -1500}, dict(MAR, panel={"ap": False, "alt": 6000}))
    assert "piloto automático está quitado" in no


# ---- «Baja 5.000 pies» no es «baja a 5.000» ----
@pytest.mark.parametrize("frase,alt,queda", [
    ("baja otros 5000 pies", 35000, 30000), ("baja 5.000 pies más", 35000, 30000), ("sube 2000 más", 20000, 22000),
    ("sube otros cinco mil", 20000, 25000), ("vuela 2000 pies más alto", 20000, 22000), ("ve mil pies más abajo", 20000, 19000),
    ("sube 2000 pies", 20000, 22000),                      # a 2.000 no se llega subiendo
    ("baja 500 pies", 20000, 19500), ("baja 5000 pies", 10000, 5000),         # las dos dan lo mismo
    ("sube a 5000 pies", 3000, 5000), ("sube 35000 pies", 20000, 35000), ("baja a unos 5000 pies", 35000, 5000),
    ("baja a 5000 pies más o menos", 35000, 5000), ("sube la altura a 24000", 20000, 24000),
    ("baja otros 5000 pies y rumbo 270", 35000, 30000)])
def test_cuanto_bajar_no_es_hasta_donde(frase, alt, queda):
    assert _ordenes(frase, dict(MAR, alt=alt, agl=alt))["alt"] == queda


@pytest.mark.parametrize("frase,alt,a,mas", [
    ("baja 5000 pies", 35000, 5000, 30000), ("baja cinco mil pies", 35000, 5000, 30000), ("sube 5000 pies", 3000, 5000, 8000),
    ("baja la altura 5000 pies", 35000, 5000, 30000), ("baja unos 6000 pies", 35000, 6000, 29000)])
def test_sin_el_a_pregunta_cual_de_las_dos(frase, alt, a, mas):
    r = control.entender(frase, dict(MAR, alt=alt, agl=alt))
    assert r["que"] == "elegir" and "¿" in r["texto"], r
    assert [o["alt"] for _, o in r["opciones"]] == [a, mas]
    # Los botones son órdenes completas: tocar uno viejo hace justo lo que dice
    assert [_ordenes(b, dict(MAR, alt=alt, agl=alt))["alt"] for b, _ in r["opciones"]] == [a, mas]


def test_con_el_suelo_en_medio_solo_queda_una_lectura():
    """A 14.200 con el terreno a 5.200, «baja 3.000 pies» no puede ser «baja a 3.000»."""
    assert _ordenes("baja 3000 pies")["alt"] == 11200
    assert _ordenes("baja 9000 pies")["alt"] == 9000              # y 9.000 menos quedaría debajo del suelo


@pytest.mark.parametrize("contesta,alt", [
    ("a 5000", 5000), ("hasta cinco mil", 5000), ("Baja a 5.000 pies", 5000), ("5000 más", 30000), ("otros 5000", 30000),
    ("Baja 5.000 pies más", 30000), ("la primera", 5000), ("sí, la segunda", 30000)])
def test_se_contesta_con_el_boton_o_hablando(contesta, alt):
    r = control.entender("baja 5000 pies a 1500 pies por minuto", dict(MAR, alt=35000, agl=35000))
    control.guardar_opciones(r, ahora=100)
    e = control.elegir(contesta, ahora=110)
    assert e["que"] == "ordenes" and (e["ordenes"]["alt"], e["ordenes"]["vs"]) == (alt, -1500)
    assert control.elegir(contesta, ahora=111) is None           # se gasta


def test_contestar_otra_cosa_a_las_dos_opciones():
    r = control.entender("baja 5000 pies", dict(MAR, alt=35000, agl=35000))
    control.guardar_opciones(r, ahora=100)
    assert control.elegir("sí", ahora=101)["que"] == "elegir"      # «sí» no dice cuál: se vuelve a preguntar
    control.guardar_opciones(r, ahora=100)
    assert control.elegir("no", ahora=101) == {"que": "no", "texto": control.NADA}
    for otra in ("¿cómo vamos?", "baja a 9000", "hasta 9000", "dame un segundo", "¿cuál es la primera?", "más despacio"):
        control.guardar_opciones(r, ahora=100)
        assert control.elegir(otra, ahora=101) is None, otra
        assert control.elegir("a 5000", ahora=102) is None
    control.guardar_opciones(r, ahora=100)
    assert "mucho rato" in control.elegir("la segunda", ahora=140)["texto"]


# ---- Confirmar ----
def test_el_si_vale_una_vez_y_por_poco_tiempo():
    control.guardar_pendiente({"ap": False}, ahora=100)
    assert control.responder_pendiente("Sí, dale", ahora=110) == {"ap": False}
    assert control.responder_pendiente("sí", ahora=111) is None
    control.guardar_pendiente({"ap": False}, ahora=100)
    assert control.responder_pendiente("sí", ahora=140) == "tarde"
    control.guardar_pendiente({"ap": False}, ahora=100)
    assert control.responder_pendiente("no", ahora=101) is False
    control.guardar_pendiente({"ap": False}, ahora=100)
    assert control.responder_pendiente("¿cómo vamos?", ahora=101) is None
    assert control.responder_pendiente("sí", ahora=102) is None          # preguntó otra cosa: se olvidó


# ---- Hablarle a cada avión ----
class Avion:
    """Un avión falso por familia: guarda lo que le mandan y obedece (o no)."""
    def __init__(self, tipo, obedece=True, **panel):
        self.tipo, self.obedece, self.mandado = tipo, obedece, []
        self.p = dict({"ap": 0, "alt": 14200, "rumbo": 100, "vel": 250, "vs": 0, "flc": 0, "lvl_chg": 0, "hdg_sel": 0, "vs_luz": 0}, **panel)

    def leer(self, n):
        clase = control.FlyByWire if n.startswith("L:") else control.Estandar
        if (clase is control.FlyByWire) != (self.tipo == "fbw"):
            return 0 if clase is control.FlyByWire else 0
        extra = {"AUTOPILOT_FLIGHT_LEVEL_CHANGE": "flc", "AUTOPILOT_VERTICAL_HOLD": "vs_luz"}
        k = extra.get(n) or next(k for k in ("ap", "alt", "rumbo", "vel", "vs") if getattr(clase, k.upper()) == n)
        return self.p[k]

    def pmdg(self):
        if self.tipo != "pmdg":
            return None
        return dict(self.p, cmd_a=self.p["ap"], cmd_b=0, vel_apagada=0, vs_apagada=0, con_corriente=1, modelo=5)

    def enviar(self, ev, v=0):
        self.mandado.append((ev, v))
        if not self.obedece:
            return True
        p = self.p
        if self.tipo == "pmdg":
            n = int(ev[1:]) - 69632
            if n in (14502, 14504, 14505, 14506):
                p[{14502: "vel", 14504: "rumbo", 14505: "alt", 14506: "vs"}[n]] = v - (10000 if n == 14506 else 0)
            elif v == 0x20000000:
                if n == 1004:
                    p["ap"] = 0
                else:
                    k = {391: "lvl_chg", 392: "hdg_sel", 395: "vs_luz", 402: "ap"}[n]
                    p[k] = 1 - p[k]
        else:
            valores = {"AP_ALT_VAR_SET_ENGLISH": "alt", "HEADING_BUG_SET": "rumbo", "AP_SPD_VAR_SET": "vel",
                       "AP_VS_VAR_SET_ENGLISH": "vs", "A32NX.FCU_ALT_SET": "alt", "A32NX.FCU_HDG_SET": "rumbo",
                       "A32NX.FCU_SPD_SET": "vel", "A32NX.FCU_VS_SET": "vs"}
            if ev in valores and ev.startswith("A32NX") == (self.tipo == "fbw"):
                p[valores[ev]] = v
            elif ev in ("AUTOPILOT_ON", "AUTOPILOT_OFF") and self.tipo == "std":
                p["ap"] = int(ev == "AUTOPILOT_ON")
            elif ev == "A32NX.FCU_AP_1_PUSH":
                p["ap"] = 1 - p["ap"]
            elif ev == "FLIGHT_LEVEL_CHANGE":
                p["flc"] = 1 - p["flc"]
        return True


FAMILIAS = {"std": ("Airbus A330-300 Avianca", "A333"), "fbw": ("FWB Latam PT-TMN", "A20N"), "pmdg": ("PMDG 737-800 WINGO", "B738")}


def _hacer(o, avion, **h):
    t = [0.0]
    titulo, tipo = FAMILIAS[avion.tipo]
    return control.ejecutar(o, dict(H, avion=titulo, tipo=tipo, **h), avion,
                            dormir=lambda s: t.__setitem__(0, t[0] + s), reloj=lambda: t[0])


@pytest.mark.parametrize("cual", FAMILIAS)
def test_todo_junto_en_cada_familia(cual):
    a = Avion(cual)
    r = _hacer({"ap": True, "alt": 20000, "rumbo": 270, "vel": 280}, a)
    assert r["ok"] and r["texto"].startswith("Listo: ") and "FL200" in r["texto"] and "270" in r["texto"]
    assert (a.p["ap"], a.p["alt"], a.p["rumbo"], a.p["vel"]) == (1, 20000, 270, 280)


@pytest.mark.parametrize("cual,evento", [("std", ("FLIGHT_LEVEL_CHANGE", 0)), ("fbw", ("A32NX.FCU_ALT_PULL", 0)),
                                         ("pmdg", ("#70023", 0x20000000))])
def test_solo_persigue_la_altura_con_el_piloto_puesto(cual, evento):
    con, sin, tierra = Avion(cual, ap=1), Avion(cual), Avion(cual, ap=1)
    _hacer({"alt": 20000}, con)
    r = _hacer({"alt": 20000}, sin)
    _hacer({"alt": 20000}, tierra, on_ground=True)
    assert evento in con.mandado and evento not in sin.mandado and evento not in tierra.mandado
    assert "está quitado" in r["texto"]


@pytest.mark.parametrize("cual", FAMILIAS)
def test_bajada_con_regimen(cual):
    a = Avion(cual, ap=1)
    assert _hacer({"alt": 11000, "vs": -1500}, a)["ok"] and a.p["vs"] == -1500


def test_no_vuelve_a_tocar_un_boton_que_ya_esta_prendido():
    for cual in FAMILIAS:
        a = Avion(cual, ap=1)
        assert "ya estaba puesto" in _hacer({"ap": True}, a)["texto"] and not a.mandado
    a = Avion("pmdg", ap=1, lvl_chg=1, hdg_sel=1)
    _hacer({"alt": 20000, "rumbo": 90}, a)
    assert a.p["lvl_chg"] == 1 and a.p["hdg_sel"] == 1


@pytest.mark.parametrize("cual", FAMILIAS)
def test_si_el_avion_no_obedece_lo_dice(cual):
    r = _hacer({"ap": True, "alt": 20000}, Avion(cual, obedece=False))
    assert not r["ok"] and r["texto"].startswith("No puedo controlar este avión") and "Listo" not in r["texto"]
    assert r["fallo"][0] == "autopiloto"


def test_si_obedece_a_medias_dice_que_si_y_que_no():
    a = Avion("std")
    normal = a.enviar
    a.enviar = lambda ev, v=0: True if ev == "HEADING_BUG_SET" else normal(ev, v)
    r = _hacer({"alt": 20000, "rumbo": 270}, a)
    assert "Listo: la altura" in r["texto"] and "no me dejó poner el rumbo 270" in r["texto"] and r["fallo"] == ["rumbo"]


def test_si_no_se_puede_leer_no_dice_listo():
    a = Avion("std")
    a.leer = lambda n: None
    r = _hacer({"alt": 20000}, a)
    assert not r["ok"] and "Listo" not in r["texto"] and "no me deja ver" in r["texto"]


def test_pmdg_sin_datos_no_toca_ningun_boton():
    a = Avion("pmdg")
    a.pmdg = lambda: None
    r = _hacer({"ap": True}, a)
    assert "No puedo controlar el PMDG" in r["texto"] and not a.mandado


# ---- Una lectura vacía es que el juego iba tarde, no que el botón esté apagado ----
def _tarda(avion, nombre, veces=1):
    """La variable `nombre` llega vacía las primeras `veces`. "pmdg": el bloque entero, después de la primera."""
    quedan = [veces]
    if nombre == "pmdg":
        real, n = avion.pmdg, [0]

        def bloque():
            n[0] += 1
            if n[0] > 1 and quedan[0]:
                quedan[0] -= 1
                return None
            return real()
        avion.pmdg = bloque
        return avion
    leer = avion.leer

    def tarde(n):
        if n == nombre and quedan[0]:
            quedan[0] -= 1
            return None
        return leer(n)
    avion.leer = tarde
    return avion


@pytest.mark.parametrize("cual,nombre,panel,orden,boton", [
    ("std", "AUTOPILOT_VERTICAL_HOLD", {"vs_luz": 1, "vs": -1000}, {"alt": 9000, "vs": -1800}, "AP_VS_HOLD"),
    ("std", "AUTOPILOT_FLIGHT_LEVEL_CHANGE", {"flc": 1}, {"alt": 20000}, "FLIGHT_LEVEL_CHANGE"),
    ("std", "AUTOPILOT_MASTER", {}, {"alt": 20000}, None),
    ("fbw", control.FlyByWire.AP, {}, {"ap": True}, "A32NX.FCU_AP_1_PUSH"),
    ("pmdg", "pmdg", {"lvl_chg": 1, "hdg_sel": 1}, {"alt": 20000, "rumbo": 90}, "#%d" % (69632 + 391)),
    ("pmdg", "pmdg", {"vs_luz": 1, "hdg_sel": 1}, {"alt": 9000, "vs": -1800, "rumbo": 90}, "#%d" % (69632 + 395))])
def test_una_lectura_vacia_no_oprime_un_boton_que_ya_estaba(cual, nombre, panel, orden, boton):
    a = _tarda(Avion(cual, ap=1, **panel), nombre)
    r = _hacer(orden, a)
    assert boton not in [e for e, _ in a.mandado] and a.p["ap"] == 1, a.mandado
    assert all(a.p[k] == v for k, v in panel.items() if k != "vs"), a.p
    assert r["ok"] or "Listo" in r["texto"], r
    if boton is None:                      # sin saber que el piloto iba puesto, dejaba la altura y no subía
        assert ("FLIGHT_LEVEL_CHANGE", 0) in a.mandado


def test_si_no_se_ve_el_modo_no_se_toca_y_se_dice():
    a = _tarda(Avion("std", ap=1, vs_luz=1), "AUTOPILOT_VERTICAL_HOLD", 99)
    r = _hacer({"alt": 9000, "vs": -1800}, a)
    assert "AP_VS_HOLD" not in [e for e, _ in a.mandado] and "Si no empieza a moverse" in r["texto"]
    a = _tarda(Avion("fbw", ap=1), control.FlyByWire.AP, 99)
    r = _hacer({"ap": True}, a)
    assert not a.mandado and not r["ok"] and "pídemelo otra vez" in r["texto"]


def test_con_el_piloto_quitado_no_dice_que_el_avion_no_hizo_caso():
    a = Avion("std")
    r = _hacer({"alt": 9000, "vs": -1500}, a)
    assert "Listo: la altura" in r["texto"] and "no me dejó" not in r["texto"] and "está quitado" in r["texto"]


def test_mantener_la_altura_subiendo_tambien_la_mantiene():
    """A 14.200 y subiendo a 2.000 por minuto en V/S, dejar 14.200 en la perilla no frena nada: ya se pasó."""
    a = Avion("std", ap=1, vs_luz=1, vs=2000)
    _hacer({"alt": 14200}, a, vs=2000)
    assert ("FLIGHT_LEVEL_CHANGE", 0) in a.mandado
    a = Avion("std", ap=1)
    _hacer({"alt": 14200}, a, vs=0)
    assert ("FLIGHT_LEVEL_CHANGE", 0) not in a.mandado


# ---- El A320 de Asobo no es el FlyByWire ----
@pytest.mark.parametrize("estaciones,clase", [(6, control.Estandar), (7, control.Estandar), (10, control.FlyByWire),
                                              (16, control.FlyByWire), (None, control.FlyByWire)])
def test_las_variables_del_flybywire_siguen_vivas_en_otro_airbus(estaciones, clase):
    """Quedan de un vuelo anterior de la misma sesión. El de Asobo trae 6 estaciones de peso y el FlyByWire 10."""
    a = Avion("fbw")
    leer = a.leer
    a.leer = lambda n: estaciones if n == "PAYLOAD_STATION_COUNT" else leer(n)
    assert control.familia("Airbus A320 Neo Asobo", "A20N", a)[0] is clase


def test_el_flybywire_se_reconoce_aunque_la_primera_lectura_llegue_vacia():
    assert control.familia("FWB Latam PT-TMN", "A20N", _tarda(Avion("fbw"), control.FlyByWire.ALT))[0] is control.FlyByWire


def test_otro_pmdg_no_se_controla():
    a = Avion("std")
    r = control.ejecutar({"ap": True}, dict(H, avion="PMDG 777-300ER", tipo="B77W"), a)
    assert "No puedo controlar este avión" in r["texto"] and not a.mandado


def test_el_bloque_del_pmdg():
    b = bytearray(pmdg.TAMANO)
    assert pmdg.decodificar(bytes(b)) is None and pmdg.decodificar(b"") is None      # sin datos
    struct.pack_into("<H", b, 654, 5)
    struct.pack_into("<H", b, 430, 21000)
    struct.pack_into("<h", b, 432, -1500)
    b[453] = 1
    d = pmdg.decodificar(bytes(b))
    assert (d["alt"], d["vs"], d["cmd_a"], d["cmd_b"]) == (21000, -1500, 1, 0)


# ---- La ruta entera, con el simulador falso ----
@pytest.fixture
def sim(monkeypatch):
    s = simfalso.SimFalso(AUTOPILOT_MASTER=0, AUTOPILOT_ALTITUDE_LOCK_VAR=14200.0, AUTOPILOT_HEADING_LOCK_DIR=100.0,
                          AUTOPILOT_AIRSPEED_HOLD_VAR=250.0, AUTOPILOT_VERTICAL_HOLD_VAR=0.0)
    s.obedece = True
    pares = {"AP_ALT_VAR_SET_ENGLISH": "AUTOPILOT_ALTITUDE_LOCK_VAR", "HEADING_BUG_SET": "AUTOPILOT_HEADING_LOCK_DIR"}

    def al_evento(ev, v):
        if s.obedece and ev in pares:
            s.v[pares[ev]] = float(v)
        elif s.obedece and ev in ("AUTOPILOT_ON", "AUTOPILOT_OFF"):
            s.v["AUTOPILOT_MASTER"] = int(ev == "AUTOPILOT_ON")
    s.al_evento = al_evento
    simfalso.conectar_sin_bucle(monkeypatch, s)
    monkeypatch.setattr(control, "ESPERA_S", 0.0)
    monkeypatch.setitem(control._pendiente, "ordenes", None)
    monkeypatch.setitem(navdata.NAV, "airports", [])
    appmod.state.update(lat=6.1, lon=-75.4, alt=14200, agl=9000, ias=286, vs=0, on_ground=False, heading=100, magvar=0,
                        aircraft="Airbus A330-300 Avianca", ac_icao="A333")
    return s


def _di(cliente, texto, **mas):
    return cliente.post("/api/copiloto", json=dict({"texto": texto}, **mas)).get_json()


def test_ruta_obedece_y_no_usa_la_ia(cliente, sim, monkeypatch):
    monkeypatch.setattr(copiloto, "preguntar_ia", lambda *a, **k: pytest.fail("usó la IA"))
    d = _di(cliente, "activa el piloto automatico y establece una altura de 20000ft")
    assert d["ok"] and d["fuente"] == "control" and d["hecho"] and "Listo" in d["texto"] and "nivel 2 0 0" in d["voz"]
    assert sim.v["AUTOPILOT_MASTER"] == 1 and sim.v["AUTOPILOT_ALTITUDE_LOCK_VAR"] == 20000


def test_ruta_pide_confirmar_y_despues_lo_hace(cliente, sim):
    sim.v["AUTOPILOT_MASTER"] = 1
    d = _di(cliente, "quita el piloto automático")
    assert d["confirmar"] and "¿Lo hago?" in d["texto"] and not sim.eventos
    assert "quitado" in _di(cliente, "Sí")["texto"] and sim.v["AUTOPILOT_MASTER"] == 0
    _di(cliente, "prende el piloto")
    _di(cliente, "quita el piloto")
    assert _di(cliente, "No")["texto"] == control.NADA and sim.v["AUTOPILOT_MASTER"] == 1


def test_ruta_pregunta_cual_altura_con_dos_botones(cliente, sim):
    sim.v["AUTOPILOT_MASTER"] = 1
    appmod.state.update(alt=35000, agl=35000)
    d = _di(cliente, "baja 5000 pies")
    assert d["botones"] == ["Baja a 5.000 pies", "Baja 5.000 pies más"] and not d.get("confirmar") and not sim.eventos
    assert _di(cliente, "sí")["botones"] == d["botones"] and not sim.eventos          # «sí» no dice cuál
    assert "FL300" in _di(cliente, d["botones"][1])["texto"] and sim.v["AUTOPILOT_ALTITUDE_LOCK_VAR"] == 30000
    # Contestar no se salta la revisión: 5.000 queda bajo para la zona y se confirma
    navdata.NAV["airports"] = [{"icao": "SKXX", "lat": 6.1, "lon": -75.4, "elev_ft": "4000"}]
    _di(cliente, "baja 5000 pies")
    d = _di(cliente, "a cinco mil")
    assert d["confirmar"] and "queda bajo" in d["texto"] and sim.v["AUTOPILOT_ALTITUDE_LOCK_VAR"] == 30000
    assert _di(cliente, "baja 5000 pies", control=False)["texto"].startswith("Tengo las manos quietas")


def test_ruta_bajar_sin_altura_mira_la_del_panel(cliente, sim):
    sim.v.update(AUTOPILOT_MASTER=1, AUTOPILOT_VERTICAL_HOLD=0)
    appmod.state.update(alt=14200, agl=14200)
    d = _di(cliente, "baja a 1500 pies por minuto")                  # el panel está en 14.200: nada lo frena
    assert "¿Hasta qué altura bajo?" in d["texto"] and not sim.eventos
    sim.v["AUTOPILOT_ALTITUDE_LOCK_VAR"] = 9000.0
    _di(cliente, "baja a 1500 pies por minuto")
    assert ("AP_VS_VAR_SET_ENGLISH", -1500) in sim.eventos


def test_ruta_el_regimen_va_hacia_la_altura_tambien_despues_del_si(cliente, sim):
    sim.v.update(AUTOPILOT_MASTER=1, AUTOPILOT_VERTICAL_HOLD=0)
    appmod.state.update(alt=10000, agl=10000)
    assert _di(cliente, "baja a 12000 a 1500 pies por minuto")["confirmar"]
    _di(cliente, "sí")
    assert ("AP_VS_VAR_SET_ENGLISH", 1500) in sim.eventos and ("AP_VS_VAR_SET_ENGLISH", -1500) not in sim.eventos


def test_ruta_avion_que_bloquea_explica_como_hacerlo_a_mano(cliente, sim):
    sim.obedece = False
    d = _di(cliente, "prende el piloto automático")
    assert not d["hecho"] and "No puedo controlar este avión" in d["texto"] and "Hazlo tú así" in d["texto"]


def test_ruta_sin_conexion_apagado_o_suelo_no_manda_nada(cliente, sim, monkeypatch):
    assert "manos quietas" in _di(cliente, "sube a 20000", control=False)["texto"]
    assert "está el suelo" in _di(cliente, "activa el ap y baja a 5000 pies")["texto"]
    assert not sim.eventos
    monkeypatch.setattr(appmod, "sim_aq", None)
    assert "No tengo conexión" in _di(cliente, "sube a 20000")["texto"]


def test_ruta_espera_su_turno_y_no_pierde_el_si(cliente, sim, monkeypatch):
    """El hilo que sigue la ruta tiene el candado mientras lee el panel: 1 de cada 5 órdenes se perdía en los giros."""
    sim.v["AUTOPILOT_MASTER"] = 1
    _di(cliente, "quita el piloto automático")
    appmod._control_lock.acquire()
    threading.Timer(.3, appmod._control_lock.release).start()
    assert "quitado" in _di(cliente, "sí")["texto"]
    _di(cliente, "prende el piloto automático")
    _di(cliente, "quita el piloto automático")
    monkeypatch.setattr(appmod, "ESPERA_ORDEN_S", .05)
    with appmod._control_lock:                       # si de verdad no se libera, lo dice y el «sí» sigue valiendo
        d = _di(cliente, "sí")
    assert "orden anterior" in d["texto"] and d["confirmar"] and sim.v["AUTOPILOT_MASTER"] == 1
    assert "quitado" in _di(cliente, "sí")["texto"] and sim.v["AUTOPILOT_MASTER"] == 0


def test_ruta_lo_que_pides_hablando_no_lo_pisa_el_que_sigue_la_ruta(cliente, sim, monkeypatch):
    from server import piloto
    monkeypatch.setitem(appmod._piloto, "s", None)
    sim.v.update(AUTOPILOT_MASTER=1, AUTOPILOT_HEADING_LOCK=1)
    appmod.state.update(lat=0.0, lon=0.0, alt=12000, agl=12000, gs=300, sin_posicion=False, connected=True, bank=0)
    h = appmod._datos_piloto()

    def seguir():
        pts = piloto.limpiar([{"id": "A", "lat": 0, "lon": 1, "ft": 16000}, {"id": "P", "lat": 0, "lon": 3}])
        appmod._piloto.update(s=piloto.Seguidor(pts, 16000.0, h, appmod._Mando()), mando=appmod._Mando())
        for i in range(3):
            appmod.state["lon"] += .001
            appmod._paso_piloto(float(i))
        assert appmod.state["piloto"]["estado"] == "sigue" and appmod.state["piloto"]["tuyo"] == []
    seguir()
    d = _di(cliente, "sube a 20000")
    assert "altura queda tuya" in d["texto"] and appmod.state["piloto"]["tuyo"] == ["alt"]
    d = _di(cliente, "rumbo 200")
    assert "Volver a la ruta" in d["texto"] and appmod.state["piloto"]["tuyo"] == ["alt", "rumbo"]
    for i in range(3, 30):
        appmod.state["lon"] += .001
        appmod._paso_piloto(float(i))
    assert sim.v["AUTOPILOT_HEADING_LOCK_DIR"] == 200 and sim.v["AUTOPILOT_ALTITUDE_LOCK_VAR"] == 20000
    n = appmod.state["piloto"]["n"]
    _di(cliente, "quita el piloto automático")
    _di(cliente, "sí")                               # ya lo dijo el copiloto: no hay un segundo aviso
    assert appmod.state["piloto"]["estado"] == "fin" and appmod.state["piloto"]["n"] == n and appmod._piloto["s"] is None


def test_mando_manda_negativos_y_lee_variables_internas(sim):
    sim.v["L:A32NX_AUTOPILOT_ACTIVE"] = 1
    m = appmod._Mando()
    assert m.leer("L:A32NX_AUTOPILOT_ACTIVE") == 1 and m.enviar("AP_VS_VAR_SET_ENGLISH", -1500)
    assert sim.eventos == [("AP_VS_VAR_SET_ENGLISH", -1500)]
