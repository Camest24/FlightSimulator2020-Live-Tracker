"""
noche.py — Noche real en el mapa, como el globo de MSFS al elegir aeropuerto: el lado del
planeta donde es de noche se oscurece y ahí (solo ahí) se prenden las luces de las ciudades.

Por qué las imágenes se arman acá y no en el navegador
-------------------------------------------------------
Mapbox no deja recortar una capa de fotos con una forma: si se ponen las luces de la NASA
encima del mapa, se ven en todo el planeta, también donde es de día. Por eso el servidor
arma dos capas propias, en mosaicos (tiles) como cualquier mapa:

- sombra: un velo azul oscuro cuya transparencia depende de la altura del sol en cada
  píxel (degradé suave en el atardecer, no un corte de golpe).
- luces: las luces de Black Marble (NASA, VIIRS 2016, uso libre), con la transparencia
  = brillo de la luz × qué tan de noche es ahí. Donde es de día quedan transparentes.

La hora es la del SIMULADOR (Zulu y día del año), que manda el navegador en la URL
redondeada a 6 min (?t=&d=): si en MSFS adelantás la hora, la línea del día se corre.

Los mosaicos de la NASA solo existen hasta el zoom 8 y son de baja resolución: el frontend
muestra las luces solo de lejos (hasta zoom 9, ver OPAC_LUCES en map-setup.js); de cerca
queda la sombra sola.
Se guardan en data/luces_nasa/ (fuera de git) para no volver a bajarlos.
"""

import io
import math
import os
import threading
import urllib.request
from collections import OrderedDict

import numpy as np
from PIL import Image

from server.core import DATA_DIR

NASA_URL = ("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/"
            "2016-01-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png")
NASA_ZOOM_MAX = 8
CACHE_DIR = os.path.join(DATA_DIR, "luces_nasa")
TAM = 256

# Altura del sol (grados) en la que empieza y termina cada cosa. La sombra arranca un poco
# antes de la puesta (el sol bajo ya oscurece) y llega al máximo con el fin del crepúsculo
# náutico. Las luces empiezan con el sol ya 5° abajo y están a pleno a -12°: al principio
# se prendían con la puesta (de 0,5° a -6,5°) y en las pruebas se veían "muy antes", con el
# mapa todavía claro (de -3° a -10° tampoco alcanzó). En Rionegro, a fines de noviembre,
# eso es de 18:00 a 18:30 (el sol se pone 17:41).
# Si se cambian, cambiar también cuantaNoche() en map-setup.js.
SOMBRA_DESDE, SOMBRA_HASTA, SOMBRA_MAX = 3.0, -12.0, 0.78
LUCES_DESDE, LUCES_HASTA = -5.0, -12.0
COLOR_SOMBRA = (4, 9, 24)
COLOR_LUZ = np.array([255, 196, 118], dtype=np.float32)   # sodio: amarillo anaranjado

_bajando = threading.Semaphore(4)          # a la NASA, de a pocos pedidos a la vez
_cache = OrderedDict()                     # (capa, z, x, y, t, d) -> png ya armado
_cache_lock = threading.Lock()
CACHE_MAX = 400
_VACIO = None


def _png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False, compress_level=3)
    return buf.getvalue()


def vacio():
    """Mosaico transparente (lo que se devuelve si algo falla: el mapa sigue de día)."""
    global _VACIO
    if _VACIO is None:
        _VACIO = _png(Image.new("RGBA", (TAM, TAM), (0, 0, 0, 0)))
    return _VACIO


# ---- Sol -----------------------------------------------------------------------------
def _sol(zulu_s, dia):
    """Declinación y longitud del punto subsolar (grados), con las fórmulas cortas de
    siempre (alcanzan de sobra para dibujar el día y la noche)."""
    decl = 23.44 * math.sin(2 * math.pi * (284 + dia) / 365.0)
    b = 2 * math.pi * (dia - 81) / 364.0
    ecuacion_min = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    lon_sol = -15.0 * (zulu_s / 3600.0 - 12.0 + ecuacion_min / 60.0)
    return decl, lon_sol


def _altura_sol(z, x, y, zulu_s, dia):
    """Altura del sol (grados) en cada píxel del mosaico z/x/y (Web Mercator)."""
    n = 2.0 ** z
    i = (np.arange(TAM, dtype=np.float64) + 0.5) / TAM
    lon = (x + i) / n * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (y + i) / n))))
    lon, lat = np.meshgrid(lon, lat)
    decl, lon_sol = _sol(zulu_s, dia)
    la, de = np.radians(lat), math.radians(decl)
    h = np.radians(lon - lon_sol)
    s = np.sin(la) * math.sin(de) + np.cos(la) * math.cos(de) * np.cos(h)
    return np.degrees(np.arcsin(np.clip(s, -1, 1)))


