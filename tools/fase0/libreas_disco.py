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
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))  # raíz del repo
from server.libreas import CAMPOS, buscar, clasificar, leer_cfg, libreas_de_cfg  # noqa: E402

# Se re-exportan: las pruebas de la Fase 0 los usan desde acá.
__all__ = ["CAMPOS", "buscar", "clasificar", "leer_cfg", "libreas_de_cfg"]

SALIDAS = os.path.join(AQUI, "salidas")
COMMUNITY = r"D:\FS2020\Community"
OFICIAL = r"D:\FS2020\Official"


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
