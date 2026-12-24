"""Hace static/vista/mano.bin: la mano derecha que sostiene la hojita en la vista de pasajero.

Con tubos sueltos se veían las uniones. Acá la mano es una sola piel: huesos (cápsulas) fundidos
entre sí, una malla sobre esa forma, y el pliegue de cada coyuntura marcado. La izquierda es el
espejo. Se corre a mano solo si se cambia la forma: `python tools/hacer_mano.py`.

Medidas en metros. x=0 es el borde del papel (hacia -x, encima del papel), z>0 es hacia los ojos.
"""
import struct
from pathlib import Path

import numpy as np

V = np.array
PASO = .0021


def capsula(p, a, b, ra, rb):
    a, b = V(a), V(b)
    d = b - a
    t = np.clip(((p - a) @ d) / (d @ d), 0, 1)
    return np.linalg.norm(p - a - t[..., None] * d, axis=-1) - (ra + (rb - ra) * t)


def fundir(a, b, k):
    h = np.clip(.5 + .5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def cadena(p, pts, radios, k=.004):
    s = None
    for a, b, ra, rb in zip(pts, pts[1:], radios, radios[1:]):
        c = capsula(p, a, b, ra, rb)
        s = c if s is None else fundir(s, c, k)
    return s


MUNECA = [(.050, -.116, -.010), (.062, -.112, -.022)]
NUDILLOS = [(.027, -.020, -.026), (.032, -.038, -.034), (.037, -.056, -.036), (.042, -.073, -.033)]
DEDOS = [  # nudillo, coyunturas y punta, por detrás del papel
    [NUDILLOS[0], (.004, .006, -.030), (-.018, .010, -.022), (-.036, .010, -.0125)],
    [NUDILLOS[1], (.004, -.012, -.040), (-.022, -.008, -.028), (-.042, -.008, -.0135)],
    [NUDILLOS[2], (.009, -.032, -.042), (-.017, -.028, -.030), (-.036, -.027, -.0135)],
    [NUDILLOS[3], (.017, -.051, -.038), (-.003, -.047, -.028), (-.019, -.046, -.0135)]]
GRUESO = [(.0112, .0095, .0084, .0072), (.0115, .0098, .0086, .0074), (.0110, .0092, .0081, .0070), (.0098, .0081, .0071, .0062)]
PULGAR = [(.046, -.094, -.002), (.031, -.054, .0125), (.0085, -.0265, .0185), (-.0145, -.0075, .0158)]


def mano(p):
    # Palma: los cuatro huesos largos, desde la muñeca hasta cada nudillo
    s = None
    for i, n in enumerate(NUDILLOS):
        m = V(MUNECA[0]) + (V(MUNECA[1]) - V(MUNECA[0])) * i / 3
        c = capsula(p, m, n, .0165, .0118 - i * .0004)
        s = c if s is None else fundir(s, c, .012)
    for pts, r in zip(DEDOS, GRUESO):
        s = fundir(s, cadena(p, pts, r), .0055)
    # El pulgar con su base carnosa y la telita que lo une al índice
    u = cadena(p, PULGAR, (.0178, .0132, .0108, .0092), .006)
    u = fundir(u, capsula(p, (.047, -.088, .0), (.036, -.062, .008), .0185, .0150), .010)
    s = fundir(s, u, .011)
    s = fundir(s, capsula(p, (.034, -.050, .002), (.031, -.036, -.014), .0085, .0095), .012)
    # Yema un poco aplastada contra el papel
    s = fundir(s, capsula(p, (-.004, -.0165, .0163), (-.0135, -.0085, .0140), .0088, .0083), .004)
    # Muñeca y antebrazo, más anchos que gruesos
    for o in (-.009, .009):
        s = fundir(s, cadena(p, [(.056 + o, -.112, -.012 + o * .7), (.066 + o, -.150, .004 + o * .7), (.110 + o * 1.3, -.262, .075 + o)], (.0175, .0168, .0225), .01), .014)
    return s


def pliegues(p):
    """Arrugas de las coyunturas del pulgar y del índice: surcos finos a través del hueso."""
    f = np.zeros(p.shape[:-1])
    for a, b, hondo in ((PULGAR[1], PULGAR[2], 1.), (NUDILLOS[0], DEDOS[0][1], .7), (DEDOS[1][0], DEDOS[1][1], .7)):
        d = V(b) - V(a)
        d = d / np.linalg.norm(d)
        t = (p - V(b)) @ d
        lejos = np.linalg.norm(p - V(b), axis=-1)
        for k, h in ((-.0034, .7), (0, 1), (.0032, .6)):
            f = f + hondo * h * np.exp(-((t - k) / .0009) ** 2) * np.exp(-(lejos / .0125) ** 4)
    return f


def forma(p):
    return mano(p) + .00045 * pliegues(p)


def normales(p, f=forma, e=.0007):
    g = np.stack([f(p + V(d) * e) - f(p - V(d) * e) for d in ((1, 0, 0), (0, 1, 0), (0, 0, 1))], -1)
    return g / np.linalg.norm(g, axis=-1, keepdims=True)


def malla():
    lo, hi = V([-.056, -.250, -.060]), V([.150, .032, .110])
    ejes = [np.arange(a, b, PASO) for a, b in zip(lo, hi)]
    F = np.stack([forma(np.stack(np.meshgrid([x], ejes[1], ejes[2], indexing="ij"), -1)[0]) for x in ejes[0]])
    dentro = F < 0
    n = V(F.shape) - 1
    suma, cuenta = np.zeros((*n, 3)), np.zeros(n)
    esq = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    corte = lambda A, e: A[e[0]:n[0] + e[0], e[1]:n[1] + e[1], e[2]:n[2] + e[2]]
    for a in esq:
        for eje in range(3):
            if a[eje]:
                continue
            b = tuple(1 if i == eje else a[i] for i in range(3))
            fa, fb = corte(F, a), corte(F, b)
            c = (fa < 0) != (fb < 0)
            t = np.where(c, fa / np.where(c, fa - fb, 1), 0)
            q = np.broadcast_to(V(a, float), (*n, 3)).copy()
            q[..., eje] += t
            suma += q * c[..., None]
            cuenta += c
    hay = cuenta > 0
    idx = -np.ones(n, int)
    idx[hay] = np.arange(hay.sum())
    pos = lo + (np.argwhere(hay) + suma[hay] / cuenta[hay][:, None]) * PASO
    for _ in range(3):                                   # apoyar cada punto justo en la piel
        pos = pos - normales(pos) * np.clip(forma(pos), -PASO, PASO)[:, None]
    tri = []
    for eje in range(3):
        u, v = (eje + 1) % 3, (eje + 2) % 3
        a = [slice(1, -1)] * 3
        a[eje] = slice(0, -1)
        b = list(a)
        b[eje] = slice(1, None)
        c = np.argwhere(dentro[tuple(a)] != dentro[tuple(b)])
        base = c.copy()
        base[:, u] += 1
        base[:, v] += 1
        sale = dentro[tuple(base.T)]
        q = []
        for du, dv in ((1, 1), (0, 1), (0, 0), (1, 0)):
            k = base.copy()
            k[:, u] -= du
            k[:, v] -= dv
            q.append(idx[tuple(k.T)])
        q = np.stack(q, 1)
        q[~sale] = q[~sale][:, ::-1]
        tri += [q[:, [0, 1, 2]], q[:, [0, 2, 3]]]
    return pos, np.concatenate(tri)


def una():
    """La uña del pulgar: un parche redondeado apoyado sobre la piel, con su media luna y su borde claro."""
    a, b = V(PULGAR[2]), V(PULGAR[3])
    d = (b - a) / np.linalg.norm(b - a)
    fuera = V([.18, .12, 1.])
    fuera = fuera - (fuera @ d) * d
    fuera /= np.linalg.norm(fuera)
    lado = np.cross(d, fuera)
    c = b + d * .0012
    n, m = 14, 12
    P, tono = [], []
    for i in range(n + 1):
        t = i / n * 2 - 1
        ancho = .0063 * (1 - abs(t) ** 5 * .55) * (1 - .06 * t)
        for j in range(m + 1):
            s = j / m * 2 - 1
            q = c + d * t * .0072 * (1 - .10 * s * s) + lado * s * ancho + fuera * .012
            for _ in range(40):                          # baja hasta la piel
                q = q - fuera * np.clip(forma(q[None])[0], -.002, .002) * .8
            P.append(q + fuera * (.0007 * (1 - s ** 6) - .0003))
            punta = t > .78
            luna = (t + 1.05) ** 2 * 3.2 + s * s * 1.6 < .55
            tono.append(2 if punta else 1 if luna else 0)
    I = []
    for i in range(n):
        for j in range(m):
            o = i * (m + 1) + j
            I += [(o, o + 1, o + m + 1), (o + 1, o + m + 2, o + m + 1)]
    P, I = V(P), V(I)
    N = np.zeros_like(P)
    f = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
    if (f.sum(0) @ fuera) < 0:
        I, f = I[:, ::-1], -f
    for k in range(3):
        np.add.at(N, I[:, k], f)
    return P, N / np.linalg.norm(N, axis=1, keepdims=True), V(tono), I


def main():
    P, I = malla()
    N = normales(P)
    # Sombra propia (entre los dedos, bajo el pulgar) y lo rosado de nudillos y yemas
    som = np.ones(len(P))
    for h, k in ((.004, .35), (.010, .4), (.020, .3)):
        som -= k * np.clip(1 - forma(P + N * h) / h, 0, 1)
    som = np.clip(som - .22 * np.clip(pliegues(P), 0, 1), .25, 1)
    rosa = np.zeros(len(P))
    for c, r in [(PULGAR[2], .012), (PULGAR[3], .011)] + [(n, .013) for n in NUDILLOS] + [(d[1], .010) for d in DEDOS] + [(d[3], .010) for d in DEDOS]:
        rosa = np.maximum(rosa, np.exp(-(np.linalg.norm(P - V(c), axis=1) / r / 1.15) ** 2))
    UP, UN, UT, UI = una()
    nv, nu = len(P), len(UP)
    P, N = np.concatenate([P, UP]), np.concatenate([N, UN])
    A = np.concatenate([som, np.ones(nu)])
    B = np.concatenate([rosa, UT / 2])
    assert len(P) < 65536
    sal = struct.pack("<4I", nv, nu, len(I), len(UI))
    sal += np.round(P * 1e5).astype("<i2").tobytes()     # centésimas de milímetro
    sal += np.round(N * 127).astype("i1").tobytes() + np.round(A * 255).astype("u1").tobytes() + np.round(B * 255).astype("u1").tobytes()
    if len(sal) % 2:
        sal += b"\0"
    sal += np.concatenate([I, UI + nv]).astype("<u2").tobytes()
    destino = Path(__file__).resolve().parent.parent / "static" / "vista" / "mano.bin"
    destino.write_bytes(sal)
    print(nv, "puntos,", len(I), "triángulos,", len(sal) // 1024, "KB")


if __name__ == "__main__":
    main()
