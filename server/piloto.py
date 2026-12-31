"""El piloto automático que sigue la ruta del plan (2026-12-22, lo pidió el usuario).

El A320 de Asobo no deja meterle una ruta de verdad, así que se vuela como lo haría una persona:
girando la perilla del rumbo, la de la altura y la de subir o bajar. Sirve con cualquier avión que
`control.py` sepa manejar.

Lo que NO hace: velocidad, flaps, tren ni aterrizar. Por la ruta no ve montañas; por eso para el descenso si el
suelo se acerca lejos de la pista. Si va muy alto da vueltas (`vueltas.py`), solo donde sí se miró el relieve.

Si el piloto mueve algo en el panel, eso queda suyo y no se le pisa: la altura, el ritmo de bajada o el
rumbo (con el rumbo suyo tampoco se toca la altura: fuera de la ruta no se sabe qué hay debajo). El piloto
automático sigue puesto, y «Volver a la ruta» le devuelve todo. Solo se suelta si se apaga el AP.

`Guia` es lógica pura: recibe cómo va el avión y dice qué poner. `Seguidor` le habla al avión.
"""
import math
import re

from . import control, vueltas
from .geo import _haversine_nm

AGL_ENGANCHE = 1000          # ft: activado en tierra queda armado hasta aquí
AGL_SUELTA = 1000            # ft: llegando a la pista, de aquí para abajo es del piloto
NM_SUELTA = 3.0
BANQUEO = 22.0               # grados con los que giran los aviones de línea en modo rumbo
# Lejos del aeropuerto se gira más tendido, para los pasajeros: el avión se inclina según cuánto le falte
# para el rumbo de la perilla, así que se la lleva poco adelante en vez de ponerla de una en el rumbo final
BANQUEO_SUAVE = 14.0
NM_SUAVE, AGL_SUAVE = 30.0, 7000     # más cerca o más bajo manda la precisión
ADELANTO = (4.0, 25.0)       # grados que la perilla va por delante de la nariz
PASO_PERILLA = 4             # cada cuántos grados se mueve: mirarla y girarla frena la telemetría
VS_MIN, VS_MAX = 500, 2500
AGL_TERRENO, NM_TERRENO = 1500, 15.0
FT_NM_INICIO = 280.0         # empieza un poco antes del 3 por 1: hay que ir frenando
# Lo más rápido que se baja según la altura sobre la pista, aunque llegue alto
VS_POR_ALTURA = ((3000, 1200), (5000, 1400), (10000, 1800), (15000, 2200))
# Subiendo, «cambio de nivel» pone todo el motor: un 737 liviano pasó de 6.000 pies por minuto (MPTO-SKRG, 2026-12-31).
# Con esto o menos según la altura sobre el suelo (abajo) o la que marca (arriba); el último tramo, suave
SUBE_POR_ALTURA = ((10000, 2500), (20000, 2000))
SUBE_DESPEGUE, SUBE_ALTO, SUBE_FINAL, FT_FINAL = 2000, 1500, 1000, 1200
SUBE_SOBRA = 300             # se toca solo si sube más que el tope por esto: el que sube poco sigue en cambio de nivel
CAE_KT = 10                  # nudos que puede perder con el ritmo fijo antes de volver a cambio de nivel, que cuida la velocidad
FT_POR_MB, FT_ALTIMETRO = 27.3, 70     # el altímetro mal puesto: desde cuántos pies se tiene en cuenta
# Vueltas para perder altura: se dan si ni bajando lo más rápido permitido se llega a menos de esto por encima de la senda
SOBRA_VUELTA, SOBRA_ENTRAR = 500, -500     # pasarse del punto no tiene vuelta atrás: ante la duda se entra
FT_NM_NORMAL = 320.0         # se sale de la vuelta cuando ya alcanza con esta bajada
VS_VUELTA, VUELTAS_MAX = 1800, 6
AFT_ENTREGA = 950            # ft sobre la pista a 3 NM, en una senda de 3 grados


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


def pendiente(alt, pasos):
    """(pies por milla, los que harían falta): la bajada más pareja que pasa por todos los `pasos`, que son
    (millas, altura mínima, altura máxima). Como tensar una cuerda: se mantiene la misma pendiente hasta el
    primer punto que obligue a doblar."""
    lento, rapido, pide = 0.0, math.inf, max((alt - hi) / max(.5, d) for d, _, hi in pasos)
    for d, lo, hi in pasos:
        d = max(.5, d)
        minimo, maximo = (alt - hi) / d, max(0.0, (alt - lo) / d)
        if minimo > rapido:
            return rapido, pide
        if maximo < lento:
            return lento, pide
        lento, rapido = max(lento, minimo), min(rapido, maximo)
    return (lento if lento > 0 else min(rapido, FT_NM_INICIO)), pide


def vs_tope(sobre_pista, gs):
    # Los 3 grados siempre caben: yendo rápido cerca de la pista son más de 1.000 pies por minuto
    return max(next((vs for ft, vs in VS_POR_ALTURA if sobre_pista < ft), VS_MAX), min(VS_MAX, 320 * gs / 60.0))


def vs_apurado(sobre_pista, gs, pide):
    """El tope, con una cuarta parte más si no alcanza: mejor recuperar arriba que llegar alto a la final."""
    tope = vs_tope(sobre_pista, gs)
    return min(VS_MAX, tope * 1.25) if pide * gs / 60.0 > tope and sobre_pista > 1500 else tope


def empinado(pasos, elev):
    """(qué paso, nudos): el primero desde donde la carta baja tan empinado que rápido no se alcanza, y a cuánto llegar ahí."""
    for i, (d, lo, _) in enumerate(pasos):
        if lo <= elev:
            continue
        for d2, _, hi in pasos[i + 1:]:
            if hi == math.inf or d2 - d < 1.5 or (lo - hi) / (d2 - d) <= 340:
                continue
            ritmo = sum(vs_tope(lo - (lo - hi) * k / 4.0 - elev, 0) for k in (1, 2, 3)) / 3.0
            kt = .9 * ritmo * 60 / ((lo - hi) / (d2 - d))
            if kt < (200 if lo - elev < 5000 else 240):
                return i, int(max(150, round(kt / 10.0) * 10))
    return None


def bajable(alt, elev, nm, gs):
    """A qué altura se queda bajando `nm` millas lo más rápido que se permite, frenando como se frena al llegar."""
    while nm > 0:
        sobre = alt - elev
        v = max(120.0, min(gs, 210 if sobre < 5000 else 250 if sobre < 10000 else gs))
        alt -= vs_tope(sobre, v) * 60 / v * min(1.0, nm)
        nm -= 1
    return alt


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
            techo, piso = float(p.get("max") or 0) or None, float(p.get("min") or 0) or None
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (ft is not None and not 0 <= ft <= 60000):
            continue
        out.append({"id": str(p.get("id") or "el punto")[:24], "lat": lat, "lon": lon, "ft": ft,
                    "baja": bool(p.get("baja")), "tuyo": bool(p.get("tuyo")),
                    "max": techo if techo and ft is not None and techo >= ft else None,
                    "min": piso if piso and ft is not None and piso <= ft else None})
    return out


