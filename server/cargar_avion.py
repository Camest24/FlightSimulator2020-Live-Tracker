"""Poner en MSFS el combustible y la carga del plan firmado (2026-12-22, lo pidió el usuario: los
calcula en la app y no quiere volver a escribirlos en el juego).

Aquí se decide cuándo, cómo se reparte y si quedó. Al simulador se llega por `mando` (`_Mando` en
app.py, con `leer` y `escribir`). La librería dice que sí a cualquier escritura, así que solo se
cree lo que se vuelve a leer unos segundos después: hay aviones con su propio sistema de
combustible que lo ignoran o lo pisan. Si no quedó, se devuelve lo que había.
"""
import time

from . import cargar_propios, despacho, flota, plan_vuelo

LB_KG = 2.20462
LB_GAL = 6.7                 # Jet A-1, si el avión no dice el suyo
ESPERA_S = 4                 # lo que se espera antes de comprobar
NM_ORIGEN = 5                # más lejos, ese avión no está en la puerta de este vuelo
PILOTOS = 2                  # estaciones 1 y 2: la carga del plan no los incluye
CAMARAS_EN_VUELO = range(2, 11)   # CAMERA STATE del SDK: 11 en adelante son esperas, mapa y menús
ALAS = ("LEFT_AUX", "RIGHT_AUX", "LEFT_TIP", "RIGHT_TIP", "LEFT_MAIN", "RIGHT_MAIN")
CENTRO = ("CENTER", "CENTER2", "CENTER3", "EXTERNAL1", "EXTERNAL2")
_NEO = {"A19N": "A319", "A20N": "A320", "A21N": "A321", "B38M": "B738"}


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) < 1e9 else None


def pedido(est, d):
    """{comb_kg, carga_kg, pax, zfw_kg} del plan firmado del tramo que toca, o None."""
    p = plan_vuelo.del_tramo(plan_vuelo.tramo_actual(est))
    if not d or not p.get("firmado") or not (p.get("valores") or {}).get("tot"):
        return None
    return {"comb_kg": p["valores"]["tot"], "carga_kg": d["carga_kg"], "pax": 0 if d.get("sin_gente") else d.get("pax"), "zfw_kg": p["valores"].get("zfw") or d["vacio_kg"] + d["carga_kg"]}


def por_que_no(est, s, solo=False):
    """None si se puede cargar ahora, o el motivo. `solo`: lo hace la app sin que se lo pidan, así
    que además tiene que estar en el aeropuerto de salida."""
    if not s.get("connected") or s.get("sin_posicion") or s.get("lat") is None:
        return "Primero abre el vuelo en MSFS."
    if not s.get("on_ground") or (s.get("gs") or 0) > 1:
        return "Solo se puede cargar con el avión quieto en tierra."
    v = est["viaje"]
    hay = flota.normalizar_tipo(s.get("ac_icao") or "", s.get("aircraft") or "")
    if hay is None or _NEO.get(hay, hay) != _NEO.get(v.get("tipo"), v.get("tipo")) or despacho.avion_ajeno(v, s):
        return "El avión que tienes cargado no es el del plan."
    if solo:
        t = plan_vuelo.tramo_actual(est)
        # Los de fábrica (Seattle, Hamburgo) no están en las redes, pero el tramo trae dónde quedan
        ap = despacho.aeropuerto(t["origen"]) or ({"lat": t["origen_lat"], "lon": t["origen_lon"]} if t.get("origen_lat") is not None else None)
        if ap is None or despacho.distancia_nm(ap, s) > NM_ORIGEN:
            return "El avión no está en el aeropuerto de salida."
    return None


def en_el_avion(mando):
    """¿Ya se está en el avión y no en el mapa ni en la pantalla de carga? Sin dato, se cree que sí."""
    c = _leer(mando, "CAMERA STATE")
    return c is None or int(c) in CAMARAS_EN_VUELO


def _leer(mando, nombre):
    """Una lectura suelta puede no llegar a tiempo; faltando un tanque quedaría un ala más pesada."""
    for _ in range(3):
        x = _num(mando.leer(nombre))
        if x is not None:
            return x
    return None


def repartir_combustible(gal, cap):
    """Primero las alas, parejas, y lo que sobra al centro, como se carga un avión de verdad."""
    out = {t: 0.0 for t in cap}
    for grupo in (ALAS, CENTRO):
        g = [t for t in grupo if t in cap]
        total = sum(cap[t] for t in g)
        va = min(gal, total)
        for t in g:
            out[t] = va * cap[t] / total
        gal -= va
    return out


def _escribir(mando, patron, valores):
    for k, x in valores.items():
        mando.escribir(patron % k, x)


