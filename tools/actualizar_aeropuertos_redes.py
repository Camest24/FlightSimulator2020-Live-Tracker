"""Copia en server/datos/aeropuertos_redes.json los aeropuertos que usan las redes de
aerolíneas (server/datos/redes/*.json), sacados de OurAirports (data/airports.csv y
data/runways.csv, que la app descarga sola la primera vez).

Para qué: las pruebas verifican que cada destino de cada red exista y tenga pista, sin
tocar data/ (que no está en el repo ni en GitHub). Correrlo cada vez que se agregue un
aeropuerto a una red:

    python tools/actualizar_aeropuertos_redes.py
Sale con error (y la lista) si algún código no existe en OurAirports.
"""

import csv
import glob
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATOS = os.path.join(RAIZ, "server", "datos")


def icaos_de_redes():
    icaos = set()
    for ruta in glob.glob(os.path.join(DATOS, "redes", "*.json")):
        with open(ruta, encoding="utf-8") as f:
            red = json.load(f)
        for base, destinos in red["bases"].items():
            icaos.add(base)
            icaos.update(destinos)
    return icaos


def main():
    icaos = icaos_de_redes()
    pistas = {}
    with open(os.path.join(RAIZ, "data", "runways.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("closed") != "1":
                try:
                    largo = float(r.get("length_ft") or 0) * 0.3048
                except ValueError:
                    continue
                pistas[r["airport_ident"]] = max(pistas.get(r["airport_ident"], 0), round(largo))
    salida = {}
    with open(os.path.join(RAIZ, "data", "airports.csv"), encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    # Algunos aeropuertos están en OurAirports con un código viejo como "ident" y el
    # ICAO de hoy en icao_code (Lima: ident SPIM, icao_code SPJC, que es el que usa MSFS).
    por_codigo = {}
    for a in filas:
        for col in ("icao_code", "gps_code", "ident"):
            if a.get(col):
                por_codigo.setdefault(a[col], a)
    for codigo in icaos:
        a = por_codigo.get(codigo)
        if a is not None:
            salida[codigo] = {
                    "nombre": a["name"], "ciudad": a["municipality"], "pais": a["iso_country"],
                    "lat": round(float(a["latitude_deg"]), 5), "lon": round(float(a["longitude_deg"]), 5),
                    "elev_ft": int(float(a["elevation_ft"] or 0)), "tipo": a["type"],
                    "pista_max_m": pistas.get(codigo, 0) or pistas.get(a["ident"], 0),
                    "ident_ourairports": a["ident"],
                }
    faltan = sorted(icaos - set(salida))
    with open(os.path.join(DATOS, "aeropuertos_redes.json"), "w", encoding="utf-8") as f:
        json.dump(dict(sorted(salida.items())), f, ensure_ascii=False, indent=1)
    print("%d aeropuertos guardados." % len(salida))
    if faltan:
        print("NO existen en OurAirports:", ", ".join(faltan))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
