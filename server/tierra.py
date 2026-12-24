"""El aeropuerto por tierra: qué puerta te toca, por dónde ruedas y en qué frecuencia hablas.

Todo sale de lo que trae tu juego (server/lnm.py): sin la base de Little Navmap no hay nada, y nada se
inventa. La puerta de llegada la escoge la app entre las que de verdad existen y le caben al avión; el
juego no sabe de esa asignación, así que su ATC puede mandarte a otra.
"""
import heapq
import json
import math
import os
import random
import re

from . import flota, lnm, relieve
from .geo import _bearing, _haversine_nm

_M = 1852.0
# Media envergadura en pies: el mismo dato que MSFS guarda en cada puesto (su radio)
_MEDIA = {"turbohelice": 45, "regional": 48, "narrowbody": 59, "widebody": 99}
_MEDIA_TIPO = {"A359": 107, "A35K": 107, "B77W": 107, "B77L": 107, "B772": 100, "B744": 107, "B748": 113, "A388": 131, "B752": 63}
_RADIO = [("ATIS", "ATIS"), ("C", "Autorización"), ("G", "Tierra"), ("T", "Torre"), ("D", "Salida"), ("A", "Aproximación")]
_memo = {}
_oficial = {}


def _datos(icao):
    m = lnm.marca()
    if m is None:
        return None
    if _memo.get("marca") != m or len(_memo) > 12:
        _memo.clear()
        _memo["marca"] = m
    if icao not in _memo:
        _memo[icao] = lnm.por_tierra(icao)
    return _memo[icao]


def _oficiales():
    """Las que ya se copiaron de cartas oficiales recientes, en el mismo formato de lnm.seguridad."""
    if not _oficial:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "msa_oficial.json"), encoding="utf-8") as f:
            todo = json.load(f)
            for icao, a in todo.items():
                if not icao.startswith("_"):
                    _oficial[icao] = dict(a, anio=todo["_anio"], msa=[dict({k: c[k] for k in ("de", "lat", "lon", "nm")}, sectores=sorted(
                        (dict({"de": (x[0] + 180 + c["var"]) % 360, "ft": x[1]}, **({"anillos": x[2]} if len(x) > 2 else {})) for x in c["sectores"]), key=lambda x: x["de"])) for c in a["msa"]])
    return _oficial


def _con_minimas(icao, s):
    """Escoge de dónde sale la altura mínima: la carta oficial reciente, la base (2018) o, sin ninguna, la
    cuenta con las montañas. Siempre se dice cuál es, y cuánto mide el cerro más alto de cada sector."""
    s = dict(s)
    of = _oficiales().get(icao)
    if of:
        s.update(msa=of["msa"], msa_dato="Carta oficial vigente en %d" % of["anio"], msa_dicho="Es de la carta oficial, vigente en %d" % of["anio"], msa_corto=str(of["anio"]))
    elif s["msa"]:
        s.update(msa_dato="Dato " + _de_anio(s), msa_dicho="Es dato " + _de_anio(s), msa_corto=str(s["anio"] or "sin fecha"))
    else:
        s["msa"] = [{"de": "", "lat": s["lat"], "lon": s["lon"], "nm": 25.0, "sectores": [{"de": float(d)} for d in (0, 90, 180, 270)]}]
        s.update(msa_dato="Calculada con las montañas, no es de una carta",
                 msa_dicho="La calculé con las montañas, no es de una carta", msa_corto="calculada")
    rel, s["calculando"] = relieve.de(s["msa"])
    s["msa"] = [dict(c, sectores=[dict({"ft": (r or {}).get("ft")}, **x, **({"cerro": r["cerro"]} if r else {}))
                                  for x, r in zip(c["sectores"], rs or [None] * len(c["sectores"]))]) for c, rs in zip(s["msa"], rel)]
    s["msa"] = [c for c in s["msa"] if all(x["ft"] for x in c["sectores"])]
    return s


def seguridad(icao):
    """Alturas mínimas y esperas (lnm.seguridad), leídas una sola vez."""
    if not _datos(icao):
        return None
    k = "seguridad " + icao
    if k not in _memo:
        _memo[k] = lnm.seguridad(icao)
    return _con_minimas(icao, _memo[k]) if _memo[k] else None        # el relieve puede llegar después


