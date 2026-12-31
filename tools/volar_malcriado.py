"""Miles de vuelos del piloto automático con un avión que se porta como el juego en un mal día (tests/avion_malcriado.py).

    python tools/volar_malcriado.py [vuelos] [qué tan malo, de 0 a 1]     # resumen
    python tools/volar_malcriado.py ver NUMERO [qué tan malo]             # un vuelo, paso a paso

Correrlo después de tocar server/piloto.py o server/control.py. Los vuelos «sin frenar» son de un piloto que llega
rápido a la final: esos no los arregla el piloto automático, solo avisa."""
import collections
import functools
import multiprocessing
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(AQUI, "..", "tests"), os.path.join(AQUI, "..")]
import avion_malcriado  # noqa: E402


def _uno(mal, k):
    return k, avion_malcriado.vuelo(k, mal)[4]


def _ver(k, mal):
    av, _s, dichos, pasos, fallas = avion_malcriado.vuelo(k, mal)
    print("%s a %dx, elevación %d, %s" % (av.vista["aircraft"], av.rate, av.elev, "frena" if av.lento else "no frena"))
    for p in pasos[::20]:
        print("%5d %-6s marca %6d  real %6d  vs %6d %-3s  gs %3d  rumbo %3d %-3s  panel %s" % (
            p["t"], p["a"], p["marca"], p["real"], p["vs"], p["alto"], p["gs"], p["hdg"], p["lado"], p["pan"]))
    for t, x in dichos:
        print("%5d «%s»" % (t, x))
    print(fallas or "bien")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "ver":
        _ver(int(a[1]), float(a[2]) if len(a) > 2 else .6)
        sys.exit()
    n, mal = int(a[0]) if a else 300, float(a[1]) if len(a) > 1 else .6
    ejemplos, bien = collections.defaultdict(list), 0
    with multiprocessing.Pool(max(1, (os.cpu_count() or 4) // 2)) as grupo:
        for k, fallas in grupo.imap(functools.partial(_uno, mal), range(n), 8):
            bien += not fallas
            for x in set(fallas):
                ejemplos[x].append(k)
    print("%d de %d vuelos bien" % (bien, n))
    for x, ks in sorted(ejemplos.items(), key=lambda e: -len(e[1])):
        print("%5d  %s  %s" % (len(ks), x, ks[:8]))
