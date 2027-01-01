"""
cielo.py — Cómo está el cielo del juego, para las nubes de la vista de pasajero (static/vista).

MSFS 2020 no dice por SimConnect cuántas nubes hay ni a qué altura. Lo que sí dice es si el avión va dentro de una
nube, si llueve o nieva, la visibilidad y la presión. Con eso se arma lo que se sabe, en este orden:

1. Lo que el avión atravesó de verdad: una nube suelta se cruza en un momento; una capa, no. Se mide en pies y en
   kilómetros recorridos, nunca en segundos: a x4 el tiempo engaña.
2. Que esté lloviendo encima: entonces arriba está cubierto.
3. El METAR del aeropuerto más cercano, solo si la presión del juego es la misma: así se sabe que está puesto el
   clima real. Con un clima escogido a mano no coincide y no se usa. Si el avión pasa por donde el METAR dice que
   hay una capa y no la toca, se le deja de creer.

Lógica pura: no pide nada. Alturas en pies sobre el mar. Lo que no se sabe es None y la vista deja sus nubes de siempre.
"""

import math
import re

from server.geo import _haversine_nm

CUBRE = {"FEW": 0.2, "SCT": 0.45, "BKN": 0.8, "OVC": 1.0}
CAPA_FT, CAPA_NM = 1200.0, 3.5       # desde aquí ya no es una nube suelta
OLVIDA_NM = 80.0                     # más lejos, el cielo ya es otro
QNH_MB, VIENTO_KT = 2.0, 9.0         # cuánto pueden diferir el juego y el METAR
LLUVIA, NIEVE = 4, 8                 # AMBIENT PRECIP STATE viene por bits
SUELO_FT, NIEBLA_M = 500.0, 1500.0   # debajo de esto, «dentro de nube» solo se cree si hay niebla de verdad
METAR_ALTO_FT, METAR_NM = 5000.0, 30.0       # hasta dónde el informe de la pista sabe más que el simulador
MOJA = re.compile(r"\s[-+]?(?:VC)?(?:MI|BC|PR|DR|BL|SH|TS|FZ)?(?:RA|DZ|SN|SG|PL|GR|GS|UP|IC)+\b|\s(?:VCSH|VCTS|[-+]?TS)\b|\d{3}(?:CB|TCU)\b")


def _precip(est):
    try:
        return int(est.get("precip") or 0) & (LLUVIA | NIEVE)
    except (TypeError, ValueError):
        return 0


def creible(est, m=None):
    """Lo que dice el juego, sin lo que se inventa pegado al suelo. Despegando de Rionegro (2026-12-31) contestaba «dentro
    de una nube» y «lloviendo» con el avión parado en la pista; las nubes estaban a 1.000 pies y el informe no traía
    lluvia. La ventana salía blanca y mojada, y tapaba el atardecer.

    Nube: cerca del suelo solo vale con niebla (poca visibilidad, o lo dice el METAR), y nunca muy por debajo de la base
    del METAR. Lluvia: cerca de la pista manda el METAR, si el juego lleva el clima real. Lo demás pasa como viene."""
    alt, agl = est.get("alt_real") or est.get("alt"), est.get("agl")
    bajo = bool(est.get("on_ground")) or (agl is not None and agl < SUELO_FT)
    m = m if m and coincide(est, m) and (agl is None or agl < METAR_ALTO_FT) else None
    if m and m.get("pos") and est.get("lat") is not None and est.get("lon") is not None and _haversine_nm(est["lat"], est["lon"], *m["pos"]) > METAR_NM:
        m = None
    r, vis = dict(est), est.get("visibility_m")
    if est.get("en_nube"):
        niebla = vis is not None and vis < NIEBLA_M or bool(m and m.get("niebla"))
        if not niebla and (bajo or m and m["base"] is not None and alt is not None and alt < m["base"] - 500):
            r["en_nube"] = False
    if _precip(est) and m and not m["moja"]:
        r["precip"] = int(est["precip"]) & ~(LLUVIA | NIEVE)
    return r


def leer_metar(raw, elev_ft, pos=None):
    """{cubre, base} (pies sobre el mar), más la presión y el viento. None si no trae el cielo."""
    raw = (raw or "").split(" RMK")[0]
    q, a = re.search(r"\bQ(\d{4})\b", raw), re.search(r"\bA(\d{4})\b", raw)
    v = re.search(r"\b(?:\d{3}|VRB)(\d{2,3})(?:G\d+)?(KT|MPS)\b", raw)
    r = {"raw": raw, "qnh": float(q.group(1)) if q else int(a.group(1)) * 0.338639 if a else None,
         "viento": int(v.group(1)) * (1.944 if v.group(2) == "MPS" else 1) if v else None, "cubre": None, "base": None, "pos": pos, "elev": elev_ft}
    # Tormenta de verdad: truenos en el aeropuerto o cerca (TS, VCTS) o nubes de tormenta (CB)
    r["tormenta"] = bool(re.search(r"\s[-+]?(?:VC)?TS[A-Z]*\b|\d{3}CB\b", raw))
    r["moja"] = bool(MOJA.search(raw))
    r["niebla"] = bool(re.search(r"\s(?:VC|FZ)?FG\b|\bVV\d{3}\b", raw))
    capas = [(CUBRE[c], elev_ft + int(h) * 100) for c, h in re.findall(r"\b(FEW|SCT|BKN|OVC)(\d{3})", raw)]
    vv = re.search(r"\bVV(\d{3})\b", raw)
    if vv:
        capas.append((1.0, elev_ft + int(vv.group(1)) * 100))
    if capas:
        # Manda la capa que más tapa; entre iguales, la más baja, que es la que se ve
        r["cubre"], r["base"] = max(capas, key=lambda c: (c[0], -c[1]))
    elif re.search(r"\b(CAVOK|SKC|CLR|NSC|NCD)\b", raw):
        r["cubre"] = 0.0
    return r if r["cubre"] is not None else None


