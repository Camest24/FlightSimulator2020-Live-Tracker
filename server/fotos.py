"""
fotos.py — El álbum del piloto: las fotos que toma con el botón de la vista de pasajero y las del simulador.

Solo se guarda una foto cuando la persona toca el botón. Todo queda en este PC (data/fotos/), nunca sale de la casa.
Cada una lleva dónde y cuándo fue EN EL JUEGO; lo que no se sabe no se inventa, simplemente no sale.
"""
import io
import os
import re
import threading
import time

from server import archivos
from server.core import DATA_DIR

CARPETA = os.path.join(DATA_DIR, "fotos")
TIPOS = ("pasajero", "piloto")
PESO_MAX = 8_000_000
MINI = 480                  # ancho de la foto chica de la lista
_lock = threading.Lock()
_pendientes = set()         # las borradas que Windows todavía no soltó


def _indice():
    """Si está ocupado sube el error: tomarlo como un álbum vacío hacía que la foto nueva borrara las demás."""
    try:
        l = archivos.leer_json(os.path.join(CARPETA, "fotos.json"), list)
    except (FileNotFoundError, ValueError):
        return []
    return [x for x in l if isinstance(x, dict) and x.get("id")]


def _escribir(l):
    os.makedirs(CARPETA, exist_ok=True)
    archivos.escribir_json(os.path.join(CARPETA, "fotos.json"), l, copia=True)


def momento(sol):
    """Cómo estaba la luz, para el pie de la foto."""
    if not sol:
        return None
    el = sol["el"]
    sube = sol["az"] < 180
    return ("De noche" if el < -8 else "Amaneciendo" if sube and el < 5 else "Atardeciendo" if el < 5 else "De día")


def guardar(jpg, tipo, perfil, datos):
    """La foto recién tomada. ValueError si no es una foto o pesa demasiado."""
    if tipo not in TIPOS or not jpg or len(jpg) > PESO_MAX or jpg[:3] != b"\xff\xd8\xff":
        raise ValueError("no es una foto")
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(jpg)).convert("RGB")
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError("foto dañada") from e
    with _lock:
        l, i = _indice(), int(time.time() * 1000)
        while any(x["id"] == str(i) for x in l):
            i += 1
        f = {"id": str(i), "tipo": tipo, "perfil": perfil, "t": time.time(), "ancho": im.width, "alto": im.height}
        f.update({k: v for k, v in datos.items() if v not in (None, "")})
        os.makedirs(CARPETA, exist_ok=True)
        with open(os.path.join(CARPETA, f["id"] + ".jpg"), "wb") as s:
            s.write(jpg)
        im.thumbnail((MINI, MINI))
        im.save(os.path.join(CARPETA, f["id"] + "_m.jpg"), "JPEG", quality=82)
        _escribir(l + [f])
    return f


def listar(perfil):
    """Las de ese piloto, la última primero."""
    with _lock:
        l = _indice()
    return sorted((x for x in l if x.get("perfil") == perfil), key=lambda x: x.get("t") or 0, reverse=True)


def pilotos():
    """Los que tienen fotos en el álbum, aunque ya no estén."""
    with _lock:
        return {x.get("perfil") for x in _indice()}


def ruta(ident, mini=False):
    """El archivo de una foto, o None. Solo números: así nadie sale de la carpeta."""
    if not re.fullmatch(r"\d{1,16}", str(ident)):
        return None
    r = os.path.join(CARPETA, str(ident) + ("_m" if mini else "") + ".jpg")
    return r if os.path.isfile(r) else None


def borrar(ident, perfil):
    with _lock:
        l = _indice()
        if not any(x["id"] == ident and x.get("perfil") == perfil for x in l):
            return False
        _escribir([x for x in l if x["id"] != ident])
        _pendientes.update(r for r in (ruta(ident), ruta(ident, True)) if r)
        # Windows no deja borrar un archivo que justo se está mandando al iPad: ya no sale en el álbum, y se quita al siguiente
        for r in list(_pendientes):
            try:
                os.remove(r)
            except FileNotFoundError:
                pass
            except OSError:
                continue
            _pendientes.discard(r)
    return True
