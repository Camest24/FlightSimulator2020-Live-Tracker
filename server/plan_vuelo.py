"""Plan de vuelo del tramo que toca (2026-12-22): el usuario hace las cuentas de un despachador
(combustible y pesos) a mano y la app le dice cuáles están bien. Quiere aprender, así que la
respuesta solo se da si la pide.

Vive dentro del tramo, en data/despacho.json (`tramo["plan"]`): si el tramo cambia de aeropuertos
(un imprevisto, otro viaje) el plan viejo deja de valer solo (`par`). Nada de esto impide volar ni
toca el simulador: poner el combustible y la carga en el avión es de server/cargar_avion.py.

Las funciones son puras: reciben el estado y devuelven uno nuevo; guarda quien llama.
"""
import copy
import random
import re

from . import despacho, flota
from . import especiales
from .pasajeros import asientos_de, ocupacion_para

KG_PAX = 105              # pasajero con maletas: los 230 lb con que la cabina cuenta pasajeros por peso
KG_GAL = 3.04             # Jet A-1, igual que en despacho.calcular_combustible_y_pesos
RODEO = 1.05              # las aerovías no van en línea recta

# Por tipo: vacío, máximo sin combustible, máximo al despegar, máximo al aterrizar (kg), consumo en
# crucero (kg por milla) y consumo por hora en espera. Son cifras típicas publicadas y
# redondeadas, no las de tu avión exacto: la página lo dice.
PESOS = {
    "AT46": (11700, 16700, 18600, 18300, 2.4, 500), "AT76": (13500, 20800, 23000, 22350, 2.7, 600),
    "E170": (21100, 30900, 37200, 33300, 4.0, 1400), "E175": (21900, 32000, 38790, 34000, 4.3, 1500),
    "A20N": (44300, 64300, 79000, 67400, 4.2, 2200), "A320": (42600, 62500, 77000, 66000, 5.0, 2400),
    "A03N": (33900, 38000, 56300, 50000, 3.7, 2000),      # pesos de su flight_model.cfg; el consumo, a ojo
    "A321": (48500, 73800, 93500, 77800, 5.9, 2800), "B737": (37600, 54700, 70080, 58060, 4.7, 2200),
    "B738": (41400, 62700, 79000, 66360, 5.1, 2400), "A310": (80800, 113000, 150000, 123000, 10.0, 4500),
    "A332": (120000, 170000, 242000, 182000, 12.5, 5200), "A333": (124500, 175000, 242000, 187000, 13.0, 5500),
    "A339": (132000, 181000, 251000, 191000, 11.5, 4900), "A343": (130200, 183000, 276500, 192000, 14.5, 5800),
    "A346": (177800, 251000, 380000, 265000, 18.5, 8000), "A359": (142400, 195700, 280000, 207000, 12.5, 5200),
    "A35K": (155000, 223000, 316000, 236000, 14.5, 6000), "A388": (277000, 369000, 575000, 394000, 26.0, 11500),
    "B744": (178800, 251300, 396900, 295700, 22.0, 9500), "B748": (214500, 295300, 447700, 312100, 21.5, 9500),
    "B77W": (167800, 237700, 351500, 251300, 16.5, 7000), "B788": (120000, 161000, 227900, 172400, 10.7, 4500),
    "B789": (129000, 181400, 254000, 192800, 11.7, 5000), "B78X": (135500, 192800, 254000, 201800, 12.3, 5300),
    "C25C": (4700, 5670, 7760, 7110, 1.1, 450), "B350": (4500, 5670, 6800, 6800, 1.1, 280),
    "PC12": (2950, 4100, 4740, 4500, 0.7, 180), "GLF6": (24500, 27440, 45180, 37880, 2.5, 1300),
}
# clave, nombre, máximo que no se puede pasar
CASILLAS = (("viaje", "Viaje"), ("impr", "Imprevistos"), ("alt", "Ir al alterno"), ("res", "Reserva final"),
            ("tot", "Total"), ("zfw", "Sin combustible"), ("tow", "Al despegar"), ("ldw", "Al aterrizar"))
COMBUSTIBLE = ("viaje", "impr", "alt", "res", "tot")
# Las que calcula la app, con lo que necesita cada una. Antes se escribían las ocho: corregir el viaje
# dañaba imprevistos, total y los dos pesos, y el usuario veía rojo lo que ya había dejado bien. Las
# cuatro que llena él no dependen de ninguna otra, así que una casilla buena se queda buena.
SUMAS = {"impr": ("viaje",), "tot": ("viaje", "alt", "res"), "tow": ("viaje", "alt", "res", "zfw"),
         "ldw": ("viaje", "alt", "res", "zfw")}


