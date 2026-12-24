"""Leer y escribir JSON sin perder datos: dos hilos a la vez, un corte de luz o un disco que falla.

En Windows, `os.replace` falla con PermissionError si alguien está leyendo el destino, y una
lectura puede fallar mientras lo reemplazan. Antes ese fallo pasajero se tomaba como "no hay
nada guardado": el viaje desaparecía y la siguiente escritura lo borraba de verdad.

Un archivo dañado tampoco es "no hay nada" (2026-12-24): con perfiles.json a medias la app creaba un
piloto nuevo encima y los demás se perdían sin aviso. Lo que no se puede volver a armar (pilotos, viaje,
historial, álbum) se escribe con una copia al lado, y de ahí vuelve solo.
"""
import json
import os
import shutil
import threading
import time

try:
    import msvcrt
except ImportError:             # fuera de Windows (nunca en uso real): sin candado
    msvcrt = None

INTENTOS = 6
ESPERA_S = 0.02
COPIA = ".bak"
_rescate = threading.Lock()
_tomadas = []                   # abiertos mientras viva la app: cerrarlos soltaría la carpeta


def tomar(carpeta, espera_s=5.0):
    """Al arrancar: esta copia de la app se queda con la carpeta de datos. False = ya la tiene otra que
    sigue abierta. Los candados de `threading` solo sirven dentro de un proceso: con dos copias a la vez
    (iniciar.bat y la que lanza MSFS), una borraba lo que acababa de guardar la otra (2026-12-24).
    Windows la suelta solo cuando el proceso termina, también si lo matan. `espera_s`: por si la
    anterior todavía se está cerrando."""
    if msvcrt is None:
        return True
    try:
        os.makedirs(carpeta, exist_ok=True)
        f = open(os.path.join(carpeta, "app.lock"), "ab")
    except OSError:
        return True                 # sin poder ni preguntar, mejor abrir que dejar al usuario sin app
    limite = time.monotonic() + espera_s
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            _tomadas.append(f)
            return True
        except OSError:
            if time.monotonic() >= limite:
                f.close()
                return False
            time.sleep(0.2)


def _con_reintentos(fn):
    for i in range(INTENTOS):
        try:
            return fn()
        except FileNotFoundError:
            raise
        except OSError:
            if i == INTENTOS - 1:
                raise
            time.sleep(ESPERA_S * (i + 1))


def _leer(ruta, tipo):
    def leer():
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    datos = _con_reintentos(leer)
    if tipo and not isinstance(datos, tipo):
        raise ValueError("%s no tiene lo que debería" % ruta)
    return datos


def leer_json(ruta, tipo=None):
    """El contenido. FileNotFoundError = no existe; ValueError = dañado y sin copia; cualquier otro
    OSError = no se pudo leer AHORA (no significa que esté vacío).
    `tipo`: dict o list, lo que ese archivo tiene que ser; si es otra cosa también está dañado."""
    try:
        return _leer(ruta, tipo)
    except ValueError:
        pass
    with _rescate:
        try:
            return _leer(ruta, tipo)         # otro hilo ya lo arregló mientras esperábamos
        except ValueError:
            return _de_la_copia(ruta, tipo)


def _de_la_copia(ruta, tipo):
    # Lo que quedó se aparta una sola vez, por si algo se puede salvar a mano
    aparte = "%s.danado-%d" % (ruta, os.path.getmtime(ruta))
    if not os.path.exists(aparte):
        _con_reintentos(lambda: shutil.copyfile(ruta, aparte))
    try:
        datos = _leer(ruta + COPIA, tipo)
    except FileNotFoundError:
        raise ValueError("%s está dañado y no tiene copia" % ruta) from None
    print("%s estaba dañado: sigo con la copia." % os.path.basename(ruta), flush=True)
    shutil.copyfile(ruta + COPIA, ruta + ".rescate")
    _con_reintentos(lambda: os.replace(ruta + ".rescate", ruta))
    return datos


def _escribir(ruta, datos, opciones):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, **opciones)
        # Que el contenido esté en el disco antes de cambiarle el nombre (3 ms). Si no, Windows puede hacerlo
        # al revés, y un corte de luz en el medio deja el archivo nuevo lleno de ceros
        f.flush()
        os.fsync(f.fileno())
    _con_reintentos(lambda: os.replace(tmp, ruta))


def escribir_json(ruta, datos, copia=False, **opciones):
    """`copia`: deja otra igual al lado (.bak), a la que se vuelve si esta se daña."""
    _escribir(ruta, datos, opciones)
    if copia:
        try:
            _escribir(ruta + COPIA, datos, opciones)
        except OSError:
            pass            # lo principal ya quedó; la copia se pone al día en la próxima
