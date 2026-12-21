"""Leer y escribir JSON sin perder datos cuando dos hilos tocan el mismo archivo.

En Windows, `os.replace` falla con PermissionError si alguien está leyendo el destino, y una
lectura puede fallar mientras lo reemplazan. Antes ese fallo pasajero se tomaba como "no hay
nada guardado": el viaje desaparecía y la siguiente escritura lo borraba de verdad.
"""
import json
import os
import time

INTENTOS = 6
ESPERA_S = 0.02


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


def leer_json(ruta):
    """El contenido. FileNotFoundError = no existe; ValueError = dañado; cualquier otro
    OSError = no se pudo leer AHORA (no significa que esté vacío)."""
    def leer():
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    return _con_reintentos(leer)


def escribir_json(ruta, datos, **opciones):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, **opciones)
    _con_reintentos(lambda: os.replace(tmp, ruta))
