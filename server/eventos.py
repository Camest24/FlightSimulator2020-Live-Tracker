"""Eventos especiales: vuelos con historia que pide el piloto (entrega de un avión nuevo,
inaugural, ayuda humanitaria...), con los pasajeros, la carga y el nivel que él diga.

No son los «vuelos especiales» de especiales.py: esos le caen solos a un vuelo de aerolínea (Navidad,
hinchas). Estos son un tipo de viaje, `tipo_viaje == "evento"`, y se tratan como el chárter: con cualquier
aerolínea de la flota, sin gastar el cambio del día y sin tocar el contrato.

Cada tramo lleva `pax_evento` (0 = solo la tripulación) y `carga`; de ahí los leen la cabina, el plan de
vuelo y la carga del avión. El catálogo está en datos/eventos.json.
"""
import heapq
import json
import os
import random

from . import despacho, flota, husos, pasajeros, pasaporte

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "eventos.json"), encoding="utf-8") as _f:
    _DATOS = json.load(_f)
CATALOGO, FABRICAS = _DATOS["eventos"], _DATOS["fabricas"]

MOMENTOS = ("salida", "crucero", "llegada")
MARGEN_ALCANCE = .9          # el viento en contra también cuenta
CUESTA_ESCALA = 400          # una parada vale por estas millas: no se para dos veces por ahorrarse un rodeo
# Subida por escalones de un vuelo largo: con menos combustible el avión puede ir más alto.
# (parte de la ruta que falta, pies de más)
ESCALONES = ((.67, 2000), (.33, 4000))
NM_ESCALONES = 2500


def _seguro(x, tipo=int):
    try:
        x = tipo(x)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) < 1e9 else None


def asientos(tipo, slug=None):
    return len(pasajeros.asientos_de(pasajeros.cabina_para(tipo, flota.TIPOS[tipo]["categoria"], None, slug)))


def para_la_pagina(resumen):
    """Lo que necesita el formulario: el catálogo sin los textos, las fábricas, las bases y los asientos."""
    tipos = {t for d in resumen.values() for t in d["tipos"] if t in flota.TIPOS}
    return {"lista": [dict({k: e.get(k) for k in ("icono", "nombre", "corto", "detalle", "pasajeros", "carga_t", "vuelo",
                                                  "desde", "hasta", "nivel_ancho")}, clave=c) for c, e in CATALOGO.items()],
            "fabricas": {t: FABRICAS[t] for t in tipos if t in FABRICAS},
            "bases": {s: despacho.bases(s)[0] for s in resumen if despacho.bases(s)},
            "asientos": dict({t: asientos(t) for t in tipos}, **{k: len(pasajeros.asientos_de(k)) for k in pasajeros.CABINAS if "/" in k}),
            "anchos": sorted(t for t in tipos if flota.TIPOS[t]["categoria"] == "widebody"),
            "preferido": _DATOS["preferido"]}


def _alcance(tipo, vacio):
    return max(flota.TIPOS[tipo]["alcance_nm"], (_DATOS["alcance_vacio"].get(tipo) or 0) if vacio else 0) * MARGEN_ALCANCE


def paradas(tipo, origen, destino, buscar_ap, vacio=False):
    """Los aeropuertos por los que pasa, con el destino al final: [destino] si llega directo. None si no hay cómo.
    Así se entregan de verdad los aviones de pasillo único que cruzan el océano."""
    tope = _alcance(tipo, vacio)
    if despacho.distancia_nm(origen, destino) <= tope:
        return [destino["icao"]]
    pista = flota.TIPOS[tipo]["pista_m"]
    nodos = {a["icao"]: a for a in (buscar_ap(i) for i in _DATOS["escalas"]) if a and (a.get("pista_max_m") or 0) >= pista}
    nodos[destino["icao"]] = destino
    nodos.pop(origen["icao"], None)
    cola, visto = [(0.0, origen["icao"], [])], set()
    while cola:
        costo, icao, camino = heapq.heappop(cola)
        if icao in visto:
            continue
        visto.add(icao)
        if icao == destino["icao"]:
            return camino
        aqui = nodos.get(icao, origen)
        for k, a in nodos.items():
            d = despacho.distancia_nm(aqui, a) if k not in visto else 0
            if 0 < d <= tope:
                heapq.heappush(cola, (costo + d + CUESTA_ESCALA, k, camino + [k]))
    return None


