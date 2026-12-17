"""Fase 0, pruebas 0.4, 0.5 y 0.10: qué variables exponen TUS aviones, qué aerolínea dice
cada librea y qué variables de GSX Pro cambian de verdad.

Se corre con MSFS abierto y el avión cargado (la app puede estar abierta o no). Mientras
corre, tocas cosas en cabina (cinturones, no fumar, luces, freno, motores, puertas) o
pides servicios de GSX, y el script anota qué variable cambió y cuándo. Al terminar
(Ctrl+C o --minutos) guarda un JSON por avión en tools/fase0/salidas/aviones/.

    python tools/fase0/variables_avion.py                 # graba hasta Ctrl+C
    python tools/fase0/variables_avion.py --minutos 10
    python tools/fase0/variables_avion.py --buscar-gsx    # solo lista las variables de GSX
    python tools/fase0/variables_avion.py --resumen       # tabla avión × variable

GSX: los nombres NO se asumen. Se buscan en la carpeta donde está instalado GSX
(textos con FSDT_GSX_...); se pueden sumar más con --lvars archivo.txt (uno por línea,
con o sin el "L:"). En MSFS una L:var que no existe se lee como 0, así que lo único que
prueba que una variable existe y sirve es que CAMBIE durante la prueba.

Costo para el sim: se pide cada variable una vez por segundo (por defecto) SIN esperar
la respuesta, como las lecturas lentas de la app. Es una herramienta de prueba: no queda
corriendo dentro de la app.
"""

import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDAS = os.path.join(AQUI, "salidas", "aviones")

# ----------------------------------------------------------------------------
# Qué se lee
# ----------------------------------------------------------------------------
# (etiqueta, nombre de la SimVar, unidad). Nombres del SDK de MSFS 2020; cada uno va
# en su propio pedido (la librería comparte UN pedido para todas las ":índice").

IDENTIDAD = [  # 0.5: ¿se detecta la aerolínea?
    ("titulo", "TITLE", "String"),
    ("atc_airline", "ATC AIRLINE", "String"),
    ("atc_flight_number", "ATC FLIGHT NUMBER", "String"),
    ("atc_id", "ATC ID", "String"),
    ("atc_type", "ATC TYPE", "String"),
    ("atc_model", "ATC MODEL", "String"),
    ("atc_heavy", "ATC HEAVY", "Bool"),
]

VARIABLES_CABINA = [  # 0.4: ¿cambian al tocarlas en cabina?
    ("cinturones", "CABIN SEATBELTS ALERT SWITCH", "Bool"),
    ("no_fumar", "CABIN NO SMOKING ALERT SWITCH", "Bool"),
    ("freno_parqueo", "BRAKE PARKING POSITION", "Position"),
    ("freno_parqueo_ind", "BRAKE PARKING INDICATOR", "Bool"),
    ("bateria", "ELECTRICAL MASTER BATTERY", "Bool"),
    ("apu_rpm", "APU PCT RPM", "Percent over 100"),
    ("motor_1", "GENERAL ENG COMBUSTION:1", "Bool"),
    ("motor_2", "GENERAL ENG COMBUSTION:2", "Bool"),
    ("motor_3", "GENERAL ENG COMBUSTION:3", "Bool"),
    ("motor_4", "GENERAL ENG COMBUSTION:4", "Bool"),
    ("luz_beacon", "LIGHT BEACON", "Bool"),
    ("luz_nav", "LIGHT NAV", "Bool"),
    ("luz_strobe", "LIGHT STROBE", "Bool"),
    ("luz_taxi", "LIGHT TAXI", "Bool"),
    ("luz_landing", "LIGHT LANDING", "Bool"),
    ("luz_logo", "LIGHT LOGO", "Bool"),
    ("luz_wing", "LIGHT WING", "Bool"),
    ("luz_cabina", "LIGHT CABIN", "Bool"),
    ("puerta_0", "EXIT OPEN:0", "Percent over 100"),
    ("puerta_1", "EXIT OPEN:1", "Percent over 100"),
    ("puerta_2", "EXIT OPEN:2", "Percent over 100"),
    ("puerta_3", "EXIT OPEN:3", "Percent over 100"),
    ("flaps", "FLAPS HANDLE INDEX", "Number"),
    ("spoilers", "SPOILERS HANDLE POSITION", "Percent over 100"),
    ("tren", "GEAR HANDLE POSITION", "Bool"),
    ("pushback", "PUSHBACK STATE", "Enum"),
    ("agl", "PLANE ALT ABOVE GROUND", "Feet"),
    ("en_tierra", "SIM ON GROUND", "Bool"),
]

