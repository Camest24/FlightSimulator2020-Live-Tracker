"""Un avión de mentira que se porta como el juego en un mal día: los botones a veces se pierden, el panel contesta
tarde o vacío, hay turbulencia, el viento y la presión cambian de golpe, y el que vuela se despista con la velocidad.

Sabe hablar como las tres familias de `control.py` (Asobo, PMDG 737 y FlyByWire/Headwind). Lo usan
`test_piloto_malcriado.py` (pocas semillas, siempre las mismas) y `tools/volar_malcriado.py` (miles, y con cartas de verdad)."""
import math
import random

from server import piloto

D = math.radians


def mover(lat, lon, rumbo, nm):
    r = D(rumbo)
    return lat + nm / 60 * math.cos(r), lon + nm / 60 * math.sin(r) / math.cos(D(lat))


def giro(de, a):
    return (a - de + 540) % 360 - 180


class Malcriado:
    """`mal` de 0 (dócil) a 1 (un juego muy malo)."""

    def __init__(self, familia, lat, lon, alt, hdg, semilla=0, mal=.5, elev=0.0, meta=None, magvar=-6.0, ias=280.0):
        self.f, self.r, self.mal, self.elev, self.meta = familia, random.Random(semilla), mal, elev, meta or (lat, lon)
        r = self.r
        self.lat, self.lon, self.qnh_alt, self.hdg, self.ias, self.magvar = lat, lon, float(alt), hdg, ias, magvar
        self.vs, self.bank, self.t, self.rate, self.gs = 0.0, 0.0, 0.0, 1, 400.0
        # el panel
        self.ap, self.lado, self.alto = False, "", "ALT"        # modos: HDG | "" ; VS | FLC | CAP | ALT
        self.pan = {"alt": round(alt, -2), "rumbo": round(hdg - magvar) % 360, "vs": 0, "vel": 280}
        self.cap = None                                          # la altura que se está capturando
        self.cola, self.viejo, self.fotos = [], None, []
        # cómo es este avión y este día
        self.gana, self.banq_max = r.uniform(1, 3), r.uniform(23, 30)
        self.sube_fpm = r.uniform(1800, 6000)
        self.qnh, self.baro = 1013.25 + r.uniform(-18, 18) * mal, 1013.25
        self.baro_bien = r.random() > .25 * mal                  # ¿se acuerda de poner el altímetro bajando?
        self.aire = r.uniform(-.04, .08) * mal
        self.v0, self.vd, self.vg = r.uniform(0, 90) * mal, r.uniform(0, 360), r.uniform(-40, 40)
        self.rafaga, self.turb, self.salto_viento, self.salto_t = 0.0, 0.0, 0.0, 0.0
        self.lento = r.random() > .3 * mal                       # ¿frena cuando toca?
        self.pierde, self.vacio = .06 * mal, .05 * mal
        self.freno_pedido, self.enviados, self.perdidos, self.escritos = 999, 0, 0, []
        self.tierra = lambda la, lo: elev
        self.vista = None
        self.obs()

    # ---- lo que ve el altímetro ----
    @property
    def marca(self):
        return self.qnh_alt - (self.qnh - self.baro) * piloto.FT_POR_MB

    @property
    def real(self):
        return self.qnh_alt + self.aire * max(0.0, self.qnh_alt - self.elev)

    # ---- el mando que usa control.py ----
    def _dato(self, x):
        return None if self.r.random() < self.vacio else x if x is None else float(x)

    def leer(self, n):
        # lo que muestra el panel va un momento atrás
        p = self.fotos[0] if self.fotos and self.r.random() < .5 * self.mal else self._foto()
        if self.f == "std":
            return self._dato({"AUTOPILOT_MASTER": p["ap"], "AUTOPILOT_ALTITUDE_LOCK_VAR": p["alt"], "AUTOPILOT_HEADING_LOCK_DIR": p["rumbo"],
                               "AUTOPILOT_VERTICAL_HOLD_VAR": p["vs"], "AUTOPILOT_AIRSPEED_HOLD_VAR": p["vel"], "AUTOPILOT_VERTICAL_HOLD": p["alto"] == "VS",
                               "AUTOPILOT_FLIGHT_LEVEL_CHANGE": p["alto"] == "FLC", "AUTOPILOT_HEADING_LOCK": p["lado"] == "HDG"}.get(n))
        if self.f == "fbw":
            return self._dato({"L:A32NX_AUTOPILOT_ACTIVE": p["ap"], "L:A32NX_FCU_AFS_DISPLAY_ALT_VALUE": p["alt"],
                               "L:A32NX_FCU_AFS_DISPLAY_HDG_TRK_VALUE": p["rumbo"], "L:A32NX_FCU_AFS_DISPLAY_SPD_MACH_VALUE": p["vel"],
                               "L:A32NX_FCU_AFS_DISPLAY_VS_FPA_VALUE": p["vs"] if p["alto"] == "VS" else 0,
                               "L:A32NX_FMA_LATERAL_MODE": 10 if p["lado"] == "HDG" else 20, "PAYLOAD_STATION_COUNT": 16,
                               "L:A32NX_FMA_VERTICAL_MODE": {"VS": 14, "FLC": 12 if p["alt"] > self.marca else 13, "CAP": 11}.get(p["alto"], 10)}.get(n))
        return None

    def pmdg(self):
        if self.r.random() < self.vacio:
            return None
        p = self.fotos[0] if self.fotos and self.r.random() < .5 * self.mal else self._foto()
        return {"vel": p["vel"], "vel_apagada": 0, "rumbo": p["rumbo"] % 360, "alt": p["alt"], "vs": p["vs"], "vs_apagada": int(p["alto"] != "VS"),
                "lvl_chg": int(p["alto"] == "FLC"), "hdg_sel": int(p["lado"] == "HDG"), "vs_luz": int(p["alto"] == "VS"), "cmd_a": int(p["ap"]),
                "cmd_b": 0, "con_corriente": 1, "modelo": 5}

    def _foto(self):
        return dict(self.pan, ap=int(self.ap), lado=self.lado, alto=self.alto)

    def enviar(self, ev, x=0):
        self.enviados += 1
        if self.r.random() < self.pierde:
            self.perdidos += 1
            return True                                          # SimConnect dice que sí, y no pasó nada
        # Tarde, pero siempre en el orden en que se mandaron: SimConnect no los desordena
        cuando = max(self.t + self.r.uniform(.02, .2 + 1.2 * self.mal), self.cola[-1][0] if self.cola else 0)
        self.cola.append((cuando, ev, x))
        return True

    def cerrar(self):
        pass

    def _modo(self, m):
        """Los botones de modo prenden y apagan."""
        self.alto = "ALT" if self.alto == m else m
        if self.alto == "ALT":
            self.cap = self.marca                                # se queda nivelado donde va
        else:
            self.cap = None
            if m == "VS":
                self.pan["vs"] = int(round(self.vs / 100.0) * 100)

    def _llega(self, ev, x):
        p = self.pan
        if ev.startswith("#"):
            n = int(ev[1:]) - 69632
            if n in (391, 392, 395, 402, 1004) and x != 0x20000000:
                return
            if n == 391:
                self._modo("FLC")
            elif n == 392:
                self.lado = "" if self.lado == "HDG" else "HDG"
            elif n == 395:
                self._modo("VS")
            elif n == 402:
                self.ap = not self.ap
            elif n == 1004:
                self.ap = False
            elif n == 14506:
                if self.alto == "VS":                            # con la ventanita apagada no hay qué girar
                    p["vs"] = x - 10000
            else:
                p[{14504: "rumbo", 14505: "alt", 14502: "vel"}[n]] = x
        elif ev.startswith("A32NX.FCU_"):
            ev = ev[10:]
            if ev.endswith("_SET"):
                k = {"ALT": "alt", "HDG": "rumbo", "SPD": "vel", "VS": "vs"}[ev[:-4]]
                if k != "vs" or self.alto == "VS":
                    p[k] = x
            elif ev == "AP_1_PUSH":
                self.ap = not self.ap
            elif ev == "AP_DISCONNECT_PUSH":
                self.ap = False
            elif ev == "HDG_PULL":
                self.lado = "HDG"
            elif ev == "VS_PULL" and self.alto != "VS":
                self._modo("VS")
            elif ev == "ALT_PULL" and abs(p["alt"] - self.marca) > 250 and self.alto != "FLC":
                self._modo("FLC")
        else:
            if ev in ("AUTOPILOT_ON", "AUTOPILOT_OFF"):
                self.ap = ev.endswith("ON")
            elif ev == "AP_PANEL_HEADING_ON":
                self.lado = "HDG"
            elif ev == "AP_VS_HOLD":
                self._modo("VS")
            elif ev == "FLIGHT_LEVEL_CHANGE":
                self._modo("FLC")
            else:
                p[{"AP_ALT_VAR_SET_ENGLISH": "alt", "HEADING_BUG_SET": "rumbo", "AP_VS_VAR_SET_ENGLISH": "vs", "AP_SPD_VAR_SET": "vel"}[ev]] = x

    # ---- volar ----
    def volar(self, dt=.25):
        r, m = self.r, self.mal
        self.t += dt / self.rate
        while self.cola and self.cola[0][0] <= self.t:
            _, ev, x = self.cola.pop(0)
            self._llega(ev, x)
        # el que vuela y el mando de gases
        falta, sobre = piloto._nm((self.lat, self.lon), self.meta), self.marca - self.elev
        if self.marca > 26000:
            quiere = 285
        elif self.marca > 10500:
            quiere = 290
        else:
            quiere = 250
        if self.lento and falta < 60:
            quiere = min(quiere, 250 if falta < 40 else 290, 210 if falta < 22 else 290, 180 if falta < 14 else 290, 160 if falta < 8 else 290)
        elif sobre < 4000 and self.alto == "VS" and self.vs < 0:
            quiere = 200
        quiere = min(quiere, self.freno_pedido)
        if self.vs > 300 and self.alto == "VS":                  # subiendo con ritmo fijo manda el motor
            puede = self.sube_fpm * (1 - self.marca / 48000.0)
            self.ias += (-.4 if self.vs > puede else .5 if self.ias < quiere else 0) * dt
        else:
            self.ias += max(-1.0, min(1.0, quiere - self.ias)) * dt
        self.pan["vel"] = int(quiere)
        # a los lados
        if self.ap and self.lado == "HDG":
            dif = giro(self.hdg, self.pan["rumbo"] + self.magvar)
            obj = max(-self.banq_max, min(self.banq_max, dif * self.gana))
        else:
            obj = 0.0
        self.bank += max(-4 * dt, min(4 * dt, obj - self.bank))
        tas = self.ias * (1 + .0175 * self.qnh_alt / 1000)
        self.hdg = (self.hdg + (1091 * math.tan(D(self.bank)) / tas + r.gauss(0, .15) * m) * dt) % 360
        # arriba y abajo
        marca, obj, tasa = self.marca, 0.0, 120.0
        if self.ap:
            f = self.pan["alt"] - marca
            if self.alto in ("VS", "FLC"):
                sube = max(300.0, self.sube_fpm * (1 - marca / 48000.0))
                obj = self.pan["vs"] if self.alto == "VS" else (min(sube, max(0.0, (self.ias - quiere + 15) / 15) * sube) if f > 0 else -2300.0)
                if self.alto == "VS" and obj > sube * 1.3:
                    obj = sube * 1.3
                if abs(f) < max(80, abs(self.vs) / 60 * 7) and self.vs * f >= 0 and obj * f > 0:
                    self.alto, self.cap = "CAP", self.pan["alt"]
            if self.alto in ("CAP", "ALT"):
                f = (self.cap if self.cap is not None else marca) - marca
                obj, tasa = max(-3000.0, min(3000.0, f * 60 / 7)), 250.0
                if self.alto == "CAP" and abs(f) < 30:
                    self.alto = "ALT"
        self.vs += max(-tasa * dt, min(tasa * dt, obj - self.vs))
        self.turb = max(0.0, min(1.0, self.turb + r.gauss(0, .02) * dt)) if m else 0.0
        self.rafaga += (r.gauss(0, 900) * self.turb * m - self.rafaga) * .3
        self.qnh_alt += (self.vs + self.rafaga) / 60 * dt / (1 + self.aire)
        # la presión salta (le pasa al clima en vivo) y el piloto pone el altímetro cuando se acuerda
        if m and r.random() < .0002 * dt * m:
            self.qnh += r.choice((-1, 1)) * r.uniform(2, 8)
            self.salto_viento = r.uniform(-50, 50)
        if self.vs < -300 and marca < 17000 and self.baro_bien and falta < 90:
            self.baro = self.qnh
        elif marca > 18500 and self.vs > 300:
            self.baro = 1013.25
        # el viento: más fuerte arriba y girado
        self.salto_t += (self.salto_viento - self.salto_t) * .05
        w = self.v0 * min(1.0, .25 + self.qnh_alt / 30000.0)
        de = self.vd + self.vg * self.qnh_alt / 30000.0 + self.salto_t
        self.wv, self.wd = w, de % 360
        vx = tas * math.sin(D(self.hdg)) - w * math.sin(D(de))
        vy = tas * math.cos(D(self.hdg)) - w * math.cos(D(de))
        self.gs, self.track = math.hypot(vx, vy), math.degrees(math.atan2(vx, vy)) % 360
        self.lat, self.lon = mover(self.lat, self.lon, self.track, self.gs / 3600 * dt)
        self.fotos.append(self._foto())
        self.fotos = self.fotos[-4:]

    # ---- lo que ve la app: una lectura cada medio segundo, con huecos ----
    def obs(self):
        r = self.r
        if not hasattr(self, "wv"):
            self.wv, self.wd, self.track = 0.0, 0.0, self.hdg
        titulo = {"std": "Asobo A320neo", "fbw": "Headwind A330-900neo", "737": "PMDG 737-800 Copa"}[self.f]
        h = {"connected": True, "sin_posicion": False, "pausado": False, "lat": self.lat, "lon": self.lon, "alt": self.marca, "alt_real": self.real,
             "agl": self.real - self.tierra(self.lat, self.lon), "gs": self.gs, "vs": self.vs + self.rafaga, "ias": self.ias, "qnh_mb": self.qnh, "baro_mb": self.baro,
             "on_ground": False, "magvar": self.magvar, "wind_kt": self.wv, "wind_dir": self.wd, "sim_rate": self.rate, "aircraft": titulo,
             "ac_icao": {"std": "A20N", "fbw": "A339", "737": "B738"}[self.f], "heading": self.hdg, "bank": self.bank + r.gauss(0, 2) * self.turb * self.mal}
        for k in ("alt", "alt_real", "gs", "vs", "ias", "qnh_mb", "baro_mb", "magvar", "sim_rate", "heading", "bank", "on_ground"):
            if r.random() < .01 * self.mal:
                h[k] = None                                      # el juego tardó y esa lectura llegó vacía
        self.vista = h
        return h


