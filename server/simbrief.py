"""El último plan que el usuario armó en simbrief.com, para el mapa y para que el copiloto lo dicte.

Se había sacado porque no se usaba y volvió el 2026-12-22 con una condición del usuario: si algún
día vuela con simBrief y carga la ruta en el FMC, la app tiene que poner los mismos puntos. No toca
el viaje del día: solo la ruta y la altura. Sale a internet únicamente cuando se toca el botón, con
el nombre de usuario que escribió el piloto (la API pública no pide clave)."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .core import DATA_DIR

URL = "https://www.simbrief.com/api/xml.fetcher.php?username=%s&json=1"
CONFIG_FILE = os.path.join(DATA_DIR, "simbrief.json")      # {"usuario", "plan"}
TIMEOUT_S = 15


class SimbriefError(Exception):
    """Motivo para mostrarle al usuario."""


def pedir(usuario, abrir=None):
    usuario = str(usuario or "").strip()[:60]
    if not usuario:
        raise SimbriefError("Escribe tu usuario de simBrief.")
    req = urllib.request.Request(URL % urllib.parse.quote(usuario, safe=""), headers={"User-Agent": "Mozilla/5.0"})
    try:
        with (abrir or urllib.request.urlopen)(req, timeout=TIMEOUT_S) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            raise SimbriefError("simBrief no encontró un plan para el usuario %s." % usuario)
        raise SimbriefError("simBrief respondió con error %d." % e.code)
    except (urllib.error.URLError, OSError, ValueError):
        raise SimbriefError("No pude conectarme a simBrief.")
    if not isinstance(datos, dict):
        raise SimbriefError("simBrief mandó un plan que no entiendo.")
    return datos


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _dic(v):
    return v if isinstance(v, dict) else {}      # un campo vacío llega como lista


def convertir(ofp):
    """Lo que la app usa del plan."""
    g, o, d = _dic(ofp.get("general")), _dic(ofp.get("origin")), _dic(ofp.get("destination"))
    origen, destino = str(o.get("icao_code") or "").upper(), str(d.get("icao_code") or "").upper()
    lat, lon = _num(d.get("pos_lat")), _num(d.get("pos_long"))
    if not origen or not destino or lat is None or lon is None:
        raise SimbriefError("El plan de simBrief no trae origen y destino.")
    fijos = _dic(ofp.get("navlog")).get("fix") or []
    if isinstance(fijos, dict):          # con un solo fijo, simBrief manda un objeto
        fijos = [fijos]
    puntos = []
    for f in fijos:
        la, lo, ident = _num(f.get("pos_lat")), _num(f.get("pos_long")), str(f.get("ident") or "").upper()
        if la is None or lo is None or f.get("type") == "apt" or ident in ("", "TOC", "TOD", origen, destino):
            continue
        puntos.append({"id": ident, "lat": la, "lon": lo, "via": str(f.get("via_airway") or "DCT").upper(),
                       "alt_ft": _num(f.get("altitude_feet")),
                       "sid_star": str(f.get("is_sid_star")) == "1"})
    texto = lambda v: v.strip() if isinstance(v, str) else ""  # noqa: E731
    return {"origen": origen, "destino": destino, "dest_lat": lat, "dest_lon": lon,
            "pista_salida": texto(o.get("plan_rwy")), "pista_llegada": texto(d.get("plan_rwy")),
            "vuelo": texto(g.get("icao_airline")) + texto(g.get("flight_number")),
            "indice": texto(g.get("costindex")), "crucero_ft": _num(g.get("initial_altitude")),
            "airac": texto(_dic(ofp.get("params")).get("airac")), "waypoints": puntos}


def leer():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return _dic(json.load(f))
    except (OSError, ValueError):
        return {}


def guardar(usuario, plan):
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"usuario": usuario, "plan": plan}, f)
    os.replace(tmp, CONFIG_FILE)


def dictado(plan):
    """El plan partido como se teclea en el FMC o el MCDU: extremos, salida, un paso por aerovía, llegada."""
    pasos = []

    def paso(haz, sale, falla):
        pasos.append({"haz": haz, "sale": sale, "falla": falla})
    paso("En la página de inicio (INIT en el Airbus, RTE en el Boeing) pon origen %s y destino %s."
         % (plan["origen"], plan["destino"]) + (" Vuelo %s." % plan["vuelo"] if plan["vuelo"] else ""),
         "Los dos aeropuertos quedan puestos.", "En el Airbus van juntos: %s/%s." % (plan["origen"], plan["destino"]))
    if plan["crucero_ft"]:
        paso("Altura de crucero: %d." % round(plan["crucero_ft"] / 100)
             + (" Cost index: %s." % plan["indice"] if plan["indice"] else ""),
             "Queda la altura de crucero.", "En el Airbus está en INIT y en el Boeing en PERF INIT.")
    ps = plan["waypoints"]
    i = 0
    while i < len(ps) and ps[i]["sid_star"]:
        i += 1
    j = len(ps)
    while j > i and ps[j - 1]["sid_star"]:
        j -= 1
    otra = "Si no aparece, tu avión tiene datos de otra fecha: escoge la más parecida que termine en el mismo punto."
    if i or plan["pista_salida"]:
        paso("Salida de %s:" % plan["origen"] + (" pista %s" % plan["pista_salida"] if plan["pista_salida"] else "")
             + (", SID %s, hasta %s" % (ps[i - 1]["via"], ps[i - 1]["id"]) if i else "") + ".",
             "La salida queda en el plan.", otra)
    k = i
    while k < j:
        via, fin = ps[k]["via"], k
        while via != "DCT" and fin + 1 < j and ps[fin + 1]["via"] == via:
            fin += 1
        no = "Si no lo acepta, tu avión tiene datos de otra fecha: pon el punto siguiente y sigue."
        if via == "DCT":
            paso("Directo a %s." % ps[k]["id"], "%s queda en la lista." % ps[k]["id"], no)
        else:
            paso("Aerovía %s hasta %s." % (via, ps[fin]["id"]), "%s queda en la lista." % ps[fin]["id"],
                 "Si no conoce la aerovía, pon los puntos uno por uno: %s." % ", ".join(p["id"] for p in ps[k:fin + 1]))
        k = fin + 1
    if j < len(ps) or plan["pista_llegada"]:
        paso("Llegada a %s:" % plan["destino"] + (" pista %s" % plan["pista_llegada"] if plan["pista_llegada"] else "")
             + (", STAR %s, desde %s" % (ps[j]["via"], ps[j]["id"]) if j < len(ps) else "") + ".",
             "La llegada queda en el plan. Revisa que no quede ninguna discontinuidad.", otra)
    return pasos