def minima(s, lat, lon, pista=None):
    """La altura mínima del sector donde está ese punto, o None."""
    return (_sector(s, lat, lon, pista) or {}).get("ft")


def _sector(s, lat, lon, pista=None):
    """El sector donde está ese punto, o None. Con varios círculos: el de tu pista si lo
    hay; si no, los del aeropuerto, y de esos el más alto."""
    cs = (s or {}).get("msa") or []
    de_pista = lambda c: re.match(r"^\d\d[LCR]?$", c["de"])
    cs = [c for c in cs if pista and c["de"] == pista] or [c for c in cs if not de_pista(c)] or cs
    out = None
    for c in cs:
        nm = _haversine_nm(c["lat"], c["lon"], lat, lon)
        if nm <= c["nm"]:
            b = _bearing(c["lat"], c["lon"], lat, lon) % 360
            x = ([x for x in c["sectores"] if x["de"] <= b] or c["sectores"])[-1]
            for hasta, ft in x.get("anillos", ()):       # cerca del centro la carta deja bajar más; ese cerro queda más lejos
                if nm <= hasta:
                    x = {"de": x["de"], "ft": ft}
                    break
            out = x if not out or x["ft"] > out["ft"] else out
    return out


def entrada(e, rumbo):
    """Cómo se entra a una espera llegando al punto con ese rumbo (cierto): directa, paralela o en gota."""
    d = (e["cierto"] + 180 - rumbo + 180) % 360 - 180        # dónde queda la pierna de alejamiento
    d = d if e["giro"] == "R" else -d
    return "gota" if 0 <= d <= 70 else "paralela" if -110 <= d < 0 else "directa"


def _m(a, b):
    return _haversine_nm(a[0], a[1], b[0], b[1]) * _M


def nombre_puesto(nombre, numero, sufijo=None, tipo=""):
    """GC y 3 son la puerta C3; una puerta sin letra, solo el número; lo demás, un parqueo."""
    n = "%s%s" % (numero if numero else "", sufijo or "")
    if re.match(r"^G[A-Z]?$", nombre or ""):
        return ("Puerta %s%s" % (nombre[1:], n)).strip()
    return ("%s %s" % ("Puerta" if (tipo or "").startswith("G") and nombre in (None, "", "NONE") else "Parqueo", n)).strip()


def _puestos(d):
    return [{"tipo": t or "", "nombre": nombre_puesto(n, num, suf, t), "aerolineas": a or "", "radio": r or 0, "sitio": (la, lo)}
            for t, n, num, suf, a, r, la, lo, _h in d["puestos"]]


def puerta(icao, tipo, carga=False, semilla=""):
    """Un puesto que existe y donde cabe el avión, siempre el mismo para el mismo vuelo. None si no hay."""
    d = _datos(icao)
    if not d:
        return None
    media = _MEDIA_TIPO.get(tipo) or _MEDIA.get((flota.TIPOS.get(tipo) or {}).get("categoria"), 59)
    caben = [p for p in _puestos(d) if p["radio"] >= media and p["tipo"] != "FUEL" and not p["tipo"].startswith("RM")]
    de = [p for p in caben if (p["tipo"] == "RC" if carga else p["tipo"].startswith("G"))] \
        or [p for p in caben if p["tipo"].startswith("RC" if carga else "RGA")] or caben
    # Un A320 no se queda con la puerta de un 777 si hay de su tamaño
    justas = [p for p in de if p["radio"] < media * 1.4] or de
    return random.Random("%s|%s" % (icao, semilla)).choice(sorted(justas, key=lambda p: (p["nombre"], p["sitio"]))) if justas else None


def donde_esta(icao, lat, lon):
    """El puesto en que está parado el avión, o None."""
    d = _datos(icao)
    cerca = min(((_m((lat, lon), p["sitio"]), i, p) for i, p in enumerate(_puestos(d))), default=None) if d else None
    return cerca[2] if cerca and cerca[0] < 45 else None


