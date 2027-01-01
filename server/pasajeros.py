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
import re
import time
import urllib.request

from . import charla, especiales, flota, husos

PASAJEROS_FILE = os.path.join(os.path.dirname(__file__), "datos", "pasajeros.json")
with open(PASAJEROS_FILE, encoding="utf-8") as _f:
    FRASES = json.load(_f)
with open(os.path.join(os.path.dirname(__file__), "datos", "cabina_viva.json"), encoding="utf-8") as _f:
    CABINA_VIVA = json.load(_f)
with open(os.path.join(os.path.dirname(__file__), "datos", "nombres.json"), encoding="utf-8") as _f:
    NOMBRES = {k: v for k, v in json.load(_f).items() if not k.startswith("_")}
# Sexo de cada nombre, por región: "Andrea" es de hombre en Italia y de mujer en Colombia
_SEXO_NOMBRE = {k: {n: "F" if i >= v["nombres"].index(v["primera_mujer"]) else "M" for i, n in enumerate(v["nombres"])}
                for k, v in NOMBRES.items()}
MEZCLA_NOMBRES = 0.15        # parte de los pasajeros con nombres de otra región
# Región de los nombres según la aerolínea (palabras del nombre o slug, normalizados). Se
# revisa en este orden: "china eastern" es de asia antes de que "eastern" diga en. Las
# que no aparecen (fabricantes, carga, libreas genéricas) van con "default": cada
# pasajero de una región al azar.
REGIONES_AEROLINEA = [
    ("asia", "air china|china|cathay|hong kong|hainan|sichuan|shenzhen|tianjin|tibet|lucky air|"
             "capital airlines|japan air|all nippon|ana|nh|asiana|korean|t way|eva|singapore|thai|"
             "viet ?nam|vietjet|garuda|batik|lion air|airasia|cebu|philippine|srilankan|nepal|bangla|bauhinia"),
    ("mena", "emirates|etihad|qatar|qatari|turkish|saudia|sva|flynas|flyadeal|gulf air|oman|egyptair|"
             "middle east|iran ?air|mahan ?air|jordan|tunisair|pegasus|azal|sunexpress"),
    ("es_latam", "latam|avianca|satena|jetsmart|aces|aerolineas argentinas|aeromexico|austral|boliviana|"
                 "conviasa|copa|viva air|viva aerobus|wingo|volaris|sam colombia|lloydaereo|viasa|clic|ceiba"),
    ("es_es", "iberia|iberojet|wamos|spanish"),
    ("pt_br", "azul|tap|air portugal"),
    ("fr", "air france|corsair|french|air tahiti|saint pierre|air belgium|sabena|brussels|afrijet|air mauritius"),
    ("de", "lufthansa|swiss|austrian|condor|eurowings|discover"),
    ("it", "alitalia"),
    ("eu_other", "klm|martinair|aeroflot|rossiya|nordwind|air serbia|belavia|estonian|lituanica|lot|"
                 "scandinavian|finnair|atlantic airways|air greenland|flying bulgaria|wizz ?air|air crete|"
                 "heston|hisky|fly oya"),
    ("en", "american|delta|united airlines|alaska|southwest|frontier|hawaiian|aloha|air canada|air transat|"
           "british|virgin|easyjet|ryanair|qantas|new ?zealand|fiji|eastern|northwest|skywest|horizon|"
           "empire|airnorth|south ?african|springbo?c?k|ethiopian|rwandair|world travel|tomjet"),
]
_REGIONES_RE = [(r, re.compile(r"\b(?:%s)\b" % pal)) for r, pal in REGIONES_AEROLINEA]


PROB_RECURRENTES = 0.5     # en la mitad de los vuelos vuelve alguien conocido: más seguido cansa
FPM_LO_RECUERDA = 400      # desde "duro" en el resumen del vuelo (calificarAterrizaje)


def extraer_recurrentes(historial, aerolinea_slug, rng=None, max_n=2, prob=0.30):
    """Selecciona 1-2 pasajeros conocidos de vuelos previos en la misma aerolínea.
    Exclusión mutua estricta: JAMÁS reaparece un pasajero fallecido en vuelos previos."""
    if not historial or not aerolinea_slug:
        return []
    fallecidos = set()
    for v in historial:
        if not isinstance(v, dict):
            continue
        cab = v.get("cabina") if isinstance(v.get("cabina"), dict) else {}
        for nom in cab.get("fallecidos_nombres") or ():
            if nom:
                fallecidos.add(nom)
        cons = cab.get("consecuencias") if isinstance(cab.get("consecuencias"), dict) else {}
        n_fall = int(_num(cons.get("fallecidos"), 0) or 0)
        if n_fall > 0 and not cab.get("fallecidos_nombres"):
            for m in cab.get("manifiesto_muestra") or ():
                if isinstance(m, dict) and m.get("nombre"):
                    fallecidos.add(m["nombre"])

    candidatos = []
    vistos = {}               # nombre -> su ficha (el vuelo más reciente manda; los demás suman)
    for v in reversed(historial):
        if not isinstance(v, dict):
            continue
        d = v.get("despacho") if isinstance(v.get("despacho"), dict) else {}
        if d.get("aerolinea") != aerolinea_slug:
            continue
        cab = v.get("cabina") if isinstance(v.get("cabina"), dict) else {}
        est_em = cab.get("estado_emergencia") or "NORMAL"
        sat = _num(cab.get("humor_prom"), _num(cab.get("humor")))
        retraso = _num(d.get("retraso_min"), 0) or 0
        hubo_inc = (est_em != "NORMAL") or (retraso > 15)
        for m in cab.get("manifiesto_muestra") or ():
            if not isinstance(m, dict):
                continue
            nom = (m.get("nombre") or "").strip()
            if not nom or nom in fallecidos:
                continue
            if nom in vistos:
                vistos[nom]["vuelos_previos"] += 1
                continue
            candidatos.append({
                "nombre": nom,
                "perfil": m.get("perfil"),
                "edad": m.get("edad"),
                "genero": m.get("genero"),
                "recurrente": True,
                "ultimo_vuelo": d.get("vuelo"),
                "ultimo_destino": v.get("to_icao"),
                "ultima_satisfaccion": sat,
                "hubo_incidente": hubo_inc,
                "ultimo_fpm": _num(v.get("landing_fpm")),
                "pais": m.get("pais"),
                "vuelos_previos": 1,
            })
            vistos[nom] = candidatos[-1]
    if not candidatos:
        return []
    r = rng or random.Random()
    if r.random() > prob:
        return []
    k = min(max_n, len(candidatos), r.randint(1, max_n))
    return r.sample(candidatos, k)


def es_horario_nocturno(local_time_seg):
    """True entre las 21:30 y las 05:30 hora local del sim."""
    if local_time_seg is None:
        return False
    h = (float(local_time_seg) % 86400.0) / 3600.0
    return h >= 21.5 or h <= 5.5


def region_por_ruta(origen_icao=None, destino_icao=None):
    """Infiere región de nombres de pasajeros desde los códigos ICAO de origen/destino."""
    for raw in (origen_icao, destino_icao):
        c = (raw or "").strip().upper()
        if len(c) < 2:
            continue
        p2, p1 = c[:2], c[0]
        if p2 == "SB":
            return "pt_br"
        if p2 in ("SK", "SP", "SC", "SA", "SE", "SV", "MM", "MP", "MR", "MS", "MH", "MG", "MN", "SL", "SG", "SU", "MD", "MU"):
            return "es_latam"
        if p2 in ("LE", "GC"):
            return "es_es"
        if p2 in ("LF",):
            return "fr"
        if p2 in ("ED", "LO", "LS"):
            return "de"
        if p2 in ("LI",):
            return "it"
        if p2 in ("EG", "EI") or p1 in ("K", "C", "Y"):
            return "en"
        if p2 in ("OM", "OT", "OE", "OB", "OO", "HE", "LT", "OJ", "OL", "OK"):
            return "mena"
        if p2 in ("RJ", "RK", "VT", "WM", "WS", "WB", "WI", "RP", "VH", "VM", "RC") or p1 == "Z":
            return "asia"
        if p1 == "E" or p2 in ("LP", "LG", "LK", "LH"):
            return "eu_other"
    return "default"


def region_de(*textos, origen_icao=None, destino_icao=None):
    """Región de nombres de la aerolínea (slug o nombre), con respaldo por ruta ICAO."""
    t = flota.normalizar(" ".join(x for x in textos if x).replace("_", " ").replace("-", " "))
    for region, rx in _REGIONES_RE:
        if t and rx.search(t):
            return region
    if origen_icao or destino_icao:
        return region_por_ruta(origen_icao, destino_icao)
    return "default"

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
# Cabina vista desde arriba (idea del usuario). Cada tipo de avión tiene la suya (CABINAS,
# aproximadas: solo la cubierta principal, filas seguidas sin saltarse la 13); sin tipo
# conocido, la de un A320. Cada vuelo llena entre OCUPACION de los asientos (según la hora
# local de salida, OCUPACION_HORA), y cada pasajero tiene su carácter
# (cuánto más nervioso o tranquilo que el promedio): su humor es el del grupo más eso. Los
# comentarios los dice alguien con asiento, y las quejas salen más de los nerviosos.
FILAS, LETRAS = 30, "ABCDEF"   # los de la cabina por defecto (A320)
OCUPACION = (0.72, 0.96)
# Zonas de adelante hacia atrás: (filas, letras, clase); "_" es un pasillo.
_J1 = "A_DG_K"            # business 1-2-1 de los widebody
_E242, _E333, _E343 = "AC_DEFG_HK", "ABC_DEF_GHK", "ABC_DEFG_HJK"
CABINAS = {
    "A20N": [(3, "AC_DF", "j"), (27, "ABC_DEF", "y")],
    "A320": [(3, "AC_DF", "j"), (27, "ABC_DEF", "y")],
    "A321": [(4, "AC_DF", "j"), (33, "ABC_DEF", "y")],
    "B738": [(4, "AC_DF", "j"), (27, "ABC_DEF", "y")],
    "B737": [(3, "AC_DF", "j"), (22, "ABC_DEF", "y")],
    "E170": [(2, "A_CD", "j"), (16, "AB_CD", "y")],
    "E175": [(3, "A_CD", "j"), (18, "AB_CD", "y")],
    "AT46": [(12, "AB_CD", "y")],
    "AT76": [(18, "AB_CD", "y")],
    "B350": [(4, "A_D", "y")],
    "PC12": [(4, "A_D", "y")],
    "C25C": [(4, "A_D", "y")],
    "GLF6": [(7, "A_D", "y")],
    "A310": [(5, "AC_DG_HK", "j"), (26, _E242, "y")],
    "A332": [(6, "AC_DG_HK", "j"), (28, _E242, "y")],
    "A333": [(7, _J1, "j"), (34, _E242, "y")],
    "A339": [(8, _J1, "j"), (30, _E242, "y")],
    "A343": [(6, "AC_DG_HK", "j"), (32, _E242, "y")],
    "A346": [(8, _J1, "j"), (38, _E242, "y")],
    "A359": [(8, _J1, "j"), (30, _E333, "y")],
    "A35K": [(10, _J1, "j"), (34, _E333, "y")],
    "B788": [(6, _J1, "j"), (25, _E333, "y")],
    "B789": [(8, _J1, "j"), (30, _E333, "y")],
    "B78X": [(8, _J1, "j"), (32, _E333, "y")],
    "B77W": [(10, _J1, "j"), (38, _E343, "y")],
    "B744": [(10, _J1, "j"), (42, _E343, "y")],
    "B748": [(10, _J1, "j"), (42, _E343, "y")],
    "A388": [(4, _J1, "j"), (46, _E343, "y")],
}
CABINA_DEFECTO = "A20N"
# Aviones que no están en CABINAS (un PC-6, un DA62, un CRJ de Community): una cabina
# genérica de su tamaño, no la del A320 (un Pilatus salió con 30 filas, 2026-12-21).
CABINAS.update({
    "_avioneta": [(2, "A_B", "y")],
    "_ejecutivo": [(4, "A_D", "y")],
    "_regional": [(3, "A_CD", "j"), (18, "AB_CD", "y")],
    "_ancho": [(6, _J1, "j"), (28, _E333, "y")],
})
NOMBRE_CABINA = {"_avioneta": "Avioneta", "_ejecutivo": "Avión ejecutivo",
                 "_regional": "Regional", "_ancho": "Fuselaje ancho"}
MTOW_AVIONETA_LB = 12500   # el límite de "avión liviano" de la FAA
# Cabinas reales de los aviones que el usuario tiene instalados (49 al 2026-12-21, armadas por
# Gemini a partir de los aircraft.cfg): forma del avión, zonas, salidas, cocinas y baños. Mandan
# sobre las aproximadas de arriba; la página las dibuja con paxSvgCabina. Con `pasajeros` en
# false (cazas, acrobáticos, planeadores, cargueros) el vuelo va sin pasajeros.
with open(os.path.join(os.path.dirname(__file__), "datos", "cabinas.json"), encoding="utf-8") as _f:
    PLANOS = {k: v for k, v in json.load(_f).items() if not k.startswith("_")}
CABINAS.update({k: [(z["filas"], z["letras"], z["clase"]) for z in v["zonas"]]
                for k, v in PLANOS.items() if v.get("pasajeros") and v.get("zonas")})
# El piso de arriba del 747 numera aparte (81, 82...): tipo -> {zona: su primera fila}
DESDE = {k: {i: z["desde"] for i, z in enumerate(v.get("zonas") or []) if z.get("desde")} for k, v in PLANOS.items()}
# Genéricas, para dibujar un avión que no está en PLANOS: familia y forma según la cabina
_FAMILIA_GENERICA = {"_avioneta": "avioneta", "_ejecutivo": "privado", "_regional": "regional",
                     "_ancho": "widebody"}
_FORMA_GENERICA = {
    "avioneta": ({"ancho": 0.35, "nariz": "avioneta", "cola": "normal"},
                 {"tipo": "alta", "desde_fila": 1, "hasta_fila": 1}, {"donde": "nariz", "n": 1, "helice": True}),
    "privado": ({"ancho": 0.5, "nariz": "jet", "cola": "T"},
                {"tipo": "baja", "desde_fila": 2, "hasta_fila": 3}, {"donde": "cola", "n": 2, "helice": False}),
    "regional": ({"ancho": 0.75, "nariz": "jet", "cola": "normal"},
                 {"tipo": "baja", "desde_fila": 7, "hasta_fila": 12}, {"donde": "ala", "n": 2, "helice": False}),
    "narrowbody": ({"ancho": 1.0, "nariz": "jet", "cola": "normal"},
                   {"tipo": "baja", "desde_fila": 10, "hasta_fila": 16}, {"donde": "ala", "n": 2, "helice": False}),
    "widebody": ({"ancho": 1.45, "nariz": "jet", "cola": "normal"},
                 {"tipo": "baja", "desde_fila": 10, "hasta_fila": 20}, {"donde": "ala", "n": 2, "helice": False}),
}


def cabina_para(tipo, categoria=None, mtow_lb=None, aerolinea=None):
    """La cabina del mapa: la de esa aerolínea si tiene una propia ("A339/avianca"), la del tipo si está en CABINAS; si no, una genérica según la
    categoría del avión (por su peso). None = la por defecto (sin saber nada del avión)."""
    propia = "%s/%s" % (tipo, aerolinea)
    if propia in CABINAS:
        return propia
    if tipo in CABINAS:
        return tipo
    if categoria == "privado":
        return "_avioneta" if 0 < (_num(mtow_lb, 0) or 0) <= MTOW_AVIONETA_LB else "_ejecutivo"
    return {"turbohelice": "_regional", "regional": "_regional", "widebody": "_ancho"}.get(categoria)


def plano_para(tipo, categoria=None, mtow_lb=None, aerolinea=None):
    """Lo que la página necesita para dibujar la cabina del avión: el plano real si está en
    PLANOS; si no, uno genérico con las zonas de cabina_para (misma forma de datos, con
    `generica` en true)."""
    for clave in ("%s/%s" % (tipo, aerolinea), tipo):
        if clave in PLANOS:
            return dict(PLANOS[clave], tipo=tipo, generica=False)
    clave = cabina_para(tipo, categoria, mtow_lb) or CABINA_DEFECTO
    familia = _FAMILIA_GENERICA.get(clave, "narrowbody")
    fuselaje, alas, motores = _FORMA_GENERICA[familia]
    nombre = NOMBRE_CABINA.get(clave) or flota.TIPOS.get(clave, {}).get("nombre") or clave
    return {"tipo": tipo, "nombre": nombre, "familia": familia, "fuselaje": dict(fuselaje),
            "alas": dict(alas), "motores": dict(motores),
            "zonas": [{"clase": c, "filas": f, "letras": l} for f, l, c in CABINAS[clave]],
            "salidas": ["proa", "popa"], "servicios": [], "pasajeros": True, "generica": True}


# Pasajeros por peso: la carga útil del avión (total − vacío − combustible) dividida por lo
# que pesa cada uno con su maleta (~104 kg, lo que usan el FBW A320 y la mayoría de las EFB).
# Con menos de un pasajero de carga útil (avión sin cargar), se llena según la hora.
LB_POR_PAX = 230
# Ocupación según la hora local de salida: llenos a primera hora y al final de la tarde,
# medio vacíos de madrugada. (desde la hora, rango)
OCUPACION_HORA = [(0, (0.30, 0.55)), (5, (0.60, 0.80)), (6, (0.85, 1.00)), (10, (0.60, 0.82)),
                  (16, (0.85, 1.00)), (21, (0.50, 0.75))]


def ocupacion_para(hora_seg):
    """Rango de ocupación para la hora local (segundos del día); sin hora, OCUPACION."""
    h = _num(hora_seg)
    if h is None:
        return OCUPACION
    h = (h % 86400) / 3600
    rango = OCUPACION_HORA[0][1]
    for desde, r in OCUPACION_HORA:
        if h >= desde:
            rango = r
    return rango


def asientos_de(tipo):
    """Todos los asientos de la cabina del tipo, de adelante hacia atrás: ["1A", "1C"...]."""
    fila, todos = 0, []
    for i, (filas, letras, _) in enumerate(CABINAS.get(tipo, CABINAS[CABINA_DEFECTO])):
        desde = DESDE.get(tipo, {}).get(i)
        for n in range(filas):
            if not desde:
                fila += 1
            todos += ["%d%s" % (desde + n if desde else fila, l) for l in letras if l != "_"]
    return todos
CARACTER = 18                # ± puntos de humor de cada pasajero respecto del grupo
# Personalidades de los pasajeros: cada asiento recibe un arquetipo según `peso`, su carácter
# nace dentro de `sesgo` (-18..+18) y `triggers` indica ante qué claves de comentario suele
# hablar primero ese tipo de pasajero (con fallback a toda la cabina si ninguno coincide).
PERSONALIDADES = {
    "frecuente":  {"etiqueta": "Viajero frecuente",      "peso": 15, "sesgo": (-2, 10),
                   "triggers": ("aterrizaje_muy_suave", "aterrizaje_suave", "aterrizaje_firme",
                                "llegada_bien", "llegada_normal", "despegue_pista")},
    "turista":    {"etiqueta": "Turista",                "peso": 16, "sesgo": (2, 16),
                   "triggers": ("despegue", "servicio", "aterrizaje_muy_suave", "llegada_bien")},
    "ejecutivo":  {"etiqueta": "Ejecutivo",              "peso": 11, "sesgo": (-10, 4),
                   "triggers": ("servicio", "rodaje_rapido", "llegada_bien", "llegada_normal",
                                "llegada_mal", "despegue_pista")},
    "nervioso":   {"etiqueta": "Nervioso",               "peso": 10, "sesgo": (-18, -6),
                   "triggers": ("turbulencia", "banco", "banco_fuerte", "caida",
                                "motor_y_al_aire", "rebote", "aterrizaje_duro", "aterrizaje_muy_duro")},
    "exigente":   {"etiqueta": "Exigente",               "peso": 7,  "sesgo": (-18, -8),
                   "triggers": ("aterrizaje_firme", "aterrizaje_duro", "aterrizaje_muy_duro",
                                "rebote", "llegada_mal", "banco", "rodaje_rapido")},
    "durmiente":  {"etiqueta": "Durmiente",              "peso": 7,  "sesgo": (6, 18),
                   "triggers": ("aterrizaje_duro", "aterrizaje_muy_duro", "rebote",
                                "banco_fuerte", "aterrizaje_muy_suave")},
    "impaciente": {"etiqueta": "Impaciente",             "peso": 6,  "sesgo": (-14, -2),
                   "triggers": ("despegue_pista", "rodaje_rapido", "motor_y_al_aire",
                                "llegada_mal", "llegada_normal", "servicio")},
    "medico":     {"etiqueta": "Médico a bordo",         "peso": 3,  "sesgo": (0, 12),
                   "triggers": ("turbulencia", "banco_fuerte", "caida",
                                "aterrizaje_duro", "aterrizaje_muy_duro")},
    "familia":    {"etiqueta": "Familia con niños",      "peso": 9,  "sesgo": (-4, 12),
                   "triggers": ("despegue", "servicio", "turbulencia", "aterrizaje_muy_suave", "llegada_bien")},
    "chistoso":   {"etiqueta": "Relajado / chistoso",    "peso": 7,  "sesgo": (4, 18),
                   "triggers": ("despegue", "despegue_pista", "servicio", "aterrizaje_muy_suave", "llegada_bien")},
    "esceptico":  {"etiqueta": "Escéptico / quejumbroso", "peso": 5, "sesgo": (-16, -4),
                   "triggers": ("turbulencia", "banco", "rodaje_rapido", "aterrizaje_firme", "llegada_mal")},
    "fanatico":   {"etiqueta": "Entusiasta de aviación", "peso": 4,  "sesgo": (6, 18),
                   "triggers": ("despegue", "despegue_pista", "aterrizaje_muy_suave", "aterrizaje_suave",
                                "motor_y_al_aire")},
}
# Rango de edad por arquetipo y géneros posibles para cada asiento (generados de forma
# determinista en _llenar() con la semilla del vuelo).
EDAD_RANGO = {
    "ejecutivo": (28, 62),
    "medico": (28, 68),
    "frecuente": (25, 65),
    "exigente": (30, 72),
    "turista": (18, 75),
    "nervioso": (18, 74),
    "durmiente": (18, 70),
    "impaciente": (20, 62),
    "familia": (26, 52),
    "chistoso": (20, 58),
    "esceptico": (32, 74),
    "fanatico": (18, 60),
}
GENEROS = ("F", "M")
NINO = 13                    # por debajo de esta edad es un niño
# Eventos raros de cabina: como mucho uno por vuelo (`evento_raro_usado`). Las probabilidades
# son por ventana de ~30 min de vuelo (`EVENTO_RARO_VENTANA_S`); `EVENTO_RARO_ESCALA` permite
# desactivarlos en pruebas (conftest la pone en 0) salvo donde se prueban explícitamente.
EVENTO_RARO_ESCALA = 1.0
EVENTO_RARO_VENTANA_S = 1800.0
EVENTOS_RAROS = {
    "desmayo": {
        "titulo": "Emergencia médica en cabina",
        "prob": 0.005,
        "fases": ("crucero", "descenso"),
        "requiere_desvio": True,
        "bonus_si_hay_medico": True,
        "prefiere": None,
        "humor": -14,
        "humor_con_medico": -6,
    },
    "crisis_panico": {
        "titulo": "Crisis de pánico en cabina",
        "prob": 0.006,
        "fases": ("ascenso", "crucero"),
        "requiere_desvio": False,
        "bonus_si_hay_medico": False,
        "prefiere": "nervioso",
        "humor": -10,
    },
    "pasajero_conflictivo": {
        "titulo": "Pasajero conflictivo a bordo",
        "prob": 0.004,
        "fases": ("crucero",),
        "requiere_desvio": True,
        "bonus_si_hay_medico": False,
        "prefiere": "exigente",
        "humor": -12,
    },
    # Lo pidió el usuario: más o menos una vez cada mil vuelos. Siempre resulta falsa: se avisa, se revisa la cabina, se
    # aterriza y, ya parados, los expertos no encuentran nada (`_cerrar_amenaza`). Nunca hay nada de verdad a bordo
    "amenaza": {
        "titulo": "Amenaza contra el vuelo",
        "prob": 0.0005,
        "fases": ("crucero",),
        "requiere_desvio": True,
        "bonus_si_hay_medico": False,
        "prefiere": None,
        "humor": -14,
    },
}
AMENAZA_REVISION_S = 45.0     # s quieto en tierra hasta que dan el avión por seguro
DESEMBARQUE_PAX_POR_S = 2.5   # pasajeros por segundo de sim al desembarcar en puerta
# Servicio a bordo interactivo (Fase 1): habilitado en crucero estable en vuelos >= 40 min
ESTADOS_SERVICIO = ("NO_INICIADO", "OFRECIENDO_BEBIDA_SNACK", "SERVICIO_COMPLETADO", "SUSPENDIDO_TURBULENCIA")
SERVICIO_DURACION_MIN = 40.0
SERVICIO_DURACION_S = 180.0
MESA_PUESTA_S = 1500.0        # s de sim que se queda la comida en la mesa antes de que la recojan
T_COMIDA = 360.0              # s de sim entre el anuncio del servicio y el primer comentario de la comida
# Máquina de estados de emergencia y umbrales de incidente/impacto (Fase 2)
ESTADOS_EMERGENCIA = ("NORMAL", "PRECAUCION", "EMERGENCIA_ACTIVA", "EVACUACION_IMPACTO")
_NIVEL_EMERGENCIA = {e: i for i, e in enumerate(ESTADOS_EMERGENCIA)}
TOQUE_DURO_FPM = 600.0
IMPACTO_FPM = 1100.0
DESCENSO_CRITICO_VS = -4500.0
G_FORCE_CRITICA = 2.2
T_GOLPE_G = 2.0              # s reales para creerle a una lectura suelta de fuerza G (ver _golpe_de_g)
# Cabina Viva (micrófono del capitán): 8 categorías claras, memoria corta de anuncios,
# micro-charlas cruzadas (~30%) y anti-repetición estricta (prohibidas muletillas robóticas).
PROB_MICRO_CHARLA = 0.30
MEMORIA_ANUNCIOS_MAX = 5
PROHIBIDAS_VOZ = (
    "gracias por la actualizacion, capitan",
    "gracias por la actualizacion capitan",
    "se agradece que nos mantengan informados",
    "gracias por mantenernos informados",
)
_MULETILLAS_RUIDO = {"eh", "ehm", "mmm", "mm", "uh", "um", "ah", "oh", "alo", "aló", "si", "no", "ok", "test", "probando"}

INTENCIONES_VOZ = [
    ("emergencia_incidente", (
        "emergencia", "mayday", "evacu", "fuego", "humo", "falla", "motor", "desvi",
        "forzoso", "oxigeno", "mascarilla", "descenso rapido", "emergencia medica",
        "emergency", "evacuate", "divert", "medical",
    )),
    ("turbulencia_mal_clima", (
        "turbulen", "bache", "tormenta", "mal tiempo", "mal clima", "sacud",
        "viento", "lluvia", "nubosidad", "movimiento fuerte", "bumpy", "storm", "rough air",
    )),
    ("seguridad_cabina", (
        "cinturon", "mesita", "mesa", "cortina", "persiana", "respaldo", "puertas",
        "armar", "tripulacion a sus puestos", "posicion de aterrizaje", "equipaje de mano",
        "seatbelt", "tray table", "cabin crew", "doors to",
    )),
    ("retraso_demora", (
        "retras", "demor", "congestion", "espera", "trafico", "mantenimiento", "plataforma",
        "delay", "holding", "llegar tarde", "llegaremos tarde", "un poco tarde", "mas tarde",
    )),
    ("datos_vuelo", (
        "altitud", "pies", "velocidad", "nudos", "kilometro", "grados", "temperatura",
        "clima", "despejad", "estimad", "minutos", "hora local", "sobrevolando", "ruta",
        "crucero", "descenso", "aterrizaremos", "llegaremos", "a tiempo", "altitude", "feet",
        "knots", "weather", "local time", "eta",
    )),
    ("saludo_despedida", (
        "bienvenid", "buenos dias", "buenas tardes", "buenas noches", "hasta luego",
        "buen viaje", "feliz estadia", "gracias por volar", "placer tenerlos", "welcome",
        "good morning", "good afternoon", "good evening", "thank you for flying",
    )),
]

