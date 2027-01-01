"""Qué cabinas vale la pena detallar, y fotos reales de cada una para copiar el patrón de la silla.

    python tools/fotos_cabina.py            # el árbol y 5 fotos de cada una de las 20 primeras (fotos-cabina.bat)
    python tools/fotos_cabina.py 40         # las 40 primeras
    python tools/fotos_cabina.py --arbol    # solo el árbol, sin internet
    python tools/fotos_cabina.py wingo copa_airlines    # solo esas

La idea es del usuario (2026-12-31): no es lo mismo detallar la de Avianca que la de Fiji, que a lo mucho se vuela dos
veces. El árbol sale de sus vuelos y de las liveries que tiene instaladas. Las fotos salen, en este
orden, de las categorías de cabinas de Wikimedia Commons, del canal público de Flickr y de Openverse; quedan en
data/fotos_cabina/ (fuera de git) y solo sirven para mirar: en la app no va ninguna.
Lo que se saque de ahí se escribe a mano en `PATRONES` (static/vista/pintura.js). Openverse solo deja diez
búsquedas al día, por eso va de última y si se acaba no frena a las demás. A cualquier carpeta se le
pueden meter capturas propias; si se borra una foto que no sirve, la próxima vez trae otra en su lugar."""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from server import flota  # noqa: E402

DATA = os.path.join(RAIZ, "data")
SALIDA = os.path.join(DATA, "fotos_cabina")
CUANTAS = 5
SIRVE = ("cabin", "interior", "seat", "economy", "cabina", "asiento", "aisle", "kabine")
NO_SIRVE = ("cockpit", "flight deck", "lounge", "meal", "food", "museum", "logo", "map", "lavatory", "toilet", "check-in",
            "airport", "first", "business", "crew", "uniform", "galley", "safety card", "club world", "suite", "premium",
            "wing", "window view", "ejecutiva", "dinner", "breakfast", "lunch")
# En las etiquetas de Flickr, que van pegadas, solo lo que dice sin duda que no es la cabina de pasajeros
NO_ETIQUETA = {"cockpit", "flightdeck", "wing", "winglet", "sharklet", "windowview", "ala", "runway", "landscape", "aerial",
               "businessclass", "firstclass", "lounge", "food", "meal"}
# Una foto de Flickr tiene que hablar de aviones: «latam» también es media América Latina
DE_AVION = re.compile(r"airbus|boeing|embraer|\batr\b|\ba3[1-5]\d|\b7[3-8]7|aircraft|airplane|aeroplane|airline|aviation|avion|avión|flight|vuelo")
# Como se llaman en Wikimedia las que en la tabla van con el nombre corto
EN_COMMONS = {"southwest": "Southwest Airlines", "delta": "Delta Air Lines", "swiss": "Swiss International Air Lines",
              "saudia": "Saudi Arabian Airlines", "sas": "Scandinavian Airlines", "jetblue": "JetBlue Airways",
              "viva_air": "Viva Colombia", "etihad": "Etihad Airways", "ethiopian": "Ethiopian Airlines"}


# ---------------------------------------------------------------------------
# El árbol
# ---------------------------------------------------------------------------
def _json(ruta, falta):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return falta


def slug_del_vuelo(v):
    """La aerolínea de un vuelo del historial: la del despacho o, en los de antes, la que diga el nombre del avión."""
    d = v.get("despacho") or {}
    return d.get("aerolinea") or flota.identificar(titulo=v.get("avion") or "")


def arbol(vuelos, entradas, carrera=()):
    """Lista ordenada de {slug, nombre, vuelos, horas, liveries, nivel}. Nivel 1: su propio dibujo (la vuelas seguido o
    trabajas ahí). 2: patrón copiado de fotos. 3: se queda con lo que sale solo de sus colores."""
    a = {}

    def de(slug, nombre=None):
        return a.setdefault(slug, {"slug": slug, "nombre": flota.nombre_aerolinea(slug, nombre), "vuelos": 0, "horas": 0.0,
                                   "liveries": 0})
    for v in vuelos:
        s = slug_del_vuelo(v)
        if s:
            x = de(s, (v.get("despacho") or {}).get("aerolinea_nombre"))
            x["vuelos"] += 1
            x["horas"] += (v.get("flight_min") or 0) / 60
    for e in entradas:
        # Las que no están en la tabla de aerolíneas son el fabricante, el addon o una librea de adorno
        if e["aerolinea"] in flota.AEROLINEAS and not flota.es_carguero(e["librea"] or "", e["aerolinea_nombre"]):
            de(e["aerolinea"])["liveries"] += 1
    for x in a.values():
        x["carrera"] = x["slug"] in carrera
        x["puntos"] = x["vuelos"] * 10 + x["horas"] * 2 + min(x["liveries"], 12) * 1.5 + (30 if x["carrera"] else 0)
        x["nivel"] = 1 if x["vuelos"] >= 3 or x["carrera"] else 2 if x["vuelos"] or x["liveries"] >= 5 else 3
    return sorted(a.values(), key=lambda x: (x["nivel"], -x["puntos"], x["slug"]))


