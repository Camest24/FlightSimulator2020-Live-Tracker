"""Las montañas de verdad alrededor de un aeropuerto, para revisar (o calcular) las alturas mínimas.

Las alturas mínimas por sector salen de una base de 2018 y el usuario preguntó cómo hacer para que no fueran
viejas. Las montañas no cambian: con el relieve se ve si la cifra vieja todavía las pasa, y donde no hay
ninguna carta se calcula una con la regla de siempre (el cerro más alto a 25 millas más 5 de colchón, más
2.000 pies en montaña o 1.000 en tierra plana). Es una cuenta nuestra, no una carta: siempre se dice.

Relieve: mosaicos «terrarium» de AWS, los mismos de la pantalla Alturas, sin clave. No trae torres ni
edificios. ARCHIVO queda en None salvo en la app de verdad: ni las pruebas ni la demo salen a internet."""
import functools
import io
import json
import math
import os
import threading
import time
import urllib.request

import numpy as np
from PIL import Image

ARCHIVO = None
URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/%d/%d/%d.png"
ZOOM = 10                    # ~150 m por punto: más fino pesa cuatro veces más y casi no cambia la cifra
COLCHON_NM = 5.0
REINTENTO_S = 600.0          # sin internet no se insiste en cada pedido
_lock = threading.Lock()
_hechos = None               # {clave: [{cerro, ft}] por sector}
_en_curso = {}               # {clave: hora en que se pidió}


@functools.lru_cache(maxsize=32)          # los puntos de una llegada caen en los mismos mosaicos
def _mosaico(x, y):
    req = urllib.request.Request(URL % (ZOOM, x, y), headers={"User-Agent": "msfs-tracker/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        a = np.asarray(Image.open(io.BytesIO(r.read())).convert("RGB"), dtype=np.float32)
    return (a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768) * 3.28084


def _sin_picos(a):
    """En la costa el relieve trae puntos dañados: junto a Cartagena sale un «cerro» de 7.700 pies pegado a un
    hueco de 1.900 bajo el mar. Lo que sube más de 1.500 pies desde bajo el mar en 450 metros se descarta."""
    b = np.pad(a, 3, mode="edge")
    bajo = np.min([b[i:i + a.shape[0], 3:-3] for i in range(7)], axis=0)
    b = np.pad(bajo, 3, mode="edge")
    bajo = np.min([b[3:-3, i:i + a.shape[1]] for i in range(7)], axis=0)
    return np.where((bajo < -150) & (a - bajo > 1500), 0, a)


def _zona(lat, lon, nm):
    """(altura en pies, distancia en millas, rumbo desde el centro) de cada punto del cuadro."""
    n = 2 ** ZOOM * 256
    fila = lambda la: (.5 - math.log(math.tan(math.pi / 4 + math.radians(la) / 2)) / (2 * math.pi)) * n
    col = lambda lo: (lo + 180) / 360 * n
    dla, coseno = nm / 60, math.cos(math.radians(lat))
    xs = range(int(col(lon - dla / coseno)) // 256, int(col(lon + dla / coseno)) // 256 + 1)
    ys = range(int(fila(lat + dla)) // 256, int(fila(lat - dla)) // 256 + 1)
    pies = _sin_picos(np.block([[_mosaico(x % 2 ** ZOOM, y) for x in xs] for y in ys]))
    lo = (np.arange(pies.shape[1]) + xs[0] * 256 + .5) / n * 360 - 180
    la = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * (np.arange(pies.shape[0]) + ys[0] * 256 + .5) / n))))
    e, nn = np.meshgrid((lo - lon) * 60 * coseno, (la - lat) * 60)
    return pies, np.hypot(e, nn), np.degrees(np.arctan2(e, nn)) % 360


def por_sector(pies, dist, rumbo, nm, des):
    """[{cerro, ft}] por sector. `cerro`: lo más alto dentro del sector. `ft`: la mínima calculada, contando
    también lo que asoma a 5 millas por fuera del círculo y a los lados."""
    out = []
    for i, de in enumerate(des):
        ancho = ((des[(i + 1) % len(des)] - de) % 360) or 360
        d = (rumbo - de) % 360
        dentro = d <= ancho
        fuera = np.minimum(360 - d, np.abs(d - ancho))          # grados hasta el lado más cercano
        lado = (fuera < 90) & (dist * np.sin(np.radians(np.minimum(fuera, 90))) <= COLCHON_NM)
        cerro = max(0.0, float(pies[dentro & (dist <= nm)].max()))
        alto = max(0.0, float(pies[(dentro | lado) & (dist <= nm + COLCHON_NM)].max()))
        out.append({"cerro": int(round(cerro)), "ft": int(math.ceil((alto + (2000 if alto > 3000 else 1000)) / 100) * 100)})
    return out


def cerro_en_caja(lat, lon, rumbo, lado, adelante, atras, al_lado, al_otro):
    """Lo más alto (pies) en la caja donde se dan vueltas (server/vueltas.py), o None si no se pudo leer. Espera por internet."""
    if not ARCHIVO:
        return None
    try:
        pies, dist, r = _zona(lat, lon, math.hypot(max(adelante, atras), max(al_lado, al_otro)))
    except Exception as e:
        print("[relieve] no se pudo leer el relieve: %s" % e)
        return None
    a = np.radians(r - rumbo)
    x, y = dist * np.cos(a), dist * np.sin(a) * lado
    return int(max(0.0, float(pies[(x <= adelante) & (x >= -atras) & (y <= al_lado) & (y >= -al_otro)].max())))


def _clave(c):
    return "%.4f,%.4f,%g,%s" % (c["lat"], c["lon"], c["nm"], "/".join("%g" % s["de"] for s in c["sectores"]))


def _leidos():
    global _hechos
    if _hechos is None:
        try:
            with open(ARCHIVO, encoding="utf-8") as f:
                _hechos = json.load(f)
        except (OSError, ValueError):
            _hechos = {}
    return _hechos


def _calcular(faltan):
    for k, c in faltan:
        try:
            r = por_sector(*_zona(c["lat"], c["lon"], c["nm"] + COLCHON_NM), c["nm"], [s["de"] for s in c["sectores"]])
        except Exception as e:                       # sin internet o un mosaico dañado: se queda la cifra de la carta
            print("[relieve] no se pudo leer el relieve: %s" % e)
            return
        with _lock:
            _leidos()[k] = r
            _en_curso.pop(k, None)
            try:
                with open(ARCHIVO + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(_hechos, f)
                os.replace(ARCHIVO + ".tmp", ARCHIVO)
            except OSError:
                pass


def de(circulos):
    """([lista por círculo o None], calculando). Lo que falta se calcula aparte: nadie espera por internet."""
    if not ARCHIVO:
        return [None] * len(circulos), False
    with _lock:
        ya, ahora = _leidos(), time.monotonic()
        ks = [_clave(c) for c in circulos]
        faltan = [(k, c) for k, c in zip(ks, circulos) if k not in ya and ahora - _en_curso.get(k, -1e9) > REINTENTO_S]
        _en_curso.update({k: ahora for k, _c in faltan})
        out = [ya.get(k) for k in ks]
    if faltan:
        threading.Thread(target=_calcular, args=(faltan,), daemon=True).start()
    # Pasado medio minuto ya no se espera: falló, y se vuelve a intentar más tarde
    return out, any(r is None and ahora - _en_curso.get(k, -1e9) < 30 for k, r in zip(ks, out))
