"""Fase 0, prueba 0.3a: grabar un vuelo leyendo /api/state de la app y guardarlo en CSV.

Costo extra para el simulador: CERO. Solo le pide a la app (HTTP) lo que la app ya leyó
de SimConnect y tiene en memoria; no abre ninguna conexión con el sim ni pide variables
nuevas. Es lo mismo que hace el iPad, pero 4 veces por segundo en vez de 10.

Las grabaciones sirven para armar y probar el detector de fases (Fase 1.2) sin volar.

Uso (con la app corriendo, `python app.py`, `--debug` o la demo):
    python tools/fase0/grabador.py                    # graba hasta Ctrl+C
    python tools/fase0/grabador.py --minutos 20 --hz 4
    python tools/fase0/grabador.py --url http://192.168.1.14:5001
El CSV queda en tools/fase0/salidas/vuelo-AAAAMMDD-HHMMSS.csv (fuera de git).
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDAS = os.path.join(AQUI, "salidas")

# ----------------------------------------------------------------------------
# Columnas
# ----------------------------------------------------------------------------
# Las claves que publica /api/state. Ojo: `agl`, `bank` y `zulu_dia` no están en el
# `state` inicial de server/core.py; las agrega telemetry_loop en app.py al leerlas.
# Si una clave falta, la celda va vacía.
CAMPOS_STATE = [
    "connected", "pausado", "sim_rate", "reloj_sim",
    "lat", "lon", "alt", "agl", "heading", "bank", "gs", "ias", "vs", "mach",
    "on_ground", "gear_pct",
    "local_time", "zulu_time", "zulu_dia",
    "fuel_gal", "fuel_flow_gph", "motores",
    "aircraft", "ac_icao", "ac_mtow_lb", "eng_type", "eng_count",
    "distance_nm", "max_alt", "elapsed_min",
]
LUCES = ["landing", "beacon", "strobe", "nav", "taxi"]
COLUMNAS = (["t_pc", "t_rel"] + CAMPOS_STATE
            + ["luz_" + k for k in LUCES]
            + ["aterrizaje_fpm", "aterrizaje_ias"])


def _celda(v):
    # Booleanos como 1/0: más fácil de graficar y de leer en una planilla.
    if v is None:
        return ""
    if v is True:
        return 1
    if v is False:
        return 0
    return v


def fila_desde_estado(estado, t_pc, t0):
    """Convierte la respuesta de /api/state en una fila del CSV (dict por columna)."""
    fila = {"t_pc": round(t_pc, 3), "t_rel": round(t_pc - t0, 3)}
    for k in CAMPOS_STATE:
        fila[k] = _celda(estado.get(k))
    luces = estado.get("lights") or {}
    for k in LUCES:
        fila["luz_" + k] = _celda(luces.get(k))
    at = estado.get("aterrizaje") or {}
    fila["aterrizaje_fpm"] = _celda(at.get("fpm"))
    fila["aterrizaje_ias"] = _celda(at.get("ias"))
    return fila


# ----------------------------------------------------------------------------
# Bucle de grabación
# ----------------------------------------------------------------------------

def pedir_estado(url, timeout=2.0):
    with urllib.request.urlopen(url.rstrip("/") + "/api/state", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def grabar(obtener, archivo, hz=4.0, segundos=None, reloj=time.time, dormir=time.sleep,
           avisar=print):
    """Pide el estado `hz` veces por segundo y escribe una fila por respuesta.

    `obtener`, `reloj` y `dormir` se pasan para poder probarlo sin red ni esperas.
    Si la app no responde, avisa una vez y sigue intentando (no corta la grabación:
    reiniciar la app a mitad de vuelo no debería perder lo grabado).
    Devuelve cuántas filas escribió.
    """
    periodo = 1.0 / hz
    t0 = reloj()
    filas = 0
    caida = False
    w = csv.DictWriter(archivo, fieldnames=COLUMNAS)
    w.writeheader()
    proximo = t0
    try:
        while segundos is None or reloj() - t0 < segundos:
            try:
                estado = obtener()
            except (urllib.error.URLError, OSError, ValueError) as e:
                if not caida:
                    avisar("La app no responde (%s). Sigo intentando..." % e)
                    caida = True
            else:
                if caida:
                    avisar("La app volvió a responder.")
                    caida = False
                w.writerow(fila_desde_estado(estado, reloj(), t0))
                filas += 1
                if filas % (int(hz) * 10 or 1) == 0:
                    archivo.flush()  # cada ~10 s: si se corta la luz, se pierde poco
            proximo += periodo
            espera = proximo - reloj()
            if espera > 0:
                dormir(espera)
            else:
                proximo = reloj()  # atrasado (la app tardó): no acumular deuda
    except KeyboardInterrupt:
        pass
    archivo.flush()
    return filas


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:5001", help="dirección de la app")
    p.add_argument("--hz", type=float, default=4.0, help="lecturas por segundo (4)")
    p.add_argument("--minutos", type=float, default=None, help="duración; sin esto, hasta Ctrl+C")
    p.add_argument("--salida", default=None, help="archivo CSV (por defecto en salidas/)")
    args = p.parse_args()

    ruta = args.salida
    if not ruta:
        os.makedirs(SALIDAS, exist_ok=True)
        ruta = os.path.join(SALIDAS, "vuelo-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".csv")
    print("Grabando %s a %.1f Hz en %s  (Ctrl+C para terminar)" % (args.url, args.hz, ruta))
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        n = grabar(lambda: pedir_estado(args.url), f, hz=args.hz,
                   segundos=args.minutos * 60 if args.minutos else None)
    print("Listo: %d filas en %s" % (n, ruta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
