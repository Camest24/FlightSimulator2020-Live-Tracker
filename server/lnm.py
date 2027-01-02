"""Datos de navegación del propio juego, leídos de la base que arma Little Navmap.

Little Navmap (gratis) lee los archivos de MSFS con «Load Scenery Library» y deja una base SQLite con
las aerovías, las pistas, los VOR y las salidas, llegadas y aproximaciones publicadas: lo mismo que
trae la caja del avión. Aquí solo se lee, en modo lectura y abriéndola cada vez, para no estorbarle si
la está rehaciendo. Sin esa base la app sigue con sus archivos de siempre (navdata.py).

La que manda es little_navmap_msfs.sqlite. La otra que trae el programa (little_navmap_navigraph.sqlite) es
de 2018: solo se usa para lo que el juego no trae (alturas mínimas por sector, esperas y el sentido de las
aerovías) y la app siempre dice que ese dato es de 2018. De ahí no salen cartas ni puntos.
"""
import glob
import math
import os
import pathlib
import re
import sqlite3
import struct

from .geo import _bearing, _haversine_nm

_NOMBRE = "little_navmap_msfs.sqlite"
_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Instalado normal, o en modo portátil dentro de la carpeta que el usuario dejó en el proyecto
LUGARES = [os.path.join(os.environ.get("APPDATA") or "", "ABarthel", "little_navmap_db", _NOMBRE),
           os.path.join(_RAIZ, "Navigraph", "**", "Little Navmap Settings", "**", _NOMBRE)]


def archivo():
    """Dónde está la base del juego, o None si todavía no la ha creado."""
    for lugar in LUGARES:
        for p in glob.glob(lugar, recursive=True):
            if os.path.isfile(p):
                return p
    return None


def marca():
    """Cambia cuando la base se rehace (o se mueve). None sin base."""
    p = archivo()
    try:
        q = archivo_2018()
        return (p, os.path.getmtime(p)) + ((os.path.getmtime(q),) if q else ()) if p else None
    except OSError:
        return None


def archivo_2018():
    """La base vieja, que Little Navmap deja al lado de la del juego. None si no está."""
    p = archivo()
    q = p and os.path.join(os.path.dirname(p), "little_navmap_navigraph.sqlite")
    return q if q and os.path.isfile(q) else None


def anio_2018():
    """El año del ciclo de esa base («1801» → 2018). Con una suscripción a Navigraph, su instalador la reemplaza
    por la del mes y aquí sale el año nuevo. None sin base o sin ciclo."""
    r = _leer(("select airac_cycle from metadata", ()), base=archivo_2018)
    m = re.match(r"^(\d\d)(0[1-9]|1[0-4])$", str(r[0][0][0])) if r and r[0] else None
    return 2000 + int(m.group(1)) if m else None