def estacionado(icao, lat, lon):
    """¿Está parado en un puesto de verdad? Con la medida de cada uno (su radio, en pies): a 45 metros, como
    `donde_esta`, esperar en la calle de al lado también contaba."""
    d = _datos(icao)
    return any(_m((lat, lon), p["sitio"]) <= max(15.0, p["radio"] * 0.3048 * 0.9) for p in _puestos(d)) if d else False


def radio(icao):
    """[{que, frec}] en el orden en que se usan al salir."""
    d = _datos(icao)
    out = []
    for tipo, titulo in _RADIO if d else ():
        fs = []
        for t, _n, f in d["radio"]:
            f = "%.3f" % (f / 1e6) if f else None
            if t == tipo and f and f not in fs:
                fs.append(f)
        if fs:
            out.append({"que": titulo, "frec": [f[:-1] if f.endswith("0") else f for f in fs]})
    return out


def _grafo(d):
    g, sitio = {}, {}
    k = lambda la, lo: (round(la, 6), round(lo, 6))
    for tipo, nombre, t1, la1, lo1, t2, la2, lo2 in d["calles"]:
        if tipo in ("C", "V"):               # cerradas y de carros
            continue
        a, b = k(la1, lo1), k(la2, lo2)
        m = _m(a, b)
        if a == b:
            continue
        # Por la pista solo si no hay más remedio; por las calles sin nombre, un poco menos que por las otras
        costo = m * (5 if tipo == "R" else 1 if nombre else 1.15)
        for x, y in ((a, b), (b, a)):
            g.setdefault(x, []).append((y, costo, m, nombre))
        for n, t in ((a, t1), (b, t2)):
            sitio[n] = "espera" if (t or "").startswith(("H", "IH")) or sitio.get(n) == "espera" else "puesto" if t == "P" else "calle"
    return g, sitio


def rodaje(icao, desde, puesto=None, pista=None):
    """De donde está el avión hasta su puesto, o hasta la espera de la pista. {calles, puntos, metros} o None."""
    d = _datos(icao)
    if not d or not d["calles"]:
        return None
    g, sitio = _grafo(d)
    cerca = lambda p, ns: min(((_m(p, n), n) for n in ns), default=(1e9, None))
    dm, inicio = cerca(desde, g)
    if inicio is None or dm > 250:
        return None                       # lejos de toda calle: no se sabe por dónde anda
    if puesto:
        lejos, fin = cerca(puesto["sitio"], g)
        fines = {fin: 0.0} if lejos < 60 else {}
    else:
        igual = lambda n: n.lstrip("0")
        cab = next((c for n, c in d["cabeceras"].items() if igual(n) == igual(pista or "")), None)
        if not cab:
            return None
        # La espera más cercana a la cabecera: desde más adelante se perdería pista
        fines = {n: _m(cab, n) for n, t in sitio.items() if t == "espera" and _m(cab, n) < 500}
        if not fines:
            lejos, fin = cerca(cab, [n for n, t in sitio.items() if t == "calle"])
            fines = {fin: 0.0} if lejos < 400 else {}
    if not fines:
        return None
    costo, de, cola, ya = {inicio: 0.0}, {}, [(0.0, inicio)], set()
    while cola:
        c, n = heapq.heappop(cola)
        if n in ya:
            continue
        ya.add(n)
        for v, cv, m, nombre in g[n]:
            if c + cv < costo.get(v, math.inf):
                costo[v], de[v] = c + cv, (n, m, nombre)
                heapq.heappush(cola, (c + cv, v))
    ok = [(fines[f] * 4 + costo[f], f) for f in fines if f in ya]
    if not ok:
        return None
    n = min(ok)[1]
    camino, tramos = [n], []
    while n != inicio:
        n, m, nombre = de[n]
        camino.append(n)
        tramos.append((nombre, m))
    camino.reverse()
    tramos.reverse()
    return {"calles": _calles(tramos), "metros": round(sum(m for _n, m in tramos)),
            "puntos": [[round(a, 6), round(b, 6)] for a, b in camino] + ([list(puesto["sitio"])] if puesto else [])}


