# ----------------------------------------------------------------------------
# Anuncios de cabina (Etapa B del plan de cabina)
# ----------------------------------------------------------------------------
# Un hilo aparte (`bucle`) mira `state` una vez por segundo, se lo pasa al detector de
# fases (server/fases.py) y, en cada cambio de fase, arma el anuncio que toca con los
# textos de server/datos/anuncios.json. El iPad los pide por /api/cabina y los dice con
# la voz del navegador (static/js/cabina.js).
#
# Regla 0: este hilo NO toca SimConnect ni agrega variables; solo copia `state` bajo el
# lock (lo mismo que hace /api/state diez veces por segundo).
#
# Lo que se muta in situ vive acá (`cabina`, `lock_cabina`); nada se reasigna con global
# desde otro módulo (ver la cabecera de server/core.py).

import json
import math
import os
import re
import threading
import time

from server import core, crucero, despacho, dilemas, flota, navdata, pasajeros
from server.fases import DetectorFases

# Lo que se guarda en disco: modo de los pasajeros (Auto/Chill/Estándar/Exigente) y la
# aerolínea y el idioma de los anuncios elegidos a mano (None = automático).
CONFIG_FILE = os.path.join(core.DATA_DIR, "cabina.json")
ANUNCIOS_FILE = os.path.join(os.path.dirname(__file__), "datos", "anuncios.json")
with open(ANUNCIOS_FILE, encoding="utf-8") as _f:
    TEXTOS = json.load(_f)

# Audio propio por aerolínea (Fase 4.4): data/audio/<slug>/<clave>.mp3, y variantes
# <clave>_2.mp3, <clave>_3.mp3... que se turnan. Fuera del repo (derechos de las grabaciones).
# Si está, la página lo reproduce en vez de la voz del navegador (el subtítulo sigue siendo
# el texto armado acá).
AUDIO_DIR = os.path.join(core.DATA_DIR, "audio")
MAX_ANUNCIOS = 30          # los que se guardan para el iPad
T_EMBARQUE = 30.0          # s en la puerta antes de la bienvenida a bordo
INTERVALO = 1.0

lock_cabina = threading.Lock()
cabina: dict = {
    "fase": None,          # fase actual del detector
    "anuncios": [],        # [{id, clave, texto, quien, campana, idioma, voz, t, fase}]
    "ultimo_id": 0,
    "contexto": {},        # aerolínea y destino con que se arman los textos (para la pantalla)
}
_detector = DetectorFases()
_crucero = crucero.CruceroVivo()
_pasajeros = pasajeros.Pasajeros()
_dilemas = dilemas.Dilemas()       # decisiones para el piloto (Fase 5), sobre _pasajeros
_resultado = {"resena": None, "archivado": False}   # la reseña del último vuelo, para el historial
_vuelo = {"embarque": False, "cinturones": False, "fase_desde": None,
          "en_pista": False, "bienvenida_aire": False,   # vuelo empezado en la pista
          "senal": None, "senal_vista": False}   # señal de cinturones del avión (ver senal_cinturones)
# Elegidos a mano en la pestaña Anuncios ("por si la detección falla"). La aerolínea a mano
# solo vale sin viaje del despacho (el despacho sabe con quién vuelas); el idioma, siempre.
manual = {"aerolinea": None, "idioma": None}
_rotacion = {}             # clave -> cuántas veces se usó (para no repetir la misma frase)


# ----------------------------------------------------------------------------
# Números y horas dichos en voz alta
# ----------------------------------------------------------------------------

_UNIDADES = ["", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
             "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
             "dieciocho", "diecinueve", "veinte", "veintiún", "veintidós", "veintitrés",
             "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
             "veintinueve"]
_DECENAS = {3: "treinta", 4: "cuarenta", 5: "cincuenta"}


def _miles_es(n):
    if n < 30:
        return _UNIDADES[n]
    d, u = divmod(n, 10)
    return _DECENAS[d] + ((" y " + _UNIDADES[u]) if u else "")


def altitud_hablada(pies, idioma="es"):
    """33000 -> "treinta y tres mil pies". Redondea a 500. La voz del iPad lee "33.000"
    como "treinta y tres punto cero cero cero" según la voz: en palabras no falla."""
    if pies is None or pies < 500:
        return None
    n = int(round(pies / 500.0)) * 500
    if idioma != "es":
        return "{:,} feet".format(n)
    miles, resto = divmod(n, 1000)
    if miles >= 60:
        return "{} pies".format(n)
    partes = []
    if miles:
        partes.append("mil" if miles == 1 else _miles_es(miles) + " mil")
    if resto:
        partes.append("quinientos")
    return " ".join(partes) + " pies"