def coincide(est, m):
    """¿El juego tiene puesto el clima real? La presión no miente; cerca del suelo también se compara el viento."""
    if not m or m["qnh"] is None or est.get("qnh_mb") is None or abs(m["qnh"] - est["qnh_mb"]) > QNH_MB:
        return False
    agl, v = est.get("agl"), est.get("wind_kt")
    return not (agl is not None and agl < 1500 and v is not None and m["viento"] is not None and abs(v - m["viento"]) > VIENTO_KT)


def _rumbo(la1, lo1, la2, lo2):
    a, b, d = math.radians(la1), math.radians(la2), math.radians(lo2 - lo1)
    return math.degrees(math.atan2(math.sin(d) * math.cos(b), math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d))) % 360


class Cielo:
    def __init__(self):
        self.olvidar()

    def olvidar(self):
        self.capa = None         # lo atravesado: {cubre, base, techo, pos}
        self._en = None          # la nube en la que va: {lo, hi, pos}
        self._libre = None       # alturas recorridas sin tocar nube: [lo, hi]
        self._falso = None       # el METAR al que se le dejó de creer
        self._pos = None

    def _medir(self, est, alt, pos):
        if self._pos and _haversine_nm(*self._pos, *pos) > 30:       # teletransporte u otro vuelo
            self.olvidar()
        self._pos = pos
        if self.capa and _haversine_nm(*self.capa["pos"], *pos) > OLVIDA_NM:
            self.capa = None
        if est.get("en_nube"):
            self._libre = None
            e = self._en = self._en or {"lo": alt, "hi": alt, "pos": pos}
            e["lo"], e["hi"] = min(e["lo"], alt), max(e["hi"], alt)
            alto, lejos = e["hi"] - e["lo"], _haversine_nm(*e["pos"], *pos)
            if alto >= CAPA_FT or lejos >= CAPA_NM:
                lleno = alto >= 2 * CAPA_FT or lejos >= 3 * CAPA_NM
                c = self.capa or {"base": e["lo"], "techo": e["hi"], "cubre": 0}
                self.capa = {"cubre": max(c["cubre"], 1.0 if lleno else 0.8), "base": min(c["base"], e["lo"]), "techo": max(c["techo"], e["hi"]), "pos": pos}
        elif est.get("en_nube") is not None:
            self._en = None
            li = self._libre = self._libre or [alt, alt]
            li[0], li[1] = min(li[0], alt), max(li[1], alt)

    def paso(self, est, metar=None):
        """`est`: copia de state; `metar`: lo que da leer_metar. {cubre 0-1, base, techo, fuente} o None. Con tormenta cerca,
        además `tormenta` y hacia dónde queda (`tormenta_az`): los relámpagos de la vista solo salen con eso. Si el METAR
        vale, va crudo y con la altura de su pista: qué nube es cada una lo deduce la vista (static/vista/generos.js), y las
        reglas viven solo allá."""
        est = creible(est, metar)
        r = self._nubes(est, metar)
        if r and metar and metar["raw"] != self._falso and coincide(est, metar):
            r = dict(r, raw=metar["raw"], elev=round(metar["elev"] or 0))
        if metar and metar.get("tormenta") and coincide(est, metar):
            r = dict(r or {"cubre": None, "base": None, "techo": None, "fuente": "metar"}, tormenta=True)
            if metar.get("pos") and est.get("lat") is not None and est.get("lon") is not None:
                r["tormenta_az"] = round(_rumbo(est["lat"], est["lon"], *metar["pos"]))
        return r

    def _nubes(self, est, metar):
        alt, lat, lon = est.get("alt_real") or est.get("alt"), est.get("lat"), est.get("lon")
        if alt is None or lat is None or lon is None:
            return None
        self._medir(est, alt, (lat, lon))
        if self.capa:
            c, techo = self.capa, self.capa["techo"]
            if self._en or techo - c["base"] < 2 * CAPA_FT:      # todavía adentro, o la cruzó a nivel: no se sabe dónde acaba
                techo = max(techo, c["base"] + 2 * CAPA_FT)
            return {"cubre": c["cubre"], "base": round(c["base"]), "techo": round(techo), "fuente": "juego"}
        if _precip(est) and not est.get("en_nube"):
            m = metar if coincide(est, metar) and metar["base"] and metar["cubre"] >= 0.8 and metar["base"] > alt else None
            base = m["base"] if m else alt + 2500
            return {"cubre": 1.0, "base": round(base), "techo": round(base + 7000), "fuente": "juego"}
        if metar and metar["raw"] != self._falso and coincide(est, metar):
            b, li = metar["base"], self._libre
            if metar["cubre"] >= 0.8 and li and li[0] < b - 200 and li[1] > b + 2500:
                self._falso = metar["raw"]
                return None
            return {"cubre": metar["cubre"], "base": b, "techo": None if b is None else b + (4000 if metar["cubre"] >= 0.8 else 2500), "fuente": "metar"}
        return None