def _combustible(mando, kg, dormir):
    """'bien', 'no_cabe' o 'no'."""
    densidad = _leer(mando, "FUEL_WEIGHT_PER_GALLON")
    gal = kg * LB_KG / (densidad if densidad and 5 <= densidad <= 8 else LB_GAL)
    cap = {t: _leer(mando, "FUEL_TANK_%s_CAPACITY" % t) for t in ALAS + CENTRO}
    cap = {t: c for t, c in cap.items() if c and c > .5}
    total = _leer(mando, "FUEL_TOTAL_CAPACITY")
    if not cap or any(t.replace("LEFT", "RIGHT") not in cap for t in cap if "LEFT" in t) \
            or any(t.replace("RIGHT", "LEFT") not in cap for t in cap if "RIGHT" in t) \
            or (total and abs(sum(cap.values()) - total) > total * .05):
        return "no"                      # sus tanques no se ven completos: no se toca nada
    if gal > sum(cap.values()):
        return "no_cabe"
    antes = {t: _leer(mando, "FUEL_TANK_%s_QUANTITY" % t) for t in cap}
    if None in antes.values():
        return "no"
    _escribir(mando, "FUEL_TANK_%s_QUANTITY", repartir_combustible(gal, cap))
    dormir(ESPERA_S)
    hay = _leer(mando, "FUEL_TOTAL_QUANTITY")
    if hay is not None and abs(hay - gal) <= max(5, gal * .02):
        return "bien"
    _escribir(mando, "FUEL_TANK_%s_QUANTITY", antes)
    return "no"


def _balance_malo(mando):
    cg, adel, atras = (_leer(mando, n) for n in ("CG_PERCENT", "CG_FWD_LIMIT", "CG_AFT_LIMIT"))
    return None not in (cg, adel, atras) and adel < atras and not adel <= cg <= atras


def _carga(mando, kg, dormir):
    """'bien', 'balance' o 'no'. Se mantiene el reparto que ya traía el avión, que está balanceado."""
    n = int(_leer(mando, "PAYLOAD_STATION_COUNT") or 0)
    antes = {i: _leer(mando, "PAYLOAD_STATION_WEIGHT:%d" % i) for i in range(PILOTOS + 1, min(n, 40) + 1)}
    if not antes or None in antes.values():
        return "no"
    lb, con_peso = kg * LB_KG, [i for i, x in antes.items() if x > 0]
    # Con casi todo vacío no hay reparto que copiar: parejo
    base = antes if len(con_peso) * 2 >= len(antes) else {i: 1.0 for i in antes}
    total, malo = sum(max(0, x) for x in base.values()), _balance_malo(mando)
    _escribir(mando, "PAYLOAD_STATION_WEIGHT:%d", {i: lb * max(0, x) / total for i, x in base.items()})
    dormir(ESPERA_S)
    hay = [_leer(mando, "PAYLOAD_STATION_WEIGHT:%d" % i) for i in antes]
    quedo = "no" if None in hay or abs(sum(hay) - lb) > max(50, lb * .02) else "bien"
    if quedo == "bien" and not malo and _balance_malo(mando):
        quedo = "balance"
    if quedo != "bien":
        _escribir(mando, "PAYLOAD_STATION_WEIGHT:%d", antes)
    return quedo


def es_pmdg(s):
    return "PMDG" in str((s or {}).get("aircraft") or "").upper()


def listo(mando, s):
    """El PMDG se carga por su computador, que en frío está apagado: se espera a que tenga corriente."""
    return not es_pmdg(s) or cargar_propios.pmdg_listo(mando)


def cargar(mando, p, dormir=time.sleep, s=None):
    """Pone el pedido en el avión y dice qué quedó de verdad. Tarda unos 10 segundos."""
    if es_pmdg(s):
        comb, carga = cargar_propios.pmdg(mando, p, dormir)
        return dict(p, comb=comb, carga=carga, t=int(time.time()))
    plano = cargar_propios.plano_fbw(mando, (s or {}).get("ac_icao"))
    if plano:
        comb, carga = cargar_propios.fbw(mando, p, plano, dormir)
        return dict(p, comb=comb, carga=carga, t=int(time.time()))
    # El combustible antes: el balance se mira con el avión completo
    comb = _combustible(mando, p["comb_kg"], dormir)
    return dict(p, comb=comb, carga=_carga(mando, p["carga_kg"], dormir), t=int(time.time()))


def ya_cargado(est, p):
    c = plan_vuelo.del_tramo(plan_vuelo.tramo_actual(est)).get("cargado") or {}
    return all(c.get(k) == p[k] for k in ("comb_kg", "carga_kg"))


def anotar(est, clave, r):
    """Lo guarda en el plan, si el tramo sigue siendo el mismo. None si ya no."""
    if plan_vuelo.clave(est) != clave:
        return None
    plan_vuelo.tramo_actual(est)["plan"]["cargado"] = r
    return est
