"""Tu flota: qué aviones tienes y de qué aerolíneas (pasos A1 y A2 del plan de cabina).

Se lee de data/flota.txt. Formatos aceptados:

  1) Una librea por línea:        Aerolínea | Tipo | Librea
         Avianca | A320neo | FBW A320 Avianca N765AV
  2) La sección "=== AEROLÍNEAS ===" de la lista que arma el usuario a mano:
         - Avianca: Airbus A320neo, Airbus A330-200, Boeing 787-8

Las líneas vacías, las que empiezan con # y los títulos (===) se saltan. Una línea que no se
entiende da un error con su número, pero no tumba las demás.

Si no hay flota.txt, `generar_desde_disco()` la arma leyendo los aircraft.cfg instalados
(paso A2) y `escribir()` la guarda en ese mismo formato 1.
"""

import json
import os
import re
import time
import unicodedata

from .libreas import buscar

DATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos")


# ---------------------------------------------------------------------------
# Texto y aerolíneas
# ---------------------------------------------------------------------------

def normalizar(txt):
    """'Aerolíneas Argentinas (RR)' -> 'aerolineas argentinas rr'. Para comparar nombres."""
    txt = unicodedata.normalize("NFKD", txt or "")
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", txt).split())


def _cargar_aerolineas():
    with open(os.path.join(DATOS, "aerolineas.json"), encoding="utf-8") as f:
        datos = json.load(f)
    return {k: v for k, v in datos.items() if not k.startswith("_")}


AEROLINEAS = _cargar_aerolineas()


# ----------------------------------------------------------------------------
# Logos (static/logos/<IATA>.png): en la página van en vez del nombre de la aerolínea
# ----------------------------------------------------------------------------
LOGOS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "logos")


def mapa_logos(extra=None):
    """{slug: "/static/logos/XX.png"} de las aerolíneas con logo: las de aerolineas.json
    (por su "codigo") y las de server/datos/logos.json (por nombre). `extra`: {slug: nombre}
    de la flota, por si alguna tiene un slug que no sale del nombre de la tabla."""
    try:
        with open(os.path.join(DATOS, "logos.json"), encoding="utf-8") as f:
            tabla = {normalizar(n): c for n, c in json.load(f).get("nombres", {}).items()}
    except (OSError, ValueError):
        tabla = {}
    codigos = {slug_de_nombre(n): c for n, c in tabla.items()}
    for slug, a in AEROLINEAS.items():
        if a.get("codigo"):
            codigos.setdefault(slug, a["codigo"])
    for slug, nombre in (extra or {}).items():
        c = tabla.get(normalizar(nombre or ""))
        if c:
            codigos.setdefault(slug, c)
    return {slug: "/static/logos/%s.png" % c for slug, c in codigos.items()
            if os.path.isfile(os.path.join(LOGOS_DIR, "%s.png" % c))}


def slug_de_nombre(nombre):
    return normalizar(nombre).replace(" ", "_") or "desconocida"


def identificar(atc_airline="", titulo=""):
    """Slug de la aerolínea de una librea, o None si no se reconoce.

    Primero el atc_airline contra los apodos (exacto, ya normalizado); si no, palabras
    del título. El orden importa: "Avianca Cargo" tiene que ganarle a "Avianca"."""
    a = normalizar(atc_airline)
    if a:
        for slug, d in AEROLINEAS.items():
            if a in d.get("apodos", []):
                # El atc_airline de una librea de carga a veces dice solo "Avianca".
                if any(normalizar(x) in normalizar(titulo) for x in d.get("excluir_titulo", [])):
                    continue
                return slug
    t = " " + normalizar(titulo) + " "
    if t.strip():
        # Las frases más largas primero ("avianca cargo" antes que "avianca").
        pares = sorted(((normalizar(p), slug) for slug, d in AEROLINEAS.items()
                        for p in d.get("titulo", [])), key=lambda x: -len(x[0]))
        for frase, slug in pares:
            if " " + frase + " " in t:
                excl = AEROLINEAS[slug].get("excluir_titulo", [])
                if any(" " + normalizar(x) + " " in t for x in excl):
                    continue
                return slug
    return None