SYSTEM_PROMPT_CABINA = (
    'Eres el motor narrativo "Cabina Viva" de un vuelo comercial en MSFS 2020.\n'
    "Recibes lo que dijo el piloto por el PA, la fase del vuelo, el ánimo (0-100) y los últimos anuncios del piloto.\n\n"
    "REGLAS ESTRICTAS:\n"
    "1. Clasifica primero la intención en UNA sola de estas 8 claves:\n"
    "   saludo_despedida | datos_vuelo | seguridad_cabina | turbulencia_mal_clima | "
    "retraso_demora | emergencia_incidente | broma_casual_random | sin_sentido_ruido.\n"
    "   - Si el piloto hace una pregunta personal, chiste o comentario fuera de protocolo (ej. color favorito, música, comida), "
    "clasifica SIEMPRE como broma_casual_random. Jamás respondas como anuncio formal.\n"
    "   - Si el texto parece audio cortado o sin sentido, usa sin_sentido_ruido.\n"
    "2. Responde como pasajeros reales en cabina (español natural), nunca robóticos.\n"
    "   - Contesta a LO QUE DIJO el piloto, con algo propio de esa persona (a qué viaja, su familia, su manía, un chiste). Nada que sirva igual para cualquier anuncio.\n"
    "   - La gente va contenta de viajar: por defecto buen ánimo y curiosidad. Una queja solo si hay un motivo real, y con gracia.\n"
    "   - Elige a quién habla de la lista \"A bordo\" y pon su \"asiento\"; que hable según su edad, sexo y carácter. Quien ya habló se acuerda de lo que dijo y de lo que el piloto le contestó.\n"
    "   - Si el piloto habla de alguien sin nombrarlo (\"el que tenía miedo\", \"el del tinto\"), búscalo en la conversación: contesta esa persona.\n"
    "   - Si el piloto le contesta a la pregunta de alguien, la primera reacción es de esa persona y tiene que ver con la respuesta.\n"
    "   - A veces (1 de cada 4) puede devolverle al piloto una pregunta corta, para seguir la charla.\n"
    "   - Frases cortas (1 a 2 oraciones breves), con comas y puntos bien marcados para pausas naturales en TTS e iPad. Cero párrafos apelmazados.\n"
    '   - PROHIBIDO usar muletillas como "Gracias por la actualización, capitán" o "Se agradece que nos mantengan informados".\n'
    "   - Si la memoria reciente contradice el anuncio actual (ej. antes dijo buen clima y ahora hay turbulencia), haz una referencia breve y natural.\n"
    "   - Respeta TODOS los hechos_confirmados del vuelo (estatus Diamond/VIP, roles declarados, promesas del piloto, último emisor). JAMÁS contradigas un hecho ya confirmado.\n"
    "   - Si el piloto nombra a un pasajero que SÍ está a bordo, contesta ese pasajero manteniendo su asiento, tono y tensión; si NO está a bordo, nadie finge ser ese nombre: responde otro con humor de cobertura aclarando que no hay nadie con ese nombre.\n"
    "   - Trata bromas, sarcasmo o piques de cabina como broma_casual_random, NUNCA como amenaza grave ni emergencia si no hay señal real de fallo o peligro.\n"
    "   - Respeta el nivel de tono_humor indicado (familiar | broma_cabina | crudo_controlado; sin groserías pesadas ni insultos discriminatorios) y usa como máximo 1 a 2 modismos suaves de la región del vuelo para que el TTS en iPad suene natural y claro.\n"
    "3. Arquetipos válidos: " + ", ".join(PERSONALIDADES) + ".\n"
    "4. Varía longitud y ritmo: mezcla reacciones muy breves (4-6 palabras) con comentarios cotidianos (12-20 palabras), humor seco o dudas prácticas.\n"
    '5. Micro-charla (~30% de las veces): si micro_charla es true, genera 2 reacciones donde la segunda tiene "responde_a": 0 y le contesta al primer pasajero.\n'
    "6. Adapta el tono al estado_emergencia actual (NORMAL/PRECAUCION/EMERGENCIA_ACTIVA/EVACUACION_IMPACTO), al clima real y al ancla del vuelo (aeronave, ruta/destino, país, hora local/ETA) sin inventar otros lugares. Si hay niebla o visibilidad baja, JAMÁS elogies la vista ni la ciudad; si no hay lluvia/precipitación en el clima real, JAMÁS menciones gotas ni lluvia activa. delta_humor es un entero entre -25 y +15.\n"
    'Responde SOLO con JSON válido: {"intencion":"...","delta_humor":0,"micro_charla":false,'
    '"reacciones":[{"asiento":"...","personalidad":"...","tono":"bien|mal","texto":"...","responde_a":null}]}'
)


# Cabina Viva Autónoma: comentarios espontáneos por telemetría/entorno con cooldowns
# inteligentes (sin spamear en 1x ni 4x). En pruebas conftest pone ESPONTANEO_ESCALA en 0.
ESPONTANEO_ESCALA = 1.0
COOLDOWN_ESPONTANEO_CRUCERO = 65.0   # s reales entre comentarios espontáneos en crucero
COOLDOWN_ESPONTANEO_ACTIVO = 28.0    # s reales en fases activas (ascenso, descenso, aprox)
COOLDOWN_HITO_RUTA_S = 110.0         # s reales mínimos entre hitos de distancia/ETA en crucero largo
ESPONTANEO_MEMORIA_MAX = 10          # últimos 10 disparadores para anti-repetición
TRAMOS_HISTORIAL_MAX = 5             # tope de tramos encadenados recordados en sesión

# Reloj dual (Fase 8): constantes del reloj del simulador (segundos del día 0..86399)
ESCALA_MIN_SIM_S = 1800              # 30 min mínimo de escala en puerta
ESCALA_MARGEN_SIM_S = 900            # 15 min de margen tolerado (25-45+ min suave)
ESCALA_TOLERANCIA_INF_S = 1500       # 25 min umbral inferior suave de escala
ESCALA_MAX_SIM_S = 21600             # 6 h tope de escala en puerta
DELTA_NORMAL_MAX_S = 300             # 5 min avance normal del vuelo
SALTO_EXTREMO_SIM_S = 43200          # 12 h: deltas mayores son anomalía/reinicio


def evaluar_salto_hora_sim(sim_anterior, sim_nuevo, en_tierra=False, parking_confirmado=False):
    """Clasifica de forma segura un cambio en el reloj del simulador (`sim_time_s` en 0..86399)
    separado del reloj monotónico. Maneja cruce de medianoche, adelantos de escala en parking,
    saltos hacia atrás, saltos extremos (>12 h) y entradas corruptas sin lanzar excepciones."""
    if isinstance(sim_nuevo, bool) or sim_nuevo is None:
        return {"tipo": "invalido", "aceptar": False, "delta_s": 0.0, "escala_min": None,
                "escala_cumplida": False, "sim_time_s": sim_anterior, "alerta": "Hora del simulador inválida"}
    nuevo = _num(sim_nuevo)
    if nuevo is None or nuevo < 0.0:
        return {"tipo": "invalido", "aceptar": False, "delta_s": 0.0, "escala_min": None,
                "escala_cumplida": False, "sim_time_s": sim_anterior, "alerta": "Hora del simulador inválida"}

    ant = _num(sim_anterior) if not isinstance(sim_anterior, bool) else None
    if ant is None or ant < 0.0 or ant >= 86400.0:
        if nuevo >= 86400.0:
            return {"tipo": "salto_extremo", "aceptar": False, "delta_s": 0.0, "escala_min": None,
                    "escala_cumplida": False, "sim_time_s": None, "alerta": "Hora inicial fuera de rango"}
        return {"tipo": "inicial", "aceptar": True, "delta_s": 0.0, "escala_min": None,
                "escala_cumplida": False, "sim_time_s": float(nuevo), "alerta": None}

    if nuevo >= 86400.0:
        raw_d = nuevo - ant
        if raw_d > SALTO_EXTREMO_SIM_S or nuevo >= 86400.0 * 2:
            return {"tipo": "salto_extremo", "aceptar": False, "delta_s": 0.0, "escala_min": None,
                    "escala_cumplida": False, "sim_time_s": float(ant), "alerta": "Salto extremo de hora (>12 h) ignorado"}
        nuevo_mod = float(nuevo % 86400.0)
        delta_fwd = float(raw_d)
        delta_bwd = 0.0
    else:
        nuevo_mod = float(nuevo)
        delta_fwd = float((nuevo_mod - ant) % 86400.0)
        delta_bwd = float((ant - nuevo_mod) % 86400.0)

    if delta_fwd == 0.0:
        return {"tipo": "normal", "aceptar": True, "delta_s": 0.0, "escala_min": None,
                "escala_cumplida": False, "sim_time_s": nuevo_mod, "alerta": None}

    if delta_fwd > SALTO_EXTREMO_SIM_S and 0.0 < delta_bwd <= ESCALA_MAX_SIM_S:
        return {"tipo": "salto_atras", "aceptar": False, "delta_s": 0.0, "escala_min": None,
                "escala_cumplida": False, "sim_time_s": float(ant), "alerta": "Salto de hora hacia atrás ignorado"}

    if delta_fwd > SALTO_EXTREMO_SIM_S:
        return {"tipo": "salto_extremo", "aceptar": False, "delta_s": 0.0, "escala_min": None,
                "escala_cumplida": False, "sim_time_s": float(ant), "alerta": "Salto extremo de hora (>12 h) ignorado"}

    if delta_fwd <= DELTA_NORMAL_MAX_S:
        return {"tipo": "normal", "aceptar": True, "delta_s": round(delta_fwd, 2), "escala_min": None,
                "escala_cumplida": False, "sim_time_s": nuevo_mod, "alerta": None}

    if not en_tierra:
        return {"tipo": "adelanto_en_vuelo", "aceptar": True, "delta_s": round(delta_fwd, 2), "escala_min": None,
                "escala_cumplida": False, "sim_time_s": nuevo_mod, "alerta": None}

    if parking_confirmado and ESCALA_TOLERANCIA_INF_S <= delta_fwd <= ESCALA_MAX_SIM_S:
        return {"tipo": "escala_completada", "aceptar": True, "delta_s": round(delta_fwd, 2),
                "escala_min": round(delta_fwd / 60.0, 1), "escala_cumplida": True,
                "sim_time_s": nuevo_mod, "alerta": None}

    if not parking_confirmado:
        return {"tipo": "adelanto_en_tierra_sin_parking", "aceptar": True, "delta_s": round(delta_fwd, 2),
                "escala_min": None, "escala_cumplida": False, "sim_time_s": nuevo_mod, "alerta": None}

    if delta_fwd < ESCALA_TOLERANCIA_INF_S:
        return {"tipo": "escala_parcial", "aceptar": True, "delta_s": round(delta_fwd, 2),
                "escala_min": round(delta_fwd / 60.0, 1), "escala_cumplida": False,
                "sim_time_s": nuevo_mod, "alerta": None}

    return {"tipo": "adelanto_largo_tierra", "aceptar": True, "delta_s": round(delta_fwd, 2),
            "escala_min": round(delta_fwd / 60.0, 1), "escala_cumplida": False,
            "sim_time_s": nuevo_mod, "alerta": None}

# Umbrales generales de clasificación operativa de escalas (sin listas fijas de aeropuertos)
RUTA_LARGA_NM = 350.0                # >= 350 NM se considera troncal / conexión
RUTA_LARGA_MIN = 90.0                # >= 90 min se considera troncal / conexión
RUTA_CORTA_NM = 180.0                # < 180 NM sin hub/pista larga -> regional
RUTA_CORTA_MIN = 50.0                # < 50 min sin hub/pista larga -> regional
PISTA_HUB_M = 2400.0                 # >= 2400 m: pista de jets troncales / conexión
PISTA_REGIONAL_M = 1900.0            # < 1900 m: pista regional / terminal corta


def _meta_aeropuerto(ref):
    """Consulta metadatos reales del aeropuerto (tipo, pista_max_m, país) en el catálogo del
    proyecto (`despacho.aeropuerto` y `navdata.NAV`) sin inventar datos si faltan."""
    if isinstance(ref, dict):
        return ref
    cod = str(ref or "").strip().upper()
    if not cod:
        return None
    try:
        from . import despacho
        ap = despacho.aeropuerto(cod)
        if isinstance(ap, dict):
            return ap
    except Exception:
        pass
    try:
        from . import navdata
        for a in navdata.NAV.get("airports") or ():
            if (a.get("icao") or "").strip().upper() == cod:
                rws = a.get("runways") or ()
                pista_m = max((_num(r.get("len_m"), 0.0) or 0.0 for r in rws), default=None)
                return {
                    "icao": cod,
                    "tipo": a.get("type"),
                    "pista_max_m": pista_m if (pista_m and pista_m > 0) else None,
                    "pais": a.get("country"),
                    "ciudad": a.get("city"),
                }
    except Exception:
        pass
    return None


def clasificar_ruta_escala(origen=None, destino=None, distancia_nm=None, duracion_min=None,
                           aeropuerto_dest=None, aeropuerto_orig=None):
    """Clasifica el peso operativo de la ruta previa (`hub_conexion`, `regional_terminal` o
    `estandar`) usando exclusivamente datos reales: tipo de aeropuerto, longitud de pista,
    vuelo internacional, distancia NM y duración (sin listas hardcodeadas de ICAOs)."""
    nm = _num(distancia_nm)
    dur = _num(duracion_min)
    es_largo = bool((nm is not None and nm >= RUTA_LARGA_NM) or (dur is not None and dur >= RUTA_LARGA_MIN))

    ap_dest = _meta_aeropuerto(aeropuerto_dest if aeropuerto_dest is not None else destino)
    ap_orig = _meta_aeropuerto(aeropuerto_orig if aeropuerto_orig is not None else origen)

    tipo_ap = (ap_dest.get("tipo") or ap_dest.get("type") or "").strip().lower() if ap_dest else ""
    pista_m = _num(ap_dest.get("pista_max_m")) if ap_dest else None
    if pista_m is None and ap_dest and ap_dest.get("runways"):
        pistas = [_num(r.get("len_m")) for r in ap_dest["runways"] if _num(r.get("len_m"))]
        pista_m = max(pistas) if pistas else None

    pais_dest = str((ap_dest or {}).get("pais") or (ap_dest or {}).get("country") or "").strip().upper()
    pais_orig = str((ap_orig or {}).get("pais") or (ap_orig or {}).get("country") or "").strip().upper()
    if pais_orig and pais_dest:
        es_internacional = (pais_orig != pais_dest)
    else:
        o_cod = str(origen or (ap_orig or {}).get("icao") or "").strip().upper()
        d_cod = str(destino or (ap_dest or {}).get("icao") or "").strip().upper()
        if len(o_cod) == 4 and o_cod.isalpha() and len(d_cod) == 4 and d_cod.isalpha():
            po = o_cod[0] if o_cod[0] in ("K", "C", "Y", "Z") else o_cod[:2]
            pd = d_cod[0] if d_cod[0] in ("K", "C", "Y", "Z") else d_cod[:2]
            es_internacional = (po != pd)
        else:
            es_internacional = False

    if es_largo or es_internacional or tipo_ap == "large_airport" or (pista_m is not None and pista_m >= PISTA_HUB_M):
        cat = "hub_conexion"
    elif (tipo_ap == "small_airport"
          or (pista_m is not None and pista_m < PISTA_REGIONAL_M)
          or (tipo_ap == "medium_airport" and (pista_m is None or pista_m < PISTA_HUB_M))
          or (nm is not None and nm < RUTA_CORTA_NM)
          or (dur is not None and dur < RUTA_CORTA_MIN)):
        cat = "regional_terminal"
    else:
        cat = "estandar"

    dest_raw = str(destino or (ap_dest or {}).get("icao") or "").strip()
    return {
        "categoria": cat,
        "destino_ref": dest_raw or None,
        "es_largo": es_largo,
        "es_internacional": es_internacional,
        "tipo_aeropuerto": tipo_ap or None,
        "pista_max_m": round(pista_m, 1) if pista_m is not None else None,
    }

def clasificar_clima(muestra=None, metar=None):
    """Clasifica el clima real desde METAR y/o telemetría SimConnect en etiquetas claras.
    Devuelve None (fallback neutral) si no hay datos climáticos ni METAR."""
    m = muestra or {}
    raw_metar = (metar or m.get("metar") or "").strip().upper()
    wind_kt = _num(m.get("wind_kt"))
    wind_dir = _num(m.get("wind_dir"))
    hdg = _num(m.get("heading"))
    xwind = _num(m.get("crosswind_kt"))
    vis_m = _num(m.get("visibility_m"))
    vis_sm = _num(m.get("vis_sm"))
    precip = m.get("precip")
    temp_c = _num(m.get("temp_c"))

    if vis_m is None and vis_sm is not None:
        vis_m = vis_sm * 1609.34
    if xwind is None and wind_kt is not None and wind_dir is not None and hdg is not None:
        xwind = abs(wind_kt * math.sin(math.radians(wind_dir - hdg)))

    # Parseo básico de METAR (viento, visibilidad, fenómenos TS/RA/DZ/FG/BR, temperatura)
    if raw_metar:
        mw = re.search(r"\b(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT\b", raw_metar)
        if mw:
            spd = float(mw.group(3) or mw.group(2))
            if wind_kt is None:
                wind_kt = spd
            if mw.group(1) != "VRB" and wind_dir is None:
                wind_dir = float(mw.group(1))
                if xwind is None and hdg is not None:
                    xwind = abs(wind_kt * math.sin(math.radians(wind_dir - hdg)))
        mv = re.search(r"\b(\d{4})\b", raw_metar)
        if mv and vis_m is None:
            v_num = int(mv.group(1))
            if v_num <= 9999 and not (1900 <= v_num <= 2100):
                vis_m = float(v_num)
        mt = re.search(r"\b(M?\d{2})/(M?\d{2})\b", raw_metar)
        if mt and temp_c is None:
            t_str = mt.group(1)
            temp_c = -float(t_str[1:]) if t_str.startswith("M") else float(t_str)

    hay_datos = bool(raw_metar) or any(v is not None for v in (wind_kt, xwind, vis_m, precip, temp_c))
    if not hay_datos:
        return None

    etiquetas = []
    if re.search(r"\b(?:\+|-|VC)?TS\w*\b|\+RA", raw_metar) or str(precip).lower() in ("tormenta", "storm", "thunder"):
        etiquetas.append("tormenta")
    if (xwind is not None and xwind >= 15.0) or (wind_kt is not None and wind_kt >= 28.0):
        etiquetas.append("viento_cruzado_fuerte")
    if re.search(r"\b(?:FG|BR|HZ|MIFG|BCFG)\b", raw_metar) or (vis_m is not None and vis_m < 3000.0):
        etiquetas.append("neblina_baja_visibilidad")
    if ("tormenta" not in etiquetas) and (
        re.search(r"\b(?:\+|-|VC)?(?:SH)?(?:RA|DZ|SN)\b", raw_metar)
        # Con un informe que no trae lluvia, la del juego no cuenta: la inventa estando parado (ver cielo.creible)
        or (isinstance(precip, (int, float)) and precip > 2 and not raw_metar)
        or (isinstance(precip, str) and precip.lower() in ("lluvia", "rain", "drizzle"))
    ):
        etiquetas.append("lluvia_ligera")
    if temp_c is not None and temp_c >= 36.0:
        etiquetas.append("calor_extremo")
    elif temp_c is not None and temp_c <= -5.0 and m.get("on_ground"):
        etiquetas.append("frio_extremo")
    if not etiquetas:
        etiquetas.append("despejado")

    return {
        "etiqueta": etiquetas[0],
        "etiquetas": etiquetas,
        "crosswind_kt": round(xwind, 1) if xwind is not None else None,
        "wind_kt": round(wind_kt, 1) if wind_kt is not None else None,
        "visibility_m": round(vis_m) if vis_m is not None else None,
        "temp_c": round(temp_c, 1) if temp_c is not None else None,
    }


_BRIEF_REGLAS = {
    "salida": [
        ("saludo", ("bienvenid", "buenos dias", "buenas tardes", "buenas noches", "hola", "damas", "caballeros", "welcome", "good morning", "good afternoon", "good evening")),
        ("destino", ("destino", "rumbo a", "hacia", "vuelo a", "volando a", "destination", "bound for", "flight to")),
        ("tiempo_o_altitud", ("minut", "hora", "pies", "altitud", "crucero", "nivel de vuelo", "altitude", "feet", "minutes", "hours")),
        ("clima", ("clima", "tiempo", "despejad", "lluvia", "nube", "turbulen", "temperatura", "grados", "weather", "clear", "rain", "wind")),
    ],
    "aproximacion": [
        ("fase_descenso", ("descen", "aproxim", "aterriz", "llegando", "bajando", "descent", "approach", "landing")),
        ("tiempo_restante", ("minut", "en breve", "pronto", "hora local", "minutes", "shortly", "local time")),
        ("clima_o_temp", ("clima", "tiempo", "temperatura", "grados", "lluvia", "neblina", "viento", "despejad", "weather", "degrees", "rain", "fog")),
        ("cinturones", ("cinturon", "mesita", "respaldo", "cortina", "tripulacion", "seatbelt", "tray", "cabin crew")),
    ],
}


def evaluar_brief_cabina(texto, tipo_brief, destino_real=None, clima_real=None):
    """Evalúa un brief de cabina (salida o aproximación) devolviendo checklist, puntaje (0-100)
    y bonus_confianza (o penalización si contradice el destino real)."""
    tipo = "aproximacion" if str(tipo_brief or "").strip().lower().startswith("aprox") else "salida"
    norm = flota.normalizar(texto or "")
    reglas = _BRIEF_REGLAS[tipo]
    dest_norm = flota.normalizar(destino_real or "")
    checklist = []
    cubiertos, faltantes = [], []

    destino_contradicho = False
    if dest_norm:
        m_dest = re.search(r"\b(?:hacia|rumbo a|destino|llegando a|aterrizando en|volando a)\s+([a-z]{3,20})\b", norm)
        if m_dest:
            mencionado = m_dest.group(1)
            ignorar = {"nuestro", "su", "el", "la", "los", "las", "pista", "puerta", "tierra", "unos", "un", "una"}
            if mencionado not in ignorar and mencionado not in dest_norm and dest_norm not in mencionado:
                destino_contradicho = True

    for nombre, claves in reglas:
        ok = any(k in norm for k in claves)
        if nombre == "destino" and dest_norm and dest_norm in norm:
            ok = True
        if nombre == "destino" and destino_contradicho:
            ok = False
        checklist.append({"item": nombre, "ok": ok})
        (cubiertos if ok else faltantes).append(nombre)

    puntaje = round(100 * len(cubiertos) / len(reglas)) if reglas else 0
    if destino_contradicho:
        puntaje = max(0, puntaje - 40)
        bonus = -6
    elif puntaje >= 75:
        bonus = 8
    elif puntaje >= 50:
        bonus = 3
    else:
        bonus = 0
    return {
        "tipo_brief": tipo,
        "checklist_brief": checklist,
        "cubiertos": cubiertos,
        "faltantes": faltantes,
        "puntaje_brief": puntaje,
        "bonus_confianza": bonus,
        "destino_contradicho": destino_contradicho,
    }


def _es_ruido_voz(texto, norm):
    """Detecta transcripciones rotas, audio cortado o solo muletillas."""
    if not norm or len(norm) < 3:
        return True
    palabras = [w for w in norm.split() if w]
    if not palabras:
        return True
    if len(palabras) == 1 and (palabras[0] in _MULETILLAS_RUIDO or len(palabras[0]) <= 2):
        return True
    if len(palabras) >= 3 and len(set(palabras)) == 1:
        return True
    if not re.search(r"[a-z]{2,}", norm):
        return True
    return False


def _detectar_referencia_cruzada(intencion, memoria_anuncios):
    """Busca contradicciones o repeticiones respecto a los últimos anuncios del piloto."""
    if not memoria_anuncios:
        return None
    recientes = memoria_anuncios[-4:]
    if intencion == "turbulencia_mal_clima":
        if any(m["intencion"] in ("datos_vuelo", "saludo_despedida")
               and any(w in flota.normalizar(m["texto"]) for w in ("despejad", "tranquil", "suave", "buen clima", "buen tiempo", "smooth"))
               for m in recientes):
            return "clima_contradicho"
    if intencion == "retraso_demora":
        if any(m["intencion"] == "datos_vuelo"
               and any(w in flota.normalizar(m["texto"]) for w in ("a tiempo", "adelant", "puntual", "on time"))
               for m in recientes):
            return "puntualidad_contradicha"
    if intencion == "broma_casual_random":
        if sum(1 for m in recientes if m["intencion"] == "broma_casual_random") >= 1:
            return "piloto_comediante"
    if intencion == "seguridad_cabina":
        if any(m["intencion"] == "seguridad_cabina" for m in recientes):
            return "repeticion_seguridad"
    return None


def _es_frase_prohibida(texto):
    norm = flota.normalizar(texto or "")
    return any(p in norm for p in PROHIBIDAS_VOZ)


def clasificar_anuncio_voz(texto, memoria_anuncios=None, humor=HUMOR_BASE):
    """Clasifica un anuncio del capitán en 8 categorías (Cabina Viva). Preguntas casuales o
    bromas van a `broma_casual_random`, nunca a un fallback formal robótico."""
    raw = (texto or "").strip()
    norm = flota.normalizar(raw)
    if _es_ruido_voz(raw, norm):
        intencion = "sin_sentido_ruido"
    else:
        intencion = None
        for nombre, palabras in INTENCIONES_VOZ:
            if any(p in norm for p in palabras):
                intencion = nombre
                break
        if intencion is None:
            # Cualquier pregunta casual, broma o frase fuera de protocolo va a broma_casual_random
            intencion = "broma_casual_random"
    cat = CABINA_VIVA["categorias"][intencion]
    delta = cat["delta_humor"]
    # Si el vuelo viene muy tenso, una broma tiene efecto más moderado
    if intencion == "broma_casual_random" and humor < 45:
        delta = 1
    ref = _detectar_referencia_cruzada(intencion, memoria_anuncios or ())
    return {
        "intencion": intencion,
        "tono": cat["tono"],
        "delta_humor": delta,
        "perfiles": tuple(cat["perfiles"]),
        "reacciones": tuple(cat["frases"]),
        "n": 1 if intencion == "sin_sentido_ruido" else 2,
        "referencia": ref,
    }


# Respaldo opcional por IA (v2 sobre /api/anuncio_voz): si el cliente pide modo="ia" y hay
# GEMINI_API_KEY o GROQ_API_KEY en el entorno, pide JSON estricto y acota delta_humor a
# -25..+15. Ante cualquier fallo (sin clave, red, timeout, JSON inválido) cae a local.
IA_DELTA_MIN, IA_DELTA_MAX = -25, 15
IA_VOZ_TIMEOUT_S = 10.0
IA_VOZ_MAX_REACCIONES = 3
# El alias no caduca, los modelos con número sí. El "flash" grande no contestaba ni en 40 s (2026-12-23)
IA_GEMINI_MODEL = "gemini-flash-lite-latest"
IA_GROQ_MODEL = "qwen/qwen3.8-27b"     # contesta más como persona que el gpt-oss chico
# Los que Groq ofrece al 2026-12-23. Los cuatro respaldos de antes ya no existían: al gastarse el cupo del
# primero (100 preguntas al día, 8.000 tokens por minuto, por modelo) no contestaba nadie.
IA_GROQ_MODELOS_RESPALDO = (
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
)
_groq_modelo_activo = None
IA_USER_AGENT = "MSFS-Live-Companion/1.0"
API_KEYS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "api_keys.env")


def _obtener_api_key(nombre):
    """Lee la API key desde os.environ y, si no está en el proceso actual, desde data/api_keys.env."""
    v = (os.environ.get(nombre) or "").strip()
    if v:
        return v
    if not API_KEYS_FILE or not os.path.isfile(API_KEYS_FILE):
        return ""
    try:
        with open(API_KEYS_FILE, encoding="utf-8") as f:
            for linea in f:
                s = linea.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, val = s.split("=", 1)
                if k.strip() == nombre:
                    return val.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _config_ia_voz():
    """Devuelve (proveedor, api_key) si hay GROQ_API_KEY o GEMINI_API_KEY configurada. Groq primero: tiene
    tres modelos de repuesto con su propio cupo, y el de Gemini queda para lo que Groq no hace."""
    q = _obtener_api_key("GROQ_API_KEY")
    if q:
        return "groq", q
    g = _obtener_api_key("GEMINI_API_KEY")
    if g:
        return "gemini", g
    return None, None


