"""Qué hora es en otro aeropuerto.

El simulador solo dice la hora de donde va el avión. La llegada se contaba sumándole a ese reloj lo que falta, y volando a
otro huso salía con la hora del país de salida: «llegamos a las 5:50» cuando allá van a ser las 3:50 (2027-01-01). Aquí se
sabe la de cualquier aeropuerto, con horario de verano, a partir de la hora Zulu del juego.

`datos/husos.json` lo escribe `tools/hacer_husos.js`. Aquí se decide qué zona le toca a cada aeropuerto: por país, y en los
países con varias horas por departamento o estado (`REGION`), y por coordenadas donde la raya parte uno por la mitad
(`CAJAS`). Si no se sabe se devuelve None y quien pregunta se queda con el reloj del avión: nunca se adivina por la longitud.

El horario de un viaje (`std` y `sta` de cada tramo) va entero en la hora de donde sale ese tramo: así un retraso se mide
con un solo reloj. Para mostrarlo se le suma `cambio`.
"""
import calendar
import json
import os
import time

from . import navdata
from .core import lock, state

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "husos.json"), encoding="utf-8") as _f:
    _D = json.load(_f)
ANIO_MIN, ANIO_MAX = 2015, 2040      # los años que trae la base; otro año usa las reglas del más cercano

# Países con varias horas: la zona que vale si su región no está en REGION
PRINCIPAL = {"ES": "Europe/Madrid", "PT": "Europe/Lisbon", "CL": "America/Santiago", "EC": "America/Guayaquil", "AR": "America/Buenos_Aires",
             "CN": "Asia/Shanghai", "MX": "America/Mexico_City", "BR": "America/Sao_Paulo", "NZ": "Pacific/Auckland", "KZ": "Asia/Almaty",
             "MN": "Asia/Ulaanbaatar", "PG": "Pacific/Port_Moresby", "GL": "America/Godthab", "PF": "Pacific/Tahiti", "UA": "Europe/Kiev",
             "CD": "Africa/Lubumbashi", "FM": "Pacific/Ponape", "RU": "Europe/Moscow"}


def _regiones(pais, grupos):
    return {"%s-%s" % (pais, r): z for z, rs in grupos.items() for r in rs.split()}


REGION = {"ES-CN": "Atlantic/Canary", "PT-20": "Atlantic/Azores", "PT-30": "Atlantic/Madeira", "CL-MA": "America/Punta_Arenas",
          "CL-AI": "America/Coyhaique", "EC-W": "Pacific/Galapagos", "PG-NSB": "Pacific/Bougainville", "FM-TRK": "Pacific/Truk",
          "FM-YAP": "Pacific/Truk", "FM-KSA": "Pacific/Kosrae", "KI-G": "Pacific/Tarawa", "KI-P": "Pacific/Enderbury",
          "KI-L": "Pacific/Kiritimati", "UM-71": "Pacific/Midway", "UM-79": "Pacific/Wake", "MN-043": "Asia/Hovd", "MN-046": "Asia/Hovd",
          "MN-071": "Asia/Hovd"}
REGION.update(_regiones("US", {
    "America/New_York": "CT DC DE FL GA IN KY MA MD ME MI NC NH NJ NY OH PA RI SC VA VT WV",
    "America/Chicago": "AL AR IA IL KS LA MN MO MS ND NE OK SD TN TX WI",
    "America/Denver": "CO ID MT NM UT WY", "America/Phoenix": "AZ", "America/Los_Angeles": "CA NV OR WA",
    "America/Anchorage": "AK", "Pacific/Honolulu": "HI"}))
REGION.update(_regiones("CA", {
    "America/Toronto": "ON QC", "America/Halifax": "NB NS PE", "America/St_Johns": "NL", "America/Winnipeg": "MB", "America/Regina": "SK",
    "America/Edmonton": "AB NT", "America/Vancouver": "BC", "America/Whitehorse": "YT", "America/Iqaluit": "NU"}))
