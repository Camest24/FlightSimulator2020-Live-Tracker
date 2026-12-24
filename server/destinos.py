"""
destinos.py — Fotos reales del destino, para la revista del bolsillo y la pantalla del asiento.

Salen de Wikimedia Commons (fotos libres): se busca la ciudad en Wikipedia, se comprueba por coordenadas
que sea esa y no otra con el mismo nombre, y se toman su foto principal, la de Wikidata y la panorámica de
Wikivoyage. Cada una se muestra con su autor y su licencia, que es la condición para usarlas.

Se piden una sola vez por aeropuerto y quedan en `CARPETA` (data/destinos). Sin internet no hay foto y la
vista pone su dibujo: nunca se muestra la foto de otro sitio.
"""

import html
import io
import json
import os
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

from PIL import Image

from server.core import DATA_DIR
from server.geo import _haversine_nm

CARPETA = os.path.join(DATA_DIR, "destinos")
AGENTE = {"User-Agent": "msfs-live-tracker"}
LEJOS_NM = 60                   # más lejos del aeropuerto que esto, es otra ciudad con el mismo nombre
NO_SIRVE = re.compile(r"collage|montage|montaje|flag|bandera|escudo|coat|mapa?[_ .]|locat|logo|seal|satell|sentinel|landsat|from space|\bISS\b|\bESA\b|\.svg|\.png|\.gif|\.tif", re.I)
REINTENTO_S = 600
REINTENTO_429_S = 45            # Wikimedia pidió esperar: suele soltar en menos de un minuto
PAUSA_S = 1.2                   # entre pedido y pedido: una ráfaga la contesta con 429
_candado = threading.Lock()
_fallo = {}                     # icao -> hasta cuándo no se vuelve a probar
_ultimo = [0.0]


def _pedir(url):
    espera = _ultimo[0] + PAUSA_S - time.monotonic()
    if espera > 0:
        time.sleep(espera)
    _ultimo[0] = time.monotonic()
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=12) as r:
        return r.read()


def _api(sitio, **k):
    k.update(format="json", formatversion=2)
    return json.loads(_pedir("https://%s/w/api.php?%s" % (sitio, urllib.parse.urlencode(k))))


def _llano(t):
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def elegir_pagina(paginas, ciudad, pos):
    """La página de Wikipedia de esa ciudad: cerca del aeropuerto, y si se puede con ese mismo nombre."""
    buenas = []
    for p in paginas:
        c = (p.get("coordinates") or [None])[0]
        if not c or _haversine_nm(pos[0], pos[1], c["lat"], c["lon"]) > LEJOS_NM:
            continue
        t = re.split(r"[(,]", _llano(p["title"]))[0].strip()
        n = _llano(ciudad)
        buenas.append((0 if t == n else 1 if t.startswith(n) else 2, p.get("index", 99), p))
    return min(buenas, key=lambda x: x[:2])[2] if buenas else None


def _texto(v):
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", (v or {}).get("value") or ""))).strip()
    return t[:60]


def _oscura(datos):
    """¿Es casi toda negra? De noche, en papel, no se ve nada: que no sea la portada si hay otra."""
    try:
        return sum(Image.open(io.BytesIO(datos)).convert("L").resize((16, 16)).tobytes()) / 256 < 60
    except Exception:
        return True


