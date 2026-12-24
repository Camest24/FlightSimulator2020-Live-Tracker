"""Cargar el FlyByWire, el A330 de Headwind y el PMDG 737, que ignoran las variables de siempre."""
import re
import struct

import pytest

from server import cargar_avion as ca, cargar_propios as cp, pmdg

P = cp.P
PED = {"comb_kg": 8000, "carga_kg": 15000, "pax": 150, "zfw_kg": 59500}
NADA = lambda s: None  # noqa: E731


class Airbus:
    """Carga cuando la tableta dice que empiece, como systems.wasm."""
    def __init__(self, estaciones=10, cap=(228, 1816, 2179), obedece=True):
        self.obedece, plano = obedece, cp.PLANOS[estaciones]
        self.n, self.zonas = ["PAX_" + chr(65 + i) for i in range(len(plano[0]))], plano[0]
        self.b = ["CARGO_" + b for b in cp.BODEGAS]
        self.v = {"PAYLOAD_STATION_COUNT": estaciones, "FUEL_WEIGHT_PER_GALLON": 6.7, P + "FCU_AFS_DISPLAY_ALT_VALUE": 5000,
                  P + "BOARDING_RATE": 2, P + "EFB_REFUEL_RATE_SETTING": 0, P + "WB_PER_PAX_WEIGHT": 84}
        for t, c in zip(cp.TANQUES, (cap[0], cap[0], cap[1], cap[1], cap[2])):
            self.v["FUEL_TANK_%s_CAPACITY" % t] = c
            self.v["FUEL_TANK_%s_QUANTITY" % t] = 0
        self.v.update({P + x: 0 for x in self.n + self.b})

    def leer(self, n):
        if n == "FUEL_TOTAL_QUANTITY":
            return sum(self.v["FUEL_TANK_%s_QUANTITY" % t] for t in cp.TANQUES)
        return self.v.get(n)

    def escribir(self, n, x):
        self.v[n] = x
        if not self.obedece or x != 1:
            return
        if n == P + "REFUEL_STARTED_BY_USR" and self.v[P + "EFB_REFUEL_RATE_SETTING"] == 2:
            for t in cp.TANQUES:
                self.v["FUEL_TANK_%s_QUANTITY" % t] = self.v[P + "FUEL_%s_DESIRED" % t]
        if n == P + "BOARDING_STARTED_BY_USR" and self.v[P + "BOARDING_RATE"] == 0:
            for x in self.n + self.b:
                self.v[P + x] = self.v[P + x + "_DESIRED"]


@pytest.mark.parametrize("estaciones,cap,tipo,carga,pax", [(10, (228, 1816, 2179), "A20N", 15000, 150),
                                                           (10, (228, 1816, 2179), "A20N", 17000, 174),
                                                           (16, (960, 11095, 10979), "A339", 38000, 400)])
def test_el_flybywire_se_carga_como_su_tableta(estaciones, cap, tipo, carga, pax):
    a = Airbus(estaciones, cap)
    r = ca.cargar(a, dict(PED, carga_kg=carga, pax=pax), NADA, {"aircraft": "Mi librea", "ac_icao": tipo})
    assert (r["comb"], r["carga"]) == ("bien", "bien")
    assert a.leer("FUEL_TOTAL_QUANTITY") * 6.7 / cp.LB_KG == pytest.approx(8000)
    gente = [bin(int(a.v[P + x])).count("1") for x in a.n]
    assert sum(gente) == pax and all(g <= z and a.v[P + x] < 2 ** z for g, z, x in zip(gente, a.zonas, a.n))
    assert pax * 84 + sum(a.v[P + b] for b in a.b) == pytest.approx(carga, abs=5)
    # El ritmo que tenía puesto en la tableta vuelve a quedar
    assert a.v[P + "BOARDING_RATE"] == 2 and a.v[P + "EFB_REFUEL_RATE_SETTING"] == 0


def test_si_el_flybywire_no_hace_caso_se_dice_y_se_apaga_el_embarque():
    a = Airbus(obedece=False)
    r = ca.cargar(a, PED, NADA, {"aircraft": "x", "ac_icao": "A20N"})
    assert (r["comb"], r["carga"]) == ("no", "no")
    assert a.v[P + "BOARDING_STARTED_BY_USR"] == a.v[P + "REFUEL_STARTED_BY_USR"] == 0 and a.v[P + "PAX_A_DESIRED"] == 0


def test_repartos():
    for n in range(0, 175):
        z = cp._asientos(n, cp.PLANOS[10][0])
        assert sum(z) == n and all(0 <= x <= t for x, t in zip(z, cp.PLANOS[10][0])), (n, z)
    for n in range(0, 437, 7):
        z = cp._asientos(n, cp.PLANOS[16][0])
        assert sum(z) == n and all(0 <= x <= t for x, t in zip(z, cp.PLANOS[16][0])), (n, z)
    for z in (36, 48, 52):
        assert all(bin(cp._mapa(n, z)).count("1") == n for n in range(z + 1))
    cap = dict(zip(cp.TANQUES, (960, 960, 11095, 11095, 10979)))
    assert cp.repartir_fbw(2000, cap, True)["LEFT_AUX"] == 0
    assert cp.repartir_fbw(30000, cap, True) == {"LEFT_AUX": 960, "RIGHT_AUX": 960, "LEFT_MAIN": 11095, "RIGHT_MAIN": 11095, "CENTER": 5890}


