"""Saca el color de cada aerolínea de su logo (static/logos/*.png) y lo deja en static/logos/colores.json.

    python tools/colores_logos.py      # necesita Pillow; correrlo solo si se agrega un logo

Por cada código van dos tonos del mismo color: [sobre papel blanco, sobre el vidrio oscuro], ajustados
hasta que se lean bien. Un logo gris o negro no da color y la página usa el de siempre."""
import colorsys
import glob
import json
import os

from PIL import Image

LOGOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "logos")
VIDRIO = (24, 32, 44)


def luz(c):
    v = [x / 255 / 12.92 if x / 255 <= .03928 else ((x / 255 + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def contraste(a, b):
    a, b = sorted((luz(a), luz(b)))
    return (b + .05) / (a + .05)


def principal(ruta):
    im = Image.open(ruta).convert("RGBA")
    im.thumbnail((160, 160))
    grupos = {}
    for r, g, b, a in im.getdata():
        h, li, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if a < 128 or s < .3 or not .12 < li < .88:
            continue
        w = s * (1 - abs(li - .5))
        x = grupos.setdefault(round(h * 18) % 18, [0, 0, 0, 0])
        for i, v in enumerate((r * w, g * w, b * w, w)):
            x[i] += v
    if not grupos:
        return None
    m = max(grupos.values(), key=lambda x: x[3])
    return tuple(m[i] / m[3] for i in range(3)) if m[3] > 40 else None


def ajustar(c, fondo, paso):
    h, li, s = colorsys.rgb_to_hls(*(x / 255 for x in c))
    s = min(s, .85)
    while True:
        rgb = tuple(round(x * 255) for x in colorsys.hls_to_rgb(h, li, s))
        if contraste(rgb, fondo) >= 5 or not .05 < li < .95:
            return "#%02x%02x%02x" % rgb
        li += paso


if __name__ == "__main__":
    out = {}
    for ruta in sorted(glob.glob(os.path.join(LOGOS, "*.png"))):
        c = principal(ruta)
        if c:
            out[os.path.basename(ruta)[:-4]] = [ajustar(c, (255, 255, 255), -.02), ajustar(c, VIDRIO, .02)]
    with open(os.path.join(LOGOS, "colores.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write("{\n" + ",\n".join('  "%s": %s' % (k, json.dumps(v)) for k, v in out.items()) + "\n}\n")
    print(len(out), "colores")