def volar(av, puntos, crucero, elev, margen=5.0, final=300.0, tope_s=9000, pagina=True, cada=None, hechos=()):
    """Un vuelo entero, hasta que entrega el avión. Devuelve (Seguidor, dichos, pasos)."""
    s = piloto.Seguidor(piloto.limpiar(puntos), crucero, av.obs(), av, hechos)
    s.g.p[-1]["elev"], s.g.margen, s.g.final = elev, margen, final
    dichos, pasos, t, prox, ver, queda = [], [], 0.0, 0.0, 0.0, list(s.g.p)
    while t < tope_s and not s.fin:
        if t >= ver:
            av.obs()
            ver = t + av.r.uniform(.25, .6)
        if t >= prox:
            i, x = s.g.i, s.paso(av.vista, t)
            if x:
                dichos.append((round(t), x))
                if "baja empinado" in x:
                    av.freno_pedido = int(x.split(" nudos")[0].split()[-1])
            pasos.append({"t": t, "lat": av.lat, "lon": av.lon, "marca": av.marca, "real": av.real, "qnh": av.qnh_alt, "vs": av.vs, "gs": av.gs, "bank": av.bank,
                          "a": s.g.meta["id"], "i": i, "pan": dict(av.pan), "alto": av.alto, "lado": av.lado, "hdg": av.hdg, "bajando": s.g.bajando,
                          "ias": av.ias, "puesto": {k: v[0] for k, v in s.puesto.items()}, "ap": av.ap})
            prox = t + 1.0 / max(1, min(4, av.rate)) + av.r.uniform(0, .05)
            # la página quita los puntos pasados y manda la ruta otra vez
            if pagina and not s.fin and any(piloto.clave(q) in s.g.hechos for q in queda[:-1]) and av.r.random() < .4:
                queda = [q for q in queda if piloto.clave(q) not in s.g.hechos]
                s.cambiar_ruta([dict(q) for q in queda], crucero, dict(av.vista, alt=av.marca, gs=av.gs))
        if cada:
            cada(t, av, s)
        av.volar(.25 * av.rate)
        t += .25
    return s, dichos, pasos


