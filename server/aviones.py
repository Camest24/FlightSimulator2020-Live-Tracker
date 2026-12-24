"""La historia de cada avión: matrícula, horas y reportes de mantenimiento.

Sale del historial cada vez, sin guardar nada aparte. Un avión es una librea (el título que da
el sim). Cuenta lo que volaron todos los pilotos: es el mismo avión, y si otro lo golpeó, el
reporte lo encuentras tú.

Los reportes son solo texto: nunca rompen nada en el sim ni impiden volar.
"""
import re

REVISION_FPM = 600           # desde aquí, revisión visual del tren
INSPECCION_FPM = 1000        # desde aquí, inspección completa
SUAVE_FPM = 400              # hasta aquí es un aterrizaje bueno, de los que cierran el reporte
SUAVES_PARA_CERRAR = 2
# El sim da toques imposibles al aparecer en pista o teletransportarse (0, -14390 con 0 minutos)
TOQUE_MIN, TOQUE_MAX = 5, 10000

RE_MATRICULA = re.compile(r"(?<![A-Z0-9])(?!(?:CFM|IAE|PW|GE|RB|LEAP|NEO|CEO|MAX)-)([A-Z]{1,3}-[A-Z0-9]{3,8}|N[1-9]\d{0,4}[A-Z]{0,2}|JA\d{2,4}[A-Z]{0,2}|HL\d{4})(?![A-Z0-9])")
TEXTOS = {
    "revision": "Revisión visual del tren de aterrizaje y las llantas.",
    "inspeccion": "Inspección completa por aterrizaje duro: tren, alas y soportes de los motores.",
}


def matricula(titulo, atc_id=None):
    """La del título de la librea ("PMDG 737-800 WINGO (HP-1715CMP)") o la que da el sim. Manda
    el título: muchos aviones dejan en el sim la de fábrica (ASXGS) en todas sus libreas."""
    m = RE_MATRICULA.search(str(titulo or "").upper())
    if m:
        return m.group(1)
    a = str(atc_id or "").strip().upper()
    return a if a != "ASXGS" and RE_MATRICULA.fullmatch(a) else None


def _toque(v):
    f = v.get("landing_fpm")
    if not isinstance(f, (int, float)) or isinstance(f, bool):
        return None
    return abs(f) if TOQUE_MIN <= abs(f) <= TOQUE_MAX else None


def _clave(titulo):
    return re.sub(r"\s+", " ", str(titulo or "")).strip().lower()


def ficha(historial, titulo, atc_id=None):
    """Ficha del avión cargado, o None si el sim todavía no dijo cuál es."""
    clave = _clave(titulo)
    if not clave:
        return None
    suyos = sorted((v for v in historial or () if _clave(v.get("avion")) == clave and not v.get("duplicado")
                    and v.get("perfil_vuelo") != "casual_hermano"
                    and (_toque(v) is not None or (v.get("flight_min") or 0) >= 5)),
                   key=lambda v: v.get("end_time") or 0)
    abierto, cerrados = None, 0
    for v in suyos:
        t = _toque(v)
        if t is None:
            continue
        if t >= REVISION_FPM:
            nivel = "inspeccion" if t >= INSPECCION_FPM else "revision"
            # Otro golpe con el reporte abierto: vuelve a empezar, y nunca baja de nivel
            if abierto and abierto["nivel"] == "inspeccion":
                nivel = "inspeccion"
            abierto = {"nivel": nivel, "texto": TEXTOS[nivel], "fpm": round(v["landing_fpm"]), "vuelo": v.get("id"),
                       "fecha": v.get("end_time"), "donde": v.get("to_icao"), "faltan": SUAVES_PARA_CERRAR}
        elif abierto and t <= SUAVE_FPM:
            abierto["faltan"] -= 1
            if abierto["faltan"] <= 0:
                abierto, cerrados = None, cerrados + 1
    u = suyos[-1] if suyos else None
    guardada = next((v["matricula"] for v in reversed(suyos) if v.get("matricula")), None)
    return {"avion": str(titulo).strip(), "matricula": matricula(titulo, atc_id) or guardada,
            "vuelos": len(suyos), "minutos": round(sum(v.get("flight_min") or 0 for v in suyos)),
            "ultimo": {"id": u.get("id"), "de": u.get("from_icao"), "a": u.get("to_icao"), "fecha": u.get("end_time"),
                       "fpm": round(u["landing_fpm"]) if _toque(u) is not None else None} if u else None,
            "reporte": abierto, "cerrados": cerrados}
