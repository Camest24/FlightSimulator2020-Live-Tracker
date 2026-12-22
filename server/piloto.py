"""El piloto automático que sigue la ruta del plan (2026-12-22, lo pidió el usuario).

El A320 de Asobo no deja meterle una ruta de verdad, así que se vuela como lo haría una persona:
girando la perilla del rumbo, la de la altura y la de subir o bajar. Sirve con cualquier avión que
`control.py` sepa manejar.

Lo que NO hace: velocidad, flaps, tren ni aterrizar. No ve montañas; por eso para el descenso si el
suelo se acerca lejos de la pista. Si el piloto mueve algo en el panel, manda el piloto.

`Guia` es lógica pura: recibe cómo va el avión y dice qué poner. `Seguidor` le habla al avión.
"""
import math
import re

from . import control
from .geo import _haversine_nm

AGL_ENGANCHE = 1000          # ft: activado en tierra queda armado hasta aquí
AGL_SUELTA = 1000            # ft: llegando a la pista, de aquí para abajo es del piloto
NM_SUELTA = 3.0
BANQUEO = 22.0               # grados con los que giran los aviones de línea en modo rumbo
FT_NM = 300.0                # descenso a 3 por 1
VS_MIN, VS_MAX = 500, 2500
AGL_TERRENO, NM_TERRENO = 1500, 15.0


def _rumbo(a, b):
    la1, la2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    x = math.sin(dl) * math.cos(la2)
    return math.degrees(math.atan2(x, math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl))) % 360


def _giro(de, a):
    return (a - de + 540) % 360 - 180


def _nm(a, b):
    return _haversine_nm(a[0], a[1], b[0], b[1])


def _tramo(a, b, yo):
    """(millas que faltan a lo largo del tramo a-b, millas a la derecha de la línea, rumbo de la línea
    donde voy)."""
    hacia_b = _rumbo(yo, b)
    if _nm(a, b) < .2:
        return _nm(yo, b), 0.0, hacia_b
    d = _nm(a, yo) / 3440.065
    dif = math.radians(_rumbo(a, yo) - _rumbo(a, b))
    lado = math.asin(max(-1, min(1, math.sin(d) * math.sin(dif)))) * 3440.065
    # El rumbo de la línea cambia en tramos largos: se mide en el punto de la línea al lado del avión
    queda = _nm(yo, b)
    curso = (_rumbo(b, a) + 180 if queda < 5 else hacia_b + math.degrees(math.asin(max(-1, min(1, lado / queda))))) % 360
    falta = queda * math.cos(math.radians(_giro(curso, hacia_b)))
    return falta, lado, curso


def clave(p):
    return "%.3f,%.3f" % (p["lat"], p["lon"])


def limpiar(puntos):
    """Los puntos que manda la página, revisados. El último es la pista (o el aeropuerto)."""
    out = []
    if not isinstance(puntos, list):
        return out
    for p in puntos[:200]:
        try:
            lat, lon = float(p["lat"]), float(p["lon"])
            ft = p.get("ft")
            ft = None if ft is None else float(ft)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (ft is not None and not 0 <= ft <= 60000):
            continue
        out.append({"id": str(p.get("id") or "el punto")[:24], "lat": lat, "lon": lon, "ft": ft,
                    "baja": bool(p.get("baja")), "tuyo": bool(p.get("tuyo"))})
    return out