def _calles(tramos):
    """A, A1, A… como lo diría tierra: los pedacitos de cruce entre dos calles no se nombran."""
    junto = []
    for n, m in tramos:
        if not n:
            continue
        if junto and junto[-1][0] == n:
            junto[-1][1] += m
        else:
            junto.append([n, m])
    out = []
    for i, (n, m) in enumerate(junto):
        if m < 30 and 0 < i < len(junto) - 1:
            continue
        if not out or out[-1] != n:
            out.append(n)
    return out


def frustrada(icao, aprox):
    """Lo que manda la carta de esa aproximación si te vas al aire. "" si no se sabe."""
    for x in (lnm.procedimientos(icao) or {}).get("aproximaciones", ()) if aprox else ():
        if aprox == x["nombre"] or aprox.startswith(x["nombre"] + " por "):
            return x["frustrada"]
    return ""


def de_tramo(viaje, i, modo, lat=None, lon=None):
    """Todo lo de un tramo por tierra. `modo`: salida o llegada; lat y lon solo con el avión en el suelo."""
    t = viaje["tramos"][i]
    icao, nombre = (t["origen"], t.get("origen_nombre")) if modo == "salida" else (t["destino"], t.get("destino_nombre"))
    if not _datos(icao):
        return None
    p = t.get("plan") or {}
    p = p if p.get("par") == "%s-%s" % (t["origen"], t["destino"]) else {}
    out = {"icao": icao, "nombre": nombre or icao, "radio": radio(icao), "puesto": None}
    if modo == "salida":
        aqui = donde_esta(icao, lat, lon) if lat is not None else None
        out["puesto"] = aqui and aqui["nombre"]
        r = rodaje(icao, (lat, lon), pista=p["pista_salida"]) if lat is not None and p.get("pista_salida") else None
        a_donde = "la pista %s" % p.get("pista_salida")
    else:
        g = puerta(icao, viaje.get("tipo"), bool(t.get("carga")), "%s|%s|%s" % (t.get("vuelo"), t.get("std"), t["origen"]))
        out.update(seguridad=seguridad(icao), puesto=g and g["nombre"], sitio=g and list(g["sitio"]), frustrada=frustrada(icao, p.get("aprox")))
        r = rodaje(icao, (lat, lon), puesto=g) if lat is not None and g else None
        a_donde = g and (g["nombre"][0].lower() + g["nombre"][1:])
        a_donde = a_donde and ("la " if a_donde.startswith("puerta") else "el ") + a_donde
    if r:
        out.update(r, dice=decir_rodaje(r, a_donde))
    return out


# ---- Lo que dice el copiloto ----
def que_pregunta(texto):
    """radio, rodaje, frustrada o None. `texto` ya normalizado (copiloto._pregunta)."""
    if re.search(r"\b(que (es|son|significa)|para que)\b", texto) and not re.search(r"\bcual\b", texto):
        return None
    if re.search(r"\baltura (minima|segura)|\bminima segura|\bmsa\b", texto):
        return "minima"
    if re.search(r"\bpasajer\w+|\bconexion\b", texto) is None and re.search(
            r"\b(donde|como)\b.*\b(espero|espera|esperar|esperamos|holding|sostener|sostenemos)\b"
            r"|\b(haz|hagamos|dibuja\w*|muestra\w*|ponme|pon|entra|entremos)\b.*\b(la|una|el|en) (espera|holding)\b|\bpatron de espera\b", texto):
        return "espera"
    if re.search(r"\bfrecuencias?\b|\b(cual|dame|pasame|dime)\b.*\b(atis|torre|tierra)\b", texto):
        return "radio"
    if re.search(r"\bfrustrad\w+\b|\bal aire\b|\bgo ?around\b", texto) \
            and re.search(r"\b(a donde|por donde|para donde|hacia donde|carta|publicada|que dice|leeme|dime|cual)\b", texto):
        return "frustrada"
    if re.search(r"\b(rued\w+|rodar|rodamos|rodaje|taxe\w+|taxi)\b", texto) and re.search(r"\b(donde|como|que|cual|calles?|ruta)\b", texto) \
            or re.search(r"\b(que|cual|mi|nuestra) puerta\b", texto):
        return "rodaje"
    return None