def _rampa(alt, desde, hasta):
    """0 con el sol en `desde` o más alto, 1 en `hasta` o más bajo, suave en el medio."""
    k = np.clip((desde - alt) / (desde - hasta), 0, 1)
    return k * k * (3 - 2 * k)


# ---- Mosaicos de la NASA ------------------------------------------------------------
def _nasa(z, x, y):
    """Mosaico de Black Marble como arreglo RGB (o None si no hay / no se pudo bajar)."""
    ruta = os.path.join(CACHE_DIR, str(z), str(x), "%d.png" % y)
    if not os.path.exists(ruta):
        with _bajando:
            if not os.path.exists(ruta):
                try:
                    req = urllib.request.Request(NASA_URL.format(z=z, x=x, y=y),
                                                 headers={"User-Agent": "msfs-live-tracker"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        datos = r.read()
                except Exception:
                    return None
                os.makedirs(os.path.dirname(ruta), exist_ok=True)
                tmp = ruta + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(datos)
                os.replace(tmp, ruta)
    try:
        return np.asarray(Image.open(ruta).convert("RGB"), dtype=np.float32)
    except Exception:
        return None


# ---- Capas --------------------------------------------------------------------------
def _sombra(z, x, y, t, d):
    k = _rampa(_altura_sol(z, x, y, t, d), SOMBRA_DESDE, SOMBRA_HASTA) * SOMBRA_MAX
    rgba = np.empty((TAM, TAM, 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = COLOR_SOMBRA
    rgba[..., 3] = (k * 255).astype(np.uint8)
    return _png(Image.fromarray(rgba, "RGBA"))


def _luces(z, x, y, t, d):
    if z > NASA_ZOOM_MAX:
        return vacio()
    noche = _rampa(_altura_sol(z, x, y, t, d), LUCES_DESDE, LUCES_HASTA)
    if not noche.any():
        return vacio()                      # mosaico entero de día: ni se baja el de la NASA
    rgb = _nasa(z, x, y)
    if rgb is None:
        return vacio()
    # Black Marble trae el suelo azul oscuro y las ciudades amarillas: solo queremos las
    # luces. El brillo decide cuánto se ve cada píxel; el suelo queda transparente.
    brillo = (0.3 * rgb[..., 0] + 0.59 * rgb[..., 1] + 0.11 * rgb[..., 2]) / 255.0
    luz = np.clip((brillo - 0.13) / 0.42, 0, 1)
    color = rgb * 0.35 + COLOR_LUZ * 0.65
    # Los núcleos de las ciudades grandes, casi blancos (como en el globo de MSFS)
    color = color + (255 - color) * np.clip((brillo - 0.75) / 0.25, 0, 1)[..., None]
    rgba = np.empty((TAM, TAM, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(color, 0, 255).astype(np.uint8)
    rgba[..., 3] = (np.clip(luz * noche, 0, 1) * 255).astype(np.uint8)
    return _png(Image.fromarray(rgba, "RGBA"))


def _ciudad(z, x, y, _t, _d):
    """Qué tan iluminada está cada zona, en grises y sin importar la hora: la vista de pasajero
    (static/vista/paisaje.js) prende las luces ella misma, con el sol del vuelo."""
    rgb = _nasa(z, x, y) if z <= NASA_ZOOM_MAX else None
    if rgb is None:
        return None                         # que el navegador no guarde un mosaico vacío por un fallo de red
    brillo = (0.3 * rgb[..., 0] + 0.59 * rgb[..., 1] + 0.11 * rgb[..., 2]) / 255.0
    return _png(Image.fromarray((np.clip((brillo - 0.13) / 0.6, 0, 1) * 255).astype(np.uint8), "L"))


CAPAS = {"sombra": _sombra, "luces": _luces, "ciudad": _ciudad}


def mosaico(capa, z, x, y, t, d):
    """PNG del mosaico pedido. `t` = hora Zulu en segundos, `d` = día del año."""
    fn = CAPAS.get(capa)
    if fn is None or z < 0 or z > 22 or not (0 <= x < 2 ** z) or not (0 <= y < 2 ** z):
        return None
    clave = (capa, z, x, y, int(t), int(d))
    with _cache_lock:
        if clave in _cache:
            _cache.move_to_end(clave)
            return _cache[clave]
    try:
        png = fn(z, x, y, float(t) % 86400, int(d))
    except Exception:
        png = vacio()
    if png is None:
        return None
    with _cache_lock:
        _cache[clave] = png
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return png
