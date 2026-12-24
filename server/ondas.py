"""
ondas.py — Radio y TV en vivo según por dónde vuela el avión (pantalla del asiento, lo pidió el usuario el 2026-12-24).

Las emisoras salen de Radio Browser, un directorio libre y abierto con las coordenadas de cada una. Radio Garden se ve más
bonito, pero no ofrece su lista a otros programas. Una emisora «llega» si está a la vista del avión: entre más alto, más
lejos se oye, como la FM de verdad. El audio va directo de la emisora al aparato; por este PC solo pasa la lista.
Los canales de TV son los que cada uno transmite en su propio YouTube. Las listas de internet tipo TV Garden traen muchas
señales sin permiso, bloqueadas por país o caídas.
"""

import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from server import pasaporte
from server.core import BASE_DIR
from server.geo import _haversine_nm

SERVIDORES = ("https://de1.api.radio-browser.info", "https://all.api.radio-browser.info")
CUANTAS, DURA_S, KM_MAX = 10, 6 * 3600, 450
_cache, _lock = {}, threading.Lock()

# (país, nombre, de dónde, canal sin UC, lat, lon). Comprobados uno por uno el 2026-12-24 en el reproductor que se incrusta:
# faltan muchos conocidos porque no se dejan ver por fuera de YouTube o no transmiten todo el día
CANALES = [
    ("CO", "Noticias Caracol", "Colombia", "2Xq2PK-got3Rtz9ZJ32hLQ", 4.7, -74.1), ("PE", "TVPerú Noticias", "Perú", "kZCoc42IipR1ucqJmIehsA", -12.0, -77.0),
    ("AR", "TN", "Argentina", "j6PcyLvpnIRT_2W_mwa9Aw", -34.6, -58.4), ("AR", "C5N", "Argentina", "Fgk2Q2mVO1BklRQhSv6p0w", -34.6, -58.4), ("AR", "A24", "Argentina", "R9120YBAqMfntqgRTKmkjQ", -34.6, -58.4),
    ("MX", "Imagen Televisión", "México", "l5JKSQsl-_WSU1rz7_BCJA", 19.4, -99.1), ("US", "NBC News NOW", "Estados Unidos", "eY0bbntWzzVIaj2z3QigXg", 40.7, -74.0), ("US", "Bloomberg", "Estados Unidos", "IALMKvObZNtJ6AmdCLP7Lg", 40.7, -74.0),
    ("CA", "CBC News", "Canadá", "uFFtHWoLl5fauMMD5Ww2jA", 43.7, -79.4), ("ES", "Canal 24 Horas", "RTVE · España", "7QZIf0dta-XPXsp9Hv4dTw", 40.4, -3.7),
    ("FR", "FRANCE 24", "Francia", "CCPCZNChQdGa9EkATeye4g", 48.9, 2.3), ("FR", "BFM TV", "Francia", "XwDLMDV86ldKoFVc_g8P0g", 48.9, 2.3), ("DE", "WELT", "Alemania", "ZMsvbAhhRblVGXmEXW8TSA", 52.5, 13.4),
    ("PL", "TVP Info", "Polonia", "zQZbOb86WvhOPoR7jgAfsA", 52.2, 21.0), ("TR", "TRT World", "Turquía", "7fWeaHhqgM4Ry-RMpM2YYw", 41.0, 29.0), ("TR", "NTV", "Turquía", "9TDTjbOjFB9jADmPhSAPsw", 41.0, 29.0),
    ("QA", "Al Jazeera", "Catar · English", "Nye-wNBqNL5ZzHSJj3l8Bg", 25.3, 51.5), ("SG", "CNA", "Singapur", "83jt4dlz1Gjl58fzQrrKZg", 1.3, 103.8), ("JP", "NHK World", "Japón", "SPEjw8F2nQDtmUKPFNF7_A", 35.7, 139.7), ("AU", "ABC News", "Australia", "VgO39Bk5sMo66-6o6Spn6Q", -33.9, 151.2)]
MUNDO = [("DE", "DW Español", "Deutsche Welle", "T4Jg8h03dD0iN3Pb5L0PMA"), ("FR", "euronews", "Español", "yoGb3SMlTlB8CLGVH4c8Rw"), ("DE", "DW News", "English", "knLrEdhRCp1aegoMqRaCZg")]
_DE_MUNDO = ("QA", "Al Jazeera", "English", "Nye-wNBqNL5ZzHSJj3l8Bg")


def _km(a, b, c, d):
    return _haversine_nm(a, b, c, d) * 1.852


def _bandera(pais):
    p = str(pais or "").lower()
    return p if re.fullmatch(r"[a-z]{2}", p) and os.path.exists(os.path.join(BASE_DIR, "static", "img", "banderas", p + ".svg")) else None


def alcance_km(alt_ft):
    """Hasta dónde se oye la FM: lo que alcanza a ver la antena (a 100 m del suelo) desde la altura del avión."""
    return min(KM_MAX, max(70.0, 4.12 * (math.sqrt(max(0.0, alt_ft or 0) * .3048) + 10)))