def _leer(*consultas, base=archivo):
    """Una lista de filas por consulta, o None si no hay base o no se deja leer."""
    p = base()
    if not p:
        return None
    try:
        con = sqlite3.connect(pathlib.Path(p).as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            return [con.execute(sql, args).fetchall() for sql, args in consultas]
        finally:
            con.close()
    except sqlite3.Error:
        return None


def aerovias():
    """[(id, lat, lon, id, lat, lon, aerovía, sentido)]. Sentido: N los dos, F solo de ida, B solo de vuelta."""
    r = _leer(("select a.ident, w.from_laty, w.from_lonx, b.ident, w.to_laty, w.to_lonx, w.airway_name, w.direction"
               " from airway w join waypoint a on a.waypoint_id = w.from_waypoint_id"
               " join waypoint b on b.waypoint_id = w.to_waypoint_id", ()))
    if not r:
        return []
    # MSFS no dice cuáles son de un solo sentido. Si el mismo tramo de la misma aerovía ya existía en 2018,
    # vale el de entonces; uno nuevo o cambiado queda de los dos sentidos.
    viejo = {}
    for awy, a, b, s in (_leer(("select w.airway_name, a.ident, b.ident, w.direction from airway w"
                                " join waypoint a on a.waypoint_id = w.from_waypoint_id join waypoint b on b.waypoint_id = w.to_waypoint_id"
                                " where w.direction in ('F', 'B')", ()), base=archivo_2018) or [()])[0]:
        viejo[(awy, a, b)], viejo[(awy, b, a)] = s, "B" if s == "F" else "F"
    return [f if f[7] in ("F", "B", "N") else f[:7] + (viejo.get((f[6], f[0], f[3]), "N"),) for f in r[0]]


def vors():
    r = _leer(("select ident, name, laty, lonx, frequency from vor where dme_only = 0 and type not like 'T%'", ()))
    return [{"id": i, "name": (n or "").title(), "lat": la, "lon": lo, "freq": "%.2f" % (f / 1000.0)}
            for i, n, la, lo, f in (r[0] if r else ()) if i and f]


def que_son(puntos):
    """Qué es cada punto de una ruta: [(nombre, lat, lon)] → [{tipo, nombre?, freq?} o None]. Tipos: vor, vordme, vortac, ndb,
    fijo (una intersección de aerovías), rnav (un punto que solo existe para el GPS) y aeropuerto. Los nombres se repiten
    por el mundo: cuenta el que está ahí mismo. None entero si no hay base."""
    nombres = sorted({p[0] for p in puntos})[:900]
    hay = ",".join("?" * len(nombres))
    r = _leer(("select ident, laty, lonx, type, name, frequency, dme_lonx, dme_only from vor where ident in (%s)" % hay, nombres),
              ("select ident, laty, lonx, name, frequency from ndb where ident in (%s)" % hay, nombres),
              ("select ident, laty, lonx, name from airport where ident in (%s)" % hay, nombres),
              ("select ident, laty, lonx, type from waypoint where ident in (%s)" % hay, nombres))
    if r is None:
        return None
    sitios = {}                                      # en este orden: un VOR también sale en la lista de puntos
    for i, la, lo, t, n, f, dme, solo_dme in r[0]:
        tipo = "vortac" if (t or "").startswith("VT") else "vordme" if dme is not None else "vor"
        if f and not solo_dme and not (t or "").startswith("TC"):
            sitios.setdefault(i, []).append((la, lo, {"tipo": tipo, "nombre": (n or "").title(), "freq": "%.2f" % (f / 1000.0)}))
    for i, la, lo, n, f in r[1]:
        sitios.setdefault(i, []).append((la, lo, {"tipo": "ndb", "nombre": (n or "").title(), "freq": "%g" % (f / 100.0)}))
    for i, la, lo, n in r[2]:
        sitios.setdefault(i, []).append((la, lo, {"tipo": "aeropuerto", "nombre": n or ""}))
    for i, la, lo, t in r[3]:
        sitios.setdefault(i, []).append((la, lo, {"tipo": "rnav" if t == "RNAV" else "fijo"}))
    return [next((d for la, lo, d in sitios.get(i, ()) if _haversine_nm(lat, lon, la, lo) < 3), None) for i, lat, lon in puntos]


def pistas():
    """{ICAO: [pista]} con la forma de navdata: las del juego, que son donde de verdad se aterriza."""
    r = _leer(("select a.ident, p.name, s.name, r.primary_laty, r.primary_lonx, r.secondary_laty, r.secondary_lonx,"
               " r.length, r.width from runway r join airport a on a.airport_id = r.airport_id"
               " join runway_end p on p.runway_end_id = r.primary_end_id"
               " join runway_end s on s.runway_end_id = r.secondary_end_id", ()))
    out = {}
    for icao, a, b, la1, lo1, la2, lo2, largo, ancho in r[0] if r else ():
        if None in (la1, lo1, la2, lo2) or not largo:
            continue
        out.setdefault(icao, []).append({
            "center": [(la1 + la2) / 2, (lo1 + lo2) / 2], "hdg": round(_bearing(la1, lo1, la2, lo2), 1),
            "len_m": round(largo * 0.3048), "wid_m": round(ancho * 0.3048) if ancho else 45, "name": "%s/%s" % (a, b)})
    return out


# ---------------------------------------------------------------------------
# Salidas (SID), llegadas (STAR) y aproximaciones
# ---------------------------------------------------------------------------
_TIPOS = {"VORDME": "VOR", "NDBDME": "NDB", "GPS": "RNAV", "RNP": "RNAV"}
_SIN_USO = {"TCN", "TACAN"}               # militares: un avión de aerolínea no las lleva
_ESPERAS = {"HA", "HF", "HM", "PI"}       # hipódromos y virajes de procedimiento: el punto ya está puesto

_COLS = "is_missed, type, alt_descriptor, fix_type, fix_ident, fix_laty, fix_lonx, altitude1, altitude2," \
        " speed_limit, speed_limit_type, turn_direction, recommended_fix_laty, recommended_fix_lonx," \
        " fix_region, fix_airport_ident, recommended_fix_ident, recommended_fix_region"


def _ubicar(fila, lugares, ap):
    """La fila con las coordenadas puestas. La base de MSFS trae los puntos de las cartas solo con su nombre
    (la de Navigraph sí las trae): se buscan por nombre, región y aeropuerto, y si hay varios, el más cercano."""
    f, (region, icao, rec, rec_region) = list(fila[:14]), fila[14:]

    def buscar(ident, region, icao):
        c = lugares.get(ident) or []
        c = [x for x in c if icao and x[1] == icao] or [x for x in c if x[0] == region]
        c = sorted((_haversine_nm(ap[0], ap[1], x[2], x[3]), x[2], x[3]) for x in c)
        return c[0][1:] if c and c[0][0] < 1500 else (None, None)
    if f[4] and f[5] is None and f[3] != "R":
        f[5], f[6] = buscar(f[4], region, icao)
    if f[1] == "AF" and f[12] is None:
        f[12], f[13] = buscar(rec, rec_region, None)
    return f


def _desde(lat, lon, rumbo, nm):
    d, r, la = nm / 3440.065, math.radians(rumbo), math.radians(lat)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(r))
    lo2 = math.radians(lon) + math.atan2(math.sin(r) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 540) % 360 - 180