def _parsear_respuesta_ia(raw):
    """Valida y normaliza el JSON devuelto por el modelo (estricto; ValueError si no sirve)."""
    if isinstance(raw, str):
        s = raw.strip()
        if s.startswith("```"):
            s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE).strip()
        data = json.loads(s)
    elif isinstance(raw, dict):
        data = raw
    else:
        raise ValueError("Respuesta IA no es JSON")
    if not isinstance(data, dict):
        raise ValueError("JSON raíz debe ser un objeto")
    intencion = str(data.get("intencion") or "").strip()[:40]
    if not intencion:
        raise ValueError("Falta intencion")
    delta_raw = _num(data.get("delta_humor"))
    if delta_raw is None:
        raise ValueError("Falta delta_humor numérico")
    delta = max(IA_DELTA_MIN, min(IA_DELTA_MAX, int(round(delta_raw))))
    tono = data.get("tono")
    if tono not in ("bien", "mal"):
        tono = "mal" if delta < 0 else "bien"
    reacs_raw = data.get("reacciones")
    if not isinstance(reacs_raw, list):
        raise ValueError("Falta lista reacciones")
    reacciones = []
    for item in reacs_raw[:IA_VOZ_MAX_REACCIONES]:
        if not isinstance(item, dict):
            continue
        txt = _formatear_ritmo_tts(str(item.get("texto") or "").strip()[:220])
        if not txt or _es_frase_prohibida(txt):
            continue
        pers = str(item.get("personalidad") or "").strip().lower()
        t_item = item.get("tono") if item.get("tono") in ("bien", "mal") else tono
        resp_a = item.get("responde_a")
        resp_idx = resp_a if isinstance(resp_a, int) and resp_a >= 0 else None
        reacciones.append({
            "personalidad": pers if pers in PERSONALIDADES else None,
            "tono": t_item,
            "texto": txt,
            "responde_a": resp_idx,
        })
        if item.get("asiento"):
            reacciones[-1]["asiento"] = str(item["asiento"]).strip().upper()
    if not reacciones:
        raise ValueError("Sin reacciones válidas")
    micro = bool(data.get("micro_charla")) or any(r["responde_a"] is not None for r in reacciones)
    return {"intencion": intencion, "tono": tono, "delta_humor": delta,
            "micro_charla": micro, "reacciones": reacciones}


def _modelos_groq():
    """Orden de modelos Groq a intentar: GROQ_MODEL (env/api_keys.env), último activo y respaldos."""
    candidatos = []
    for m in (_obtener_api_key("GROQ_MODEL"), _groq_modelo_activo, IA_GROQ_MODEL, *IA_GROQ_MODELOS_RESPALDO):
        if m and m not in candidatos:
            candidatos.append(m)
    return candidatos


TONOS_HUMOR = ("familiar", "broma_cabina", "crudo_controlado")
TONO_HUMOR_DEFECTO = "broma_cabina"
TONO_HUMOR_INFO = {
    "familiar": {
        "etiqueta": "Familiar",
        "guia": "amable, cálido y apto para toda la familia, sin sarcasmo ácido ni picante",
    },
    "broma_cabina": {
        "etiqueta": "Broma de cabina",
        "guia": "cercano, divertido, ironía ligera y réplicas con chispa natural",
    },
    "crudo_controlado": {
        "etiqueta": "Crudo controlado",
        "guia": "picante de cabina, humor seco y directo, sin groserías pesadas ni insultos discriminatorios",
    },
}

PERFILES_VUELO = ("carrera", "casual_hermano")
PERFIL_VUELO_DEFECTO = "carrera"
PERFIL_VUELO_CFG = {
    "carrera": {
        "etiqueta": "Carrera",
        "fpm_duro": 600.0,
        "banco_alerta": 45.0,
        "banco_aviso": 30.0,
        "escala_charla": 1.0,
        "afecta_reputacion": True,
    },
    "casual_hermano": {
        "etiqueta": "Casual / Hermano",
        "fpm_duro": 850.0,
        "banco_alerta": 60.0,
        "banco_aviso": 42.0,
        "escala_charla": 1.35,
        "afecta_reputacion": False,
    },
}


def normalizar_perfil_vuelo(perfil):
    p = str(perfil or "").strip().lower()
    return p if p in PERFILES_VUELO else PERFIL_VUELO_DEFECTO


# Metadatos de alertas con código corto, causa legible, acción recomendada y enfriamiento (s)
ALERTAS_META = {
    "toque_duro": {"codigo": "TDU", "causa": "Aterrizaje duro en pista", "severidad_txt": "media", "accion": "manejar_cabina", "cooldown_s": 90.0},
    "banco_fuerte": {"codigo": "BNK", "causa": "Inclinación lateral excesiva", "severidad_txt": "media", "accion": "manejar_cabina", "cooldown_s": 120.0},
    "descenso_critico": {"codigo": "GCR", "causa": "Descenso o carga G crítica", "severidad_txt": "alta", "accion": "desviar", "cooldown_s": 120.0},
    "salida_pista": {"codigo": "SPI", "causa": "Salida de pista tras toque", "severidad_txt": "alta", "accion": "desviar", "cooldown_s": 150.0},
    "accidente_impacto": {"codigo": "IMP", "causa": "Impacto severo en tierra", "severidad_txt": "critica", "accion": "desviar", "cooldown_s": 0.0},
    "emergencia_cabina_desmayo": {"codigo": "MED", "causa": "Emergencia médica en cabina", "severidad_txt": "alta", "accion": "desviar", "cooldown_s": 180.0},
    "emergencia_cabina_pasajero_conflictivo": {"codigo": "CON", "causa": "Pasajero conflictivo a bordo", "severidad_txt": "alta", "accion": "desviar", "cooldown_s": 180.0},
    "emergencia_cabina_crisis_panico": {"codigo": "PAN", "causa": "Crisis de pánico en cabina", "severidad_txt": "media", "accion": "manejar_cabina", "cooldown_s": 150.0},
}
MARGEN_ALERTA_ENTRE_VUELOS_S = 35.0


def normalizar_tono_humor(tono):
    t = str(tono or "").strip().lower()
    return t if t in TONOS_HUMOR else TONO_HUMOR_DEFECTO


REGIONALISMOS_CABINA = {
    "colombia": {
        "etiqueta": "Colombia",
        "paises": ("CO",),
        "prefijos": ("SK",),
        "modismos_suaves": ("de una", "tranquilos", "qué susto", "fresco", "juicioso"),
        "modismos_broma": ("parce", "de una", "qué susto", "fresco", "tranquilos"),
        "guia": "base Colombia con modismos suaves (ej. parce, de una, tranquilos, qué susto; máx. 1-2 por intervención)",
    },
    "cono_sur_andinos": {
        "etiqueta": "Cono Sur / Andinos",
        "paises": ("AR", "CL", "PE", "EC", "UY", "BO"),
        "prefijos": ("SA", "SC", "SP", "SE", "SU", "SL"),
        "modismos_suaves": ("tranqui", "bárbaro", "genial", "qué bien"),
        "modismos_broma": ("che", "tranqui", "bárbaro", "bacán", "chévere"),
        "guia": "Cono Sur / Andinos con modismos suaves (ej. che, tranqui, bárbaro, bacán; máx. 1-2 por intervención)",
    },
    "mexico_centro": {
        "etiqueta": "México / Centroamérica",
        "paises": ("MX", "CR", "PA", "GT", "SV", "HN", "NI", "DO"),
        "prefijos": ("MM", "MR", "MP", "MG", "MS", "MH", "MN", "MD"),
        "modismos_suaves": ("qué padre", "ahorita", "todo bien", "qué gusto"),
        "modismos_broma": ("órale", "qué padre", "ni modo", "ahorita"),
        "guia": "México / Centroamérica con modismos suaves (ej. órale, qué padre, ahorita, ni modo; máx. 1-2 por intervención)",
    },
    "espana": {
        "etiqueta": "España",
        "paises": ("ES",),
        "prefijos": ("LE", "GC", "GE"),
        "modismos_suaves": ("vale", "genial", "qué bien", "estupendo"),
        "modismos_broma": ("vale", "qué pasada", "hombre", "genial"),
        "guia": "España con modismos suaves (ej. vale, qué pasada, hombre; máx. 1-2 por intervención)",
    },
    "brasil_eeuu": {
        "etiqueta": "Brasil / EE. UU.",
        "paises": ("BR", "US", "CA"),
        "prefijos": ("SB", "SD", "SI", "SJ", "SN", "SS", "SW", "K", "C"),
        "modismos_suaves": ("todo bien", "súper", "buen viaje", "tranquilo"),
        "modismos_broma": ("súper", "todo bien", "tranquilo", "qué nivel"),
        "guia": "Brasil / EE. UU. en tono internacional cercano (máx. 1-2 giros suaves por intervención)",
    },
}


# ---------------------------------------------------------------------------
# País de cada pasajero (2026-12-21): bandera en el mapa y frases de su país
# (server/datos/pasajeros.json: "paises" con las frases, "regiones_pais" con de qué países son
# los de cada región de nombres.json). Banco armado con Gemini.
# ---------------------------------------------------------------------------
PAISES = FRASES.get("paises", {})
REGIONES_PAIS = FRASES.get("regiones_pais", {})
# Respaldo cuando navdata no tiene el aeropuerto (pruebas, sin datos): prefijo ICAO -> país
_PREFIJO_PAIS = {"SK": "co", "SA": "ar", "MM": "mx", "SC": "cl", "SP": "pe", "SV": "ve", "SB": "br",
                 "SE": "ec", "MP": "pa", "SU": "uy", "SL": "bo", "MR": "cr", "LE": "es", "GC": "es",
                 "LP": "pt", "LF": "fr", "ED": "de", "LI": "it", "EG": "gb", "EH": "nl", "K": "us",
                 "C": "ca", "RJ": "jp"}


def _pais_de_icao(icao):
    """País (ISO en minúscula) de un aeropuerto: el de navdata, o por el prefijo ICAO."""
    icao = str(icao or "").strip().upper()
    if not icao:
        return None
    ap = _meta_aeropuerto(icao) or {}
    pais = str(ap.get("pais") or ap.get("country") or "").strip().lower()
    if len(pais) == 2:
        return pais
    for pref in sorted(_PREFIJO_PAIS, key=len, reverse=True):
        if icao.startswith(pref):
            return _PREFIJO_PAIS[pref]
    return None


def frases_de_pais(pais, clave):
    """Las frases propias de ese país para la clave ([] si no tiene)."""
    return list(((PAISES.get(str(pais or "").upper()) or {}).get("frases") or {}).get(clave) or [])


def sexo_de(nombre, region=None):
    """"F" o "M" según el nombre de pila. Sin región, lo que digan más listas; si empatan, None."""
    pila = (nombre or "").strip()
    pila = next((p for p in (pila, pila.split(" ")[0]) if any(p in t for t in _SEXO_NOMBRE.values())), None)
    tablas = [_SEXO_NOMBRE[region]] if region in _SEXO_NOMBRE else _SEXO_NOMBRE.values()
    dice = [t[pila] for t in tablas if pila in t]
    return None if dice.count("F") * 2 == len(dice) else "F" if dice.count("F") * 2 > len(dice) else "M"


def _pais_al_azar(region, rng):
    """País de un pasajero de esa región de nombres.json, según los pesos de regiones_pais."""
    pesos = REGIONES_PAIS.get(region)
    if not pesos:
        return None
    total = sum(w for _, w in pesos)
    x = rng.random() * total
    for iso, w in pesos:
        x -= w
        if x <= 0:
            return iso.lower()
    return pesos[-1][0].lower()


def resolver_region_modismo(ctx=None):
    """Resuelve la región de modismos a partir de país/metadatos reales del aeropuerto/prefijo ICAO
    (None si no hay dato; sin reglas hardcodeadas por aeropuerto puntual)."""
    c = ctx or {}
    pais = str(c.get("pais_destino") or c.get("pais") or "").strip().upper()
    if pais:
        for clave, info in REGIONALISMOS_CABINA.items():
            if pais in info["paises"]:
                return dict(info, clave=clave)
    for cod in (c.get("destino_icao"), c.get("origen_icao")):
        icao = str(cod or "").strip().upper()
        if not icao:
            continue
        ap = _meta_aeropuerto(icao)
        ap_pais = str((ap or {}).get("pais") or (ap or {}).get("country") or "").strip().upper()
        if ap_pais:
            for clave, info in REGIONALISMOS_CABINA.items():
                if ap_pais in info["paises"]:
                    return dict(info, clave=clave)
        for clave, info in REGIONALISMOS_CABINA.items():
            if any(icao.startswith(pref) for pref in info["prefijos"]):
                return dict(info, clave=clave)
    for lugar in (c.get("destino"), c.get("origen")):
        if not lugar:
            continue
        nl = flota.normalizar(str(lugar))
        for icao_g, ginfo in GLOSARIO_TOPONIMOS.items():
            if nl == flota.normalizar(ginfo["nombre"]) or nl in ginfo["variantes"]:
                for clave, info in REGIONALISMOS_CABINA.items():
                    if any(icao_g.startswith(pref) for pref in info["prefijos"]):
                        return dict(info, clave=clave)
    return None


PROB_MODISMO = 0.3   # parte de las frases cortas que llevan un modismo de la región


def _aplicar_modismo_suave(texto, region, tono_humor="broma_cabina", rng=None):
    """Añade como máximo 1 modismo suave coherente con la región sin saturar el TTS."""
    s = (texto or "").strip()
    if not s or not region or len(s) > 105:
        return s
    norm = flota.normalizar(s)
    todos_mod = region["modismos_suaves"] + region["modismos_broma"]
    if any(flota.normalizar(m) in norm for m in todos_mod):
        return s
    pool = region["modismos_suaves"] if tono_humor == "familiar" else region["modismos_broma"]
    # Con mesura (2026-12-21): antes se agregaba a casi toda frase corta y, sin rng, siempre
    # pool[0] ("parce" en Colombia); el usuario lo oía en cada respuesta.
    if not pool or rng is None or rng.random() >= PROB_MODISMO:
        return s
    elegido = rng.choice(pool)
    # Inserción natural al inicio solo si es una frase corta y sin signos de apertura
    if s[0] not in "¿¡" and len(s.split()) <= 14:
        return f"{elegido[:1].upper() + elegido[1:]}, {s[:1].lower() + s[1:]}"
    return s


_MULETILLAS_INICIO_RE = re.compile(
    r"^(?:gracias\s+por\s+la\s+actualizaci[oó]n(?:,\s*capit[aá]n)?[.,!:\s]+|"
    r"se\s+agradece\s+que\s+nos\s+mantengan\s+informados[.,!:\s]+)",
    re.IGNORECASE,
)


def _formatear_ritmo_tts(texto):
    """Limpia muletillas robóticas, espacios y favorece pausas naturales con comas/puntos para TTS e iPad (UTF-8 seguro)."""
    s = re.sub(r"\s+", " ", str(texto or "")).strip()
    s = _MULETILLAS_INICIO_RE.sub("", s).strip()
    if not s:
        return ""
    if s[0].islower():
        s = s[0].upper() + s[1:]
    # Evita párrafos apelmazados largos sin pausa interna
    if len(s) > 95 and not re.search(r"[.!?;]\s", s):
        s = re.sub(r"(?<!,)\s+(pero|porque|aunque|sin embargo|entonces)\s+", r", \1 ", s, count=2, flags=re.IGNORECASE)
    if len(s) > 125 and not re.search(r"[.!?]\s", s):
        s = re.sub(r",\s+(pero|sin embargo|entonces)\s+", r". \1 ", s, count=1, flags=re.IGNORECASE)
    if s[-1] not in ".!?…":
        s += "."
    return s


# Glosario ligero de topónimos Colombia / Pacífico / Andes para desambiguar STT con contexto ICAO
GLOSARIO_TOPONIMOS = {
    "SKNQ": {"nombre": "Nuquí", "lat": 5.71, "lon": -77.25,
             "variantes": ("nuqui", "nuquí", "nuki", "nu ky", "noqui", "muqui", "nukui", "loqui", "reyes murillo")},
    "SKUI": {"nombre": "Quibdó", "lat": 5.69, "lon": -76.64,
             "variantes": ("quibdo", "quibdó", "kibdo", "quido", "quibbo", "quibo", "el carano", "el caraño")},
    "SEQU": {"nombre": "Quito", "lat": -0.13, "lon": -78.36,
             "variantes": ("quito", "kito", "mariscal sucre")},
    "SKBO": {"nombre": "Bogotá", "lat": 4.70, "lon": -74.15,
             "variantes": ("bogota", "bogotá", "el dorado", "bogota dc")},
    "SKRG": {"nombre": "Rionegro", "lat": 6.16, "lon": -75.42,
             "variantes": ("rionegro", "rio negro", "río negro", "jose maria cordova", "josé maría córdova", "jmc")},
    "SKMD": {"nombre": "Medellín", "lat": 6.22, "lon": -75.59,
             "variantes": ("medellin", "medellín", "olaya herrera", "medallo")},
    "SKCL": {"nombre": "Cali", "lat": 3.54, "lon": -76.38,
             "variantes": ("cali", "palmaseca", "alfonso bonilla")},
    "SKPE": {"nombre": "Pereira", "lat": 4.81, "lon": -75.74,
             "variantes": ("pereira", "matecana", "matecaña")},
    "SKSP": {"nombre": "San Andrés", "lat": 12.58, "lon": -81.71,
             "variantes": ("san andres", "san andrés", "gustavo rojas pinilla")},
    "SKCG": {"nombre": "Cartagena", "lat": 10.44, "lon": -75.51,
             "variantes": ("cartagena", "rafael nunez", "rafael núñez")},
    "SKPS": {"nombre": "Pasto", "lat": 1.40, "lon": -77.29,
             "variantes": ("pasto", "chachagui", "chachagüí")},
    "SKMZ": {"nombre": "Manizales", "lat": 5.03, "lon": -75.46,
             "variantes": ("manizales", "la nubia")},
}
COLISIONES_TOPONIMOS = {
    "SKNQ": ("SKUI", "SEQU"),
    "SKUI": ("SKNQ", "SEQU"),
    "SEQU": ("SKUI", "SKNQ"),
    "SKRG": ("SKMD",),
    "SKMD": ("SKRG",),
}
_CAMBIO_EXPLICITO_RE = re.compile(
    r"\b(?:nos\s+desviamos|desviamos\s+a|desvio\s+a|desvío\s+a|alterno\s+a|alternar\s+a|"
    r"cambiamos\s+(?:de\s+)?destino|cambio\s+de\s+destino|ahora\s+vamos\s+(?:a|para)|"
    r"en\s+vez\s+de|en\s+lugar\s+de|no\s+vamos\s+a|diverting\s+to|divert\s+to|changing\s+destination)\b",
    re.IGNORECASE,
)


def _icaos_de_contexto(ctx=None, origen_icao=None, destino_icao=None, destino_original=None):
    """Resuelve los códigos ICAO activos del plan (origen, destino, alterno/original y proximidad)."""
    c = ctx or {}
    activos = set()
    for cod in (origen_icao, destino_icao, destino_original,
                c.get("origen_icao"), c.get("destino_icao"), c.get("destino_original_icao")):
        if cod:
            k = str(cod).strip().upper()
            if k in GLOSARIO_TOPONIMOS:
                activos.add(k)
    for nombre_txt in (c.get("origen"), c.get("destino"), c.get("destino_original"), destino_original):
        if not nombre_txt:
            continue
        nt = flota.normalizar(str(nombre_txt))
        for icao, info in GLOSARIO_TOPONIMOS.items():
            if nt == flota.normalizar(info["nombre"]) or any(v == nt for v in info["variantes"]):
                activos.add(icao)
    # Proximidad geográfica si no se pudo inferir ningún ICAO del plan
    if not activos and c.get("lat") is not None and c.get("lon") is not None:
        lat, lon = _num(c.get("lat")), _num(c.get("lon"))
        if lat is not None and lon is not None:
            mejor, dist_min = None, 999.0
            for icao, info in GLOSARIO_TOPONIMOS.items():
                d = math.hypot(lat - info["lat"], lon - info["lon"])
                if d < dist_min:
                    mejor, dist_min = icao, d
            if mejor and dist_min <= 1.2:
                activos.add(mejor)
    return activos


def normalizar_toponimos_stt(texto, ctx=None, origen_icao=None, destino_icao=None, destino_original=None):
    """Normaliza topónimos ruidosos de STT (Colombia/Pacífico/Andes) y desambigua colisiones
    usando el plan activo sin sobreescribir cambios explícitos del piloto."""
    original = str(texto or "")
    if not original.strip():
        return original, []
    activos = _icaos_de_contexto(ctx, origen_icao, destino_icao, destino_original)
    cambio_exp = bool(_CAMBIO_EXPLICITO_RE.search(original))
    resultado = original
    correcciones = []

    # 1. Normalización ortográfica/fonética directa (ej. nuki -> Nuquí, kibdo -> Quibdó, rionegro -> Rionegro)
    for icao, info in GLOSARIO_TOPONIMOS.items():
        canon = info["nombre"]
        for var in info["variantes"]:
            pat = re.compile(r"(?<!\w)" + re.escape(var) + r"(?!\w)", re.IGNORECASE)
            if pat.search(resultado):
                nuevo = pat.sub(canon, resultado)
                if nuevo != resultado:
                    correcciones.append({"original": var, "corregido": canon, "icao": icao, "motivo": "fonetica"})
                    resultado = nuevo

    # 2. Desambiguación contextual de colisiones (ej. Nuquí <-> Quibdó <-> Quito) si no hay cambio explícito
    if activos and not cambio_exp:
        for icao_mencionado, vecinos in COLISIONES_TOPONIMOS.items():
            if icao_mencionado in activos:
                continue
            destinos_activos = [v for v in vecinos if v in activos]
            if len(destinos_activos) != 1:
                continue
            icao_real = destinos_activos[0]
            nombre_mal = GLOSARIO_TOPONIMOS[icao_mencionado]["nombre"]
            nombre_bien = GLOSARIO_TOPONIMOS[icao_real]["nombre"]
            pat = re.compile(r"(?<!\w)" + re.escape(nombre_mal) + r"(?!\w)", re.IGNORECASE)
            if pat.search(resultado):
                nuevo = pat.sub(nombre_bien, resultado)
                if nuevo != resultado:
                    correcciones.append({
                        "original": nombre_mal, "corregido": nombre_bien,
                        "icao": icao_real, "motivo": f"colision_{icao_mencionado}_a_{icao_real}",
                    })
                    resultado = nuevo

    if correcciones:
        resumen = "; ".join(f"{c['original']} -> {c['corregido']} ({c['icao']}, {c['motivo']})" for c in correcciones)
        print(f"[STT Topónimos] {_sanitizar_log(resumen)}", flush=True)
    return resultado, correcciones


_ELOGIO_VISUAL_RE = re.compile(
    r"\b(?:qu[eé]\s+(?:bonit[ao]|lind[ao]|hermos[ao]|clar[ao])\s+(?:se\s+ve\s+)?(?:la\s+ciudad|el\s+paisaje|la\s+vista|el\s+cielo)|"
    r"se\s+ve\s+toda\s+la\s+ciudad|vista\s+espectacular|cielo\s+despejado|sin\s+una\s+nube|paisaje\s+hermoso)\b",
    re.IGNORECASE,
)
_AFIRMA_LLUVIA_RE = re.compile(
    r"\b(?:gotas\s+en\s+(?:la\s+ventanilla|las\s+nubes|el\s+vidrio)|est[aá]\s+lloviendo|lluvia\s+fuerte|"
    r"qu[eé]\s+aguacero|tormenta\s+all[aá]\s+afuera|caen\s+gotas)\b",
    re.IGNORECASE,
)


def validar_coherencia_climatica(texto, clima):
    """Guardia de coherencia climática y visual contra el snapshot METAR/visibilidad real.
    Devuelve (texto_coherente, bloqueado_motivo_o_None)."""
    s = str(texto or "").strip()
    if not s or not isinstance(clima, dict):
        return s, None
    etiquetas = set(clima.get("etiquetas") or ())
    et = clima.get("etiqueta")
    if et:
        etiquetas.add(et)
    vis = _num(clima.get("visibility_m"))
    sin_visibilidad = ("neblina_baja_visibilidad" in etiquetas or "tormenta" in etiquetas
                       or (vis is not None and vis < 3000.0))
    con_precipitacion = bool(etiquetas & {"lluvia_ligera", "tormenta"})

    if sin_visibilidad and _ELOGIO_VISUAL_RE.search(s):
        return "Con esta neblina no se ve nada por la ventanilla.", "sin_visibilidad"
    if not con_precipitacion and _AFIRMA_LLUVIA_RE.search(s):
        return "Por acá afuera se ve seco, sin señal de lluvia.", "sin_precipitacion"
    return s, None


def _ancla_vuelo(ctx):
    """Devuelve una sola línea compacta con conciencia del vuelo actual (omite campos faltantes)."""
    c = ctx or {}
    partes = []
    aeronave = str(c.get("aeronave") or c.get("tipo") or "").strip()
    if aeronave:
        partes.append(f"Aeronave: {aeronave}")
    origen = str(c.get("origen") or "").strip()
    destino = str(c.get("destino") or "").strip()
    if origen and destino:
        partes.append(f"Ruta: {origen} -> {destino}")
    elif destino:
        partes.append(f"Destino: {destino}")
    elif origen:
        partes.append(f"Origen: {origen}")
    pais = str(c.get("pais_destino") or c.get("pais") or "").strip()
    if pais:
        partes.append(f"País: {pais}")
    hora_raw = c.get("hora_local") if c.get("hora_local") not in (None, "") else c.get("hora_local_sim")
    if isinstance(hora_raw, (int, float)) and math.isfinite(hora_raw):
        tot = int(hora_raw) % 86400
        hora = f"{tot // 3600:02d}:{(tot % 3600) // 60:02d}"
    else:
        hora = str(hora_raw or "").strip()
    if hora:
        partes.append(f"Hora local: {hora}")
    eta = str(c.get("eta") or c.get("llegada") or "").strip()
    if eta:
        partes.append(f"ETA: {eta}")
    fase = str(c.get("fase") or "").strip()
    if fase:
        partes.append(f"Fase: {fase}")
    return " | ".join(partes)


def _linea_tramo_anterior(tramo, nivel_fatiga=0.0):
    """Resumen en una línea compacta del tramo previo, conexión parcial y fatiga acumulada."""
    if not isinstance(tramo, dict):
        return ""
    partes = [f"Tramo previo #{tramo.get('numero_tramo', 1)}"]
    if tramo.get("origen") and tramo.get("destino"):
        partes.append(f"{tramo['origen']} -> {tramo['destino']}")
    elif tramo.get("destino"):
        partes.append(f"a {tramo['destino']}")
    cat = tramo.get("categoria_ruta_previa")
    prop = _num(tramo.get("proporcion_conexion"))
    if prop is not None:
        pct_c = round(max(0.0, min(1.0, prop)) * 100)
        if pct_c == 0 and cat == "regional_terminal":
            partes.append("sin pasajeros en conexión (terminal regional)")
        else:
            partes.append(f"en conexión {pct_c}%")
    if tramo.get("hubo_desvio"):
        partes.append("con desvío")
    if tramo.get("toque_duro"):
        partes.append("toque duro")
    elif tramo.get("fpm_aterrizaje") is not None:
        partes.append(f"toque {round(abs(tramo['fpm_aterrizaje']))} fpm")
    if (tramo.get("turbulencia_max") or 0) > 0:
        partes.append("hubo turbulencia")
    if (tramo.get("demora_min") or 0) > 10:
        partes.append(f"demora {tramo['demora_min']} min")
    fat_pct = round(max(0.0, min(1.0, float(_num(nivel_fatiga, 0.0)))) * 100)
    partes.append(f"fatiga cabina {fat_pct}%")
    return " | ".join(partes)


