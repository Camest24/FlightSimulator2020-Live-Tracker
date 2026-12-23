# ----------------------------------------------------------------------------
# Detector de fases del vuelo (Etapa B del plan de cabina: anuncios por fase)
# ----------------------------------------------------------------------------
# Lógica pura: recibe muestras de `state` (lo que la app YA lee del sim) y devuelve
# eventos. No le pide nada al simulador (Regla 0: cero impacto en los FPS) y no sabe de
# hilos ni de Flask; eso lo pone server/cabina.py.
#
# Fases, en orden: puerta → rodaje_salida → despegue → ascenso → crucero → descenso →
# aproximacion → aterrizaje → rodaje_llegada → llegada. Solo se avanza (histéresis): un
# bache en crucero que da -600 fpm un momento no es "descenso". Las excepciones son el
# motor y al aire (aproximación → ascenso) y un vuelo nuevo después de la llegada.
#
# Los umbrales de tiempo (T_*) son en segundos de SIM: `paso` recibe la hora de la PC y la
# convierte con el sim rate. Antes eran de la PC y a 16x todo llegaba tarde o no llegaba:
# 40 s "nivelado" para el crucero eran 10 min de sim, y el rodaje (90 s de sim = 6 s
# reales) no alcanzaba a contarse, así que no sonaban ni la seguridad ni el despegue.
# Lo único en hora de la PC es el chequeo de teletransporte (distancia por segundo real).

import math

FASES = ["puerta", "rodaje_salida", "despegue", "ascenso", "crucero", "descenso",
         "aproximacion", "aterrizaje", "rodaje_llegada", "llegada"]

# Umbrales (ajustables con un vuelo real; ver tools/fase0/HALLAZGOS-FASE0.md)
GS_QUIETO = 2.0           # kt: por debajo, el avión está parado
GS_CARRERA = 40.0         # kt en tierra: ya no es rodaje, es la carrera de despegue
VS_ASCENSO = 300.0        # fpm
VS_NIVELADO = 250.0       # |vs| por debajo = nivelado
VS_DESCENSO = -500.0
T_CRUCERO = 40.0          # s nivelado (y alto) para dar el crucero
T_DESCENSO = 20.0         # s bajando para dar el descenso
AGL_APROX = 4000.0        # ft sobre el suelo: empieza la aproximación
AGL_MIN_CRUCERO = 2500.0  # nivelado más bajo que esto es un circuito, no un crucero
GS_REDESPEGUE = 80.0      # kt sobre la pista tras aterrizar: va a despegar otra vez, no rodando
T_REBOTE = 12.0           # s en el aire tras tocar que todavía cuentan como rebote
T_LLEGADA = 20.0          # s quieto después de aterrizar = en la puerta
T_SALIR_PUERTA = 8.0      # s rodando antes de dar el rodaje (un empujoncito no cuenta)
T_VUELTA_PUERTA = 180.0   # s en la llegada: pasa a ser la puerta del vuelo siguiente
SALTO_NM = 8.0            # salto de posición entre dos muestras = teletransporte
ALT_10K = 10000.0
# "Ya pueden quitarse el cinturón": 10.000 ft Y 4000 ft sobre el suelo. Solo con los
# 10.000 ft, saliendo de Rionegro (7000 ft) o Bogotá (8400) sonaba al minuto de despegar.
AGL_CINTURONES = 4000.0


def _num(v, defecto=None):
    try:
        if v is None or v == "":
            return defecto
        f = float(v)
        return f if math.isfinite(f) else defecto
    except (TypeError, ValueError):
        return defecto


def _bool(v):
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "si", "sí")
    return bool(v)


def _bool_opt(v):
    """Booleano opcional: conserva None cuando la telemetría no expone el flag."""
    if v is None:
        return None
    return _bool(v)


