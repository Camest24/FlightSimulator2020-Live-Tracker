# ----------------------------------------------------------------------------
# SimBrief (Fase 5 del plan de cabina)
# ----------------------------------------------------------------------------
# Trae el último plan (OFP) que el usuario armó en simbrief.com, con su nombre de usuario,
# y lo convierte en un viaje del despacho de un solo tramo: origen, destino, número de
# vuelo, avión, pasajeros, crucero y la ruta (los fijos del navlog) para el mapa.
#
# Es lo único del modo aerolínea que sale a internet, y solo cuando se toca el botón. La
# API pública es https://www.simbrief.com/api/xml.fetcher.php?username=...&json=1 (no
# pide clave). El usuario se guarda en data/simbrief.json para no escribirlo cada vez.

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .core import DATA_DIR
from .flota import TIPOS, normalizar_tipo

URL = "https://www.simbrief.com/api/xml.fetcher.php?username=%s&json=1"
CONFIG_FILE = os.path.join(DATA_DIR, "simbrief.json")
TIMEOUT_S = 15


class SimbriefError(Exception):
    """Motivo para mostrarle al usuario."""


def pedir(usuario, abrir=urllib.request.urlopen):
    usuario = (usuario or "").strip()
    if not usuario:
        raise SimbriefError("Escribe tu usuario de SimBrief.")
    req = urllib.request.Request(URL % urllib.parse.quote(usuario), headers={"User-Agent": "MSFS-Live-Tracker"})
    try:
        with abrir(req, timeout=TIMEOUT_S) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            raise SimbriefError("SimBrief no encontró un plan para el usuario %s." % usuario)
        raise SimbriefError("SimBrief respondió con error %d." % e.code)
    except (urllib.error.URLError, OSError, ValueError):
        raise SimbriefError("No pude conectarme a SimBrief (¿hay internet?).")
    fetch = datos.get("fetch") or {}
    if str(fetch.get("status", "Success")).lower() != "success":
        raise SimbriefError("SimBrief: %s" % fetch.get("status"))
    return datos


def _num(v, defecto=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return defecto


def convertir(ofp):
    """Lo que la app usa del OFP."""
    g, o, d = ofp.get("general") or {}, ofp.get("origin") or {}, ofp.get("destination") or {}
    av, t, w = ofp.get("aircraft") or {}, ofp.get("times") or {}, ofp.get("weights") or {}
    origen, destino = (o.get("icao_code") or "").upper(), (d.get("icao_code") or "").upper()
    if not origen or not destino:
        raise SimbriefError("El plan de SimBrief no trae origen y destino.")
    fijos = (ofp.get("navlog") or {}).get("fix") or []
    if isinstance(fijos, dict):          # con un solo fijo, SimBrief manda un objeto
        fijos = [fijos]
    puntos = []
    for f in fijos:
        lat, lon = _num(f.get("pos_lat")), _num(f.get("pos_long"))
        ident = f.get("ident") or ""
        if lat is None or lon is None or f.get("type") == "apt" or ident in ("TOC", "TOD", origen, destino):
            continue
        puntos.append({"id": ident, "lat": lat, "lon": lon})
    tipo = normalizar_tipo(av.get("icaocode") or "", av.get("name") or "")
    aerolinea, numero = (g.get("icao_airline") or "").upper(), g.get("flight_number") or ""
    pax = _num(w.get("pax_count"))
    return {
        "origen": origen, "destino": destino,
        "vuelo": ("%s %s" % (aerolinea, numero)).strip() or None,
        "icao_aerolinea": aerolinea or None,
        "tipo": tipo, "tipo_nombre": (TIPOS.get(tipo) or {}).get("nombre") or av.get("name") or av.get("icaocode"),
        "pax": int(pax) if pax is not None else None,
        "crucero_ft": _num(g.get("initial_altitude")),
        "bloque_min": round(_num(t.get("est_block"), 0) / 60) or None,
        "dist_nm": _num(g.get("route_distance")) or _num(g.get("air_distance")),
        "ruta": g.get("route") or "",
        "waypoints": puntos,
    }


def usuario_guardado(ruta=None):
    try:
        with open(ruta or CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f).get("usuario") or ""
    except (OSError, ValueError):
        return ""


def guardar_usuario(usuario, ruta=None):
    ruta = ruta or CONFIG_FILE
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"usuario": usuario}, f)
    os.replace(tmp, ruta)
