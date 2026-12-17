# ----------------------------------------------------------------------------
# Pasajeros: humor, puntaje y reseña (Etapa E del plan de cabina, el "extra")
# ----------------------------------------------------------------------------
# Lo que en FsPassengers eran los pasajeros que reaccionan a cómo vuelas. Lógica pura:
# recibe muestras de `state` y los eventos del detector de fases / del crucero vivo, y
# lleva tres cosas:
#
#   humor    0-100. Cada evento da un impulso y vuelve solo a la base con el tiempo.
#            Después de un susto quedan "nerviosos" un rato: lo malo pega más.
#   puntaje  arranca en 100 y suma/resta por categorías (aterrizaje, suavidad,
#            procedimientos, puntualidad). Nota D…S+ y estrellas al final.
#   comentarios  frases de los pasajeros (server/datos/pasajeros.json), con presupuesto
#            por hora para que no sea un loro.
#
# Regla 0: solo datos que la app ya lee (bank, vs, ias, gs, alt, agl, toque de pista).
# No hay G: el aterrizaje se juzga por los fpm (Plan B del plan de cabina).
#
# Modos: Chill (castiga la mitad), Estándar, Exigente (×1,5). Auto = Chill en aviones
# privados (sin cabina de aerolínea), Estándar en el resto. Con sim rate > 1 no cuentan
# los castigos chicos (inclinación, vs, velocidad): a 4x los números saltan.

import json
import math
import os
import random

PASAJEROS_FILE = os.path.join(os.path.dirname(__file__), "datos", "pasajeros.json")
with open(PASAJEROS_FILE, encoding="utf-8") as _f:
    FRASES = json.load(_f)
with open(os.path.join(os.path.dirname(__file__), "datos", "nombres.json"), encoding="utf-8") as _f:
    NOMBRES = json.load(_f)
MEZCLA_NOMBRES = 0.15        # parte de los pasajeros con nombres del otro idioma

MODOS = {"chill": 0.5, "estandar": 1.0, "exigente": 1.5}
NOMBRE_MODO = {"auto": "Auto", "chill": "Chill", "estandar": "Estándar", "exigente": "Exigente"}

HUMOR_BASE = 75.0
HUMOR_TAU = 300.0            # s de sim: en ~5 min se olvida la mitad de un impulso
NERVIOS_MIN = 10.0           # min de sim con nervios después de un susto
NERVIOS_FACTOR = 1.5
COMENTARIOS_HORA = 8         # presupuesto de comentarios por hora real
COMENTARIO_PAUSA = 60.0      # s reales mínimos entre dos comentarios (salvo los grandes)
COMENTARIO_MISMO = 300.0     # s reales antes de repetir la misma queja (una curva larga no es un loro)

# Aterrizaje: cortes en fpm (los de calificarAterrizaje() de la página). En un widebody
# un toque algo más firme es normal (no hay un fpm ideal universal): se corren 60 fpm.
CORTES_FPM = [(60, "muy_suave", +5), (240, "suave", 0), (400, "firme", -8), (600, "duro", -20),
              (math.inf, "muy_duro", -35)]
CORRIMIENTO_WIDEBODY = 60

ESTADOS = [(20, "Furiosos"), (40, "Molestos"), (55, "Inquietos"), (70, "Tranquilos"),
           (85, "Contentos"), (101, "Encantados")]

NOTAS = [(103, "S+"), (95, "S"), (88, "A"), (78, "B"), (65, "C"), (0, "D")]
T_ESPERA_FPM = 10.0          # s reales que se espera el fpm del toque (la app lo publica al rato)
# Cabina vista desde arriba (idea del usuario, por ahora solo la de un A320): 30 filas de
# 3+3. Cada vuelo llena entre OCUPACION de los asientos, y cada pasajero tiene su carácter
# (cuánto más nervioso o tranquilo que el promedio): su humor es el del grupo más eso. Los
# comentarios los dice alguien con asiento, y las quejas salen más de los nerviosos.
FILAS, LETRAS = 30, "ABCDEF"
OCUPACION = (0.72, 0.96)
CARACTER = 18                # ± puntos de humor de cada pasajero respecto del grupo
T_RODAJE_GRACIA = 20.0       # s de sim al empezar un rodaje: el frenado tras aterrizar no cuenta