def tv(lat, lon):
    """Seis canales: hasta cuatro de por aquí, de cerca a lejos, y los demás que se ven en todas partes."""
    l = sorted((_km(lat, lon, c[4], c[5]), i) for i, c in enumerate(CANALES))
    r = [CANALES[i][:4] for d, i in l if d < 4200][:4]
    for c in MUNDO + [_DE_MUNDO] + [CANALES[i][:4] for _, i in l]:
        if len(r) < 6 and all(c[3] != q[3] for q in r):
            r.append(c)
    return [{"nombre": n, "de": de, "id": cual, "pais": p, "bandera": _bandera(p)} for p, n, de, cual in r]


def donde(ciudades, lat, lon):
    """La ciudad más cercana y a cuántos km queda. None si no hay lista de aeropuertos todavía."""
    m = min(ciudades, key=lambda a: _km(lat, lon, a["lat"], a["lon"]), default=None)
    return (m, _km(lat, lon, m["lat"], m["lon"])) if m else None


MAR_KM = 900


def hay_satelite(lat, km_tierra):
    """La antena mira a satélites sobre el ecuador: cerca de los polos quedan debajo del horizonte. Y la TV va en haces que
    apuntan a tierra: mar adentro se pierde (los aviones más nuevos sí la tienen; el usuario pidió el corte)."""
    return abs(lat) < 75 and km_tierra < MAR_KM


def _nombre(n):
    """Muchas llegan con la ficha entera: «Caracol Radio (Bogotá) - 100.9 FM / 810 AM - HJGL». En el botón cabe el nombre."""
    c = re.split(r"\s+[-–|/]\s+|\s*[(\[]", n)[0].strip(" -–|") or n
    c = c if len(c) > 2 else n
    return c if len(c) <= 30 else c[:29].rstrip() + "…"


def _limpiar(l, lat, lon):
    r, vistas = [], set()
    for s in l if isinstance(l, list) else []:
        try:
            u, n, a, b = str(s.get("url_resolved") or s.get("url") or ""), " ".join(str(s.get("name") or "").split()), float(s["geo_lat"]), float(s["geo_long"])
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        # La página va por https y no deja sonar lo que no lo es; Safari no toca OGG
        if not n or not u.startswith("https://") or s.get("hls") or str(s.get("codec")).upper() not in ("MP3", "AAC", "AAC+") or not (abs(a) <= 90 and abs(b) <= 180):
            continue
        k = re.sub(r"[^a-z0-9]", "", n.lower())[:14]
        if k in vistas:
            continue
        vistas.add(k)
        r.append({"id": str(s.get("stationuuid") or u), "titulo": _nombre(n), "url": u, "lat": round(a, 3), "lon": round(b, 3), "pais": s.get("countrycode") or "", "bandera": _bandera(s.get("countrycode")),
                  "que": ", ".join(t.strip() for t in str(s.get("tags") or "").split(",")[:2] if t.strip())[:40], "lugar": re.sub(r"^(Distrito Capital|Departamento|Provincia|Province|State) (de |of )?", "", str(s.get("state") or s.get("country") or ""))[:26]})
    return r


def _pedir(lat, lon, km):
    q = urllib.parse.urlencode({"geo_lat": lat, "geo_long": lon, "geo_distance": int(km * 1000), "hidebroken": "true", "is_https": "true", "order": "clickcount", "reverse": "true", "limit": 120})
    for s in SERVIDORES:
        try:
            with urllib.request.urlopen(urllib.request.Request(s + "/json/stations/search?" + q, headers={"User-Agent": "msfs-live-tracker"}), timeout=8) as r:
                return json.loads(r.read(3000000).decode("utf-8", "replace"))
        except (OSError, ValueError):
            continue
    return None


def radios(lat, lon, alt_ft):
    """Las emisoras que llegan hasta el avión, primero las de más cerca entre las más oídas. None: sin conexión.
    Se pide por cuadros de medio grado y se guarda: en un vuelo entero son pocas consultas."""
    la, lo, al = round(lat * 2) / 2, round(lon * 2) / 2, alcance_km(alt_ft)
    pide = min((k for k in (120, 250, KM_MAX + 50) if k >= al + 40), default=KM_MAX + 50)
    k = (la, lo, pide)
    with _lock:
        g = _cache.get(k)
    if not g or time.monotonic() - g[0] > DURA_S:
        l = _pedir(la, lo, pide)
        if l is None:
            return None
        g = (time.monotonic(), _limpiar(l, la, lo))
        with _lock:
            _cache[k] = g
            while len(_cache) > 80:
                _cache.pop(next(iter(_cache)))
    r = [dict(s, km=round(_km(lat, lon, s["lat"], s["lon"]))) for s in g[1]]
    r = [s for s in r if s["km"] <= al]
    # Lo que se oye por aquí, no solo lo más famoso de la capital: el puesto pesa y la distancia también
    return [s for _, s in sorted(((i + s["km"] / al * 25, s) for i, s in enumerate(r)), key=lambda q: q[0])][:CUANTAS]


def todo(ciudades, lat, lon, alt_ft):
    d = donde(ciudades, lat, lon)
    c, km = d if d else (None, 0)
    # Mar adentro no se oye nada: las que el directorio pone ahí tienen mal su ubicación
    r = radios(lat, lon, alt_ft) if km < MAR_KM else []
    return {"ok": True, "ciudad": pasaporte.ciudad(c) if c and km < 250 else None, "satelite": hay_satelite(lat, km), "alcance": round(alcance_km(alt_ft)), "tv": tv(lat, lon), "radios": r}
