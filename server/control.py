"""El copiloto mueve el avión: "activa el piloto automático y establece una altura de 5000 ft".

Reglas de este módulo (docs/superpowers/specs/2026-12-22-copiloto-control-design.md):
- Las órdenes se entienden con reglas fijas, nunca con la IA.
- Todo o nada: si algo no quedó claro o sobra un número, se pregunta y no se manda nada.
- Solo se dice "listo" después de leer el cambio en el avión.

Lógica pura: el que habla con el simulador es el `mando` que arma app.py (enviar, leer, pmdg).
"""
import re
import time

from server import copiloto

ALT_MIN, ALT_MAX = 500, 45000
VEL_MIN, VEL_MAX = 60, 350
VS_MIN, VS_MAX = 100, 4000
AGL_MIN_AP = 500             # ft sobre el suelo: antes, ningún avión de línea engancha el piloto
MARGEN_SUELO = 2000          # ft sobre lo más alto que se conoce cerca: por debajo se pide confirmar
ESPERA_S = 3.0               # cuánto se le da al avión para obedecer

NADA = "Listo, no toco nada."
NO_TODAVIA = ("Eso todavía no lo muevo yo. Por ahora manejo el piloto automático, la altura, el rumbo, "
              "la velocidad y el régimen de subida o bajada. No toqué nada.")