def _dist_nm(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 3440.065 * math.asin(min(1.0, math.sqrt(h)))


class DetectorFases:
    """Llamar `paso(muestra, t)` ~1 vez por segundo. Devuelve una lista de eventos
    (dicts con "evento" y datos). Eventos: "fase" (cambio de fase, con "fase" y
    "silencioso" si se dedujo sin verlo pasar), "10k_subiendo", "10k_bajando",
    "motor_y_al_aire", "toque" (con "fpm") y "rebote"."""

    def __init__(self):
        self.reiniciar()

    def reiniciar(self):
        self.fase = None
        self.desde = None          # t en que empezó la fase actual
        self.cond_desde = None     # t en que empezó a cumplirse la condición pendiente
        self.cond = None           # qué condición se está cronometrando
        self.max_alt = None
        self.subio_10k = False
        self.bajo_10k = False
        self.ultimo_pos = None
        self.ultimo_t = None
        self.toque_t = None
        self.armado_al_aire = False   # el motor y al aire se mira solo después de verlo bajar
        self.vuelos = 0            # vuelos completos vistos desde que arrancó
        self.sigue_rodando = False  # ya hubo llegada y volvió a rodar enseguida
        self.t_sim = 0.0           # reloj de sim propio (segundos de PC × sim rate)
        self.t_real = None

    # (lat, lon) -> ¿está sobre una pista? La pone server/cabina.py (con las pistas de
    # OurAirports); sin ella nunca se cree estar en la pista. Se llama solo al deducir.
    en_pista = None

    # -- utilidades --
    def _a(self, fase, t, eventos, silencioso=False, **extra):
        if fase == "aproximacion":
            self.armado_al_aire = False
        self.fase = fase
        self.desde = t
        self.cond = self.cond_desde = None
        ev = {"evento": "fase", "fase": fase, "t": t}
        if silencioso:
            ev["silencioso"] = True
        ev.update(extra)
        eventos.append(ev)

    def _sostenido(self, nombre, cumple, t, segundos):
        """¿`cumple` lleva `segundos` seguidos? Cronometra una condición por nombre."""
        if not cumple:
            if self.cond == nombre:
                self.cond = self.cond_desde = None
            return False
        if self.cond != nombre:
            self.cond, self.cond_desde = nombre, t
        return t - self.cond_desde >= segundos

    def _deducir(self, m, t, eventos):
        """Primera muestra (o tras un teletransporte): se ubica sin anunciar nada."""
        self.max_alt = m["alt"]
        self.subio_10k = m["alt"] >= ALT_10K and not m["en_tierra"]
        self.bajo_10k = False
        if m["en_tierra"] and self.en_pista and self.en_pista(m["lat"], m["lon"]):
            # Vuelo empezado en la pista (detenido o ya rodando/acelerando): no hay embarque
            # ni seguridad; si ya va en carrera (>= GS_CARRERA), entra directo en despegue.
            fase_pista = "despegue" if m["gs"] >= GS_CARRERA else "rodaje_salida"
            self._a(fase_pista, t, eventos, silencioso=True, en_pista=True)
            return
        if m["en_tierra"]:
            fase = "puerta" if m["gs"] < GS_QUIETO else "rodaje_salida"
        elif m["vs"] > VS_ASCENSO:
            fase = "ascenso"
        elif m["vs"] < VS_DESCENSO:
            fase = "aproximacion" if m["agl"] < AGL_APROX else "descenso"
        else:
            fase = "crucero" if m["agl"] >= AGL_MIN_CRUCERO else "aproximacion"
        self._a(fase, t, eventos, silencioso=True)

    # -- entrada principal --
    def paso(self, muestra, t):
        eventos = []
        lat, lon = _num(muestra.get("lat")), _num(muestra.get("lon"))
        if lat is None or lon is None or _bool(muestra.get("pausado")):
            # Menú, pantalla de carga o pausa: no cuenta. La hora sí corre: si no, tras un rato
            # en el menú aparecer en otro aeropuerto parecía haber volado hasta allá.
            if self.ultimo_t is not None:
                self.ultimo_t = t
            return eventos
        alt = _num(muestra.get("alt"), 0.0)
        m = {
            "alt": alt,
            "agl": _num(muestra.get("agl"), alt),
            "gs": _num(muestra.get("gs"), 0.0),
            "vs": _num(muestra.get("vs"), 0.0),
            "en_tierra": _bool(muestra.get("on_ground")),
            "parking_brake": _bool_opt(muestra.get("parking_brake") if "parking_brake" in muestra else muestra.get("freno_parqueo")),
            "en_pista_flag": _bool(muestra.get("en_pista")),
            "lat": lat, "lon": lon,
        }

        # Teletransporte (o "Volar ahora" en otro lado): saltó más de lo que se puede volar
        if self.ultimo_pos is not None and self.fase is not None:
            d = _dist_nm(self.ultimo_pos, (lat, lon))
            dt = max(1.0, t - self.ultimo_t)
            rate = max(1.0, _num(muestra.get("sim_rate"), 1.0))
            if d > SALTO_NM and d > dt * rate * 0.35:   # 0.35 NM/s ≈ 1260 kt
                eventos.append({"evento": "salto", "nm": round(d, 1), "t": t})
                self.fase = None
        self.ultimo_pos, self.ultimo_t = (lat, lon), t

        # De acá en adelante, `t` es el reloj de sim (ver la cabecera)
        if self.t_real is not None:
            rate = max(1.0, _num(muestra.get("sim_rate"), 1.0))
            self.t_sim += min(5.0, max(0.0, t - self.t_real)) * rate
        self.t_real = t
        t = self.t_sim

        if self.fase is None:
            self._deducir(m, t, eventos)
            return eventos

        if not m["en_tierra"]:
            self.max_alt = max(self.max_alt or 0.0, m["alt"])
        f = self.fase

        if f == "puerta":
            if m["en_tierra"] and self._sostenido("rueda", m["gs"] >= GS_QUIETO, t, T_SALIR_PUERTA):
                self._a("rodaje_salida", t, eventos)
            elif not m["en_tierra"]:
                self._deducir(m, t, eventos)
        elif f == "rodaje_salida":
            if m["en_tierra"] and m["gs"] >= GS_CARRERA:
                self._a("despegue", t, eventos)
            elif not m["en_tierra"]:
                self._a("despegue", t, eventos)
        elif f == "despegue":
            if not m["en_tierra"] and (m["agl"] > 50 or m["vs"] > VS_ASCENSO):
                self._a("ascenso", t, eventos)
            elif m["en_tierra"] and m["gs"] < 25:
                self._a("rodaje_salida", t, eventos, silencioso=True)   # despegue abortado
        elif f == "ascenso":
            self._en_el_aire(m, t, eventos)
            nivelado = abs(m["vs"]) < VS_NIVELADO and m["agl"] >= AGL_MIN_CRUCERO
            # Vuelo corto sin crucero: baja sin haberse nivelado nunca
            bajando = m["vs"] < VS_DESCENSO and m["alt"] < (self.max_alt or 0) - 1500
            if self.fase != "ascenso":
                pass
            elif self._sostenido("nivelado", nivelado, t, T_CRUCERO):
                self._a("crucero", t, eventos)
            elif self._sostenido("bajando", bajando, t, T_DESCENSO):
                self._a("descenso", t, eventos)
        elif f == "crucero":
            self._en_el_aire(m, t, eventos)
            if self.fase == "crucero" and self._sostenido("bajando", m["vs"] < VS_DESCENSO, t, T_DESCENSO):
                self._a("descenso", t, eventos)
        elif f == "descenso":
            self._en_el_aire(m, t, eventos)
            if self.fase == "descenso" and m["agl"] < AGL_APROX:
                self._a("aproximacion", t, eventos)
        elif f == "aproximacion":
            self._en_el_aire(m, t, eventos)
            if self.fase != "aproximacion" or m["en_tierra"]:
                pass
            elif m["vs"] < -200:
                self.armado_al_aire = True
            elif self.armado_al_aire and self._sostenido("al_aire", m["vs"] > 800 and m["agl"] > 200, t, 6):
                # Sigue en aproximación (el circuito nivelado no es un crucero) y no se
                # vuelve a mirar hasta que baje de nuevo.
                eventos.append({"evento": "motor_y_al_aire", "t": t})
                self.armado_al_aire = False
                self.cond = self.cond_desde = None
            elif m["agl"] > AGL_APROX + 3000 and self._sostenido("se_va", m["vs"] > VS_ASCENSO, t, 30):
                self._a("ascenso", t, eventos, silencioso=True)   # se fue a otro lado
        elif f == "aterrizaje":
            if not m["en_tierra"]:
                if self.toque_t is not None and t - self.toque_t < T_REBOTE:
                    if self.cond != "rebote":
                        eventos.append({"evento": "rebote", "t": t})
                        self.cond, self.cond_desde = "rebote", t
                elif m["vs"] > VS_ASCENSO:   # toque y despegue
                    self._a("ascenso", t, eventos, silencioso=True)
            elif m["gs"] < GS_CARRERA:
                self._a("rodaje_llegada", t, eventos)
        elif f == "rodaje_llegada":
            sobre_pista = m["en_pista_flag"] or bool(self.en_pista and self.en_pista(m["lat"], m["lon"]))
            parking_ok = (m["en_tierra"] and m["gs"] < GS_QUIETO and not sobre_pista
                          and m["parking_brake"] is not False)
            if self._sostenido("quieto", parking_ok, t, T_LLEGADA):
                if self.sigue_rodando:      # la llegada ya se anunció: solo se paró otra vez
                    self._a("llegada", t, eventos, silencioso=True, parking_confirmado=True)
                else:
                    self.vuelos += 1
                    self._a("llegada", t, eventos, parking_confirmado=True)
                self.sigue_rodando = False
            elif m["en_tierra"] and m["gs"] >= GS_REDESPEGUE and sobre_pista:
                # Con 40 kt en cualquier lado, rodar ligero hacia la puerta era "despegar": la
                # tripulación lo anunciaba y ya nunca había llegada ni desembarque (2026-12-22).
                # Re-aceleración a despegue tras tocar sin haber parqueado en puerta: tramo encadenado
                self.max_alt, self.subio_10k, self.bajo_10k = m["alt"], False, False
                self._a("despegue", t, eventos, tramo_encadenado=True)
            elif not m["en_tierra"]:
                self.max_alt, self.subio_10k, self.bajo_10k = m["alt"], False, False
                self._a("ascenso", t, eventos, tramo_encadenado=True)
        elif f == "llegada":
            rueda = m["en_tierra"] and self._sostenido("rueda", m["gs"] >= GS_QUIETO, t, T_SALIR_PUERTA)
            if rueda and t - self.desde < T_VUELTA_PUERTA:
                # Paró un momento en la calle de rodaje y sigue: todavía no estaba en la puerta
                self._a("rodaje_llegada", t, eventos, silencioso=True)
                self.sigue_rodando = True
            elif rueda:
                # Sale otra vez: vuelo nuevo desde esta puerta
                self.max_alt, self.subio_10k, self.bajo_10k = m["alt"], False, False
                self._a("rodaje_salida", t, eventos, nuevo_vuelo=True)
            elif not m["en_tierra"]:
                self._deducir(m, t, eventos)
            elif t - self.desde >= T_VUELTA_PUERTA and m["gs"] < GS_QUIETO:
                # Escala larga: lo que sigue es embarcar el próximo vuelo
                self._a("puerta", t, eventos, silencioso=True)

        # Tocar tierra desde cualquier fase en el aire
        if self.fase in ("ascenso", "crucero", "descenso", "aproximacion") and m["en_tierra"]:
            self.toque_t = t
            self.sigue_rodando = False
            eventos.append({"evento": "toque", "fpm": muestra.get("toque_fpm"), "t": t})
            self._a("aterrizaje", t, eventos)
        return eventos

    def _en_el_aire(self, m, t, eventos):
        if not self.subio_10k and m["alt"] >= ALT_10K and m["agl"] >= AGL_CINTURONES and m["vs"] > 0:
            self.subio_10k = True
            eventos.append({"evento": "10k_subiendo", "t": t})
        if self.subio_10k and not self.bajo_10k and m["alt"] < ALT_10K and m["vs"] < 0 \
                and self.fase in ("descenso", "aproximacion", "crucero"):
            self.bajo_10k = True
            eventos.append({"evento": "10k_bajando", "t": t})
