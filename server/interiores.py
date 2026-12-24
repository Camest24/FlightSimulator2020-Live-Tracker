"""¿El avión cargado trae cabina de pasajeros DENTRO del simulador?

Se lee del modelo 3D instalado (2026-12-23, lo pidió el usuario: en los que la traen se mete a la cabina
del juego; en los que no, usa «Ver vista»). El nombre engaña: el A320 de Asobo tiene una pieza llamada
INTERIOR que son solo las puertas. Por eso no basta con que diga «interior»: tiene que haber sillas
repartidas a lo largo del avión. Pueden estar en tres lugares:

- en el modelo de adentro (777 de Captain Sim),
- en un archivo aparte que se le pega (`..._cabin_LOD00.gltf`, los ATR),
- en el modelo de AFUERA (PMDG 737, Embraer de Virtualcol).

Solo lee archivos, nunca los toca. `cabina`: True, False o None (no se sabe: los de iniBuilds vienen cifrados).
"""

import json
import os
import re
import threading

from server import libreas

CHICO_LB = 30000         # por debajo (CJ4, Caravan, TBM) la cabina entera cabe en LARGO_MIN: un «no» no prueba nada
LARGO_MIN = 4            # metros distintos con sillas; las de los pilotos y el asiento plegable no llegan a 3
_SILLAS = re.compile(r"seat|silla|chair|sofa|econom|cabin_?pax|pax_?cabin", re.I)
_NO_SILLAS = re.compile(r"belt|pilot|cockpit|jump|capt|_fo_|switch|knob|sign|decal|crew", re.I)
_CABINA_APARTE = re.compile(r"_cabin_lod_?0*\.gltf$", re.I)


def _texto(ruta):
    with open(ruta, "rb") as f:
        return f.read().decode("utf-8", "replace")


def _matriz(n):
    if n.get("matrix"):
        m = n["matrix"]
        return [[m[c * 4 + f] for c in range(4)] for f in range(3)]
    x, y, z, w = n.get("rotation") or (0, 0, 0, 1)
    s, t = n.get("scale") or (1, 1, 1), n.get("translation") or (0, 0, 0)
    r = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [[r[f][c] * s[c] for c in range(3)] + [t[f]] for f in range(3)]


def _por(a, b):
    return [[sum(a[f][k] * b[k][c] for k in range(3)) + (a[f][3] if c == 3 else 0) for c in range(4)] for f in range(3)]


