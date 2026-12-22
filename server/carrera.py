# ----------------------------------------------------------------------------
# Carrera y ofertas de otras aerolíneas (Etapa G del plan de cabina)
# ----------------------------------------------------------------------------
# Con buenas horas, puntualidad, aterrizajes y reseñas, otras aerolíneas le ofrecen un
# puesto al piloto. Reglas en server/datos/carrera.json, por nivel (`estilo` de
# aerolineas.json: regional < bajo costo / carga < línea completa).
#
# - Las ofertas solo vienen de aerolíneas de la flota (si no tienes aviones de una, no se
#   le podría asignar nada) y nunca de la actual.
# - Como mucho una revisión por día (`ultima_revision`), con probabilidad, y cada oferta
#   vence a los N días. Hace falta haber volado unos vuelos con la aerolínea actual: si
#   no, se salta de empresa en empresa sin volar.
# - Un piloto sin aerolínea no recibe ofertas: elige la que quiera al pedir un viaje.
# - Aceptar cierra el empleo anterior y contrata la nueva (el historial queda).
#
# Los números (horas, puntualidad...) salen de la hoja de servicio del piloto
# (servicio.hoja con su perfil). Lógica pura: las fechas son 'AAAA-MM-DD' y el azar llega
# como random.Random, para que las pruebas sean fijas.

import datetime
import json
import os

from .flota import AEROLINEAS
from .perfiles import PerfilError, _contratar, _copia, activo

with open(os.path.join(os.path.dirname(__file__), "datos", "carrera.json"), encoding="utf-8") as _f:
    REGLAS = json.load(_f)


def estilo(slug):
    return (AEROLINEAS.get(slug or "") or {}).get("estilo") or "regional"


def nivel(slug):
    return REGLAS["niveles"].get(estilo(slug), 1)


# ---------------------------------------------------------------------------
# Reputación por aerolínea (Fase 5)
# ---------------------------------------------------------------------------
# Lo que cada aerolínea piensa del piloto, de 0 a 100: arranca en 50 y cada vuelo para ella
# la mueve (promedio que pesa más lo último). Para recibir ofertas hace falta buena
# reputación con la actual: es la que da las referencias.
REP_INICIAL, REP_PESO = 50.0, 0.25


def nota_vuelo(v):
    """0-100: cómo quedó este vuelo para la aerolínea (horario, pasajeros, aterrizaje)."""
    d = v.get("despacho") or {}
    s = 60.0
    if d.get("desviado"):
        s -= 10
    elif d.get("a_tiempo") is True:
        s += 15
    elif d.get("a_tiempo") is False:
        s -= 15
    est = (v.get("cabina") or {}).get("estrellas")
    if est:
        s += (est - 3) * 12
    fpm = v.get("landing_fpm")
    if fpm is not None:
        fpm = abs(fpm)
        # Los golpes de verdad cuestan más (lo pidió el usuario con el pasaporte: el aeropuerto
        # cuenta igual, pero el aterrizaje se paga)
        s += 8 if fpm < 240 else -45 if fpm >= 1500 else -30 if fpm >= 1000 else -20 if fpm >= 600 else -8 if fpm >= 400 else 0
    return max(0.0, min(100.0, s))


def reputacion(historial, perfil, primero):
    """{slug: {"valor", "vuelos", "nombre"}} de los vuelos del despacho de ese piloto."""
    rep = {}
    vuelos = [v for v in historial if v.get("despacho") and not v.get("duplicado")
              and v["despacho"].get("perfil", primero) == perfil]
    for v in sorted(vuelos, key=lambda v: v.get("end_time") or 0):
        d = v["despacho"]
        r = rep.setdefault(d.get("aerolinea") or "?", {"valor": REP_INICIAL, "vuelos": 0,
                                                       "nombre": d.get("aerolinea_nombre") or d.get("aerolinea")})
        r["valor"] += (nota_vuelo(v) - r["valor"]) * REP_PESO
        r["vuelos"] += 1
    for r in rep.values():
        r["valor"] = round(r["valor"])
    return rep


def palabra_reputacion(valor):
    return ("Mala" if valor < 35 else "Regular" if valor < 50 else "Buena" if valor < 70
            else "Muy buena" if valor < 85 else "Excelente")


def numeros(hoja, slug_actual=None, rep=None):
    """Lo que cuenta para las ofertas, sacado de la hoja de servicio del piloto."""
    t = hoja["totales"]
    en_empresa = sum(a["vuelos"] for a in hoja.get("aerolineas", []) if slug_actual and a.get("slug") == slug_actual)
    return {"horas": t["horas"], "vuelos": t["vuelos"], "puntualidad_pct": t["puntualidad_pct"],
            "fpm": abs(t["fpm_prom"]) if t["fpm_prom"] is not None else None,
            "estrellas": t["estrellas_prom"], "en_empresa": en_empresa,
            "reputacion": ((rep or {}).get(slug_actual) or {}).get("valor", REP_INICIAL)}