class PlanError(Exception):
    """Algo que el usuario tiene que saber. `codigo` HTTP para la respuesta."""

    def __init__(self, motivo, codigo=400):
        super().__init__(motivo)
        self.codigo = codigo


def _miles(n):
    return "{:,}".format(int(round(n))).replace(",", ".")


def _redondo(x, paso):
    return int(round(x / float(paso)) * paso)


def par(t):
    return "%s-%s" % (t.get("origen"), t.get("destino"))


def tramo_actual(est):
    if not despacho.viaje_activo(est):
        return None
    return est["viaje"]["tramos"][est.get("tramo", 0)]


def clave(est):
    """Identifica el tramo que se está planeando: la página la devuelve al guardar, para que una
    pantalla vieja (el iPad con el tramo anterior) no escriba en el de ahora."""
    t = tramo_actual(est)
    return "%s|%s|%s" % (est.get("tramo", 0), t.get("vuelo"), par(t)) if t else None


def alterno(destino, origen, tipo, candidatos, internacional=False):
    """El aeropuerto más cercano al destino donde ese avión puede aterrizar, a 20 NM o más (más
    cerca comparte el mal tiempo). En un vuelo internacional, primero uno grande a 300 NM o menos:
    hay aduana y migración para los pasajeros. None si no hay ninguno a 500 NM."""
    pista = flota.TIPOS[tipo]["pista_m"]
    mejor = None
    for a in candidatos:
        if a["icao"] in (destino["icao"], origen) or (a.get("pista_max_m") or 0) < pista:
            continue
        if a.get("tipo") not in ("large_airport", "medium_airport"):
            continue
        d = despacho.distancia_nm(destino, a)
        orden = (not (internacional and a["tipo"] == "large_airport" and d <= 300), d)
        if 20 <= d <= 500 and (mejor is None or orden < mejor[0]):
            mejor = (orden, a)
    return {"icao": mejor[1]["icao"], "nombre": mejor[1].get("ciudad") or mejor[1].get("nombre") or mejor[1]["icao"],
            "nm": max(1, round(mejor[0][1]))} if mejor else None


def candidatos_alterno(nav_airports=()):
    """Los aeropuertos de las redes y, si la base completa ya cargó, los demás con vuelos de
    aerolínea: a un Cancún-Medellín le salía de alterno La Dorada, que es la base militar de
    Palanquero (pista larga, pero ninguna aerolínea la usa)."""
    vistos = {i: dict(a, icao=i) for i, a in despacho.AEROPUERTOS.items()}
    for x in nav_airports or ():
        if x.get("type") in ("large_airport", "medium_airport") and x.get("comercial") is not False \
                and x["icao"] not in vistos:
            vistos[x["icao"]] = {"icao": x["icao"], "nombre": x["name"], "ciudad": x.get("city") or "", "lat": x["lat"],
                                 "lon": x["lon"], "tipo": x["type"],
                                 "pista_max_m": max([r.get("len_m", 0) for r in x.get("runways", [])] or [0])}
    return vistos.values()