def _lista(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def decir_radio(texto, icao, nombre):
    """La frecuencia que preguntó, o todas las principales. None si el juego no trae ninguna."""
    fs = radio(icao)
    if not fs:
        return None
    pide = [q for q, p in (("ATIS", r"atis"), ("Autorización", r"autoriza\w+|clearance|delivery"), ("Tierra", r"tierra|ground|rodaje|superficie"),
                           ("Torre", r"torre|tower"), ("Salida", r"salida|departure"), ("Aproximación", r"aproximacion|approach")) if re.search(r"\b(%s)\b" % p, texto)]
    hay = [f for f in fs if f["que"] in pide]
    if pide and not hay:
        return "En %s el juego no trae frecuencia de %s." % (nombre, _lista(pide).lower())
    una = lambda f: "%s %s" % (f["que"].lower() if f["que"] != "ATIS" else "ATIS", " o ".join(f["frec"][:2]))
    return "En %s: %s." % (nombre, ", ".join(una(f) for f in hay or fs))


def decir_rodaje(r, a_donde):
    if not r:
        return None
    por = " por " + _lista(r["calles"]) if r["calles"] else ", las calles no tienen nombre en el juego: sigue la línea del mapa"
    return "Rueda%s hasta %s." % (por, a_donde) if r["calles"] else "Vas hasta %s%s." % (a_donde, por)


_miles = lambda ft: "{:,}".format(int(ft)).replace(",", ".")
_ENTRADAS = {"directa": "Entrada directa: pasa el punto y vira de una vez.",
             "paralela": "Entrada paralela: pasa el punto, aléjate en paralelo un minuto y vuelve virando hacia el lado de la espera.",
             "gota": "Entrada en gota: pasa el punto, aléjate con 30 grados hacia el lado de la espera un minuto y vira para volver."}


def _de_anio(s):
    return "de %d" % s["anio"] if s.get("anio") else "de una carta sin fecha"


def decir_minima(icao, nombre, lat, lon, pista=None):
    s = seguridad(icao)
    if not s or not s["msa"]:
        return None
    x = _sector(s, lat, lon, pista) if lat is not None else None
    ft = x and x["ft"]
    dato = s["msa_dicho"]
    todas = [x["ft"] for c in s["msa"] for x in c["sectores"]]
    if ft:
        return "Aquí la altura mínima es de %s pies%s. %s: por debajo, solo si ves el terreno o sigues la carta." % (
            _miles(ft), ", y el cerro más alto de este lado mide %s" % _miles(x["cerro"]) if x.get("cerro") else "", dato)
    rango = "es de %s pies" % _miles(todas[0]) if min(todas) == max(todas) else "va de %s a %s pies, según por dónde llegues" % (_miles(min(todas)), _miles(max(todas)))
    return "Cerca de %s la altura mínima %s. %s." % (nombre, rango, dato)


def escoger_espera(s, texto="", lat=None, lon=None):
    """La que nombró; si no, la más cercana al avión."""
    es = (s or {}).get("esperas") or []
    dichas = [e for e in es if re.search(r"\b%s\b" % re.escape(e["id"].lower()), texto)]
    return (dichas or sorted(es, key=lambda e: _haversine_nm(lat, lon, e["lat"], e["lon"]) if lat is not None else 0) or [None])[0]


def decir_espera(e, lat=None, lon=None, s=None):
    largo = "%s millas" % ("%g" % e["nm"]).replace(".", ",") if e["nm"] else "un minuto" if e["min"] == 1 else "%s minutos" % ("%g" % e["min"]).replace(".", ",")
    t = "Espera en %s: rumbo %03d hacia el punto, virajes a la %s, tramos de %s" % (e["id"], e["rumbo"], "izquierda" if e["giro"] == "L" else "derecha", largo)
    t += (", a %s pies o más" % _miles(e["ft"]) if e["ft"] else "") + (", a %d nudos máximo" % e["kt"] if e["kt"] else "") + "."
    if lat is not None and _haversine_nm(lat, lon, e["lat"], e["lon"]) > .5:
        t += " " + _ENTRADAS[entrada(e, _bearing(lat, lon, e["lat"], e["lon"]))]
    return t + (" Es dato %s." % _de_anio(s or {}) if e["vieja"] else "")
