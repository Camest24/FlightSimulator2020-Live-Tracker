"""METAR real y su traducción al español, para el modo aerolínea (pedido del usuario el
2026-12-21: quiere aprender a leerlo). Se pide solo cuando se abre el icono METAR, nunca en
segundo plano: el clima que se consultaba cada 2 minutos y nadie miraba se sacó el
2026-12-02 (tests/test_limpieza_pendiente.py) y esto no vuelve a eso.

Fuente: el servicio público del clima de aviación de EE. UU. (aviationweather.gov), sin
cuenta ni clave. Se le manda solo el código del aeropuerto o una zona alrededor del avión.
El clima del simulador no sale como METAR, así que este es el clima real.
"""

import json
import math
import re
import threading
import time
import urllib.parse
import urllib.request

URL = "https://aviationweather.gov/api/data/metar"
CACHE_S = 300            # un METAR se publica cada 30-60 min: 5 min de caché sobra
_cache = {}
_cache_lock = threading.Lock()


# ----------------------------------------------------------------------------
# Pedidos (con caché)
# ----------------------------------------------------------------------------
def _pedir(params):
    clave = tuple(sorted(params.items()))
    ahora = time.time()
    with _cache_lock:
        hit = _cache.get(clave)
        if hit and ahora - hit[0] < CACHE_S:
            return hit[1]
    url = URL + "?" + urllib.parse.urlencode(dict(params, format="json"))
    req = urllib.request.Request(url, headers={"User-Agent": "MSFS-Live-Tracker"})
    with urllib.request.urlopen(req, timeout=8) as r:
        cuerpo = r.read().decode("utf-8", "replace").strip()
    datos = json.loads(cuerpo) if cuerpo else []
    if not isinstance(datos, list):
        datos = []
    with _cache_lock:
        _cache[clave] = (ahora, datos)
    return datos