def datos(est, buscar_ap, candidatos, especial=None):
    """Lo que hace falta para las cuentas. None si no hay tramo o del avión no hay cifras."""
    t = tramo_actual(est)
    tipo = (est.get("viaje") or {}).get("tipo") if t else None
    if tipo not in PESOS:
        return None
    vacio, mzfw, mtow, mlw, kg_nm, kg_h = PESOS[tipo]
    nm = _redondo((t.get("dist_nm") or 0) * RODEO, 5)
    dest = buscar_ap(t["destino"])
    if dest is None and t.get("destino_lat") is not None:
        dest = {"icao": t["destino"], "lat": t["destino_lat"], "lon": t["destino_lon"]}
    if not nm or dest is None:
        return None
    paso = 50 if kg_h >= 1000 else 10
    pais_o, pais_d = (buscar_ap(t["origen"]) or {}).get("pais"), dest.get("pais")
    d = {"tipo": tipo, "tipo_nombre": flota.TIPOS[tipo]["nombre"], "pista_m": flota.TIPOS[tipo]["pista_m"],
         "nm": nm, "kg_nm": kg_nm, "kg_h": kg_h, "subida_kg": max(paso, _redondo(kg_h * .1, paso)),
         "rodaje_kg": max(paso, _redondo(kg_h * .1, paso)), "vacio_kg": vacio, "mzfw": mzfw, "mtow": mtow, "mlw": mlw,
         "alterno": alterno(dest, t["origen"], tipo, candidatos, bool(pais_o and pais_d and pais_o != pais_d))}
    # La carga que cabe: en un viaje al límite del alcance, un despachador deja asientos vacíos o
    # carga en tierra. Si no, la respuesta buena se pasaría del máximo y no habría cómo firmar.
    comb = _bien(d, {}, 0)
    cabe = min(mzfw - vacio, mtow - vacio - comb["tot"] + d["rodaje_kg"],
               mlw - vacio - comb["tot"] + d["rodaje_kg"] + comb["viaje"])
    carga = t.get("carga")
    if t.get("pax_evento") is not None:      # evento: la gente y la carga las dijo el piloto
        d["pax"] = max(0, min(t["pax_evento"], int(cabe // KG_PAX))) or None
        d["extra_kg"] = max(0, min(int((carga or {}).get("kg") or 0), int(cabe) - (d["pax"] or 0) * KG_PAX))
        d["carga_kg"] = (d["pax"] or 0) * KG_PAX + d["extra_kg"]
        if d["pax"] is None:                 # sin nadie, el plan habla de la carga
            d.update(carga=(carga or {}).get("nombre"), sin_gente=True)
    elif carga:
        d["carga_kg"] = max(0, min(int(carga["kg"]), int(cabe)))
        d["carga"] = carga.get("nombre")
    else:
        # Fijo para el tramo: al reabrir no puede cambiar la cuenta a la mitad
        # (`std_base`: la hora con que nació, aunque el horario se haya corrido después)
        lo, hi = ((especiales.CATALOGO.get((especial or {}).get("clave")) or {}).get("ocupacion")
                  or ocupacion_para(t.get("std_base", t.get("std"))))
        quieren = int(len(asientos_de(tipo)) * random.Random("plan|" + str(clave(est))).uniform(lo, hi))
        # Con el plan empezado mandan los que ya contaste: saber después que es Navidad no lo cambia
        puestos = del_tramo(t).get("pax")
        d["pax"] = max(0, min(quieren if puestos is None else puestos, int(cabe // KG_PAX)))
        d["carga_kg"] = d["pax"] * KG_PAX
    return d


def _bien(d, v, carga_kg):
    """El valor bueno de cada casilla. Las que salen de otra usan la tuya (`v`): si el viaje te dio
    un poco distinto, los imprevistos son el 5 % del tuyo."""
    o = {"viaje": d["nm"] * d["kg_nm"] + d["subida_kg"]}
    o["impr"] = v.get("viaje", o["viaje"]) * .05
    # Sin un alterno cerca (una isla) se lleva una hora más de vuelo
    o["alt"] = d["alterno"]["nm"] * d["kg_nm"] + d["subida_kg"] if d["alterno"] else d["kg_h"]
    o["res"] = d["kg_h"] / 2.0
    o["tot"] = sum(v.get(k, o[k]) for k in ("viaje", "impr", "alt", "res")) + d["rodaje_kg"]
    o["zfw"] = d["vacio_kg"] + carga_kg
    o["tow"] = v.get("zfw", o["zfw"]) + v.get("tot", o["tot"]) - d["rodaje_kg"]
    o["ldw"] = v.get("tow", o["tow"]) - v.get("viaje", o["viaje"])
    return {k: int(round(x)) for k, x in o.items()}


def _formula(d, k):
    alt = d["alterno"]
    return {
        "viaje": "%s NM × %s kg, más %s kg de la subida" % (_miles(d["nm"]), str(d["kg_nm"]).replace(".", ","), _miles(d["subida_kg"])),
        "impr": "5 % del viaje",
        "alt": ("%d NM hasta %s × %s kg, más %s kg de la subida" % (alt["nm"], alt["nombre"], str(d["kg_nm"]).replace(".", ","), _miles(d["subida_kg"]))
                if alt else "No hay alterno cerca: una hora más, %s kg" % _miles(d["kg_h"])),
        "res": "30 minutos a %s kg por hora" % _miles(d["kg_h"]),
        "tot": "Todo lo de arriba más %s kg de rodaje" % _miles(d["rodaje_kg"]),
        "zfw": "Avión vacío más %s" % ("la carga" if d.get("carga") else "los pasajeros y la carga" if d.get("extra_kg") else "los pasajeros"),
        "tow": "Sin combustible más el total, menos el rodaje",
        "ldw": "Al despegar menos el viaje"}[k]


PARA_QUE = {"viaje": "Lo que gastas hasta llegar", "impr": "Por si hay viento en contra o un desvío", "alt": "Por si no puedes aterrizar en tu destino",
            "res": "La que nunca se toca", "tot": "Lo que cargas en el avión", "zfw": "El avión lleno, sin gasolina",
            "tow": "Lo que pesas en la pista", "ldw": "Lo que pesas al llegar"}


def ayudas(d):
    """Lo que se lee bajo cada casilla vacía: para qué es y cómo se saca."""
    return {k: "%s. %s." % (PARA_QUE[k], _formula(d, k)) for k, _ in CASILLAS}


def _cuanto(x, bien, peso):
    """Qué tan lejos quedó, en palabras: no es igual pasarse por poco que ponerle un cero de más."""
    r = x / float(max(1, bien))
    if r >= 2:
        return "Muchísimo: unas %d veces lo que toca" % round(r)
    if r > 1:
        return "Es mucho" if r > (1.05 if peso else 1.25) else "Un poco alto"
    if r <= .5:
        return "Poquísimo: ni la mitad de lo que toca" if r < .45 else "Muy poco: la mitad de lo que toca"
    return "Es poco" if r < (.95 if peso else .8) else "Un poco bajo"


def _entero(x):
    """Lo que se escribió en una casilla ("5.018", "5018 kg") o None."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return int(round(x)) if 0 <= x < 10 ** 7 else None
    s = re.sub(r"\D", "", str(x))
    return int(s) if s and len(s) <= 7 else None


def revisar(d, valores):
    """Revisa las cuentas. {clave: {estado: falta|bien|alto|bajo|excede, texto}}, "todo_bien" y
    "valores" (los tuyos y las sumas de la app, que esperan a que estén bien los que usan)."""
    v = {k: _entero((valores or {}).get(k)) for k, _ in CASILLAS}
    maximos = {"zfw": d["mzfw"], "tow": d["mtow"], "ldw": d["mlw"]}
    buenos, out = {}, {}
    for k, _ in CASILLAS:
        bien = _bien(d, buenos, d["carga_kg"])[k]
        if k in SUMAS:
            v[k] = bien if all(q in buenos for q in SUMAS[k]) else None
        x, f = v[k], _formula(d, k)
        margen = max(20, bien * (.03 if k in COMBUSTIBLE else .005))
        if x is None:
            out[k] = {"estado": "falta", "texto": ayudas(d)[k]}
        elif k in SUMAS and k in maximos and x > maximos[k]:
            out[k] = {"estado": "excede", "texto": "Pasa del máximo, %s kg. Ajusta un poco tus números hacia abajo." % _miles(maximos[k])}
        elif k in maximos and x > maximos[k]:
            out[k] = {"estado": "excede", "texto": "%s. El máximo es %s kg. %s." % (_cuanto(x, bien, True) if x > bien else "No cabe", _miles(maximos[k]), f)}
        elif abs(x - bien) <= margen:
            out[k] = {"estado": "bien", "texto": "Bien" + (". Máximo %s kg" % _miles(maximos[k]) if k in maximos else "")}
            buenos[k] = x
        else:
            out[k] = {"estado": "alto" if x > bien else "bajo", "texto": "%s. %s." % (_cuanto(x, bien, k not in COMBUSTIBLE), f)}
    return {"casillas": out, "todo_bien": all(c["estado"] == "bien" for c in out.values()), "valores": v}


def respuesta(d):
    return _bien(d, {}, d["carga_kg"])


def del_tramo(t):
    """El plan guardado, si todavía es de este origen y destino."""
    p = (t or {}).get("plan")
    return p if isinstance(p, dict) and p.get("par") == par(t) else {}


def _limpiar_puntos(puntos):
    """Los puntos que manda la página, con números de verdad y dentro de lo que vuela un avión."""
    out = []
    for p in puntos if isinstance(puntos, list) else ():
        try:
            q = {"id": str(p.get("id") or "")[:24], "lat": round(float(p["lat"]), 5), "lon": round(float(p["lon"]), 5),
                 "ft": int(p["ft"]), "kt": int(p["kt"]), "tuyo": bool(p.get("tuyo"))}
            if p.get("mio"):             # lo moviste a mano en el mapa: al reabrir no lo recoloca la app
                q["mio"] = True
            if p.get("proc") in ("s", "l"):   # de la salida (SID) o la llegada publicada, no de la ruta
                q["proc"] = p["proc"]
            if p.get("max"):             # «a tantos pies o menos» de la carta: lo respeta el piloto automático
                q["max"] = int(p["max"])
            if p.get("min"):
                q["min"] = int(p["min"])
            if p.get("alt"):             # la altura que traía la ruta del juego o de simBrief
                q["alt"] = int(p["alt"])
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            raise PlanError("Un punto de la ruta llegó mal.")
        if not (abs(q["lat"]) <= 90 and abs(q["lon"]) <= 180 and 0 <= q["ft"] <= 60000 and 40 <= q["kt"] <= 600):
            raise PlanError("La altura o la velocidad de %s no puede ser." % (q["id"] or "un punto"))
        out.append(q)
    if len(out) > 200:
        raise PlanError("La ruta tiene demasiados puntos.")
    return out


def firmar_papel(est):
    """Acepta la asignación. None si ya estaba firmada o no hay papel."""
    v = est.get("viaje") if despacho.viaje_activo(est) else None
    if not v or not v.get("papel") or v["papel"].get("firmado"):
        return None
    est = copy.deepcopy(est)
    est["viaje"]["papel"]["firmado"] = True
    return est


def guardar(est, cambios, d):
    """Mezcla lo que mandó la página en el plan del tramo. `cambios`: valores, pistas, puntos,
    crucero, respuesta (llenar las casillas), firmar. Cambiar algo de un plan firmado le quita
    la firma, menos otra pista (`cambio_pista`): el peso es el mismo y puede pasar en pleno vuelo. PlanError si algo no se puede."""
    est = copy.deepcopy(est)
    t = tramo_actual(est)
    if t is None:
        raise PlanError("No tienes un vuelo asignado.", 409)
    if d is None:
        raise PlanError("No tengo los pesos de este avión.", 409)
    p = dict(del_tramo(t), par=par(t))
    if d.get("pax") is not None:
        p.setdefault("pax", d["pax"])
    antes = copy.deepcopy(p)
    if cambios.get("respuesta"):
        p["valores"], p["con_ayuda"] = respuesta(d), True
    elif isinstance(cambios.get("valores"), dict):
        p["valores"] = revisar(d, cambios["valores"])["valores"]
    if isinstance(cambios.get("pistas"), dict):
        for k in ("salida", "llegada"):
            x = cambios["pistas"].get(k)
            if isinstance(x, str) and re.fullmatch(r"\d{1,2}[LCRW]?|[NSEW]{1,2}", x):
                p["pista_" + k] = x
    if cambios.get("puntos") is not None:
        p["puntos"] = _limpiar_puntos(cambios["puntos"])
    if isinstance(cambios.get("aprox"), str) and cambios["aprox"] != (p.get("aprox") or ""):
        p["aprox"] = cambios["aprox"][:40]
    if isinstance(cambios.get("cartas"), dict):     # las cartas elegidas a mano; vacía = la que escoja la app
        p["cartas"] = {k: str(v)[:40] for k, v in cambios["cartas"].items() if k in ("sal", "star", "app") and v}
    if cambios.get("crucero") is not None:
        c = _entero(cambios["crucero"])
        if c is None or not 1000 <= c <= 60000:
            raise PlanError("Esa altura de crucero no puede ser.")
        p["crucero"] = c
    igual = ("valores", "crucero") if cambios.get("cambio_pista") else ()
    if p != antes and not (igual and all(p.get(k) == antes.get(k) for k in igual)):
        p.pop("firmado", None)
    if cambios.get("firmar"):
        faltan = [] if revisar(d, p.get("valores"))["todo_bien"] else ["el peso"]
        if not (p.get("pista_salida") and p.get("pista_llegada")):
            faltan.append("las pistas")
        if faltan:
            raise PlanError("Antes de firmar te falta: %s." % " y ".join(faltan))
        p["firmado"] = True
    t["plan"] = p
    return est


def comparar(t, vuelo):
    """Al terminar el tramo: lo que calculaste contra lo que gastó el avión. None sin plan firmado."""
    p = del_tramo(t)
    if not p.get("firmado"):
        return None
    gal = vuelo.get("fuel_used_gal")
    return {"viaje_kg": p["valores"]["viaje"], "gastado_kg": round(gal * KG_GAL) if gal else None,
            "con_ayuda": bool(p.get("con_ayuda")), "vuelo": t.get("vuelo")}