# ----------------------------------------------------------------------------
# Entender la orden
# ----------------------------------------------------------------------------
_UNIDADES = {"cero": 0, "uno": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
             "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16,
             "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiun": 21, "veintiuno": 21,
             "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26,
             "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_DECENAS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}
_CIENTOS = {"cien": 100, "ciento": 100, "doscientos": 200, "trescientos": 300, "cuatrocientos": 400, "quinientos": 500,
            "seiscientos": 600, "setecientos": 700, "ochocientos": 800, "novecientos": 900}
_PALABRAS = dict(_UNIDADES, **_DECENAS, **_CIENTOS)
_NUM = r"(?:%s|mil|\d+)" % "|".join(sorted(_PALABRAS, key=len, reverse=True))


def _valor(palabras):
    """["cinco", "mil"] -> 5000; ["dos", "uno", "cero"] -> 210 (como se dicta un nivel). None si no es un número."""
    if len(palabras) > 1 and all(_UNIDADES.get(p, 10) < 10 or re.fullmatch(r"\d", p) for p in palabras):
        return int("".join(str(_UNIDADES.get(p, p)) for p in palabras))
    total, parte, ultimo = 0, 0, None
    for p in palabras:
        if p == "mil":
            if total:
                return None
            total, parte, ultimo = (parte or 1) * 1000, 0, None
            continue
        n = int(p) if p.isdigit() else _PALABRAS[p]
        # Cada parte tiene que ser más chica que la anterior: "250 280" son dos números, no 530
        if ultimo is not None and not (n < ultimo and (ultimo >= 100 and n < 100 or ultimo in _DECENAS.values() and n < 10)):
            return None
        parte, ultimo = parte + n, n
    return total + parte


def numeros(t):
    """Deja los números con cifras: "cinco mil" -> "5000", "5.000ft" -> "5000 ft", "FL210" -> "fl 210"."""
    t = re.sub(r"(?<=\d)[.,](?=\d{3}(?!\d))", "", t)
    t = re.sub(r"(\d+)\s?k\b", lambda m: m.group(1) + "000", t)
    t = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", t)
    t = re.sub(r"\b(treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa) y (?=(?:uno?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)\b)",
               r"\1 ", t)

    def junta(m):
        p = m.group(0).split()
        if p == ["un"]:                          # "sube un poco"
            return "un"
        n = _valor(p)
        return m.group(0) if n is None else str(n)
    return re.sub(r"\b%s(?: %s)*\b" % (_NUM, _NUM), junta, t)


_AP = r"(?:piloto(?: automatico)?|auto ?pilot\w*|auto ?piloto|ap)"
_CLIT = r"(?:r|me|lo|la|le|nos|rlo|rla|rme|selo|melo)?"
_PRENDER = (r"(?:activa|prende|enciende|conecta|establece|coloca|mete|engancha|arma)" + _CLIT
            + r"|encender(?:lo)?|pon(?:er|me|lo|le|melo|erlo)?|dale (?:a|con)")
_QUITAR = r"(?:desactiva|apaga|quita|desconecta|desengancha|suelta|saca|corta)" + _CLIT
_SUBIR = r"(?:sube|ascende|asciende)(?:te|lo|la|me|r|nos)?|subir(?:lo)?|trepa"
_BAJAR = r"(?:baja|descende|desciende)(?:te|lo|la|me|r|nos)?"
_GIRAR = r"(?:gira|vira|dobla|voltea)" + _CLIT
_VELOZ = r"(?:acelera|desacelera|reduce)" + _CLIT + r"|reducir"
_OTROS = (r"(?:manten|nivela|cambia|ajusta|selecciona|fija|lleva|vuela|sigue)" + _CLIT + r"|mantener(?:lo|la)?|ve(?:te)?")
_VERBO = r"\b(?:%s)\b" % "|".join((_PRENDER, _QUITAR, _SUBIR, _BAJAR, _GIRAR, _VELOZ, _OTROS))
_PREGUNTA = (r"\b(?:como|cuando|donde|cuanto|cuanta|cual|que|por ?que|puedo|podemos|debo|debemos|deberia\w*|conviene|"
             r"recomiendas|se puede|quien|sabes|si)\b")
_ROSA = {"norte": 360, "noreste": 45, "nororiente": 45, "este": 90, "oriente": 90, "sureste": 135, "suroriente": 135,
         "sur": 180, "suroeste": 225, "suroccidente": 225, "oeste": 270, "occidente": 270, "noroeste": 315,
         "noroccidente": 315}
_CARDINAL = "|".join(sorted(_ROSA, key=len, reverse=True))
# Hasta tres palabras que no digan nada entre "altura" y el número. No se saltan otras órdenes.
_RELLENO = r"(?:\s+(?:de|del|a|al|en|la|el|los|hasta|sobre|avion|crucero|vuelo|unos|unas|por|favor|hacia|automatico|piloto)){0,4}\s+"


_SUBJUNTIVO = {"subas": "sube", "suba": "sube", "bajes": "baja", "baje": "baja", "asciendas": "asciende",
               "desciendas": "desciende", "gires": "gira", "gire": "gira", "pongas": "pon", "actives": "activa",
               "prendas": "prende", "enciendas": "enciende", "quites": "quita", "desactives": "desactiva",
               "apagues": "apaga", "mantengas": "manten", "cambies": "cambia", "establezcas": "establece",
               "reduzcas": "reduce", "aceleres": "acelera", "vires": "vira"}


def _corregir(t):
    """Arregla las erratas de las palabras que mandan ("autopliloto", "estblece", "veolcidad")."""
    t = re.sub(r"\bpiloto auto[a-z]*\b", "piloto automatico", t)

    def una(m):
        p = m.group(0)
        if p in _CONOCIDAS or re.fullmatch(_VERBO, p):
            return p
        import difflib
        c = difflib.get_close_matches(p, _CONOCIDAS, 1, 0.84)
        return c[0] if c and c[0][0] == p[0] else p
    return re.sub(r"\b[a-z]{5,}\b", una, t)


_CONOCIDAS = ("activa desactiva prende enciende apaga quita desconecta conecta establece coloca manten nivela cambia ajusta "
              "acelera desacelera reduce desciende asciende automatico autopiloto autopilot piloto altura altitud nivel "
              "velocidad rumbo nudos izquierda derecha grados minuto metros norte oeste noreste noroeste sureste suroeste "
              "flaps spoilers luces motor motores tren crucero vuelo hasta favor cuando cuanto cuanta donde puedo debo "
              "ahora sobre avion activar poner subir bajar girar despues luego entonces").split()


def _dudar(texto):
    return {"que": "preguntar", "texto": texto + " No toqué nada."}


def entender(texto, h=None):
    """None = no es una orden. Si no, {"que": "ordenes", "ordenes": {...}} o {"que": "preguntar"|"no", "texto"}.

    `ordenes`: ap (True/False), alt (ft), rumbo (grados), vel (kt), vs (ft/min con signo)."""
    h = h or {}
    t = copiloto._norm(texto)
    t = re.sub(r"[¿?¡!;:()\"]", " ", t)
    t = re.sub(r"^\s*(?:si|bueno|listo|ok|dale|oye|capi)\b(?=\s*,?\s*\w)", " ", t)
    # "quiero que subas a..." -> "sube a..."
    t = re.sub(r"\b(?:(?:quiero|quisiera|necesito|haz|hazme|me gustaria) que (?:me |lo |la )?)(\w+)",
               lambda m: _SUBJUNTIVO.get(m.group(1), m.group(1)), t)
    t = _corregir(re.sub(r"\s+", " ", numeros(t)).strip())
    t = re.sub(r"\bq\b", "que", t)
    corta = re.fullmatch(r"(?:altura|altitud|nivel|fl|rumbo|velocidad)(?: de| a)? \d+(?: (?:pies|ft|nudos|kt|grados))?"
                         r"|rumbo (?:al )?(?:%s)" % _CARDINAL, t)
    if not corta and (re.search(_PREGUNTA, t) or not re.search(_VERBO, t)):
        if re.search(r"\bno (?:me |lo |la |le |te )*(?:subas|bajes|pongas|actives|gires|cambies|quites|desactives|toques|muevas|apagues)\b", t):
            return {"que": "no", "texto": NADA}
        return None
    if re.search(r"\b(?:no|nunca|sin)\b", t):
        return {"que": "no", "texto": NADA} if re.match(r"no\b", t) else None

    o, resto = {}, " " + t + " "

    def saca(patron):
        """Busca, borra lo encontrado (para que ningún número se use dos veces) y devuelve el match."""
        nonlocal resto
        m = re.search(patron, resto)
        if m:
            resto = resto[:m.start()] + " | " + resto[m.end():]
        return m

    # Piloto automático: el verbo que lo nombra, no cualquiera de la frase ("quita el piloto y baja a 3000")
    quitar = re.search(r"\b(?:%s)\b[^|\d]{0,14}\b%s\b" % (_QUITAR, _AP), t)
    prender = re.search(r"\b(?:%s)\b[^|\d]{0,22}\b%s\b|\bcon (?:el )?%s\b" % (_PRENDER, _AP, _AP), t)
    if quitar:
        o["ap"] = False
    elif prender:
        o["ap"] = True
    sube, baja = re.search(r"\b(?:%s)\b" % _SUBIR, t), re.search(r"\b(?:%s)\b" % _BAJAR, t)

    if re.search(r"\bmach\b", t):
        return _dudar("La velocidad en mach todavía no la manejo: dímela en nudos.")
    if re.search(r"\d+ (?:metros|km|kilometros|millas)\b", t):
        return _dudar("Dame la altura en pies, por ejemplo 5.000 pies.")

    # Régimen, primero: "baja a 5000 a 1500 pies por minuto" tiene dos números en pies
    m = saca(r"\b(menos )?(\d+) (?:(?:pies|ft) (?:por|/|x) ?(?:minuto|min)|fpm|por minuto)\b") \
        or saca(r"\b(?:regimen|velocidad vertical|vertical speed)" + _RELLENO + r"(menos )?(\d+)\b")
    if m:
        o["vs"] = int(m.group(2)) * (-1 if m.group(1) else 1)
    # Rumbo
    m = saca(r"\b(?:rumbo|heading|hdg|curso)(?:" + _RELLENO + r"|\s+)(\d+)(?: grados)?\b")
    if m:
        o["rumbo"] = int(m.group(1))
    if "rumbo" not in o:
        m = saca(r"\b(?:rumbo|hacia|al)(?: (?:el|al|hacia))* (%s)\b" % _CARDINAL)
        if m:
            o["rumbo"] = _ROSA[m.group(1)]
    if "rumbo" not in o and re.search(r"\b(?:%s)\b" % _GIRAR, t):
        lado = re.search(r"\b(izquierda|derecha)\b", t)
        m = saca(r"\b(?:%s)\b[^|\d]*?(\d+)( grados)?\b" % _GIRAR)
        if not m:
            return _dudar("¿Hasta qué rumbo giro? Por ejemplo: gira al rumbo 270.")
        n = int(m.group(1))
        if lado and m.group(2) and n <= 180:            # "gira 20 grados a la derecha": desde donde va
            hdg = copiloto._num(h.get("rumbo_avion"))
            if hdg is None:
                return _dudar("No sé en qué rumbo vamos. Dime el rumbo completo.")
            o["rumbo"] = int(round(hdg + (n if lado.group(1) == "derecha" else -n))) % 360 or 360
        elif lado and n <= 180:
            return _dudar("¿Al rumbo %03d, o %d grados a la %s?" % (n, n, lado.group(1)))
        else:
            o["rumbo"] = n
    # Velocidad
    m = saca(r"\b(?:velocidad|speed|spd)(?:" + _RELLENO + r"|\s+)(\d+)(?: (?:nudos|kt|kts|knots))?\b") \
        or saca(r"\b(?:%s)(?: (?:a|hasta|en))? (\d+)(?: (?:nudos|kt|kts|knots))?\b" % _VELOZ) \
        or saca(r"\b(\d+) (?:nudos|kt|kts|knots)\b")
    if m:
        o["vel"] = int(m.group(1))
    # Altura
    m = saca(r"\b(?:nivel(?: de vuelo)?|fl)(?: (?:a|de))? (\d{2,3})\b")
    if m:
        o["alt"] = int(m.group(1)) * 100
    else:
        m = saca(r"\b(?:altura|altitud|nivel|crucero)(?:" + _RELLENO + r"|\s+)(\d+)(?: (?:pies|ft|feet))?\b") \
            or saca(r"\b(\d+) (?:pies|ft|feet)\b") \
            or saca(r"\b(?:%s|%s|manten\w*|nivela\w*|vuela|ve|%s)(?:%s|\s+)(\d+)\b" % (_SUBIR, _BAJAR, _AP, _RELLENO))
        if m:
            o["alt"] = int(m.group(1))
            if o["alt"] < 1000:
                n = o["alt"]
                return _dudar("¿%d de qué? Dime los pies completos, por ejemplo 5.000 pies%s."
                              % (n, ", o nivel %d" % n if 100 <= n <= 450 else ""))
    if "alt" not in o and re.search(r"\b(?:manten\w*|nivela\w*)\b(?! (?:el )?(?:rumbo|la velocidad))", resto) and "vel" not in o:
        alt = copiloto._num(h.get("alt"))
        if alt:
            o["alt"] = int(round(alt / 100.0) * 100)

    if re.search(r"\b(tren|flaps?|luz|luces|spoilers?|motor(es)?|frenos?|apu|landing|taxi|strobe|beacon|reversa)\b", t):
        return {"que": "no", "texto": NO_TODAVIA}
    sobra = re.search(r"\d+", resto)
    if sobra:
        n = int(sobra.group(0))
        return _dudar("No me quedó claro el %s: ¿es altura, velocidad o rumbo?" % copiloto._miles(n))
    if not o:
        if (sube or baja) and re.fullmatch(r"(?:%s|%s)(?: (?:un poco|mas|ya|ahora|el avion|por favor))*" % (_SUBIR, _BAJAR), t):
            return _dudar("¿Hasta qué altura %s?" % ("subo" if sube else "bajo"))
        if re.search(r"\b(?:cambia|ajusta|pon|establece|sube|baja|fija)\w*\b.*\b(altura|altitud|rumbo|velocidad)\b", t):
            return _dudar("¿A cuánto? Dime el número.")
        return None
    if "vs" in o and o["vs"] > 0:
        meta, alt = o.get("alt"), copiloto._num(h.get("alt"))
        if baja and not sube:
            o["vs"] = -o["vs"]
        elif not sube and meta and alt:
            o["vs"] *= -1 if meta < alt else 1
        elif not sube:
            return _dudar("¿Subiendo o bajando a %s pies por minuto?" % copiloto._miles(o["vs"]))
    if o.get("ap") is False and len(o) > 1:
        return _dudar("Si quito el piloto automático, el resto lo vuelas tú. ¿Lo quito, o lo dejo puesto y cambio lo demás?")
    if "vel" not in o and "rumbo" not in o:
        o["sentido"] = 1 if sube and not baja else -1 if baja and not sube else 0
    return {"que": "ordenes", "ordenes": o}


# ----------------------------------------------------------------------------
# ¿Se puede? ¿Hay que confirmar?
# ----------------------------------------------------------------------------
def revisar(o, h):
    """Devuelve (motivo para no hacerlo, motivo para confirmar). None, None = adelante."""
    tierra, alt, ias = h.get("on_ground"), copiloto._num(h.get("alt")), copiloto._num(h.get("ias"))
    agl, suelo = copiloto._num(h.get("agl")), copiloto._num(h.get("suelo_ft"))
    dudas = []
    if o.get("ap"):
        if tierra is not False:
            return "En tierra no pongo el piloto automático. Despegamos y me lo pides.", None
        if agl is not None and agl < AGL_MIN_AP:
            return "Estamos muy cerca del suelo para el piloto automático. Pídemelo arriba de 500 pies.", None
    if o.get("ap") is False and tierra is False:
        dudas.append("Voy a quitar el piloto automático y el avión queda en tus manos.")
    if "alt" in o:
        if not ALT_MIN <= o["alt"] <= ALT_MAX:
            return "%s pies no es una altura que pueda poner." % copiloto._miles(o["alt"]), None
        o["alt"] = int(round(o["alt"] / 100.0) * 100)
        if tierra is False:
            debajo = alt - agl if alt is not None and agl is not None else None
            if debajo is not None and o["alt"] <= debajo + 300:
                return "A %s pies está el suelo: aquí abajo el terreno está a unos %s pies." % (
                    copiloto._miles(o["alt"]), copiloto._miles(round(debajo, -2))), None
            if alt is not None and o.get("sentido") and (o["alt"] - alt) * o["sentido"] < -100:
                dudas.append("Vamos por %s: para %s hay que %s." % (
                    copiloto._alt(alt), copiloto._alt(o["alt"]), "bajar" if o["alt"] < alt else "subir"))
            tope = max([x for x in (suelo, debajo) if x is not None], default=None)
            if alt is not None and o["alt"] < alt and tope is not None and o["alt"] < tope + MARGEN_SUELO:
                dudas.append("%s pies queda bajo para esta zona y yo no veo las montañas." % copiloto._miles(o["alt"]))
    if "rumbo" in o:
        if not 0 <= o["rumbo"] <= 360:
            return "El rumbo va de 1 a 360.", None
        o["rumbo"] = o["rumbo"] or 360
    if "vel" in o:
        if not VEL_MIN <= o["vel"] <= VEL_MAX:
            return "%d nudos no es una velocidad que pueda poner." % o["vel"], None
        if tierra is False and ias and (o["vel"] < 0.7 * ias or (ias > 180 and o["vel"] < 180)):
            dudas.append("%d nudos es lento: hay que ir con flaps para no caernos." % o["vel"])
    if "vs" in o and not VS_MIN <= abs(o["vs"]) <= VS_MAX:
        return "%s pies por minuto no lo pongo: voy de 100 a 4.000." % copiloto._miles(abs(o["vs"])), None
    return None, (" ".join(dudas) + " ¿Lo hago?") if dudas else None


# ----------------------------------------------------------------------------
# Hablarle a cada avión
# ----------------------------------------------------------------------------
# Cada familia sabe leer su panel (`leer` -> dict con ap, alt, rumbo, vel, vs) y mandar en tres pasos:
# los valores, el piloto automático y los modos. Los modos van después: al enganchar el piloto muchos
# aviones agarran la altura y el rumbo que llevan. En tierra solo se dejan puestos los valores.
class Estandar:
    """Eventos de siempre del simulador: Asobo, Virtualcol, A330 de PMP..."""
    AP, ALT, RUMBO, VEL, VS = ("AUTOPILOT_MASTER", "AUTOPILOT_ALTITUDE_LOCK_VAR", "AUTOPILOT_HEADING_LOCK_DIR",
                               "AUTOPILOT_AIRSPEED_HOLD_VAR", "AUTOPILOT_VERTICAL_HOLD_VAR")

    def __init__(self, mando):
        self.m = mando

    def leer(self):
        d = {k: copiloto._num(self.m.leer(v)) for k, v in
             (("ap", self.AP), ("alt", self.ALT), ("rumbo", self.RUMBO), ("vel", self.VEL), ("vs", self.VS))}
        d["ap"] = None if d["ap"] is None else bool(d["ap"])
        return d

    def valores(self, o):
        if "alt" in o:
            self.m.enviar("AP_ALT_VAR_SET_ENGLISH", o["alt"])
        if "rumbo" in o:
            self.m.enviar("HEADING_BUG_SET", o["rumbo"])
        if "vel" in o:
            self.m.enviar("AP_SPD_VAR_SET", o["vel"])

    def piloto(self, prender, antes):
        self.m.enviar("AUTOPILOT_ON" if prender else "AUTOPILOT_OFF")

    def modos(self, o, antes):
        if "rumbo" in o:
            self.m.enviar("AP_PANEL_HEADING_ON")
        if "vs" in o:
            if not copiloto._num(self.m.leer("AUTOPILOT_VERTICAL_HOLD")):
                self.m.enviar("AP_VS_HOLD")
            self.m.enviar("AP_VS_VAR_SET_ENGLISH", o["vs"])
        elif o.get("mover") and not copiloto._num(self.m.leer("AUTOPILOT_FLIGHT_LEVEL_CHANGE")):
            self.m.enviar("FLIGHT_LEVEL_CHANGE")
            if "vel" in o:                      # FLC agarra la velocidad que lleva y pisaría la pedida
                self.m.enviar("AP_SPD_VAR_SET", o["vel"])

    def sigue_rumbo(self):
        """¿Está en modo rumbo? False = el piloto puso otro modo (NAV, LOC, aproximación). None = no se ve."""
        v = copiloto._num(self.m.leer("AUTOPILOT_HEADING_LOCK"))
        return None if v is None else bool(v)

    def se_mueve(self):
        """¿Quedó en un modo que persigue la altura? Los aviones chicos no tienen FLC."""
        return bool(copiloto._num(self.m.leer("AUTOPILOT_FLIGHT_LEVEL_CHANGE"))
                    or copiloto._num(self.m.leer("AUTOPILOT_VERTICAL_HOLD")))


class FlyByWire(Estandar):
    """A32NX y sus derivados (A330-900 de Headwind): botones propios del FCU, se leen con variables L:."""
    AP, ALT, RUMBO, VEL, VS = ("L:A32NX_AUTOPILOT_ACTIVE", "L:A32NX_FCU_AFS_DISPLAY_ALT_VALUE",
                               "L:A32NX_FCU_AFS_DISPLAY_HDG_TRK_VALUE", "L:A32NX_FCU_AFS_DISPLAY_SPD_MACH_VALUE",
                               "L:A32NX_FCU_AFS_DISPLAY_VS_FPA_VALUE")

    def valores(self, o):
        for k, ev in (("alt", "ALT"), ("rumbo", "HDG"), ("vel", "SPD")):
            if k in o:
                self.m.enviar("A32NX.FCU_%s_SET" % ev, o[k])

    def piloto(self, prender, antes):
        self.m.enviar("A32NX.FCU_AP_1_PUSH" if prender else "A32NX.FCU_AP_DISCONNECT_PUSH")

    def modos(self, o, antes):
        # Jalar la perilla = modo seleccionado (sin jalar, sigue mandando el MCDU). El valor va otra
        # vez porque al jalar puede quedarse con el que llevaba el avión.
        for k, ev in (("rumbo", "HDG"), ("vel", "SPD"), ("vs", "VS")):
            if k in o:
                self.m.enviar("A32NX.FCU_%s_PULL" % ev)
                self.m.enviar("A32NX.FCU_%s_SET" % ev, o[k])
        if o.get("mover") and "vs" not in o:
            self.m.enviar("A32NX.FCU_ALT_PULL")

    def sigue_rumbo(self):
        v = copiloto._num(self.m.leer("L:A32NX_FMA_LATERAL_MODE"))
        return None if v is None else int(v) in (10, 11)          # HDG y TRACK

    def se_mueve(self):
        return True


class Pmdg737(Estandar):
    """PMDG 737: eventos numerados de su SDK. Son botones (prenden y apagan), así que sin leer
    las luces del panel no se toca ninguno."""
    BASE, CLIC, SOLTAR = 69632, 0x20000000, 0x00020000
    LVL_CHG, HDG_SEL, VS_SW, CMD_A, DESCONECTAR = 391, 392, 395, 402, 1004
    IAS_SET, HDG_SET, ALT_SET, VS_SET = 14502, 14504, 14505, 14506

    def _boton(self, n):
        self.m.enviar("#%d" % (self.BASE + n), self.CLIC)
        self.m.enviar("#%d" % (self.BASE + n), self.SOLTAR)

    def _pon(self, n, valor):
        self.m.enviar("#%d" % (self.BASE + n), valor)

    def leer(self):
        d = self.m.pmdg()
        if not d or not d["con_corriente"]:
            return {k: None for k in ("ap", "alt", "rumbo", "vel", "vs")}
        return dict(d, ap=bool(d["cmd_a"] or d["cmd_b"]), vel=None if d["vel_apagada"] else d["vel"],
                    vs=None if d["vs_apagada"] else d["vs"])

    def sigue_rumbo(self):
        d = self.m.pmdg()
        return bool(d["hdg_sel"]) if d and d.get("hdg_sel") is not None else None

    def valores(self, o):
        if "alt" in o:
            self._pon(self.ALT_SET, o["alt"])
        if "rumbo" in o:
            self._pon(self.HDG_SET, o["rumbo"] % 360)
        if "vel" in o:
            self._pon(self.IAS_SET, o["vel"])

    def piloto(self, prender, antes):
        self._boton(self.CMD_A if prender else self.DESCONECTAR)

    def modos(self, o, antes):
        d = self.leer()
        if "rumbo" in o and not d.get("hdg_sel"):
            self._boton(self.HDG_SEL)
        if "vs" in o:
            if not d.get("vs_luz"):
                self._boton(self.VS_SW)
            self._pon(self.VS_SET, o["vs"] + 10000)      # así pide el SDK los negativos
        elif o.get("mover") and not d.get("lvl_chg"):
            self._boton(self.LVL_CHG)
        if "vel" in o:                                   # LVL CHG abre la ventana con la que lleva
            self._pon(self.IAS_SET, o["vel"])

    def se_mueve(self):
        return True


def familia(titulo, tipo, mando):
    """(clase que lo maneja, None) o (None, por qué no se puede)."""
    titulo, tipo = str(titulo or "").upper(), str(tipo or "").upper()
    if "PMDG" in titulo:
        if "737" in titulo or tipo.startswith("B73"):
            return Pmdg737, None
        return None, "No puedo controlar este avión: de los PMDG solo sé manejar el 737."
    # Las libreas del FlyByWire se llaman de cualquier forma ("FWB Latam PT-TMN"): se reconoce porque su
    # panel publica la altura, que nunca baja de 100. Solo en Airbus: la variable queda viva al cambiar de avión.
    if re.match(r"A(19|2\d|3\d)", tipo) and (copiloto._num(mando.leer(FlyByWire.ALT)) or 0) >= 100:
        return FlyByWire, None
    return Estandar, None


# ----------------------------------------------------------------------------
# Hacerlo y comprobar
# ----------------------------------------------------------------------------
TOLERANCIA = {"alt": 60, "rumbo": 1.5, "vel": 1.5, "vs": 60}
TEMA = {"ap": "autopiloto", "alt": "altitud", "rumbo": "rumbo", "vel": "velocidad", "vs": "altitud"}


def _quedo(k, quiero, hay):
    """True, False o None (el avión no deja ver ese dato)."""
    if hay is None:
        return None
    if k == "ap":
        return hay == quiero
    dif = abs(hay - quiero)
    return (min(dif, 360 - dif) if k == "rumbo" else dif) <= TOLERANCIA[k]


def _nombre(k, v):
    return {"ap": lambda: "el piloto automático", "alt": lambda: "la altura en %s" % copiloto._alt(v),
            "rumbo": lambda: "el rumbo %03d" % v, "vel": lambda: "la velocidad en %d nudos" % v,
            "vs": lambda: "%s a %s pies por minuto" % ("la subida" if v > 0 else "la bajada", copiloto._miles(abs(v)))}[k]()


def _lista(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def _espera(pregunta, dormir, veces=6):
    """El modo tarda un momento en verse: preguntar una sola vez daba un aviso falso."""
    for i in range(veces):
        if pregunta():
            return True
        if i < veces - 1:
            dormir(0.25)
    return False


def ejecutar(o, h, mando, dormir=time.sleep, reloj=time.monotonic):
    """Manda la orden y espera a verla en el avión. {"texto", "ok", "fallo": [temas]}"""
    clase, motivo = familia(h.get("avion"), h.get("tipo"), mando)
    if motivo:
        return {"texto": motivo, "ok": False, "fallo": []}
    f, o = clase(mando), {k: v for k, v in o.items() if k != "sentido"}
    antes = f.leer()
    if clase is Pmdg737 and antes["alt"] is None:
        return {"texto": "No puedo controlar el PMDG todavía: no me llegan los datos de su panel. Mira que el avión tenga "
                         "corriente; si acabas de activar la opción del SDK, vuelve a cargar el vuelo. No toqué nada.",
                "ok": False, "fallo": []}
    pedidas = {k: v for k, v in o.items() if k in TEMA}
    if "ap" in o and antes["ap"] == o["ap"]:
        ya = "El piloto automático ya estaba %s." % ("puesto" if o["ap"] else "quitado")
        o.pop("ap")
        pedidas.pop("ap")
        if not pedidas:
            return {"texto": ya, "ok": True, "fallo": []}
    volando = h.get("on_ground") is False
    alt = copiloto._num(h.get("alt"))
    # Perseguir la altura solo si hay que moverse y va a ir puesto el piloto
    o["mover"] = "alt" in o and volando and (o.get("ap") or antes["ap"]) and (alt is None or abs(alt - o["alt"]) > 200)

    f.valores(o)
    if "ap" in o:
        f.piloto(o["ap"], antes)
        if o["ap"]:
            dormir(0.4)                   # que termine de engancharse antes de cambiarle el modo
    if volando and o.get("ap") is not False and (o.get("ap") or antes["ap"]):
        f.modos(o, antes)

    fin = reloj() + ESPERA_S
    while True:
        hay = f.leer()
        como = {k: _quedo(k, v, hay[k]) for k, v in pedidas.items()}
        if all(como.values()) or reloj() >= fin:
            break
        dormir(0.25)
    bien = [k for k in pedidas if como[k]]
    mal = [k for k in pedidas if como[k] is False]
    ciego = [k for k in pedidas if como[k] is None]
    frases = []
    if bien:
        frases.append("Listo: " + _lista([_nombre(k, pedidas[k]) if k != "ap" else
                                          "piloto automático " + ("puesto" if pedidas[k] else "quitado, el avión es tuyo")
                                          for k in bien]) + ".")
    if mal and not bien:
        frases.append("No puedo controlar este avión: le mandé la orden y no hizo caso.")
    elif mal:
        frases.append("Pero no me dejó poner %s." % _lista([_nombre(k, pedidas[k]) for k in mal]))
    if ciego:
        frases.append("Mandé %s, pero este avión no me deja ver si quedó. Revísalo en el panel."
                      % _lista([_nombre(k, pedidas[k]) for k in ciego]))
    if bien and not mal:
        if volando and hay["ap"] is False and "ap" not in pedidas:
            frases.append("Ojo: el piloto automático está quitado, así que el avión no lo va a seguir solo.")
        elif o["mover"] and "alt" in bien and not _espera(f.se_mueve, dormir):
            frases.append("Si no empieza a moverse, dale tú al botón de cambio de nivel.")
        if pedidas.get("vel", 0) > 250 and (alt or 99999) < 10000 and volando:
            frases.append("Recuerda que debajo de 10.000 pies el límite es 250.")
    return {"texto": " ".join(frases), "ok": not mal and not ciego, "fallo": [TEMA[k] for k in mal]}


# ----------------------------------------------------------------------------
# "¿Lo hago?" "Sí"
# ----------------------------------------------------------------------------
VIGENCIA_S = 30.0
_pendiente = {"ordenes": None, "hasta": 0.0}


def guardar_pendiente(ordenes, ahora=None):
    _pendiente.update(ordenes=ordenes, hasta=(time.monotonic() if ahora is None else ahora) + VIGENCIA_S)


def responder_pendiente(texto, ahora=None):
    """"si" -> las órdenes guardadas; "no" -> False; otra cosa -> None. Se gasta siempre: un "sí" de
    más adelante no puede mover el avión por algo que se preguntó antes."""
    o, hasta = _pendiente["ordenes"], _pendiente["hasta"]
    _pendiente["ordenes"] = None
    if not o:
        return None
    t = " ".join(re.sub(r"[^a-z ]", " ", copiloto._norm(texto)).split())
    if re.match(r"(no|cancela\w*|mejor no|dejalo|negativo)\b", t):
        return False
    if re.fullmatch(r"(si|dale|claro|hazlo|confirm\w+|ok|okay|listo|de una|afirmativo|correcto|sip|hagale)"
                    r"( (si|dale|claro|hazlo|por favor|capi|senor|que si|ya|de una))*", t):
        return o if (time.monotonic() if ahora is None else ahora) <= hasta else "tarde"
    return None