def test_una_lectura_que_no_llego_a_tiempo_no_lo_toma_por_otro_avion():
    # El juego contesta vacío cuando va lento: leído como «no es un FlyByWire» se cargaba por el camino de los
    # demás, que este avión ignora, y salía «este avión no se deja cargar».
    a, vistas, leer = Airbus(), set(), Airbus.leer
    a.leer = lambda n: leer(a, n) if n in vistas or vistas.add(n) else None
    r = ca.cargar(a, PED, NADA, {"aircraft": "Mi librea", "ac_icao": "A20N"})
    assert (r["comb"], r["carga"]) == ("bien", "bien")


def test_el_asobo_despues_de_un_flybywire_no_se_confunde():
    a = Airbus()
    a.v["PAYLOAD_STATION_COUNT"] = 6             # la variable del FlyByWire quedó viva
    assert cp.plano_fbw(a, "A20N") is None
    assert cp.plano_fbw(Airbus(), "B738") is None and cp.plano_fbw(Airbus(), "A20N")


class Boeing:
    """El CDU del PMDG: menú, FS ACTIONS y las dos páginas."""
    def __init__(self, en_kg=0, miles=False, corriente=True):
        self.pag, self.abajo, self.miles = "MENU", "", miles
        self.en_kg, self.corriente = en_kg, corriente
        self.comb, self.zfw, self.teclas, self.trabado = 5000.0, 100000.0, [], False
        self.nombre = {v: k for k, v in cp.TECLA.items()}

    def leer(self, n):
        return None

    def pmdg(self):
        return {"comb_c": 0, "comb_i": self.comb / 2, "comb_d": self.comb / 2, "en_kg": self.en_kg} if self.corriente else None

    def _n(self, lb):
        x = lb / cp.LB_KG if self.en_kg else lb
        return "%.1f" % (x / 1000) if self.miles else "%d" % round(x)

    def cdu(self):
        if not self.corriente:
            return None
        f = {i: "" for i in range(14)}
        f[0] = "        " + self.pag
        if self.pag == "MENU":
            f[2], f[10] = "<FMC", "             FS ACTIONS>"
        elif self.pag == "FS ACTIONS":
            f[2], f[4] = "<FUEL", "<PAYLOAD"
        elif self.pag == "FUEL":
            f[1], f[2] = " TOTAL LBS LEVEL    ZFW", self._n(self.comb).ljust(18) + self._n(self.zfw)
        else:
            f[1], f[2], f[5], f[6] = " FIRST         GW", "12            140.0", " FWD CARGO     ZFW", "3000".ljust(17) + self._n(self.zfw)
        f[13] = self.abajo
        return [f[i].ljust(24)[:24] for i in range(14)]

    def enviar(self, ev, dato):
        if dato != cp.CLIC:
            return
        k = self.nombre[int(ev[1:]) - cp.BASE]
        self.teclas.append(k)
        if k == "CLR":
            self.abajo = self.abajo[:-1]
        elif re.fullmatch(r"[\d.]", k):
            self.abajo += k
        elif k == "MENU":
            self.pag = "MENU"
        elif self.pag == "MENU" and k == "R5":
            self.pag = "FS ACTIONS"
        elif self.pag == "FS ACTIONS" and k in ("L1", "L2"):
            self.pag = {"L1": "FUEL", "L2": "PAYLOAD"}[k]
        elif (self.pag, k) in (("FUEL", "L1"), ("PAYLOAD", "R3")):
            if self.trabado:
                self.abajo = "INVALID ENTRY"
                return
            x = float(self.abajo) * (1000 if self.miles else 1) * (cp.LB_KG if self.en_kg else 1)
            setattr(self, "comb" if k == "L1" else "zfw", x)
            self.abajo = ""


S737 = {"aircraft": "PMDG 737-800 Copa", "ac_icao": "B738"}


@pytest.mark.parametrize("en_kg,miles", [(0, False), (1, False), (0, True), (1, True)])
def test_el_pmdg_se_carga_tecleando_en_su_cdu(en_kg, miles):
    b = Boeing(en_kg, miles)
    b.abajo = "VOR"                                # algo que ya estaba escrito
    r = ca.cargar(b, PED, NADA, S737)
    assert (r["comb"], r["carga"]) == ("bien", "bien")
    assert b.comb == pytest.approx(8000 * cp.LB_KG, rel=.01) and b.zfw == pytest.approx(59500 * cp.LB_KG, rel=.01)
    assert b.pag == "MENU" and b.abajo == ""


def test_el_pmdg_sin_corriente_espera_y_si_no_acepta_el_dato_lo_dice():
    b = Boeing(corriente=False)
    assert not ca.listo(b, S737) and ca.listo(b, {"aircraft": "Asobo"})
    r = ca.cargar(b, PED, NADA, S737)
    assert (r["comb"], r["carga"]) == ("sin_cdu", "sin_cdu") and not b.teclas
    b = Boeing()
    b.trabado = True
    r = ca.cargar(b, PED, NADA, S737)
    assert (r["comb"], r["carga"]) == ("no", "no") and b.abajo == "" and b.comb == 5000


def test_la_pantalla_del_cdu_viene_por_columnas():
    d = bytearray(pmdg.TAMANO_CDU)
    for i, c in enumerate("<FUEL"):
        d[(i * pmdg.FILAS + 2) * 3] = ord(c)
    assert pmdg.decodificar_cdu(bytes(d)) is None         # apagada
    d[-1] = 1
    p = pmdg.decodificar_cdu(bytes(d))
    assert p[2] == "<FUEL".ljust(24) and len(p) == 14 and pmdg.decodificar_cdu(None) is None
    b = bytearray(pmdg.TAMANO)
    struct.pack_into("<f", b, 120, 8000.5)
    struct.pack_into("<H", b, 654, 2)
    b[656] = 1
    m = pmdg.decodificar(bytes(b))
    assert m["comb_i"] == 8000.5 and m["en_kg"] == 1