def metros_con_sillas(gltf, todo=False):
    """Cuántos metros distintos del avión tienen sillas. Alcanza con las cajas que trae cada pieza: no se
    leen los vértices. `todo`: cuenta cualquier pieza (para los archivos que son solo la cabina)."""
    nodos, mallas, acc = gltf.get("nodes") or [], gltf.get("meshes") or [], gltf.get("accessors") or []
    metros = set()

    def ir(i, m):
        n = nodos[i]
        m = _por(m, _matriz(n))
        nombre = n.get("name") or ""
        if n.get("mesh") is not None and (todo or _SILLAS.search(nombre) and not _NO_SILLAS.search(nombre)):
            for p in mallas[n["mesh"]].get("primitives") or []:
                a = acc[p["attributes"]["POSITION"]]
                if a.get("min") and a.get("max"):
                    zs = [m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3] for x in (a["min"][0], a["max"][0])
                          for y in (a["min"][1], a["max"][1]) for z in (a["min"][2], a["max"][2])]
                    if max(zs) - min(zs) < 90:
                        metros.update(range(int(min(zs) // 1), int(max(zs) // 1) + 1))
        for h in n.get("children") or []:
            ir(h, m)

    escenas = gltf.get("scenes") or []
    raices = (escenas[gltf.get("scene") or 0].get("nodes") if escenas else None) or []
    for i in raices:
        ir(i, [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]])
    return len(metros)


def _modelos(carpeta):
    """Los .gltf de más detalle de un avión, uno por familia de nombres, y los de su `interior=`."""
    rutas = {}
    for d in sorted(os.listdir(carpeta)):
        md = os.path.join(carpeta, d)
        if not d.lower().startswith("model") or not os.path.isdir(md):
            continue
        for f in sorted(os.listdir(md)):
            if f.lower().endswith(".gltf"):
                rutas.setdefault((d.lower(), re.sub(r"_?lod_?\d+", "", f.lower())), os.path.join(md, f))
            elif f.lower() == "model.cfg":
                for i in re.findall(r"^\s*interior\s*=\s*\"?([^\"\r\n;]+)", _texto(os.path.join(md, f)), re.M | re.I):
                    xml = os.path.normpath(os.path.join(md, i.strip().replace("\\", "/")))
                    if os.path.isfile(xml):
                        for g in re.findall(r"ModelFile\s*=\s*\"([^\"]+)\"", _texto(xml), re.I)[:1]:
                            g = os.path.normpath(os.path.join(os.path.dirname(xml), g.replace("\\", "/")))
                            if os.path.isfile(g):
                                rutas.setdefault(g.lower(), g)
                        # La cabina que se pega va junto al modelo de adentro, aunque sea el de un avión hermano
                        for c in sorted(os.listdir(os.path.dirname(xml))):
                            if _CABINA_APARTE.search(c):
                                rutas.setdefault(c.lower(), os.path.join(os.path.dirname(xml), c))
    return sorted(set(rutas.values()))


def _cifrado(carpeta):
    """¿El paquete trae partes cifradas? Entonces no ver sillas no prueba que no las tenga."""
    c = carpeta
    for _ in range(4):
        if any(f.lower().endswith(".fsarchive") for f in os.listdir(c)):
            return True
        c = os.path.dirname(c)
        if not c or os.path.basename(c).lower() in ("community", "steam", "onestore", "official"):
            break
    return False


def tiene_cabina(carpetas):
    """`carpetas`: la del avión y, si es una librea, también la de su avión base."""
    for c in carpetas:
        for ruta in _modelos(c):
            try:
                g = json.loads(_texto(ruta))
                if metros_con_sillas(g, bool(_CABINA_APARTE.search(ruta))) >= LARGO_MIN:
                    return True
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                continue
    return None if any(_cifrado(c) for c in carpetas) else False


# ----------------------------------------------------------------------------
# El disco, una sola vez por arranque y en su propio hilo (recorrerlo toma unos segundos)
# ----------------------------------------------------------------------------

_lock = threading.Lock()
_titulos = None          # título de la librea -> [carpeta, carpeta del avión base]
_sabidos = {}            # carpetas -> True / False / None
_buscando = set()


def _indice(paquetes):
    por_titulo, carpetas = {}, {}
    bases = [os.path.join(paquetes, "Community")]
    of = os.path.join(paquetes, "Official")
    if os.path.isdir(of):
        bases += [os.path.join(of, d) for d in os.listdir(of)]
    for b in bases:
        for raiz, _d, archivos in os.walk(b, followlinks=True):
            for f in archivos:
                if f.lower() == "aircraft.cfg":
                    carpetas.setdefault(os.path.basename(raiz).lower(), raiz)
                    t = _texto(os.path.join(raiz, f))
                    m = re.search(r"^\s*base_container\s*=\s*\"?([^\"\r\n;]+)", t, re.M | re.I)
                    base = re.split(r"[\\/]", m[1].strip())[-1].lower() if m else None
                    for x in libreas.libreas_de_cfg(t):
                        if x["title"]:
                            por_titulo.setdefault(x["title"].strip().lower(), (raiz, base))
    # Una librea sin su avión base a la vista (cifrado o desinstalado) no prueba nada: queda sin saberse
    return {t: [r] + ([carpetas[b]] if b and carpetas[b] != r else []) for t, (r, b) in por_titulo.items()
            if not b or b in carpetas}


def _buscar(titulo):
    global _titulos
    try:
        if _titulos is None:
            p = libreas.carpeta_paquetes()
            _titulos = _indice(p) if p else {}
        cs = _titulos.get(titulo)
        k = tuple(cs or ())
        if k not in _sabidos:
            _sabidos[k] = tiene_cabina(cs) if cs else None
        with _lock:
            _sabidos[titulo] = _sabidos[k]
    except OSError:
        with _lock:
            _sabidos[titulo] = None
    finally:
        with _lock:
            _buscando.discard(titulo)


def del_avion(titulo, mtow_lb=None):
    """{"listo", "cabina"}. En un avión chico el «no» se vuelve «no se sabe» (CHICO_LB).
    La primera vez responde que está buscando y sigue sola en un hilo."""
    t = (titulo or "").strip().lower()
    with _lock:
        if not t or t in _sabidos:
            c = _sabidos.get(t)
            return {"listo": True, "cabina": None if c is False and 0 < (mtow_lb or 0) < CHICO_LB else c}
        if not _buscando:            # de a uno: dos hilos leerían el disco dos veces
            _buscando.add(t)
            threading.Thread(target=_buscar, args=(t,), daemon=True).start()
    return {"listo": False, "cabina": None}