def nombre_aerolinea(slug, respaldo=None):
    d = AEROLINEAS.get(slug)
    return d["nombre"] if d else (respaldo or slug.replace("_", " ").title())


# ---------------------------------------------------------------------------
# Tipos de avión (designador ICAO) y sus límites
# ---------------------------------------------------------------------------
# alcance_nm: lo que se le pide en la práctica con pasajeros (no el récord del folleto).
# pista_m: pista mínima razonable. min_nm: debajo de esto la aerolínea no usaría ese avión.
# crucero_kt: velocidad sobre el suelo típica en crucero, para el tiempo de bloque.
# Valores redondos y conservadores (2026-12-17); se ajustan si algo sale raro.
TIPOS = {
    "AT46": dict(nombre="ATR 42-600", categoria="turbohelice", alcance_nm=700, pista_m=1100, min_nm=40, crucero_kt=270),
    "AT76": dict(nombre="ATR 72-600", categoria="turbohelice", alcance_nm=800, pista_m=1200, min_nm=40, crucero_kt=275),
    "E170": dict(nombre="Embraer 170", categoria="regional", alcance_nm=1800, pista_m=1600, min_nm=80, crucero_kt=430),
    "E175": dict(nombre="Embraer 175", categoria="regional", alcance_nm=1900, pista_m=1700, min_nm=80, crucero_kt=430),
    "A20N": dict(nombre="Airbus A320neo", categoria="narrowbody", alcance_nm=3200, pista_m=1900, min_nm=100, crucero_kt=450),
    "A03N": dict(nombre="Kuro A3neo", categoria="narrowbody", alcance_nm=2000, pista_m=1500, min_nm=60, crucero_kt=450),
    "A320": dict(nombre="Airbus A320", categoria="narrowbody", alcance_nm=2900, pista_m=1900, min_nm=100, crucero_kt=450),
    "A321": dict(nombre="Airbus A321", categoria="narrowbody", alcance_nm=3000, pista_m=2100, min_nm=100, crucero_kt=450),
    "B737": dict(nombre="Boeing 737-700", categoria="narrowbody", alcance_nm=2800, pista_m=1800, min_nm=100, crucero_kt=450),
    "B738": dict(nombre="Boeing 737-800", categoria="narrowbody", alcance_nm=2900, pista_m=2000, min_nm=100, crucero_kt=450),
    "A310": dict(nombre="Airbus A310", categoria="widebody", alcance_nm=4500, pista_m=2200, min_nm=300, crucero_kt=460),
    "A332": dict(nombre="Airbus A330-200", categoria="widebody", alcance_nm=6500, pista_m=2400, min_nm=400, crucero_kt=470),
    "A333": dict(nombre="Airbus A330-300", categoria="widebody", alcance_nm=5500, pista_m=2400, min_nm=400, crucero_kt=470),
    "A339": dict(nombre="Airbus A330-900neo", categoria="widebody", alcance_nm=6500, pista_m=2400, min_nm=400, crucero_kt=470),
    "A343": dict(nombre="Airbus A340-300", categoria="widebody", alcance_nm=7000, pista_m=2800, min_nm=600, crucero_kt=470),
    "A346": dict(nombre="Airbus A340-600", categoria="widebody", alcance_nm=7500, pista_m=3000, min_nm=600, crucero_kt=480),
    "A359": dict(nombre="Airbus A350-900", categoria="widebody", alcance_nm=8000, pista_m=2600, min_nm=600, crucero_kt=485),
    "A35K": dict(nombre="Airbus A350-1000", categoria="widebody", alcance_nm=8500, pista_m=2700, min_nm=600, crucero_kt=485),
    "A388": dict(nombre="Airbus A380", categoria="widebody", alcance_nm=8000, pista_m=3000, min_nm=1000, crucero_kt=490),
    "B744": dict(nombre="Boeing 747-400", categoria="widebody", alcance_nm=7200, pista_m=3000, min_nm=800, crucero_kt=490),
    "B748": dict(nombre="Boeing 747-8", categoria="widebody", alcance_nm=7700, pista_m=3000, min_nm=800, crucero_kt=490),
    "B77W": dict(nombre="Boeing 777-300ER", categoria="widebody", alcance_nm=7300, pista_m=3000, min_nm=800, crucero_kt=490),
    "B788": dict(nombre="Boeing 787-8", categoria="widebody", alcance_nm=7300, pista_m=2600, min_nm=500, crucero_kt=485),
    "B789": dict(nombre="Boeing 787-9", categoria="widebody", alcance_nm=7600, pista_m=2700, min_nm=500, crucero_kt=485),
    "B78X": dict(nombre="Boeing 787-10", categoria="widebody", alcance_nm=6300, pista_m=2700, min_nm=500, crucero_kt=485),
    "C25C": dict(nombre="Cessna Citation CJ4", categoria="privado", alcance_nm=2000, pista_m=1200, min_nm=50, crucero_kt=420),
    "B350": dict(nombre="King Air 350", categoria="privado", alcance_nm=1500, pista_m=1100, min_nm=30, crucero_kt=300),
    "PC12": dict(nombre="Pilatus PC-12", categoria="privado", alcance_nm=1600, pista_m=900, min_nm=30, crucero_kt=270),
    "GLF6": dict(nombre="Gulfstream G650", categoria="privado", alcance_nm=7000, pista_m=1800, min_nm=100, crucero_kt=480),
}