def _llamar_ia_voz(texto, proveedor, api_key, timeout=IA_VOZ_TIMEOUT_S, fase=None, humor=HUMOR_BASE, memoria=None, ctx=None, hechos=None, target=None, tono_humor=None, tramo_anterior=None, nivel_fatiga=0.0):
    """Consulta Gemini Flash o Groq esperando JSON estricto (stdlib urllib, sin dependencias).
    En Groq reintenta automáticamente modelos de respaldo si recibe 404/model_not_found."""
    global _groq_modelo_activo
    hist = "; ".join(f"[{m['intencion']}] {m['texto']}" for m in (memoria or ())[-4:]) or "ninguno"
    ancla = _ancla_vuelo(dict(ctx or {}, fase=(ctx or {}).get("fase") or fase))
    linea_ancla = f"Vuelo actual: {ancla}\n" if ancla else ""
    tono_key = normalizar_tono_humor(tono_humor)
    tono_guia = TONO_HUMOR_INFO[tono_key]["guia"]
    region_info = resolver_region_modismo(ctx)
    linea_tono = f"Tono cabina: {tono_key} ({tono_guia})\n"
    linea_reg = f"Regionalismo: {region_info['guia']}\n" if region_info else ""
    tramo_txt = _linea_tramo_anterior(tramo_anterior, nivel_fatiga)
    linea_tramo = f"Continuidad inter-tramo: {tramo_txt}\n" if tramo_txt else ""
    hechos_txt = "; ".join(h.get("resumen") or str(h.get("valor") or "") for h in (hechos or ())[-6:])
    linea_hechos = f"Hechos confirmados del vuelo: {hechos_txt}\n" if hechos_txt else ""
    linea_target = ""
    if isinstance(target, dict) and target.get("estado"):
        if target["estado"] in ("exacto", "ambiguo"):
            ult = f' | último comentario: "{target["ultimo_comentario"]}"' if target.get("ultimo_comentario") else ""
            linea_target = (
                f"Objetivo nombrado por el piloto: {target.get('nombre')} (asiento {target.get('asiento')}, "
                f"perfil {target.get('perfil')}, tensión {target.get('tension', 0)}{ult}). Debe contestar ese pasajero.\n"
            )
        elif target["estado"] == "sin_coincidencia":
            linea_target = (
                f'Objetivo nombrado por el piloto: "{target.get("nombre_buscado")}" NO existe en esta cabina. '
                "Nadie debe fingir ser ese nombre; responde con humor de cobertura aclarando que no hay nadie con ese nombre.\n"
            )
    user_msg = (
        f"{linea_ancla}"
        f"{linea_tono}"
        f"{linea_reg}"
        f"{linea_tramo}"
        f"{linea_hechos}"
        f"{linea_target}"
        f"{charla.lineas_ia(ctx)}"
        f"Fase: {fase or 'crucero'} | Ánimo cabina: {round(humor)}/100\n"
        f"Últimos anuncios del piloto: {hist}\n"
        f'Anuncio actual del piloto: "{texto}"'
    )
    if proveedor == "gemini":
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               f"{IA_GEMINI_MODEL}:generateContent")
        body = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT_CABINA}]},
            "contents": [{"parts": [{"text": user_msg}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.75},
        }
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key, "User-Agent": IA_USER_AGENT}
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        contenido = payload["candidates"][0]["content"]["parts"][0]["text"]
        res = _parsear_respuesta_ia(contenido)
        res["modelo"] = IA_GEMINI_MODEL
        return res
    if proveedor == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": IA_USER_AGENT}
        ultimo_err = None
        for modelo in _modelos_groq():
            body = {
                "model": modelo,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT_CABINA},
                    {"role": "user", "content": user_msg},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.75,
            }
            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                _groq_modelo_activo = modelo
                contenido = payload["choices"][0]["message"]["content"]
                res = _parsear_respuesta_ia(contenido)
                res["modelo"] = modelo
                return res
            except urllib.error.HTTPError as e:
                cuerpo = ""
                try:
                    cuerpo = e.read().decode("utf-8", "replace")
                except Exception:
                    pass
                previo = getattr(ultimo_err, "_detalle", "")
                ultimo_err = urllib.error.HTTPError(e.url, e.code, e.msg, e.hdrs, None)
                ultimo_err._detalle = cuerpo[:180].replace("\n", " ") or previo
                # 429: ese modelo gastó su cupo gratis del minuto o del día; cada uno tiene el suyo
                if e.code == 429 or (e.code in (400, 404) and ("model_not_found" in cuerpo or "decommissioned" in cuerpo)):
                    print(f"[Cabina IA] modelo Groq '{modelo}' no disponible ({e.code}); probando respaldo...", flush=True)
                    continue
                raise ultimo_err
        if ultimo_err is not None:
            raise ultimo_err
    raise ValueError("Proveedor IA desconocido")