def buscar(ciudad, pos):
    """[{url, autor, licencia, ancha}] de esa ciudad, hasta tres. Lista vacía si no hay ninguna que sirva."""
    r = _api("es.wikipedia.org", action="query", generator="search", gsrsearch=ciudad, gsrlimit=6,
             prop="coordinates|pageprops|pageimages", piprop="name", ppprop="wikibase_item")
    p = elegir_pagina((r.get("query") or {}).get("pages") or [], ciudad, pos)
    if not p:
        return []
    nombres = []
    q = (p.get("pageprops") or {}).get("wikibase_item")
    if q:
        e = _api("www.wikidata.org", action="wbgetentities", ids=q, props="claims")["entities"][q].get("claims", {})
        for prop in ("P18", "P948"):            # la foto y la panorámica de Wikivoyage
            nombres += [c["mainsnak"].get("datavalue", {}).get("value") for c in e.get(prop, [])[:2]]
    nombres.insert(1, p.get("pageimage"))       # la de Wikidata primero: la de Wikipedia a veces es un solo edificio
    limpios = []
    for n in nombres:
        n = (n or "").replace("_", " ")
        if n and not NO_SIRVE.search(n) and n not in limpios:
            limpios.append(n)
    if not limpios:
        return []
    r = _api("commons.wikimedia.org", action="query", titles="|".join("File:" + n for n in limpios[:5]),
             prop="imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=1280,
             iiextmetadatafilter="Artist|LicenseShortName")
    por_nombre = {x["title"].split(":", 1)[1]: (x.get("imageinfo") or [None])[0]
                  for x in (r.get("query") or {}).get("pages") or []}
    fotos = []
    for n in limpios:
        i = por_nombre.get(n)
        if not i or i.get("mime") != "image/jpeg" or i.get("width", 0) < 900:
            continue
        m = i.get("extmetadata") or {}
        fotos.append({"url": i.get("thumburl") or i["url"], "autor": _texto(m.get("Artist")) or "Wikimedia Commons",
                      "licencia": _texto(m.get("LicenseShortName")), "ancha": i["width"] > i["height"] * 2.4})
    return fotos[:3]


def fotos(icao, ciudad, pos):
    """[{autor, licencia, ancha}] de las fotos guardadas de ese aeropuerto; la primera vez las baja."""
    if not re.fullmatch(r"[A-Z0-9]{3,4}", icao or "") or not ciudad:
        return []
    ficha = os.path.join(CARPETA, icao + ".json")
    lista = _guardadas(ficha)               # sin candado: mientras baja una ciudad se pueden ver las otras
    if lista:
        return lista
    with _candado:
        lista = _guardadas(ficha)
        if lista or time.monotonic() < _fallo.get(icao, 0):
            return lista
        try:
            lista, bajadas = [], []
            for x in buscar(ciudad, pos):
                datos = _pedir(x.pop("url"))
                if datos[:2] == b"\xff\xd8":
                    bajadas.append((_oscura(datos), x, datos))
            for _, x, datos in sorted(bajadas, key=lambda b: b[0]):     # las de noche, al final
                os.makedirs(CARPETA, exist_ok=True)
                with open(os.path.join(CARPETA, "%s-%d.jpg" % (icao, len(lista))), "wb") as f:
                    f.write(datos)
                lista.append(x)
            if lista:
                with open(ficha, "w", encoding="utf-8") as f:
                    json.dump(lista, f, ensure_ascii=False)
            else:                            # un «no hay» no se guarda: dejaba a la ciudad sin foto para siempre
                _fallo[icao] = time.monotonic() + REINTENTO_S
            return lista
        except Exception as e:               # sin internet o Wikimedia pidió esperar: más tarde se prueba otra vez
            _fallo[icao] = time.monotonic() + (REINTENTO_429_S if getattr(e, "code", None) == 429 else REINTENTO_S)
            return []


def _guardadas(ficha):
    try:
        with open(ficha, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


_pedidas = {}


def adelantar(aeropuertos):
    """Baja desde ya las fotos de los tramos que siguen: [(icao, ciudad, pos)]. Así en el transbordo ya están."""
    ya = time.monotonic()
    # La página pregunta seguido: un sitio sin fotos o sin internet se vuelve a intentar a los diez minutos, no cada vez
    faltan = [a for a in aeropuertos if ya - _pedidas.get(a[0], -1e9) > REINTENTO_S and not _guardadas(os.path.join(CARPETA, a[0] + ".json"))]
    for a in faltan:
        _pedidas[a[0]] = ya
    if faltan:
        threading.Thread(target=lambda: [fotos(*a) for a in faltan], daemon=True).start()
