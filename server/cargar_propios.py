"""Combustible y carga en los aviones que ignoran las variables de siempre (2026-12-22).

- FlyByWire A32NX y Headwind A330-900: su tableta (flyPad) deja escrito en variables L: lo que
  quiere y el avión lo carga solo. Aquí se escribe lo mismo que escribiría la tableta (efb.js).
- PMDG 737: solo acepta combustible y peso por las páginas FS ACTIONS de su CDU. Se teclea ahí
  como lo haría una persona, leyendo la pantalla antes de cada tecla: nunca a ciegas.

Devuelven lo mismo que `cargar_avion`: cómo quedó el combustible y cómo la carga.
"""
import re

LB_KG = 2.20462
BASE = 69632                 # THIRD_PARTY_EVENT_ID_MIN del SDK de PMDG
CLIC, SOLTAR = 0x20000000, 0x00020000


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) < 1e18 else None


def _leer(mando, nombre):
    for _ in range(3):
        x = _num(mando.leer(nombre))
        if x is not None:
            return x
    return None


# ----------------------------------------------------------------------------
# FlyByWire y Headwind
# ----------------------------------------------------------------------------
# Estaciones de peso que tiene cada uno -> asientos por zona y kilos por bodega (cabin.json5)
PLANOS = {10: ((36, 42, 48, 48), (3402, 2426, 2110, 1497)),
          16: ((36, 36, 39, 48, 45, 45, 45, 45, 45, 52), (5800, 17061, 18507, 3468))}
BODEGAS = ("FWD_BAGGAGE_CONTAINER", "AFT_CONTAINER", "AFT_BAGGAGE", "AFT_BULK_LOOSE")
TANQUES = ("LEFT_AUX", "RIGHT_AUX", "LEFT_MAIN", "RIGHT_MAIN", "CENTER")
INTERNO_1 = 1480             # el A330 llena primero las alas por dentro hasta aquí, y después las puntas
P = "L:A32NX_"


def plano_fbw(mando, tipo):
    """El plano de su cabina, o None si no es uno de estos. Las variables L: siguen vivas al cambiar
    de avión, así que además tiene que coincidir la cantidad de estaciones de peso."""
    if not re.match(r"A(20|3[23]0|33|339)", str(tipo or "").upper()):
        return None
    if (_num(mando.leer(P + "FCU_AFS_DISPLAY_ALT_VALUE")) or 0) < 100:
        return None
    return PLANOS.get(int(_leer(mando, "PAYLOAD_STATION_COUNT") or 0))


def repartir_fbw(gal, cap, a330):
    """El mismo reparto que hace la tableta."""
    o = dict.fromkeys(TANQUES, 0.0)

    def par(t, tope):
        nonlocal gal
        x = min(tope - o["LEFT_" + t], gal / 2)
        o["LEFT_" + t] += x
        o["RIGHT_" + t] += x
        gal -= 2 * x
    if a330:
        par("MAIN", min(INTERNO_1, cap["LEFT_MAIN"]))
    par("AUX", cap["LEFT_AUX"])
    par("MAIN", cap["LEFT_MAIN"])
    o["CENTER"] = min(gal, cap["CENTER"])
    return o


def _esperar(listo, dormir, segundos):
    for _ in range(int(segundos)):
        dormir(1)
        if listo():
            return True
    return False


def _combustible_fbw(mando, kg, a330, dormir):
    dens = _leer(mando, "FUEL_WEIGHT_PER_GALLON")
    gal = kg * LB_KG / (dens if dens and 5 <= dens <= 8 else 6.7)
    cap = {t: _leer(mando, "FUEL_TANK_%s_CAPACITY" % t) for t in TANQUES}
    if not all(cap.values()):
        return "no"
    if gal > sum(cap.values()):
        return "no_cabe"
    ritmo = _leer(mando, P + "EFB_REFUEL_RATE_SETTING")
    for t, x in repartir_fbw(gal, cap, a330).items():
        mando.escribir(P + "FUEL_%s_DESIRED" % t, x)
    mando.escribir(P + "FUEL_TOTAL_DESIRED", gal)
    mando.escribir(P + "FUEL_DESIRED", kg)                      # lo que se ve en la tableta
    mando.escribir(P + "FUEL_DESIRED_PERCENT", gal / sum(cap.values()) * 100)
    # Al ritmo real tarda hasta 20 minutos: se pide al instante y se deja como lo tenía
    mando.escribir(P + "EFB_REFUEL_RATE_SETTING", 2)
    mando.escribir(P + "REFUEL_STARTED_BY_USR", 1)
    bien = _esperar(lambda: abs((_leer(mando, "FUEL_TOTAL_QUANTITY") or -1e9) - gal) <= max(5, gal * .02), dormir, 12)
    mando.escribir(P + "REFUEL_STARTED_BY_USR", 0)
    if ritmo is not None:
        mando.escribir(P + "EFB_REFUEL_RATE_SETTING", ritmo)
    return "bien" if bien else "no"