def pedir_json_ia(sistema, mensaje, timeout=20.0, modelo=None):
    """Un pedido suelto a la IA que contesta un objeto JSON. None si no se puede (sin clave, sin
    cupo, sin internet o respuesta rota): quien la usa tiene sus frases de respaldo."""
    proveedor, api_key = _config_ia_voz()
    if not proveedor:
        return None
    pedidos = []
    if proveedor == "groq":
        for modelo in dict.fromkeys(([modelo] if modelo else []) + _modelos_groq()):
            pedidos.append(("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {api_key}"}, {
                "model": modelo, "temperature": 0.95, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": mensaje}]}))
    else:
        pedidos.append((f"https://generativelanguage.googleapis.com/v1beta/models/{IA_GEMINI_MODEL}:generateContent",
                        {"x-goog-api-key": api_key}, {
            "system_instruction": {"parts": [{"text": sistema}]}, "contents": [{"parts": [{"text": mensaje}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.95}}))
    for url, cab, cuerpo in pedidos:
        req = urllib.request.Request(url, data=json.dumps(cuerpo).encode("utf-8"), method="POST",
                                     headers=dict(cab, **{"Content-Type": "application/json", "User-Agent": IA_USER_AGENT}))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                d = json.loads(resp.read().decode("utf-8"))
            txt = (d["choices"][0]["message"]["content"] if proveedor == "groq"
                   else d["candidates"][0]["content"]["parts"][0]["text"])
            return json.loads(txt)
        except Exception as e:   # noqa: BLE001 — se prueba el modelo siguiente
            print(f"[Cabina IA] pedido suelto: {type(e).__name__}: {_sanitizar_log(e, api_key)}", flush=True)
    return None


def _sanitizar_log(txt, secreto=""):
    s = str(txt or "")
    if secreto:
        s = s.replace(secreto, "[REDACTED]")
    return re.sub(r"\b(?:gsk|sk|AIza)[A-Za-z0-9_\-]{8,}\b", "[REDACTED]", s)


def clasificar_anuncio_voz_ia(texto, fase=None, humor=HUMOR_BASE, memoria=None, ctx=None, hechos=None, target=None, tono_humor=None, tramo_anterior=None, nivel_fatiga=0.0):
    """Intenta clasificar con IA si hay API key; registra el motivo exacto (sanitizado) ante fallo y cae a local."""
    proveedor, api_key = _config_ia_voz()
    if not proveedor or not api_key:
        print("[Cabina IA] fallback local: sin API key configurada (GEMINI_API_KEY / GROQ_API_KEY).", flush=True)
        return None
    try:
        res = _llamar_ia_voz(
            texto, proveedor, api_key, fase=fase, humor=humor, memoria=memoria,
            ctx=ctx, hechos=hechos, target=target, tono_humor=tono_humor,
            tramo_anterior=tramo_anterior, nivel_fatiga=nivel_fatiga,
        )
    except urllib.error.HTTPError as e:
        detalle = getattr(e, "_detalle", "") or ""
        if not detalle:
            try:
                detalle = e.read().decode("utf-8", "replace")[:180].replace("\n", " ")
            except Exception:
                pass
        print(f"[Cabina IA] fallback local: HTTP {e.code} de {proveedor} ({_sanitizar_log(detalle, api_key)})", flush=True)
        return None
    except Exception as e:   # noqa: BLE001 — cualquier error de red/JSON/filtro cae en clasificación local
        print(f"[Cabina IA] fallback local: {type(e).__name__} en {proveedor}: {_sanitizar_log(e, api_key)}", flush=True)
        return None
    print(f"[Cabina IA] OK proveedor={proveedor} modelo={res.get('modelo')} intencion={res['intencion']} delta={res['delta_humor']} n={len(res['reacciones'])}", flush=True)
    return dict(res, fuente="ia", proveedor=proveedor)


# Transcripción STT opcional (POST /api/stt) para navegadores sin SpeechRecognition
# (como Safari/WebKit en iPadOS). Solo stdlib urllib; nunca se llama bajo lock_cabina.
STT_TIMEOUT_S = 15.0
STT_GROQ_MODEL = "whisper-large-v3-turbo"
STT_OPENAI_MODEL = "whisper-1"
# Lo que Whisper inventa cuando no oye a nadie
STT_FANTASMAS = re.compile(r"\W*((muchas )?gracias por ver( el v[ií]deo)?|subt[ií]tulos .*|suscr[ií]bete.*|amara\.org)\W*", re.I)
# Las palabras que Whisper no espera oír: sin esto "METAR" llegaba como "metal" (2026-12-23)
STT_PISTA = ("Capitán y copiloto en cabina: METAR, ILS, FCU, MCDU, FMC, flaps, autopiloto, nudos, pies, nivel de vuelo, "
             "rumbo, SID, STAR, QNH, simBrief, Rionegro, El Dorado.")


def _config_stt():
    """Devuelve (proveedor, api_key) para STT si hay GROQ_API_KEY o OPENAI_API_KEY."""
    g = _obtener_api_key("GROQ_API_KEY")
    if g:
        return "groq", g
    o = _obtener_api_key("OPENAI_API_KEY")
    if o:
        return "openai", o
    return None, None


def _construir_multipart(campos, archivo_campo, nombre, contenido, mime):
    """Arma un cuerpo multipart/form-data con stdlib sin dependencias externas."""
    boundary = "----MSFSLiveSTT7e9a3c"
    partes = []
    for k, v in campos.items():
        partes.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    limpio = re.sub(r'["\r\n\\]', "_", nombre or "anuncio.webm")
    cab = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{archivo_campo}\"; filename=\"{limpio}\"\r\n"
           f"Content-Type: {mime or 'application/octet-stream'}\r\n\r\n").encode("utf-8")
    partes.append(cab + contenido + b"\r\n")
    partes.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(partes), f"multipart/form-data; boundary={boundary}"


def transcribir_audio(audio_bytes, lang="es", nombre="anuncio.webm", mime="audio/webm", timeout=STT_TIMEOUT_S):
    """Transcribe audio con Groq/OpenAI Whisper si hay API key; NotImplementedError si no."""
    idioma = "en" if str(lang or "").strip().lower().startswith("en") else "es"
    if not audio_bytes:
        raise ValueError("No se recibió audio.")
    proveedor, api_key = _config_stt()
    if not proveedor or not api_key:
        raise NotImplementedError("STT no configurado en el servidor; escribe el anuncio manualmente.")
    url = ("https://api.groq.com/openai/v1/audio/transcriptions" if proveedor == "groq"
           else "https://api.openai.com/v1/audio/transcriptions")
    modelo = STT_GROQ_MODEL if proveedor == "groq" else STT_OPENAI_MODEL
    campos = {"model": modelo, "language": idioma, "response_format": "json"}
    if idioma == "es":
        campos["prompt"] = STT_PISTA
    cuerpo, ctype = _construir_multipart(
        campos,
        "file", nombre, audio_bytes, mime,
    )
    req = urllib.request.Request(
        url, data=cuerpo,
        headers={"Content-Type": ctype, "Authorization": f"Bearer {api_key}", "User-Agent": IA_USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    texto = str(data.get("text") or "").strip()
    if STT_FANTASMAS.fullmatch(texto) or len(texto) > 12 and texto.rstrip(". ").lower() in STT_PISTA.lower():
        texto = ""               # sin voz, Whisper a veces devuelve la lista que se le dio
    return {"texto": texto, "lang": idioma, "proveedor": proveedor}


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


# Segundos de sim dentro de la fase antes del comentario del vuelo especial
ESPERA_ESPECIAL = {"tierra": 40, "crucero": 240, "llegada": 15}


class Pasajeros:
    con_adulto = {}      # un vuelo guardado antes de que hubiera niños no lo trae
    def __init__(self):
        self.modo = "auto"
        self.tono_humor = TONO_HUMOR_DEFECTO
        self.perfil_vuelo = PERFIL_VUELO_DEFECTO
        self._alerta_ult_t = {}      # causa -> t del último disparo (persiste entre vuelos para margen)
        self.reiniciar()

    def reiniciar(self, semilla=None):
        self._rng = random.Random(semilla)
        self.tipo = None                 # cabina del mapa (CABINAS); None = la por defecto
        self.hora_salida = None          # hora local con la que se llenó (ocupación)
        self.por_peso = None             # pasajeros que da la carga útil del avión
        self.perfiles = {}               # {"14C": "nervioso"}
        self.edades = {}                 # {"14C": 34}
        self.con_adulto = {}
        self.generos = {}                # {"14C": "F" | "M"}
        self.especial = None             # vuelo especial (especiales.armar): cambia la mezcla y los comentarios
        self.asientos = self._llenar()   # {"14C": carácter}
        self.nombres = {}                # {"14C": "María Gómez"}; se ponen al saber el idioma
        self.paises = {}                 # {"14C": "co"}: país de cada pasajero (bandera, frases)
        self.vuelo_n = getattr(self, "vuelo_n", 0) + 1   # la página rearma el mapa al cambiar
        self.humor = HUMOR_BASE
        self.humor_suma, self.humor_n = 0.0, 0   # para el promedio del vuelo
        self.nervios_hasta = None    # t_sim
        self.t_sim = 0.0
        self.ult_t = None
        self.puntos = []             # [(categoria, motivo, puntos)]
        self.enfriar = {}            # motivo -> t_sim hasta el que no se repite
        self.sostener = {}           # motivo -> t_sim desde el que se cumple
        self.golpe = None            # (t, g) de una lectura disparada de fuerza G que se está mirando
        self.ritmo_t = None          # t de la última vez que cambió la velocidad del tiempo
        self.comentarios = []        # [{id, texto, tono, t}]
        self.ultimo_id = 0
        self.ult_comentario_t = None
        self.comentarios_t = []      # t reales de los últimos comentarios (presupuesto)
        self.resena = None
        self.evento_raro_usado = False
        self.evento_raro = None      # {clave, titulo, mensaje, asiento, nombre, requiere_desvio, ...}
        self.estado_emergencia = "NORMAL"   # NORMAL | PRECAUCION | EMERGENCIA_ACTIVA | EVACUACION_IMPACTO
        self.incidentes = []         # [{codigo, tipo, causa, estado, severidad, severidad_txt, accion, t, detalle}]
        self.ultima_alerta = None
        self.consecuencias = None    # {causa, severidad, ocupacion, ilesos, heridos_leves, heridos_graves, fallecidos}
        self.servicio = {
            "estado": "NO_INICIADO", "disponible": False, "motivo": "No disponible en esta fase",
            "progreso": 0, "duracion_vuelo_min": None, "suspensiones": 0, "completado": False,
        }
        self._servicio_s = 0.0
        self._servicio_fase = None
        self.clima_actual = None
        self._clima_fases_comentadas = set()
        self.modo_nocturno_silencio = False
        self.modo_relax_crucero = False
        self._hitos_ruta_emitidos = set()
        self._hito_ult_t = None
        self.desvio = None
        self.recurrentes = {}        # asiento -> {nombre, recurrente, ultimo_vuelo, ultimo_destino, ultima_satisfaccion, hubo_incidente}
        # Se buscan una vez por embarque (cabina._traer_recurrentes); _bautizar lo vuelve a abrir
        self.recurrentes_buscados = True
        self.recurrentes_dichos = {}  # momento del vuelo -> asiento que ya habló
        self.especial_grupo = []     # asientos del grupo (los hinchas)
        self.espera_agradecida = False   # los de la conexión que esperaste (imprevistos.py)
        self.especial_dichos = set()  # momentos ya comentados, y "anuncio"
        self.memoria_asientos = {}   # asiento -> {malas, buenas, ultimo_tono, ultima_clave}
        self.memoria_anuncios = []   # últimos MEMORIA_ANUNCIOS_MAX anuncios del piloto
        self.hechos_confirmados = [] # hechos estructurados del vuelo (estatus, roles, promesas, último emisor)
        self._ultimo_emisor = None   # {asiento, nombre, texto, tono}
        self._frases_usadas = set()  # anti-repetición de reacciones en este vuelo
        self._esp_eventos_recientes = []  # últimos 10 disparadores autónomos
        self._esp_ult_t = None       # t real del último comentario espontáneo
        self._esp_viraje_s = 0.0     # s de sim acumulados en viraje sostenido (holding)
        self._ultimo_asiento_hablo = None
        self.desembarque = None      # desembarque simple en tierra tras llegada normal
        self._cola_desembarque = []
        self._desembarque_acum = 0.0
        self.motivo_desembarque = None
        self._desembarque_iniciado_mono = None
        self.ultimo_comando_voz = None
        self.parking_confirmado = False
        self.tramo_encadenado = 0
        self.numero_tramo = 1
        self.nivel_fatiga = 0.0
        self.tramos_historial = []
        self.categoria_ruta_previa = None
        self.proporcion_conexion = 0.0
        self.asientos_conexion = []
        self.sim_time_s = None
        self.escala_cumplida = False
        self.ultima_escala_min = None
        self.alerta_reloj_sim = None
        self._ultimo_fpm_tramo = None
        self._turbulencia_max_tramo = 0.0
        self._demora_tramo_min = 0
        self._ultimo_ctx_tramo = {}
        self.comida_t = None         # t_sim en que ya comieron y pueden opinar
        self._comio_t = None         # t_sim en que el carrito terminó de pasar
        self.evacuacion_activa = False
        self.en_el_aire = False
        self.toco = False
        self.toque_t = None          # t real del toque mientras se espera su fpm
        self.vs_aire = None          # última vs en el aire (por si nunca llega el fpm)
        self.fase_desde = 0.0        # t_sim en que empezó la fase actual
        self.categoria = None
        self.sin_pasajeros = False
        self.desde_pista = False     # vuelo empezado en la pista (comentario del despegue)
        self.carga = None
        self.idioma = "es"
        self._rot = {}
        self._ult_clave = {}         # clave -> t real del último comentario de ese tipo
        self.charla = charla.nueva()  # preguntas al capitán y lo que él contestó (charla.py)

    @property
    def tipo_avion(self):
        """El tipo sin la aerolínea de una cabina propia: "A339/avianca" -> "A339"."""
        return self.tipo.split("/")[0] if self.tipo else None

    def _zonas(self):
        return CABINAS.get(self.tipo, CABINAS[CABINA_DEFECTO])

    def _llenar(self, n=None):
        rng = self._rng
        todos = asientos_de(self.tipo)
        esp = especiales.CATALOGO[self.especial["clave"]] if self.especial else {}
        n = (int(len(todos) * rng.uniform(*(esp.get("ocupacion") or ocupacion_para(self.hora_salida)))) if n is None
             else max(0, min(len(todos), n)))
        elegidos = sorted(rng.sample(todos, n), key=todos.index)
        claves = list(PERSONALIDADES)
        pesos = [PERSONALIDADES[k]["peso"] * esp.get("mezcla", {}).get(k, 1) for k in claves]
        self.perfiles = {}
        self.edades = {}
        self.generos = {}
        asientos = {}
        for a in elegidos:
            perfil = rng.choices(claves, weights=pesos)[0]
            lo, hi = PERSONALIDADES[perfil]["sesgo"]
            self.perfiles[a] = perfil
            asientos[a] = rng.randint(max(-CARACTER, lo), min(CARACTER, hi))
        # Edad y género con sub-RNG derivado: deterministas por semilla sin alterar asientos/perfiles
        drng = random.Random(rng.random())
        for a in elegidos:
            elo, ehi = EDAD_RANGO.get(self.perfiles[a], (18, 75))
            self.edades[a] = drng.randint(elo, ehi)
            self.generos[a] = drng.choice(GENEROS)
        self._sentar_ninos(asientos, random.Random(drng.random()))
        self._armar_grupo(elegidos)
        return asientos

    def _sentar_ninos(self, asientos, rng):
        """Había pasajeros «de familia» y ni un solo niño a bordo (lo notó el usuario, 2026-12-23): al lado
        de cada adulto de familia suele ir uno, sin pasillo de por medio. RNG aparte: no altera al resto."""
        self.con_adulto = {}         # {"14B": "14C"}: el niño y quien lo trae
        juntos, fila = {}, 0
        for i, (filas, letras, _) in enumerate(self._zonas()):
            desde = DESDE.get(self.tipo, {}).get(i)
            for k in range(filas):
                fila += 0 if desde else 1
                f = desde + k if desde else fila
                for x, y in zip(letras, letras[1:]):
                    if "_" not in (x, y):
                        a, b = "%d%s" % (f, x), "%d%s" % (f, y)
                        juntos.setdefault(a, []).append(b)
                        juntos.setdefault(b, []).append(a)
        for a in [a for a in asientos if self.perfiles[a] == "familia"]:
            if a in self.con_adulto:
                continue
            for b, p in zip(juntos.get(a, ()), (.8, .4)):
                if b in asientos and b not in self.con_adulto and b not in self.con_adulto.values() and rng.random() < p:
                    self.con_adulto[b] = a
                    self.perfiles[b] = "familia"
                    self.edades[b] = rng.randint(4, NINO - 1)
                    lo, hi = PERSONALIDADES["familia"]["sesgo"]
                    asientos[b] = max(lo, min(hi, asientos[b]))

    def _adultos(self):
        """Los que pueden decir una frase de adulto (esposa, trabajo, abogado): un niño no."""
        return [a for a in self.asientos if self.edades.get(a, 99) >= NINO] or list(self.asientos)

    def _armar_grupo(self, ocupados):
        """Quiénes van en el grupo del vuelo especial. RNG aparte: no altera al resto."""
        parte = especiales.CATALOGO[self.especial["clave"]].get("grupo", 0) if self.especial else 0
        ocupados = sorted(ocupados)
        self.especial_grupo = sorted(random.Random(len(ocupados)).sample(ocupados, int(len(ocupados) * parte)))

    def poner_especial(self, especial):
        """Cambia el especial sin cambiar a la gente que ya subió (la escala la embarcó antes)."""
        self.especial = especial
        self.especial_dichos = set()
        self._armar_grupo(self.asientos)
        if especial:
            self.humor = min(100, self.humor + especiales.CATALOGO[especial["clave"]].get("humor", 0))

    def agradecer_espera(self, n, fase):
        """Esperaste a los de la conexión: al salir lo agradecen, y mejora el ánimo a bordo."""
        if (not n or self.espera_agradecida or fase != "rodaje_salida" or self.sin_pasajeros or not self.asientos
                or self.perfil_vuelo == "casual_hermano" or self.t_sim - self.fase_desde < 15):
            return None
        self.espera_agradecida = True
        self._impulso(8)
        textos = (["We were running through the whole terminal. Thank you for waiting, captain!",
                   "Our first flight was late and I thought we'd lost this one. Thank you!"] if self.idioma == "en" else
                  ["Veníamos corriendo por todo el aeropuerto. ¡Gracias por esperarnos, capitán!",
                   "El otro vuelo llegó tarde y ya daba este por perdido. ¡Qué buen capitán!"])
        return self.decir(self._rng.choice(textos), "bien", self._quien("bien"), clave="conexion")

    def comentar_especial(self, fase):
        """Un comentario al salir, otro en crucero y otro al llegar, un rato después de que empieza
        la fase para no pisar el despegue, la reseña ni a los recurrentes."""
        momento = {"rodaje_salida": "tierra", "crucero": "crucero", "rodaje_llegada": "llegada"}.get(fase)
        if (not self.especial or not momento or momento in self.especial_dichos or not self.asientos
                or self.estado_emergencia != "NORMAL" or self.t_sim - self.fase_desde < ESPERA_ESPECIAL[momento]
                or (momento == "crucero" and self.modo_nocturno_silencio)):
            return None
        self.especial_dichos.add(momento)
        textos = especiales.frases(self.especial, momento, self.idioma)
        if not textos:
            return None
        asiento = self._rng.choice(self.especial_grupo) if self.especial_grupo else self._quien("bien")
        return self.decir(self._rng.choice(textos), "bien", asiento, clave="especial")

    def reiniciar_para_ruta_nueva(self):
        """Limpia memoria corta, frases usadas, emergencias y nombres al cambiar a otra ruta real."""
        self.memoria_anuncios = []
        self.hechos_confirmados = []
        self._ultimo_emisor = None
        self._frases_usadas = set()
        self._esp_eventos_recientes = []
        self._esp_ult_t = None
        self._esp_viraje_s = 0.0
        self.estado_emergencia = "NORMAL"
        self.incidentes = []
        self.ultima_alerta = None
        self.consecuencias = None
        self.servicio = {
            "estado": "NO_INICIADO", "disponible": False, "motivo": "No disponible en esta fase",
            "progreso": 0, "duracion_vuelo_min": None, "suspensiones": 0, "completado": False,
        }
        self._servicio_s = 0.0
        self.clima_actual = None
        self._clima_fases_comentadas = set()
        self.modo_nocturno_silencio = False
        self.modo_relax_crucero = False
        self._hitos_ruta_emitidos = set()
        self._hito_ult_t = None
        self.desvio = None
        self.recurrentes = {}
        self.desembarque = None
        self._cola_desembarque = []
        self._desembarque_acum = 0.0
        self.nombres = {}
        self.paises = {}
        self.charla = charla.nueva()
        self.vuelo_n += 1

    def _bautizar(self, region, origen_icao=None, destino_icao=None):
        """Nombre para cada pasajero, según la región de la aerolínea (REGIONES_AEROLINEA):
        el 85 % de ahí y el 15 % de otra al azar; con "default", cada uno de cualquiera.
        Con la misma semilla, los mismos nombres; nunca dos iguales en un vuelo."""
        self.recurrentes, self.recurrentes_dichos = {}, {}      # gente nueva a bordo
        self.recurrentes_buscados = False
        rng = random.Random(self._rng.random())
        regiones = sorted(NOMBRES)
        usados = set()
        # Países de la ruta: los de la región de la aerolínea son casi todos de ahí (un vuelo
        # internacional mezcla origen y destino); los demás, de un país de su región.
        ruta = []
        for icao in (origen_icao, destino_icao):
            pa = _pais_de_icao(icao)
            if pa and pa not in ruta:
                ruta.append(pa)
        for a in self.asientos:
            if region not in NOMBRES:
                r = rng.choice(regiones)
            elif rng.random() < MEZCLA_NOMBRES:
                r = rng.choice([x for x in regiones if x != region])
            else:
                r = region
            if r == region and ruta:
                self.paises[a] = rng.choice(ruta)
            else:
                pais = _pais_al_azar(r, rng)
                if pais:
                    self.paises[a] = pais
                else:
                    self.paises.pop(a, None)
            lista = NOMBRES[r]
            for _ in range(200):
                pila = rng.choice(lista["nombres"])
                n = "%s %s" % (pila, rng.choice(lista["apellidos"]))
                if n not in usados:
                    break
            usados.add(n)
            self.nombres[a] = n
            # El nombre manda: el sexo se sorteaba aparte y José salía mujer la mitad de las veces
            self.generos[a] = _SEXO_NOMBRE[r][pila]
        # Los niños llevan el apellido y el país de quien los trae
        for a, b in self.con_adulto.items():
            if a in self.nombres and b in self.nombres:
                n = self.nombres[a].split(" ")[0] + " " + self.nombres[b].split(" ", 1)[-1]
                if n not in usados:
                    usados.add(n)
                    self.nombres[a] = n
                if self.paises.get(b):
                    self.paises[a] = self.paises[b]

    def _region_modismo_de(self, asiento, region_info):
        """Modismos del país de quien habla (un argentino no dice "parce"); sin país, los de
        la cabina."""
        pais = self.paises.get(asiento)
        if not pais:
            return region_info
        return resolver_region_modismo({"pais": pais.upper()})

    def _recordar(self, asiento, tono, clave):
        """Memoria en vuelo por asiento: guarda tono/frecuencia para coherencia de reacciones."""
        if not asiento:
            return
        mem = self.memoria_asientos.setdefault(asiento, {"malas": 0, "buenas": 0, "ultimo_tono": None, "ultima_clave": None})
        if tono == "mal":
            mem["malas"] += 1
        else:
            mem["buenas"] += 1
        mem["ultimo_tono"] = tono
        mem["ultima_clave"] = clave
        self._ultimo_asiento_hablo = asiento

    def _peso_coherencia(self, asiento, tono):
        mem = self.memoria_asientos.get(asiento)
        if not mem:
            return 1.0
        if tono == "mal":
            return (1.0 + 0.35 * mem["malas"]) * max(0.5, 1.0 - 0.15 * mem["buenas"])
        return (1.0 + 0.25 * mem["buenas"]) * max(0.35, 1.0 - 0.25 * mem["malas"])

    def _quien(self, tono, clave=None):
        """Qué asiento lo dice: prioriza perfiles con trigger para `clave` y pondera por
        carácter + memoria en vuelo (coherencia de reacciones)."""
        if not self.asientos:
            return None
        lista = None
        if clave:
            afines = [(a, self.asientos[a]) for a in self._adultos()
                      if clave in PERSONALIDADES.get(self.perfiles.get(a), {}).get("triggers", ())]
            if afines:
                lista = afines
        if not lista:
            lista = [(a, self.asientos[a]) for a in self._adultos()]
        pesos = []
        for a, c in lista:
            base = (CARACTER + 1 - c) if tono == "mal" else (CARACTER + 1 + c)
            w = base * self._peso_coherencia(a, tono)
            if len(lista) > 1 and a == self._ultimo_asiento_hablo:
                w *= 0.5
            pesos.append(max(0.1, w))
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
        # Los segundos son de los de verdad: a x4, tres segundos del vuelo son una sola lectura, y un salto
        # de un dato (que acelerado pasa) armaba una emergencia
        desde = self.sostener.setdefault(motivo, self.t_sim)
        return self.t_sim - desde >= segundos * getattr(self, "ritmo", 1.0)

    def _golpe_de_g(self, g, t):
        """¿Hubo un golpe de fuerza G? A x1 basta una lectura, pero el juego da alguna disparada justo al
        cambiar la velocidad del tiempo, y las dos cosas llegan por aparte: la app puede creer que sigue
        a x1 un par de segundos más. Por eso se espera ese rato antes de creerle. Devuelve la fuerza."""
        if g is not None and (g >= G_FORCE_CRITICA or g <= -0.5) and self.golpe is None:
            self.golpe = (t, g)
        if self.golpe is None or t - self.golpe[0] < T_GOLPE_G:
            return None
        (cuando, fuerza), self.golpe = self.golpe, None
        cambio = self.ritmo_t is not None and abs(self.ritmo_t - cuando) <= T_GOLPE_G + 1
        return None if cambio or self.ritmo > 1 else fuerza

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
             "tono": tono, "t": t, "asiento": self._quien(tono, clave)}
        c["nombre"] = self.nombres.get(c["asiento"])
        c["pais"] = self.paises.get(c["asiento"])
        propias = frases_de_pais(c["pais"], clave)   # con la voz de su país, si la hay
        if propias:
            c["texto"] = propias[n % len(propias)]
        self._recordar(c["asiento"], tono, clave)
        self.comentarios.append(c)
        del self.comentarios[:-20]
        self.ult_comentario_t = t
        self.comentarios_t.append(t)
        return c

    def registrar_hecho(self, tipo, valor, resumen, asiento=None, nombre=None, fuente="cabina"):
        """Registra un hecho confirmado del vuelo (estatus Diamond/VIP, rol, promesa) sin duplicar."""
        val_norm = flota.normalizar(str(valor or ""))
        if not tipo or not val_norm:
            return None
        hecho = {
            "tipo": tipo,
            "valor": str(valor).strip()[:60],
            "resumen": str(resumen).strip()[:160],
            "asiento": asiento,
            "nombre": nombre,
            "fuente": fuente,
            "t": self.ult_t or 0.0,
        }
        for i, h in enumerate(self.hechos_confirmados):
            if h["tipo"] == tipo and flota.normalizar(h["valor"]) == val_norm and h.get("asiento") == asiento:
                self.hechos_confirmados[i] = hecho
                return hecho
        self.hechos_confirmados.append(hecho)
        del self.hechos_confirmados[:-12]
        return hecho

    def _detectar_hechos_en_texto(self, texto, fuente="piloto", asiento=None, nombre=None):
        """Extrae estatus (Diamond/VIP), roles declarados y promesas de servicio del texto."""
        raw = (texto or "").strip()
        if not raw:
            return []
        norm = flota.normalizar(raw)
        nuevos = []
        quien = nombre or (f"Asiento {asiento}" if asiento else ("El piloto" if fuente == "piloto" else "Un pasajero"))
        # 1. Estatus VIP / Diamond / Platino / Oro
        for clave, etiqueta in (
            ("diamond", "Diamond"), ("diamante", "Diamond"),
            ("platino", "Platino"), ("platinum", "Platino"),
            ("vip", "VIP"), ("oro", "Oro"), ("gold", "Oro"),
        ):
            if re.search(r"\b" + clave + r"\b", norm):
                if fuente == "pasajero":
                    res = f"{quien} ({asiento}) tiene estatus {etiqueta}" if asiento else f"{quien} tiene estatus {etiqueta}"
                    nuevos.append(self.registrar_hecho("estatus", etiqueta, res, asiento=asiento, nombre=nombre, fuente=fuente))
                else:
                    # Si el piloto confirma o menciona Diamond, no sobreescribe el asiento si ya existe uno
                    if not any(h["tipo"] == "estatus" and flota.normalizar(h["valor"]) == flota.normalizar(etiqueta)
                               for h in self.hechos_confirmados):
                        res = f"El piloto reconoció estatus {etiqueta} en cabina"
                        nuevos.append(self.registrar_hecho("estatus", etiqueta, res, fuente=fuente))
        # 2. Promesas de servicio hechas por el piloto
        if fuente == "piloto":
            m_prom = re.search(
                r"\b(comida\s+extra|snack\s+extra|doble\s+(?:comida|snack|bebida)|"
                r"(?:comida|bebida|cafe|trago|vino|champana|cortesia)\s+(?:extra|gratis|de\s+cortesia)|"
                r"les\s+(?:invito|daremos|vamos\s+a\s+dar)\s+[^.!?,]{3,40})",
                norm,
            )
            if m_prom:
                frag = m_prom.group(1).strip()
                nuevos.append(self.registrar_hecho(
                    "promesa", frag, f"Promesa del piloto: {frag}", fuente="piloto"
                ))
        # 3. Roles declarados por un pasajero
        if fuente == "pasajero":
            for pat, rol in (
                (r"\b(?:soy\s+)?(?:medico|medica|doctor|doctora)\b", "Médico a bordo"),
                (r"\b(?:es\s+mi\s+)?cumpleanos\b", "Cumpleaños a bordo"),
                (r"\bluna\s+de\s+miel\b", "Luna de miel"),
                (r"\bprimer\s+vuelo\b", "Primer vuelo"),
            ):
                if re.search(pat, norm):
                    res = f"{quien} ({asiento}): {rol}" if asiento else f"{quien}: {rol}"
                    nuevos.append(self.registrar_hecho("rol", rol, res, asiento=asiento, nombre=nombre, fuente=fuente))
        return [h for h in nuevos if h]

    def _fila_de(self, asiento):
        m = re.match(r"^(\d+)", str(asiento or ""))
        return int(m.group(1)) if m else 999

    def _ultimo_comentario_asiento(self, asiento):
        for c in reversed(self.comentarios):
            if c.get("asiento") == asiento:
                return c.get("texto")
        return None

    def _tension_asiento(self, asiento):
        mem = self.memoria_asientos.get(asiento) or {}
        humor_a = max(0, min(100, round(self.humor + self.asientos.get(asiento, 0))))
        return max(0, min(100, round((100 - humor_a) * 0.6 + mem.get("malas", 0) * 12)))

    def resolver_target_pasajero(self, texto):
        """Resuelve si el piloto se dirige a un pasajero por nombre:
        - exacto: coincidencia única en cabina
        - ambiguo: 2+ coincidencias -> prioriza al que habló más reciente o asiento más cercano
        - sin_coincidencia: vocativo claro de un nombre que no está a bordo -> cobertura con humor"""
        raw = (texto or "").strip()
        if not raw or not self.asientos:
            return None
        norm = flota.normalizar(raw)
        palabras_norm = set(re.findall(r"[a-z]{3,20}", norm))

        # 1. Buscar coincidencias por primer nombre contra pasajeros activos
        coincidencias = []
        for asiento, nombre in self.nombres.items():
            if asiento not in self.asientos or not nombre:
                continue
            primer = flota.normalizar(nombre.split()[0])
            if len(primer) >= 3 and primer in palabras_norm:
                coincidencias.append((asiento, nombre, primer))

        if coincidencias:
            # Si hay varios nombres distintos mencionados, nos quedamos con el que aparece primero en el texto
            coincidencias.sort(key=lambda x: norm.find(x[2]))
            primer_elegido = coincidencias[0][2]
            grupo = [c for c in coincidencias if c[2] == primer_elegido]
            estado = "exacto" if len(grupo) == 1 else "ambiguo"

            # Orden de desempate en ambigüedad: habló más reciente > asiento más cercano al último turno
            ult_ids = {}
            for c in self.comentarios:
                if c.get("asiento"):
                    ult_ids[c["asiento"]] = c.get("id", 0)
            fila_ref = self._fila_de(self._ultimo_asiento_hablo)

            def _clave_prioridad(item):
                a = item[0]
                hablo_ult = 1 if a == self._ultimo_asiento_hablo else 0
                id_rec = ult_ids.get(a, -1)
                dist_fila = -abs(self._fila_de(a) - fila_ref) if self._ultimo_asiento_hablo else 0
                return (hablo_ult, id_rec, dist_fila)

            elegido = max(grupo, key=_clave_prioridad)
            a_sel, n_sel, _ = elegido
            return {
                "estado": estado,
                "nombre_buscado": n_sel.split()[0],
                "asiento": a_sel,
                "nombre": n_sel,
                "perfil": self.perfiles.get(a_sel),
                "candidatos": [g[0] for g in grupo],
                "ultimo_comentario": self._ultimo_comentario_asiento(a_sel),
                "tension": self._tension_asiento(a_sel),
            }

        # 2. Alguien acababa de preguntarle algo: le está contestando a esa persona. Va antes del
        # vocativo: con «Tranquila, todo va bien» contestaban que no hay ninguna Tranquila a bordo.
        a_pet = charla.responde_a_peticion(self, raw)
        if a_pet:
            nom = self.nombres.get(a_pet) or "Pasajero"
            return {
                "estado": "exacto", "nombre_buscado": nom.split()[0], "asiento": a_pet, "nombre": nom,
                "perfil": self.perfiles.get(a_pet), "candidatos": [a_pet],
                "ultimo_comentario": self._ultimo_comentario_asiento(a_pet),
                "tension": self._tension_asiento(a_pet),
            }

        # 3. Vocativo explícito a un nombre propio que NO está a bordo
        stop = {
            "hola", "buenos", "buenas", "damas", "caballeros", "pasajeros", "pasajero", "pasajera",
            "tripulacion", "cabina", "capitan", "todos", "todas", "atencion", "bienvenidos", "bienvenidas",
            "gracias", "senores", "senoras", "amigos", "amigas", "familia", "equipo", "vuelo", "destino",
            "tiempo", "clima", "favor", "piloto", "copiloto", "azafata", "gente", "chicos", "muchachos",
            "estimados", "estimadas", "queridos", "queridas", "disculpen", "perdon", "aviso", "anuncio",
            "cinturones", "turbulencia", "descenso", "aterrizaje", "despegue", "crucero", "servicio",
            "tranquilo", "tranquila", "tranquilos", "tranquilas", "calma", "claro", "listo", "bueno", "bien", "vale",
            "perfecto", "entonces", "pues", "miren", "mire", "oigan", "vamos", "ahora", "hoy", "feliz", "saludos",
        }
        for info_t in GLOSARIO_TOPONIMOS.values():
            stop.add(flota.normalizar(info_t["nombre"]))
            for v in info_t["variantes"]:
                stop.add(flota.normalizar(v))

        m_voc = re.match(
            r"^\s*(?:(?:oye|oiga|mira|a\s+ver|ey|hey|para|señor|senor|señora|senora|don|doña|dona)\s+)?"
            r"([A-ZÁÉÍÓÚÑa-záéíóúñ]{3,20})(?:\s*[,!:]|\s+(?:respet|calla|calma|tranquil|sient|escuch|por\s+favor|pues))",
            raw,
        )
        if not m_voc:
            m_voc = re.search(
                r"\b(?:oye|oiga|para|señor|senor|señora|senora|don|doña|dona)\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,20})\b",
                raw,
            )
        if m_voc:
            cand = m_voc.group(1).strip()
            cand_norm = flota.normalizar(cand)
            if cand_norm not in stop and len(cand_norm) >= 3:
                return {
                    "estado": "sin_coincidencia",
                    "nombre_buscado": cand[:1].upper() + cand[1:],
                    "asiento": None,
                    "nombre": None,
                    "perfil": None,
                    "candidatos": [],
                    "ultimo_comentario": None,
                    "tension": 0,
                }
        return None

    def decir(self, texto, tono, asiento, clave="evento"):
        """Comentario directo de un pasajero (evento raro): sin presupuesto."""
        self.ultimo_id += 1
        nombre = self.nombres.get(asiento)
        c = {"id": self.ultimo_id, "clave": clave, "texto": texto, "tono": tono,
             "t": self.ult_t or 0.0, "asiento": asiento, "nombre": nombre}
        self._recordar(asiento, tono, clave)
        self._ultimo_asiento_hablo = asiento
        self._ultimo_emisor = {"asiento": asiento, "nombre": nombre, "texto": texto, "tono": tono}
        self._detectar_hechos_en_texto(texto, fuente="pasajero", asiento=asiento, nombre=nombre)
        self.comentarios.append(c)
        del self.comentarios[:-20]
        return c

    def _activar_evento_raro(self, clave, t):
        """Dispara un evento raro de cabina (máximo uno por vuelo) sin alterar self.asientos."""
        if self.sin_pasajeros or self.evento_raro_usado or not self.asientos or clave not in EVENTOS_RAROS:
            return None
        cfg = EVENTOS_RAROS[clave]
        pref = cfg.get("prefiere")
        todos = sorted(self._adultos())
        if pref:
            compat = [a for a in todos if self.perfiles.get(a) == pref] or todos
            # Coherencia con memoria en vuelo: si algún perfil compatible ya venía molesto, priorizarlo
            con_mem = [a for a in compat if (self.memoria_asientos.get(a) or {}).get("malas", 0) > 0]
            candidatos = con_mem or compat
        elif cfg.get("bonus_si_hay_medico"):
            # Si hay otros pasajeros además de médicos, preferimos que el desmayado no sea el médico
            candidatos = [a for a in todos if self.perfiles.get(a) != "medico"] or todos
        else:
            candidatos = todos
        asiento = self._rng.choice(candidatos)
        nombre = self.nombres.get(asiento)
        quien = nombre or ("El pasajero del %s" % asiento)
        medicos = [a for a in todos if self.perfiles.get(a) == "medico" and a != asiento]
        hay_medico = bool(cfg.get("bonus_si_hay_medico") and medicos)
        med_asiento = self._rng.choice(medicos) if hay_medico else None
        med_nombre = self.nombres.get(med_asiento) if med_asiento else None
        if clave == "desmayo":
            if hay_medico:
                med_txt = ("%s (%s)" % (med_nombre, med_asiento)) if med_nombre else ("asiento %s" % med_asiento)
                mensaje = ("%s se desmayó en el %s. Un médico a bordo (%s) ya lo está atendiendo; "
                           "se recomienda evaluar desvío." % (quien, asiento, med_txt))
            else:
                mensaje = ("%s se desmayó en el %s. La tripulación solicita asistencia médica "
                           "y recomienda evaluar desvío." % (quien, asiento))
        elif clave == "crisis_panico":
            mensaje = ("%s en el %s sufre una crisis de pánico. La tripulación está "
                       "calmando la situación." % (quien, asiento))
        elif clave == "amenaza":
            mensaje = ("Operaciones recibió una llamada anónima con una amenaza contra este vuelo. La tripulación revisa "
                       "la cabina con calma y pide aterrizar en el aeropuerto más cercano que sirva.")
        else:
            mensaje = ("%s en el %s está causando disturbios en cabina. La tripulación "
                       "pide evaluar un desvío." % (quien, asiento))
        impulso = cfg["humor_con_medico"] if hay_medico else cfg["humor"]
        self._impulso(impulso)
        self.evento_raro_usado = True
        self.evento_raro = {
            "clave": clave,
            "titulo": cfg["titulo"],
            "mensaje": mensaje,
            # Una amenaza no es culpa de nadie: no se señala a ningún pasajero
            "asiento": None if clave == "amenaza" else asiento,
            "nombre": None if clave == "amenaza" else nombre,
            "requiere_desvio": bool(cfg["requiere_desvio"]),
            "medico_a_bordo": hay_medico,
            "medico_asiento": med_asiento,
            "medico_nombre": med_nombre,
            "t": t,
        }
        if cfg["requiere_desvio"]:
            self._escalar_emergencia("EMERGENCIA_ACTIVA", "emergencia_cabina_" + clave, t, severidad=0.0, emitir=False)
        if clave == "amenaza":
            return self.decir("Están abriendo todos los maleteros y nadie nos dice por qué.", "mal", asiento, clave=clave)
        return self.decir(mensaje, "mal", asiento, clave=clave)

    def _calcular_consecuencias(self, causa, severidad):
        """Modelo determinista de consecuencias humanas tras incidente severo o impacto.
        Garantiza ilesos + heridos_leves + heridos_graves + fallecidos == ocupación."""
        ocup = len(self.asientos)
        sev = max(0.0, min(1.0, float(severidad)))
        if ocup <= 0 or sev <= 0.0:
            return {"causa": causa, "severidad": round(sev, 2), "ocupacion": ocup,
                    "ilesos": ocup, "heridos_leves": 0, "heridos_graves": 0, "fallecidos": 0}
        rng = random.Random(f"cons-{self.vuelo_n}-{causa}-{round(sev, 2)}-{ocup}")
        if sev < 0.35:
            leves = min(ocup, max(1, round(ocup * rng.uniform(0.04, 0.14))))
            graves, fall = 0, 0
        elif sev < 0.72:
            leves = min(ocup, max(1, round(ocup * rng.uniform(0.15, 0.35))))
            graves = min(ocup - leves, max(1, round(ocup * rng.uniform(0.04, 0.16))))
            fall = min(ocup - leves - graves, round(ocup * rng.uniform(0.0, 0.06)))
        else:
            fall = min(ocup, max(1, round(ocup * rng.uniform(0.08, 0.35))))
            graves = min(ocup - fall, max(1, round(ocup * rng.uniform(0.18, 0.38))))
            leves = min(ocup - fall - graves, max(1, round(ocup * rng.uniform(0.15, 0.32))))
        ilesos = max(0, ocup - leves - graves - fall)
        return {
            "causa": causa, "severidad": round(sev, 2), "ocupacion": ocup,
            "ilesos": ilesos, "heridos_leves": leves,
            "heridos_graves": graves, "fallecidos": fall,
        }

    def _escalar_emergencia(self, nuevo_estado, causa, t, severidad=0.0, detalle="", emitir=True):
        """Escala la máquina de estados de emergencia con motivo legible, acción y cooldown por tipo."""
        meta = ALERTAS_META.get(causa) or {
            "codigo": "ALT", "causa": str(causa or "Alerta en cabina").replace("_", " ").capitalize(),
            "severidad_txt": "alta" if nuevo_estado in ("EMERGENCIA_ACTIVA", "EVACUACION_IMPACTO") else "media",
            "accion": "desviar" if nuevo_estado in ("EMERGENCIA_ACTIVA", "EVACUACION_IMPACTO") else "manejar_cabina",
            "cooldown_s": 90.0,
        }
        cd = float(meta["cooldown_s"])
        if nuevo_estado != "EVACUACION_IMPACTO" and t is not None and cd > 0:
            ult = self._alerta_ult_t.get(causa)
            if ult is not None and (t - ult) < cd:
                return None
            # Margen mínimo entre vuelos para evitar alertas encadenadas al arrancar otro tramo
            if ult is not None and self.t_sim < MARGEN_ALERTA_ENTRE_VUELOS_S and (t - ult) < MARGEN_ALERTA_ENTRE_VUELOS_S:
                return None
        if t is not None:
            self._alerta_ult_t[causa] = t
        if _NIVEL_EMERGENCIA.get(nuevo_estado, 0) > _NIVEL_EMERGENCIA.get(self.estado_emergencia, 0):
            self.estado_emergencia = nuevo_estado
        inc = {
            "codigo": meta["codigo"],
            "tipo": causa,
            "causa": meta["causa"],
            "estado": self.estado_emergencia,
            "severidad": round(float(severidad), 2),
            "severidad_txt": meta["severidad_txt"],
            "accion": meta["accion"],
            "cooldown_s": cd,
            "t": t,
            "detalle": detalle,
        }
        self.incidentes.append(inc)
        self.ultima_alerta = inc
        if severidad > 0.0 and not self.sin_pasajeros:
            nuevo_cons = self._calcular_consecuencias(causa, severidad)
            if self.consecuencias is None or nuevo_cons["severidad"] >= self.consecuencias["severidad"]:
                self.consecuencias = nuevo_cons
        if not emitir or self.sin_pasajeros or not self.asientos:
            return None
        banco = CABINA_VIVA.get("emergencias", {}).get(causa)
        if not banco:
            return None
        txt = self._elegir_frase_unica(banco.get("frases") or ())
        if not txt:
            return None
        todos = sorted(self._adultos())
        perfs = set(banco.get("perfiles") or ())
        if self.modo_nocturno_silencio:
            compat = [a for a in todos if self.perfiles.get(a) == "durmiente"] or [a for a in todos if self.perfiles.get(a) in perfs]
        else:
            compat = [a for a in todos if self.perfiles.get(a) in perfs]
        asiento = self._rng.choice(compat or todos)
        return self.decir(txt, banco.get("tono", "mal"), asiento, clave="emerg_" + causa)

    def notificar_anuncio(self, clave, texto, t=None, fase=None):
        """Acopla cualquier anuncio reproducido (pestaña Anuncios: TTS, MP3 o chime) con
        Pasajeros: actualiza humor, tensión, memoria_anuncios y devuelve una reacción."""
        if self.sin_pasajeros or not self.asientos:
            return None
        cfg = CABINA_VIVA.get("anuncios_cabina", {}).get(clave) or {"delta": 1, "tono": "bien", "frases": ()}
        delta = cfg.get("delta", 1)
        self._impulso(delta)
        if clave in ("turbulencia", "motor_y_al_aire", "cinturones_on"):
            self.nervios_hasta = max(self.nervios_hasta or 0.0, self.t_sim + 300.0)
        elif clave in ("turbulencia_fin", "cinturones", "servicio"):
            if self.nervios_hasta is not None and self.t_sim < self.nervios_hasta:
                self.nervios_hasta = min(self.nervios_hasta, self.t_sim + 60.0)
        self._registrar_memoria_anuncio(texto or clave, "anuncio_" + clave, fase)
        frases = cfg.get("frases") or ()
        txt = self._elegir_frase_unica(frases)
        if not txt:
            return None
        asiento = self._rng.choice(sorted(self._adultos()))
        return self.decir(txt, cfg.get("tono", "bien"), asiento, clave="anuncio_" + clave)

    def _estimar_duracion_vuelo_min(self, muestra, ctx):
        """Estima duración total del vuelo en minutos a partir de despacho/fplan/telemetría."""
        ctx = ctx or {}
        if _num(ctx.get("duracion_min")) is not None:
            return float(ctx["duracion_min"])
        nm = _num(ctx.get("nm"))
        if nm is not None and nm > 0:
            return round(nm / 420.0 * 60.0 + 15.0, 1)
        sta = _num(ctx.get("sta"))
        ref = self.hora_salida if self.hora_salida is not None else _num((muestra or {}).get("local_time"))
        if sta is not None and ref is not None:
            d = (sta - ref) % 86400
            if 0 < d < 43200:
                return round(d / 60.0, 1)
        dpos = ctx.get("destino_pos")
        lat, lon = _num((muestra or {}).get("lat")), _num((muestra or {}).get("lon"))
        if dpos and lat is not None and lon is not None:
            la1, lo1, la2, lo2 = map(math.radians, (lat, lon, dpos[0], dpos[1]))
            h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
            dist = 2 * 3440.065 * math.asin(min(1.0, math.sqrt(h)))
            gs = max(350.0, _num((muestra or {}).get("gs"), 420.0))
            return round(dist / gs * 60.0 + 12.0, 1)
        return None

    def _emitir_reaccion_servicio(self, clave_banco, permitir_micro=False):
        banco = CABINA_VIVA.get("servicio_bordo") or {}
        if self.sin_pasajeros or not self.asientos:
            return []
        todos = sorted(self._adultos())
        usados = set()
        salida = []
        if permitir_micro and len(todos) >= 2:
            pares = banco.get("micro_charla_inicio") or ()
            frescos = [p for p in pares if p[0]["texto"] not in self._frases_usadas]
            if frescos and self._rng.random() < PROB_MICRO_CHARLA:
                par = self._rng.choice(frescos)
                for idx, turno in enumerate(par):
                    pers = turno.get("personalidad")
                    compat = [a for a in todos if a not in usados and self.perfiles.get(a) == pers]
                    pool = compat or [a for a in todos if a not in usados]
                    if not pool:
                        break
                    asiento = self._rng.choice(pool)
                    usados.add(asiento)
                    c = self.decir(turno["texto"], turno["tono"], asiento, clave="serv_" + clave_banco)
                    self._frases_usadas.add(turno["texto"])
                    resp_a = salida[0]["asiento"] if idx > 0 and salida else None
                    salida.append(dict(c, perfil=self.perfiles.get(asiento), responde_a=resp_a))
                return salida
        items = banco.get(clave_banco) or ()
        frescos = [it for it in items if it["texto"] not in self._frases_usadas]
        elegido = self._rng.choice(frescos or items) if items else None
        if not elegido:
            return []
        pers = elegido.get("personalidad")
        compat = [a for a in todos if self.perfiles.get(a) == pers]
        asiento = self._rng.choice(compat or todos)
        c = self.decir(elegido["texto"], elegido.get("tono", "bien"), asiento, clave="serv_" + clave_banco)
        self._frases_usadas.add(elegido["texto"])
        salida.append(dict(c, perfil=self.perfiles.get(asiento), responde_a=None))
        return salida

    def _emitir_comentario_clima(self, etiqueta, fase):
        """Emite un comentario climático acorde al arquetipo (máximo 1 vez por etiqueta y fase)."""
        if self.sin_pasajeros or not self.asientos:
            return None
        llave = (fase, etiqueta)
        if llave in self._clima_fases_comentadas:
            return None
        items = (CABINA_VIVA.get("clima") or {}).get(etiqueta) or ()
        if not items:
            return None
        frescos = [it for it in items if it["texto"] not in self._frases_usadas]
        elegido = self._rng.choice(frescos or items)
        todos = sorted(self._adultos())
        pers = elegido.get("personalidad")
        compat = [a for a in todos if self.perfiles.get(a) == pers]
        asiento = self._rng.choice(compat or todos)
        self._clima_fases_comentadas.add(llave)
        self._frases_usadas.add(elegido["texto"])
        return self.decir(elegido["texto"], elegido.get("tono", "bien"), asiento, clave="clima_" + etiqueta)

    def inyectar_recurrentes(self, lista):
        """Asigna 1-2 pasajeros recurrentes (VIP) a asientos ocupados sin duplicar nombres ni asientos."""
        if not lista or self.sin_pasajeros or not self.asientos:
            return []
        asientos_disp = [a for a in sorted(self._adultos()) if a not in self.recurrentes]
        nombres_en_uso = set(self.nombres.values())
        asignados = []
        for rec in lista:
            nombre = (rec.get("nombre") or "").strip()
            if not nombre or not asientos_disp:
                continue
            # Evitar duplicar el mismo nombre dentro del mismo vuelo
            asiento_dup = next((a for a, n in self.nombres.items() if n == nombre), None)
            if asiento_dup and asiento_dup in self.recurrentes:
                continue
            asiento = asiento_dup if (asiento_dup and asiento_dup in asientos_disp) else self._rng.choice(asientos_disp)
            asientos_disp.remove(asiento)
            if asiento_dup is None and nombre in nombres_en_uso:
                continue
            self.nombres[asiento] = nombre
            nombres_en_uso.add(nombre)
            if rec.get("perfil") in PERSONALIDADES:
                self.perfiles[asiento] = rec["perfil"]
            if rec.get("edad") is not None:
                self.edades[asiento] = rec["edad"]
            # Los vuelos viejos guardaron el sexo sorteado: si el nombre lo dice, manda el nombre
            sexo = sexo_de(nombre) or rec.get("genero")
            if sexo in GENEROS:
                self.generos[asiento] = sexo
            if rec.get("pais"):
                self.paises[asiento] = rec["pais"]
            # Lo que vivió contigo le cambia el carácter: llega confiado o llega con miedo
            self.asientos[asiento] = 10 if self._recuerda_bien(rec) else -12
            info = dict(rec, recurrente=True, asiento=asiento)
            self.recurrentes[asiento] = info
            asignados.append(info)
        return asignados

    @staticmethod
    def _recuerda_bien(rec):
        sat, fpm = rec.get("ultima_satisfaccion"), rec.get("ultimo_fpm")
        return not (rec.get("hubo_incidente") or (sat is not None and sat < 55)
                    or (fpm is not None and abs(fpm) >= FPM_LO_RECUERDA))

    def recurrente_que_habla(self, momento):
        """Uno al subir ("tierra") y otro en crucero: un comentario por momento."""
        if momento in self.recurrentes_dichos:
            return None
        callados = [a for a in sorted(self.recurrentes) if a not in self.recurrentes_dichos.values()]
        if not callados:
            return None
        self.recurrentes_dichos[momento] = callados[0]
        return self.comentario_recurrente(callados[0])

    def comentario_recurrente(self, asiento=None):
        """Genera un comentario de pasajero recurrente referenciando su vuelo anterior."""
        if not self.recurrentes or self.sin_pasajeros:
            return None
        a = asiento if (asiento in self.recurrentes) else sorted(self.recurrentes)[0]
        rec = self.recurrentes[a]
        en = self.idioma == "en"
        dest = rec.get("ultimo_destino_ciudad") or rec.get("ultimo_destino") or ("last time" if en else "la otra vez")
        fpm = rec.get("ultimo_fpm")
        tono = "bien" if self._recuerda_bien(rec) else "mal"
        if tono == "mal" and fpm is not None and abs(fpm) >= FPM_LO_RECUERDA:
            txts = ([f"My back still remembers that landing in {dest}. Gently today, please.",
                     f"Same captain as the {dest} flight? I'm tightening my belt already."] if en else
                    [f"Mi espalda todavía se acuerda del aterrizaje en {dest}. Hoy suavecito, por favor.",
                     f"¿Es el mismo capitán del vuelo a {dest}? Ya me voy apretando el cinturón."])
        elif tono == "mal":
            txts = ([f"I still remember how the {dest} flight went. Hoping for a quiet one today.",
                     f"After {dest} I said never again, and here I am."] if en else
                    [f"Todavía me acuerdo de lo que pasamos en el vuelo a {dest}, ojalá hoy salga todo tranquilo.",
                     f"Después de lo de {dest} dije que no volvía, y mírame aquí."])
        elif int(rec.get("vuelos_previos") or 1) >= 2:
            n = int(rec["vuelos_previos"]) + 1
            txts = ([f"Flight number {n} with this captain. The one to {dest} was lovely."] if en else
                    [f"Con este ya van {n} vuelos con este capitán. El de {dest} estuvo muy bueno."])
        else:
            txts = ([f"I flew to {dest} with this same captain. Great flight, glad to be back.",
                     f"Oh, the captain from the {dest} flight! We're in good hands."] if en else
                    [f"Yo volé a {dest} con este mismo capitán. Muy buen vuelo, por eso repito.",
                     f"¡Ah, el capitán del vuelo a {dest}! Vamos en buenas manos."])
        txt = self._rng.choice(txts)
        return self.decir(txt, tono, a, clave="recurrente_vip")

    def registrar_desvio(self, destino_original, icao_alterno, nombre_alterno, t=None, motivo=None):
        """Registra desvío a aeropuerto alterno sin borrar pasajeros ni memoria corta."""
        self.desvio = {
            "desvio": True,
            "destino_original": destino_original,
            "destino_alterno": icao_alterno,
            "nombre_alterno": nombre_alterno or icao_alterno,
            "motivo": motivo,
        }
        self._registrar_memoria_anuncio(f"Desvío a {nombre_alterno or icao_alterno} ({icao_alterno})", "desvio_emergencia")
        if self.sin_pasajeros or not self.asientos:
            return None
        todos = sorted(self._adultos())
        compat = [a for a in todos if self.perfiles.get(a) in ("nervioso", "medico", "frecuente", "familia")]
        asiento = self._rng.choice(compat or todos)
        lugar, en = nombre_alterno or icao_alterno, self.idioma == "en"
        if self.estado_emergencia == "NORMAL" and not self.evento_raro:
            # Decisión del capitán, sin emergencia: fastidia, pero con un porqué se entiende
            porque = {"clima": ("por el clima", "because of the weather"),
                      "combustible": ("por combustible", "for fuel"),
                      "tecnico": ("por una revisión técnica", "for a technical check")}.get(motivo)
            if en:
                txt = f"So we're going to {lugar} {porque[1]}. Fine, safety first." if porque else f"{lugar}? That's not where I was going..."
            else:
                txt = f"Entonces vamos a {lugar} {porque[0]}. Bueno, primero la seguridad." if porque else f"¿A {lugar}? Pero si yo no iba para allá..."
            return self.decir(txt, "mal", asiento, clave="desvio_capitan")
        txt = (f"We're diverting to {lugar}. What a relief to land soon." if en
               else f"Nos desviamos a {lugar}, qué tranquilidad bajar cuanto antes.")
        return self.decir(txt, "mal", asiento, clave="emerg_desvio")

    def cancelar_desvio(self, nombre_destino):
        """El capitán vuelve al destino original."""
        self.desvio = None
        self._registrar_memoria_anuncio(f"Desvío cancelado, seguimos a {nombre_destino}", "desvio_cancelado")
        if self.sin_pasajeros or not self.asientos:
            return None
        txt = (f"Back to {nombre_destino} after all. Good." if self.idioma == "en"
               else f"Al final sí vamos a {nombre_destino}. Menos mal.")
        return self.decir(txt, "bien", self._rng.choice(sorted(self._adultos())), clave="desvio_cancelado")

    def _paso_servicio(self, fase, dt, t, muestra, ctx, vivos):
        """Evalúa disponibilidad, progreso y suspensión automática del servicio a bordo."""
        nuevos = []
        self._servicio_fase = fase
        est_dur = self._estimar_duracion_vuelo_min(muestra, ctx)
        if est_dur is not None:
            prev = self.servicio["duracion_vuelo_min"]
            self.servicio["duracion_vuelo_min"] = max(prev, est_dur) if prev is not None else est_dur
        turbulento = (self.estado_emergencia != "NORMAL") or ("turbulencia" in (vivos or ()))
        self._carrito_quieto = turbulento
        estado = self.servicio["estado"]

        if estado == "OFRECIENDO_BEBIDA_SNACK":
            if turbulento:
                self.servicio["estado"] = "SUSPENDIDO_TURBULENCIA"
                self.servicio["suspensiones"] += 1
                self._impulso(-3)
                nuevos.extend(self._emitir_reaccion_servicio("suspendido"))
            elif fase in ("descenso", "aproximacion", "aterrizaje", "rodaje_llegada", "llegada"):
                if self.servicio["progreso"] >= 70:
                    self.servicio["estado"] = "SERVICIO_COMPLETADO"
                    self.servicio["completado"] = True
                    self.servicio["progreso"] = 100
                else:
                    self.servicio["estado"] = "NO_INICIADO"
                    self.servicio["progreso"] = 0
                    self._servicio_s = 0.0
            elif fase == "crucero" and dt > 0:
                self._servicio_s += dt
                prog = min(100, round(100 * self._servicio_s / SERVICIO_DURACION_S))
                self.servicio["progreso"] = prog
                if prog >= 50 and not getattr(self, "_inicio_dicho", True):
                    self._inicio_dicho = True
                    nuevos.extend(self._emitir_reaccion_servicio("inicio", permitir_micro=True))
                elif prog >= 100:
                    self._comio_t = self.t_sim
                    self.servicio["estado"] = "SERVICIO_COMPLETADO"
                    self.servicio["completado"] = True
                    self._impulso(+4)
                    nuevos.extend(self._emitir_reaccion_servicio("completado"))

        estado = self.servicio["estado"]
        dur = self.servicio["duracion_vuelo_min"]
        if self.sin_pasajeros:
            disp, mot = False, "Vuelo de carga"
        elif estado == "SERVICIO_COMPLETADO":
            disp, mot = False, "Servicio completado"
        elif estado == "OFRECIENDO_BEBIDA_SNACK":
            disp, mot = False, "Sirviendo bebidas y snacks…"
        elif turbulento:
            disp, mot = False, "Suspendido por turbulencia/alerta"
        elif fase != "crucero":
            # Que se sepa cuándo (2026-12-21: el usuario no sabía cuándo podía darlo)
            if fase in (None, "puerta", "rodaje_salida", "despegue", "ascenso"):
                disp, mot = False, "Empieza al llegar a crucero"
            else:
                disp, mot = False, "Ya no: estamos bajando"
        elif dur is None or dur < SERVICIO_DURACION_MIN:
            disp, mot = False, "No disponible en vuelo corto (< 40 min)"
        elif estado == "SUSPENDIDO_TURBULENCIA":
            disp, mot = True, "Listo para reanudar servicio"
        else:
            disp, mot = True, "Listo para iniciar servicio"
        self.servicio["disponible"] = disp
        self.servicio["motivo"] = mot
        return nuevos

    def reparto(self):
        """Por dónde va la comida, para la vista de pasajero. None si no hay nada en las mesas. `pasa`: dónde está
        el carrito, de 0 (adelante) a 1 (atrás), o None si nadie está repartiendo; `servido`: hasta dónde ya comieron.
        Vale igual si lo pide el capitán o si sale solo con el anuncio (`comida_t`)."""
        if self.sin_pasajeros or self._servicio_fase != "crucero":
            return None
        fin = getattr(self, "_comio_t", None)         # un vuelo guardado antes de esto no lo trae
        ya = fin is not None and self.t_sim - fin < MESA_PUESTA_S
        estado, va = self.servicio["estado"], None
        if estado in ("OFRECIENDO_BEBIDA_SNACK", "SUSPENDIDO_TURBULENCIA"):
            va = self._servicio_s / SERVICIO_DURACION_S
        elif self.comida_t is not None:
            va = 1.0 - (self.comida_t - self.t_sim) / T_COMIDA
        if va is None:
            return {"pasa": None, "servido": 1.0} if ya else None
        va = round(max(0.0, min(1.0, va)), 4)
        quieto = estado == "SUSPENDIDO_TURBULENCIA" or getattr(self, "_carrito_quieto", False)
        return {"pasa": None if quieto else va, "servido": 1.0 if ya else va}

    def iniciar_servicio(self, t=None, fase=None):
        """Activa o reanuda el servicio a bordo en crucero estable (idempotente ante doble clic)."""
        if self.sin_pasajeros or not self.asientos:
            raise ValueError("No hay pasajeros a bordo.")
        est = self.servicio["estado"]
        if est in ("OFRECIENDO_BEBIDA_SNACK", "SERVICIO_COMPLETADO"):
            return {"idempotente": True, "servicio": dict(self.servicio), "reacciones": []}
        if not self.servicio["disponible"]:
            raise ValueError(self.servicio["motivo"] or "Servicio no disponible.")
        self.servicio["estado"] = "OFRECIENDO_BEBIDA_SNACK"
        self.servicio["disponible"] = False
        self.servicio["motivo"] = "Sirviendo bebidas y snacks…"
        # Sesgo positivo por arquetipos presentes en cabina
        pesos_arq = {"familia": 1.6, "turista": 1.4, "exigente": 1.3, "ejecutivo": 1.1}
        presentes = {self.perfiles.get(a) for a in self.asientos}
        bonus = 4 + sum(1 for k in pesos_arq if k in presentes)
        self._impulso(min(9, bonus))
        self._registrar_memoria_anuncio("Servicio a bordo de bebidas y snacks", "servicio_bordo", fase or self._servicio_fase)
        self._inicio_dicho = False       # sus comentarios ("qué bien cayó el cafecito") van a mitad del servicio
        return {"idempotente": False, "servicio": dict(self.servicio), "reacciones": []}

    def _elegir_frase_unica(self, candidatas):
        """Elige una frase que no se haya repetido en este vuelo (anti-repetición)."""
        frescas = [f for f in candidatas if f not in self._frases_usadas and not _es_frase_prohibida(f)]
        pool = frescas or [f for f in candidatas if not _es_frase_prohibida(f)]
        if not pool:
            return None
        elegida = self._rng.choice(pool)
        self._frases_usadas.add(elegida)
        return elegida

    def _registrar_memoria_anuncio(self, texto, intencion, fase=None):
        self.memoria_anuncios.append({
            "texto": texto, "intencion": intencion, "fase": fase or "crucero", "t": self.ult_t or 0.0,
        })
        del self.memoria_anuncios[:-MEMORIA_ANUNCIOS_MAX]

    def anuncio_voz(self, texto, modo="local", ia_res=None, fase=None, tipo_brief=None, destino_real=None, ctx=None, tono_humor=None):
        """Procesa un anuncio del capitán por micrófono/texto (Cabina Viva): clasifica en 8
        intenciones, usa memoria corta de anuncios, hechos confirmados, resolución de objetivo
        por nombre (`target_pasajero`), tono de humor (`familiar`/`broma_cabina`/`crudo_controlado`),
        regionalismos suaves, anti-repetición, micro-charlas (~30%) y brief opcional."""
        limpio = (texto or "").strip()
        if not limpio:
            raise ValueError("El anuncio está vacío.")
        tono_ef = normalizar_tono_humor(tono_humor if tono_humor is not None else self.tono_humor)
        region_info = resolver_region_modismo(ctx)
        brief_ev = (evaluar_brief_cabina(limpio, tipo_brief, destino_real=destino_real, clima_real=self.clima_actual)
                    if tipo_brief in ("salida", "aproximacion") else None)
        if self.sin_pasajeros:
            info = clasificar_anuncio_voz(limpio, self.memoria_anuncios, self.humor)
            self._registrar_memoria_anuncio(limpio, info["intencion"], fase)
            out = {"intencion": info["intencion"], "tono": info["tono"], "delta_humor": 0,
                   "micro_charla": False, "reacciones": [], "fuente": "local",
                   "tono_humor": tono_ef, "region_modismo": region_info["clave"] if region_info else None,
                   "target_pasajero": None, "hechos_confirmados": list(self.hechos_confirmados)}
            if brief_ev:
                out["brief"] = brief_ev
            return out

        target = self.resolver_target_pasajero(limpio)
        self._detectar_hechos_en_texto(limpio, fuente="piloto")

        def _aplicar_brief(salida):
            ctx_ancla = dict(ctx or {}, fase=(ctx or {}).get("fase") or fase,
                             aeronave=(ctx or {}).get("aeronave") or (ctx or {}).get("tipo") or self.tipo_avion)
            salida["ancla_vuelo"] = _ancla_vuelo(ctx_ancla)
            salida["tono_humor"] = tono_ef
            salida["region_modismo"] = region_info["clave"] if region_info else None
            salida["target_pasajero"] = target
            salida["hechos_confirmados"] = list(self.hechos_confirmados)
            if not brief_ev:
                return salida
            b = brief_ev["bonus_confianza"]
            if b:
                self._impulso(b)
                salida["delta_humor"] = max(IA_DELTA_MIN, min(IA_DELTA_MAX, salida["delta_humor"] + b))
            if b > 0 and self.nervios_hasta is not None and self.t_sim < self.nervios_hasta:
                self.nervios_hasta = min(self.nervios_hasta, self.t_sim + 30.0)
            if brief_ev["destino_contradicho"] and self.asientos:
                compat = [a for a in sorted(self._adultos()) if self.perfiles.get(a) in ("nervioso", "exigente", "frecuente")]
                asiento = self._rng.choice(compat or sorted(self._adultos()))
                txt_conf = _formatear_ritmo_tts(f"¿Cómo así? ¿No íbamos para {destino_real}? Qué confusión con ese anuncio.")
                c_conf = self.decir(txt_conf, "mal", asiento, clave="voz_brief_confusion")
                salida["reacciones"].insert(0, dict(c_conf, perfil=self.perfiles.get(asiento),
                                                    personalidad=self.perfiles.get(asiento), responde_a=None))
                salida["tono"] = "mal"
            salida["brief"] = brief_ev
            return salida
        if modo == "ia":
            ia = ia_res if ia_res is not None else clasificar_anuncio_voz_ia(
                limpio, fase=fase, humor=self.humor, memoria=self.memoria_anuncios,
                ctx=ctx, hechos=self.hechos_confirmados, target=target, tono_humor=tono_ef,
                tramo_anterior=self.resumen_tramo_anterior(), nivel_fatiga=self.nivel_fatiga,
            )
            if ia:
                self._impulso(ia["delta_humor"])
                todos = sorted(self._adultos())
                usados = set()
                reacciones = []
                for idx_i, item in enumerate(ia["reacciones"]):
                    pers = item.get("personalidad")
                    if idx_i == 0 and target and target.get("estado") in ("exacto", "ambiguo") and target.get("asiento") in self.asientos:
                        asiento = target["asiento"]
                    elif item.get("asiento") in self.asientos and item["asiento"] not in usados:
                        asiento = item["asiento"]      # la IA eligió a alguien de la lista
                    else:
                        compat = [a for a in todos if a not in usados and self.perfiles.get(a) == pers] if pers else []
                        pool = compat or [a for a in todos if a not in usados]
                        if not pool:
                            break
                        asiento = self._rng.choice(pool)
                    usados.add(asiento)
                    t_item = item.get("tono") or ia["tono"]
                    txt_coh, _ = validar_coherencia_climatica(item["texto"], self.clima_actual)
                    txt_item = _formatear_ritmo_tts(txt_coh)
                    c = self.decir(txt_item, t_item, asiento, clave="voz_" + ia["intencion"])
                    self._frases_usadas.add(txt_item)
                    resp_idx = item.get("responde_a")
                    resp_asiento = (reacciones[resp_idx]["asiento"]
                                    if isinstance(resp_idx, int) and 0 <= resp_idx < len(reacciones) else None)
                    reacciones.append(dict(c, perfil=self.perfiles.get(asiento),
                                           personalidad=pers or self.perfiles.get(asiento),
                                           responde_a=resp_asiento))
                self._registrar_memoria_anuncio(limpio, ia["intencion"], fase)
                charla.anotar(self, limpio, target.get("asiento") if target else None)
                return _aplicar_brief({"intencion": ia["intencion"], "tono": ia["tono"],
                        "delta_humor": ia["delta_humor"], "micro_charla": bool(ia.get("micro_charla")),
                        "reacciones": reacciones, "fuente": "ia", "proveedor": ia.get("proveedor")})

        info = clasificar_anuncio_voz(limpio, self.memoria_anuncios, self.humor)
        propia = (charla.respuesta_local(self, target["asiento"], limpio)
                  if target and target.get("asiento") in self.asientos else None)
        charla.anotar(self, limpio, target.get("asiento") if target else None)
        norm_limpio = flota.normalizar(limpio)
        # Bromas, sarcasmo o piques (con o sin nombre) sin señal real de peligro NUNCA escalan a emergencia
        _emerg_reales = ("fuego", "humo", "falla", "motor", "despresur", "mayday", "pan-pan",
                         "evacu", "desvio", "desmayo", "emergencia", "medico", "oxigeno",
                         "hidraulic", "incendio", "forzoso")
        _pistas_broma = ("broma", "chiste", "paracaidas", "respetame", "callate", "aplaud",
                         "doy la vuelta", "te bajo", "bajar aqui", "jaja", "jeje", "sarcasm")
        es_broma_o_pique = bool(target) or any(w in norm_limpio for w in _pistas_broma)
        if es_broma_o_pique and info["intencion"] == "emergencia_incidente" and not any(w in norm_limpio for w in _emerg_reales):
            info = dict(info, intencion="broma_casual_random", tono="bien", delta_humor=max(1, info["delta_humor"]))
        elif es_broma_o_pique and info["intencion"] != "emergencia_incidente" and not any(w in norm_limpio for w in _emerg_reales):
            info["delta_humor"] = max(1, info["delta_humor"])
        # Anti-contradicción climática: si el piloto promete cielo despejado/buen clima en plena tormenta/lluvia/neblina
        if self.clima_actual and self.clima_actual["etiqueta"] in ("tormenta", "lluvia_ligera", "neblina_baja_visibilidad"):
            if any(w in norm_limpio for w in ("despejad", "buen clima", "buen tiempo", "sin lluvia", "cielo claro", "clear sky", "smooth")):
                info["referencia"] = "clima_contradicho"
                info["tono"] = "mal"
                info["delta_humor"] = min(info["delta_humor"], -4)
        self._impulso(info["delta_humor"])
        todos = sorted(self._adultos())
        usados = set()
        reacciones = []
        micro = False

        # Cobertura con humor si el piloto nombró a alguien que NO está a bordo
        if target and target.get("estado") == "sin_coincidencia" and todos:
            nb = target["nombre_buscado"]
            coberturas = (
                f"Acá no hay ningún {nb}, capitán. ¿Hablaba con el copiloto?",
                f"En esta cabina no viaja ningún {nb}, capitán. ¿Seguro que no se equivocó de vuelo?",
                f"Nadie levantó la mano por {nb}, capitán. Parece que el radio le está jugando una broma.",
            )
            compat_c = [a for a in todos if self.perfiles.get(a) in ("chistoso", "frecuente", "turista")]
            asiento = self._rng.choice(compat_c or todos)
            txt_c = _formatear_ritmo_tts(self._elegir_frase_unica(coberturas) or coberturas[0])
            c = self.decir(txt_c, "bien", asiento, clave="voz_cobertura_nombre")
            reacciones.append(dict(c, perfil=self.perfiles.get(asiento),
                                   personalidad=self.perfiles.get(asiento), responde_a=None))
            self._registrar_memoria_anuncio(limpio, "broma_casual_random", fase)
            return _aplicar_brief({"intencion": "broma_casual_random", "tono": "bien",
                    "delta_humor": max(1, info["delta_humor"]), "micro_charla": False,
                    "reacciones": reacciones, "fuente": "local"})

        # Continuidad con hechos confirmados (ej. Diamond + promesa de comida/bebida extra)
        hecho_estatus = next((h for h in reversed(self.hechos_confirmados)
                              if h["tipo"] == "estatus" and h.get("asiento") in self.asientos
                              and flota.normalizar(h["valor"]) in norm_limpio), None)
        if hecho_estatus and not target:
            a_h = hecho_estatus["asiento"]
            et_h = hecho_estatus["valor"]
            frases_h = (
                f"Aquí reportándose desde el {a_h}, capitán. Con gusto recibo ese detalle {et_h}.",
                f"Al fin reconocen el estatus {et_h} en cabina. Muchas gracias, capitán.",
                f"Tomo la palabra desde el {a_h}, capitán. Los {et_h} sí que lo agradecemos.",
            )
            txt_h = _formatear_ritmo_tts(self._elegir_frase_unica(frases_h) or frases_h[0])
            c = self.decir(txt_h, "bien", a_h, clave="voz_hecho_" + info["intencion"])
            reacciones.append(dict(c, perfil=self.perfiles.get(a_h),
                                   personalidad=self.perfiles.get(a_h), responde_a=None))
            self._registrar_memoria_anuncio(limpio, info["intencion"], fase)
            return _aplicar_brief({"intencion": info["intencion"], "tono": "bien",
                    "delta_humor": max(2, info["delta_humor"]), "micro_charla": False,
                    "reacciones": reacciones, "fuente": "local"})

        # Si hay target exacto o ambiguo en cabina, ese pasajero responde primero según tono_humor
        if target and target.get("estado") in ("exacto", "ambiguo") and target.get("asiento") in self.asientos:
            a_t = target["asiento"]
            usados.add(a_t)
            tenso = target.get("tension", 0) >= 50
            bancos_target = {
                "familiar": (
                    ("Con mucho gusto, capitán, aquí sigo tranquilo disfrutando el vuelo.", "bien"),
                    ("Todo en orden por acá, capitán. Gracias por estar pendiente.", "bien"),
                ),
                "broma_cabina": (
                    ("Tranquilo, capitán, que acá estoy sentado juicioso. Solo era un comentario.", "bien"),
                    ("Ay capitán, no se lo tome tan personal. Mejor concentre esos ojos en la ruta.", "bien"),
                ),
                "crudo_controlado": (
                    ("Uy, qué delicado salió el capitán hoy. Tranquilo, que acá me quedo quieto.", "bien"),
                    ("Listo, capitán, ya bajo la voz. Pero aterrice suave para que quedemos a mano.", "mal" if tenso else "bien"),
                ),
            }
            txt_t, tono_t = self._rng.choice(bancos_target[tono_ef])
            if propia and propia[0]:       # con su carácter, o sobre lo que había preguntado
                txt_t, tono_t = propia[0], propia[1]
                self._impulso(propia[2])
            txt_t = _formatear_ritmo_tts(_aplicar_modismo_suave(txt_t, self._region_modismo_de(a_t, region_info), tono_ef, self._rng))
            c = self.decir(txt_t, tono_t, a_t, clave="voz_target_" + info["intencion"])
            reacciones.append(dict(c, perfil=self.perfiles.get(a_t),
                                   personalidad=self.perfiles.get(a_t), responde_a=None))
            self._registrar_memoria_anuncio(limpio, info["intencion"], fase)
            return _aplicar_brief({"intencion": info["intencion"], "tono": tono_t,
                    "delta_humor": max(1, info["delta_humor"]), "micro_charla": False,
                    "reacciones": reacciones, "fuente": "local"})

        # ~30% de probabilidad de micro-charla cruzada entre dos pasajeros (si hay pares frescos)
        pares = CABINA_VIVA.get("micro_charlas", {}).get(info["intencion"], ())
        pares_frescos = [p for p in pares if p[0]["texto"] not in self._frases_usadas]
        if len(todos) >= 2 and pares_frescos and self._rng.random() < PROB_MICRO_CHARLA:
            par = self._rng.choice(pares_frescos)
            micro = True
            for idx, turno in enumerate(par):
                pers = turno.get("personalidad")
                compat = [a for a in todos if a not in usados and self.perfiles.get(a) == pers]
                pool = compat or [a for a in todos if a not in usados]
                if not pool:
                    break
                asiento = self._rng.choice(pool)
                usados.add(asiento)
                txt_m = _formatear_ritmo_tts(turno["texto"])
                c = self.decir(txt_m, turno["tono"], asiento, clave="voz_" + info["intencion"])
                self._frases_usadas.add(turno["texto"])
                resp_a = reacciones[0]["asiento"] if idx > 0 and reacciones else None
                reacciones.append(dict(c, perfil=self.perfiles.get(asiento),
                                       personalidad=self.perfiles.get(asiento), responde_a=resp_a))
        else:
            compatibles = [a for a in todos if self.perfiles.get(a) in info["perfiles"]]
            n_reacs = min(info["n"], len(todos))
            # Si hay referencia cruzada con memoria corta, la primera reacción hace alusión a ella
            ref_frases = CABINA_VIVA.get("referencias_cruzadas", {}).get(info.get("referencia") or "", ())
            for i in range(n_reacs):
                pool = [a for a in compatibles if a not in usados] or [a for a in todos if a not in usados]
                if not pool:
                    break
                asiento = self._rng.choice(pool)
                usados.add(asiento)
                txt = (self._elegir_frase_unica(ref_frases) if (i == 0 and ref_frases) else None)
                if not txt:
                    txt = self._elegir_frase_unica(info["reacciones"])
                if not txt:
                    break
                if i == 0 and region_info and info["intencion"] in ("saludo_despedida", "broma_casual_random", "datos_vuelo"):
                    txt = _aplicar_modismo_suave(txt, self._region_modismo_de(asiento, region_info), tono_ef, self._rng)
                txt, _ = validar_coherencia_climatica(txt, self.clima_actual)
                txt = _formatear_ritmo_tts(txt)
                c = self.decir(txt, info["tono"], asiento, clave="voz_" + info["intencion"])
                reacciones.append(dict(c, perfil=self.perfiles.get(asiento),
                                       personalidad=self.perfiles.get(asiento), responde_a=None))

        self._registrar_memoria_anuncio(limpio, info["intencion"], fase)
        return _aplicar_brief({"intencion": info["intencion"], "tono": info["tono"],
                "delta_humor": info["delta_humor"], "micro_charla": micro,
                "reacciones": reacciones, "fuente": "local"})

    def _cerrar_amenaza(self, quieto, dt):
        """Ya en tierra y quietos, revisan el avión y no hay nada: la gente se puede bajar como siempre."""
        ev = self.evento_raro
        if not ev or ev["clave"] != "amenaza" or not ev["requiere_desvio"]:
            return None
        ev["revisado_s"] = ev.get("revisado_s", 0.0) + dt if quieto else 0.0
        if ev["revisado_s"] < AMENAZA_REVISION_S:
            return None
        ev.update(requiere_desvio=False, titulo="Falsa alarma",
                  mensaje="Los expertos revisaron el avión de punta a punta y no había nada. Bien hecho, capitán.")
        if self.estado_emergencia == "EMERGENCIA_ACTIVA" and not self.consecuencias:
            self.estado_emergencia = "NORMAL"
        self._impulso(16)
        gente = sorted(self._adultos())
        return self.decir("Era falsa alarma. Qué susto, pero qué bien lo manejaron.", "bien", self._rng.choice(gente), clave="amenaza_falsa") if gente else None

    def _revisar_evento_raro(self, fase, dt, t):
        if (self.sin_pasajeros or self.evento_raro_usado or not self.asientos
                or dt <= 0 or EVENTO_RARO_ESCALA <= 0):
            return None
        for clave, cfg in EVENTOS_RAROS.items():
            if fase not in cfg["fases"]:
                continue
            p_tick = cfg["prob"] * EVENTO_RARO_ESCALA * (dt / EVENTO_RARO_VENTANA_S)
            if self._rng.random() < p_tick:
                return self._activar_evento_raro(clave, t)
        return None

    def snapshot_situacional(self, evento, muestra, fase, ctx=None, asientos_sel=()):
        """Snapshot compacto en JSON para el LLM (o respaldo local) de comentarios espontáneos."""
        ctx = ctx or {}
        ult_an = self.memoria_anuncios[-1] if self.memoria_anuncios else None
        hace_min = round(max(0.0, (self.t_sim - ult_an["t"]) / 60.0), 1) if ult_an else round(self.t_sim / 60.0, 1)
        ctx_ancla = dict(ctx, fase=fase, aeronave=ctx.get("aeronave") or ctx.get("tipo") or self.tipo_avion)
        if not ctx_ancla.get("hora_local"):
            loc = _num(muestra.get("local_time"))
            if loc is not None:
                tot = int(loc) % 86400
                ctx_ancla["hora_local"] = f"{tot // 3600:02d}:{(tot % 3600) // 60:02d}"
        return {
            "evento_disparador": evento,
            "ancla_vuelo": _ancla_vuelo(ctx_ancla),
            "telemetria": {
                "altitud_ft": round(_num(muestra.get("alt"), 0.0)),
                "gs_kt": round(_num(muestra.get("gs"), 0.0)),
                "vs_fpm": round(_num(muestra.get("vs"), 0.0)),
                "fase_vuelo": fase,
                "origen": ctx.get("origen"),
                "destino": ctx.get("destino"),
                "progreso_pct": ctx.get("progreso_pct"),
                "minutos_restantes": ctx.get("minutos_restantes"),
                "hora_local_sim": _num(muestra.get("local_time")),
                "fpm_aterrizaje": _num((muestra.get("aterrizaje") or {}).get("fpm")),
                "clima": self.clima_actual,
                "motivo_asignacion": ctx.get("motivo_asignacion"),
                "equipo_tipico": ctx.get("equipo_tipico"),
                "tipo_ruta_catalogo": ctx.get("tipo_ruta_catalogo"),
                "pack_audio_aerolinea": ctx.get("pack_audio_aerolinea"),
            },
            "cabina": {
                "satisfaccion_actual": round(self.humor),
                "tono_humor": self.tono_humor,
                "region_modismo": (resolver_region_modismo(ctx) or {}).get("clave"),
                "modo_nocturno_silencio": self.modo_nocturno_silencio,
                "modo_relax_crucero": self.modo_relax_crucero,
                "hitos_ruta": sorted(self._hitos_ruta_emitidos),
                "numero_tramo": self.numero_tramo,
                "nivel_fatiga": round(
                    max(
                        self.nivel_fatiga,
                        0.35 if (
                            ctx.get("modo_jornada") == "dia_normal"
                            and self.perfil_vuelo != "casual_hermano"
                            and (
                                (ctx.get("total_tramos_jornada") or 0) >= 2
                                and ctx.get("indice_tramo_jornada") == ctx.get("total_tramos_jornada")
                                or (ctx.get("horas_servicio_estimadas") or 0) >= 7.5
                            )
                        ) else 0.0,
                    ),
                    2,
                ),
                "modo_jornada": ctx.get("modo_jornada"),
                "origen_plan": ctx.get("origen_plan"),
                "indice_tramo_jornada": ctx.get("indice_tramo_jornada"),
                "total_tramos_jornada": ctx.get("total_tramos_jornada"),
                "horas_servicio_estimadas": ctx.get("horas_servicio_estimadas"),
                "fin_jornada": bool(ctx.get("fin_jornada")) if ctx.get("modo_jornada") else False,
                "aviso_compatibilidad": ctx.get("aviso_compatibilidad"),
                "motivo_desembarque": self.motivo_desembarque,
                "ultimo_comando_voz": ctx.get("ultimo_comando_voz") or self.ultimo_comando_voz,
                "cansancio_jornada": bool(
                    ctx.get("modo_jornada") == "dia_normal"
                    and self.perfil_vuelo != "casual_hermano"
                    and (
                        (
                            (ctx.get("total_tramos_jornada") or 0) >= 2
                            and ctx.get("indice_tramo_jornada") == ctx.get("total_tramos_jornada")
                        )
                        or (ctx.get("horas_servicio_estimadas") or 0) >= 7.5
                    )
                ),
                "categoria_ruta_previa": self.categoria_ruta_previa,
                "proporcion_conexion": self.proporcion_conexion,
                "asientos_conexion": list(self.asientos_conexion),
                "escala_min_s": ESCALA_MIN_SIM_S,
                "escala_cumplida": self.escala_cumplida,
                "ultima_escala_min": self.ultima_escala_min,
                "alerta_reloj_sim": self.alerta_reloj_sim,
                "resumen_tramo_anterior": self.resumen_tramo_anterior(),
                "ultimo_anuncio_piloto": ult_an["texto"] if ult_an else None,
                "hace_cuanto_hablo_piloto_min": hace_min,
                "ultimos_eventos": list(self._esp_eventos_recientes[-ESPONTANEO_MEMORIA_MAX:]),
                "hechos_confirmados": list(self.hechos_confirmados[-6:]),
                "ultimo_emisor": self._ultimo_emisor,
            },
            "pasajeros": [
                {"asiento": a, "arquetipo": self.perfiles.get(a), "nombre": self.nombres.get(a),
                 "recurrente": self.recurrentes.get(a)}
                for a in asientos_sel
            ],
        }

    def _detectar_evento_espontaneo(self, muestra, fase, ctx, dt):
        """Evalúa telemetría/entorno y devuelve la clave de un evento espontáneo elegible o None."""
        en_tierra = bool(muestra.get("on_ground"))
        bank = abs(_num(muestra.get("bank"), 0.0))
        agl = _num(muestra.get("agl"), _num(muestra.get("alt"), 0.0))
        loc = _num(husos.reloj_de_salida(muestra))
        sta = _num((ctx or {}).get("sta"))
        ya = set(self._esp_eventos_recientes)

        # Acumulador de virajes sostenidos (holding / vectorización sin ser banco > 30°)
        if not en_tierra and 14.0 <= bank <= 30.0 and fase in ("crucero", "descenso", "aproximacion"):
            self._esp_viraje_s += dt
        else:
            self._esp_viraje_s = max(0.0, self._esp_viraje_s - dt * 0.5)

        if self._esp_viraje_s >= 35.0 and "holding_virajes" not in ya:
            self._esp_viraje_s = 0.0
            return "holding_virajes"
        if not en_tierra and sta is not None and loc is not None and "retraso_en_ruta" not in ya:
            d = (loc - sta) % 86400
            if 600 <= d <= 21600:      # más de 10 min pasado el STA aún en el aire
                return "retraso_en_ruta"
        clima_malo = bool(self.clima_actual and self.clima_actual["etiqueta"] in ("tormenta", "neblina_baja_visibilidad"))
        if fase == "aproximacion" and not en_tierra and agl < 4500 and not clima_malo and "aproximacion_ciudad" not in ya:
            return "aproximacion_ciudad"
        if fase == "descenso" and not en_tierra and "inicio_descenso" not in ya:
            return "inicio_descenso"
        if fase == "crucero" and not en_tierra and bank < 8.0 and self.t_sim - self.fase_desde >= 30 and "nivelacion_crucero" not in ya:
            return "nivelacion_crucero"
        if fase in ("crucero", "descenso") and not en_tierra and self.t_sim >= 600 and "silencio_piloto" not in ya:
            ult_t = self.memoria_anuncios[-1]["t"] if self.memoria_anuncios else 0.0
            if self.t_sim - ult_t >= 720:   # >= 12 min de sim sin hablar el piloto
                return "silencio_piloto"
        if fase in ("ascenso", "crucero", "descenso") and not en_tierra and loc is not None and not clima_malo:
            h = (loc % 86400) / 3600.0
            if 5.25 <= h <= 6.75 and "hora_amanecer" not in ya:
                return "hora_amanecer"
            if 17.25 <= h <= 18.75 and "hora_atardecer" not in ya:
                return "hora_atardecer"
            if (h >= 20.0 or h <= 4.75) and "vuelo_nocturno" not in ya:
                return "vuelo_nocturno"
        if fase == "crucero" and not en_tierra and self.t_sim >= 1500 and "crucero_largo" not in ya:
            return "crucero_largo"
        return None

    def _emitir_espontaneo(self, evento, t):
        """Emite 1 comentario o 1 micro-charla (2 turnos) espontánea respetando anti-repetición."""
        banco = CABINA_VIVA.get("espontaneos", {}).get(evento)
        if not banco or not self.asientos or self.sin_pasajeros:
            return []
        todos = sorted(self._adultos())
        usados = set()
        nuevos = []
        suya = None if self.modo_nocturno_silencio else charla.frase_propia(self, evento)
        if suya:                 # escrita por la IA para este vuelo
            txt_esp, _ = validar_coherencia_climatica(suya["texto"], self.clima_actual)
            c = self.decir(_formatear_ritmo_tts(txt_esp), "bien", suya["asiento"], clave="esp_" + evento)
            c["responde_a"] = None
            self._esp_ult_t = t
            self._esp_eventos_recientes.append(evento)
            del self._esp_eventos_recientes[:-ESPONTANEO_MEMORIA_MAX]
            return [c]
        pares = CABINA_VIVA.get("espontaneos_micro_charlas", {}).get(evento, ())
        pares_frescos = [p for p in pares if p[0]["texto"] not in self._frases_usadas]
        if len(todos) >= 2 and pares_frescos and self._rng.random() < PROB_MICRO_CHARLA:
            par = self._rng.choice(pares_frescos)
            for idx, turno in enumerate(par):
                pers = turno.get("personalidad")
                compat = [a for a in todos if a not in usados and self.perfiles.get(a) == pers]
                pool = compat or [a for a in todos if a not in usados]
                if not pool:
                    break
                asiento = self._rng.choice(pool)
                usados.add(asiento)
                txt_esp, _ = validar_coherencia_climatica(turno["texto"], self.clima_actual)
                txt_esp = _formatear_ritmo_tts(txt_esp)
                c = self.decir(txt_esp, turno["tono"], asiento, clave="esp_" + evento)
                c["responde_a"] = nuevos[0]["asiento"] if idx > 0 and nuevos else None
                self._frases_usadas.add(turno["texto"])
                nuevos.append(c)
        else:
            if self.modo_nocturno_silencio:
                compat = [a for a in todos if self.perfiles.get(a) == "durmiente"] or [a for a in todos if self.perfiles.get(a) in banco["perfiles"]]
            else:
                compat = [a for a in todos if self.perfiles.get(a) in banco["perfiles"]]
            asiento = self._rng.choice(compat or todos)
            txt = self._elegir_frase_unica(banco["frases"])
            if txt:
                txt_esp, _ = validar_coherencia_climatica(txt, self.clima_actual)
                txt_esp = _formatear_ritmo_tts(txt_esp)
                c = self.decir(txt_esp, banco["tono"], asiento, clave="esp_" + evento)
                c["responde_a"] = None
                nuevos.append(c)
        if nuevos:
            self._esp_ult_t = t
            self._esp_eventos_recientes.append(evento)
            del self._esp_eventos_recientes[:-ESPONTANEO_MEMORIA_MAX]
        return nuevos

    def _evaluar_hito_crucero(self, muestra, t, fase, ctx):
        """Emite hitos de progreso (25%/50%/75%) en crucero, dichos como los diría la gente (nadie
        cuenta millas en voz alta), con dedupe y cooldown real (evita spam en vuelos de 4 h / 8 h o a 4x y respeta silencio nocturno)."""
        if (self.sin_pasajeros or not self.asientos or fase != "crucero"
                or bool((muestra or {}).get("on_ground")) or self.estado_emergencia != "NORMAL"
                or ESPONTANEO_ESCALA <= 0):
            return None
        cd = COOLDOWN_HITO_RUTA_S * (2.0 if self.modo_nocturno_silencio else 1.0)
        if self._hito_ult_t is not None and (t - self._hito_ult_t) < cd:
            return None
        c = ctx or {}
        prog = _num(c.get("progreso_pct"))
        nm_rec = _num(c.get("nm_recorridas"))
        if nm_rec is None:
            nm_rec = _num((muestra or {}).get("nm_recorridas"))
        nm_tot = _num(c.get("nm"))
        if prog is None and nm_rec is not None and nm_tot and nm_tot > 0:
            prog = max(0.0, min(100.0, 100.0 * nm_rec / nm_tot))

        clave_hito = None
        etiqueta = None
        if prog is not None:
            for hito_pct in (25, 50, 75):
                k = f"pct_{hito_pct}"
                if prog >= hito_pct and k not in self._hitos_ruta_emitidos:
                    clave_hito = k
                    etiqueta = {25: "Ya va un cuarto del camino", 50: "Vamos por la mitad del camino",
                                75: "Ya falta poquito"}[hito_pct]
                    break
        if not clave_hito:
            return None

        dest = str(c.get("destino") or "").strip()
        eta = str(c.get("eta") or c.get("llegada") or "").strip()
        dest_txt = f" hacia {dest}" if dest else ""
        eta_txt = f" Llegamos cerca de las {eta}." if eta else ""
        if self.modo_nocturno_silencio:
            frases = (
                f"{etiqueta}{dest_txt}, y todos dormidos. Yo también debería.",
                f"{etiqueta}{dest_txt}. Qué calma tan rica, me voy a tapar otro ratico.",
            )
        else:
            frases = (
                f"¿Viste el mapita? {etiqueta}{dest_txt}.{eta_txt} Se me está yendo volando, y nunca mejor dicho.",
                f"{etiqueta}{dest_txt}.{eta_txt} Me da tiempo de otra película.",
                f"{etiqueta}{dest_txt}, y todavía no he abierto el libro que traje.",
            )
        todos = sorted(self._adultos())
        if self.modo_nocturno_silencio:
            compat = [a for a in todos if self.perfiles.get(a) == "durmiente"] or todos
        else:
            compat = [a for a in todos if self.perfiles.get(a) in ("frecuente", "turista", "fanatico", "ejecutivo")] or todos
        asiento = self._rng.choice(compat)
        txt = self._elegir_frase_unica(frases) or frases[0]
        txt, _ = validar_coherencia_climatica(txt, self.clima_actual)
        txt = _formatear_ritmo_tts(txt)
        self._hitos_ruta_emitidos.add(clave_hito)
        self._hito_ult_t = t
        return self.decir(txt, "bien", asiento, clave="hito_" + clave_hito)

    def _evaluar_espontaneo(self, muestra, t, fase, ctx, dt):
        if self.sin_pasajeros or not self.asientos or dt <= 0 or ESPONTANEO_ESCALA <= 0:
            return []
        cooldown = COOLDOWN_ESPONTANEO_CRUCERO if fase == "crucero" else COOLDOWN_ESPONTANEO_ACTIVO
        if self.modo_relax_crucero and fase == "crucero":
            cooldown *= 1.65
        if self.modo_nocturno_silencio:
            cooldown *= 2.0
        if self._esp_ult_t is not None and (t - self._esp_ult_t) < cooldown:
            return []
        evento = self._detectar_evento_espontaneo(muestra, fase, ctx, dt)
        if not evento:
            return []
        return self._emitir_espontaneo(evento, t)

    # -- entrada principal --
    def paso(self, muestra, t, fase, eventos=(), vivos=(), ctx=None):
        """Una vuelta (1 por segundo). `eventos`: los del detector de fases; `vivos`:
        claves del crucero vivo y de los anuncios ("turbulencia", "servicio"...).
        Devuelve los comentarios nuevos."""
        ctx = ctx or {}
        self.categoria = ctx.get("categoria") or self.categoria
        self.sin_pasajeros = (ctx.get("estilo") == "carga"
                              or PLANOS.get(ctx.get("tipo") or "", {}).get("pasajeros") is False)
        self.carga = ctx.get("carga") if self.sin_pasajeros else None   # manifiesto del despacho
        self.idioma = ctx.get("idioma") or "es"
        # La cabina se arma con el tipo del avión y la hora de salida, mientras no haya
        # despegado (después ya no se cambia a nadie de asiento)
        tipo = cabina_para(ctx.get("tipo"), ctx.get("categoria"), ctx.get("mtow_lb"), ctx.get("slug"))
        hora = _num(ctx.get("hora_seg"))
        # En un evento van los que pidió el piloto, pese lo que pese el avión
        por_peso = ctx.get("pax_evento") or int(_num(ctx.get("carga_util_lb"), 0) // LB_POR_PAX) or None
        esp = None if self.sin_pasajeros or self.perfil_vuelo == "casual_hermano" else ctx.get("especial")
        otro_especial = (esp or {}).get("clave") != (self.especial or {}).get("clave")
        if not self.en_el_aire and not self.toco and (
                tipo != self.tipo or por_peso != self.por_peso
                or (self.hora_salida is None and hora is not None)
                # En la escala ya embarcaron los que dijo el manifiesto: a esos no se los cambia
                or (otro_especial and fase == "puerta" and self.numero_tramo == 1)):
            self.tipo, self.hora_salida, self.por_peso = tipo, hora, por_peso
            if otro_especial:
                self.poner_especial(esp)
                otro_especial = False
            self.asientos = self._llenar(por_peso)
            self.nombres = {}
            self.paises = {}
            self.memoria_asientos = {}
            self.memoria_anuncios = []
            self._frases_usadas = set()
            self._esp_eventos_recientes = []
            self._esp_ult_t = None
            self._esp_viraje_s = 0.0
            self._ultimo_asiento_hablo = None
            self.estado_emergencia = "NORMAL"
            self.incidentes = []
            self.consecuencias = None
            self.servicio = {
                "estado": "NO_INICIADO", "disponible": False, "motivo": "No disponible en esta fase",
                "progreso": 0, "duracion_vuelo_min": None, "suspensiones": 0, "completado": False,
            }
            self._servicio_s = 0.0
            self.comida_t = self._comio_t = None
            self.clima_actual = None
            self._clima_fases_comentadas = set()
            self.recurrentes = {}
            self.charla = charla.nueva()
            self.desembarque = None
            self._cola_desembarque = []
            self._desembarque_acum = 0.0
            self.vuelo_n += 1
        if otro_especial and not self.en_el_aire and not self.toco:
            self.poner_especial(esp)
        if not self.nombres and not self.sin_pasajeros:
            self._bautizar(region_de(ctx.get("slug"), ctx.get("aerolinea"),
                                     origen_icao=ctx.get("origen_icao"), destino_icao=ctx.get("destino_icao")),
                           ctx.get("origen_icao"), ctx.get("destino_icao"))
        nuevos = []
        if _num(muestra.get("lat")) is None or muestra.get("pausado"):
            return nuevos
        rate = max(1.0, _num(muestra.get("sim_rate"), 1.0))
        if rate != getattr(self, "ritmo", rate):
            # Lo que se venía contando era a otra velocidad: un instante de antes de acelerar y otro
            # de después sumaban como si hubiera durado todo ese rato
            self.sostener.clear()
            self.ritmo_t = t
        self.ritmo = rate
        dt = 0.0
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
        self.clima_actual = clasificar_clima(muestra, (ctx or {}).get("metar"))
        if "local_time" in muestra:
            _, c_esc = self.procesar_reloj_sim(
                muestra.get("local_time"), en_tierra=en_tierra,
                parking_confirmado=self.parking_confirmado, t_mono=t,
            )
            if c_esc:
                nuevos.append(c_esc)

        # Eventos del detector
        for e in eventos:
            if e["evento"] == "fase" and e.get("en_pista"):
                self.desde_pista = True          # empezó en la pista: nadie esperó nada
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
            elif e["evento"] == "fase" and e.get("tramo_encadenado"):
                ct = self.iniciar_tramo_encadenado(t=t, ctx=ctx)
                if ct:
                    nuevos.append(ct)
            elif e["evento"] == "fase" and e["fase"] == "despegue" and not e.get("silencioso"):
                com("despegue_pista" if self.desde_pista else "despegue")
            elif e["evento"] == "fase" and e["fase"] == "llegada" and not (e.get("silencioso") and self.resena):
                r = self._llegada(muestra, ctx, parking_confirmado=e.get("parking_confirmado", True))
                com("llegada_" + ("bien" if r["estrellas"] >= 4 else
                                  "mal" if r["estrellas"] <= 2 else "normal"), grande=True)
            elif e["evento"] == "fase" and e.get("llegada_falsa"):
                self._deshacer_llegada()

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
                afpm = abs(fpm)
                if afpm >= IMPACTO_FPM or (afpm >= 900 and (ias > 170 or bank > 25)) or muestra.get("impacto"):
                    sev = min(1.0, max(0.55, (afpm - 700.0) / 1400.0))
                    self._puntos("aterrizaje", "Impacto severo en aterrizaje (%d ft/min)" % round(fpm), -60)
                    self._impulso(-45)
                    c = self._escalar_emergencia("EVACUACION_IMPACTO", "accidente_impacto", t,
                                                 severidad=sev, detalle=f"{round(fpm)} fpm")
                    if c:
                        nuevos.append(c)
                else:
                    clase, p = clase_aterrizaje(fpm, self.categoria)
                    self._puntos("aterrizaje", "Aterrizaje " + clase.replace("_", " ") + " (%d ft/min)" % round(fpm), p)
                    cfg_pv = PERFIL_VUELO_CFG[normalizar_perfil_vuelo(self.perfil_vuelo)]
                    self._ultimo_fpm_tramo = round(fpm, 1)
                    self._impulso({"muy_suave": 12, "suave": 6, "firme": -8, "duro": -20, "muy_duro": -35}[clase])
                    if afpm >= cfg_pv["fpm_duro"]:
                        sev = 0.22 if afpm >= 750 else 0.0
                        ce = self._escalar_emergencia("PRECAUCION", "toque_duro", t,
                                                      severidad=sev, detalle=f"{round(fpm)} fpm")
                        if ce:
                            nuevos.append(ce)
                    c = self._comentar("aterrizaje_" + clase, t, grande=True)
                    if c:
                        nuevos.append(c)
                    if self.clima_actual and "viento_cruzado_fuerte" in self.clima_actual.get("etiquetas", ()):
                        cx = self._emitir_comentario_clima("viento_cruzado_fuerte", "aterrizaje")
                        if cx:
                            nuevos.append(cx)

        for clave in vivos:
            if clave == "turbulencia":
                self._turbulencia_max_tramo = max(self._turbulencia_max_tramo, _num(muestra.get("turbulencia"), 1.0) or 1.0)
                self._impulso(-8)
                com("turbulencia")
            elif clave.startswith("servicio"):
                self._impulso(+5)
                # El carrito apenas sale: opinan de la comida cuando ya les llegó (el usuario oía
                # "qué rico" a la vez que el anuncio)
                self.comida_t = self.t_sim + T_COMIDA
            elif clave == "capitan_vuelo":
                self._impulso(+2)

        if self.comida_t is not None:
            if fase != "crucero":
                self.comida_t = None
            elif self.t_sim >= self.comida_t:
                self.comida_t, self._comio_t = None, self.t_sim
                com("servicio")
        if not en_tierra:
            self.vs_aire = vs
        # Lo que se castiga por durar se mira en cada vuelta, con todas sus condiciones adentro: si alguna
        # quedaba afuera, la cuenta se congelaba y un segundo de más tarde alcanzaba (2026-12-24)
        cfg_pv = PERFIL_VUELO_CFG[normalizar_perfil_vuelo(self.perfil_vuelo)]
        volando = not en_tierra and fase not in (None, "puerta")
        rodando = (en_tierra and fase in ("rodaje_salida", "rodaje_llegada")
                   and self.t_sim - self.fase_desde >= T_RODAJE_GRACIA)
        gf = _num(muestra.get("g_force")) if volando else None
        golpe = self._golpe_de_g(gf, t)
        dura = {
            "descenso_critico": self._sostenido("descenso_critico", volando and agl < 8000 and vs < DESCENSO_CRITICO_VS, 3),
            "g_critica": self._sostenido("g_critica", gf is not None and (gf >= G_FORCE_CRITICA or gf <= -0.5), 2),
            # Inclinación: tolerancias según perfil de vuelo (carrera vs. casual_hermano)
            "banco45": self._sostenido("banco45", volando and menores and bank > cfg_pv["banco_alerta"], 2),
            "banco30": self._sostenido("banco30", volando and menores and bank > cfg_pv["banco_aviso"], 3),
            # Bajar a más de 3000 ft/min cerca del suelo
            "caida": self._sostenido("caida", volando and menores and agl < 10000 and vs < -3000, 4),
            # 250 kt bajo 10.000 ft (MSL), fuera del despegue
            "v250": self._sostenido("v250", volando and menores and alt < 10000 and fase != "despegue" and ias > 260, 10),
            "rodaje": self._sostenido("rodaje", rodando and menores and gs > 30, 8),
        }
        if volando:
            self.en_el_aire = True
            if dura["descenso_critico"] or dura["g_critica"] or golpe is not None:
                gf = gf if golpe is None else golpe
                if self._puntos("suavidad", "Descenso o carga G crítica", -18, enfriar_s=90):
                    self._impulso(-22)
                    ce = self._escalar_emergencia("EMERGENCIA_ACTIVA", "descenso_critico", t,
                                                  severidad=0.0, detalle=f"vs={round(vs)} g={gf}")
                    if ce:
                        nuevos.append(ce)
            if dura["banco45"]:
                if self._puntos("suavidad", "Inclinación de más de 45°", -8, enfriar_s=120):
                    self._impulso(-15)
                    self._escalar_emergencia("PRECAUCION", "banco_fuerte", t, severidad=0.0, emitir=False)
                    com("banco_fuerte", grande=True)
            elif dura["banco30"]:
                if self._puntos("suavidad", "Inclinación de más de 30°", -3, enfriar_s=90):
                    self._impulso(-6)
                    com("banco")
            if dura["caida"]:
                if self._puntos("suavidad", "Descenso de más de 3000 ft/min bajo 10.000 ft", -3, enfriar_s=120):
                    self._impulso(-6)
                    com("caida")
            if dura["v250"]:
                self._puntos("procedimientos", "Más de 250 kt bajo 10.000 ft", -5, enfriar_s=300)
        elif en_tierra and self.toco and gs > 35 and (muestra.get("fuera_pista") or bank > 15):
            if self._puntos("aterrizaje", "Salida de pista tras toque", -30, enfriar_s=120):
                self._impulso(-28)
                ce = self._escalar_emergencia("EMERGENCIA_ACTIVA", "salida_pista", t,
                                              severidad=0.25, detalle=f"gs={round(gs)} kt")
                if ce:
                    nuevos.append(ce)
        elif dura["rodaje"]:
            if self._puntos("procedimientos", "Rodaje a más de 30 kt", -3, enfriar_s=60):
                self._impulso(-4)
                com("rodaje_rapido")
        ev = self._revisar_evento_raro(fase, dt, t) or self._cerrar_amenaza(bool(en_tierra) and gs < 1 and self.toco, dt)
        if ev:
            nuevos.append(ev)
        # Modo nocturno y silencio automático: activo solo en crucero estable NORMAL de 21:30 a 05:30;
        # se levanta de inmediato ante turbulencia, emergencia o inicio de descenso.
        self.modo_nocturno_silencio = bool(
            fase == "crucero"
            and not en_tierra
            and self.estado_emergencia == "NORMAL"
            and ("turbulencia" not in (vivos or ()))
            and es_horario_nocturno(_num(muestra.get("local_time")))
        )
        nm_tot = _num((ctx or {}).get("nm")) or 0.0
        dur_est = self._estimar_duracion_vuelo_min(muestra, ctx) or 0.0
        self.modo_relax_crucero = bool(
            fase == "crucero"
            and not en_tierra
            and self.estado_emergencia == "NORMAL"
            and ("turbulencia" not in (vivos or ()))
            and (rate >= 2.0 or dur_est >= 120.0 or nm_tot >= 500.0 or self.t_sim >= 1800.0)
        )
        serv = self._paso_servicio(fase, dt, t, muestra, ctx, vivos)
        if serv:
            nuevos.extend(serv)
        if (self.clima_actual and not en_tierra and fase in ("descenso", "aproximacion")
                and agl < 10000 and self.clima_actual["etiqueta"] in ("neblina_baja_visibilidad", "lluvia_ligera", "tormenta")):
            cc = self._emitir_comentario_clima(self.clima_actual["etiqueta"], fase)
            if cc:
                nuevos.append(cc)
        hito = self._evaluar_hito_crucero(muestra, t, fase, ctx)
        if hito:
            nuevos.append(hito)
        # Una sola cosa por vuelta: la pregunta al capitán no debe perderse entre otros comentarios
        pide = None if nuevos else charla.paso(self, fase, dt, t, ctx, ESPONTANEO_ESCALA)
        if pide:
            nuevos.append(pide)
            self._esp_ult_t = t
        esp = [] if pide or charla.vigente(self) else self._evaluar_espontaneo(muestra, t, fase, ctx, dt)
        if esp:
            nuevos.extend(esp)
        if isinstance(ctx, dict):
            for _k in ("origen", "destino", "destino_original", "origen_icao", "destino_icao", "nm", "duracion_min"):
                if ctx.get(_k) is not None:
                    self._ultimo_ctx_tramo[_k] = ctx[_k]
        pb = muestra.get("parking_brake") if "parking_brake" in muestra else muestra.get("freno_parqueo")
        self._avanzar_desembarque(en_tierra, gs, dt, parking_brake=pb)
        return nuevos

    def procesar_reloj_sim(self, sim_nuevo, en_tierra=False, parking_confirmado=False, t_mono=None):
        """Aplica el clasificador seguro de reloj del simulador sin mezclar con el reloj monotónico.
        En `escala_completada` reduce fatiga, reinicia cooldowns sin avalancha y emite aviso corto."""
        t_m = time.monotonic() if t_mono is None else t_mono
        ev = evaluar_salto_hora_sim(
            self.sim_time_s, sim_nuevo, en_tierra=en_tierra, parking_confirmado=parking_confirmado,
        )
        aviso_com = None
        if ev["tipo"] in ("salto_atras", "salto_extremo") and _num(sim_nuevo) < 86400.0:
            # Un salto suelto es un dato malo; si la hora nueva sigue ahí es que el piloto cambió el
            # reloj del juego. Antes se ignoraba para siempre y el reloj quedaba clavado.
            desde = getattr(self, "_reloj_salto_t", None)
            if desde is None:
                self._reloj_salto_t = desde = t_m
            if 5.0 <= t_m - desde:
                ev = dict(ev, tipo="hora_cambiada", aceptar=True, sim_time_s=float(sim_nuevo), alerta=None)
                self.alerta_reloj_sim = self._reloj_salto_t = None
        else:
            self._reloj_salto_t = None
        if ev["aceptar"]:
            self.sim_time_s = ev["sim_time_s"]
            if ev["tipo"] == "escala_completada":
                self.escala_cumplida = True
                self.ultima_escala_min = ev["escala_min"]
                self.alerta_reloj_sim = None
                alivio = min(0.22, 0.08 + (ev["escala_min"] or 30.0) / 400.0)
                self.nivel_fatiga = max(0.0, round(self.nivel_fatiga - alivio, 3))
                self._esp_ult_t = t_m
                self._hito_ult_t = t_m
                self.ult_comentario_t = t_m
                if not self.sin_pasajeros and self.asientos:
                    asiento = self._rng.choice(sorted(self._adultos()))
                    txt = _formatear_ritmo_tts("Escala cumplida. Listos para el siguiente tramo.")
                    aviso_com = self.decir(txt, "bien", asiento, clave="escala_completada")
            elif ev["tipo"] in ("adelanto_en_vuelo", "normal"):
                self.alerta_reloj_sim = None
        else:
            if sim_nuevo is not None:
                if self.alerta_reloj_sim != ev["alerta"]:      # una vez, no en cada vuelta
                    print(f"[Reloj Sim] {_sanitizar_log(ev['alerta'])} (tipo={ev['tipo']})", flush=True)
                self.alerta_reloj_sim = ev["alerta"]
        return ev, aviso_com

    def resumen_tramo_anterior(self):
        """Devuelve el registro compacto del último tramo encadenado o None en el primer tramo."""
        return dict(self.tramos_historial[-1]) if self.tramos_historial else None

    def iniciar_tramo_encadenado(self, t=None, ctx=None, escala_min=0.0, fpm_aterrizaje=None,
                                 turbulencia_max=None, demora_min=None, distancia_nm=None, duracion_min=None):
        """Re-despegue tras tocar y frenar sin cerrar sesión en puerta: clasifica la ruta previa
        (`hub_conexion` vs `regional_terminal`), calcula conexiones parciales realistas, escala la
        fatiga según duración/distancia, archiva en `tramos_historial` (tope 5) y conserva hechos."""
        c_prev = dict(self._ultimo_ctx_tramo)
        if isinstance(ctx, dict):
            for k in ("origen", "destino", "destino_original", "origen_icao", "destino_icao", "nm", "duracion_min"):
                if ctx.get(k) is not None:
                    c_prev.setdefault(k, ctx.get(k))
        fpm_val = _num(fpm_aterrizaje, self._ultimo_fpm_tramo)
        cfg_pv = PERFIL_VUELO_CFG[normalizar_perfil_vuelo(self.perfil_vuelo)]
        toque_duro = bool(fpm_val is not None and abs(fpm_val) >= cfg_pv["fpm_duro"])
        turb_val = max(0.0, _num(turbulencia_max, self._turbulencia_max_tramo) or 0.0)
        dem_val = max(0, int(round(_num(demora_min, self._demora_tramo_min) or 0)))
        nm_val = _num(distancia_nm, c_prev.get("nm"))
        dur_val = _num(duracion_min, c_prev.get("duracion_min"))

        orig_ref = c_prev.get("origen_icao") or c_prev.get("origen")
        dest_ref = (self.desvio or {}).get("destino_alterno") or c_prev.get("destino_icao") or c_prev.get("destino")
        clasif = clasificar_ruta_escala(orig_ref, dest_ref, distancia_nm=nm_val, duracion_min=dur_val)
        cat_ruta = clasif["categoria"]

        hechos_clave = []
        vistos_h = set()
        asientos_hecho = []
        for h in self.hechos_confirmados:
            clave_h = (h.get("tipo"), flota.normalizar(str(h.get("valor") or "")))
            if clave_h not in vistos_h:
                vistos_h.add(clave_h)
                hechos_clave.append({"tipo": h.get("tipo"), "valor": h.get("valor"), "asiento": h.get("asiento")})
            if h.get("tipo") in ("estatus", "conexion") and h.get("asiento") in self.asientos:
                if h["asiento"] not in asientos_hecho:
                    asientos_hecho.append(h["asiento"])

        # Subgrupo realista de pasajeros en conexión (nunca 100% por defecto si hay >= 2 pasajeros)
        todos = sorted(self.asientos)
        n_pax = len(todos)
        elegidos_con = list(asientos_hecho)
        if n_pax > 0:
            if cat_ruta == "hub_conexion":
                ratio_obj = self._rng.uniform(0.28, 0.48)
                n_obj = max(len(elegidos_con), int(round(n_pax * ratio_obj)))
                if n_pax >= 2:
                    n_obj = min(n_obj, n_pax - 1)
            elif cat_ruta == "regional_terminal":
                # En terminal regional (ej. SKRH, SKNQ, SKUI), 0 conexiones salvo excepción explícita (ej. Diamond)
                n_obj = min(len(elegidos_con), max(1, int(n_pax * 0.25))) if elegidos_con else 0
            else:
                ratio_obj = self._rng.uniform(0.15, 0.30)
                n_obj = max(len(elegidos_con), int(round(n_pax * ratio_obj)))
                if n_pax >= 2:
                    n_obj = min(n_obj, n_pax - 1)
            if len(elegidos_con) < n_obj:
                faltan = n_obj - len(elegidos_con)
                resto = [a for a in todos if a not in elegidos_con]
                elegidos_con.extend(self._rng.sample(resto, min(faltan, len(resto))))
            elif len(elegidos_con) > n_obj:
                elegidos_con = elegidos_con[:n_obj]
        self.asientos_conexion = sorted(elegidos_con)
        self.proporcion_conexion = max(0.0, min(1.0, round(len(self.asientos_conexion) / n_pax, 3))) if n_pax else 0.0
        self.categoria_ruta_previa = cat_ruta

        tramo_cerrado = {
            "numero_tramo": self.numero_tramo,
            "origen": c_prev.get("origen") or c_prev.get("origen_icao"),
            "destino": (self.desvio or {}).get("nombre_alterno") or c_prev.get("destino") or c_prev.get("destino_icao"),
            "destino_icao": (self.desvio or {}).get("destino_alterno") or c_prev.get("destino_icao"),
            "destino_original": (self.desvio or {}).get("destino_original") or c_prev.get("destino_original"),
            "categoria_ruta_previa": cat_ruta,
            "proporcion_conexion": self.proporcion_conexion,
            "asientos_conexion": list(self.asientos_conexion),
            "distancia_nm": round(nm_val, 1) if nm_val is not None else None,
            "duracion_min": round(dur_val, 1) if dur_val is not None else None,
            "hubo_desvio": bool(self.desvio and self.desvio.get("desvio")),
            "fpm_aterrizaje": round(fpm_val, 1) if fpm_val is not None else None,
            "toque_duro": toque_duro,
            "turbulencia_max": round(turb_val, 2),
            "demora_min": dem_val,
            "hechos_clave": hechos_clave[:8],
            "emisor_memorable": dict(self._ultimo_emisor) if isinstance(self._ultimo_emisor, dict) else None,
        }
        self.tramos_historial.append(tramo_cerrado)
        del self.tramos_historial[:-TRAMOS_HISTORIAL_MAX]

        self.tramo_encadenado += 1
        self.numero_tramo += 1

        # Fatiga ajustada por duración/distancia del tramo previo (35 min << 4-8 h) y acotada a 0.0..1.0
        esc_m = max(0.0, _num(escala_min, 0.0) or 0.0)
        inc_base = 0.18 if self.numero_tramo == 2 else 0.22
        if (dur_val is not None and dur_val <= 45.0) or (dur_val is None and nm_val is not None and nm_val <= 150.0):
            factor_largo = 0.45
        elif (dur_val is not None and dur_val >= 240.0) or (dur_val is None and nm_val is not None and nm_val >= 1200.0):
            factor_largo = 1.45
        else:
            factor_largo = 1.0
        inc = inc_base * factor_largo
        if esc_m >= 30.0:
            inc = max(0.03, inc - 0.10)
        if cat_ruta == "regional_terminal" and not self.asientos_conexion:
            inc *= 0.45
        if self.perfil_vuelo == "casual_hermano":
            inc *= 0.65
        self.nivel_fatiga = max(0.0, min(1.0, round(self.nivel_fatiga + inc, 3)))

        # Herencia real de ánimo y hechos (sin borrar hechos_confirmados ni manifiesto)
        ajuste_fatiga = 0.0 if esc_m >= 30.0 else min(5.0, self.nivel_fatiga * (2.5 if self.perfil_vuelo == "casual_hermano" else 5.0))
        self.humor = max(0.0, min(100.0, round(self.humor * 0.65 + HUMOR_BASE * 0.35 - ajuste_fatiga, 1)))
        self.toco = False
        self.toque_t = None
        self.resena = None
        self.parking_confirmado = False
        self.escala_cumplida = False
        self.desembarque = None
        self._cola_desembarque = []
        self._desembarque_acum = 0.0
        self._ultimo_fpm_tramo = None
        self._turbulencia_max_tramo = 0.0
        self._demora_tramo_min = 0
        self.desvio = None
        if len(self.puntos) > 4:
            self.puntos = self.puntos[-4:]
        if self.sin_pasajeros or not self.asientos:
            return None

        dest_lbl = tramo_cerrado.get("destino") or tramo_cerrado.get("destino_icao")
        if cat_ruta == "regional_terminal" and not self.asientos_conexion:
            asiento = self._rng.choice(todos)
            frases = (
                f"Nuevo embarque listo tras el salto corto a {dest_lbl}. Vamos acomodándonos para salir." if dest_lbl
                else "Nuevo embarque listo tras la escala corta. Vamos acomodándonos para salir.",
                f"Manifiesto renovado en {dest_lbl}, capitán. Listos para el siguiente tramo." if dest_lbl
                else "Manifiesto renovado para este tramo, capitán. Listos para salir.",
            )
        else:
            pool_resp = self.asientos_conexion or [a for a in todos if self.perfiles.get(a) in ("frecuente", "turista", "chistoso", "nervioso")] or todos
            asiento = self._rng.choice(pool_resp)
            if tramo_cerrado["toque_duro"]:
                frases = (
                    "Los que seguimos en conexión esperamos un aterrizaje más suave que el anterior, capitán.",
                    "Aquí seguimos varios en conexión. Ojalá este toque sea mucho más parejo.",
                )
            elif tramo_cerrado["hubo_desvio"]:
                frases = (
                    "Después de ese desvío, los de conexión agradecemos un tramo directo y tranquilo.",
                    "Seguimos varios en conexión tras el desvío anterior. Vamos por un vuelo sereno.",
                )
            elif self.numero_tramo >= 3:
                frases = (
                    f"Los de conexión seguimos firmes para el salto {self.numero_tramo}, capitán. Ya se nota el cansancio.",
                    f"Tramo {self.numero_tramo} para el grupo en conexión. Un cafecito caería muy bien.",
                )
            else:
                frases = (
                    "Aquí seguimos varios en conexión para el siguiente tramo, capitán. Todo listo por acá.",
                    "Los que continuamos en conexión ya tenemos el cinturón puesto. Buen vuelo.",
                )
        region_info = resolver_region_modismo(ctx or c_prev)
        txt = self._elegir_frase_unica(frases) or frases[0]
        txt = _aplicar_modismo_suave(txt, region_info, self.tono_humor, self._rng)
        txt = _formatear_ritmo_tts(txt)
        return self.decir(txt, "bien" if self.humor >= 50 else "mal", asiento, clave="tramo_encadenado")

    def _iniciar_desembarque(self, parking_confirmado=True, motivo="auto_puerta", ahora_mono=None):
        """Desembarque simple en puerta tras llegada normal con parking real confirmado."""
        if self.sin_pasajeros or not self.asientos:
            return
        if self.estado_emergencia == "EVACUACION_IMPACTO":
            self.evacuacion_activa = True
            return
        if not parking_confirmado:
            return
        if self.evento_raro and self.evento_raro.get("requiere_desvio"):
            return
        if self.estado_emergencia == "EMERGENCIA_ACTIVA":
            return
        self.parking_confirmado = True
        self.evacuacion_activa = False
        self.motivo_desembarque = motivo
        self._desembarque_iniciado_mono = time.monotonic() if ahora_mono is None else float(ahora_mono)
        conex = set(self.asientos_conexion or [])
        self._cola_desembarque = [a for a in self.asientos if a not in conex] or list(self.asientos)
        self._desembarque_acum = 0.0
        n = len(self._cola_desembarque)
        m0 = re.match(r"(\d+)", self._cola_desembarque[0]) if self._cola_desembarque else None
        self.desembarque = {"activo": True, "completado": False, "parking_confirmado": True,
                            "motivo": motivo, "en_conexion": len(conex),
                            "inicial": n, "restantes": n, "bajados": 0, "progreso": 0,
                            "fila_actual": int(m0.group(1)) if m0 else 1,
                            "asientos_fuera": []}

    def forzar_desembarque(self, motivo="manual_respaldo", ahora_mono=None):
        """Desembarque manual de respaldo o por voz confirmada cuando el detector automático
        de quietud/motores falla al apagar el avión. Respeta casual_hermano sin penalizaciones."""
        mot = motivo if motivo in ("manual_respaldo", "auto_puerta", "voz_confirmada") else "manual_respaldo"
        self.motivo_desembarque = mot
        self.parking_confirmado = True
        self.evacuacion_activa = False
        self._desembarque_iniciado_mono = time.monotonic() if ahora_mono is None else float(ahora_mono)
        conex = set(self.asientos_conexion or [])
        cola = [a for a in self.asientos if a not in conex] if self.asientos else []
        self._cola_desembarque = list(cola)
        self._desembarque_acum = 0.0
        n = len(cola)
        m0 = re.match(r"(\d+)", cola[0]) if cola else None
        self.desembarque = {
            "activo": n > 0,
            "completado": n == 0,
            "parking_confirmado": True,
            "motivo": mot,
            "en_conexion": len(conex),
            "inicial": n,
            "restantes": n,
            "bajados": 0,
            "progreso": 100 if n == 0 else 0,
            "fila_actual": int(m0.group(1)) if m0 else 1,
            "asientos_fuera": [],
        }
        return dict(self.desembarque)

    def finalizar_desembarque(self, motivo="voz_confirmada"):
        """Marca desembarque completado (0 a bordo excepto quienes queden en conexión)."""
        mot = motivo if motivo in ("manual_respaldo", "auto_puerta", "voz_confirmada") else "voz_confirmada"
        self.motivo_desembarque = mot
        conex = set(self.asientos_conexion or [])
        fuera = [a for a in self.asientos if a not in conex] if self.asientos else []
        self._cola_desembarque = []
        self._desembarque_acum = 0.0
        self.desembarque = {
            "activo": False,
            "completado": True,
            "parking_confirmado": True,
            "motivo": mot,
            "en_conexion": len(conex),
            "inicial": len(fuera),
            "restantes": 0,
            "bajados": len(fuera),
            "progreso": 100,
            "fila_actual": 1,
            "asientos_fuera": fuera,
        }
        return dict(self.desembarque)

    def cancelar_desembarque(self, ahora_mono=None, ventana_seg=15.0):
        """Revierte un desembarque recién iniciado si han pasado menos de `ventana_seg` segundos
        en reloj monotónico y aún no ha finalizado."""
        if not self.desembarque or not self.desembarque.get("activo") or self.desembarque.get("completado"):
            return False
        if self._desembarque_iniciado_mono is None:
            return False
        ahora = time.monotonic() if ahora_mono is None else float(ahora_mono)
        if (ahora - self._desembarque_iniciado_mono) >= float(ventana_seg):
            return False
        self.desembarque = None
        self._cola_desembarque = []
        self._desembarque_acum = 0.0
        self._desembarque_iniciado_mono = None
        self.motivo_desembarque = None
        return True

    def calcular_contabilidad_turnaround(self, modo_jornada="dia_normal", origen_icao=None,
                                         destino_siguiente=None, dist_nm_siguiente=None, misma_gente=False):
        """Separa quiénes bajan, quiénes siguen en conexión y quiénes suben para el siguiente tramo."""
        total_actual = len(self.asientos)
        if self.desembarque and self.desembarque.get("completado"):
            a_bordo = 0
        elif self.desembarque and self.desembarque.get("activo"):
            a_bordo = int(self.desembarque.get("restantes", total_actual))
        else:
            a_bordo = total_actual

        if modo_jornada == "vuelo_rapido" or not destino_siguiente:
            en_conex = 0
        elif self.asientos_conexion:
            en_conex = min(total_actual, len(self.asientos_conexion))
        else:
            cat_r = clasificar_ruta_escala(origen_icao, destino_siguiente,
                                           distancia_nm=dist_nm_siguiente)["categoria"]
            if cat_r == "regional_terminal":
                en_conex = 0
            else:
                prop = 0.25 if cat_r == "hub_conexion" else 0.12
                en_conex = min(total_actual, max(0, int(round(total_actual * prop))))

        bajan = max(0, total_actual - en_conex)
        cap = len(asientos_de(self.tipo))
        if misma_gente and destino_siguiente:      # escala técnica: se carga combustible y siguen los mismos
            en_conex = manifiesto = 0 if self.sin_pasajeros else total_actual
            bajan = suben = 0
        elif destino_siguiente:
            objetivo = min(cap, max(en_conex, int(round(cap * 0.78))))
            suben = max(0, objetivo - en_conex)
            manifiesto = en_conex + suben
        else:
            suben = 0
            manifiesto = 0
        return {
            "pasajeros_desembarcan": bajan,
            "pasajeros_conexion": en_conex,
            "pasajeros_embarcan_nuevos": suben,
            "total_manifiesto_siguiente": manifiesto,
            "pasajeros_a_bordo": a_bordo,
        }

    # Lo que un piloto arrastra de un tramo al siguiente, y lo que trae la gente ya embarcada
    _DE_LA_JORNADA = ("nivel_fatiga", "numero_tramo", "tramo_encadenado", "tramos_historial",
                      "categoria_ruta_previa")
    _DEL_EMBARQUE = ("tipo", "hora_salida", "por_peso", "perfiles", "edades", "generos", "asientos",
                     "nombres", "paises", "asientos_conexion", "proporcion_conexion", "sin_pasajeros", "carga",
                     "categoria", "idioma", "recurrentes", "recurrentes_buscados", "recurrentes_dichos")

    def nuevo_tramo(self, renovada=False, t=None):
        """Arranca otro tramo de la misma jornada: puntaje, reseña y memoria corta de cero, pero
        con la fatiga y el historial de la jornada. Con `renovada` (escala completa) también
        conserva a los pasajeros que ya embarcaron."""
        numero = self.numero_tramo
        gente = {k: getattr(self, k) for k in self._DEL_EMBARQUE}
        if self.toco:
            if renovada:
                self.numero_tramo = max(1, numero - 1)   # el embarque ya lo había subido
            self.iniciar_tramo_encadenado(t=t)      # suma la fatiga del tramo que terminó
        self.numero_tramo = numero if renovada else numero + 1
        guardado = {k: getattr(self, k) for k in self._DE_LA_JORNADA}
        if renovada:
            guardado.update(gente)
        self.reiniciar()
        for k, v in guardado.items():
            setattr(self, k, v)

    def renovar_cabina_para_tramo(self, total_manifiesto_siguiente, pasajeros_conexion=0):
        """Renueva el manifiesto y ánimo base para el siguiente tramo tras completar embarque,
        sin arrastrar resentimiento de desvíos/aterrizajes duros previos."""
        n_total = max(0, int(total_manifiesto_siguiente or 0))
        n_conex = max(0, min(n_total, int(pasajeros_conexion or 0)))
        self.especial = None         # el del tramo que terminó; el nuevo se pone al salir
        self.asientos = self._llenar(n=n_total)
        # Gente nueva, nombres nuevos: con los de antes, quien subía en la escala se llamaba
        # como el que acababa de bajarse de ese asiento (o no tenía nombre)
        self.nombres, self.paises, self.recurrentes = {}, {}, {}
        self.charla = charla.nueva()
        self.asientos_conexion = list(self.asientos)[:n_conex]
        self.proporcion_conexion = round(n_conex / n_total, 2) if n_total else 0.0
        self.humor = HUMOR_BASE
        self.humor_suma, self.humor_n = 0.0, 0
        self.desembarque = None
        self._cola_desembarque = []
        self._desembarque_acum = 0.0
        self._desembarque_iniciado_mono = None
        self.motivo_desembarque = None
        self.parking_confirmado = False
        self.evacuacion_activa = False
        self.estado_emergencia = "NORMAL"
        self.evento_raro = None
        self.evento_raro_usado = False
        self.desvio = None
        self.numero_tramo = int(self.numero_tramo or 1) + 1
        self.vuelo_n = getattr(self, "vuelo_n", 0) + 1
        return {
            "asientos_totales": len(self.asientos),
            "en_conexion": len(self.asientos_conexion),
            "humor_base": self.humor,
            "numero_tramo": self.numero_tramo,
        }

    def _avanzar_desembarque(self, en_tierra, gs, dt, parking_brake=None):
        if not self.desembarque or not self.desembarque["activo"]:
            return
        if not en_tierra or gs >= 5 or dt <= 0 or parking_brake is False:
            return
        self._desembarque_acum += dt * DESEMBARQUE_PAX_POR_S
        salen = int(self._desembarque_acum)
        if salen <= 0:
            return
        self._desembarque_acum -= salen
        fuera = self._cola_desembarque[:salen]
        del self._cola_desembarque[:salen]
        self.desembarque["asientos_fuera"].extend(fuera)
        bajados = len(self.desembarque["asientos_fuera"])
        inicial = self.desembarque["inicial"]
        restantes = max(0, inicial - bajados)
        self.desembarque["bajados"] = bajados
        self.desembarque["restantes"] = restantes
        self.desembarque["progreso"] = round(100 * bajados / inicial) if inicial else 100
        ref = self._cola_desembarque[0] if self._cola_desembarque else (fuera[-1] if fuera else "")
        mf = re.match(r"(\d+)", ref)
        if mf:
            self.desembarque["fila_actual"] = int(mf.group(1))
        if restantes == 0:
            self.desembarque["activo"] = False
            self.desembarque["completado"] = True
            self.desembarque["progreso"] = 100

    def _deshacer_llegada(self):
        """Había parado en la calle de rodaje y sigue: nadie se bajó, y la reseña se hace en la puerta."""
        n = getattr(self, "_puntos_al_llegar", None)
        if n is None or (self.desembarque or {}).get("motivo", "auto_puerta") != "auto_puerta":
            return                   # el desembarque lo pidió el piloto: ese sí era de verdad
        self.puntos = self.puntos[:n] + [p for p in self.puntos[n:] if p[0] != "puntualidad"]
        self._puntos_al_llegar = self.resena = self.desembarque = None
        self._cola_desembarque, self._desembarque_acum, self._desembarque_iniciado_mono = [], 0.0, None
        self.motivo_desembarque, self.parking_confirmado = None, False

    def _llegada(self, muestra, ctx, parking_confirmado=True):
        self._puntos_al_llegar = len(self.puntos)
        # Puntualidad: hora del sim al llegar a la puerta contra la del horario
        sta, loc = ctx.get("sta"), _num(husos.reloj_de_salida(muestra))      # el horario va en la hora de donde se salió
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
        pb = muestra.get("parking_brake") if "parking_brake" in muestra else muestra.get("freno_parqueo")
        puede_bajar = bool(parking_confirmado) and (pb is not False) and not bool(muestra.get("en_pista"))
        self._iniciar_desembarque(parking_confirmado=puede_bajar)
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
        muestra_pax = [
            {"asiento": a, "nombre": self.nombres.get(a), "perfil": self.perfiles.get(a),
             "edad": self.edades.get(a), "genero": self.generos.get(a), "pais": self.paises.get(a)}
            # Los conocidos primero: así siguen volviendo en vuelos futuros
            for a in (sorted(self.recurrentes) + [x for x in sorted(self._adultos()) if x not in self.recurrentes])[:6]
            if self.nombres.get(a)
        ]
        n_fall = int((self.consecuencias or {}).get("fallecidos") or 0)
        fallecidos_nombres = [self.nombres[a] for a in sorted(self._adultos())[:n_fall] if self.nombres.get(a)] if n_fall > 0 else []
        return {"puntaje": puntaje, "nota": nota(puntaje), "estrellas": estrellas,
                "humor": round(self.humor), "humor_prom": round(humor_prom),
                "texto": None if self.sin_pasajeros else frases[(puntaje + estrellas) % len(frases)],
                "motivos": [{"categoria": c, "motivo": m, "puntos": p} for c, m, p in motivos if p != 0][:8],
                "retraso_min": retraso, "modo": self.modo_efectivo(),
                "perfil_vuelo": self.perfil_vuelo,
                "afecta_reputacion": PERFIL_VUELO_CFG[normalizar_perfil_vuelo(self.perfil_vuelo)]["afecta_reputacion"],
                "estado_emergencia": self.estado_emergencia,
                "ultima_alerta": self.ultima_alerta,
                "consecuencias": self.consecuencias,
                "incidentes": list(self.incidentes[-10:]),
                "servicio": dict(self.servicio),
                "desvio": self.desvio,
                "especial": (self.especial or {}).get("clave"),
                "manifiesto_muestra": muestra_pax,
                "fallecidos_nombres": fallecidos_nombres}

    def resumen(self, desde=0):
        puntaje = max(0, min(110, round(100 + sum(p for _, _, p in self.puntos))))
        return {"humor": round(self.humor), "estado": estado_humor(self.humor),
                "nervios": self.nervios_hasta is not None and self.t_sim < self.nervios_hasta,
                "puntaje": puntaje, "nota": nota(puntaje),
                "modo": self.modo, "modo_efectivo": self.modo_efectivo(),
                "tono_humor": self.tono_humor,
                "perfil_vuelo": self.perfil_vuelo,
                "sin_pasajeros": self.sin_pasajeros,
                "comentarios": [c for c in self.comentarios if c["id"] > desde],
                "ultimo_comentario": self.ultimo_id,
                # Mapa de asientos: ~2 KB, va siempre (la página lo pide cada 2,5 s en la LAN)
                "carga": self.carga, "estado_carga": estado_carga(puntaje) if self.sin_pasajeros else None,
                "vuelo_n": self.vuelo_n, "asientos": self.asientos, "nombres": self.nombres, "paises": self.paises,
                "perfiles": self.perfiles, "edades": self.edades, "generos": self.generos,
                "memoria": self.memoria_asientos,
                "filas": sum(z[0] for z in self._zonas()),
                "letras": self._zonas()[-1][1].replace("_", ""),
                "zonas": [dict({"filas": f, "letras": l, "clase": c}, **({"desde": DESDE[self.tipo][i]} if i in DESDE.get(self.tipo, {}) else {}))
                          for i, (f, l, c) in enumerate(self._zonas())],
                "cabina": (NOMBRE_CABINA.get(self.tipo)
                           or PLANOS.get(self.tipo or "", {}).get("nombre")
                           or flota.TIPOS.get(self.tipo or CABINA_DEFECTO, {}).get("nombre", "A320")),
                "evento_raro": self.evento_raro,
                "requiere_desvio": bool(self.evento_raro and self.evento_raro["requiere_desvio"]),
                "estado_emergencia": self.estado_emergencia,
                "ultima_alerta": self.ultima_alerta,
                "incidentes": list(self.incidentes[-10:]),
                "consecuencias": self.consecuencias,
                "servicio": dict(self.servicio),
                "clima": self.clima_actual,
                "modo_nocturno_silencio": self.modo_nocturno_silencio,
                "modo_relax_crucero": self.modo_relax_crucero,
                "hitos_ruta": sorted(self._hitos_ruta_emitidos),
                "desvio": self.desvio,
                "peticion": charla.vigente(self),      # alguien espera que le contestes
                "recurrentes": self.recurrentes,
                "especial": dict(self.especial, asientos=self.especial_grupo) if self.especial else None,
                "hechos_confirmados": list(self.hechos_confirmados),
                "ultimo_emisor": self._ultimo_emisor,
                "parking_confirmado": self.parking_confirmado,
                "tramo_encadenado": self.tramo_encadenado,
                "numero_tramo": self.numero_tramo,
                "nivel_fatiga": self.nivel_fatiga,
                "categoria_ruta_previa": self.categoria_ruta_previa,
                "proporcion_conexion": self.proporcion_conexion,
                "asientos_conexion": list(self.asientos_conexion),
                "escala_min_s": ESCALA_MIN_SIM_S,
                "escala_cumplida": self.escala_cumplida,
                "ultima_escala_min": self.ultima_escala_min,
                "alerta_reloj_sim": self.alerta_reloj_sim,
                "resumen_tramo_anterior": self.resumen_tramo_anterior(),
                "tramos_historial": list(self.tramos_historial),
                "evacuacion_activa": self.evacuacion_activa,
                "motivo_desembarque": self.motivo_desembarque,
                "ultimo_comando_voz": self.ultimo_comando_voz,
                "desembarque": self.desembarque,
                "resena": self.resena}