# Dónde suele quedar GSX Pro instalado. Se busca en todas; lo que no existe se salta.
CARPETAS_GSX = [
    r"D:\FS2020\Community\fsdreamteam-gsx-pro",
    r"D:\MSFS_Addons\fsdreamteam-gsx-pro",
    r"C:\Program Files\Addon Manager",
    os.path.join(os.environ.get("APPDATA", ""), "Virtuali"),
]
RE_GSX = re.compile(rb"FSDT_GSX_[A-Z0-9_]+")
MAX_BYTES_ARCHIVO = 64 * 1024 * 1024


# ----------------------------------------------------------------------------
# Lógica pura (se prueba sin MSFS en tests/test_fase0.py)
# ----------------------------------------------------------------------------

def buscar_lvars_gsx(carpetas):
    """Nombres FSDT_GSX_* que aparecen en los archivos de las carpetas de GSX.

    Solo busca el texto del nombre (como un buscador de archivos): no abre ni interpreta
    los programas. Devuelve (nombres ordenados, {nombre: primer archivo donde salió})."""
    donde = {}
    for base in carpetas:
        if not base or not os.path.isdir(base):
            continue
        for raiz, _dirs, archivos in os.walk(base):
            for nombre in archivos:
                ruta = os.path.join(raiz, nombre)
                try:
                    if os.path.getsize(ruta) > MAX_BYTES_ARCHIVO:
                        continue
                    with open(ruta, "rb") as f:
                        datos = f.read()
                except OSError:
                    continue
                for m in RE_GSX.findall(datos):
                    donde.setdefault(m.decode("ascii"), ruta)
    return sorted(donde), donde


def leer_lista_lvars(ruta):
    """Archivo de texto, un nombre por línea; acepta "L:" delante y comentarios con #."""
    nombres = []
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            linea = linea.split("#", 1)[0].strip()
            if linea.upper().startswith("L:"):
                linea = linea[2:]
            if linea and linea not in nombres:
                nombres.append(linea)
    return nombres


def normalizar(v):
    """Strings de SimConnect llegan como bytes con relleno; números como float."""
    if isinstance(v, bytes):
        return v.decode("utf-8", "ignore").replace("\x00", "").strip()
    if isinstance(v, float):
        return round(v, 3)
    return v


class Registro:
    """Junta las lecturas: valor inicial, cada cambio y las que nunca respondieron."""

    def __init__(self, etiquetas):
        self.etiquetas = list(etiquetas)
        self.inicial = {}
        self.actual = {}
        self.cambios = []  # [t_rel, etiqueta, antes, después]

    def actualizar(self, t_rel, valores):
        """`valores`: {etiqueta: valor o None}. Devuelve los cambios de esta vuelta."""
        nuevos = []
        for k, v in valores.items():
            if v is None:
                continue
            v = normalizar(v)
            if k not in self.inicial:
                self.inicial[k] = v
            elif v != self.actual.get(k):
                nuevos.append([round(t_rel, 1), k, self.actual.get(k), v])
            self.actual[k] = v
        self.cambios.extend(nuevos)
        return nuevos

    def resumen(self):
        cambiaron = sorted({c[1] for c in self.cambios})
        return {
            "cambiaron": cambiaron,
            "fijas": sorted(k for k in self.inicial if k not in cambiaron),
            "sin_respuesta": sorted(k for k in self.etiquetas if k not in self.inicial),
        }