# (expresión sobre el texto normalizado, designador). El primero que coincide gana: los
# más específicos van antes ("a320neo" antes que "a320", "737 800" antes que "737").
_PATRONES_TIPO = [
    (r"\bat(r)? ?42|\bat46\b", "AT46"),
    (r"\bat(r)? ?72|\bat76\b", "AT76"),
    (r"\be ?170\b|embraer 170|\berj ?170", "E170"),
    (r"\be ?175\b|embraer 175|\berj ?175", "E175"),
    (r"\ba3 ?neo\b|\ba03n\b", "A03N"),      # el A320 bebé de Kuro: 5 filas
    (r"a ?320 ?neo|\ba20n\b|a32nx|a320nx|fbw a320", "A20N"),
    (r"a ?321|\ba21n\b", "A321"),
    (r"a ?320\b", "A320"),
    (r"737 ?800|\bb738\b|737 8\b", "B738"),
    (r"737 ?700|\bb737\b|737 ?bbj", "B737"),
    (r"\ba ?310\b", "A310"),
    (r"a ?330 ?900|a330neo|\ba339\b", "A339"),
    (r"a ?330 ?200|\ba332\b", "A332"),
    (r"a ?330 ?300|a ?330|\ba333\b", "A333"),
    (r"a ?340 ?600|\ba346\b", "A346"),
    (r"a ?340|\ba343\b", "A343"),
    (r"a ?350 ?1000|\ba35k\b", "A35K"),
    (r"a ?350|\ba359\b", "A359"),
    (r"a ?380|\ba388\b", "A388"),
    (r"747 ?8|\bb748\b", "B748"),
    (r"747|\bb744\b", "B744"),
    (r"777|\bb77w\b", "B77W"),
    (r"787 ?10|\bb78x\b", "B78X"),
    (r"787 ?9|\bb789\b", "B789"),
    (r"787|\bb788\b", "B788"),
    (r"\bcj ?4\b|citation|\bc25c\b", "C25C"),
    (r"king ?air|\bb350\b", "B350"),
    (r"pc ?12|pilatus(?!.*\bpc ?6\b)", "PC12"),   # el PC-6 Porter no es un PC-12
    (r"g ?650|gulfstream", "GLF6"),
]


# Cargueros por el título de la librea: no llevan pasajeros aunque su aerolínea sí (un 747
# de carga salió con la cabina de pasajeros llena, 2026-12-21). "747 400f", "777f", "bcf"...
_CARGUERO = re.compile(r"\bcargo\b|freighter|\bbcf\b|\bbdsf\b|\b\d{3} ?\d*f\b")


def es_carguero(titulo="", atc_airline=""):
    """¿El avión cargado es de carga? Por el título o por ser de una aerolínea de carga."""
    if _CARGUERO.search(normalizar(titulo or "")):
        return True
    slug = identificar(atc_airline or "", titulo or "")
    return bool(slug and AEROLINEAS.get(slug, {}).get("estilo") == "carga")