def _arco(a, b, centro, giro):
    """Puntos de un arco DME cada 30°. En línea recta se cortaría por dentro, donde nadie midió los cerros."""
    r = _haversine_nm(centro[0], centro[1], b[0], b[1])
    de, al = _bearing(centro[0], centro[1], a[0], a[1]), _bearing(centro[0], centro[1], b[0], b[1])
    vuelta = (al - de) % 360 if giro == "R" else -((de - al) % 360)
    n = int(abs(vuelta) // 30)
    return [_desde(centro[0], centro[1], (de + vuelta * i / (n + 1)) % 360, r) for i in range(1, n + 1)]


def _puntos(filas):
    """Los puntos de un procedimiento, con su altura mínima y máxima y su velocidad. Los tramos sin punto
    («sube por el rumbo 006 hasta 7.430») no tienen dónde dibujarse y se saltan."""
    out = []
    for perdida, tipo, desc, ftipo, ident, la, lo, a1, a2, kt, kt_tipo, giro, cla, clo in filas:
        if perdida:
            break                        # de aquí en adelante es la aproximación frustrada
        if not ident or la is None or lo is None or ftipo == "R" or tipo in _ESPERAS:
            continue
        p = {"id": ident, "lat": round(la, 5), "lon": round(lo, 5)}
        a1, a2 = int(a1 or 0), int(a2 or 0)
        if a1 > 0:
            if desc in ("+", "A"):
                p["min"] = a1
            if desc in ("-", "A"):
                p["max"] = a1
            if desc == "B":
                p["max"] = max(a1, a2)
                if a2 > 0:
                    p["min"] = min(a1, a2)
        if kt and kt_tipo != "+":
            p["kt"] = int(kt)
        if tipo == "AF" and out and cla is not None:
            out += [{"id": "ARCO", "lat": round(x[0], 5), "lon": round(x[1], 5)}
                    for x in _arco((out[-1]["lat"], out[-1]["lon"]), (la, lo), (cla, clo), giro)]
        _sumar(out, p)
    return out


_ES_ESPERA = {"HA", "HF", "HM"}


def _frustrada(filas):
    """La aproximación frustrada dicha en palabras, como la leería el copiloto. "" si la carta no la trae."""
    mil = lambda ft: "{:,}".format(int(ft)).replace(",", ".")
    pasos, donde = [], None
    for perdida, tipo, desc, ftipo, ident, _la, _lo, a1, _a2, kt, kt_tipo, giro in (f[:12] for f in filas):
        if not perdida:
            continue
        alto = (" a %s pies%s" % (mil(a1), " o más" if desc == "+" else "")) if a1 and a1 > 0 else ""
        lado = {"R": " a la derecha", "L": " a la izquierda"}.get(giro, "")
        if tipo in _ES_ESPERA:
            pasos.append("espera en %s%s%s" % (ident, ", con virajes" + lado if lado else "", alto))
            continue
        if not ident or ident == donde or ftipo == "R":
            if alto:
                pasos.append("sube derecho" + alto)
            continue
        donde = ident
        pasos.append(("gira%s a %s" % (lado, ident) if lado else "sigue a %s" % ident) + alto
                     + (" y no pases de %d nudos" % kt if kt and kt_tipo != "+" else ""))
    if not pasos:
        return ""
    t = "; ".join(pasos)
    return t[0].upper() + t[1:] + "."


def _sumar(lista, p):
    """El mismo punto dos veces seguidas (sobrevolarlo y salir por él) es uno solo, con las dos condiciones."""
    if lista and lista[-1]["id"] == p["id"] and abs(lista[-1]["lat"] - p["lat"]) < .01:
        q = dict(lista[-1])
        if p.get("min") or q.get("min"):
            q["min"] = max(p.get("min", 0), q.get("min", 0))
        for k in ("max", "kt"):
            if p.get(k) or q.get(k):
                q[k] = min(p.get(k) or 10**6, q.get(k) or 10**6)
        lista[-1] = q
    else:
        lista.append(p)


def _juntar(a, b):
    out = list(a)
    for p in b:
        _sumar(out, p)
    return out


def _nombre(corto, puntos):
    """La base guarda seis letras: DABI1A es la DABID 1A de la carta."""
    m = re.match(r"^([A-Z]{4})(\d[A-Z]?)$", corto or "")
    for p in puntos if m else ():
        if len(p["id"]) == 5 and p["id"].startswith(m.group(1)):
            return p["id"] + " " + m.group(2)
    m = re.match(r"^([A-Z]+)(\d[A-Z]?)$", corto or "")
    return " ".join(m.groups()) if m else corto


def _pistas_de(arinc):
    """RW01 → 01; RW13B → las paralelas 13; ALL → [] (sirve para todas). None si no es de pista."""
    if arinc == "ALL":
        return []
    m = re.match(r"^RW(\d\d)([LRCBT]?)$", arinc or "")
    if not m:
        return None
    return [m.group(1) + x for x in ("L", "R", "C")] if m.group(2) == "B" else [m.group(1) + m.group(2).replace("T", "")]


def _lugares(nombres):
    """{nombre: [(región, aeropuerto, lat, lon)]} de puntos, VOR y NDB."""
    nombres, lugares = sorted(nombres), {}
    for i in range(0, len(nombres), 900):            # SQLite no acepta más de 999 en una pregunta
        n = nombres[i:i + 900]
        for filas in _leer(*[("select ident, region, airport_ident, laty, lonx from %s where ident in (%s)"
                              % (t, ",".join("?" * len(n))), n) for t in ("waypoint", "vor", "ndb")]) or ():
            for f in filas:
                lugares.setdefault(f[0], []).append(f[1:])
    return lugares


def procedimientos(icao):
    """{salidas, llegadas, aproximaciones} de un aeropuerto, o None sin base o sin ese aeropuerto. Cada una:
    {nombre, pistas, puntos}; con transición lleva «trans» y los puntos ya vienen pegados en orden."""
    de = "from approach where airport_ident = ?"
    r = _leer(("select approach_id, arinc_name, type, suffix, fix_ident, runway_name " + de, (icao,)),
              ("select approach_id, " + _COLS + " from approach_leg where approach_id in (select approach_id " + de + ")"
               " order by approach_leg_id", (icao,)),
              ("select t.transition_id, t.approach_id, t.fix_ident from transition t where t.approach_id in (select approach_id " + de + ")", (icao,)),
              ("select transition_id, 0, " + _COLS.split(", ", 1)[1] + " from transition_leg where transition_id in (select transition_id"
               " from transition where approach_id in (select approach_id " + de + ")) order by transition_leg_id", (icao,)),
              ("select loc_runway_name, ident, frequency, loc_heading, mag_var from ils where loc_airport_ident = ?", (icao,)),
              ("select laty, lonx, mag_var from airport where ident = ?", (icao,)),
              ("select e.name, e.heading from runway r join airport a on a.airport_id = r.airport_id join runway_end e"
               " on e.runway_end_id in (r.primary_end_id, r.secondary_end_id) where a.ident = ?", (icao,)))
    if not r or not r[5]:
        return None
    ap = r[5][0]
    lugares = _lugares({n for f in r[1] + r[3] for n in (f[5], f[17]) if n})
    legs, tlegs, trans = {}, {}, {}
    for f in r[1]:
        legs.setdefault(f[0], []).append(_ubicar(f[1:], lugares, ap))
    for f in r[3]:
        tlegs.setdefault(f[0], []).append(_ubicar(f[1:], lugares, ap))
    for t, a, fijo in r[2]:
        trans.setdefault(a, []).append((fijo, _puntos(tlegs.get(t, ()))))
    # Algunos ILS (el de Medellín) vienen con el rumbo en cero: ahí vale el de la pista
    rumbo = {n: (h or 0) - (ap[2] or 0) for n, h in r[6]}
    ils = {f[0]: {"id": f[1], "frec": "%.2f" % (f[2] / 1000.0),
                  "curso": round((f[3] - (f[4] or 0)) if f[3] else rumbo.get(f[0], 0)) % 360 or 360} for f in r[4] if f[0] and f[2]}
    out = {"salidas": [], "llegadas": [], "aproximaciones": []}
    for a, arinc, tipo, suf, fijo, pista in r[0]:
        ps, ts, del_nombre = _puntos(legs.get(a, ())), trans.get(a, []), _pistas_de(arinc)
        carta = suf in ("A", "D") and del_nombre is not None       # una circular «VOR A» también dice A
        if carta:
            q = {"nombre": _nombre(fijo, ps + [x for t in ts for x in t[1]]), "pistas": del_nombre}
            lista = out["salidas" if suf == "D" else "llegadas"]
        elif pista and tipo not in _SIN_USO:
            t = _TIPOS.get(tipo, tipo)
            q = {"nombre": " ".join(x for x in (t, suf if suf and suf.isalpha() else "", pista) if x), "pistas": [pista], "tipo": t, "frustrada": _frustrada(legs.get(a, ()))}
            if t in ("ILS", "LOC") and pista in ils:
                q["ils"] = ils[pista]
            lista = out["aproximaciones"]
        else:
            continue
        # Una salida acaba en su transición; una llegada y una aproximación empiezan por ella
        for f, puntos in [(None, ps)] + [(f, _juntar(ps, x) if suf == "D" and carta else _juntar(x, ps)) for f, x in ts if x]:
            if puntos:
                lista.append(dict(q, puntos=puntos, **({"trans": f} if f else {})))
    for v in out.values():
        v.sort(key=lambda x: (x["nombre"], x.get("trans") or ""))
    return out


# ---------------------------------------------------------------------------
# El aeropuerto por tierra: puertas, calles de rodaje y radio (lo usa server/tierra.py)
# ---------------------------------------------------------------------------
def por_tierra(icao):
    """{puestos, calles, radio, cabeceras, sitio} tal como están en el juego, o None."""
    de = " where airport_id = (select airport_id from airport where ident = ?)"
    r = _leer(("select type, name, number, suffix, airline_codes, radius, laty, lonx, heading from parking" + de, (icao,)),
              ("select type, name, start_type, start_laty, start_lonx, end_type, end_laty, end_lonx from taxi_path" + de, (icao,)),
              ("select type, name, frequency from com" + de + " order by com_id", (icao,)),
              ("select e.name, e.laty, e.lonx from runway r join runway_end e on e.runway_end_id in (r.primary_end_id, r.secondary_end_id)"
               + de.replace("airport_id =", "r.airport_id =", 1), (icao,)),
              ("select laty, lonx from airport where ident = ?", (icao,)))
    if not r or not r[4]:
        return None
    return {"puestos": r[0], "calles": r[1], "radio": r[2], "cabeceras": {n: (la, lo) for n, la, lo in r[3]}, "sitio": r[4][0]}


# ---------------------------------------------------------------------------
# Alturas mínimas por sector (MSA) y esperas (las usa server/tierra.py)
# ---------------------------------------------------------------------------
def _sectores(g, lat, lon):
    """[{de, ft}] en orden: cada sector va, girando a la derecha, desde el rumbo «de» (visto desde el centro)
    hasta el del siguiente. La geometría trae el dibujo del círculo, cuántos sectores hay y, por cada uno,
    rumbo de carta, altura, dónde empieza en el borde y dónde va el letrero."""
    try:
        n = struct.unpack_from(">H", g, 0)[0]
        i = 2 + 8 * n
        k, out = g[i], []
        for s in range(k):
            _r, ft, lo, la, _x, _y = struct.unpack_from(">6f", g, i + 1 + 24 * s)
            if not 100 <= ft <= 40000:
                return []
            out.append({"de": round(_bearing(lat, lon, la, lo) if k > 1 else 0.0, 1), "ft": int(round(ft))})
        return sorted(out, key=lambda x: x["de"])
    except (struct.error, IndexError, TypeError):
        return []


def seguridad(icao):
    """{elev, finales, msa, esperas} de un aeropuerto, o None. `msa` y las esperas con `vieja` son de 2018;
    las demás esperas son las de las cartas de tu juego. `rumbo` magnético y `cierto` para dibujar."""
    r = _leer(("select laty, lonx, mag_var, altitude from airport where ident = ?", (icao,)),
              ("select p.name, s.name, r.primary_laty, r.primary_lonx, r.secondary_laty, r.secondary_lonx from runway r"
               " join airport a on a.airport_id = r.airport_id join runway_end p on p.runway_end_id = r.primary_end_id"
               " join runway_end s on s.runway_end_id = r.secondary_end_id where a.ident = ?", (icao,)),
              ("select distinct l.fix_ident, l.fix_region, l.course, l.turn_direction, l.time, l.distance, l.altitude1, l.speed_limit"
               " from approach_leg l join approach a on a.approach_id = l.approach_id where a.airport_ident = ?"
               " and l.type in ('HM', 'HF', 'HA') and l.course > 0 and l.fix_ident is not null", (icao,)))
    if not r or not r[0]:
        return None
    ap = r[0][0]
    var = ap[2] or 0
    finales = []
    for a, b, la1, lo1, la2, lo2 in r[1]:
        if None not in (la1, lo1, la2, lo2):
            finales += [[la1, lo1, round(_bearing(la1, lo1, la2, lo2), 1)], [la2, lo2, round(_bearing(la2, lo2, la1, lo1), 1)]]
    esperas = {}

    def poner(ident, la, lo, rumbo, giro, minutos, nm, ft, kt, vieja, mv):
        e = esperas.get(ident)
        if e:                                        # varias cartas esperan en el mismo punto: la altura más alta
            if e["vieja"] == vieja:
                e["ft"] = max(e["ft"], int(ft or 0))
            return
        esperas[ident] = {"id": ident, "lat": round(la, 5), "lon": round(lo, 5), "rumbo": round(rumbo) % 360 or 360,
                          "cierto": round((rumbo + mv) % 360, 1), "giro": "L" if giro == "L" else "R",
                          "min": minutos or (None if nm else 1.0), "nm": nm or None, "ft": int(ft or 0), "kt": int(kt or 0), "vieja": vieja}
    lugares = _lugares({f[0] for f in r[2]})
    for ident, region, rumbo, giro, minutos, nm, ft, kt in r[2]:
        f = _ubicar([0, "HM", None, "W", ident, None, None] + [None] * 7 + [region, None, None, None], lugares, ap)
        if f[5] is not None:
            poner(ident, f[5], f[6], rumbo, giro, minutos, nm, ft, kt, False, var)
    v = _leer(("select nav_ident, laty, lonx, radius, geometry from airport_msa where airport_ident = ?", (icao,)),
              ("select nav_ident, laty, lonx, course, turn_direction, leg_time, leg_length, minimum_altitude, speed_limit, mag_var"
               " from holding where airport_ident = ?", (icao,)), base=archivo_2018) or [(), ()]
    msa = [{"de": n or "", "lat": round(la, 5), "lon": round(lo, 5), "nm": rad, "sectores": s}
           for n, la, lo, rad, g in v[0] for s in [_sectores(g, la, lo)] if s and rad]
    for ident, la, lo, rumbo, giro, minutos, nm, ft, kt, mv in v[1]:
        if ident and None not in (la, lo, rumbo):
            poner(ident, la, lo, rumbo, giro, minutos, nm, ft, kt, True, mv if mv is not None else var)
    return {"anio": anio_2018(), "lat": ap[0], "lon": ap[1], "elev": int(ap[3] or 0), "finales": finales, "msa": msa, "esperas": sorted(esperas.values(), key=lambda e: e["id"])}
