"""Fase 0, prueba 0.5 sin abrir el juego: qué aerolínea dice cada librea instalada.

En MSFS, ATC AIRLINE / ATC FLIGHT NUMBER / ATC ID salen de los campos atc_airline,
atc_flight_number y atc_id de cada [FLTSIM.N] del aircraft.cfg (el jugador los puede
cambiar al armar el vuelo, pero el valor de fábrica es este). Leyendo los aircraft.cfg se
sabe, para TODAS las libreas de una vez, si la detección automática de la aerolínea va a
servir o si hará falta elegirla a mano (Plan B, paso 3.5).

Solo lee archivos; no toca la app ni el sim.

    python tools/fase0/libreas_disco.py                    # Community (D:\\FS2020\\Community)
    python tools/fase0/libreas_disco.py --oficial          # + paquetes oficiales
    python tools/fase0/libreas_disco.py --carpeta OTRA     # otra carpeta
Guarda tools/fase0/salidas/libreas.json y libreas.md.
"""

import argparse
import json
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDAS = os.path.join(AQUI, "salidas")
COMMUNITY = r"D:\FS2020\Community"
OFICIAL = r"D:\FS2020\Official"

CAMPOS = ["title", "atc_airline", "atc_flight_number", "atc_id", "icao_airline",
          "ui_variation", "ui_type", "ui_manufacturer"]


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


def informe_markdown(libreas):
    tot = len(libreas)
    por = {"ok": [], "sospechosa": [], "sin_dato": []}
    for l in libreas:
        por[l["calidad"]].append(l)
    lineas = [
        "# Libreas instaladas y su aerolínea (atc_airline)",
        "",
        "Total: **%d** libreas. Con aerolínea usable: **%d**; sospechosa: **%d**; sin dato: **%d**."
        % (tot, len(por["ok"]), len(por["sospechosa"]), len(por["sin_dato"])),
        "",
    ]
    aerolineas = {}
    for l in por["ok"]:
        aerolineas.setdefault(l["atc_airline"], []).append(l)
    lineas += ["## Aerolíneas detectables (%d)" % len(aerolineas), "",
               "| atc_airline | libreas | ejemplo de título |", "|---|---|---|"]
    for a in sorted(aerolineas, key=str.lower):
        ls = aerolineas[a]
        lineas.append("| %s | %d | %s |" % (a, len(ls), ls[0]["title"]))
    for nombre, clave in (("Sospechosas", "sospechosa"), ("Sin dato de aerolínea", "sin_dato")):
        lineas += ["", "## %s (%d)" % (nombre, len(por[clave])), "",
                   "| título | atc_airline | atc_flight_number | atc_id | paquete |",
                   "|---|---|---|---|---|"]
        for l in sorted(por[clave], key=lambda x: x["title"].lower()):
            lineas.append("| %s | %s | %s | %s | %s |" % (l["title"], l["atc_airline"],
                                                       l["atc_flight_number"], l["atc_id"],
                                                       l["paquete"]))
    return "\n".join(lineas) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--oficial", action="store_true", help="incluir los paquetes oficiales")
    p.add_argument("--carpeta", action="append", default=None, help="otra carpeta (repetible)")
    args = p.parse_args()
    carpetas = args.carpeta or [COMMUNITY]
    if args.oficial:
        carpetas.append(OFICIAL)
    libreas = buscar(carpetas)
    os.makedirs(SALIDAS, exist_ok=True)
    with open(os.path.join(SALIDAS, "libreas.json"), "w", encoding="utf-8") as f:
        json.dump(libreas, f, ensure_ascii=False, indent=1)
    md = informe_markdown(libreas)
    with open(os.path.join(SALIDAS, "libreas.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print(md.split("\n## ")[0])
    print("Detalle en", os.path.join(SALIDAS, "libreas.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