# ----------------------------------------------------------------------------
# Rutas inventadas y qué cuenta como un vuelo mal hecho
# ----------------------------------------------------------------------------
def ruta(r, elev, crucero):
    """(de dónde sale, puntos con altura como los manda la página, millas hasta la pista). Termina con base y final."""
    q, c, p = (r.uniform(-5, 45), r.uniform(-80, -60)), r.uniform(0, 360), []
    ini = q
    for _ in range(r.randint(2, 5)):
        q = mover(*q, c, r.uniform(20, 60))
        p.append(q)
        c += r.uniform(-60, 60)
    fin = c + r.uniform(-170, 170)
    pista = mover(*mover(*q, c, r.uniform(18, 35)), fin, r.uniform(10, 18))
    f20, f10 = mover(*pista, fin + 180, 10.8), mover(*pista, fin + 180, 5.4)
    lado = giro(piloto._rumbo(q, f20), fin)
    if abs(lado) > 70:
        p.append(mover(*f20, fin + (-90 if lado > 0 else 90), r.uniform(5, 8)))
    p += [f20, f10, pista]
    falta = [0.0]
    for a, b in zip(p[-2::-1], p[:0:-1]):
        falta.insert(0, falta[0] + piloto._nm(a, b))
    pts = []
    for i, (x, d) in enumerate(zip(p[:-1], falta)):
        ft = round(min(crucero, elev + d * 300))
        pts.append({"id": "P%d" % i, "lat": x[0], "lon": x[1], "ft": ft, "baja": d < falta[0] / 2 and ft < crucero})
    pts.append({"id": "PISTA", "lat": pista[0], "lon": pista[1], "ft": None})
    return ini, pts, falta[0] + piloto._nm(ini, p[0])


