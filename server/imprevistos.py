"""El día se complica: entre dos tramos, a veces, Operaciones te pide algo.

Dos casos: esperar a pasajeros en conexión (sales más tarde, con el horario corrido) o cambiarte
el último destino del día. Es una propuesta: decir que no deja el viaje como estaba y no castiga.
Solo se decide en tierra, y como mucho sale una cada DIAS_ENTRE días por piloto (el estado del
despacho es de cada piloto). Nada aparece en vuelo.
"""
import datetime
import json
import random

from . import despacho, pasaporte

DIAS_ENTRE = 3
PROB = 0.2                   # de las escalas en las que ya toca
PROB_RELEVO = 1 / 15.0       # lo normal es hacer toda la jornada con la misma persona
MAS_BLOQUE_MIN = 60          # el destino nuevo no alarga el día más de esto
CLAVES = ("conexion", "cambio_destino")


def _dias(desde, hasta):
    try:
        return (datetime.date.fromisoformat(hasta) - datetime.date.fromisoformat(desde)).days
    except (TypeError, ValueError):
        return None


def _conexion(v, i, rnd):
    t = v["tramos"][i]
    if t.get("carga") or t.get("std") is None or t.get("sta") is None:
        return None
    n, minutos = rnd.randint(6, 18), rnd.choice((15, 20, 25))
    return {"clave": "conexion", "pasajeros": n, "minutos": minutos,
            "titulo": "%d pasajeros vienen corriendo" % n,
            "texto": "Su vuelo de conexión llegó tarde. Si los esperas, sales %d min después y tu horario se corre: "
                     "no cuenta como retraso." % minutos,
            "si": "Esperarlos", "no": "Salir a tiempo"}


def _cambio_destino(v, i, rnd, buscar_ap, respaldo):
    # Solo el último: si no, el tramo que sigue saldría de donde el avión no está
    if i != len(v["tramos"]) - 1:
        return None
    t = v["tramos"][i]
    hechos = sum(x.get("bloque_min") or 0 for x in v["tramos"][:i])
    blq = t.get("bloque_min") or 0
    # Las 10 h de bloque del día, y sin convertir un salto corto en un vuelo largo
    tope = min(blq + MAS_BLOQUE_MIN, despacho.MAX_BLOQUE_DIA_MIN - hechos)
    a, b = buscar_ap(t["origen"]), buscar_ap(t["destino"])
    nacional = bool(a and b) and despacho._pais(a) == despacho._pais(b)
    flota = {v["aerolinea"]: {"nombre": v.get("aerolinea_nombre"), "tipos": {v.get("tipo"): [v.get("librea") or ""]}}}
    for _ in range(8):
        try:
            otro = despacho.generar_viaje(v["aerolinea"], t["origen"], flota, rnd.randrange(1, 10 ** 9), minutos=tope, tramos=1,
                                          hora_sim=t.get("std"), buscar_ap=buscar_ap, respaldo=respaldo,
                                          alcance="nacional" if nacional else None)
        except despacho.DespachoError:
            return None
        n = otro["tramos"][0]
        if n["destino"] != t["destino"]:
            # Mismo número de vuelo y misma salida: solo cambia a dónde vas
            nuevo = dict(t, **{k: n[k] for k in n if k.startswith("destino") or k in (
                "dist_nm", "bloque_min", "motivo_asignacion", "equipo_tipico", "tipo_ruta_catalogo", "pack_audio_aerolinea")})
            nuevo["destino_nombre"] = pasaporte.CIUDADES.get(nuevo["destino_nombre"], nuevo["destino_nombre"])   # con tildes
            if t.get("std") is not None:
                nuevo["sta"] = (t["std"] + n["bloque_min"] * 60) % 86400
            return {"clave": "cambio_destino", "tramo_nuevo": nuevo,
                    "titulo": "Te necesitan en %s" % nuevo["destino_nombre"],
                    "texto": "Operaciones pide cambiar tu último vuelo: en vez de %s, ir a %s (%d NM, %d min)." % (
                        t.get("destino_nombre") or t["destino"], nuevo["destino_nombre"], nuevo["dist_nm"], nuevo["bloque_min"]),
                    "si": "Ir a %s" % nuevo["destino_nombre"], "no": "Seguir a %s" % (t.get("destino_nombre") or t["destino"])}
    return None