def leer_arbol():
    vuelos = _json(os.path.join(DATA, "flights_history.json"), [])
    perfiles = _json(os.path.join(DATA, "perfiles.json"), {}).get("perfiles") or []
    perfiles = perfiles.values() if isinstance(perfiles, dict) else perfiles
    carrera = {p.get("aerolinea") for p in perfiles if isinstance(p, dict) and p.get("aerolinea")}
    try:
        entradas = flota.leer(os.path.join(DATA, "flota.txt"))[0]
    except OSError:
        entradas = []
    return arbol(vuelos, entradas, carrera)


TITULOS = {1: "NIVEL 1 · dibujo propio (las que más vuelas)", 2: "NIVEL 2 · patrón copiado de fotos",
           3: "NIVEL 3 · se quedan con sus colores, sin más trabajo"}


def texto_arbol(lista):
    out, nivel = [], 0
    for i, x in enumerate(lista, 1):
        if x["nivel"] != nivel:
            nivel = x["nivel"]
            out += ["", TITULOS[nivel]]
        out.append("  %3d. %-28s %2d vuelos  %5.1f h  %2d liveries%s" % (i, x["nombre"][:28], x["vuelos"], x["horas"],
                                                                       x["liveries"], "  (carrera)" if x["carrera"] else ""))
    return "\n".join(out).strip() + "\n"


# ---------------------------------------------------------------------------
# Las fotos
# ---------------------------------------------------------------------------
class Agotado(Exception):
    """Se acabaron las búsquedas de hoy. Openverse deja diez al día sin cuenta (2026-12-31)."""


def _pide(url):
    r = urllib.request.Request(url, headers={"User-Agent": "fotos-cabina/1.0 (uso personal)"})
    for vuelta in range(4):
        try:
            with urllib.request.urlopen(r, timeout=25) as f:
                return f.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or vuelta == 3:
                raise
            # Piden ir despacio y dicen cuánto: se les hace caso
            dice = e.headers.get("Retry-After") or ""
            if dice.isdigit() and int(dice) > 60:
                raise Agotado(int(dice)) from e
            time.sleep(int(dice) if dice.isdigit() else 5 * (vuelta + 1))


def elegir(fotos, nombre, cuantas=CUANTAS):
    """Las que de verdad parecen la cabina de esa aerolínea, mejores primero. `fotos`: {titulo, texto, ancho, ...}."""
    clave = flota.normalizar(nombre).split()
    clave = clave[0] if clave[0] not in ("air", "aerolineas", "china", "royal", "american", "united") else " ".join(clave[:2])
    buenas, vistas = [], set()
    # Por palabras y no por pedazos: «wing» botaba todo lo de Wingo
    no_sirve = re.compile(r"\b(%s)s?\b" % "|".join(NO_SIRVE))
    for n, f in enumerate(fotos):
        titulo, texto = f["titulo"].lower(), f["texto"].lower()
        todo = " " + flota.normalizar(titulo + " " + texto) + " "
        if (f["ancho"] or 0) < 600 or f["url"] in vistas or no_sirve.search(titulo) or NO_ETIQUETA & set(texto.split()):
            continue
        if not f.get("seguro") and " " + clave + " " not in todo and clave.replace(" ", "") not in todo:
            continue
        if f.get("flickr") and not DE_AVION.search(titulo + " " + texto):
            continue
        puntos = sum(3 for x in SIRVE if x in titulo) + sum(1 for x in SIRVE if x in texto) + ("economy" in titulo + texto) * 2
        puntos += 3 if f.get("seguro") else 0
        if puntos >= 2:
            vistas.add(f["url"])
            buenas.append((-puntos, n, f))
    # Dos por persona: quien sube diez casi siempre sube la misma foto diez veces
    out, de = [], {}
    for _, _, f in sorted(buenas, key=lambda x: x[:2]):
        quien = f.get("autor") or "?"
        de[quien] = de.get(quien, 0) + 1
        if quien == "?" or de[quien] <= 2:
            out.append(f)
    return out[:cuantas]