def hora_txt(seg):
    if seg is None:
        return None
    m = int(round(seg / 60.0)) % 1440
    return "{:d}:{:02d}".format(m // 60, m % 60)


def saludo(seg, idioma="es"):
    h = ((seg or 36000) / 3600.0) % 24
    if idioma == "en":
        return "Good morning" if 4 <= h < 12 else ("Good afternoon" if h < 18 else "Good evening")
    return "Buenos días" if 4 <= h < 12 else ("Buenas tardes" if h < 19 else "Buenas noches")


# ----------------------------------------------------------------------------
# Contexto (aerolínea, vuelo, destino) y armado de textos
# ----------------------------------------------------------------------------

def contexto(estado_sim, est_despacho=None):
    """Datos para los textos. El despacho manda; sin despacho, la aerolínea sale del
    título del avión cargado y no hay destino (las partes [ ] con destino se omiten)."""
    est_despacho = est_despacho or {}
    ctx = {"slug": None, "aerolinea": None, "vuelo": None, "origen": None, "destino": None,
           "llegada": None, "destino_pos": None, "sta": None, "tipo": None}
    if despacho.viaje_activo(est_despacho):
        v = est_despacho["viaje"]
        t = v["tramos"][est_despacho.get("tramo", 0)]
        ctx.update(slug=v.get("aerolinea"), aerolinea=v.get("aerolinea_nombre"),
                   vuelo=t.get("vuelo"), origen=t.get("origen_nombre"),
                   destino=t.get("destino_nombre"), llegada=hora_txt(t.get("sta")),
                   sta=t.get("sta"), tipo=v.get("tipo"), carga=t.get("carga"))
        if t.get("destino_lat") is not None and t.get("destino_lon") is not None:
            ctx["destino_pos"] = (t["destino_lat"], t["destino_lon"])
    else:
        slug = flota.identificar(None, estado_sim.get("aircraft") or "")
        if slug:
            ctx.update(slug=slug, aerolinea=flota.nombre_aerolinea(slug))
    # Categoría del avión (para el modo Auto y los cortes del aterrizaje): el del despacho,
    # si no el ICAO que trae el avión cargado, si no por el peso máximo.
    tipo = ctx["tipo"] or flota.normalizar_tipo(estado_sim.get("ac_icao") or "", estado_sim.get("aircraft") or "")
    ctx["tipo"] = tipo or None   # cabina del mapa de asientos
    ctx["carga_util_lb"] = estado_sim.get("carga_util_lb")
    if tipo in flota.TIPOS:
        ctx["categoria"] = flota.TIPOS[tipo]["categoria"]
    else:
        mtow = estado_sim.get("ac_mtow_lb") or 0
        ctx["categoria"] = ("widebody" if mtow > 300000 else "narrowbody" if mtow > 100000
                            else "regional" if mtow > 40000 else "privado" if mtow else None)
    if manual["aerolinea"] and not despacho.viaje_activo(est_despacho):
        ctx.update(slug=manual["aerolinea"], aerolinea=flota.nombre_aerolinea(manual["aerolinea"]))
    info = flota.AEROLINEAS.get(ctx["slug"] or "", {})
    idioma = manual["idioma"] or info.get("idioma", "es")
    ctx["idioma"] = idioma if idioma in ("es", "en") else "en"   # fr/de: en inglés
    ctx["estilo"] = info.get("estilo", "completo" if ctx["slug"] else "*")
    pais = info.get("pais", "CO")
    if ctx["idioma"] == "es":
        ctx["voz"] = "es-ES" if pais == "ES" else "es-MX"   # Mónica / Paulina en el iPad
    else:
        ctx["voz"] = "en-GB" if pais == "GB" else "en-US"
    seg = estado_sim.get("local_time")
    ctx["hora_local"] = hora_txt(seg)
    ctx["hora_seg"] = seg        # la ocupación depende de la hora de salida
    ctx["saludo"] = saludo(seg, ctx["idioma"])
    ctx["altitud"] = altitud_hablada(estado_sim.get("alt"), ctx["idioma"])
    return ctx


_CAMPO = re.compile(r"\{(\w+)\}")
_OPCIONAL = re.compile(r"\[([^\[\]]*)\]")


def rellenar(plantilla, datos):
    """{campo} -> valor; [ ... ] se borra entero si adentro falta algún campo. Los
    corchetes se pueden anidar ("[ a {destino}[ hacia las {llegada}].]": la hora solo
    si hay destino). Devuelve None si falta un campo fuera de corchetes (esa variante
    no sirve)."""
    def opcional(m):
        trozo = m.group(1)
        if any(not datos.get(c) for c in _CAMPO.findall(trozo)):
            return ""
        return _CAMPO.sub(lambda c: str(datos[c.group(1)]), trozo)
    texto, antes = plantilla, None
    while texto != antes:          # de adentro hacia afuera
        antes, texto = texto, _OPCIONAL.sub(opcional, texto)
    if any(not datos.get(c) for c in _CAMPO.findall(texto)):
        return None
    texto = _CAMPO.sub(lambda c: str(datos[c.group(1)]), texto)
    texto = re.sub(r"\s+([.,])", r"\1", re.sub(r"\s{2,}", " ", texto))
    return re.sub(r"\.{2,}", ".", texto).strip()   # "pies.." cuando se omitió lo del medio


def armar(clave, ctx, rotacion=None):
    """Texto del anuncio `clave` para este contexto, o None si no corresponde (aerolínea
    de carga: no hay pasajeros). Va rotando entre las variantes que sirven."""
    if ctx.get("estilo") == "carga":
        return None
    rotacion = _rotacion if rotacion is None else rotacion
    por_estilo = TEXTOS.get(ctx.get("idioma", "es"), TEXTOS["es"]).get(clave) or {}
    variantes = list(por_estilo.get(ctx.get("estilo"), [])) or list(por_estilo.get("*", []))
    textos = [x for x in (rellenar(p, ctx) for p in variantes) if x]
    if not textos:   # al estilo le faltan datos (p. ej. sin aerolínea): las genéricas
        textos = [x for x in (rellenar(p, ctx) for p in por_estilo.get("*", [])) if x]
    if not textos:
        return None
    n = rotacion.get(clave, 0)
    rotacion[clave] = n + 1
    return textos[n % len(textos)]


# ----------------------------------------------------------------------------
# Eventos del detector -> anuncios
# ----------------------------------------------------------------------------

_POR_FASE = {"rodaje_salida": "seguridad", "despegue": "despegue", "crucero": "crucero",
             "descenso": "descenso", "aproximacion": "aproximacion",
             "rodaje_llegada": "rodaje_llegada", "llegada": "llegada"}


def claves_de_eventos(eventos, t, vuelo=None):   # t: reloj de sim del detector
    """Qué anuncios tocan con estos eventos. `vuelo` guarda lo ya dicho en este vuelo
    (embarque, cinturones) para no repetirlo."""
    vuelo = _vuelo if vuelo is None else vuelo
    claves = []
    for e in eventos:
        if e["evento"] == "fase":
            vuelo["fase_desde"] = t
            if e["fase"] in ("puerta", "llegada") or e.get("nuevo_vuelo") or e.get("en_pista"):
                vuelo["cinturones"] = False
                vuelo["senal_vista"] = False
                vuelo["en_pista"] = vuelo["bienvenida_aire"] = False
            if e.get("en_pista"):
                # Empezó en la pista: no hay embarque ni seguridad; solo el "tripulación,
                # asientos para el despegue" al momento, y la bienvenida ya en el aire.
                vuelo["embarque"] = vuelo["en_pista"] = True
                claves.append("despegue")
                continue
            if e["fase"] == "puerta":
                vuelo["embarque"] = False
            if e.get("silencioso"):
                continue
            clave = _POR_FASE.get(e["fase"])
            if clave == "despegue" and vuelo.get("en_pista"):
                clave = None             # ya se dijo al empezar en la pista
            if clave == "crucero" and not vuelo["cinturones"] and not vuelo.get("senal_vista"):
                vuelo["cinturones"] = True
                claves.append("cinturones")
            if clave:
                claves.append(clave)
            if e["fase"] == "rodaje_salida":
                vuelo["embarque"] = True   # ya salió: la bienvenida no tiene sentido
        elif e["evento"] == "10k_subiendo" and not vuelo["cinturones"] and not vuelo.get("senal_vista"):
            vuelo["cinturones"] = True
            claves.append("cinturones")
        elif e["evento"] == "motor_y_al_aire":
            claves.append("motor_y_al_aire")
    return claves


def senal_cinturones(valor, en_aire, fase, vuelo=None):
    """La señal de cinturones del avión (CABIN SEATBELTS ALERT SWITCH). Muchos aviones de
    terceros no la conectan y queda siempre apagada: solo se le cree si se la vio prendida
    en este vuelo (`senal_vista`). Mientras no, mandan los 10.000 ft (claves_de_eventos).
    Prendida -> apagada en el aire, subiendo o en crucero: "cinturones". Apagada ->
    prendida en crucero (después de haberla apagado): "cinturones_on"."""
    vuelo = _vuelo if vuelo is None else vuelo
    if valor is None:
        return []
    valor, antes, claves = bool(valor), vuelo.get("senal"), []
    vuelo["senal"] = valor
    if valor:
        vuelo["senal_vista"] = True
        if antes is False and en_aire and fase == "crucero" and vuelo["cinturones"]:
            vuelo["cinturones"] = False        # al apagarla otra vez, se vuelve a avisar
            claves.append("cinturones_on")
    elif antes and vuelo.get("senal_vista") and en_aire and fase in ("despegue", "ascenso", "crucero") \
            and not vuelo["cinturones"]:
        vuelo["cinturones"] = True
        claves.append("cinturones")
    return claves


# ----------------------------------------------------------------------------
# Lugares para "estamos pasando a 20 millas al este de Montería"
# ----------------------------------------------------------------------------

_ciudades = {"n": -1, "lista": []}


def buscar_lugar(lat, lon, max_nm=150.0):
    """Ciudad de referencia más cercana: aeropuertos medianos y grandes con municipio (son
    ciudades que la gente conoce; los pequeños son fincas y pistas de nombre raro)."""
    aps = navdata.NAV.get("airports") or []
    if _ciudades["n"] != len(aps):
        _ciudades["lista"] = [a for a in aps if a.get("type") in ("medium_airport", "large_airport")
                              and a.get("city")]
        _ciudades["n"] = len(aps)
    mejor, mejor_d = None, max_nm
    for a in _ciudades["lista"]:
        if abs(a["lat"] - lat) > 3 or abs(a["lon"] - lon) > 3:   # descarte rápido
            continue
        d = crucero.dist_nm(lat, lon, a["lat"], a["lon"])
        if d < mejor_d:
            mejor, mejor_d = a, d
    return mejor


def audio_para(slug, clave, vez=0):
    """Archivo de audio propio para este anuncio, o None. vez: cuál de las variantes."""
    if not slug or os.path.basename(slug) != slug:
        return None
    carpeta = os.path.join(AUDIO_DIR, slug)
    try:
        archivos = sorted(f for f in os.listdir(carpeta)
                          if f.lower().endswith(".mp3") and re.fullmatch(re.escape(clave) + r"(_\d+)?", f[:-4]))
    except OSError:
        return None
    return archivos[vez % len(archivos)] if archivos else None


def _agregar(clave, ctx, t):
    texto = armar(clave, ctx)
    if not texto:
        return None
    vez = _rotacion.get("audio:" + clave, 0)
    archivo = audio_para(ctx.get("slug"), clave, vez)
    if archivo:
        _rotacion["audio:" + clave] = vez + 1
    with lock_cabina:
        cabina["ultimo_id"] += 1
        a = {"id": cabina["ultimo_id"], "clave": clave, "texto": texto,
             "quien": TEXTOS["quien"].get(clave, "tripulacion"),
             "campana": TEXTOS["campana"].get(clave, 1),
             "idioma": ctx["idioma"], "voz": ctx["voz"], "t": t, "fase": cabina["fase"],
             "audio": "/api/cabina/audio/%s/%s" % (ctx["slug"], archivo) if archivo else None}
        cabina["anuncios"].append(a)
        del cabina["anuncios"][:-MAX_ANUNCIOS]
    return a


# ----------------------------------------------------------------------------
# ¿Sobre una pista? (vuelos empezados en la pista)
# ----------------------------------------------------------------------------
M_POR_GRADO = 111320.0


def en_pista(lat, lon, margen_m=15.0):
    """¿(lat, lon) cae sobre alguna pista de OurAirports? Rectángulo de la pista (largo ×
    ancho, con su rumbo) más un margen. Solo la llama el detector al deducir la fase."""
    for a in navdata.NAV.get("airports") or []:
        if abs(a["lat"] - lat) > 0.06 or abs(a["lon"] - lon) > 0.06 or not a.get("runways"):
            continue
        for r in a["runways"]:
            c = r.get("center")
            if not c:
                continue
            dy = (lat - c[0]) * M_POR_GRADO
            dx = (lon - c[1]) * M_POR_GRADO * math.cos(math.radians(lat))
            h = math.radians(r.get("hdg") or 0.0)
            largo = dx * math.sin(h) + dy * math.cos(h)        # sobre el eje
            ancho = dx * math.cos(h) - dy * math.sin(h)        # de lado
            if abs(largo) <= (r.get("len_m") or 0) / 2 + margen_m and abs(ancho) <= (r.get("wid_m") or 45) / 2 + margen_m:
                return True
    return False


_detector.en_pista = en_pista


def procesar(muestra, t, est_despacho=None):
    """Una vuelta: muestra de `state` -> detector -> anuncios nuevos. Devuelve la lista
    de anuncios agregados (para las pruebas)."""
    at = muestra.get("aterrizaje") or {}
    muestra = dict(muestra, toque_fpm=at.get("fpm"))
    eventos = _detector.paso(muestra, t)
    with lock_cabina:
        cabina["fase"] = _detector.fase
    claves = claves_de_eventos(eventos, _detector.t_sim)
    claves += senal_cinturones(muestra.get("cinturones"), not muestra.get("on_ground"), _detector.fase)
    if _vuelo.get("en_pista") and "cinturones" in claves and not _vuelo.get("bienvenida_aire"):
        # Empezó en la pista: la bienvenida que no hubo en la puerta, del capitán, al
        # apagar la señal de cinturones (o a los 10.000 ft)
        _vuelo["bienvenida_aire"] = True
        claves.append("bienvenida_aire")
    if any(e["evento"] == "fase" and (e["fase"] in ("puerta", "llegada") or e.get("nuevo_vuelo") or e.get("en_pista"))
           for e in eventos):
        _crucero.reiniciar()
    if (_detector.fase == "puerta" and not _vuelo["embarque"] and _vuelo["fase_desde"] is not None
            and _detector.t_sim - _vuelo["fase_desde"] >= T_EMBARQUE):   # segundos de sim
        _vuelo["embarque"] = True
        claves.append("embarque")
    if any(e["evento"] == "fase" and (e["fase"] == "puerta" or e.get("nuevo_vuelo") or e.get("en_pista"))
           for e in eventos):
        with lock_cabina:             # humor y puntaje de cero para el vuelo que viene
            _pasajeros.reiniciar()
            _dilemas.reiniciar()
    if any(e["evento"] == "fase" and e["fase"] in ("rodaje_salida", "despegue")
           and (not e.get("silencioso") or e.get("en_pista")) for e in eventos):
        # La reseña del vuelo anterior se descarta recién cuando arranca el siguiente: la
        # app archiva ~45 s reales después de quedar quieto, y a 4x o más la cabina ya
        # había pasado a "puerta" (180 s de sim) y la borraba antes.
        with lock_cabina:
            _resultado.update(resena=None, archivado=False)
    ctx = contexto(muestra, est_despacho)
    vivos = _crucero.paso(muestra, t, _detector.fase, ctx["destino_pos"], buscar_lugar, ctx["idioma"])
    # Los comentarios quedan en _pasajeros.comentarios; la página los pide por /api/cabina.
    # Bajo el lock: /api/cabina lee el resumen desde el hilo de Flask.
    with lock_cabina:
        _pasajeros.paso(muestra, t, _detector.fase, eventos, claves + [c for c, _ in vivos], ctx)
        _dilemas.paso(_pasajeros, _detector.fase, _pasajeros.t_sim - (_pasajeros.fase_desde or 0.0))
        if _pasajeros.resena is not None:
            _resultado["resena"] = _pasajeros.resena   # si ya se archivó, sigue archivado
    if not claves and not vivos:
        return []
    with lock_cabina:
        cabina["contexto"] = {"aerolinea": ctx["aerolinea"], "destino": ctx["destino"],
                              "vuelo": ctx["vuelo"], "idioma": ctx["idioma"]}
    nuevos = []
    for c in claves:
        datos = ctx
        if c == "crucero":   # con cuánto falta y la llegada estimada (manda sobre la del horario)
            datos = dict(ctx, **_crucero.datos(muestra, ctx["destino_pos"], None, ctx["idioma"]))
        nuevos.append(_agregar(c, datos, t))
    for c, extra in vivos:
        if c == "servicio":
            c = {"corto": "servicio_corto", "largo": "servicio_largo"}.get(extra.get("duracion"), "servicio")
        nuevos.append(_agregar(c, dict(ctx, **extra), t))
    return [a for a in nuevos if a]


def probar(clave, estado_sim, est_despacho=None):
    """Anuncio de prueba (botón del menú): el que se pida, con los datos de ahora."""
    if clave not in TEXTOS["quien"]:
        return None
    ctx = contexto(estado_sim, est_despacho)
    ctx.update(_crucero.datos(estado_sim, ctx["destino_pos"], buscar_lugar, ctx["idioma"]))
    ctx.setdefault("pais", "Panamá" if ctx["idioma"] == "es" else "Panama")   # solo para oírlo
    return _agregar(clave, ctx, time.time())


def reiniciar():
    """Vuelta a cero (pruebas)."""
    _detector.reiniciar()
    _crucero.reiniciar()
    _pasajeros.reiniciar()
    _dilemas.reiniciar()
    _pasajeros.modo = "auto"
    _resultado.update(resena=None, archivado=False)
    _vuelo.update(embarque=False, cinturones=False, fase_desde=None, senal=None, senal_vista=False,
                  en_pista=False, bienvenida_aire=False)
    manual.update(aerolinea=None, idioma=None)
    _rotacion.clear()
    with lock_cabina:
        cabina.update(fase=None, anuncios=[], ultimo_id=0, contexto={})


# ----------------------------------------------------------------------------
# Pasajeros: modo y resultado del vuelo
# ----------------------------------------------------------------------------

def cargar_modo():
    """Lee data/cabina.json: modo de los pasajeros y aerolínea/idioma a mano."""
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    m = cfg.get("modo", "auto")
    _pasajeros.modo = m if m in pasajeros.NOMBRE_MODO else "auto"
    manual["aerolinea"] = cfg.get("aerolinea") if cfg.get("aerolinea") in flota.AEROLINEAS else None
    manual["idioma"] = cfg.get("idioma") if cfg.get("idioma") in ("es", "en") else None
    return _pasajeros.modo


def _guardar_config():
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"modo": _pasajeros.modo, "aerolinea": manual["aerolinea"], "idioma": manual["idioma"]}, f)
    os.replace(tmp, CONFIG_FILE)


