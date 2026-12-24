# ----------------------------------------------------------------------------
# Perfiles de piloto (Etapa F del plan de cabina)
# ----------------------------------------------------------------------------
# Varios pilotos en la misma app, cada uno con su historia: la aerolínea que lo tiene
# contratado, su historial de empleos, sus ofertas (Etapa G) y su propio despacho (viaje
# del día y posición). Todo en data/perfiles.json (fuera del repo).
#
# El despacho NO se reescribió: server/despacho.py sigue leyendo y guardando
# data/despacho.json, que es siempre el del perfil activo. Al cambiar de perfil, el
# despacho del que se va se guarda dentro de su perfil y el del que llega se escribe en
# despacho.json (`elegir`). Así el despacho y sus pruebas quedan como estaban.
#
# Son dos archivos, y la app se puede cortar entre uno y otro: despacho.json dice de quién es
# (`piloto`), y si no es del activo se arregla con la copia de su perfil (`cuadrar`). Primero se
# escribe perfiles.json: al revés, el viaje del que se iba no quedaba en ningún lado (2026-12-24).
#
# Los vuelos del historial llevan `despacho.perfil` (lo pone flight_store al archivar).
# Los anteriores a los perfiles no lo tienen: son del primer perfil, el que se crea solo
# con lo que ya había (`es_del_perfil`).
#
# Lógica pura salvo cargar/guardar; las rutas de archivo se leen al llamar para que las
# pruebas puedan apuntarlas a una carpeta temporal.

import json
import os
import re
import threading

from . import archivos
from .core import DATA_DIR

PERFILES_FILE = os.path.join(DATA_DIR, "perfiles.json")
# Fotos de los perfiles (campo `avatar` = nombre de archivo acá). Fuera del repo: el repo
# es público y son fotos personales. Sin foto, la página muestra la inicial.
AVATARES_DIR = os.path.join(DATA_DIR, "avatares")
MAX_PERFILES = 8
lock_perfiles = threading.Lock()


class PerfilError(Exception):
    """Algo que no se puede hacer, con el motivo para mostrarle al usuario."""


def perfil_nuevo(pid, nombre, hoy):
    return {"id": pid, "nombre": nombre, "creado": hoy, "aerolinea": None,
            "aerolinea_nombre": None, "empleos": [], "ofertas": [], "despacho": None}


def _contratar(p, slug, nombre, hoy):
    p["aerolinea"], p["aerolinea_nombre"] = slug, nombre or slug
    p["empleos"] = (p.get("empleos") or []) + [
        {"aerolinea": slug, "nombre": nombre or slug, "desde": hoy, "hasta": None}]


def migrar(est_despacho, hoy):
    """Primera vez: un perfil "Piloto" con lo que ya había. Si el despacho tenía una
    aerolínea, ese piloto ya trabaja para ella."""
    p = perfil_nuevo("p1", "Piloto", hoy)
    v = (est_despacho or {}).get("viaje") or {}
    slug = (est_despacho or {}).get("aerolinea") or v.get("aerolinea")
    if slug:
        _contratar(p, slug, v.get("aerolinea_nombre") or slug, hoy)
    return {"version": 1, "activo": "p1", "primero": "p1", "perfiles": [p]}


def cargar(est_despacho=None, hoy=None, ruta=None):
    ruta = ruta or PERFILES_FILE
    try:
        datos = archivos.leer_json(ruta, dict)
        if datos.get("perfiles"):
            datos.setdefault("primero", datos["perfiles"][0]["id"])
            if not any(p["id"] == datos.get("activo") for p in datos["perfiles"]):
                datos["activo"] = datos["perfiles"][0]["id"]
            return datos
    except (FileNotFoundError, ValueError):
        pass          # cualquier otro error sube: no es que no haya pilotos
    return migrar(est_despacho, hoy)


def guardar(datos, ruta=None):
    ruta = ruta or PERFILES_FILE
    archivos.escribir_json(ruta, datos, copia=True, indent=1)


def buscar(datos, pid):
    for p in datos["perfiles"]:
        if p["id"] == pid:
            return p
    return None


def activo(datos):
    return buscar(datos, datos["activo"]) or datos["perfiles"][0]


def es_del_perfil(info_despacho, pid, primero):
    """¿Este vuelo (su campo `despacho`) es del perfil pid? Sin `perfil` = del primero."""
    return (info_despacho or {}).get("perfil", primero) == pid


# ---------------------------------------------------------------------------
# Cambios (devuelven datos nuevos; no guardan)
# ---------------------------------------------------------------------------
def _copia(datos):
    return json.loads(json.dumps(datos))


def crear(datos, nombre, hoy, usados=()):
    """`usados`: números que ya aparecen en vuelos, guardados o fotos, aunque su piloto ya no esté. Un número
    nunca se repite: el piloto nuevo heredaba los vuelos y los sellos del borrado."""
    nombre = " ".join((nombre or "").split())[:30]
    if not nombre:
        raise PerfilError("Ponle un nombre al piloto.")
    if len(datos["perfiles"]) >= MAX_PERFILES:
        raise PerfilError("Ya hay %d pilotos: borra alguno primero." % MAX_PERFILES)
    if any(p["nombre"].lower() == nombre.lower() for p in datos["perfiles"]):
        raise PerfilError("Ya hay un piloto que se llama así.")
    datos = _copia(datos)
    pid = "p%d" % _siguiente(datos, usados)
    datos["perfiles"].append(perfil_nuevo(pid, nombre, hoy))
    datos["siguiente"] = _siguiente(datos)
    return datos, pid