def _limpio(t):
    return re.sub(r"[_\-]+", " ", re.sub(r"<[^>]+>", " ", html.unescape(t or ""))).strip()


def _openverse(que):
    """Junta las fotos libres de Flickr: es donde los pasajeros suben las cabinas."""
    d = json.loads(_pide("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode({"q": que, "page_size": 20})))
    return [{"titulo": _limpio(x.get("title")), "texto": " ".join(t.get("name", "") for t in x.get("tags") or []),
             "ancho": x.get("width"), "url": x["url"], "pagina": x.get("foreign_landing_url"), "autor": x.get("creator") or "?",
             "licencia": x.get("license") or "?"} for x in d.get("results") or [] if x.get("url")]


def _wiki(**q):
    time.sleep(1.5)      # más seguido que esto y corta
    return json.loads(_pide("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
        dict(q, action="query", format="json"))))


def _categorias():
    """{nombre normalizado: categoría} de «Aircraft cabins by operator»: 114 aerolíneas ordenadas a mano por la gente de
    Commons, y sin el cupo del buscador. Se guarda para no pedirla cada vez."""
    ruta = os.path.join(SALIDA, "categorias.json")
    c = _json(ruta, None)
    if not c:
        d = _wiki(list="categorymembers", cmtitle="Category:Aircraft cabins by operator", cmtype="subcat", cmlimit=500)
        c = {flota.normalizar(x["title"][9:].replace(" aircraft cabins", "")): x["title"] for x in d["query"]["categorymembers"]}
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=1)
    return c


def _de_categoria(slug, nombre):
    c = _categorias()
    cat = c.get(flota.normalizar(EN_COMMONS.get(slug, nombre)))
    return [dict(f, seguro=True) for f in _commons(generator="categorymembers", gcmtitle=cat, gcmtype="file", gcmlimit=50)] if cat else []


def _flickr(nombre):
    """El canal público de Flickr: no pide cuenta. Trae las veinte últimas con esas etiquetas."""
    pega, out = flota.normalizar(nombre).replace(" ", ""), []
    for que in ("cabin", "interior", "seat", "seats", "cabina", "asientos"):
        d = json.loads(_pide("https://www.flickr.com/services/feeds/photos_public.gne?" + urllib.parse.urlencode(
            {"tags": pega + "," + que, "format": "json", "nojsoncallback": 1})))
        out += [{"titulo": _limpio(x.get("title")), "texto": x.get("tags") or "", "ancho": 1024, "pagina": x.get("link"), "flickr": True,
                 "url": re.sub(r"_m(\.\w+)$", r"_b\1", x["media"]["m"]), "autor": x.get("author") or "?",
                 "licencia": "la que diga su página"} for x in d.get("items") or [] if (x.get("media") or {}).get("m")]
        time.sleep(.5)
    return out


def _commons(**que):
    d = _wiki(**dict(que, **{
        "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata", "iiurlwidth": 1280,
        "iiextmetadatafilter": "ImageDescription|Artist|LicenseShortName"}))
    out = []
    for p in sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99)):
        ii = (p.get("imageinfo") or [{}])[0]
        m = {k: _limpio(v.get("value")) for k, v in (ii.get("extmetadata") or {}).items()}
        if ii.get("thumburl") and ii.get("mime") in ("image/jpeg", "image/png"):
            out.append({"titulo": _limpio(p["title"]), "texto": m.get("ImageDescription", ""), "ancho": ii.get("width"),
                        "url": ii["thumburl"], "pagina": ii.get("descriptionurl"), "autor": m.get("Artist", "?"),
                        "licencia": m.get("LicenseShortName", "?")})
    return out


