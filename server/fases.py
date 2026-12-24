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
# En hora de la PC van el chequeo de teletransporte (distancia por segundo real) y los mínimos
# T_REAL_*: a x4, 20 s de sim son 5 de verdad, y en ese rato casi cualquier cosa parecía una fase
# nueva (parar en un cruce era "llegamos a la puerta"; revisión del 2026-12-24).

import math

FASES = ["puerta", "rodaje_salida", "despegue", "ascenso", "crucero", "descenso",
         "aproximacion", "aterrizaje", "rodaje_llegada", "llegada"]

# Umbrales (ajustables con un vuelo real; ver tools/fase0/HALLAZGOS-FASE0.md)
GS_QUIETO = 2.0           # kt: por debajo, el avión está parado
GS_CARRERA = 40.0         # kt en tierra: ya no es rodaje, es la carrera de despegue
VS_ASCENSO = 300.0        # fpm
VS_NIVELADO = 250.0       # |vs| por debajo = nivelado
VS_DESCENSO = -500.0
T_CRUCERO = 40.0          # s nivelado, a la altura del plan o alto de verdad, para dar el crucero
T_CRUCERO_BAJO = 180.0    # s nivelado más abajo: en la subida uno se queda un par de minutos en 12.000
T_REAL_CRUCERO = 5.0
T_REAL_CRUCERO_BAJO = 45.0
ALT_DE_CRUCERO = 18000.0  # ft: sin plan, nivelado más arriba que esto ya es el crucero
MARGEN_CRUCERO = 1500.0   # ft por debajo de lo planeado que todavía cuentan
SUBE_DE_NUEVO = 6000.0    # ft sobre el nivel anunciado: aquello era una parada, no el crucero
SUBE_DE_UN_BAJO = 3000.0  # lo mismo, si se anunció por debajo de lo planeado
T_NIVEL = 60.0            # s nivelado para que esa sea la altura desde la que se mide cuánto bajó
T_DESCENSO = 20.0         # s bajando para dar el descenso
T_REAL_DESCENSO = 4.0
PIES_DESCENSO = 1000.0    # ft perdidos: un bajón más corto no es el descenso
PIES_DESCENSO_BAJO = 500.0      # con un crucero bajito no hay tanto que perder antes de la aproximación
VS_BAJA_SUAVE = -250.0    # bajando así de suave también es el descenso, cuando ya perdió el doble de altura
PIES_BAJA_IGUAL = 8000.0  # lejos del destino, bajar menos que esto es cambiar de nivel
PIES_OTRO_NIVEL = 5000.0  # sin saber el destino: hasta aquí, nivelarse otra vez es seguir en crucero
T_VUELVE_CRUCERO = 120.0  # s nivelado otra vez para volver al crucero sin decir nada
T_REAL_VUELVE = 30.0
AGL_APROX = 4000.0        # ft sobre el suelo: empieza la aproximación
AGL_MIN_CRUCERO = 2500.0  # nivelado más bajo que esto es un circuito, no un crucero
GS_REDESPEGUE = 80.0      # kt sobre la pista tras aterrizar: va a despegar otra vez, no rodando
T_REBOTE = 12.0           # s en el aire tras tocar que todavía cuentan como rebote
T_LLEGADA = 20.0          # s quieto en la puerta (motores apagados, freno o un puesto conocido)
T_REAL_LLEGADA = 8.0
T_LLEGADA_DUDA = 75.0     # s quieto donde no se sabe: puede estar esperando en un cruce o en una cola
T_REAL_LLEGADA_DUDA = 45.0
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
        self.t_pc = 0.0            # reloj de la PC propio: sin las pausas, para los mínimos T_REAL_*
        self.cond_pc = None        # como cond_desde, en ese reloj
        self.nivel = None          # ft del nivel de crucero: desde ahí se mide cuánto bajó
        self.nivel_desde = None    # t desde que está nivelado, para tomar un nivel nuevo
        self.crucero_bajo = False  # se dio el crucero por debajo de lo planeado: quizás solo paró
        self.motores_vistos = False     # muchos aviones no dicen nunca que los tienen prendidos
        self.llegada_segura = False     # se llegó a la puerta de verdad, no solo a quedarse quieto
        self.toque_viejo = None    # el último toque anotado que ya no es de este aterrizaje
        self.reboto = False        # el rebote de este aterrizaje ya se avisó

    # (lat, lon) -> ¿está sobre una pista? La pone server/cabina.py (con las pistas de
    # OurAirports); sin ella nunca se cree estar en la pista. Se llama solo al deducir.
    en_pista = None
    # (lat, lon) -> ¿está en un puesto de parqueo? También la pone server/cabina.py (con los del
    # propio juego, si está la base de Little Navmap). Se llama solo con el avión ya quieto.
    en_puesto = None

    # -- utilidades --
    def _a(self, fase, t, eventos, silencioso=False, **extra):
        if fase == "aproximacion":
            self.armado_al_aire = False
        self.fase = fase
        self.desde = t
        self.cond = self.cond_desde = self.cond_pc = None
        self.nivel_desde = None
        ev = {"evento": "fase", "fase": fase, "t": t}
        if silencioso:
            ev["silencioso"] = True
        ev.update(extra)
        eventos.append(ev)

    def _sostenido(self, nombre, cumple, t, segundos, reales=0.0):
        """¿`cumple` lleva `segundos` de sim (y `reales` de la PC) seguidos? Cronometra una condición por nombre."""
        if not cumple:
            if self.cond == nombre:
                self.cond = self.cond_desde = self.cond_pc = None
            return False
        if self.cond != nombre:
            self.cond, self.cond_desde, self.cond_pc = nombre, t, self.t_pc
        return t - self.cond_desde >= segundos and self.t_pc - (self.cond_pc or 0.0) >= reales

    @staticmethod
    def _lejos(m):
        """¿Falta demasiado para que esto sea el descenso? Se baja a 3 NM por cada mil pies; con más de
        una vez y media eso por delante, es otro nivel. Sin saber el destino, nunca."""
        if m["nm_destino"] is None:
            return False
        return m["nm_destino"] > max(0.0, m["alt"] - m["elev_destino"]) / 1000.0 * 4.8 + 30.0

    def _baja(self, m, t):
        """¿Empezó el descenso? No basta con la vertical: a x4 un bajón de seis segundos ya lo era."""
        perdido = (self.nivel or m["alt"]) - m["alt"]
        pies = PIES_DESCENSO_BAJO if m["agl"] < AGL_APROX + 2000 else PIES_DESCENSO
        pies = PIES_BAJA_IGUAL if self._lejos(m) else pies
        bajando = self._sostenido("bajando", m["vs"] < VS_DESCENSO, t, T_DESCENSO, T_REAL_DESCENSO)
        return perdido >= pies and (bajando or (m["vs"] < VS_BAJA_SUAVE and perdido >= 2 * pies))

    def _alto(self, m):
        """¿Esta altura ya es la de este vuelo?"""
        previsto = m["crucero_previsto"]
        return m["alt"] >= (previsto - MARGEN_CRUCERO if previsto else ALT_DE_CRUCERO)

    def _en_la_puerta(self, m):
        """Quieto, ¿y además es la puerta? Que el freno o los motores no digan nada no significa que no."""
        return bool(m["parking_brake"] or (self.motores_vistos and m["motores"] == 0)
                    or (self.en_puesto and self.en_puesto(m["lat"], m["lon"])))

    def _deducir(self, m, t, eventos):
        """Primera muestra (o tras un teletransporte): se ubica sin anunciar nada."""
        self.max_alt = self.nivel = m["alt"]
        self.crucero_bajo = False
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
            # Lo que server/cabina.py sabe del viaje; sin eso el detector se las arregla
            "motores": _num(muestra.get("motores")),
            "crucero_previsto": _num(muestra.get("crucero_previsto")),
            "nm_destino": _num(muestra.get("nm_destino")),
            "elev_destino": _num(muestra.get("elev_destino"), 0.0),
            # Los rebotes que contó la telemetría y de qué toque son (None: nadie los cuenta)
            "rebotes": _num(muestra.get("rebotes")),
            "toque_id": muestra.get("toque_id"),
        }
        if m["motores"]:
            self.motores_vistos = True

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
            paso = min(5.0, max(0.0, t - self.t_real))
            self.t_sim += paso * rate
            self.t_pc += paso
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
            alto = self._alto(m)
            if self.fase != "ascenso":
                pass
            elif self._sostenido("nivelado", nivelado, t, *((T_CRUCERO, T_REAL_CRUCERO) if alto
                                                            else (T_CRUCERO_BAJO, T_REAL_CRUCERO_BAJO))):
                self.nivel, self.crucero_bajo = m["alt"], not alto
                self._a("crucero", t, eventos)
            elif self._sostenido("bajando", bajando, t, T_DESCENSO, T_REAL_DESCENSO):
                self.nivel = self.max_alt
                self._a("descenso", t, eventos)
        elif f == "crucero":
            self._en_el_aire(m, t, eventos)
            if self.nivel is None:            # el vuelo se guardó con una versión que no lo anotaba
                self.nivel = self.max_alt
            subio = m["alt"] - self.nivel
            if abs(m["vs"]) >= VS_NIVELADO:
                self.nivel_desde = None
            elif self.nivel_desde is None:
                self.nivel_desde = t
            elif t - self.nivel_desde >= T_NIVEL and (subio < SUBE_DE_UN_BAJO or self._alto(m)):
                self.nivel = m["alt"]         # otro nivel de crucero: con el combustible gastado se sube
            if self._baja(m, t):
                self._a("descenso", t, eventos)
            elif m["vs"] > VS_ASCENSO and subio >= (SUBE_DE_UN_BAJO if self.crucero_bajo else SUBE_DE_NUEVO):
                # Aquello era una parada en la subida: el crucero de verdad se anuncia al llegar
                self._a("ascenso", t, eventos, silencioso=True)
        elif f == "descenso":
            self._en_el_aire(m, t, eventos)
            perdido = (self.nivel or m["alt"]) - m["alt"]
            sigue_alto = m["agl"] >= AGL_APROX + 2000 and (
                self._lejos(m) or (m["nm_destino"] is None and perdido <= PIES_OTRO_NIVEL))
            if m["agl"] < AGL_APROX:
                self._a("aproximacion", t, eventos)
            elif self._sostenido("otra_vez_nivelado", sigue_alto and abs(m["vs"]) < VS_NIVELADO, t,
                                 T_VUELVE_CRUCERO, T_REAL_VUELVE):
                # Solo cambió de nivel: sigue el crucero, y el descenso se anuncia cuando sea
                self.nivel = m["alt"]
                self._a("crucero", t, eventos, silencioso=True)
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
                self.cond = self.cond_desde = self.cond_pc = None
            elif m["agl"] > AGL_APROX + 3000 and self._sostenido("se_va", m["vs"] > VS_ASCENSO, t, 30):
                self._a("ascenso", t, eventos, silencioso=True)   # se fue a otro lado
        elif f == "aterrizaje":
            if not m["en_tierra"]:
                if self.toque_t is not None and t - self.toque_t < T_REBOTE:
                    # Si la telemetría los cuenta, el rebote es cuando vuelve a tocar: así tocar
                    # y despegar otra vez no es uno
                    if m["rebotes"] is None:
                        self._reboto(t, eventos)
                elif m["vs"] > VS_ASCENSO:   # toque y despegue
                    self._a("ascenso", t, eventos, silencioso=True)
            elif m["gs"] < GS_CARRERA:
                self._a("rodaje_llegada", t, eventos)
        elif f == "rodaje_llegada":
            sobre_pista = m["en_pista_flag"] or bool(self.en_pista and self.en_pista(m["lat"], m["lon"]))
            parking_ok = (m["en_tierra"] and m["gs"] < GS_QUIETO and not sobre_pista
                          and m["parking_brake"] is not False)
            quieto = self._sostenido("quieto", parking_ok, t, T_LLEGADA, T_REAL_LLEGADA)
            segura = quieto and self._en_la_puerta(m)
            if segura or (quieto and self._sostenido("quieto", True, t, T_LLEGADA_DUDA, T_REAL_LLEGADA_DUDA)):
                if self.sigue_rodando and self.llegada_segura:      # ya se anunció en la puerta: solo se acomodó
                    self._a("llegada", t, eventos, silencioso=True, parking_confirmado=True)
                else:
                    if not self.sigue_rodando:
                        self.vuelos += 1
                    self._a("llegada", t, eventos, parking_confirmado=True)
                    self.llegada_segura = segura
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
                # Paró un buen rato en la calle de rodaje y sigue: todavía no estaba en la puerta. Lo que
                # se hizo por la llegada se deshace (la gente ya se estaba bajando) y se anuncia al llegar.
                self._a("rodaje_llegada", t, eventos, silencioso=True,
                        **({} if self.llegada_segura else {"llegada_falsa": True}))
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
            self.sigue_rodando = self.llegada_segura = self.reboto = False
            eventos.append({"evento": "toque", "fpm": muestra.get("toque_fpm"), "t": t})
            self._a("aterrizaje", t, eventos)
        # El rebote que cabe entre dos miradas: a x4 uno de 3,5 s dura menos de un segundo
        if not m["en_tierra"] and m["agl"] > 300:
            self.toque_viejo = m["toque_id"]
        elif self.fase in ("aterrizaje", "rodaje_llegada") and m["rebotes"] and m["toque_id"] != self.toque_viejo:
            self._reboto(t, eventos)
        return eventos

    def _reboto(self, t, eventos):
        if not self.reboto:
            self.reboto = True
            eventos.append({"evento": "rebote", "t": t})

    def _en_el_aire(self, m, t, eventos):
        if not self.subio_10k and m["alt"] >= ALT_10K and m["agl"] >= AGL_CINTURONES and m["vs"] > 0:
            self.subio_10k = True
            eventos.append({"evento": "10k_subiendo", "t": t})
        if self.subio_10k and not self.bajo_10k and m["alt"] < ALT_10K and m["vs"] < 0 \
                and self.fase in ("descenso", "aproximacion", "crucero"):
            self.bajo_10k = True
            eventos.append({"evento": "10k_bajando", "t": t})