def clase_aterrizaje(fpm, categoria=None):
    v = abs(fpm)
    if categoria == "widebody":
        v = max(0.0, v - CORRIMIENTO_WIDEBODY)
    for corte, nombre, puntos in CORTES_FPM:
        if v < corte:
            return nombre, puntos
    return CORTES_FPM[-1][1], CORTES_FPM[-1][2]


def estado_humor(h):
    for corte, nombre in ESTADOS:
        if h < corte:
            return nombre
    return ESTADOS[-1][1]


def estado_carga(puntaje):
    """Cómo llega la carga, del puntaje del vuelo (vuelos de carga, Fase 5)."""
    return ("Intacta" if puntaje >= 95 else "Bien, algún golpe" if puntaje >= 80
            else "Con daños menores" if puntaje >= 60 else "Dañada")


def nota(puntaje):
    for corte, n in NOTAS:
        if puntaje >= corte:
            return n
    return "D"


def _num(v, defecto=None):
    try:
        f = float(v)
        return f if math.isfinite(f) else defecto
    except (TypeError, ValueError):
        return defecto


class Pasajeros:
    def __init__(self):
        self.modo = "auto"
        self.reiniciar()

    def reiniciar(self, semilla=None):
        self._rng = random.Random(semilla)
        self.asientos = self._llenar()   # {"14C": carácter}
        self.nombres = {}                # {"14C": "María Gómez"}; se ponen al saber el idioma
        self.vuelo_n = getattr(self, "vuelo_n", 0) + 1   # la página rearma el mapa al cambiar
        self.humor = HUMOR_BASE
        self.humor_suma, self.humor_n = 0.0, 0   # para el promedio del vuelo
        self.nervios_hasta = None    # t_sim
        self.t_sim = 0.0
        self.ult_t = None
        self.puntos = []             # [(categoria, motivo, puntos)]
        self.enfriar = {}            # motivo -> t_sim hasta el que no se repite
        self.sostener = {}           # motivo -> t_sim desde el que se cumple
        self.comentarios = []        # [{id, texto, tono, t}]
        self.ultimo_id = 0
        self.ult_comentario_t = None
        self.comentarios_t = []      # t reales de los últimos comentarios (presupuesto)
        self.resena = None
        self.en_el_aire = False
        self.toco = False
        self.toque_t = None          # t real del toque mientras se espera su fpm
        self.vs_aire = None          # última vs en el aire (por si nunca llega el fpm)
        self.fase_desde = 0.0        # t_sim en que empezó la fase actual
        self.categoria = None
        self.sin_pasajeros = False
        self.carga = None
        self.idioma = "es"
        self._rot = {}
        self._ult_clave = {}         # clave -> t real del último comentario de ese tipo

    def _llenar(self, n=None):
        rng = self._rng
        todos = ["%d%s" % (f, l) for f in range(1, FILAS + 1) for l in LETRAS]
        n = int(len(todos) * rng.uniform(*OCUPACION)) if n is None else max(0, min(len(todos), n))
        return {a: rng.randint(-CARACTER, CARACTER) for a in sorted(rng.sample(todos, n), key=todos.index)}

    def _bautizar(self, idioma):
        """Nombre para cada pasajero (Fase 5), según el idioma de la aerolínea. Con la misma
        semilla, los mismos nombres; nunca dos iguales en un vuelo."""
        rng = random.Random(self._rng.random())
        otro = "en" if idioma == "es" else "es"
        usados = set()
        for a in self.asientos:
            lista = NOMBRES[otro if rng.random() < MEZCLA_NOMBRES else idioma]
            for _ in range(20):
                n = "%s %s" % (rng.choice(lista["nombres"]), rng.choice(lista["apellidos"]))
                if n not in usados:
                    break
            usados.add(n)
            self.nombres[a] = n

    def _quien(self, tono):
        """Qué asiento lo dice: las quejas, más los nerviosos; lo bueno, más los tranquilos."""
        if not self.asientos:
            return None
        lista = list(self.asientos.items())
        if tono == "mal":
            pesos = [CARACTER + 1 - c for _, c in lista]
        else:
            pesos = [CARACTER + 1 + c for _, c in lista]
        return self._rng.choices([a for a, _ in lista], weights=pesos)[0]

    # -- configuración --
    def modo_efectivo(self):
        if self.modo != "auto":
            return self.modo
        return "chill" if self.categoria == "privado" else "estandar"

    def factor(self):
        # Carga frágil (Fase 5): los golpes pesan más
        return MODOS[self.modo_efectivo()] * (1.5 if (self.carga or {}).get("fragil") else 1.0)

    # -- piezas --
    def _impulso(self, d):
        if d < 0 and self.nervios_hasta is not None and self.t_sim < self.nervios_hasta:
            d *= NERVIOS_FACTOR
        if d <= -10:
            self.nervios_hasta = self.t_sim + NERVIOS_MIN * 60
        self.humor = max(0.0, min(100.0, self.humor + d))

    def _puntos(self, categoria, motivo, p, enfriar_s=None):
        if enfriar_s is not None:
            if self.t_sim < self.enfriar.get(motivo, -1):
                return False
            self.enfriar[motivo] = self.t_sim + enfriar_s
        if p < 0:
            p = p * self.factor()
        self.puntos.append((categoria, motivo, round(p, 1)))
        return True

    def _sostenido(self, motivo, cumple, segundos):
        if not cumple:
            self.sostener.pop(motivo, None)
            return False
        desde = self.sostener.setdefault(motivo, self.t_sim)
        return self.t_sim - desde >= segundos

    def _comentar(self, clave, t, grande=False):
        if self.sin_pasajeros:
            return None
        frases = (FRASES.get(self.idioma) or FRASES["es"]).get(clave) or FRASES["es"].get(clave)
        if not frases:
            return None
        if not grande:
            self.comentarios_t = [x for x in self.comentarios_t if t - x < 3600]
            if len(self.comentarios_t) >= COMENTARIOS_HORA:
                return None
            if self.ult_comentario_t is not None and t - self.ult_comentario_t < COMENTARIO_PAUSA:
                return None
            if t - self._ult_clave.get(clave, -1e9) < COMENTARIO_MISMO:
                return None
        self._ult_clave[clave] = t
        n = self._rot.get(clave, 0)
        self._rot[clave] = n + 1
        self.ultimo_id += 1
        tono = "bien" if clave in FRASES.get("_buenas", []) else "mal"
        c = {"id": self.ultimo_id, "clave": clave, "texto": frases[n % len(frases)],
             "tono": tono, "t": t, "asiento": self._quien(tono)}
        c["nombre"] = self.nombres.get(c["asiento"])
        self.comentarios.append(c)
        del self.comentarios[:-20]
        self.ult_comentario_t = t
        self.comentarios_t.append(t)
        return c

    def decir(self, texto, tono, asiento):
        """Comentario directo de un pasajero (la respuesta a un dilema): sin presupuesto."""
        self.ultimo_id += 1
        c = {"id": self.ultimo_id, "clave": "dilema", "texto": texto, "tono": tono,
             "t": self.ult_t or 0.0, "asiento": asiento, "nombre": self.nombres.get(asiento)}
        self.comentarios.append(c)
        del self.comentarios[:-20]
        return c

    # -- entrada principal --
    def paso(self, muestra, t, fase, eventos=(), vivos=(), ctx=None):
        """Una vuelta (1 por segundo). `eventos`: los del detector de fases; `vivos`:
        claves del crucero vivo y de los anuncios ("turbulencia", "servicio"...).
        Devuelve los comentarios nuevos."""
        ctx = ctx or {}
        self.categoria = ctx.get("categoria") or self.categoria
        self.sin_pasajeros = ctx.get("estilo") == "carga"
        self.carga = ctx.get("carga") if self.sin_pasajeros else None   # manifiesto del despacho
        self.idioma = ctx.get("idioma") or "es"
        # Con un plan de SimBrief se sabe cuántos van: se vuelve a llenar la cabina con ese
        # número, mientras nadie haya dicho nada todavía.
        pax = ctx.get("pax")
        if pax is not None and pax != len(self.asientos) and not self.comentarios and not self.sin_pasajeros:
            self.asientos = self._llenar(int(pax))
            self.nombres = {}
        if not self.nombres and not self.sin_pasajeros:
            self._bautizar(self.idioma if self.idioma in NOMBRES else "es")
        nuevos = []
        if _num(muestra.get("lat")) is None or muestra.get("pausado"):
            return nuevos
        rate = max(1.0, _num(muestra.get("sim_rate"), 1.0))
        if self.ult_t is not None:
            dt = min(5.0, max(0.0, t - self.ult_t)) * rate
            self.t_sim += dt
            # El humor vuelve solo a la base
            self.humor += (HUMOR_BASE - self.humor) * (1 - math.exp(-dt / HUMOR_TAU))
        self.ult_t = t
        if fase not in (None, "puerta", "llegada"):
            self.humor_suma += self.humor
            self.humor_n += 1

        def com(clave, grande=False):
            c = self._comentar(clave, t, grande)
            if c:
                nuevos.append(c)

        en_tierra = bool(muestra.get("on_ground"))
        bank = abs(_num(muestra.get("bank"), 0.0))
        vs = _num(muestra.get("vs"), 0.0)
        ias = _num(muestra.get("ias"), 0.0)
        gs = _num(muestra.get("gs"), 0.0)
        alt = _num(muestra.get("alt"), 0.0)
        agl = _num(muestra.get("agl"), alt)
        menores = rate <= 1.0     # a sim rate alto no cuentan los castigos chicos

        # Eventos del detector
        for e in eventos:
            if e["evento"] == "fase":
                self.fase_desde = self.t_sim
            if e["evento"] == "toque" and not self.toco:
                self.toco = True
                self.toque_t = t
            elif e["evento"] == "rebote":
                self._puntos("aterrizaje", "Rebote al aterrizar", -10)
                self._impulso(-10)
                com("rebote", grande=True)
            elif e["evento"] == "motor_y_al_aire":
                self._puntos("procedimientos", "Motor y al aire", -2)
                self._impulso(-10)
                com("motor_y_al_aire", grande=True)
            elif e["evento"] == "fase" and e["fase"] == "despegue" and not e.get("silencioso"):
                com("despegue")
            elif e["evento"] == "fase" and e["fase"] == "llegada":
                r = self._llegada(muestra, ctx)
                com("llegada_" + ("bien" if r["estrellas"] >= 4 else
                                  "mal" if r["estrellas"] <= 2 else "normal"), grande=True)

        # El fpm del toque: la app lo deja en state["aterrizaje"] (con su hora) un poco
        # después del toque. Si no llega, la última vs vista en el aire.
        if self.toque_t is not None:
            at = muestra.get("aterrizaje") or {}
            fpm = _num(at.get("fpm")) if (_num(at.get("t"), t) >= self.toque_t - 5) else None
            if fpm is None:
                fpm = _num(muestra.get("aterrizaje_fpm"))
            if fpm is None and t - self.toque_t >= T_ESPERA_FPM:
                fpm = self.vs_aire
            if fpm is not None:
                self.toque_t = None
                clase, p = clase_aterrizaje(fpm, self.categoria)
                self._puntos("aterrizaje", "Aterrizaje " + clase.replace("_", " ") + " (%d ft/min)" % round(fpm), p)
                self._impulso({"muy_suave": 12, "suave": 6, "firme": -8, "duro": -20, "muy_duro": -35}[clase])
                c = self._comentar("aterrizaje_" + clase, t, grande=True)
                if c:
                    nuevos.append(c)

        for clave in vivos:
            if clave == "turbulencia":
                self._impulso(-8)
                com("turbulencia")
            elif clave.startswith("servicio"):
                self._impulso(+5)
                com("servicio")
            elif clave == "capitan_vuelo":
                self._impulso(+2)

        if not en_tierra:
            self.vs_aire = vs
        if not en_tierra and fase not in (None, "puerta"):
            self.en_el_aire = True
            # Inclinación: >30° incomoda, >45° asusta (sostenido, no un instante)
            if menores and self._sostenido("banco45", bank > 45, 2):
                if self._puntos("suavidad", "Inclinación de más de 45°", -8, enfriar_s=120):
                    self._impulso(-15)
                    com("banco_fuerte", grande=True)
            elif menores and self._sostenido("banco30", bank > 30, 3):
                if self._puntos("suavidad", "Inclinación de más de 30°", -3, enfriar_s=90):
                    self._impulso(-6)
                    com("banco")
            # Bajar a más de 3000 ft/min cerca del suelo
            if menores and agl < 10000 and self._sostenido("caida", vs < -3000, 4):
                if self._puntos("suavidad", "Descenso de más de 3000 ft/min bajo 10.000 ft", -3, enfriar_s=120):
                    self._impulso(-6)
                    com("caida")
            # 250 kt bajo 10.000 ft (MSL), fuera del despegue
            if menores and alt < 10000 and fase not in ("despegue",) and self._sostenido("v250", ias > 260, 10):
                self._puntos("procedimientos", "Más de 250 kt bajo 10.000 ft", -5, enfriar_s=300)
        elif en_tierra and fase in ("rodaje_salida", "rodaje_llegada") \
                and self.t_sim - self.fase_desde >= T_RODAJE_GRACIA:
            if menores and self._sostenido("rodaje", gs > 30, 8):
                if self._puntos("procedimientos", "Rodaje a más de 30 kt", -3, enfriar_s=60):
                    self._impulso(-4)
                    com("rodaje_rapido")
        return nuevos

    def _llegada(self, muestra, ctx):
        # Puntualidad: hora del sim al llegar a la puerta contra la del horario
        sta, loc = ctx.get("sta"), _num(muestra.get("local_time"))
        retraso = None
        if sta is not None and loc is not None:
            d = (loc - sta) % 86400
            retraso = round((d - 86400 if d > 43200 else d) / 60.0)
            if retraso <= 15:
                self._puntos("puntualidad", "Llegada a tiempo", +5)
                self._impulso(+8)
            else:
                self._puntos("puntualidad", "Llegada %d min tarde" % retraso,
                             -min(15, math.ceil((retraso - 15) / 5.0)))
                if (self.carga or {}).get("perecedero"):
                    self._puntos("puntualidad", "Carga perecedera con retraso",
                                 -min(15, math.ceil((retraso - 15) / 5.0)))
                self._impulso(-min(20, retraso / 3.0))
        self.resena = self.calcular_resena(retraso)
        return self.resena

    def calcular_resena(self, retraso=None):
        puntaje = max(0, min(110, round(100 + sum(p for _, _, p in self.puntos))))
        humor_prom = (self.humor_suma / self.humor_n) if self.humor_n else self.humor
        # Las estrellas salen del puntaje; el humor del vuelo sube o baja una. (Con un
        # promedio de los dos, un aterrizaje duro con rebote daba 4 estrellas: el humor ya
        # se había recuperado al llegar a la puerta.)
        estrellas = next(e for corte, e in ((95, 5), (85, 4), (70, 3), (55, 2), (-1, 1)) if puntaje >= corte)
        if humor_prom < 45:
            estrellas -= 1
        elif humor_prom > 85:
            estrellas += 1
        estrellas = max(1, min(5, estrellas))
        frases = (FRASES.get(self.idioma) or FRASES["es"]).get("resena_%d" % estrellas) or FRASES["es"]["resena_%d" % estrellas]
        motivos = sorted(self.puntos, key=lambda x: x[2])
        return {"puntaje": puntaje, "nota": nota(puntaje), "estrellas": estrellas,
                "humor": round(self.humor), "humor_prom": round(humor_prom),
                "texto": None if self.sin_pasajeros else frases[(puntaje + estrellas) % len(frases)],
                "motivos": [{"categoria": c, "motivo": m, "puntos": p} for c, m, p in motivos if p != 0][:8],
                "retraso_min": retraso, "modo": self.modo_efectivo()}

    def resumen(self, desde=0):
        puntaje = max(0, min(110, round(100 + sum(p for _, _, p in self.puntos))))
        return {"humor": round(self.humor), "estado": estado_humor(self.humor),
                "nervios": self.nervios_hasta is not None and self.t_sim < self.nervios_hasta,
                "puntaje": puntaje, "nota": nota(puntaje),
                "modo": self.modo, "modo_efectivo": self.modo_efectivo(),
                "sin_pasajeros": self.sin_pasajeros,
                "comentarios": [c for c in self.comentarios if c["id"] > desde],
                "ultimo_comentario": self.ultimo_id,
                # Mapa de asientos: ~2 KB, va siempre (la página lo pide cada 2,5 s en la LAN)
                "carga": self.carga, "estado_carga": estado_carga(puntaje) if self.sin_pasajeros else None,
                "vuelo_n": self.vuelo_n, "asientos": self.asientos, "nombres": self.nombres,
                "filas": FILAS, "letras": LETRAS,
                "resena": self.resena}