class Guia:
    def __init__(self, puntos, crucero, h):
        self.crucero = crucero
        self.hechos = set()          # los que ya pasó: la página puede tardar en quitarlos
        self.p, self.i, self.desde = [], 0, (h["lat"], h["lon"])
        self.bajando, self.alt_obj = False, None
        self.alturas = True          # False cuando el piloto toca la altura: queda suya
        self.poner_ruta(puntos, crucero, h)

    def poner_ruta(self, puntos, crucero, h):
        """Ruta nueva o cambiada en pleno vuelo: si el punto al que voy sigue, no se nota."""
        yo, iba = (h["lat"], h["lon"]), self.p[self.i] if self.i < len(self.p) else None
        self.p = [q for q in puntos if clave(q) not in self.hechos] or puntos[-1:]
        if crucero:
            self.crucero = crucero
        for i, q in enumerate(self.p):
            if iba and clave(q) == clave(iba):
                self.i = i
                return
        self.i, self.desde, mejor = 0, yo, 8.0
        for i in range(len(self.p) - 1):          # ¿ya voy por la mitad de la ruta?
            a, b = ((q["lat"], q["lon"]) for q in self.p[i:i + 2])
            falta, lado, _ = _tramo(a, b, yo)
            if 0 < falta < _nm(a, b) and abs(lado) < mejor:
                self.i, self.desde, mejor = i + 1, a, abs(lado)

    @property
    def meta(self):
        return self.p[self.i]

    def _pt(self, i):
        return self.p[i]["lat"], self.p[i]["lon"]

    def _faltan(self, yo):
        """Millas por la ruta hasta cada punto que queda."""
        d, prev, out = 0.0, yo, []
        for i in range(self.i, len(self.p)):
            d += _nm(prev, self._pt(i))
            prev = self._pt(i)
            out.append(d)
        return out

    def lateral(self, h):
        """Rumbo magnético para seguir la línea, con el giro anticipado y el viento descontado."""
        yo, gs = (h["lat"], h["lon"]), max(80.0, h.get("gs") or 0)
        while True:
            falta, lado, curso = _tramo(self.desde, self._pt(self.i), yo)
            if self.i >= len(self.p) - 1:
                break
            b, c = self._pt(self.i), self._pt(self.i + 1)
            giro = min(120.0, abs(_giro(curso, _rumbo(b, c))))
            radio = gs * gs / (11.26 * math.tan(math.radians(BANQUEO))) / 6076.0
            antes = radio * math.tan(math.radians(giro / 2)) + gs / 3600.0 * 3 * max(1, h.get("sim_rate") or 1)
            if falta > max(.3, min(antes, .6 * _nm(b, c) + .3)):
                break
            self.hechos.add(clave(self.p[self.i]))
            self.desde, self.i = b, self.i + 1
        # Se apunta a la línea medio minuto más adelante: vuelve suave y sin pasarse
        adelante = max(1.0, gs / 3600.0 * 30)
        rumbo = curso - max(-45.0, min(45.0, math.degrees(math.atan2(lado, adelante))))
        w, wd = h.get("wind_kt") or 0, h.get("wind_dir")
        if w and wd is not None:
            de_lado = w * math.sin(math.radians(wd - rumbo))
            aire = math.hypot(gs + w * math.cos(math.radians(wd - rumbo)), de_lado)
            rumbo += math.degrees(math.asin(max(-.5, min(.5, de_lado / max(80.0, aire)))))
        return int(round(rumbo - (h.get("magvar") or 0))) % 360 or 360

    def vertical(self, h):
        """{"alt", "vs"} (vs None = subir al ritmo del avión), o None si no hay que cambiar nada."""
        if not self.alturas or not self.crucero:
            return None
        alt, gs, faltan = h["alt"], max(80.0, h.get("gs") or 0), self._faltan((h["lat"], h["lon"]))
        quedan = [(d, q) for d, q in zip(faltan, self.p[self.i:]) if q["ft"] is not None]
        bajadas = [(d, q) for d, q in quedan if q["baja"] or (q["tuyo"] and q["ft"] < alt)]
        # Se baja al ritmo del punto que más apure, pero nunca por debajo del siguiente antes de pasarlo
        if bajadas and bajadas[0][1]["ft"] < alt - 150:
            peor, q = max((alt - x["ft"]) / max(1.0, d - 1) for d, x in bajadas), bajadas[0][1]
            if peor >= FT_NM - 10 or (self.bajando and peor > FT_NM / 2):
                self.bajando = self.bajando or q["baja"]
                vs = max(VS_MIN, min(VS_MAX, peor * gs / 60.0))
                return {"alt": int(round(q["ft"] / 100.0) * 100), "vs": -int(round(vs / 100.0) * 100),
                        "alto": peor * gs / 60.0 > VS_MAX * 1.2}
        if self.bajando:
            return None
        # Subiendo solo frenan las alturas que puso el piloto a mano: las demás son lo que se calculó
        topes = [q["ft"] for _, q in quedan if q["tuyo"] and not q["baja"]]
        obj = int(round(min(topes + [self.crucero]) / 100.0) * 100)
        return {"alt": obj, "vs": None} if obj > alt + 200 else None

    def llegando(self, h):
        """¿Ya es del piloto? Cerca de la pista, o pasado el último punto."""
        falta = self._faltan((h["lat"], h["lon"]))[-1]
        return falta < NM_SUELTA or (falta < 9 and (h.get("agl") or 9999) < AGL_SUELTA)

    def terreno(self, h):
        return self.bajando and (h.get("agl") or 9999) < AGL_TERRENO and self._faltan((h["lat"], h["lon"]))[-1] > NM_TERRENO


# ----------------------------------------------------------------------------
# Mandarle al avión y vigilar que haga caso
# ----------------------------------------------------------------------------
LEER_CADA = 3.0              # s: leer el panel frena la telemetría unos cuadros
GRACIA = 6.0                 # s para que el avión muestre lo que se le mandó
QUEDA = " El avión se queda con el rumbo y la altura que llevaba."