def _siguiente(datos, usados=()):
    vistos = [str(i) for i in usados] + [p["id"] for p in datos["perfiles"]]
    return max([datos.get("siguiente") or 1] + [1 + int(i[1:]) for i in vistos if re.fullmatch(r"p\d+", i)])


def elegir(datos, pid, est_despacho_actual, estado_vacio):
    """Cambia el perfil activo. Devuelve (datos, despacho del perfil que llega): el que
    llama guarda primero los datos y después ese despacho en data/despacho.json."""
    if not buscar(datos, pid):
        raise PerfilError("Ese piloto no existe.")
    datos = _copia(datos)
    if pid == datos["activo"]:
        return datos, est_despacho_actual
    activo(datos)["despacho"] = est_despacho_actual
    datos["activo"] = pid
    # La copia del que llega se queda en su perfil hasta que se vaya: ver `cuadrar`
    return datos, _suyo(datos, estado_vacio)


def _suyo(datos, estado_vacio):
    return dict(activo(datos).get("despacho") or estado_vacio(), piloto=datos["activo"])


def cuadrar(datos, est, estado_vacio):
    """El despacho que tendría que haber en despacho.json, o None si ya está bien."""
    if est.get("piloto") == datos["activo"]:
        return None
    if not est.get("piloto"):                       # de antes de que lo dijera: es del activo
        return dict(est, piloto=datos["activo"])
    return _suyo(datos, estado_vacio)


def borrar(datos, pid):
    if pid == datos["activo"]:
        raise PerfilError("No se puede borrar el piloto que estás usando: elige otro antes.")
    if not buscar(datos, pid):
        raise PerfilError("Ese piloto no existe.")
    datos = _copia(datos)
    datos["siguiente"] = _siguiente(datos)
    datos["perfiles"] = [p for p in datos["perfiles"] if p["id"] != pid]
    # Sus vuelos se quedan en el historial (con su `perfil`); ya no suman en ninguna hoja.
    return datos


def renombrar(datos, pid, nombre):
    nombre = " ".join((nombre or "").split())[:30]
    if not nombre:
        raise PerfilError("Ponle un nombre al piloto.")
    datos = _copia(datos)
    p = buscar(datos, pid)
    if not p:
        raise PerfilError("Ese piloto no existe.")
    p["nombre"] = nombre
    return datos


def contratar_si_libre(datos, slug, nombre, hoy):
    """Al pedir un viaje: si el piloto activo no trabaja para nadie, lo contrata esa
    aerolínea. Si ya trabaja para otra, PerfilError (solo vuela para la suya)."""
    p = activo(datos)
    if p.get("aerolinea") and p["aerolinea"] != slug:
        raise PerfilError("%s es piloto de %s: solo le asignan vuelos de su aerolínea. "
                          "Para cambiar, acepta una oferta o renuncia en Carrera."
                          % (p["nombre"], p.get("aerolinea_nombre") or p["aerolinea"]))
    if p.get("aerolinea"):
        return datos
    datos = _copia(datos)
    _contratar(activo(datos), slug, nombre, hoy)
    return datos


def soltar_si_no_volo(datos, vuelos_con_ella):
    """Al cancelar el viaje: si al piloto lo contrató un viaje (no una oferta aceptada) y
    todavía no voló ningún tramo con esa aerolínea, el contrato se deshace como si nunca
    hubiera pedido el viaje. Si no, el piloto quedaba atado a una aerolínea que eligió
    de pasada y solo podía cambiar renunciando (lo encontró el usuario el 2026-12-17).
    Los empleos de antes no tienen la marca `oferta`: cuentan como contratados por viaje."""
    p = activo(datos)
    abierto = [e for e in p.get("empleos") or [] if e.get("hasta") is None]
    if not p.get("aerolinea") or not abierto or abierto[-1].get("oferta") or vuelos_con_ella:
        return datos
    datos = _copia(datos)
    p = activo(datos)
    p["empleos"] = [e for e in p["empleos"] if e.get("hasta") is not None]
    p["aerolinea"] = p["aerolinea_nombre"] = None
    return datos


def borrar_empleo(datos, indice):
    """Saca un empleo anterior (ya terminado) del historial del piloto activo; lo pidió el
    usuario el 2026-12-17 (pulsación larga en la pestaña Carrera). El actual no se borra:
    para eso está Renunciar."""
    datos = _copia(datos)
    p = activo(datos)
    empleos = p.get("empleos") or []
    if not isinstance(indice, int) or not 0 <= indice < len(empleos) or empleos[indice].get("hasta") is None:
        raise PerfilError("Ese empleo no se puede borrar.")
    del empleos[indice]
    return datos


def renunciar(datos, hoy):
    datos = _copia(datos)
    p = activo(datos)
    if not p.get("aerolinea"):
        raise PerfilError("%s no trabaja para ninguna aerolínea." % p["nombre"])
    for e in p.get("empleos") or []:
        if e.get("hasta") is None:
            e["hasta"] = hoy
    p["aerolinea"] = p["aerolinea_nombre"] = None
    return datos


def resumen(datos):
    """Para /api/carrera: los perfiles sin su despacho guardado (no hace falta en la página)."""
    perfiles = []
    for p in datos["perfiles"]:
        r = {k: v for k, v in p.items() if k != "despacho"}
        r["con_foto"] = bool(ruta_avatar(p))
        perfiles.append(r)
    return {"activo": datos["activo"], "primero": datos.get("primero"), "perfiles": perfiles}


def ruta_avatar(p):
    """Archivo de la foto del perfil, o None. Solo nombres simples (nada de ../)."""
    nombre = (p or {}).get("avatar") or ""
    if not nombre or os.path.basename(nombre) != nombre:
        return None
    ruta = os.path.join(AVATARES_DIR, nombre)
    return ruta if os.path.isfile(ruta) else None