def vuelo(k, mal, familia=None):
    """El vuelo número `k`: siempre el mismo. (avión, Seguidor, dichos, pasos, lo que salió mal)."""
    r = random.Random(k)
    elev, crucero = r.choice([0, 20, 400, 3000, 7000]), r.choice([15000, 24000, 33000, 37000])
    ini, pts, dist = ruta(r, elev, crucero)
    alt = elev + 1500 if r.random() < .5 else crucero
    if alt == crucero and dist < (crucero - elev) / 300 + 15:
        alt = min(crucero, round(elev + max(1500, (dist - 30) * 150), -2))
    p0, pista = (pts[0]["lat"], pts[0]["lon"]), (pts[-1]["lat"], pts[-1]["lon"])
    av = Malcriado(familia or ("std", "737", "fbw")[k % 3], *ini, alt, piloto._rumbo(ini, p0), semilla=k, mal=mal, elev=elev, meta=pista,
                   magvar=r.uniform(-15, 15), ias=210 if alt < elev + 2000 else 280)
    av.rate = r.choice([1, 1, 1, 2, 4])
    s, dichos, pasos = volar(av, pts, float(crucero), float(elev))
    return av, s, dichos, pasos, juzgar(av, s, dichos, pasos, pts, elev)


def juzgar(av, s, dichos, pasos, pts, elev, final=300.0):
    mal, d = [], [x for _, x in dichos]
    como = " x%d %s" % (av.rate, "frena" if av.lento else "sin frenar")
    if not s.fin:
        mal.append("no terminó")
    elif "La pista está al frente" not in d[-1]:
        mal.append("fin: " + d[-1][:30])
    mal += ["falso: " + x[:50] for x in d[:-1] if any(k in x for k in ("Moviste", "Cambiaste", "Paraste", "no me toma", "no lo hace"))]
    u, a, b = pasos[-1], (pts[-2]["lat"], pts[-2]["lon"]), (pts[-1]["lat"], pts[-1]["lon"])
    sobra = u["real"] - elev - (50 + piloto.NM_SUELTA * final)
    if abs(sobra) > 400:
        mal.append(("entrega alto" if sobra > 0 else "entrega bajo") + como)
    if abs(piloto._tramo(a, b, (u["lat"], u["lon"]))[1]) > .5:
        mal.append("entrega de lado" + como)
    if min(p["real"] for p in pasos) - elev < 600:
        mal.append("bajísimo")
    return mal