def matriz_markdown(informes):
    """Tabla avión × variable con lo que pasó en cada prueba guardada.

    ✔ cambió (la variable sirve en ese avión) · = no cambió (o no se tocó) ·
    ✖ no respondió."""
    if not informes:
        return "_No hay pruebas guardadas todavía._\n"
    de_identidad = {e[0] for e in IDENTIDAD}
    etiquetas = []
    for inf in informes:
        for k in inf["etiquetas"]:
            if k not in etiquetas and k not in de_identidad:
                etiquetas.append(k)
    cab = "| Avión | Aerolínea (ATC) | " + " | ".join(etiquetas) + " |"
    sep = "|" + "---|" * (len(etiquetas) + 2)
    filas = [cab, sep]
    for inf in informes:
        r = inf["resumen"]
        ident = inf.get("identidad", {})
        celdas = []
        for k in etiquetas:
            if k in r["cambiaron"]:
                celdas.append("✔")
            elif k in r["sin_respuesta"]:
                celdas.append("✖")
            else:
                celdas.append("=")
        filas.append("| %s | %s | %s |" % (ident.get("titulo") or "?",
                                           ident.get("atc_airline") or "—",
                                           " | ".join(celdas)))
    return "\n".join(filas) + "\n"


def nombre_archivo(titulo, cuando):
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", titulo or "avion").strip("_")[:60] or "avion"
    return "%s-%s.json" % (base, cuando.strftime("%Y%m%d-%H%M%S"))


# ----------------------------------------------------------------------------
# Lectura del simulador
# ----------------------------------------------------------------------------

class Lector:
    """Un pedido de SimConnect por variable, leído SIN esperar (como _leer_sin_esperar
    en app.py): se toma lo que llegó de la vuelta anterior y se vuelve a pedir.

    `crear(nombre, unidad)` arma el pedido; se pasa para poder probarlo sin MSFS."""

    def __init__(self, sm, variables, crear):
        self.sm = sm
        self.pedidos = {k: crear(nombre, unidad) for k, nombre, unidad in variables}
        self.ultimo = {k: None for k in self.pedidos}

    def vuelta(self):
        for k, r in self.pedidos.items():
            if r.outData is not None:  # request_data() lo pone en None: se guarda antes
                self.ultimo[k] = r.outData
            if r._deff_test():
                self.sm.request_data(r)
        return dict(self.ultimo)


def _crear_request(sm):
    from SimConnect.RequestList import Request

    def crear(nombre, unidad):
        return Request((nombre.encode(), unidad.encode()), sm, _time=0)
    return crear


def grabar(lector, registro, segundos, cada, avisar=print, reloj=time.time, dormir=time.sleep):
    t0 = reloj()
    try:
        while segundos is None or reloj() - t0 < segundos:
            for t, k, antes, despues in registro.actualizar(reloj() - t0, lector.vuelta()):
                avisar("%7.1f s  %-28s %s -> %s" % (t, k, antes, despues))
            dormir(cada)
    except KeyboardInterrupt:
        pass
    # Una última vuelta para no perder lo que llegó después del último pedido.
    registro.actualizar(reloj() - t0, lector.vuelta())


# ----------------------------------------------------------------------------
# Comandos
# ----------------------------------------------------------------------------

def cmd_buscar_gsx(carpetas):
    nombres, donde = buscar_lvars_gsx(carpetas)
    existentes = [c for c in carpetas if c and os.path.isdir(c)]
    if not existentes:
        print("No encontré ninguna carpeta de GSX en:")
        for c in carpetas:
            print("   ", c)
        print("Si está en otra parte: --gsx-carpeta RUTA")
        return []
    print("Busqué en:", ", ".join(existentes))
    print("%d variables FSDT_GSX_*:" % len(nombres))
    for n in nombres:
        print("   L:%s   (en %s)" % (n, donde[n]))
    return nombres