def poner_modo(modo):
    if modo not in pasajeros.NOMBRE_MODO:
        return False
    _pasajeros.modo = modo
    _guardar_config()
    return True


def poner_manual(aerolinea, idioma):
    """Aerolínea e idioma de los anuncios a mano ('' o None = automático)."""
    aerolinea, idioma = aerolinea or None, idioma or None
    if (aerolinea and (aerolinea not in flota.AEROLINEAS or aerolinea.startswith("_"))) \
            or idioma not in (None, "es", "en"):
        return False
    manual.update(aerolinea=aerolinea, idioma=idioma)
    _guardar_config()
    return True


def resumen_pasajeros(desde=0):
    with lock_cabina:
        r = _pasajeros.resumen(desde)
        r["dilema"] = _dilemas.resumen(_pasajeros)
        if r["resena"] is None:      # en la puerta, la del vuelo que acaba de terminar
            r["resena"] = _resultado["resena"]
        return r


def elegir_dilema(did, opcion):
    """Respuesta del piloto a un dilema (POST /api/cabina/dilema). ValueError si no se puede."""
    with lock_cabina:
        return _dilemas.elegir(_pasajeros, did, opcion)


def resultado_para_archivar():
    """Lo que va al historial (campo `cabina`) al archivar el vuelo. La reseña se arma al
    llegar a la puerta; si se archiva antes (o sin llegar a verla), se arma ahí mismo si
    hubo aterrizaje. Una vez por vuelo."""
    with lock_cabina:
        if _resultado["archivado"]:
            return None
        r = _resultado["resena"]
        if r is None and _pasajeros.toco:
            r = _pasajeros.calcular_resena()
        if r is None:
            return None
        _resultado.update(resena=r, archivado=True)
        return dict(r)


def bucle(state, lock, intervalo=INTERVALO):
    """Hilo: una vez por segundo. Los errores se cuentan y se sigue (un texto roto no
    puede tumbar la app)."""
    cargar_modo()
    while True:
        try:
            with lock:
                muestra = dict(state)
            procesar(muestra, time.time(), despacho.cargar())
        except Exception as e:   # noqa: BLE001 — el hilo no se puede morir
            print("cabina:", e, flush=True)
        time.sleep(intervalo)