def _dist_nm(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 3440.065 * 2 * math.asin(math.sqrt(min(1.0, a)))


def _respuesta(m, lat=None, lon=None):
    raw = (m.get("rawOb") or "").strip()
    obs = m.get("obsTime")
    res = {"ok": True, "icao": m.get("icaoId"), "nombre": m.get("name") or "", "raw": raw,
           "hace_min": int((time.time() - obs) / 60) if isinstance(obs, (int, float)) else None,
           "partes": decodificar(raw)}
    if lat is not None and m.get("lat") is not None:
        res["dist_nm"] = round(_dist_nm(lat, lon, m["lat"], m["lon"]))
    return res


def por_icao(icao):
    icao = (icao or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,4}", icao):
        return {"ok": False, "motivo": "Código de aeropuerto inválido."}
    try:
        datos = _pedir({"ids": icao})
    except Exception:
        return {"ok": False, "motivo": "Sin conexión con el servicio del METAR."}
    if not datos:
        return {"ok": False, "motivo": icao + " no publica METAR."}
    return _respuesta(datos[0])


def observacion(lat, lon):
    """Lo crudo del METAR más cercano, para el cielo de la vista de pasajero (server/cielo.py): {raw, elev_ft} o None."""
    m = _cerca(lat, lon)
    return {"raw": m["rawOb"], "elev_ft": (m.get("elev") or 0) * 3.28084, "pos": (m["lat"], m["lon"])} if isinstance(m, dict) else None


def cercano(lat, lon):
    """El METAR más cercano al punto: busca en una zona chica y la agranda si no hay nada."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"ok": False, "motivo": "Sin posición del avión."}
    if not (math.isfinite(lat) and math.isfinite(lon)) or (abs(lat) < 0.5 and abs(lon) < 0.5):
        return {"ok": False, "motivo": "Sin posición del avión."}
    m = _cerca(lat, lon)
    return _respuesta(m, lat, lon) if isinstance(m, dict) else {"ok": False, "motivo": m}


def _cerca(lat, lon):
    """El METAR (dict) más cercano, o el motivo (texto) por el que no hay."""
    # Redondeado a 0,25° para que la caché sirva mientras el avión se mueve un poco
    la, lo = round(lat * 4) / 4, round(lon * 4) / 4
    for r in (1.0, 3.0):
        try:
            datos = _pedir({"bbox": "%.2f,%.2f,%.2f,%.2f" % (la - r, lo - r, la + r, lo + r)})
        except Exception:
            return "Sin conexión con el servicio del METAR."
        datos = [m for m in datos if m.get("lat") is not None and m.get("rawOb")]
        if datos:
            return min(datos, key=lambda m: _dist_nm(lat, lon, m["lat"], m["lon"]))
    return "No hay aeropuertos con METAR cerca."


# ----------------------------------------------------------------------------
# Traducción: cada pedacito del código con su explicación
# ----------------------------------------------------------------------------
PUNTOS = ["norte", "nor-noreste", "noreste", "este-noreste", "este", "este-sureste", "sureste",
          "sur-sureste", "sur", "sur-suroeste", "suroeste", "oeste-suroeste", "oeste",
          "oeste-noroeste", "noroeste", "nor-noroeste"]
NUBES = {"FEW": "Pocas nubes (1 a 2 octavos del cielo)", "SCT": "Nubes dispersas (3 a 4 octavos)",
         "BKN": "Nubosidad abundante (5 a 7 octavos)", "OVC": "Cielo cubierto (8 octavos)"}
INTENSIDAD = {"-": "débil", "+": "fuerte"}
DESCRIPTOR = {"MI": "bajo", "BC": "en bancos", "PR": "parcial", "DR": "levantado por el viento",
              "BL": "soplado por el viento", "SH": "en chubascos", "TS": "con tormenta eléctrica",
              "FZ": "engelante (se congela al tocar)"}
FENOMENO = {"DZ": "llovizna", "RA": "lluvia", "SN": "nieve", "SG": "cinarra", "IC": "cristales de hielo",
            "PL": "hielo granulado", "GR": "granizo", "GS": "granizo pequeño", "UP": "precipitación desconocida",
            "BR": "neblina", "FG": "niebla", "FU": "humo", "VA": "ceniza volcánica", "DU": "polvo",
            "SA": "arena", "HZ": "bruma", "PY": "rocío", "PO": "remolinos de polvo", "SQ": "turbonada",
            "FC": "nube embudo (tornado o tromba)", "SS": "tormenta de arena", "DS": "tormenta de polvo"}
RE_TIEMPO = re.compile(r"^(-|\+|VC)?(MI|BC|PR|DR|BL|SH|TS|FZ)?((?:DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS)+)?$")


def _punto(grados):
    return PUNTOS[int((grados % 360) / 22.5 + 0.5) % 16]


def _miles(n):
    return "{:,}".format(int(n)).replace(",", ".")


def _tiempo(tok):
    m = RE_TIEMPO.match(tok)
    if not m or not (m.group(2) or m.group(3)):
        return None
    pre, desc, fen = m.groups()
    if desc == "TS" and not fen:
        txt = "Tormenta eléctrica"
    else:
        nombres = [FENOMENO[fen[i:i + 2]] for i in range(0, len(fen or ""), 2)]
        txt = " y ".join(nombres) or "fenómeno"
        if desc:
            txt += " " + DESCRIPTOR[desc]
        txt = txt[0].upper() + txt[1:]
    if pre in INTENSIDAD:
        txt += " (" + INTENSIDAD[pre] + ")"
    elif pre == "VC":
        txt += " en las cercanías (no sobre el aeropuerto)"
    return txt


def _uno(tok, sig, estado):
    """Explica un pedacito. Devuelve (texto, cuántos tokens consumió) o (None, 1)."""
    if estado["rmk"]:
        return None, 1
    if tok in ("METAR", "SPECI"):
        return ("Informe de rutina del aeropuerto" if tok == "METAR"
                else "Informe especial: el tiempo cambió de golpe"), 1
    if estado["i"] == 1 and re.fullmatch(r"[A-Z][A-Z0-9]{3}", tok):
        return "Aeropuerto que informa", 1
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})Z", tok)
    if m:
        return "Día %d a las %s:%s UTC (la hora Z)" % (int(m.group(1)), m.group(2), m.group(3)), 1
    if tok == "AUTO":
        return "Hecho por una estación automática, sin observador", 1
    if tok == "COR":
        return "Corrección de un informe anterior", 1
    if tok == "NIL":
        return "Informe vacío", 1
    m = re.fullmatch(r"(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?(KT|MPS)", tok)
    if m:
        dirc, vel, raf, uni = m.groups()
        v, u = int(vel), "nudos" if uni == "KT" else "m/s"
        if v == 0 and dirc != "VRB":
            return "Viento en calma", 1
        txt = ("Viento de dirección variable" if dirc == "VRB"
               else "Viento del %s (%s°)" % (_punto(int(dirc)), dirc)) + " a %d %s" % (v, u)
        if raf:
            txt += ", con ráfagas de %d" % int(raf)
        return txt, 1
    m = re.fullmatch(r"(\d{3})V(\d{3})", tok)
    if m:
        return "La dirección del viento cambia entre %s° y %s°" % m.groups(), 1
    if tok == "CAVOK":
        return "CAVOK: visibilidad de 10 km o más, sin nubes que importen y sin mal tiempo", 1
    if re.fullmatch(r"\d{4}", tok) and not estado["vis"]:
        estado["vis"] = True
        v = int(tok)
        return ("Visibilidad de 10 km o más" if v == 9999
                else "Visibilidad de %s m" % _miles(v)), 1
    m = re.fullmatch(r"(\d{4})(N|NE|E|SE|S|SW|W|NW)", tok)
    if m:
        return "Visibilidad mínima de %s m hacia el %s" % (_miles(int(m.group(1))), m.group(2)), 1
    # Visibilidad en millas (EE. UU.): "10SM", "1/2SM", o "1 1/2SM" en dos pedazos
    if re.fullmatch(r"\d+", tok) and sig and re.fullmatch(r"\d/\dSM", sig):
        a, b = sig[:-2].split("/")
        return "Visibilidad de %s millas" % ("%g" % (int(tok) + int(a) / int(b))), 2
    m = re.fullmatch(r"(M|P)?(\d+)(?:/(\d))?SM", tok)
    if m:
        n = int(m.group(2)) / int(m.group(3)) if m.group(3) else int(m.group(2))
        pre = "menos de " if m.group(1) == "M" else "más de " if m.group(1) == "P" else ""
        estado["vis"] = True
        return "Visibilidad de %s%g millas" % (pre, n), 1
    m = re.fullmatch(r"R(\d{2}[LCR]?)/([PM])?(\d{4})(?:V(\d{4}))?(?:FT)?[UDN]?", tok)
    if m:
        return "Alcance visual en la pista %s: %s m" % (m.group(1), int(m.group(3))), 1
    m = re.fullmatch(r"(FEW|SCT|BKN|OVC)(\d{3})(CB|TCU)?", tok)
    if m:
        txt = "%s a %s ft sobre el aeropuerto" % (NUBES[m.group(1)], _miles(int(m.group(2)) * 100))
        if m.group(3) == "CB":
            txt += ", de tormenta (cumulonimbos)"
        elif m.group(3) == "TCU":
            txt += ", de gran desarrollo (cúmulos altos)"
        return txt, 1
    m = re.fullmatch(r"VV(\d{3}|///)", tok)
    if m:
        return ("Cielo oculto (niebla o similar); se ve hacia arriba hasta %s ft" % _miles(int(m.group(1)) * 100)
                if m.group(1) != "///" else "Cielo oculto"), 1
    if tok in ("NSC", "NCD", "SKC", "CLR"):
        return {"NSC": "Sin nubes importantes", "NCD": "La estación no detecta nubes",
                "SKC": "Cielo despejado", "CLR": "Sin nubes por debajo de 12.000 ft"}[tok], 1
    m = re.fullmatch(r"(M?\d{2})/(M?\d{2})?", tok)
    if m:
        t = lambda s: int(s.replace("M", "-"))
        txt = "Temperatura %d °C" % t(m.group(1))
        if m.group(2):
            txt += ", punto de rocío %d °C" % t(m.group(2))
            if t(m.group(1)) - t(m.group(2)) <= 2:
                txt += " (muy juntos: puede haber niebla o nubes bajas)"
        return txt, 1
    m = re.fullmatch(r"Q(\d{4})", tok)
    if m:
        return "Presión (QNH) de %d hPa: es lo que pones en el altímetro" % int(m.group(1)), 1
    m = re.fullmatch(r"A(\d{4})", tok)
    if m:
        return "Presión (altímetro) de %s inHg: es lo que pones en el altímetro" % (m.group(1)[:2] + "." + m.group(1)[2:]), 1
    if tok == "NOSIG":
        return "Sin cambios importantes en las próximas 2 horas", 1
    if tok in ("BECMG", "TEMPO"):
        return ("Lo que sigue: cambio que se espera" if tok == "BECMG"
                else "Lo que sigue: cambio por ratos"), 1
    if tok == "RMK":
        estado["rmk"] = True
        return "Observaciones locales (lo que sigue es en clave del país)", 1
    m = re.fullmatch(r"WS(R\d{2}[LCR]?|ALL RWY)?", tok)
    if m:
        return "Cizalladura del viento (cambio brusco de viento) cerca de la pista", 1
    if tok.startswith("RE") and _tiempo(tok[2:]):
        return "Hace poco hubo: " + _tiempo(tok[2:]).lower(), 1
    t = _tiempo(tok)
    if t:
        return t, 1
    return None, 1


def decodificar(raw):
    """[{t: pedacito, d: explicación o None}] en el orden del METAR."""
    toks = (raw or "").split()
    partes, i = [], 0
    estado = {"rmk": False, "vis": False, "i": 0}
    while i < len(toks):
        estado["i"] = i if toks[0] in ("METAR", "SPECI") else i + 1
        tok = toks[i]
        d, n = _uno(tok, toks[i + 1] if i + 1 < len(toks) else None, estado)
        partes.append({"t": " ".join(toks[i:i + n]), "d": d})
        i += n
    return partes