def cmd_resumen():
    informes = []
    for ruta in sorted(glob.glob(os.path.join(SALIDAS, "*.json"))):
        with open(ruta, encoding="utf-8") as f:
            informes.append(json.load(f))
    tabla = matriz_markdown(informes)
    print(tabla)
    gsx = sorted({k for inf in informes for k in inf["resumen"]["cambiaron"] if k.startswith("L:")})
    if gsx:
        print("L:vars que cambiaron en alguna prueba:", ", ".join(gsx))
    return tabla


def cmd_grabar(args):
    carpetas = CARPETAS_GSX + ([args.gsx_carpeta] if args.gsx_carpeta else [])
    gsx, _ = buscar_lvars_gsx(carpetas)
    extra = leer_lista_lvars(args.lvars) if args.lvars else []
    lvars = [n for n in dict.fromkeys(gsx + extra)]
    variables = (IDENTIDAD + VARIABLES_CABINA
                 + [("L:" + n, "L:" + n, "Number") for n in lvars])
    print("Leyendo %d variables (%d L:vars, %d de GSX encontradas en disco)."
          % (len(variables), len(lvars), len(gsx)))
    if not gsx:
        print("Ojo: no encontré GSX instalado; la prueba 0.10 queda para cuando esté.")

    from SimConnect import SimConnect
    try:
        sm = SimConnect()
    except Exception as e:  # la librería tira Exception genérica si MSFS no está abierto
        print("No pude conectar con MSFS (%s). ¿Está abierto y con el avión cargado?" % e)
        return 1
    lector = Lector(sm, variables, _crear_request(sm))
    registro = Registro([v[0] for v in variables])
    print("Conectado. Toca cosas en cabina / pide servicios de GSX. Ctrl+C para terminar.\n")
    grabar(lector, registro, args.minutos * 60 if args.minutos else None, args.cada)
    try:
        sm.exit()
    except Exception:
        pass

    identidad = {k: registro.actual.get(k) for k, _n, _u in IDENTIDAD}
    informe = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "identidad": identidad,
        "etiquetas": registro.etiquetas,
        "inicial": registro.inicial,
        "cambios": registro.cambios,
        "resumen": registro.resumen(),
        "lvars_gsx_en_disco": gsx,
    }
    os.makedirs(SALIDAS, exist_ok=True)
    ruta = os.path.join(SALIDAS, nombre_archivo(identidad.get("titulo"), datetime.now()))
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(informe, f, ensure_ascii=False, indent=2)

    r = informe["resumen"]
    print("\nAvión: %s | aerolínea ATC: %s | vuelo: %s | matrícula: %s"
          % (identidad.get("titulo"), identidad.get("atc_airline"),
             identidad.get("atc_flight_number"), identidad.get("atc_id")))
    print("Cambiaron:     ", ", ".join(r["cambiaron"]) or "—")
    print("Sin respuesta: ", ", ".join(r["sin_respuesta"]) or "—")
    print("Guardado en", ruta)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--minutos", type=float, default=None, help="duración; sin esto, hasta Ctrl+C")
    p.add_argument("--cada", type=float, default=1.0, help="segundos entre lecturas (1)")
    p.add_argument("--lvars", default=None, help="archivo con L:vars extra, una por línea")
    p.add_argument("--gsx-carpeta", default=None, help="otra carpeta donde buscar GSX")
    p.add_argument("--buscar-gsx", action="store_true", help="solo listar las variables de GSX")
    p.add_argument("--resumen", action="store_true", help="tabla con todas las pruebas guardadas")
    args = p.parse_args()
    if args.buscar_gsx:
        cmd_buscar_gsx(CARPETAS_GSX + ([args.gsx_carpeta] if args.gsx_carpeta else []))
    elif args.resumen:
        cmd_resumen()
    else:
        return cmd_grabar(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