def categoria_avion(tipo, mtow_lb=None):
    """turbohelice/regional/narrowbody/widebody/privado: la del tipo si se conoce, si no por
    el peso máximo que da el sim (un DA62 o un PC-6 no están en TIPOS). None si no se sabe."""
    if tipo in TIPOS:
        return TIPOS[tipo]["categoria"]
    try:
        mtow = float(mtow_lb or 0)
    except (TypeError, ValueError):
        mtow = 0
    if mtow <= 0:
        return None
    return ("widebody" if mtow > 300000 else "narrowbody" if mtow > 100000
            else "regional" if mtow > 40000 else "privado")


def normalizar_tipo(*textos):
    """Designador ICAO a partir del ui_type, el título o lo que escribió el usuario."""
    t = normalizar(" ".join(x for x in textos if x))
    if not t:
        return None
    if t.upper() in TIPOS:
        return t.upper()
    for patron, codigo in _PATRONES_TIPO:
        if re.search(patron, t):
            return codigo
    return None


# ---------------------------------------------------------------------------
# Lector de flota.txt (A1)
# ---------------------------------------------------------------------------

def _entrada(nombre_aero, tipo_txt, librea, n, errores):
    slug = identificar(nombre_aero) or slug_de_nombre(nombre_aero)
    tipo = normalizar_tipo(tipo_txt)
    if tipo == "A20N" and normalizar_tipo(librea) == "A03N":
        tipo = "A03N"        # listas hechas cuando la app lo tomaba por un A320 completo
    if not nombre_aero.strip():
        errores.append("línea %d: falta la aerolínea" % n)
        return None
    if not tipo:
        errores.append("línea %d: no reconozco el tipo de avión '%s'" % (n, tipo_txt.strip()))
        return None
    return {"aerolinea": slug, "aerolinea_nombre": nombre_aerolinea(slug, nombre_aero.strip()),
            "tipo": tipo, "librea": librea.strip()}


def leer_texto(texto):
    """Devuelve (entradas, errores). Cada entrada: aerolinea (slug), aerolinea_nombre,
    tipo (ICAO) y librea (puede venir vacía en el formato 2)."""
    entradas, errores = [], []
    seccion = None
    for n, linea in enumerate(texto.splitlines(), 1):
        s = linea.strip().lstrip("﻿")
        if not s or s.startswith("#"):
            continue
        if s.startswith("==="):
            seccion = normalizar(s)
            continue
        if "|" in s:
            partes = [p.strip() for p in s.split("|")]
            if len(partes) != 3:
                errores.append("línea %d: se esperaban 3 partes 'Aerolínea | Tipo | Librea'" % n)
                continue
            e = _entrada(partes[0], partes[1], partes[2], n, errores)
            if e:
                entradas.append(e)
        elif seccion and seccion.startswith("aerolineas") and s.startswith("-") and ":" in s:
            nombre, tipos = s[1:].split(":", 1)
            for t in tipos.split(","):
                if t.strip():
                    e = _entrada(nombre, t, "", n, errores)
                    if e:
                        entradas.append(e)
        # Cualquier otra línea (la sección AVIONES, notas sueltas) no es de la flota.
    # Sin repetidos (la misma librea dos veces no la hace más probable).
    vistas, unicas = set(), []
    for e in entradas:
        k = (e["aerolinea"], e["tipo"], e["librea"])
        if k not in vistas:
            vistas.add(k)
            unicas.append(e)
    return unicas, errores


def leer(ruta):
    try:
        with open(ruta, encoding="utf-8-sig") as f:
            return leer_texto(f.read())
    except UnicodeDecodeError:
        with open(ruta, encoding="cp1252") as f:
            return leer_texto(f.read())


def resumen(entradas):
    """{slug: {"nombre", "tipos": {ICAO: [libreas]}}} para la pantalla y el generador."""
    out = {}
    for e in entradas:
        a = out.setdefault(e["aerolinea"], {"nombre": e["aerolinea_nombre"], "tipos": {}})
        a["tipos"].setdefault(e["tipo"], [])
        if e["librea"] and e["librea"] not in a["tipos"][e["tipo"]]:
            a["tipos"][e["tipo"]].append(e["librea"])
    return out


