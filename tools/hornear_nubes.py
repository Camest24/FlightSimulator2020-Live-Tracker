"""Junta los cuadros que hace hornear_nubes.html en una lámina: static/vista/nubes.webp, e imprime la tabla para nubes2.js.

Uso: python tools/hornear_nubes.py <carpeta con n-v.raw>. Cada .raw es lo que devuelve HORNO(n, v): 768×768 RGBA, de abajo arriba.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

LADO, ANCHO, NUBES, VISTAS, MARGEN = 768, 2048, 21, 3, 4


# A qué tamaño se guarda cada una: los cumulonimbos llenan la ventana, los cúmulos chicos nunca
TAMANO = [.8, .74, .7, .7, .54, .6, .76, .92, .92, .66, .66, .5, .66, .78, .74, .82, .62, .66, .54, .54, .92]


def rellenar(a):
    """La luz de los puntos transparentes sale de sus vecinos: si no, al achicar la imagen queda un borde sucio."""
    luz, peso = a[..., :3] * a[..., 3:], a[..., 3:]
    piramide = [(luz, peso)]
    while min(piramide[-1][0].shape[:2]) > 1:
        l, p = piramide[-1]
        h, w = l.shape[0] // 2 * 2, l.shape[1] // 2 * 2
        piramide.append(tuple(sum(m[i:h:2, j:w:2] for i in (0, 1) for j in (0, 1)) / 4 for m in (l, p)))
    l, p = piramide.pop()
    color = l / np.maximum(p, 1e-6)
    for l, p in reversed(piramide):
        h, w = l.shape[:2]
        grande = np.repeat(np.repeat(color, 2, 0), 2, 1)
        grande = np.pad(grande, ((0, max(0, h - grande.shape[0])), (0, max(0, w - grande.shape[1])), (0, 0)), "edge")[:h, :w]
        t = np.clip(p * 8, 0, 1)
        color = l / np.maximum(p, 1e-6) * t + grande * (1 - t)
    return np.dstack([color, a[..., 3]]).astype(np.float32)


def main(carpeta):
    cuadros = []
    for n in range(NUBES):
        for v in range(VISTAS):
            a = np.fromfile(Path(carpeta) / f"{n}-{v}.raw", np.uint8).reshape(LADO, LADO, 4)[::-1].astype(np.float32) / 255
            ys, xs = np.where(a[..., 3] > .02)
            y0, y1, x0, x1 = max(0, ys.min() - MARGEN), min(LADO, ys.max() + MARGEN + 1), max(0, xs.min() - MARGEN), min(LADO, xs.max() + MARGEN + 1)
            c = rellenar(a[y0:y1, x0:x1])
            w, h = (max(8, round(q * TAMANO[n])) for q in (x1 - x0, y1 - y0))
            c = np.dstack([np.asarray(Image.fromarray(c[..., i]).resize((w, h), Image.BOX)) for i in range(4)])
            cuadros.append((n * VISTAS + v, c, x0, y0, x1, y1))
    x = y = fila = 0
    lugar = {}
    for k, a, *_ in sorted(cuadros, key=lambda c: -c[1].shape[0]):
        h, w = a.shape[:2]
        if x + w > ANCHO:
            x, y, fila = 0, y + fila, 0
        lugar[k] = (x, y)
        x, fila = x + w, max(fila, h)
    alto = -(-(y + fila) // 256) * 256
    lamina = np.zeros((alto, ANCHO, 4), np.float32)
    caja, sitio = [], []
    for k, a, x0, y0, x1, y1 in cuadros:
        px, py = lugar[k]
        h, w = a.shape[:2]
        lamina[py:py + h, px:px + w] = a
        # Dónde queda dentro del cuadro (−1 a 1, y hacia arriba) y dentro de la lámina (0 a 1, desde arriba)
        caja += [round(float(q), 4) for q in (x0 / LADO * 2 - 1, 1 - y1 / LADO * 2, x1 / LADO * 2 - 1, 1 - y0 / LADO * 2)]
        sitio += [round(float(q), 5) for q in (px / ANCHO, (py + h) / alto, (px + w) / ANCHO, py / alto)]
    salida = Path(__file__).resolve().parent.parent / "static" / "vista" / "nubes.webp"
    Image.fromarray((np.clip(lamina, 0, 1) * 255 + .5).astype(np.uint8)).save(salida, quality=86, alpha_quality=92, method=6, exact=True)
    print(ANCHO, "x", alto, salida.stat().st_size // 1024, "KB")
    print("CAJA =", caja)
    print("SITIO =", sitio)


if __name__ == "__main__":
    main(sys.argv[1])