def buscar(nombre, slug="", ya=()):
    """Las cinco mejores que no estén en `ya` (páginas). Va de fuente en fuente hasta completarlas; la que falle o se
    agote no frena a las otras."""
    vistas = []
    for fuente in (lambda: _de_categoria(slug, nombre), lambda: _flickr(nombre), lambda: _openverse("%s cabin" % nombre),
                   lambda: _commons(generator="search", gsrnamespace=6, gsrlimit=40, gsrsearch='"%s" cabin' % nombre)):
        try:
            vistas += [f for f in fuente() if f["pagina"] not in ya]
        except (OSError, ValueError, KeyError, Agotado):
            continue
        if len(elegir(vistas, nombre)) >= CUANTAS:
            break
    return elegir(vistas, nombre)


def con_dibujo():
    """Las que ya tienen su patrón copiado en pintura.js: no hace falta buscarles fotos."""
    try:
        with open(os.path.join(RAIZ, "static", "vista", "pintura.js"), encoding="utf-8") as f:
            return set(re.findall(r"^  (\w+): \{ tipo:", f.read(), re.M))
    except OSError:
        return set()


def _hoja(carpeta, rutas):
    """Todas en una sola imagen, para revisarlas de un vistazo."""
    from PIL import Image
    h = Image.new("RGB", (640 * len(rutas), 430), "#111")
    for i, ruta in enumerate(rutas):
        with Image.open(ruta) as im:
            im = im.convert("RGB")
        im.thumbnail((640, 430))
        h.paste(im, (i * 640 + (640 - im.width) // 2, (430 - im.height) // 2))
    h.save(os.path.join(carpeta, "hoja.jpg"), quality=85)


def _fotos_de(carpeta):
    return sorted(os.path.join(carpeta, x) for x in os.listdir(carpeta)
                  if x.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and x != "hoja.jpg")


def bajar(x):
    """Completa la carpeta hasta cinco. Lo que ya hay (también las capturas del usuario) no se pisa."""
    carpeta = os.path.join(SALIDA, x["slug"])
    os.makedirs(carpeta, exist_ok=True)
    hay = len(_fotos_de(carpeta))
    if hay >= CUANTAS:
        return "ya estaba"
    creditos, ya = os.path.join(carpeta, "creditos.txt"), ""
    if os.path.isfile(creditos):
        with open(creditos, encoding="utf-8") as s:
            ya = s.read()
    nuevas, n = 0, 0
    for f in buscar(x["nombre"], x["slug"], set(ya.split())):
        if hay + nuevas >= CUANTAS:
            break
        try:
            b = _pide(f["url"])
        except (OSError, Agotado):
            continue
        n += 1
        while os.path.exists(os.path.join(carpeta, "%d.jpg" % n)):
            n += 1
        with open(os.path.join(carpeta, "%d.jpg" % n), "wb") as s:
            s.write(b)
        with open(creditos, "a", encoding="utf-8") as s:
            s.write("%d.jpg  %s  %s  %s\n" % (n, f["autor"], f["licencia"], f["pagina"]))
        nuevas += 1
        time.sleep(.4)
    todas = _fotos_de(carpeta)
    if not todas:
        return "sin fotos: mete ahí tus capturas"
    _hoja(carpeta, todas)
    return "%d fotos%s" % (len(todas), "" if nuevas else " (no hay más por ahora)")


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    lista = leer_arbol()
    os.makedirs(SALIDA, exist_ok=True)
    with open(os.path.join(SALIDA, "arbol.txt"), "w", encoding="utf-8") as f:
        f.write(texto_arbol(lista))
    print(texto_arbol([x for x in lista if x["nivel"] < 3]))
    if "--arbol" in args:
        return 0
    nombres = [a for a in args if not a.isdigit()]
    n = next((int(a) for a in args if a.isdigit()), 20)
    hechas = con_dibujo()
    quienes = [x for x in lista if x["slug"] in nombres] if nombres else [
        x for x in lista[:n] if not hechas & {x["slug"], x["slug"] + "_airlines", x["slug"] + "_air_lines"}]
    if not quienes:
        print("No conozco esas aerolíneas. Los nombres van como en el árbol, en minúscula y con guion bajo.")
        return 1
    mal = 0
    for i, x in enumerate(quienes, 1):
        try:
            r = bajar(x)
        except (OSError, ValueError) as e:
            r, mal = "no se pudo (%s)" % e, mal + 1
        print("%2d/%d  %-28s %s" % (i, len(quienes), x["nombre"][:28], r), flush=True)
    print("\nQuedaron en data\\fotos_cabina, una carpeta por aerolínea.")
    return 1 if mal == len(quienes) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