def proponer(est, hoy, buscar_ap=despacho.aeropuerto, respaldo=None, forzar=None):
    """Estado con la propuesta puesta en `imprevisto`, o el mismo si hoy no toca. La semilla sale
    del viaje: archivar dos veces o reiniciar la app no vuelve a sortear. `forzar`: una de CLAVES
    (solo el avión de prueba)."""
    if not despacho.viaje_activo(est):
        return est
    v, i = est["viaje"], est.get("tramo", 0)
    if v.get("tipo_viaje") == "evento":      # a un avión que se entrega en Bogotá no se lo manda a otra parte
        return est
    if not forzar:
        pasaron = _dias(est.get("imprevisto_dia"), hoy)
        # El reloj de la PC para atrás (pasaron < 0) no es motivo para callarse para siempre
        if i < 1 or despacho.es_de_msfs(v) or (pasaron is not None and 0 <= pasaron < DIAS_ENTRE):
            return est
    rnd = random.Random("imprevisto|%s|%s|%s" % (est.get("dia"), despacho.clave_viaje(est), i))
    if not forzar and rnd.random() >= PROB:
        return est
    orden = [forzar] if forzar else rnd.sample(CLAVES, len(CLAVES))
    for clave in orden:
        p = _conexion(v, i, rnd) if clave == "conexion" else _cambio_destino(v, i, rnd, buscar_ap, respaldo)
        if p:
            return dict(est, imprevisto=dict(p, viaje=despacho.clave_viaje(est), tramo=i), imprevisto_dia=hoy)
    return est


def relevar(est):
    """A veces la tripulación cambia en una escala: anota desde qué tramo vuela otro copiloto
    (quién es lo dice copiloto._nombre). No se pregunta, solo se avisa; una vez por viaje."""
    if not despacho.viaje_activo(est):
        return est
    v, i = est["viaje"], est.get("tramo", 0)
    if i < 1 or despacho.es_de_msfs(v) or v.get("relevo_en") is not None or est.get("imprevisto"):
        return est
    if random.Random("relevo|%s|%s|%s" % (est.get("dia"), despacho.clave_viaje(est), i)).random() >= PROB_RELEVO:
        return est
    return dict(est, viaje=dict(v, relevo_en=i))


def vigente(est):
    """La propuesta, si todavía es del tramo que toca; si no, None."""
    p = (est or {}).get("imprevisto")
    if (not p or not despacho.viaje_activo(est) or p.get("tramo") != est.get("tramo", 0)
            or p.get("viaje") != despacho.clave_viaje(est)):
        return None
    return p


def resolver(est, acepta):
    """Aplica la respuesta. Devuelve el estado nuevo, o None si ya no había nada que decidir."""
    p = vigente(est)
    if not p:
        return None
    est = json.loads(json.dumps(est))
    est.pop("imprevisto")
    if not acepta:
        return est
    v, i = est["viaje"], est["tramo"]
    if p["clave"] == "conexion":
        minutos = p["minutos"]
        for t in v["tramos"][i:]:       # los que siguen también: si no, ya nacen tarde
            for k in ("std", "sta"):
                if t.get(k) is not None:
                    t[k] = (t[k] + minutos * 60) % 86400
        v["tramos"][i]["espero_conexion"] = p["pasajeros"]
    else:
        minutos = (p["tramo_nuevo"].get("bloque_min") or 0) - (v["tramos"][i].get("bloque_min") or 0)
        v["tramos"][i] = p["tramo_nuevo"]
        bases = despacho.bases(v["aerolinea"])
        v["pernocta"] = bool(bases and p["tramo_nuevo"]["destino"] not in bases)
    r = v.get("resumen_jornada")
    if r:
        r["horas_servicio_estimadas"] = round((r.get("horas_servicio_estimadas") or 0) + minutos / 60.0, 2)
        if r.get("hora_fin_estimada") is not None:
            r["hora_fin_estimada"] = int(r["hora_fin_estimada"] + minutos * 60) % 86400
    return est