def _tipo(mia, origen, destino, evento, slug, rnd):
    """El avión cuando el piloto dejó «Cualquiera»: el que se estrena en la aerolínea, o uno que llegue directo."""
    tipos = sorted(t for t in mia["tipos"] if t in flota.TIPOS)
    if not tipos:
        raise despacho.DespachoError("No tienes aviones de %s en tu flota." % flota.nombre_aerolinea(slug))
    if evento == "entrega" and _DATOS["preferido"].get(slug) in tipos:
        return _DATOS["preferido"][slug]
    llegan = [t for t in tipos if despacho.puede_volar(t, origen, destino)[0]]
    return rnd.choice(llegan) if llegan else max(tipos, key=lambda t: flota.TIPOS[t]["alcance_nm"])


def _cuantos(evento, tipo, slug, pedidos):
    """Pasajeros: los que pidió, o los de siempre en ese evento. Nunca más que asientos."""
    caben, x = asientos(tipo, slug), _seguro(pedidos)
    if x is None:
        x = evento["pasajeros"]
        x = int(round(caben * x)) if 0 < x < 1 else x
    if x < 0:
        raise despacho.DespachoError("Los pasajeros no pueden ser menos de cero.")
    return min(x, caben)


def _kilos(evento, tipo, pax, toneladas):
    from . import plan_vuelo                 # plan_vuelo importa a despacho
    t = _seguro(toneladas, float)
    kg = int(round((evento["carga_t"] if t is None else t) * 1000))
    if kg < 0:
        raise despacho.DespachoError("La carga no puede ser menos de cero.")
    if tipo in plan_vuelo.PESOS:
        vacio, mzfw = plan_vuelo.PESOS[tipo][:2]
        cabe = max(0, mzfw - vacio - pax * plan_vuelo.KG_PAX)
        if kg > cabe:
            if t is None:
                return int(cabe // 100 * 100)
            raise despacho.DespachoError("No caben %s t: con %d pasajeros, al %s le caben %s t de carga." % (
                ("%.1f" % t).replace(".", ","), pax, flota.TIPOS[tipo]["nombre"], ("%.1f" % (cabe // 100 / 10.0)).replace(".", ",")))
    return kg


def generar(slug, posicion, resumen, semilla, destino, pedido, hora_sim=None, buscar_ap=despacho.aeropuerto):
    """El viaje del evento. `pedido`: {clave, pasajeros, carga_t, vuelo, nivel}, todo opcional menos la clave."""
    clave = (pedido or {}).get("clave")
    if clave not in CATALOGO:
        raise despacho.DespachoError("Evento desconocido: %s." % clave)
    e, rnd = CATALOGO[clave], random.Random(semilla)
    mia = resumen.get(slug)
    if not mia:
        raise despacho.DespachoError("No tienes aviones de %s en tu flota." % flota.nombre_aerolinea(slug))
    if not (destino or "").strip():
        raise despacho.DespachoError("Dime a dónde va: escribe el aeropuerto de llegada.")
    o, d = buscar_ap((posicion or "").strip().upper()), buscar_ap(destino.strip().upper())
    if not o or not d:
        raise despacho.DespachoError("No conozco el aeropuerto %s." % ((posicion if not o else destino) or "(vacío)").strip().upper())
    if o["icao"] == d["icao"]:
        raise despacho.DespachoError("El destino no puede ser igual al origen (%s)." % o["icao"])
    tipo = _tipo(mia, o, d, clave, slug, rnd)
    pax = _cuantos(e, tipo, slug, pedido.get("pasajeros"))
    kg = _kilos(e, tipo, pax, pedido.get("carga_t"))
    ruta = paradas(tipo, o, d, buscar_ap, vacio=not pax)
    lejos = ruta is None
    ruta = ruta or [d["icao"]]
    numero, nivel = _seguro(pedido.get("vuelo")), _seguro(pedido.get("nivel"))
    numero = numero if numero and 0 < numero <= 9999 - len(ruta) else min(e["vuelo"], 10000 - len(ruta))
    if nivel is not None and not 50 <= nivel <= 450:
        raise despacho.DespachoError("Ese nivel no puede ser: escribe algo como 350.")
    uno = {slug: dict(mia, tipos={tipo: mia["tipos"][tipo]})}
    viaje, desde, hora, tramos = None, o["icao"], hora_sim, []
    for i, hasta in enumerate(ruta):
        v = despacho.generar_viaje(slug, desde, uno, semilla + i, hora_sim=hora, buscar_ap=buscar_ap,
                                   modo="vuelo_rapido", destino=hasta)
        t = v["tramos"][0]
        codigo = t["vuelo"].split(" ")[0]
        t.update(vuelo="%s %d" % (codigo, numero + i), pax_evento=pax, motivo_asignacion=e["nombre"],
                 carga={"tipo": "evento", "nombre": e["carga"] if kg else "Avión vacío", "nombre_en": "", "kg": kg,
                        "fragil": False, "perecedero": False} if kg or not pax else None)
        if nivel:
            t["crucero_ft"] = nivel * 100
            if e.get("escalones") and t["dist_nm"] >= NM_ESCALONES:
                t["escalones"] = [[round(t["dist_nm"] * parte), nivel * 100 + mas] for parte, mas in ESCALONES if nivel * 100 + mas <= 41000]
        if i and t["std"] is not None:          # las paradas siguen el reloj de la anterior
            sale = despacho._redondear5(tramos[-1]["sta"] + despacho.escala_min(slug, tipo) * 60 + husos.cambio(tramos[-1]["origen"], desde)) % 86400
            t.update(std=sale, sta=(sale + t["bloque_min"] * 60) % 86400)
        for k in ("origen_nombre", "destino_nombre"):
            t[k] = pasaporte.CIUDADES.get(t[k], t[k])      # con tildes
        tramos.append(t)
        viaje, desde = viaje or v, hasta
    if clave == "entrega" and FABRICAS.get(tipo, {}).get("icao") == o["icao"]:
        tramos[0]["origen_nombre"] = FABRICAS[tipo]["nombre"]
    minutos = 45 + sum(t["bloque_min"] for t in tramos) + despacho.escala_min(slug, tipo) * (len(tramos) - 1)
    viaje.update(tramos=tramos, evento=clave, evento_nombre=e["nombre"], evento_icono=e["icono"],
                 fuera_de_regla=viaje["fuera_de_regla"] if lejos else None,
                 escalas_tecnicas=[t["destino_nombre"] for t in tramos[:-1]],
                 pernocta=False,
                 resumen_jornada=despacho._construir_resumen_jornada("vuelo_rapido", tramos, hora_sim, minutos, max(480, minutos), True, "vuelo_unico"))
    return viaje


def del_viaje(viaje):
    """El evento de ese viaje, o None."""
    return CATALOGO.get((viaje or {}).get("evento")) if (viaje or {}).get("tipo_viaje") == "evento" else None


def tarjeta(est):
    """Lo que sale en Antes de salir cuando va sin pasajeros (con gente lo arma cabina.vuelo_especial)."""
    e = del_viaje(est.get("viaje")) if despacho.viaje_activo(est) else None
    return {"clave": "evento_" + est["viaje"]["evento"], "icono": e["icono"], "titulo": e["nombre"], "detalle": e["detalle"]} if e else None


def dice_copiloto(clave, momento, idioma):
    """Sin pasajeros no hay anuncios: el copiloto comenta el vuelo, una vez por momento."""
    e = CATALOGO.get(clave)
    return ((e["copiloto"].get(idioma) or e["copiloto"]["es"]).get(momento)) if e else None