_TEXTOS = {
    "horas": ("Horas de vuelo", "{} h", lambda n, r: n["horas"] >= r, "horas"),
    "vuelos": ("Vuelos de aerolínea", "{}", lambda n, r: n["vuelos"] >= r, "vuelos"),
    "puntualidad_pct": ("Puntualidad", "{}%", lambda n, r: n["puntualidad_pct"] is not None and n["puntualidad_pct"] >= r, "puntualidad_pct"),
    "fpm_max": ("Aterrizaje promedio", "≤ {} ft/min", lambda n, r: n["fpm"] is not None and n["fpm"] <= r, "fpm"),
    "estrellas_min": ("Reseña de los pasajeros", "{} ★", lambda n, r: n["estrellas"] is not None and n["estrellas"] >= r, "estrellas"),
}


def evaluar(nums, est):
    """Cada requisito del nivel `est` con lo que tiene el piloto: [{clave, texto, pide, tiene, ok}]."""
    filas = []
    for clave, pide in REGLAS["requisitos"].get(est, {}).items():
        texto, fmt, cumple, campo = _TEXTOS[clave]
        filas.append({"clave": clave, "texto": texto, "pide": fmt.format(pide),
                      "tiene": nums.get(campo), "ok": bool(cumple(nums, pide))})
    return filas


def cumple(nums, slug):
    return all(f["ok"] for f in evaluar(nums, estilo(slug)))


def _mas_dias(hoy, dias):
    return (datetime.date.fromisoformat(hoy) + datetime.timedelta(days=dias)).isoformat()


def al_dia(datos, nums, candidatos, hoy, rng):
    """Pone al día las ofertas del piloto activo: saca las vencidas y, una vez por día,
    quizá suma una. candidatos: slugs de aerolíneas de la flota con aviones asignables.
    Devuelve (datos, oferta nueva o None)."""
    datos = _copia(datos)
    p = activo(datos)
    ofertas = [o for o in (p.get("ofertas") or []) if o.get("vence", "") >= hoy]
    p["ofertas"] = ofertas
    if not p.get("aerolinea") or p.get("ultima_revision") == hoy:
        return datos, None
    p["ultima_revision"] = hoy
    if (nums["en_empresa"] < REGLAS["vuelos_en_la_empresa"]
            or (nums.get("reputacion") is not None and nums["reputacion"] < REGLAS["reputacion_min"])
            or rng.random() >= REGLAS["probabilidad_por_dia"]):
        return datos, None
    ya = {o["aerolinea"] for o in ofertas}
    mio = nivel(p["aerolinea"])
    posibles = [s for s in sorted(set(candidatos))
                if s != p["aerolinea"] and s not in ya and nivel(s) >= mio and cumple(nums, s)]
    if not posibles:
        return datos, None
    tope = max(nivel(s) for s in posibles)           # primero las de más nivel
    slug = rng.choice([s for s in posibles if nivel(s) == tope])
    oferta = {"id": "%s-%s" % (hoy, slug), "aerolinea": slug,
              "nombre": (AEROLINEAS.get(slug) or {}).get("nombre") or slug,
              "nivel": REGLAS["nombres"].get(estilo(slug), estilo(slug)),
              "fecha": hoy, "vence": _mas_dias(hoy, REGLAS["vence_dias"])}
    ofertas.append(oferta)
    return datos, oferta


def _sacar_oferta(datos, oid):
    datos = _copia(datos)
    p = activo(datos)
    oferta = next((o for o in p.get("ofertas") or [] if o["id"] == oid), None)
    if not oferta:
        raise PerfilError("Esa oferta ya no está (pudo vencer).")
    p["ofertas"] = [o for o in p["ofertas"] if o["id"] != oid]
    return datos, p, oferta


def aceptar(datos, oid, hoy):
    datos, p, oferta = _sacar_oferta(datos, oid)
    for e in p.get("empleos") or []:
        if e.get("hasta") is None:
            e["hasta"] = hoy
    _contratar(p, oferta["aerolinea"], oferta["nombre"], hoy)
    p["empleos"][-1]["oferta"] = True        # este no se deshace al cancelar un viaje
    # Otra oferta de la misma aerolínea ya no tiene sentido
    p["ofertas"] = [o for o in p["ofertas"] if o["aerolinea"] != oferta["aerolinea"]]
    return datos, oferta


def rechazar(datos, oid):
    return _sacar_oferta(datos, oid)[0]


def resumen(datos, nums, rep=None):
    """Para la pestaña Carrera: nivel actual, requisitos del siguiente y ofertas."""
    p = activo(datos)
    est = estilo(p.get("aerolinea")) if p.get("aerolinea") else None
    mio = nivel(p.get("aerolinea")) if est else 0
    arriba = sorted({e for e, n in REGLAS["niveles"].items() if n > mio and e != "carga"},
                    key=lambda e: REGLAS["niveles"][e])
    siguiente = arriba[0] if arriba and est else None
    return {"nivel": REGLAS["nombres"].get(est) if est else None,
            "siguiente": REGLAS["nombres"].get(siguiente) if siguiente else None,
            "requisitos": evaluar(nums, siguiente) if siguiente else [],
            "en_empresa": nums["en_empresa"], "en_empresa_pide": REGLAS["vuelos_en_la_empresa"],
            "reputacion": nums.get("reputacion", REP_INICIAL), "reputacion_pide": REGLAS["reputacion_min"],
            "reputaciones": sorted(({"slug": s, "nombre": r["nombre"], "valor": r["valor"], "vuelos": r["vuelos"],
                                     "palabra": palabra_reputacion(r["valor"])} for s, r in (rep or {}).items()),
                                   key=lambda r: -r["vuelos"]),
            "ofertas": p.get("ofertas") or []}