class Guia:
    def __init__(self, puntos, crucero, h, hechos=()):
        self.crucero = crucero
        self.hechos = set(hechos)          # los que ya pasó: la página puede tardar en quitarlos
        self.p, self.i, self.desde = [], 0, (h["lat"], h["lon"])
        self.bajando, self.vs_ult = False, 0
        self.banqueo = self.prox = BANQUEO_SUAVE     # el del giro que se está haciendo, y el del que viene
        self.zonas, self.vuelta, self.aviso = {}, None, None     # dónde se puede dar vueltas, la que se va a dar o se está dando, y qué contar
        self.con_vueltas, self.n_sobra = True, 0
        self.sube, self.n_sube, self.n_cae = None, 0, 0     # el ritmo que se le puso a la subida (None = cambio de nivel)
        self.vel, self.vel_max, self.subio = None, 0.0, False     # la velocidad del panel, y la mejor que ha llevado con ese ritmo
        self.margen = None           # millas para frenar: las manda la página, y con ellas el menú dice cuándo bajar
        self.final = 300.0           # pies por milla de la final: 3 grados, o lo que pida la carta (la manda la página)
        self.alturas = True          # False cuando el piloto toca la altura: queda suya
        self.escalones, self.subidos = [], set()     # [(millas que faltan, altura)]: en un vuelo largo se sube otra vez al ir más liviano
        self.poner_ruta(puntos, crucero, h)

    def poner_ruta(self, puntos, crucero, h):
        """Ruta nueva o cambiada en pleno vuelo: si el punto al que voy sigue, no se nota."""
        yo, iba = (h["lat"], h["lon"]), self.p[self.i] if self.i < len(self.p) else None
        siguen = [clave(q) for q in self.p[self.i + 1:]]
        self.p = [q for q in puntos if clave(q) not in self.hechos] or puntos[-1:]
        if crucero:
            self.crucero = crucero
        if self.vuelta and not any((q["lat"], q["lon"]) == (self.vuelta["lat"], self.vuelta["lon"]) for q in self.p):
            self.vuelta = None
        for i, q in enumerate(self.p):
            if iba and clave(q) == clave(iba):
                self.i = i
                return
        # El mapa quita un punto al acercarse, a veces antes de que empiece el giro: se sigue con el que venía. Buscar
        # la línea más cercana saltaba al final de una llegada que da la vuelta (Pereira, 2026-12-24)
        if iba and clave(self.p[0]) in siguen:
            cerca = _nm(yo, (iba["lat"], iba["lon"])) < 6
            self.i, self.desde = 0, (iba["lat"], iba["lon"]) if cerca and clave(self.p[0]) == siguen[0] else yo
            self.hechos.add(clave(iba))
            return
        # A mitad de un tramo solo si está más cerca que el primer punto y si se vuela hacia allá
        self.i, self.desde, mejor = 0, yo, min(8.0, _nm(yo, self._pt(0)))
        nariz = h.get("heading")
        for i in range(len(self.p) - 1):          # ¿ya voy por la mitad de la ruta?
            a, b = ((q["lat"], q["lon"]) for q in self.p[i:i + 2])
            falta, lado, curso = _tramo(a, b, yo)
            if nariz is not None and abs(_giro(nariz, curso)) > 75:
                continue
            if 0 < falta < _nm(a, b) and abs(lado) < mejor:
                self.i, self.desde, mejor = i + 1, a, abs(lado)
        # Los de atrás ya no cuentan: si no, al volver a la ruta desde lejos se devolvía al primero
        self.hechos.update(clave(q) for q in self.p[:self.i])

    def aire(self, h):
        """(altura real, pies que el altímetro marca de menos por estar mal puesto, lo que estira el aire).

        El altímetro solo dice la verdad en la pista y bien puesto: con aire caliente, a 26.500 se iba 1.900 pies más
        arriba. La cuenta se hacía con lo que marca, así que pedía poco y se llegaba alto (MPTO-SKRG, 2026-12-31)."""
        alt, real, elev = h["alt"], h.get("alt_real"), self.p[-1].get("elev")
        if real is None or elev is None or abs(real - alt) > 6000:
            return alt, 0.0, 0.0
        qnh, puesto, e = h.get("qnh_mb"), h.get("baro_mb"), 0.0
        if qnh and puesto and 900 < qnh < 1090 and 900 < puesto < 1090:
            e = (qnh - puesto) * FT_POR_MB
        sobre = alt + e - elev
        return real, e, max(-.15, min(.2, (real - alt - e) / sobre)) if sobre > 1000 else 0.0

    def _real(self, marca, e, b):
        """La altura de verdad cuando el altímetro marca `marca`."""
        qnh = marca + e
        return qnh + b * max(0.0, qnh - (self.p[-1].get("elev") or 0))

    @property
    def entrega(self):
        """Pies sobre la pista a los que se entrega el avión: 950 con una final de 3 grados, más si la carta es más empinada."""
        return 50 + NM_SUELTA * self.final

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

    def _anticipo(self, h, giro, gs, tramo):
        """Millas antes del punto en las que empieza el giro. Elige también el banqueo: el suave si se
        está lejos y el giro cabe en los tramos, y si no el normal."""
        for grados in (BANQUEO_SUAVE, BANQUEO) if self.con_calma(h) else (BANQUEO,):
            radio = gs * gs / (11.26 * math.tan(math.radians(grados))) / 6076.0
            antes = radio * math.tan(math.radians(giro / 2)) + gs / 3600.0 * 3 * max(1, h.get("sim_rate") or 1)
            if antes < .45 * tramo:
                break
        self.prox = grados
        return antes

    def con_calma(self, h):
        return (h.get("agl") or 0) > AGL_SUAVE and self._faltan((h["lat"], h["lon"]))[-1] > NM_SUAVE

    def lateral(self, h):
        """Rumbo magnético para seguir la línea, con el giro anticipado y el viento descontado."""
        yo, gs = (h["lat"], h["lon"]), max(80.0, h.get("gs") or 0)
        v = self.vuelta
        if v and v["fase"]:
            rumbo = self._girar(h, gs)
            if rumbo is not None:
                return rumbo
        elif v and self._en_el_punto(v):          # el punto de la vuelta se cruza por encima, sin adelantar el giro
            falta, lado, curso = _tramo(self.desde, self._pt(self.i), yo)
            if falta > max(.3, gs / 3600.0 * 1.5 * max(1, h.get("sim_rate") or 1)):
                return self._magnetico(h, self._a_la_linea(h, gs, curso, lado))
            if self._empezar_vuelta(h, gs):
                return self._girar(h, gs)
        while True:
            falta, lado, curso = _tramo(self.desde, self._pt(self.i), yo)
            if self.i >= len(self.p) - 1:
                break
            b, c = self._pt(self.i), self._pt(self.i + 1)
            giro = min(120.0, abs(_giro(curso, _rumbo(b, c))))
            antes = self._anticipo(h, giro, gs, min(_nm(b, c), _nm(self.desde, b)))
            if falta > max(.3, min(antes, .6 * _nm(b, c) + .3)):
                break
            self.hechos.add(clave(self.p[self.i]))
            self.desde, self.i, self.banqueo = b, self.i + 1, self.prox
        return self._magnetico(h, self._a_la_linea(h, gs, curso, lado))

    @staticmethod
    def _magnetico(h, rumbo):
        return int(round(rumbo - (h.get("magvar") or 0))) % 360 or 360

    @staticmethod
    def _a_la_linea(h, gs, curso, lado):
        # Se apunta a la línea medio minuto más adelante: vuelve suave y sin pasarse
        adelante = max(1.0, gs / 3600.0 * 30)
        rumbo = curso - max(-45.0, min(45.0, math.degrees(math.atan2(lado, adelante))))
        w, wd = h.get("wind_kt") or 0, h.get("wind_dir")
        if w and wd is not None:
            de_lado = w * math.sin(math.radians(wd - rumbo))
            aire = math.hypot(gs + w * math.cos(math.radians(wd - rumbo)), de_lado)
            rumbo += math.degrees(math.asin(max(-.5, min(.5, de_lado / max(80.0, aire)))))
        return rumbo

    # ---- Vueltas para perder altura (la geometría y el relieve, en vueltas.py) ----
    def _en_el_punto(self, z):
        return self._pt(self.i) == (z["lat"], z["lon"])

    def _altura_normal(self, k, dist):
        """Lo más alto que se puede salir del punto `k` de los que quedan y llegar con una bajada normal."""
        topes = [self.p[-1]["elev"] + AFT_ENTREGA + FT_NM_NORMAL * (dist[-1] - dist[k] - NM_SUELTA)]
        for d, q in list(zip(dist, self.p[self.i:]))[k + 1:]:
            hi = q["ft"] + 100 if q["tuyo"] and q["ft"] is not None else q.get("max")
            if hi:
                topes.append(hi + FT_NM_NORMAL * (d - dist[k]))
        return min(topes)

    def revisar_vuelta(self, h):
        """¿Hace falta dar vueltas, y dónde? Se confirma varias veces antes de decidirlo."""
        elev, alt, gs = self.p[-1].get("elev"), self.aire(h)[0], max(80.0, h.get("gs") or 0)
        if self.vuelta or not (self.con_vueltas and self.alturas and self.bajando) or elev is None or h.get("heading") is None:
            return
        dist = self._faltan((h["lat"], h["lon"]))
        sobra = bajable(alt, elev, dist[-1] - NM_SUELTA, gs) - elev - self.entrega
        self.n_sobra = self.n_sobra + 1 if sobra > SOBRA_VUELTA else 0
        if self.n_sobra < 5:
            return
        mejores = []
        for k, q in enumerate(self.p[self.i:-1]):
            llego = _tramo(self.desde, self._pt(self.i), (h["lat"], h["lon"]))[2] if k == 0 else _rumbo(self._pt(self.i + k - 1), self._pt(self.i + k))
            if dist[k] < 2 or dist[-1] - dist[k] < 8:
                continue
            for z in self.zonas.get((q["lat"], q["lon"]), ()):
                sale = max(z["piso"], self._altura_normal(k, dist))
                # Que se llegue casi en el sentido de la vuelta, que haya qué bajar, y que desde ahí sí alcance
                if (abs(_giro(llego, z["rumbo"])) <= 45 and bajable(alt, elev, dist[k], gs) > sale + 300
                        and bajable(sale, elev, dist[-1] - dist[k] - NM_SUELTA, 250.0) <= elev + AFT_ENTREGA + 100):
                    mejores.append((not z["publicada"], z["cerro"], k, dict(z, sale=int(math.ceil(sale / 100.0) * 100))))
                    break
        if mejores:
            z = min(mejores, key=lambda m: m[:3])[3]
            self.vuelta = dict(z, fase=None, n=0, basta=False, perilla=None)
            self.aviso = ("Vamos muy altos para la pista. Voy a dar vueltas en %s hasta bajar a %s. Ve frenando a unos 230 nudos."
                          % (z["id"], control.copiloto._alt(z["sale"])))

    def _empezar_vuelta(self, h, gs):
        v, yo = self.vuelta, (h["lat"], h["lon"])
        elev, falta = self.p[-1].get("elev"), self._faltan(yo)[-1]
        real, e, _ = self.aire(h)
        if (not self.alturas or elev is None or h["alt"] + e < v["sale"] + 200
                or bajable(real, elev, falta - NM_SUELTA, gs) - elev - self.entrega < SOBRA_ENTRAR):
            self.vuelta, self.aviso = None, "Ya no hacen falta las vueltas: sigo la ruta."
            return False
        if gs > vueltas.GS_MAX:
            self.vuelta, self.aviso, self.n_sobra = None, "Vamos muy rápido para dar la vuelta en %s y no la doy. Frena." % v["id"], -60
            return False
        v.update(fase="ida", n=1, ancho=2 * vueltas.radio(gs))
        self.banqueo = BANQUEO
        self.aviso = "Empiezo la vuelta en %s, bajando a %s." % (v["id"], control.copiloto._alt(v["sale"]))
        return True

    def _girar(self, h, gs):
        """El rumbo dentro de la vuelta, o None si ya se terminó y se sigue la ruta."""
        v, nariz = self.vuelta, h.get("heading")
        if nariz is None:
            nariz = v["rumbo"]
        x, y = vueltas.local(v, h["lat"], h["lon"])
        if not v["basta"] and not vueltas.dentro(v, h["lat"], h["lon"]):
            # Afuera de la caja no se miró el relieve: se deja de bajar y se vuelve al punto
            v.update(basta=True, sale=max(v["sale"], int((h["alt"] + self.aire(h)[1] - 300) // 100) * 100))
            self.aviso = "Nos abrimos más de la cuenta. Dejo de bajar, vuelvo a %s y sigo la ruta." % v["id"]
        if v["fase"] == "ida" and (x <= -vueltas.PATA or (v["basta"] and x <= -1.5)):
            v["fase"] = "vuelta"
        if x > -.2 and (v["fase"] == "vuelta" or v["basta"] and abs(y) < 1.5):
            listo = v["basta"] or h["alt"] + min(0.0, self.aire(h)[1]) <= v["sale"] + 200
            if v["n"] >= VUELTAS_MAX and not listo:
                listo, self.aviso = True, "Di %d vueltas y no bajamos lo suficiente. Sigo la ruta." % v["n"]
            if listo and abs(y) < 1.5:
                self.aviso = self.aviso or "Terminé las vueltas en %s: sigo la ruta." % v["id"]
                self.hechos.add(clave(self.meta))
                self.desde, self.i, self.vuelta, self.n_sobra = self._pt(self.i), self.i + 1, None, -60
                return None
            v.update(fase="ida", n=v["n"] + 1, ancho=2 * vueltas.radio(min(gs, vueltas.GS_MAX)))
        s = v["lado"]
        if v["fase"] == "ida":
            quiero = self._a_la_linea(h, gs, v["rumbo"] + 180, -(y - v["ancho"]) * s)
        else:
            quiero = self._a_la_linea(h, gs, v["rumbo"], y * s)
        # El avión gira por el lado más corto: en media vuelta hay que llevarlo de a 90 grados para que no gire al revés
        falta = s * (quiero - nariz) % 360
        if 100 < falta <= 250:
            if v["perilla"] is None or not 45 < s * (v["perilla"] - nariz) % 360 <= 100:
                v["perilla"] = nariz + s * 90
            quiero = v["perilla"]
        else:
            v["perilla"] = None
        return self._magnetico(h, quiero)

    def sin_vueltas(self, nunca=False):
        """Se dejan las vueltas. A mitad de una se vuelve primero al punto: por fuera de la ruta no se sabe si se puede bajar."""
        self.con_vueltas = self.con_vueltas and not nunca
        if self.vuelta and self.vuelta["fase"]:
            self.vuelta["basta"] = True
        else:
            self.vuelta = None

    def vertical(self, h):
        """{"alt", "vs"} (vs None = subir al ritmo del avión), o None si no hay que cambiar nada."""
        if not self.alturas or not self.crucero:
            return None
        # Todo se compara en altura real, y solo la perilla va en lo que marca el altímetro
        (alt, e, b), gs, faltan = self.aire(h), max(80.0, h.get("gs") or 0), self._faltan((h["lat"], h["lon"]))
        # Si marca de más, la perilla va más arriba o se pasaría por debajo del mínimo. Si marca de menos no se baja la
        # perilla de lo que dice la carta: se avisa para que lo pongan bien
        falso = int(math.ceil(-e / 100.0) * 100) if e < -FT_ALTIMETRO else 0
        if self.vuelta and self.vuelta["fase"]:              # nunca por debajo de lo revisado para la vuelta
            if h["alt"] <= self.vuelta["sale"] + falso + 50:
                return None
            vs = min(VS_VUELTA, vs_tope(alt - (self.p[-1].get("elev") or 0), gs))
            if abs(vs - self.vs_ult) >= 90:
                self.vs_ult = int(round(vs / 100.0) * 100)
            return {"alt": self.vuelta["sale"] + falso, "vs": -self.vs_ult}
        quedan = [(d, q) for d, q in zip(faltan, self.p[self.i:]) if q["ft"] is not None]
        bajadas = [(d, q) for d, q in quedan if q["baja"] or (q["tuyo"] and q["ft"] < h["alt"])]
        # Una sola bajada pareja hasta la pista. Antes apuntaba al punto siguiente: de cerca clavaba el avión
        # y después lo nivelaba (en el primer vuelo real, a Lima, saltaba de 150 a 440 pies por milla)
        elev, fin = self.p[-1].get("elev"), None
        if elev is not None and faltan[-1] > NM_SUELTA + .3 and (
                bajadas or (not quedan and (faltan[-1] < 25 or self.margen is not None))):   # sin más alturas, también baja cuando dice el menú
            fin = (faltan[-1] - NM_SUELTA, elev + self.entrega)
        primero = bajadas[0][1] if bajadas else None
        if primero and not primero["baja"]:              # una altura tuya a mitad de camino: solo hasta ahí
            bajadas, fin = bajadas[:1], None
        def suelto(x):                                   # sin carta, la altura del plan es una cuenta de la app: no frena
            return bool(fin) and not x["tuyo"] and not x.get("min")

        def marca(d, x):                                 # lo más bajo que puede mostrar el altímetro en ese punto
            # Con carta manda su mínimo. La altura del plan es una cuenta de la app: tomada como mínimo, la bajada
            # empezaba a 1.200 pies por minuto y después pedía 2.000 (NENES, 2026-12-31)
            if x["tuyo"]:
                return x["ft"]
            if not suelto(x):
                return (x.get("min") or x["ft"]) + falso
            # Ahí la perilla solo es una red, bien por debajo de la bajada que dice el menú. Si se viene más bajo que eso,
            # se corre con la bajada. Sale siempre de la misma cuenta: guardándola y bajándola de a poco llegó al suelo
            red = elev + .7 * (x["ft"] - elev)
            recta = (alt + (fin[1] - alt) * min(1.0, d / fin[0]) + b * elev) / (1 + b) - e
            return min(red, math.floor((recta - 100) / 500.0) * 500) + falso
        perillas = [marca(d, x) for d, x in bajadas]
        if fin:
            perillas.append(fin[1] - max(-1500.0, min(450.0, e)))
        # Nunca por debajo de una altura que falta por cumplir: entre puntos sin altura se iba por debajo del mínimo que venía
        for k in range(len(bajadas) - 1, -1, -1):
            if k + 1 < len(perillas) and not bajadas[k][1]["tuyo"]:
                perillas[k] = max(perillas[k], perillas[k + 1])
        if (bajadas and perillas[0] < h["alt"] - 150) or (not bajadas and fin and fin[1] < alt - 100):
            pasos = []
            for d, x in bajadas:
                lo = -math.inf if suelto(x) else self._real(marca(d, x), e, b)
                hi = lo + 100 if x["tuyo"] else max(lo, self._real(x["max"] - e, e, b)) if x.get("max") else math.inf
                pasos.append((d, lo, hi))
            if fin:
                pasos.append((fin[0], fin[1], fin[1]))
            else:
                pasos[-1] = (pasos[-1][0], pasos[-1][1], pasos[-1][1])
            ritmo, pide = pendiente(alt, pasos)
            if self.bajando or self._toca_bajar(alt, elev, faltan[-1], pasos[:-1], pide, bool(fin)):
                self.bajando = self.bajando or not primero or primero["baja"]
                sobre = alt - (elev if elev is not None else pasos[-1][1])
                tope = vs_apurado(sobre, gs, pide)
                vs = max(VS_MIN, min(tope, ritmo * gs / 60.0 / (1 + b)))      # el avión baja pies del altímetro, no de verdad
                if abs(vs - self.vs_ult) >= 90:              # sin esto la perilla iba y venía de 800 a 900
                    self.vs_ult = int(round(vs / 100.0) * 100)
                vs = self.vs_ult
                # La perilla, en la altura del punto que sigue. Si se va a pasar por encima, se abre poco antes
                # la del otro: si no, el avión empieza a nivelar justo ahí y vuelve a bajar enseguida
                q = empinado(pasos, elev) if elev is not None else None
                frena = (bajadas[q[0]][1]["id"], q[1]) if q and pasos[q[0]][0] < 15 and q[0] < len(bajadas) else None
                k = 0
                while k + 1 < len(pasos) and pasos[k][0] < 5 and h["alt"] - pasos[k][0] * vs * 60 / gs > perillas[k] + 50:
                    k += 1
                obj = perillas[k]
                return {"alt": int(math.ceil(obj / 100.0) * 100), "vs": -vs,
                        "alto": pide * gs / 60.0 > tope * 1.15, "frena": frena}
        if self.bajando:
            return None
        # Subiendo frenan las alturas que puso el piloto a mano y los «a tantos pies o menos» de la carta: las
        # demás son lo que se calculó. Un techo que ya se pasó no cuenta: no se baja para volver a subir
        crucero = self.crucero
        for falta, ft in self.escalones:
            if faltan[-1] <= falta and ft > crucero and h["alt"] > self.crucero - 300:     # solo si ya llegó al crucero de antes
                if ft - 2000 > h["alt"] + 300:
                    break                                # de a un escalón: el de 39.000 espera a que llegue a 37.000
                crucero = ft
        if crucero > self.crucero and crucero not in self.subidos and h["alt"] < crucero - 300:
            self.subidos.add(crucero)
            self.aviso = "Ya gastamos combustible y vamos más livianos: subo a %s." % control.copiloto._alt(crucero)
        topes = [q["ft"] for _, q in quedan if q["tuyo"] and not q["baja"]]
        topes += [q["max"] for _, q in quedan if q.get("max") and not q["baja"] and not q["tuyo"] and q["max"] > h["alt"] - 200]
        obj = int(round(min(topes + [crucero]) / 100.0) * 100)
        return {"alt": obj, "vs": self._ritmo_subida(h, obj)} if obj > h["alt"] + 200 else None

    def _toca_bajar(self, alt, elev, falta, pasos, pide, a_la_pista):
        """¿Ya? La misma cuenta del «Bajar en» del menú (calcVnav): 3 por 1 a la pista más las millas para frenar, o antes si
        la carta pide pasar un punto a tantos pies o menos. Antes el piloto arrancaba con otra y el menú decía otra cosa."""
        if self.margen is None or not a_la_pista:
            return pide >= FT_NM_INICIO
        desde = max([(alt - elev) / 300.0 + self.margen] + [falta - d + (alt - hi) / 300.0 for d, _, hi in pasos if hi < math.inf])
        return falta - desde <= 1

    def _ritmo_subida(self, h, obj):
        """Pies por minuto para subir, o None = cambio de nivel, al ritmo del avión. Se pone ritmo solo si el avión se
        dispara; y si con él pierde velocidad se le devuelve el cambio de nivel, que baja la nariz para no perderla."""
        vs, ias, alt = h.get("vs"), h.get("ias"), h["alt"]
        if vs is None:
            return None
        tope = next((v for ft, v in SUBE_POR_ALTURA if alt < ft), SUBE_ALTO)
        if (h.get("agl") or 9999) < 3000:
            tope = min(tope, SUBE_DESPEGUE)
        if obj - alt < FT_FINAL:
            tope = SUBE_FINAL
        if self.sube is None:
            # Al tomarlo recién despegado ya se sabe si es de los que se disparan: no se espera a que lo haga
            arranca, self.subio = not self.subio and vs > 1500, True
            self.n_sube = self.n_sube + 1 if vs > tope + SUBE_SOBRA else min(0, self.n_sube + 1)
            if self.n_sube >= 2 or arranca:
                self.sube, self.vel_max, self.n_cae = tope, ias or 0.0, 0
            return self.sube
        self.sube = tope
        if ias:
            pide = self.vel if self.vel and self.vel >= 100 else math.inf      # en Mach el panel dice 0,78
            self.vel_max = min(max(self.vel_max, ias), max(pide, ias))
            self.n_cae = self.n_cae + 1 if ias < self.vel_max - CAE_KT * (2 if alt > 26000 else 1) else 0
            if self.n_cae >= 3:
                self.sube, self.n_sube = None, -30
        return self.sube

    def subir_con_ritmo(self, h):
        """El avión no tiene cambio de nivel, o no lo toma: se sube con V/S, a algo que cualquiera alcanza."""
        self.sube, self.vel_max, self.n_cae, self.subio = 1500 if h["alt"] < 20000 else 1000, h.get("ias") or 0.0, 0, True

    def altimetro(self, h):
        """El aviso de que el altímetro está mal puesto, llegando. Es lo que diría un copiloto al pasar la transición."""
        real, e, _ = self.aire(h)
        if not self.bajando or abs(e) < FT_ALTIMETRO or real - (self.p[-1].get("elev") or 0) > 11000:
            return None
        return ("El altímetro está en %d y aquí la presión es %d (%.2f): marca unos %d pies de %s. Ponlo bien."
                % (round(h["baro_mb"]), round(h["qnh_mb"]), h["qnh_mb"] * .02953, round(abs(e) / 10) * 10, "menos" if e > 0 else "más")).replace(".", ",", 1)

    def corto(self, h):
        """El punto de la salida que se va a pasar más bajo de lo que pide la carta, subiendo como vamos."""
        q, d = self.meta, _nm((h["lat"], h["lon"]), self._pt(self.i))
        if not self.alturas or self.bajando or q["baja"] or not q.get("min") or not 1 < d < 8:
            return None
        llega = h["alt"] + max(0.0, h.get("vs") or 0) * d * 60 / max(80.0, h.get("gs") or 0)
        return q if llega < q["min"] - 200 else None

    def consejo(self, h):
        """(clave, texto) de lo que hace fallar una llegada y solo puede arreglar el que vuela: el tiempo acelerado y no frenar.
        En las pruebas con el juego malo, casi todas las llegadas torcidas o altas eran de estas."""
        falta, ias, x = self._faltan((h["lat"], h["lon"]))[-1], h.get("ias"), h.get("sim_rate") or 1
        if self.vuelta or not NM_SUELTA + 1 < falta < 30:
            return None
        if x > 1.5:
            return "x4", "Faltan %d millas y vamos a %gx. Pon el tiempo normal para la aproximación, o los giros salen anchos." % (falta, x)
        if ias and (falta < 14 and ias > 225 or falta < 9 and ias > 195):
            return "rapido", "Vamos a %d nudos y faltan %d millas. Frena a unos 180, con flaps, o llegamos altos y nos pasamos del eje." % (ias, falta)
        return None

    def llegando(self, h):
        """¿Ya es del piloto? Cerca de la pista, o pasado el último punto."""
        falta = self._faltan((h["lat"], h["lon"]))[-1]
        return falta < NM_SUELTA or (falta < 9 and (h.get("agl") or 9999) < AGL_SUELTA)

    def sobran(self, h):
        """Pies de más para la pista al entregarla: por encima de unos 500 por milla ya no se baja bien."""
        elev, falta = self.p[-1].get("elev"), self._faltan((h["lat"], h["lon"]))[-1]
        sobre = None if elev is None else self.aire(h)[0] - elev
        return sobre - 320 * falta if sobre is not None and sobre > 500 * falta + 500 else 0

    def terreno(self, h):
        en_vuelta = bool(self.vuelta and self.vuelta["fase"])
        return self.bajando and (h.get("agl") or 9999) < AGL_TERRENO and (en_vuelta or self._faltan((h["lat"], h["lon"]))[-1] > NM_TERRENO)


# ----------------------------------------------------------------------------
# Mandarle al avión y vigilar que haga caso
# ----------------------------------------------------------------------------
LEER_CADA = 3.0              # s: leer el panel frena la telemetría unos cuadros. Con el tiempo acelerado, la mitad
GRACIA = 6.0                 # s para que el avión muestre lo que se le mandó
SIN_DATOS_S = 15.0           # s sin conexión antes de soltar la ruta: reconectar tarda más de 3
CIEGO_S = 12.0               # s sin ver el panel
# El juego pierde botones y contesta tarde. Antes se creía que el avión siempre hacía caso: con un solo botón perdido
# seguía nivelado a 37.000 hasta la pista, o se tomaba por tuyo lo que nadie había movido (2026-12-31)
REENVIO_S, INSISTE = 2.5, 3  # s sin verlo en el panel antes de mandarlo otra vez, y cuántas veces
PANEL_S = 1.5                # s que puede tardar el panel en mostrar el botón que se acaba de oprimir
QUIETA_S, FUGA_S = 8.0, 3.0  # s sin moverse hacia la altura pedida, y s alejándose de ella
FLOJOS = ("gs", "vs", "ias", "alt_real", "qnh_mb", "baro_mb", "magvar", "sim_rate", "heading", "bank", "agl")
FLOJO_S = 10.0               # s que vale la última lectura buena cuando llega vacía
QUIETO_S = 2.0               # s en el mismo punto: el juego está congelado. Menos es una posición que llegó repetida
QUEDA = " El avión se queda con el rumbo y la altura que llevaba."


class Seguidor:
    """Una vuelta por segundo con `paso` (hasta cuatro con el tiempo acelerado). Devuelve un texto cuando hay
    algo que contar; al terminar queda `fin` en True.

    Cada vuelta: pensar qué habría que poner, mirar el panel, y recién ahí poner. Ninguna perilla se mueve sin
    haberla mirado en la misma vuelta: si el piloto la acaba de mover, manda el piloto."""

    def __init__(self, puntos, crucero, h, mando, hechos=()):
        self.g = Guia(puntos, crucero, h, hechos)
        self.m, self.f = mando, None
        self.estado, self.fin = "armado", False
        self.con_alturas = bool(crucero) and any(q["ft"] is not None for q in puntos)
        self.g.alturas = self.con_alturas
        self.tuyo = set()            # lo que movió el piloto: "rumbo", "alt". No se toca hasta «Volver a la ruta»
        self.vs_tuyo = None          # la altura hasta la que manda el ritmo que puso el piloto
        self.puesto = {}             # {"rumbo"|"alt"|"vs": (valor, cuándo)}
        self.viejos = {"rumbo": [], "alt": [], "vs": []}      # lo que se mandó antes, que el panel puede mostrar todavía
        self.visto = set()           # lo que el avión ya demostró que obedece
        self.raro = {}
        self.vs, self.t_vs, self.t_leer, self.t_ap = None, 0.0, 0.0, None
        self.t_sin = self.t_vivo = self.t_visto = None      # sin conexión desde, última vez que se movió, y que se vio el panel
        self.quiere, self.v = None, None     # lo que habría que poner en esta vuelta: la perilla del rumbo, y la altura con su ritmo
        self.mirado, self.vacio = set(), False
        self.falta = {}              # modos que no se tocaron porque no se vio en cuál estaba
        self.pos, self.dicho = None, set()
        self.adelanto = 8.0          # se ajusta solo con lo que se incline este avión
        self.buenos = {}             # {dato: (última lectura buena, cuándo)}
        self.tomo = set()            # lo último que se mandó y ya se vio en el panel
        self.enviado, self.insiste = {}, {}      # cuándo se mandó por última vez, y cuántas veces se repitió
        self.ultimo, self.base = {}, {}          # lo último que mostró el panel, y todo lo que puede mostrar si lo último se perdió
        self.t = 0.0                 # la hora de esta vuelta
        self.vs_iba = 0.0            # el ritmo que llevaba al oprimir V/S
        self.vs_suave, self.t_mal, self.t_anda, self.n_mal = None, None, None, 0      # si se mueve hacia la altura pedida
        self.t_ap2, self.t_lado, self.n_lado = None, 0.0, 0      # segundo intento de prender el piloto, y del modo rumbo

    def _acabar(self, texto):
        self.fin, self.estado = True, "fin"
        return texto

    def _una_vez(self, k, texto):
        if k in self.dicho:
            return None
        self.dicho.add(k)
        return texto

    def _completo(self, h, t):
        """Una lectura vacía suelta vale lo que valía hace un momento: sin la velocidad pedía bajar a 500 pies por
        minuto, y sin la diferencia con el norte magnético giraba varios grados."""
        h = dict(h)
        for k in FLOJOS:
            if h.get(k) is not None:
                self.buenos[k] = (h[k], t)
            elif k in self.buenos and (t - self.buenos[k][1] < FLOJO_S or k in ("magvar", "sim_rate")):
                h[k] = self.buenos[k][0]
        return h

    def paso(self, h, t):
        h, self.t = self._completo(h, t), t
        if not h.get("connected") or h.get("sin_posicion") or h.get("lat") is None or h.get("alt") is None:
            # En segundos y no en vueltas: a 4x se dan cuatro por segundo, y soltaba la ruta antes de poder reconectar
            self.t_sin = t if self.t_sin is None else self.t_sin
            return self._acabar("Perdí la conexión con el simulador y dejé de seguir la ruta.") if t - self.t_sin > SIN_DATOS_S else None
        self.t_sin, antes, self.pos = None, self.pos, (h["lat"], h["lon"])
        if antes and _nm(antes, self.pos) > 5 * max(1, h.get("sim_rate") or 1):
            return self._acabar("Cambiaste de lugar, así que solté la ruta. Actívame otra vez cuando quieras.")
        if h.get("pausado") or (antes == self.pos and self.estado != "armado"):
            return None
        quieto, self.t_vivo = 0.0 if self.t_vivo is None else t - self.t_vivo, t
        if quieto > QUIETO_S:
            self._correr(quieto)
        if self.estado == "armado":
            if h.get("on_ground") or (h.get("agl") or 0) < AGL_ENGANCHE:
                self.t_visto = None
                return None
            dice = self._enganchar(h, t)
            if self.fin or self.estado == "armado" or self.t_ap is not None:
                return dice
        if h.get("on_ground"):
            return self._acabar("Ya estás en tierra: piloto automático fuera.")
        if self.g.llegando(h):
            sobran = self.g.sobran(h)
            if sobran:
                return self._acabar("Vas muy alto para la pista: te sobran unos %s. No te tires: pasa de largo, da una vuelta y vuelve a entrar. El avión es tuyo."
                                    % control.copiloto._alt(round(sobran / 100.0) * 100))
            return self._acabar("La pista está al frente. El avión es tuyo: quita el piloto automático y aterriza.")
        self.quiere, self.v, self.mirado = None, None, set()
        if self.t_ap is None:
            self._pensar(h)
        aviso = self._vigilar(h, t)
        if self.fin or (self.estado == "enganchando" and self.t_ap is not None):
            return aviso
        aviso = self._moverse(h, t) or aviso
        return self._mandar(h, t) or aviso

    def _correr(self, s):
        """El juego estuvo quieto `s` segundos: ese rato no le cuenta al avión para contestar."""
        self.enviado = {k: c + s for k, c in self.enviado.items()}
        self.t_mal = None
        self.puesto = {k: (v, c + s) for k, (v, c) in self.puesto.items()}
        self.viejos = {k: [(v, c + s) for v, c in x] for k, x in self.viejos.items()}
        self.t_ap = None if self.t_ap is None else self.t_ap + s
        self.t_visto = None if self.t_visto is None else self.t_visto + s

    def _pensar(self, h):
        """Lo que habría que poner ahora. Una sola vez por vuelta y antes de mirar: calculado dos veces cambiaba en
        medio, y a veces giraba la perilla sin haber visto que el piloto la acababa de mover (2026-12-24)."""
        if "rumbo" not in self.tuyo:
            self._medir_banqueo(h)
            if self.vs_tuyo is None:              # con el ritmo suyo, la altura la va llevando el piloto
                self.g.revisar_vuelta(h)
            self.quiere = self._perilla(h, self.g.lateral(h))
        self.v = self.g.vertical(h)

    def _toca_altura(self, t):
        """(hay que cambiar la altura, hay que cambiar el ritmo)."""
        v = self.v
        if not v:
            return False, False
        cambia = self.puesto.get("alt", (None,))[0] != v["alt"]
        return cambia, v["vs"] is not None and self.vs_tuyo != v["alt"] and (
            cambia or self.vs is None or (abs(v["vs"] - self.vs) >= 100 and t - self.t_vs >= 10))

    def _enganchar(self, h, t):
        clase, motivo = control.familia(h.get("aircraft"), h.get("ac_icao"), self.m)
        if motivo:
            return self._acabar(motivo)
        self.f = clase(self.m)
        panel = self.f.leer()
        if panel["ap"] is None or panel["rumbo"] is None:
            # Recién despegado el juego va lento y la primera lectura puede llegar vacía: se insiste unos segundos
            self.t_visto = t if self.t_visto is None else self.t_visto
            return self._acabar("No puedo controlar este avión: no me deja ver su piloto automático.") if t - self.t_visto > GRACIA else None
        self.estado, self.t_ap, self.t_leer, self.t_visto = "enganchando", None, t, t
        if not panel["ap"]:
            self.f.piloto(True, panel)
            self.t_ap = self.t_ap2 = t
        self.ultimo = {k: panel[k] for k in ("rumbo", "alt", "vs") if panel.get(k) is not None}
        return None

    def _vigilar(self, h, t):
        """¿El avión hizo caso? ¿El piloto movió algo?"""
        ya = self.puesto.get("rumbo")
        gira = ya is not None and self.quiere is not None and self.quiere != ya[0]
        if self.t_ap is not None:
            cada = .9
        elif self.vacio or any(self.raro.get(k) for k in ("ap", "modo", "rumbo", "alt", "vs")):
            cada = 0                              # algo se vio raro: se confirma en la vuelta siguiente
        elif any(k in self.puesto and k in self.ultimo and k not in self.tomo for k in ("rumbo", "alt", "vs")):
            cada = .9                             # falta ver que lo haya tomado
        else:
            cada = LEER_CADA / min(2, max(1, h.get("sim_rate") or 1))
        cambia, ritmo = self._toca_altura(t)
        if t - self.t_leer < cada and not (cambia and "alt" in self.puesto or ritmo and "vs" in self.puesto):
            # Girando, la perilla se mueve a cada rato: se mira solo esa, que es un cuadro del juego y no seis
            return self._juzgar("rumbo", self.f.leer_solo("rumbo"), t) if gira else None
        self.t_leer = t
        panel = self.f.leer()
        self.vacio = panel["ap"] is None or panel["rumbo"] is None
        self.g.vel = panel.get("vel")
        if panel["rumbo"] is not None:
            self.t_visto = t
        elif t - self.t_visto > CIEGO_S:
            return self._acabar("Dejé de ver el panel del avión y solté la ruta." + QUEDA)
        if self.t_ap is not None:                 # esperando que prenda
            if panel["ap"]:
                self.t_ap = None
            elif panel["ap"] is False and t - self.t_ap2 > REENVIO_S and t - self.t_ap < GRACIA + 2:
                self.f.piloto(True, panel)            # se acaba de ver apagado: el botón se perdió
                self.t_ap2 = t
            elif panel["ap"] is False and t - self.t_ap > GRACIA + 2 and t - self.t_ap2 > REENVIO_S:
                return self._acabar("No puedo controlar este avión: le pedí el piloto automático y no lo puso.")
            return None
        if self._raro("ap", panel["ap"] is False):
            return self._acabar("Quitaste el piloto automático: el avión es tuyo.")
        if "rumbo" not in self.tuyo and self.puesto.get("rumbo"):
            sigue = self.f.sigue_rumbo()          # solo se juzga si antes se le vio el modo rumbo puesto
            if sigue:
                self.visto.add("modo")
                self.n_lado = 0
            elif "modo" not in self.visto and t - self.t_lado > REENVIO_S and (sigue is False or self._no_gira(h)):
                # Nunca se le ha visto el modo rumbo: el botón se perdió, y el avión sigue derecho sin hacerle caso a la perilla
                self.t_lado, self.n_lado = t, self.n_lado + 1
                if self.n_lado > INSISTE + 1:
                    return self._es_tuyo("El avión no me toma el modo de rumbo")
                self._modos({"rumbo": self.puesto["rumbo"][0]})
            if sigue is False and t - self.t_lado < GRACIA:
                self.visto.discard("modo")            # lo acabamos de oprimir nosotros, y el botón prende y apaga
            if self._raro("modo", sigue is False and "modo" in self.visto):
                return self._es_tuyo("Cambiaste el modo del piloto automático")
        va_a = self.puesto.get("alt", (None,))[0]
        if va_a is None or abs(va_a - h["alt"]) < 600:       # al nivelar el avión mueve solo la ventanita del V/S
            self.puesto.pop("vs", None)
            self.raro["vs"] = 0
        for k in ("rumbo", "alt", "vs"):
            dice = self._juzgar(k, panel[k], t)
            if dice:
                return dice
        return None

    def _no_gira(self, h):
        nariz, b = h.get("heading"), h.get("bank")
        return (nariz is not None and b is not None and abs(b) < 3
                and abs(_giro(nariz - (h.get("magvar") or 0), self.puesto["rumbo"][0])) > 15)

    def _juzgar(self, k, hay, t):
        """¿El panel muestra lo que se le puso? Si no, o el mensaje se perdió, o el avión no obedece, o lo movió el piloto.

        Se perdió si todavía muestra lo de antes: ahí se insiste. Si muestra algo que nadie le mandó, fue el piloto."""
        if k not in self.puesto or hay is None:
            return None
        self.mirado.add(k)
        if self.ultimo.get(k) != hay:             # el panel se movió: el avión está contestando
            self.insiste[k], self.enviado[k] = 0, max(self.enviado.get(k, t), t - 1)
        self.ultimo[k] = hay
        quiero, cuando = self.puesto[k]
        self.viejos[k] = [x for x in self.viejos[k] if t - x[1] <= GRACIA]
        if control._quedo(k, quiero, hay):
            self.visto.add(k)
            self.raro[k] = 0
            if k != "vs" or t - self.enviado.get(k, t) > PANEL_S:      # recién oprimido V/S todavía muestra lo de antes
                self.tomo.add(k)
                self.insiste[k], self.base[k] = 0, []
            return None
        if any(control._quedo(k, x[0], hay) for x in self.viejos[k]):
            self.visto.add(k)
        perdido = list(self.base.get(k, ()))
        if k == "vs":                             # al oprimir V/S se abre con el ritmo que llevaba el avión: ese no lo puso nadie
            perdido += [0, self.vs_suave or 0] + [self.vs_iba + d for d in (-200, -100, 0, 100, 200)]
        if k not in self.tomo and any(control._quedo(k, v, hay) for v in perdido):
            self.raro[k] = 0
            return self._insistir(k, t) if t - self.enviado.get(k, t) >= REENVIO_S else None
        if any(control._quedo(k, x[0], hay) for x in self.viejos[k]):      # lectura atrasada
            self.raro[k] = 0
            return None
        if self._raro(k, k in self.visto or t - cuando > GRACIA):
            if k == "vs":
                self.puesto.pop("vs")
                if k not in self.visto:           # hay aviones que no muestran el V/S: no es que no obedezcan
                    return None
                if self.f.vertical() in ("", None):         # se salió de V/S: nadie giró el ritmo, y si para lo ve `_moverse`
                    return None
                self.vs_tuyo = self.puesto.get("alt", (None,))[0]
                return "Cambiaste el ritmo: queda tuyo hasta la próxima altura."
            if k not in self.visto:
                return self._sordo(k)
            if k == "rumbo":
                return self._es_tuyo("Moviste el rumbo")
            return self._altura_tuya("Cambiaste la altura: queda tuya. Yo sigo con el rumbo.")
        return None

    def _sordo(self, k):
        if k == "alt" and self.vs:                # ya va bajando (o subiendo) y ninguna altura lo frena: se deja nivelado
            self._modos({"vs": 0})
        return self._acabar("No puedo controlar este avión: le mandé %s y no hizo caso." % ("el rumbo" if k == "rumbo" else "la altura"))

    def _insistir(self, k, t):
        """El panel sigue mostrando lo de antes: se manda otra vez, y si ni así, se dice."""
        self.insiste[k] = self.insiste.get(k, 0) + 1
        self.enviado[k] = t
        v = self.puesto[k][0]
        if self.insiste[k] <= INSISTE:
            if k == "vs":
                self._modos({"vs": v})
            else:
                self.f.valores({k: v})
            return None
        self.insiste[k] = 0
        if k == "vs":                             # que se mueva lo cuida `_moverse`
            self.puesto.pop("vs")
            return None
        if k not in self.visto:
            return self._sordo(k)
        if k == "rumbo":
            return self._es_tuyo("El avión no me toma el rumbo")
        dice = self._altura_tuya("El avión no me toma la altura, así que lo dejo nivelado: ponla tú. Yo sigo con el rumbo.")
        self._modos({"vs": 0})                    # bajando sin una altura que lo frene, no
        return dice

    def _moverse(self, h, t):
        """¿El avión va hacia la altura que se le puso? Lo que muestra el panel no basta: con el botón perdido la perilla
        queda perfecta y el avión sigue nivelado. Se insiste, y si no se puede se avisa."""
        va, vs = self.puesto.get("alt"), h.get("vs")
        if vs is None or not va or not self.g.alturas or self.vs_tuyo == va[0] or self.raro.get("alt") or (
                "alt" in self.ultimo and "alt" not in self.tomo):
            self.t_mal = None
            return None
        self.vs_suave = vs if self.vs_suave is None else self.vs_suave + .4 * (vs - self.vs_suave)      # la turbulencia no cuenta
        falta = va[0] - h["alt"]
        hacia = math.copysign(1, falta) * self.vs_suave
        fuga = abs(falta) > 150 and hacia < -250
        if not fuga and (abs(falta) < 500 or hacia > 150):
            self.t_mal = None
            if hacia > 400:                       # con menos puede ser la turbulencia
                self.t_anda = (self.t_anda[0] if self.t_anda else t, t)
                if t - self.t_anda[0] > QUIETA_S:
                    self.n_mal = 0
            return None
        self.t_mal = t if self.t_mal is None else self.t_mal
        desde = max(self.t_mal, self.enviado.get("alt", 0))
        if t - desde < (FUGA_S if fuga else QUIETA_S):
            return None
        anduvo, self.t_mal = self.t_anda is not None and self.t_anda[1] - self.t_anda[0] > QUIETA_S and t - self.t_anda[1] < 3 * QUIETA_S, None
        modo = self.f.vertical()
        if modo is None or (modo == "flc" and not fuga):          # en cambio de nivel espera a recuperar velocidad
            return None
        baja = falta < 0
        if fuga and (not self.v or self.v["alt"] != va[0]):       # se pasó de largo y ya no hay a dónde ir: se nivela
            self.vs, self.t_vs = 0, t
            self._modos({"vs": 0})
            self._anotar("vs", 0, t)
            return None
        if modo == "" and anduvo:
            return self._altura_tuya("Paraste la %s: la altura queda tuya. Yo sigo con el rumbo." % ("bajada" if baja else "subida"))
        self.n_mal, self.t_anda = self.n_mal + 1, None
        if self.n_mal > INSISTE:
            return self._altura_tuya("Le pedí al avión %s y no lo hace. Hazlo tú con sus botones: yo sigo con el rumbo." % ("bajar" if baja else "subir"))
        if self.vs is None and self.n_mal > 1 and not baja:       # hay aviones sin cambio de nivel: se sube con ritmo fijo
            self.g.subir_con_ritmo(h)
            self.vs, self.t_vs = self.g.sube, t
        if self.vs is None:
            self._modos({"mover": True})
        else:
            self._modos({"vs": self.vs})
            self._anotar("vs", self.vs, t)
        self.enviado["alt"] = t
        return None

    def _perilla(self, h, quiero):
        """El rumbo que va en la perilla: el final, o uno poco adelante de la nariz si el giro es suave."""
        ya, nariz, banqueo = self.puesto.get("rumbo", (None,))[0], h.get("heading"), h.get("bank")
        if nariz is None or banqueo is None or self.g.banqueo >= BANQUEO or not self.g.con_calma(h):
            return quiero
        nariz -= h.get("magvar") or 0
        falta = _giro(nariz, quiero)
        # Con el tiempo acelerado se manda cada varios segundos de vuelo: que no se quede sin a dónde girar
        paso = self.adelanto + min(12.0, 1.5 * (max(1, h.get("sim_rate") or 1) - 1))
        if abs(falta) <= paso:
            return quiero
        sigue = int(round(nariz + math.copysign(paso, falta))) % 360 or 360
        # Si la de ahora todavía va adelante y hacia el mismo lado, se deja quieta
        if ya is not None:
            va = _giro(nariz, ya) * math.copysign(1, falta)
            if 0 < va <= paso + 1 and paso - va < min(PASO_PERILLA, paso / 2):
                return ya
        return sigue

    def _medir_banqueo(self, h):
        """Cada avión se inclina distinto para los mismos grados: el adelanto se corrige con lo que se ve."""
        b, nariz, ya = h.get("bank"), h.get("heading"), self.puesto.get("rumbo", (None,))[0]
        if b is None or nariz is None or ya is None or self.g.banqueo >= BANQUEO:
            return
        if abs(_giro(nariz - (h.get("magvar") or 0), ya)) < self.adelanto - min(PASO_PERILLA, self.adelanto / 2) - 1:
            return                                # ya está saliendo del giro: no dice nada
        if abs(b) > BANQUEO_SUAVE + 1.5:
            nuevo = self.adelanto * max(.75, BANQUEO_SUAVE / abs(b))      # frenar rápido, soltar despacio
        else:
            nuevo = self.adelanto + (.5 if abs(b) < BANQUEO_SUAVE - 3 else 0)
        self.adelanto = max(ADELANTO[0], min(ADELANTO[1], nuevo))

    def _es_tuyo(self, que):
        self.tuyo.add("rumbo")
        self.g.alturas, self.g.vuelta = False, None
        for x in (self.puesto, self.raro, self.falta, self.tomo, self.base, self.insiste):
            x.clear()
        return que + ": queda tuyo y ya no cambio la altura. Toca «Volver a la ruta» cuando quieras que siga."

    def _altura_tuya(self, texto):
        self.tuyo.add("alt")
        self.g.alturas = False
        self.g.sin_vueltas()
        for x, k in ((self.puesto, "alt"), (self.puesto, "vs"), (self.falta, "alto"), (self.raro, "alt"), (self.raro, "vs")):
            x.pop(k, None)
        return texto

    def orden(self, o):
        """El piloto le pidió esto al copiloto y ya está puesto: queda suyo, como si hubiera movido la perilla. Sin
        avisarle, a 4x el copiloto decía «Listo: el rumbo 200» y el que sigue la ruta se lo quitaba."""
        if self.fin or self.estado == "armado":
            return None
        if o.get("ap") is False:
            return self._acabar(None)                 # ya se lo dijo el copiloto
        if "rumbo" in o:
            return self._es_tuyo("Ese rumbo")
        if "alt" in o:
            return self._altura_tuya("La altura queda tuya: yo sigo con el rumbo.") if self.g.alturas else None
        if "vs" in o and self.g.alturas and "alt" in self.puesto:
            self.vs_tuyo = self.puesto["alt"][0]
            self.puesto.pop("vs", None)
            return "Ese ritmo queda tuyo hasta la próxima altura."
        return None

    def _modos(self, o):
        """Si no se alcanza a ver en qué modo está el avión, ese botón no se toca: se repite en la vuelta siguiente."""
        k = "lado" if "rumbo" in o else "alto"
        if "vs" in o:                             # al oprimir V/S el panel se abre con el ritmo que llevaba, no con el pedido
            self.vs_iba, self.enviado["vs"] = self.buenos.get("vs", (0.0,))[0], self.t
            self.tomo.discard("vs")
        if self.f.modos(o, None) is False:
            self.falta[k] = o
        else:
            self.falta.pop(k, None)

    def _anotar(self, k, v, t):
        ya = self.puesto.get(k)
        if ya:
            self.viejos[k].append((ya[0], t))
        # Hasta que obedezca la primera vez no se renueva la espera: un avión sordo pasaría por bueno
        self.puesto[k] = (v, t if ya is None or k in self.visto else ya[1])
        if ya is None or k in self.tomo or k == "vs":        # girando se manda a cada rato: la espera cuenta desde el primero que no contestó
            self.enviado[k] = t
        if ya is None or ya[0] != v:
            self.base[k] = [] if k in self.tomo else self.base.get(k, [])[-20:]
            self.base[k] += [x for x in (self.ultimo.get(k), ya and ya[0]) if x is not None]
            self.tomo.discard(k)
            if k == "alt":
                self.t_anda = None                # si para antes de haber salido, no lo paró nadie: el botón se perdió

    def _raro(self, k, pasa, veces=2):
        self.raro[k] = self.raro.get(k, 0) + 1 if pasa else 0
        return self.raro[k] >= veces

    def _mandar(self, h, t):
        aviso = None
        if self.estado == "enganchando":
            self.estado = "sigue"
            aviso = "Piloto automático puesto. Voy a %s%s." % (self.g.meta["id"], "" if self.con_alturas else
                                                               "; la altura es tuya, porque esta ruta no trae alturas")
        if "rumbo" in self.tuyo:
            # Se cuentan los puntos que va pasando si anda cerca de la línea, para retomarla bien
            if abs(_tramo(self.g.desde, self.g._pt(self.g.i), (h["lat"], h["lon"]))[1]) < 8:
                self.g.lateral(h)
            return aviso
        if self.quiere is None:                       # enganchó en esta misma vuelta
            self._pensar(h)
        for o in list(self.falta.values()):
            self._modos(o)
        ya, rumbo = self.puesto.get("rumbo"), self.quiere
        # Si el panel muestra otra cosa se espera a saber por qué, en vez de pelearle la perilla al piloto
        if ya is None or (rumbo != ya[0] and "rumbo" in self.mirado and not self.raro.get("rumbo")):
            self.f.valores({"rumbo": rumbo})
            self._anotar("rumbo", rumbo, t)
            if ya is None:
                self._modos({"rumbo": rumbo})
                self.t_lado = t
        if self.g.alturas and self.g.terreno(h):
            alto = int(math.ceil(h["alt"] / 100.0) * 100)
            self.f.valores({"alt": alto})
            dice = self._altura_tuya("¡Terreno! Hay menos de 1.500 pies al suelo y falta para la pista. Paré el descenso: la altura es tuya.")
            self._modos({"vs": 0})                    # después: si no se ve el modo, queda pendiente y se insiste
            return dice
        q = self.g.corto(h) if h.get("vs") is not None else None
        if q and self._raro("corto", True, 5):
            aviso = aviso or self._una_vez("corto " + q["id"], "Vamos bajos para %s: la carta pide %s o más. Con menos velocidad subimos en menos distancia."
                                           % (q["id"], control.copiloto._alt(q["min"])))
        elif not q:
            self.raro["corto"] = 0
        baro = self.g.altimetro(h) if self.g.alturas else None
        if baro:
            aviso = aviso or self._una_vez("altimetro", baro)
        v, (cambia, ritmo) = self.v, self._toca_altura(t)
        # Lo que el avión sí deja ver tiene que haberse visto en esta vuelta antes de moverlo
        sin_mirar = "alt" in self.puesto and "alt" in self.visto and "alt" not in self.mirado
        if not self.g.alturas or self.raro.get("alt") or (cambia and sin_mirar):
            v = None
        if v:
            if cambia:
                self.f.valores({"alt": v["alt"]})
                self._anotar("alt", v["alt"], t)
                self.vs_tuyo = self.vs_tuyo if self.vs_tuyo == v["alt"] else None
            if v["vs"] is None:
                if cambia or (self.vs is not None and self.vs > 0 and self.vs_tuyo != v["alt"]):     # o se soltó el ritmo de la subida
                    self._modos({"mover": True})
                    self.vs = None
                    self.puesto.pop("vs", None)
            elif self.raro.get("vs"):
                pass                              # se está viendo si el piloto lo movió
            elif ritmo and (cambia or "vs" not in self.puesto or "vs" not in self.visto or "vs" in self.mirado):
                primera, self.vs, self.t_vs = v["vs"] < 0 and (self.vs is None or self.vs > 0), v["vs"], t
                self._modos({"vs": v["vs"]})
                self._anotar("vs", v["vs"], t)
                if primera:
                    aviso = aviso or self._una_vez("baja", "Empiezo a bajar a %s." % control.copiloto._alt(v["alt"]))
                if v.get("frena"):
                    aviso = aviso or self._una_vez("frena " + v["frena"][0], "Después de %s la carta baja empinado. Llega ahí a unos %d nudos, con flaps."
                                                   % v["frena"])
                if v.get("alto"):
                    aviso = self._una_vez("alto", "Vamos altos para la pista: saca frenos de aire y ayúdame.") or aviso
        c = None if aviso else self.g.consejo(h)
        if c:
            aviso = self._una_vez(*c)
        cuenta, self.g.aviso = self.g.aviso, None
        return cuenta or aviso

    def cambiar_ruta(self, puntos, crucero, h):
        # Sin el último punto solo queda la pista, que no trae altura: si ya veníamos bajando, se sigue bajando
        self.con_alturas = bool(crucero) and (any(q["ft"] is not None for q in puntos) or (self.con_alturas and self.g.bajando))
        self.g.alturas = self.con_alturas and not self.tuyo       # una ruta nueva no quita lo que movió el piloto
        self.g.poner_ruta(puntos, crucero, h)

    def soltar(self):
        return self._acabar("Dejé de seguir la ruta." + (QUEDA if self.f else ""))

    def resumen(self, h):
        """Lo que muestra la página."""
        m = self.g.meta
        yo = (h["lat"], h["lon"]) if h.get("lat") is not None else None
        return {"estado": self.estado, "a": m["id"], "clave": clave(m), "nm": round(_nm(yo, (m["lat"], m["lon"])), 1) if yo else None,
                "rumbo": self.puesto.get("rumbo", (None,))[0], "alt": self.puesto.get("alt", (None,))[0], "alturas": self.g.alturas,
                "tuyo": sorted(self.tuyo),
                "vs": self.vs if self.puesto.get("vs") and self.estado == "sigue" else None,      # lo que le pidió: es el «Bajar a» de la página
                "vuelta": self.g.vuelta and {"en": self.g.vuelta["id"], "ft": self.g.vuelta["sale"], "dando": bool(self.g.vuelta["fase"])},
                "hechos": sorted(self.g.hechos)[-60:]}


def es_orden(texto):
    """True activar, False soltar, None otra cosa: "sigue la ruta", "deja de seguir el plan"."""
    t = " ".join(re.sub(r"[^a-z ]", " ", control.copiloto._norm(texto)).split())
    if re.search(r"\b((deja|para)r? de seguir|no sigas( mas)?|suelta) (la ruta|el plan)\b", t):
        return False
    if re.fullmatch(r"(por favor |oye |dale |ya )*(sigue|sigues|seguir|siga|sigueme|vuela|vuele|puedes seguir)( tu)? (la ruta|el plan)( de vuelo| del plan)?( por favor)?", t):
        return True
    return None