REGION.update(_regiones("AU", {
    "Australia/Sydney": "NSW ACT", "Australia/Melbourne": "VIC", "Australia/Hobart": "TAS", "Australia/Brisbane": "QLD",
    "Australia/Adelaide": "SA", "Australia/Darwin": "NT", "Australia/Perth": "WA"}))
REGION.update(_regiones("MX", {
    "America/Cancun": "ROO", "America/Tijuana": "BCN", "America/Mazatlan": "BCS SIN NAY", "America/Hermosillo": "SON", "America/Chihuahua": "CHH"}))
REGION.update(_regiones("BR", {
    "America/Manaus": "AM", "America/Boa_Vista": "RR", "America/Porto_Velho": "RO", "America/Cuiaba": "MT", "America/Campo_Grande": "MS",
    "America/Rio_Branco": "AC"}))
REGION.update(_regiones("ID", {
    "Asia/Makassar": "BA NB NT KS KI KU SA ST SG SN SR GO", "Asia/Jayapura": "MA MU PA PB PP PS PT PE PD",
    "Asia/Jakarta": "AC SU SB RI KR JA BB BE SS LA BT JK JB JT YO JI KB KT"}))
REGION.update(_regiones("CD", {"Africa/Kinshasa": "KN KL BC EQ NU SU MO TU MN KG"}))
REGION.update(_regiones("RU", {
    "Europe/Kaliningrad": "KGD", "Europe/Samara": "SAM UD", "Europe/Saratov": "SAR AST ULY",
    "Asia/Yekaterinburg": "SVE PER CHE BA ORE KGN TYU KHM YAN", "Asia/Omsk": "OMS", "Asia/Novosibirsk": "NVS TOM KEM ALT AL KYA KK TY",
    "Asia/Irkutsk": "IRK BU", "Asia/Yakutsk": "ZAB AMU SA", "Asia/Vladivostok": "PRI KHA YEV", "Asia/Magadan": "MAG SAK",
    "Asia/Kamchatka": "KAM CHU"}))

# (región o país, lat de, lat a, lon de, lon a, zona): la primera que calce manda sobre REGION
CAJAS = (
    ("US-FL", 29, 31.1, -88, -85.0, "America/Chicago"), ("US-TX", 30.5, 32.1, -107, -104.9, "America/Denver"),
    ("US-TN", 34.9, 36.7, -85.3, -81, "America/New_York"), ("US-KY", 36, 38, -90, -86.0, "America/Chicago"),
    ("US-IN", 37.5, 38.5, -88.2, -86.8, "America/Chicago"), ("US-IN", 41, 42, -87.6, -86.8, "America/Chicago"),
    ("US-MI", 45, 46.8, -90.6, -87.5, "America/Chicago"), ("US-ND", 45.9, 47.5, -104.1, -101.9, "America/Denver"),
    ("US-SD", 42.9, 46, -104.1, -100.6, "America/Denver"), ("US-NE", 40.9, 43.1, -104.1, -101.1, "America/Denver"),
    ("US-KS", 37.6, 40.1, -102.1, -101.4, "America/Denver"), ("US-OR", 42.4, 44.5, -118.3, -116.8, "America/Denver"),
    ("US-ID", 45.5, 49.1, -117.3, -113.9, "America/Los_Angeles"), ("US-AK", 51, 54, -180, -169.5, "America/Adak"), ("US-AK", 51, 54, 170, 180, "America/Adak"),
    ("CA-BC", 48.9, 52, -117, -114, "America/Edmonton"), ("CA-BC", 55, 60.1, -123.5, -119.9, "America/Dawson_Creek"),
    ("CA-ON", 48, 57, -95.3, -90.0, "America/Winnipeg"), ("CA-QC", 47, 48, -62.3, -61.2, "America/Halifax"),
    ("CA-QC", 50, 52.1, -63, -57, "America/Blanc-Sablon"), ("CA-NL", 51.9, 61, -67.9, -55, "America/Goose_Bay"),
    ("CA-NU", 60, 84, -102, -85, "America/Rankin_Inlet"), ("CA-NU", 60, 84, -121, -102, "America/Cambridge_Bay"),
    ("AU-NSW", -33, -30.5, 140.9, 142, "Australia/Broken_Hill"), ("AU-NSW", -33, -30, 158, 160, "Australia/Lord_Howe"),
    ("MX-CHH", 31.2, 32, -107, -106, "America/Ciudad_Juarez"), ("MX-TAM", 25.6, 27.7, -99.7, -97, "America/Matamoros"),
    ("MX-COA", 28.1, 29.9, -101.6, -100.1, "America/Matamoros"), ("MX-NAY", 20.5, 21, -105.6, -105, "America/Bahia_Banderas"),
    ("BR-AM", -10, -3, -74, -69.5, "America/Eirunepe"), ("BR-PE", -5, -3, -33, -32, "America/Noronha"),
    ("CL-VS", -28, -26, -110, -109, "Pacific/Easter"),
    ("PF", -12, -7, -141, -138, "Pacific/Marquesas"), ("PF", -24, -22, -136, -134, "Pacific/Gambier"),
    ("GL", 75, 78, -73, -64, "America/Thule"), ("GL", 75, 78, -20, -17, "America/Danmarkshavn"), ("GL", 70, 72, -26, -21, "America/Scoresbysund"),
    ("NZ", -45, -43, -178, -175, "Pacific/Chatham"),
    ("RU-SA", 60, 75, 140, 165, "Asia/Srednekolymsk"), ("RU-SA", 62, 72, 131, 140, "Asia/Vladivostok"),
)
# Donde «hora de España» sería mentira: se nombra la parte
PARTE = {"Atlantic/Canary": ("Canarias", "Canary Islands"), "Atlantic/Azores": ("las Azores", "Azores"), "Atlantic/Madeira": ("Madeira", "Madeira"),
         "Pacific/Galapagos": ("las Galápagos", "Galapagos"), "Pacific/Easter": ("Isla de Pascua", "Easter Island"),
         "America/Punta_Arenas": ("Punta Arenas", "Punta Arenas"), "America/Coyhaique": ("Aysén", "Aysen"), "Pacific/Chatham": ("las Chatham", "Chatham")}