def _asientos(n, zonas):
    """Pasajeros por zona, parejos. La mitad de un avión no se sienta toda adelante."""
    total, out = sum(zonas), []
    for i, z in enumerate(zonas):
        van = min(z, int(round(n * z / float(total)))) if i < len(zonas) - 1 else n - sum(out)
        out.append(van)
    # Lo que el redondeo dejó de más o de menos en la última
    for i in range(len(out) - 1):
        mover = max(0, out[-1] - zonas[-1])
        x = min(mover, zonas[i] - out[i])
        out[i] += x
        out[-1] -= x
        if out[-1] < 0:
            y = min(-out[-1], out[i])
            out[i] -= y
            out[-1] += y
    return out


def _mapa(n, asientos):
    """n sillas ocupadas, regadas por la zona, como la máscara de bits que usa el avión."""
    return sum(1 << int(i * asientos / float(n)) for i in range(n)) if n else 0


def _carga_fbw(mando, kg, pax, plano, dormir):
    zonas, bodegas = plano
    peso = _leer(mando, P + "WB_PER_PAX_WEIGHT") or 84.0        # sin maleta
    n = min(sum(zonas), int(kg // peso), pax if pax is not None else int(kg // (peso + 20)))
    if kg - n * peso > sum(bodegas):                            # no cabe en las bodegas: más gente
        n = min(sum(zonas), int(-(-(kg - sum(bodegas)) // peso)))
    en_bodega = kg - n * peso
    if en_bodega > sum(bodegas) or en_bodega < 0:
        return "no"
    nombres = ["PAX_" + chr(65 + i) for i in range(len(zonas))] + ["CARGO_" + b for b in BODEGAS]
    quiero = [_mapa(x, z) for x, z in zip(_asientos(n, zonas), zonas)]
    quiero += [round(en_bodega * b / float(sum(bodegas))) for b in bodegas]
    habia = [_leer(mando, P + x) for x in nombres]
    if None in habia:
        return "no"
    ritmo = _leer(mando, P + "BOARDING_RATE")
    for x, v in zip(nombres, quiero):
        mando.escribir(P + x + "_DESIRED", v)
    mando.escribir(P + "BOARDING_RATE", 0)                      # al instante
    mando.escribir(P + "BOARDING_STARTED_BY_USR", 1)

    def listo():
        hay = [_leer(mando, P + x) for x in nombres]
        if None in hay:
            return False
        gente = sum(bin(int(x)).count("1") for x in hay[:len(zonas)])
        return gente == n and abs(sum(hay[len(zonas):]) - en_bodega) <= max(60, kg * .02)
    bien = _esperar(listo, dormir, 15)
    mando.escribir(P + "BOARDING_STARTED_BY_USR", 0)
    if ritmo is not None:
        mando.escribir(P + "BOARDING_RATE", ritmo)
    if not bien:
        for x, v in zip(nombres, habia):
            mando.escribir(P + x + "_DESIRED", v)
    return "bien" if bien else "no"


def fbw(mando, p, plano, dormir):
    comb = _combustible_fbw(mando, p["comb_kg"], len(plano[0]) > 4, dormir)
    return comb, _carga_fbw(mando, p["carga_kg"], p.get("pax"), plano, dormir)


# ----------------------------------------------------------------------------
# PMDG 737
# ----------------------------------------------------------------------------
TECLA = {"MENU": 551, "CLR": 602, ".": 570, "0": 571}
TECLA.update({str(n): 560 + n for n in range(1, 10)})
TECLA.update({"L%d" % n: 533 + n for n in range(1, 7)})
TECLA.update({"R%d" % n: 539 + n for n in range(1, 7)})


class NoSale(Exception):
    """La pantalla no mostró lo que se esperaba: se deja de teclear."""


class Cdu:
    """El computador del capitán. La fila 0 es el título, la 13 lo que se está escribiendo y entre
    medio van de a dos: rótulo y dato de cada tecla de los lados."""

    def __init__(self, mando, dormir):
        self.m, self.dormir = mando, dormir

    def ver(self):
        p = self.m.cdu()
        if not p:
            raise NoSale("sin_cdu")
        return p

    def tocar(self, tecla):
        for dato in (CLIC, SOLTAR):
            self.m.enviar("#%d" % (BASE + TECLA[tecla]), dato)
        self.dormir(.15)

    def hasta(self, listo, veces=20):
        for _ in range(veces):
            p = self.ver()
            r = listo(p)
            if r:
                return r
            self.dormir(.2)
        raise NoSale("no")

    @staticmethod
    def linea(p, *palabras):
        """(tecla, fila, columna) del renglón que dice alguna de esas palabras."""
        for palabra in palabras:
            for f in range(1, 13):
                c = p[f].find(palabra)
                if c >= 0:
                    return ("L" if c < 12 else "R") + str((f + 1) // 2), f, c
        return None

    def entrar(self, palabra):
        self.tocar(self.hasta(lambda p: self.linea(p, palabra))[0])

    def limpiar(self):
        for _ in range(26):
            if not self.ver()[13].strip():
                return
            self.tocar("CLR")
        raise NoSale("no")

    def escribir(self, texto, tecla):
        self.limpiar()
        for c in texto:
            self.tocar(c)
        try:
            self.hasta(lambda p: p[13].strip() == texto, 8)
            self.tocar(tecla)
            # Si no le gustó, el CDU deja el número o un INVALID ENTRY abajo
            self.hasta(lambda p: not p[13].strip(), 8)
        except NoSale:
            self.limpiar()
            raise

    @classmethod
    def dato(cls, p, *palabras):
        """(tecla, número, ¿con decimales?) de un renglón: al lado del rótulo o justo debajo."""
        donde = cls.linea(p, *palabras)
        if not donde:
            return None
        tecla, f, c = donde
        lado = slice(0, 12) if c < 12 else slice(12, 24)
        for txt in (p[f][c:] if c >= 12 else p[f][c:12], p[f + 1][lado]):
            m = re.search(r"\d+(\.\d+)?", txt)
            if m:
                return tecla, float(m.group()), bool(m.group(1))
        return tecla, None, False


def _como_se_escribe(kg, en_kg, decimales):
    """El CDU puede ir en libras o kilos, y en unidades o en miles con un decimal: como lo muestre."""
    x = kg if en_kg else kg * LB_KG
    return "%.1f" % (x / 1000.0) if decimales else "%d" % round(x)


def _combustible_pmdg(cdu, mando, kg, en_kg):
    cdu.tocar("MENU")
    cdu.entrar("FS ACTIONS")
    cdu.entrar("FUEL")
    tecla, _, dec = cdu.hasta(lambda p: cdu.dato(p, "TOTAL"))
    cdu.escribir(_como_se_escribe(kg, en_kg, dec), tecla)
    lb = kg * LB_KG

    def quedo(_p):
        d = mando.pmdg()
        return d and abs(d["comb_c"] + d["comb_i"] + d["comb_d"] - lb) <= max(250, lb * .02)
    cdu.hasta(quedo, 60)
    return "bien"


def _peso_pmdg(cdu, zfw_kg, en_kg):
    cdu.tocar("MENU")
    cdu.entrar("FS ACTIONS")
    cdu.entrar("PAYLOAD")
    tecla, _, dec = cdu.hasta(lambda p: (lambda d: d if d and d[1] else None)(cdu.dato(p, "ZFW")))
    texto = _como_se_escribe(zfw_kg, en_kg, dec)
    cdu.escribir(texto, tecla)

    def quedo(p):
        d = cdu.dato(p, "ZFW")
        return d and d[1] and abs(d[1] - float(texto)) <= float(texto) * .01
    cdu.hasta(quedo, 30)
    return "bien"


def pmdg_listo(mando):
    """¿Se ve el CDU? Sin corriente en el avión está apagado."""
    return bool(mando.cdu())


def pmdg(mando, p, dormir):
    d = mando.pmdg()
    if not d or not pmdg_listo(mando):
        return "sin_cdu", "sin_cdu"
    cdu, r = Cdu(mando, dormir), []
    for paso in (lambda: _combustible_pmdg(cdu, mando, p["comb_kg"], d["en_kg"]),
                 lambda: _peso_pmdg(cdu, p["zfw_kg"], d["en_kg"])):
        try:
            r.append(paso())
        except NoSale as e:
            r.append(str(e))
    cdu.tocar("MENU")
    return tuple(r)