class Seguidor:
    """Una vuelta por segundo con `paso`. Devuelve un texto cuando hay algo que contar; al terminar
    queda `fin` en True."""

    def __init__(self, puntos, crucero, h, mando):
        self.g = Guia(puntos, crucero, h)
        self.m, self.f = mando, None
        self.estado, self.fin = "armado", False
        self.con_alturas = bool(crucero) and any(q["ft"] is not None for q in puntos)
        self.g.alturas = self.con_alturas
        self.puesto = {}             # {"rumbo"|"alt": (valor, cuándo)}
        self.viejos = {"rumbo": [], "alt": []}      # lo que se mandó antes, que el panel puede mostrar todavía
        self.visto = set()           # lo que el avión ya demostró que obedece
        self.raro = {}
        self.vs, self.t_vs, self.t_leer, self.t_ap, self.sin_datos = None, 0.0, 0.0, None, 0
        self.pos, self.dicho = None, set()

    def _acabar(self, texto):
        self.fin, self.estado = True, "fin"
        return texto

    def _una_vez(self, k, texto):
        if k in self.dicho:
            return None
        self.dicho.add(k)
        return texto

    def paso(self, h, t):
        if not h.get("connected") or h.get("sin_posicion") or h.get("lat") is None or h.get("alt") is None:
            self.sin_datos += 1
            return self._acabar("Perdí la conexión con el simulador y dejé de seguir la ruta.") if self.sin_datos > 10 else None
        self.sin_datos, antes, self.pos = 0, self.pos, (h["lat"], h["lon"])
        if antes and _nm(antes, self.pos) > 5 * max(1, h.get("sim_rate") or 1):
            return self._acabar("Cambiaste de lugar, así que solté la ruta. Actívame otra vez cuando quieras.")
        if h.get("pausado") or (antes == self.pos and self.estado != "armado"):
            for k, (v, _) in list(self.puesto.items()):       # congelado: el avión no puede contestar
                self.puesto[k] = (v, t)
            return None
        if self.estado == "armado":
            if h.get("on_ground") or (h.get("agl") or 0) < AGL_ENGANCHE:
                return None
            return self._enganchar(h, t)
        if h.get("on_ground"):
            return self._acabar("Ya estás en tierra: piloto automático fuera.")
        if self.g.llegando(h):
            return self._acabar("La pista está al frente. El avión es tuyo: quita el piloto automático y aterriza.")
        aviso = self._vigilar(h, t)
        if self.fin or (self.estado == "enganchando" and self.t_ap is not None):
            return aviso
        return self._mandar(h, t) or aviso

    def _enganchar(self, h, t):
        clase, motivo = control.familia(h.get("aircraft"), h.get("ac_icao"), self.m)
        if motivo:
            return self._acabar(motivo)
        self.f = clase(self.m)
        panel = self.f.leer()
        if panel["ap"] is None or panel["rumbo"] is None:
            return self._acabar("No puedo controlar este avión: no me deja ver su piloto automático.")
        self.estado, self.t_ap, self.t_leer = "enganchando", None, t
        if not panel["ap"]:
            self.f.piloto(True, panel)
            self.t_ap = t
            return None
        return self._mandar(h, t)

    def _vigilar(self, h, t):
        """¿El avión hizo caso? ¿El piloto movió algo?"""
        # Antes de girar la perilla hay que mirarla: si el piloto la acaba de mover, manda el piloto
        ya = self.puesto.get("rumbo")
        gira = self.t_ap is None and ya is not None and abs(_giro(ya[0], self.g.lateral(h))) >= 1
        if t - self.t_leer < (1 if gira or self.t_ap is not None else LEER_CADA):
            return None
        self.t_leer = t
        panel = self.f.leer()
        if self.t_ap is not None:                 # esperando que prenda
            if panel["ap"]:
                self.t_ap = None
            elif t - self.t_ap > GRACIA:
                return self._acabar("No puedo controlar este avión: le pedí el piloto automático y no lo puso.")
            return None
        if self._raro("ap", panel["ap"] is False):
            return self._acabar("Quitaste el piloto automático: el avión es tuyo.")
        if self._raro("ciego", panel["rumbo"] is None, 4):
            return self._acabar("Dejé de ver el panel del avión y solté la ruta." + QUEDA)
        for k in ("rumbo", "alt"):
            if k not in self.puesto or panel[k] is None:
                continue
            quiero, cuando = self.puesto[k]
            self.viejos[k] = [x for x in self.viejos[k] if t - x[1] <= GRACIA]
            if any(control._quedo(k, v, panel[k]) for v in [quiero] + [x[0] for x in self.viejos[k]]):
                self.visto.add(k)
                self.raro[k] = 0
            elif self._raro(k, k in self.visto or t - cuando > GRACIA):
                if k not in self.visto:
                    return self._acabar("No puedo controlar este avión: le mandé %s y no hizo caso."
                                        % ("el rumbo" if k == "rumbo" else "la altura"))
                if k == "rumbo":
                    return self._acabar("Moviste el rumbo, así que el avión es tuyo. Actívame otra vez cuando quieras.")
                self.g.alturas = False
                del self.puesto["alt"]
                return "Cambiaste la altura: queda tuya. Yo sigo con el rumbo."
        return None

    def _anotar(self, k, v, t):
        ya = self.puesto.get(k)
        if ya:
            self.viejos[k].append((ya[0], t))
        # Hasta que obedezca la primera vez no se renueva la espera: un avión sordo pasaría por bueno
        self.puesto[k] = (v, t if ya is None or k in self.visto else ya[1])

    def _raro(self, k, pasa, veces=2):
        self.raro[k] = self.raro.get(k, 0) + 1 if pasa else 0
        return self.raro[k] >= veces

    def _mandar(self, h, t):
        aviso = None
        if self.estado == "enganchando":
            self.estado = "sigue"
            aviso = "Piloto automático puesto. Voy a %s%s." % (self.g.meta["id"], "" if self.con_alturas else
                                                               "; la altura es tuya, porque esta ruta no trae alturas")
        rumbo, ya = self.g.lateral(h), self.puesto.get("rumbo")
        # Si el panel muestra otra cosa se espera a saber por qué, en vez de pelearle la perilla al piloto
        if ya is None or (abs(_giro(ya[0], rumbo)) >= 1 and not self.raro.get("rumbo")):
            self.f.valores({"rumbo": rumbo})
            self._anotar("rumbo", rumbo, t)
            if ya is None:
                self.f.modos({"rumbo": rumbo}, None)
        if self.g.terreno(h):
            alto = int(math.ceil(h["alt"] / 100.0) * 100)
            self.g.alturas = False
            self.f.valores({"alt": alto})
            self.f.modos({"vs": 0}, None)
            self.puesto.pop("alt", None)
            return "¡Terreno! Hay menos de 1.500 pies al suelo y falta para la pista. Paré el descenso: la altura es tuya."
        v = None if self.raro.get("alt") else self.g.vertical(h)
        if v:
            cambia = self.puesto.get("alt", (None,))[0] != v["alt"]
            if cambia:
                self.f.valores({"alt": v["alt"]})
                self._anotar("alt", v["alt"], t)
            if v["vs"] is None:
                if cambia:
                    self.f.modos({"mover": True}, None)
                    self.vs = None
            elif cambia or self.vs is None or (abs(v["vs"] - self.vs) >= 100 and t - self.t_vs >= 10):
                primera, self.vs, self.t_vs = self.vs is None, v["vs"], t
                self.f.modos({"vs": v["vs"]}, None)
                if primera:
                    aviso = aviso or self._una_vez("baja", "Empiezo a bajar a %s." % control.copiloto._alt(v["alt"]))
                if v.get("alto"):
                    aviso = self._una_vez("alto", "Vamos altos para la pista: saca frenos de aire y ayúdame.") or aviso
        return aviso

    def cambiar_ruta(self, puntos, crucero, h):
        tenia, self.con_alturas = self.con_alturas, bool(crucero) and any(q["ft"] is not None for q in puntos)
        self.g.alturas = self.con_alturas and (self.g.alturas or not tenia)
        self.g.poner_ruta(puntos, crucero, h)

    def soltar(self):
        return self._acabar("Dejé de seguir la ruta." + (QUEDA if self.f else ""))

    def resumen(self, h):
        """Lo que muestra la página."""
        m = self.g.meta
        yo = (h["lat"], h["lon"]) if h.get("lat") is not None else None
        return {"estado": self.estado, "a": m["id"], "clave": clave(m), "nm": round(_nm(yo, (m["lat"], m["lon"])), 1) if yo else None,
                "rumbo": self.puesto.get("rumbo", (None,))[0], "alt": self.puesto.get("alt", (None,))[0], "alturas": self.g.alturas,
                "hechos": sorted(self.g.hechos)[-60:]}


def es_orden(texto):
    """True activar, False soltar, None otra cosa: "sigue la ruta", "deja de seguir el plan"."""
    t = " ".join(re.sub(r"[^a-z ]", " ", control.copiloto._norm(texto)).split())
    if re.search(r"\b((deja|para)r? de seguir|no sigas( mas)?|suelta) (la ruta|el plan)\b", t):
        return False
    if re.fullmatch(r"(por favor |oye |dale |ya )*(sigue|sigues|seguir|siga|sigueme|vuela|vuele|puedes seguir)( tu)? (la ruta|el plan)( de vuelo| del plan)?( por favor)?", t):
        return True
    return None