POR_CIUDAD = ("US", "CA", "BR", "MX", "RU", "AU", "ID", "CD", "GL", "PF", "KI", "FM", "PG", "UM", "MN")      # el país entero no tiene una sola hora
OTRO_NOMBRE = {"GB": ("el Reino Unido", "UK"), "NL": ("los Países Bajos", "Netherlands"), "AE": ("los Emiratos", "Emirates"), "HK": ("Hong Kong", "Hong Kong"),
               "MO": ("Macao", "Macau"), "MM": ("Myanmar", "Myanmar"), "DO": ("República Dominicana", "Dominican Republic"), "IN": ("la India", "India"),
               "VI": ("las Islas Vírgenes", "Virgin Islands"), "VG": ("las Islas Vírgenes", "Virgin Islands"), "BS": ("las Bahamas", "Bahamas"),
               "MV": ("las Maldivas", "Maldives"), "XK": ("Kosovo", "Kosovo")}
SOLO = {"XK": "Europe/Belgrade"}

_indice = {"lista": None, "n": -1, "por": {}}


def _aeropuerto(icao):
    """El aeropuerto de la base completa, por su código. Se recorre una sola vez: esto se pregunta cada segundo."""
    lista = navdata.NAV.get("airports") or []
    if _indice["lista"] is not lista or _indice["n"] != len(lista):
        por = {}
        for a in lista:
            por.setdefault((a.get("icao") or "").upper(), a)
        for a in lista:
            if a.get("viejo"):
                por.setdefault(a["viejo"].upper(), a)
        _indice.update(lista=lista, n=len(lista), por=por)
    return _indice["por"].get((icao or "").strip().upper())