# ---------------------------------------------------------------------------
# Generar la flota desde el disco (A2)
# ---------------------------------------------------------------------------

def generar_desde_disco(carpetas):
    """Entradas armadas desde los aircraft.cfg. Una librea entra si se reconoce el tipo
    y la aerolínea (por atc_airline o por el título); si trae un atc_airline desconocido,
    entra con ese nombre. Devuelve (entradas, cuántas libreas se miraron)."""
    libreas = buscar(carpetas)
    entradas = []
    for l in libreas:
        tipo = normalizar_tipo(l.get("ui_type"), l.get("title"))
        if not tipo:
            continue
        slug = identificar(l.get("atc_airline"), l.get("title"))
        nombre = None
        if not slug:
            a = (l.get("atc_airline") or "").strip()
            if not a or a.startswith(("TT:", "$$:")) or re.search(r"\d", a):
                continue  # sin aerolínea reconocible: no sirve para el despacho
            slug, nombre = slug_de_nombre(a), a
        entradas.append({"aerolinea": slug, "aerolinea_nombre": nombre_aerolinea(slug, nombre),
                         "tipo": tipo, "librea": l.get("title", "").strip()})
    unicas, _ = leer_texto(texto_flota(entradas))  # mismo filtro de repetidos que al leer
    return unicas, len(libreas)


def texto_flota(entradas):
    lineas = ["# Flota para el despacho de MSFS Live: Aerolínea | Tipo | Librea",
              "# Generada desde los aircraft.cfg instalados. Se puede editar a mano:",
              "# borrar lo que no quieras volar o corregir una aerolínea mal reconocida.", ""]
    for e in sorted(entradas, key=lambda e: (e["aerolinea_nombre"].lower(), e["tipo"], e["librea"])):
        lineas.append("%s | %s | %s" % (e["aerolinea_nombre"], e["tipo"], e["librea"].replace("|", "/")))
    return "\n".join(lineas) + "\n"


def poner_al_dia(ruta, carpetas, vistas_ruta):
    """Agrega al final de flota.txt las liveries instaladas después de armarla. Devuelve las que agregó.

    El A330-900 de Avianca recién bajado no estaba en la lista y el despacho nunca lo habría asignado
    (2026-12-31). Lo que ya está no se toca: el usuario corrige ese archivo a mano. `vistas_ruta` guarda
    los títulos ya ofrecidos, para no volver a poner una línea que él borró."""
    if not os.path.exists(ruta):
        return []
    try:
        with open(vistas_ruta, encoding="utf-8") as f:
            vistas = set(json.load(f))
    except (OSError, ValueError, TypeError):
        vistas = set()
    entradas, _ = generar_desde_disco(carpetas)
    if not entradas:
        return []                # disco desconectado: no es que ya no haya aviones
    tiene = {e["librea"] for e in leer(ruta)[0]}
    nuevas = [e for e in entradas if e["librea"] and e["librea"] not in tiene and e["librea"] not in vistas]
    if nuevas:
        lineas = [x for x in texto_flota(nuevas).splitlines() if x and not x.startswith("#")]
        with open(ruta, "rb") as f:
            datos = f.read()
        try:
            cod = "utf-8"
            datos.decode(cod)
        except UnicodeDecodeError:
            cod = "cp1252"       # la guardó el Bloc de notas: se sigue en lo mismo
        falta = b"" if not datos or datos.endswith(b"\n") else b"\n"
        with open(ruta, "ab") as f:
            f.write(falta + ("\n# Instaladas después (%s)\n%s\n" % (time.strftime("%Y-%m-%d"), "\n".join(lineas))).encode(cod, "replace"))
    todas = vistas | tiene | {e["librea"] for e in entradas}
    if todas != vistas:
        tmp = vistas_ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(sorted(x for x in todas if x), f, ensure_ascii=False)
        os.replace(tmp, vistas_ruta)
    return nuevas


def escribir(ruta, entradas):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texto_flota(entradas))
    os.replace(tmp, ruta)
