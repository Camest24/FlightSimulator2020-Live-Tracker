"""Lectura de las libreas instaladas en MSFS: los [FLTSIM.N] de cada aircraft.cfg.

De acá salen la aerolínea (atc_airline), el número de vuelo y la matrícula que el sim le da
a cada librea, y el título que se ve al elegir el avión. Lo usan la flota del despacho
(server/flota.py) y la prueba 0.5 de la Fase 0 (tools/fase0/libreas_disco.py).
Solo lee archivos.
"""

import os
import re

CAMPOS = ["title", "atc_airline", "atc_flight_number", "atc_id", "icao_airline",
          "ui_variation", "ui_type", "ui_manufacturer"]


def carpeta_paquetes():
    """Carpeta de paquetes de MSFS 2020 (la que tiene Community y Official), leída de
    UserCfg.opt. Steam y Microsoft Store lo guardan en lugares distintos. None si no está."""
    candidatos = [
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft Flight Simulator", "UserCfg.opt"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages",
                     "Microsoft.FlightSimulator_8wekyb3d8bbwe", "LocalCache", "UserCfg.opt"),
    ]
    for ruta in candidatos:
        try:
            with open(ruta, encoding="utf-8", errors="ignore") as f:
                for linea in f:
                    if linea.strip().startswith("InstalledPackagesPath"):
                        valor = linea.split(None, 1)[1].strip().strip('"')
                        if os.path.isdir(valor):
                            return valor
        except OSError:
            continue
    return None


# ----------------------------------------------------------------------------
# Lectura de aircraft.cfg
# ----------------------------------------------------------------------------

def _texto(datos):
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return datos.decode(cod)
        except UnicodeDecodeError:
            continue
    return datos.decode("latin-1", "ignore")


def leer_cfg(texto):
    """Parser tolerante: {sección en minúsculas: {clave: valor}}.

    Los aircraft.cfg traen claves repetidas, comentarios con ';' o '//' y comillas: el
    configparser de Python se queja de todo eso, por eso uno propio."""
    secciones = {}
    actual = None
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith((";", "//", "#")):
            continue
        if linea.startswith("[") and "]" in linea:
            actual = linea[1:linea.index("]")].strip().lower()
            secciones.setdefault(actual, {})
            continue
        if actual is None or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        # Comentario al final de la línea (fuera de comillas).
        valor = valor.strip()
        if valor.startswith((";", "//")):
            valor = ""  # "atc_airline = ; airline name": vacío con un comentario
        elif valor.startswith('"'):
            fin = valor.find('"', 1)
            valor = valor[1:fin] if fin > 0 else valor[1:]
        else:
            valor = re.split(r"\s;|\s//", valor, maxsplit=1)[0].strip()
        secciones[actual].setdefault(clave.strip().lower(), valor.strip())
    return secciones


def libreas_de_cfg(texto):
    """Lista de dicts, uno por [FLTSIM.N], con los CAMPOS (vacío si no está)."""
    sec = leer_cfg(texto)
    general = sec.get("general", {})
    salida = []
    for nombre in sorted(sec, key=lambda n: (len(n), n)):
        if not re.fullmatch(r"fltsim\.\d+", nombre):
            continue
        d = sec[nombre]
        fila = {c: d.get(c, "") for c in CAMPOS}
        for c in ("ui_type", "ui_manufacturer"):
            if not fila[c]:
                fila[c] = general.get(c, "")  # suelen ir en [GENERAL], no en cada librea
        salida.append(fila)
    return salida


def clasificar(l):
    """¿Sirve el dato de aerolínea de esta librea para detectarla?

    ok        : trae atc_airline con pinta de nombre de aerolínea.
    sospechosa: lo trae, pero repetido en todos los campos (p. ej. "SATENA72" en
                aerolínea, vuelo y matrícula) o con pinta de código interno.
    sin_dato  : vacío."""
    a = (l.get("atc_airline") or "").strip()
    if not a:
        return "sin_dato"
    if a.startswith(("TT:", "$$:")):
        return "sospechosa"  # clave de traducción: el texto real lo pone el sim
    iguales = a == (l.get("atc_id") or "").strip() == (l.get("atc_flight_number") or "").strip()
    if iguales or re.search(r"\d", a):
        return "sospechosa"
    return "ok"


def buscar(carpetas):
    libreas = []
    for base in carpetas:
        if not os.path.isdir(base):
            continue
        # followlinks: en esta PC Community son enlaces a D:\MSFS_Addons.
        for raiz, _dirs, archivos in os.walk(base, followlinks=True):
            for nombre in archivos:
                if nombre.lower() != "aircraft.cfg":
                    continue
                ruta = os.path.join(raiz, nombre)
                try:
                    with open(ruta, "rb") as f:
                        texto = _texto(f.read())
                except OSError:
                    continue
                rel = os.path.relpath(ruta, base)
                paquete = rel.split(os.sep, 1)[0]
                for l in libreas_de_cfg(texto):
                    l["paquete"] = paquete
                    l["archivo"] = ruta
                    l["origen"] = os.path.basename(base.rstrip("\\/"))
                    l["calidad"] = clasificar(l)
                    libreas.append(l)
    return libreas