def zona(a):
    """El nombre IANA de la zona de un aeropuerto (`pais`, `region`, `lat`, `lon`), o None."""
    pais, region = (a or {}).get("pais") or "", (a or {}).get("region") or ""
    lat, lon = (a or {}).get("lat"), (a or {}).get("lon")
    if lat is not None and lon is not None:
        for donde, la1, la2, lo1, lo2, z in CAJAS:
            if donde in (pais, region) and la1 <= lat <= la2 and lo1 <= lon <= lo2:
                return z
    if region in REGION:
        return REGION[region]
    if pais in PRINCIPAL:
        # Sin la región, en un país partido no se sabe cuál toca
        return PRINCIPAL[pais] if region or pais not in POR_CIUDAD else None
    zs = _D["paises"].get(pais) or ()
    return SOLO.get(pais) or (zs[0] if zs and pais not in POR_CIUDAD and pais != "AQ" else None)


def cuando(est=None):
    """El momento del juego en segundos Zulu desde 1970: la fecha del juego, o la de hoy mientras no se sepa."""
    if est is None:
        with lock:
            est = {k: state.get(k) for k in ("zulu_time", "zulu_dia", "zulu_anio")}
    hoy = time.gmtime()
    return calendar.timegm((int(est.get("zulu_anio") or hoy.tm_year), 1, 1, 0, 0, 0)) + (int(est.get("zulu_dia") or hoy.tm_yday) - 1) * 86400 \
        + float(est["zulu_time"] if est.get("zulu_time") is not None else 43200)


def segundos(nombre, t):
    """Cuánto le suma esa zona a la hora Zulu en el momento `t`."""
    anio = time.gmtime(t).tm_year if 0 <= t < 4e9 else 2026
    otro = max(ANIO_MIN, min(ANIO_MAX, anio))
    if otro != anio:
        t += calendar.timegm((otro, 1, 1, 0, 0, 0)) - calendar.timegm((anio, 1, 1, 0, 0, 0))
    filas = _D["zonas"][nombre]
    r = filas[0][1]
    for desde, s in filas:
        if t < desde:
            break
        r = s
    return r


def _nombre(a, z, en=False):
    from . import pasaporte
    pais = a.get("pais") or ""
    if z in PARTE:
        return PARTE[z][en]
    if pais in POR_CIUDAD:
        return (a.get("city") or a.get("name")) if en else pasaporte.ciudad(a)
    n = OTRO_NOMBRE.get(pais) or _D["nombres"].get(pais)
    return n[en] if n else None


def de_aeropuerto(a, t=None):
    """{"s": segundos sobre Zulu, "lugar": "Japón", "hora_de": "hora de Japón", "en": "Japan time"} o None."""
    z = zona(a)
    if not z:
        return None
    es, en = _nombre(a, z), _nombre(a, z, True)
    r = {"s": segundos(z, cuando() if t is None else t), "lugar": None, "hora_de": "hora local", "en": "local time"}
    if es:
        corto = es.split(" ", 1)[1] if es.split(" ", 1)[0] in ("el", "la", "los", "las") else es
        r.update(lugar=corto, hora_de="hora " + ("del " + es[3:] if es.startswith("el ") else "de " + es), en=(en or es) + " time")
    return r


def de(icao, t=None):
    """Igual, por código. Sin la base completa sirve la lista de las redes, que trae el país."""
    from . import despacho
    a = _aeropuerto(icao)
    if not a:
        a = despacho.AEROPUERTOS.get((icao or "").strip().upper())
        a = dict(a, city=a.get("ciudad"), name=a.get("nombre")) if a else None
    return de_aeropuerto(a, t) if a else None


def cambio(origen, destino, t=None):
    """Segundos que hay que moverle al reloj al ir de `origen` a `destino`. 0 si de alguno no se sabe."""
    a, b = de(origen, t), de(destino, t)
    return b["s"] - a["s"] if a and b else 0


def reloj_de_salida(est):
    """La hora de ahora en el sitio de donde se salió, que es la del horario del viaje. En otro huso el reloj del avión ya es
    otro: comparado con el horario, un vuelo puntual llegaba «dos horas tarde». Sin despegue anotado, el reloj del avión."""
    s, zulu = (est.get("despegue") or {}).get("huso_s"), est.get("zulu_time")
    return est.get("local_time") if s is None or zulu is None else (zulu + s) % 86400
