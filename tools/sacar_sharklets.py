"""Saca de tus liveries instaladas el dibujo de la punta del ala de todos los aviones que la tienen doblada:
A320, A330 (neo y -300), 737 de PMDG, Embraer 170/175 y 747-400.

    sacar-sharklets.bat                      (o: python tools/sacar_sharklets.py [carpeta de addons])

Deja en data/sharklets/ una imagen de 512x512 por lado, ya derecha (izquierda = borde de adelante,
arriba = la punta), un indice.json y una muestra.jpg para mirarlas todas juntas.

Solo LEE los addons, nunca los toca. Las imágenes son de los autores de cada livery y este repo es
público: por eso van en data/sharklets/, que está en .gitignore, y no se suben.
"""

import io
import json
import os
import re
import struct
import sys
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from server.libreas import _texto, carpeta_paquetes, leer_cfg  # noqa: E402

ADDONS = r"D:\MSFS_Addons"
SALIDA = os.path.join(RAIZ, "data", "sharklets")
AEROLINEAS = os.path.join(RAIZ, "static", "vista", "datos", "aerolineas_3d_plus.json")
LADO = 512

# Cada forma de punta: de qué avión de la app es (`avion`), su textura por ala, los modelos de los que
# puede salir la forma (sirve el primero que aparezca) y qué parte del modelo es la punta.
# `eje` es la coordenada que va de la base a la punta: la altura en casi todos (sharklet parado) y lo
# ancho en el A330neo (punta curva, casi acostada). `zona` es el pedazo de textura que se usa
# (u0, v0, u1, v1): en el A320 deja por fuera las varillas de descarga y las luces.
# `nodos` deja solo las piezas con ese nombre: el 737 de PMDG pinta el winglet con la textura de la COLA,
# y sin eso se colaba el estabilizador. `si_modelo` escoge la forma según el `model=` de la livery.
def _forma(avion, textura, modelos, eje, desde, xmin, zona=(0.0, 0.0, 1.0, 1.0), ancho=2048, **mas):
    izq, der = textura if isinstance(textura, tuple) else (textura, textura)
    return {"avion": avion, "texturas": {"izq": izq, "der": der}, "modelos": modelos, "eje": eje,
            "desde": desde, "xmin": xmin, "zona": zona, "ancho": ancho, **mas}


AVIONES = {
    "a320": _forma("a320", "A320NEO_AIRFRAME_WINGS_ALBD.PNG.DDS", ("A320_NEO_LOD01.GLTF",),
                   1, 2.10, 17.25, (0.0, 0.655, 0.25, 0.815), 4096),
    "a330neo": _forma("a330neo", "A339_AIRFRAME_SHARKLET_ALBD.PNG.DDS", ("A330NEO_LOD01.GLTF",), 0, 28.4, 28.0),
    "a330": _forma("a330", "A330_300_EXTERIOR_WINGS_ALBD.PNG.DDS", ("EXTERIOR_A330.GLTF",), 1, 2.7, 29.0,
                   ancho=4096),
    # El de punta partida (la aletica de abajo la dibuja la app: de ella solo se saca el color) y el de una sola
    "737ssw": _forma("737", "PMDG_NG3_TAIL_ALBD.PNG.DDS", ("PMDG_738NG3_SSW_LOD0.GLTF", "PMDG_737NG3_SSW_LOD0.GLTF"),
                     1, 1.42, 16.9, nodos=r"_scimitar$", si_modelo="SSW", cimitarra=True),
    "737bw": _forma("737", "PMDG_NG3_TAIL_ALBD.PNG.DDS", ("PMDG_738NG3_BW_LOD0.GLTF", "PMDG_737NG3_BW_LOD0.GLTF"),
                    1, 1.42, 16.9, nodos=r"_winglet$", si_modelo="^(?!.*SSW)"),
    # El Embraer trae una textura por ala, y el 175 de punta larga (EW) otra pareja
    "e170": _forma("e170", ("VCOL_EJ17X_WING_L.PNG.DDS", "VCOL_EJ17X_WING_R.PNG.DDS"),
                   ("VCOL_EMB170_5.GLTF", "VCOL_EMB175_5.GLTF"), 1, .12, 12.2, nodos=r"^wing_tip"),
    "e175ew": _forma("e170", ("VCOL_EJ175EW_WING_L.PNG.DDS", "VCOL_EJ175EW_WING_R.PNG.DDS"),
                     ("VCOL_EMB175EW_5.GLTF",), 1, .12, 12.2, nodos=r"ext_wingtip"),
    **{f"747{m}": _forma("747", f"FAIB_B7474_{m}_T.PNG.DDS", (f"FAIB_B7474_{m}_LOD0.GLTF",), 1, 1.35, 31.3,
                         nodos=r"FUEL_TANK", ancho=4096) for m in ("GE", "PW", "RR")},
}


# ----------------------------------------------------------------------------
# Texturas DDS
# ----------------------------------------------------------------------------

def leer_zona(ruta, zona, ancho_max):
    """La franja `zona` de una textura, sin abrirla entera.

    Las de 8192x8192 tardan muchísimo enteras (y las que vienen sin comprimir, minutos: Pillow las
    abre píxel por píxel). Se lee solo la franja, y de la copia reducida que trae el archivo."""
    u0, v0, u1, v1 = zona
    with open(ruta, "rb") as f:
        cab = bytearray(f.read(148))
        if cab[:4] != b"DDS ":
            raise ValueError("no es una textura DDS")
        alto, ancho = struct.unpack("<II", cab[12:20])
        copias = max(1, struct.unpack("<I", cab[28:32])[0])
        tipo = bytes(cab[84:88])
        if tipo == b"\0\0\0\0":
            bits, *mascaras = struct.unpack("<4I", cab[88:104])
            n = bits // 8
            f0, f1 = int(v0 * alto), int(v1 * alto)
            f.seek(128 + f0 * ancho * n)
            paso = max(1, ancho // ancho_max)
            a = np.frombuffer(f.read((f1 - f0) * ancho * n), np.uint8).reshape(f1 - f0, ancho, n)[::paso, ::paso]
            canal = {0xff: 0, 0xff00: 1, 0xff0000: 2, 0xff000000: 3}
            im = Image.fromarray(np.ascontiguousarray(a[..., [canal[m] for m in mascaras]]))
        else:
            largo = 148 if tipo == b"DX10" else 128
            formato = struct.unpack("<I", cab[128:132])[0] if largo == 148 else 0
            bloque = 8 if tipo == b"DXT1" or formato in (70, 71, 72, 79, 80, 81) else 16
            pos = largo
            while ancho > ancho_max and copias > 1:
                pos += ((ancho + 3) // 4) * ((alto + 3) // 4) * bloque
                ancho, alto, copias = ancho // 2, alto // 2, copias - 1
            fila = ((ancho + 3) // 4) * bloque
            f0, f1 = int(v0 * alto / 4), max(int(v0 * alto / 4) + 1, int(v1 * alto / 4))
            f.seek(pos + f0 * fila)
            datos = f.read((f1 - f0) * fila)
            cab[12:20] = struct.pack("<II", (f1 - f0) * 4, ancho)
            cab[20:24] = struct.pack("<I", len(datos))
            cab[28:32] = struct.pack("<I", 1)
            cab[108:112] = struct.pack("<I", 0x1000)
            if formato in (72, 75, 78):  # las mismas BC1/2/3 marcadas como sRGB: Pillow no las conoce
                cab[128:132] = struct.pack("<I", formato - 1)
            im = Image.open(io.BytesIO(bytes(cab[:largo]) + datos)).convert("RGB")
    return np.asarray(im.crop((int(u0 * im.width), 0, int(u1 * im.width), im.height)))


# ----------------------------------------------------------------------------
# La forma del sharklet, leída del modelo del avión
# ----------------------------------------------------------------------------

def _triangulos(ruta, textura, nodos=None):
    """Triángulos (posición, uv) que usan esa textura en un glTF de MSFS (solo de las piezas `nodos`, si se dice)."""
    with open(ruta, encoding="utf-8") as f:
        g = json.load(f)
    with open(os.path.join(os.path.dirname(ruta), g["buffers"][0]["uri"]), "rb") as f:
        binario = np.frombuffer(f.read(), np.uint8)
    tipos = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
    cuantos = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def leer(i):
        a = g["accessors"][i]
        v = g["bufferViews"][a["bufferView"]]
        t, n = np.dtype(tipos[a["componentType"]]), cuantos[a["type"]]
        ini = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        r = np.lib.stride_tricks.as_strided(binario[ini:], shape=(a["count"], t.itemsize * n),
                                            strides=(v.get("byteStride") or t.itemsize * n, 1))
        return np.ascontiguousarray(r).view(t).reshape(-1, n)

    def usa(m):
        i = m.get("pbrMetallicRoughness", {}).get("baseColorTexture", {}).get("index")
        if i is None:
            return False
        t = g["textures"][i]
        img = t["source"] if "source" in t else t["extensions"]["MSFT_texture_dds"]["source"]
        return os.path.basename(g["images"][img].get("uri", "")).upper() == textura

    materiales = {i for i, m in enumerate(g["materials"]) if usa(m)}
    padre = {c: i for i, n in enumerate(g["nodes"]) for c in n.get("children", [])}

    def matriz(i):
        m = np.eye(4)
        while i is not None:
            n = g["nodes"][i]
            x, y, z, w = n.get("rotation", [0, 0, 0, 1])
            local = np.eye(4)
            local[:3, :3] = np.array([
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]) * np.array(n.get("scale", [1, 1, 1]))
            local[:3, 3] = n.get("translation", [0, 0, 0])
            m, i = local @ m, padre.get(i)
        return m

    pos, uvs = [], []
    for ni, n in enumerate(g["nodes"]):
        if nodos and not re.search(nodos, n.get("name", ""), re.I):
            continue
        for p in g["meshes"][n["mesh"]]["primitives"] if "mesh" in n else []:
            if p.get("material") not in materiales:
                continue
            extra = p.get("extras", {}).get("ASOBO_primitive", {})
            po = leer(p["attributes"]["POSITION"]).astype(float)[:, :3]
            uv = leer(p["attributes"]["TEXCOORD_0"])
            # MSFS guarda las uv como medio decimal aunque el glTF diga que son enteros cortos.
            uv = (uv.view("<f2") if uv.dtype.itemsize == 2 else uv).astype(float)
            ix = leer(p["indices"]).ravel().astype(int)
            ini = extra.get("StartIndex", 0)
            tri = ix[ini:ini + extra.get("PrimitiveCount", len(ix) // 3) * 3].reshape(-1, 3)
            tri = tri + extra.get("BaseVertexIndex", 0)
            mundo = (matriz(ni) @ np.c_[po, np.ones(len(po))].T).T[:, :3]
            pos.append(mundo[tri])
            uvs.append(uv[tri])
    if not pos:
        raise ValueError("el modelo no tiene la pieza de la punta")
    return np.concatenate(pos), np.concatenate(uvs)


def molde(ruta, avion, lado):
    """uv de cada píxel de la imagen final (LADO x LADO x 2), cara que ve el pasajero.

    lado: 1 = ala izquierda (en MSFS, x positiva), -1 = derecha."""
    P, U = _triangulos(ruta, avion["texturas"]["izq" if lado > 0 else "der"], avion.get("nodos"))
    centro, uvc = P.mean(1), U.mean(1)
    # Los triángulos de MSFS giran al revés que en glTF: la normal de verdad es la contraria.
    normal = -np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    u0, v0, u1, v1 = avion["zona"]
    eje = avion["eje"]
    t = P[..., eje] * (lado if eje == 0 else 1)
    sirve = ((centro[:, 0] * lado > avion["xmin"]) & (t.max(1) > avion["desde"])
             & (normal[:, 1] - normal[:, 0] * lado > 0.05)
             & (uvc[:, 0] >= u0) & (uvc[:, 0] < u1) & (uvc[:, 1] >= v0) & (uvc[:, 1] < v1))
    P, U, t = P[sirve], U[sirve], t[sirve]
    if not len(P):
        raise ValueError("el modelo no tiene la punta del ala donde se esperaba")
    z = P[..., 2]
    # De las piezas encimadas gana la más cercana al pasajero (más adentro y más arriba).
    cerca = P[..., 1] - P[..., 0] * lado
    n = 900
    alto = (t.max() - t) / (t.max() - avion["desde"]) * n
    largo = (z.max() - z) / (z.max() - z.min()) * n
    fondo = np.full((n, n), -np.inf)
    mapa = np.zeros((n, n, 2))
    for X, Y, uv, d in zip(largo, alto, U, cerca):
        a, b = int(max(0, X.min())), int(min(n - 1, X.max() + 1))
        e, f = int(max(0, Y.min())), int(min(n - 1, Y.max() + 1))
        det = (Y[1] - Y[2]) * (X[0] - X[2]) + (X[2] - X[1]) * (Y[0] - Y[2])
        if abs(det) < 1e-9 or a > b or e > f:
            continue
        gx, gy = np.meshgrid(np.arange(a, b + 1) + .5, np.arange(e, f + 1) + .5)
        l0 = ((Y[1] - Y[2]) * (gx - X[2]) + (X[2] - X[1]) * (gy - Y[2])) / det
        l1 = ((Y[2] - Y[0]) * (gx - X[2]) + (X[0] - X[2]) * (gy - Y[2])) / det
        l2 = 1 - l0 - l1
        prof = l0 * d[0] + l1 * d[1] + l2 * d[2]
        ok = (l0 >= 0) & (l1 >= 0) & (l2 >= 0) & (prof > fondo[e:f + 1, a:b + 1])
        fondo[e:f + 1, a:b + 1][ok] = prof[ok]
        mapa[e:f + 1, a:b + 1][ok] = (l0[..., None] * uv[0] + l1[..., None] * uv[1] + l2[..., None] * uv[2])[ok]
    # Cada fila se estira del borde de adelante al de atrás: así la imagen queda cuadrada y la app
    # la pega en su ala aunque tenga otra forma.
    filas = [i for i in range(n) if np.isfinite(fondo[i]).sum() > 3]
    # Se recorta 1,5 % de orilla: ahí asomaba el color de la cara de afuera (un hilo rojo en Avianca).
    # Las varillas de descarga salen del borde de atrás y ensanchaban unas pocas filas (rayas en el dibujo del
    # A330-300 y del Embraer 175): cada borde es la mediana de sus filas vecinas.
    bordes = np.array([np.flatnonzero(np.isfinite(fondo[i]))[[0, -1]] for i in filas])
    vecinas = np.lib.stride_tricks.sliding_window_view(np.pad(bordes, ((30, 30), (0, 0)), "edge"), 61, axis=0)
    bordes = dict(zip(filas, np.median(vecinas, axis=2)))
    final = np.zeros((LADO, LADO, 2))
    for j in range(LADO):
        i = min(filas, key=lambda k: abs(k - (.015 + (j + .5) / LADO * .985) * n))
        c = np.flatnonzero(np.isfinite(fondo[i]))
        ini, fin = bordes[i]
        q = ini + (.015 + (np.arange(LADO) + .5) / LADO * .97) * (fin - ini)
        cual = c[np.clip(np.searchsorted(c, q), 0, len(c) - 1)]
        final[j] = mapa[i, cual]
    return final


def molde_aletica(ruta, avion):
    """uv de la aletica de abajo del 737 de punta partida, por la cara de arriba; None si no tiene."""
    if not avion.get("cimitarra"):
        return None
    P, U = _triangulos(ruta, avion["texturas"]["izq"], avion["nodos"])
    normal = -np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    sirve = (P[..., 0].min(1) > avion["xmin"]) & (P[..., 1].max(1) < 1.3) & (normal[:, 1] > 0)
    return U[sirve].mean(1)[None] if sirve.any() else None


def pintar(tex, uv, zona):
    """La imagen final: a cada píxel del molde, su color de la textura."""
    u0, v0, u1, v1 = zona
    h, w = tex.shape[:2]
    x = np.clip((uv[..., 0] - u0) / (u1 - u0) * w - .5, 0, w - 1.001)
    y = np.clip((uv[..., 1] - v0) / (v1 - v0) * h - .5, 0, h - 1.001)
    xi, yi = x.astype(int), y.astype(int)
    fx, fy = (x - xi)[..., None], (y - yi)[..., None]
    t = tex.astype(float)
    xs, ys = np.minimum(xi + 1, w - 1), np.minimum(yi + 1, h - 1)
    r = (t[yi, xi] * (1 - fx) + t[yi, xs] * fx) * (1 - fy) + (t[ys, xi] * (1 - fx) + t[ys, xs] * fx) * fy
    return (r + .5).astype(np.uint8)


def pintado(im):
    """Parte de la imagen que tiene color de verdad. Gris, blanco o mugre no cuentan: es la livery
    que dejó el sharklet liso."""
    a = im.astype(int)
    return float((a.max(2) - a.min(2) > 45).mean())


# ----------------------------------------------------------------------------
# De qué aerolínea es cada livery
# ----------------------------------------------------------------------------

# Colas del nombre que las liveries suelen no poner ("Delta" por delta_air_lines).
COLAS = ("_air_portugal", "_air_lines", "_airlines", "_airways", "_airline", "_colombia",
         "_international", "_aviation", "_air")
# Aerolíneas que la app no tiene y que se confundirían con otra (Virgin America no es Virgin Atlantic).
APARTE = ("virgin_america",)


def normalizar(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def nombres(aerolineas):
    """{nombre como puede venir en la livery: slug de la app}."""
    salida = {}
    for slug in aerolineas:
        for cola in COLAS:
            corto = slug[:-len(cola)] if slug.endswith(cola) else ""
            if len(corto) >= 3:
                salida.setdefault(corto, slug)
    salida.update({s: s for s in aerolineas})
    salida.update({s: s for s in APARTE})
    return salida


def aerolinea(textos, icao, tabla, por_icao):
    """El slug de la app, o None. Manda el nombre: varias liveries traen el código de otra
    (THY en una de South African), así que el código es lo último que se mira."""
    for texto in textos:
        k = "_" + normalizar(texto) + "_"
        junto = k.replace("_", "")
        hay = [n for n in tabla if f"_{n}_" in k or (len(n) > 9 and n.replace("_", "") in junto)]
        if hay:
            return tabla[max(hay, key=len)]
    return por_icao.get((icao or "").strip().upper())


# ----------------------------------------------------------------------------
# Recorrido
# ----------------------------------------------------------------------------

def recorrer(base):
    """(liveries, modelos): [(forma, {cara: ruta de la textura}, carpeta de la livery)] y {forma: ruta del
    modelo}. Solo entra en SimObjects: los escenarios son miles de archivos y no traen aviones."""
    por_textura, por_modelo = {}, {}
    for forma, a in AVIONES.items():
        for cara, t in a["texturas"].items():
            por_textura.setdefault(t, []).append((forma, cara))
        for m in a["modelos"]:
            por_modelo[m] = forma
    halladas, modelos, ajenas = {}, {}, {}
    for raiz, dirs, archivos in os.walk(base, followlinks=True):
        partes = [p.lower() for p in os.path.relpath(raiz, base).split(os.sep) if p != "."]
        if "simobjects" in partes:
            hondo = len(partes) - partes.index("simobjects")
            if hondo >= 3:
                dirs[:] = [d for d in dirs if d.lower().startswith(("texture", "model"))]
        else:
            if partes:
                dirs[:] = [d for d in dirs if d.lower() == "simobjects" or len(partes) < 2]
            continue  # texturas sueltas fuera de un avión: copias de respaldo
        if os.path.basename(raiz).lower().startswith("texture."):
            for otra in respaldos(raiz):
                ajenas.setdefault(otra, []).append(raiz)
        for a in archivos:
            nombre = a.upper()
            # Alguna livery vieja la llama sin el .PNG de en medio.
            if nombre.endswith(".DDS") and not nombre.endswith(".PNG.DDS"):
                nombre = nombre[:-4] + ".PNG.DDS"
            for forma, cara in por_textura.get(nombre, ()):
                halladas.setdefault((forma, raiz), {})[cara] = os.path.join(raiz, a)
            if nombre in por_modelo:
                modelos.setdefault(por_modelo[nombre], os.path.join(raiz, a))
    liveries = []
    for (forma, donde), caras in sorted(halladas.items()):
        if len(caras) < 2:
            continue
        regla = AVIONES[forma].get("si_modelo")
        # Un pack puede guardar la textura en una carpeta común (el A330-900 de Avianca, en «AVA Base»):
        # entonces es de cada livery del mismo paquete que la nombra en su texture.cfg y no trae la suya.
        suyas = [c for c in ajenas.get(os.path.normcase(donde), ()) if (forma, c) not in halladas and paquete(c) == paquete(donde)]
        for carpeta in [donde] if os.path.basename(donde).lower().startswith("texture") or not suyas else suyas:
            if not regla or re.search(regla, datos_livery(carpeta)[3], re.I):
                liveries.append((forma, caras, carpeta))
    return liveries, modelos


def respaldos(carpeta):
    """Las otras carpetas de donde esa livery toma lo que no trae (`fallback.N` de su texture.cfg)."""
    try:
        with open(os.path.join(carpeta, "texture.cfg"), "rb") as f:
            sec = leer_cfg(_texto(f.read())).get("fltsim", {})
    except OSError:
        return []
    return [os.path.normcase(os.path.normpath(os.path.join(carpeta, v)))
            for k, v in sec.items() if k.startswith("fallback.") and v]


def datos_livery(carpeta):
    """(título, atc_airline, icao, modelo) del [FLTSIM.N] que usa esa carpeta de textura."""
    propia = os.path.basename(carpeta).lower().partition(".")[2]
    try:
        with open(os.path.join(os.path.dirname(carpeta), "aircraft.cfg"), "rb") as f:
            sec = leer_cfg(_texto(f.read()))
    except OSError:
        return "", "", "", ""
    libreas = [d for n, d in sec.items() if n.startswith("fltsim.")]
    d = next((x for x in libreas if x.get("texture", "").lower() == propia), None)
    if d is None:
        d = libreas[0] if len(libreas) == 1 else {}
    return tuple(d.get(k, "") for k in ("title", "atc_airline", "icao_airline", "model"))


def paquete(ruta):
    partes = ruta.split(os.sep)
    i = next((i for i, p in enumerate(partes) if p.lower() == "simobjects"), 1)
    return partes[i - 1]


def sacar(liveries, modelos, salida=SALIDA):
    """Saca los sharklets a `salida`. Devuelve (guardados, lisos, fallos)."""
    with open(AEROLINEAS, encoding="utf-8") as f:
        datos = json.load(f)
    tabla = nombres(datos)
    por_icao = {}
    for slug, d in datos.items():
        if d.get("icao"):
            por_icao.setdefault(d["icao"].upper(), slug)
    lados = {"izq": 1, "der": -1}
    moldes, aleticas, fallos = {}, {}, []
    for forma in sorted({f for f, _, _ in liveries}):
        if forma not in modelos:
            fallos.append((forma, "no encontré el modelo del avión (" + AVIONES[forma]["modelos"][0] + ")"))
            continue
        try:
            moldes[forma] = {n: molde(modelos[forma], AVIONES[forma], s) for n, s in lados.items()}
            aleticas[forma] = molde_aletica(modelos[forma], AVIONES[forma])
        except Exception as e:
            fallos.append((forma, f"no pude leer la forma del ala: {e}"))

    def una(item):
        forma, rutas, _ = item
        a = AVIONES[forma]
        try:
            tex = {r: leer_zona(r, a["zona"], a["ancho"]) for r in set(rutas.values())}
            abajo = aleticas[forma]
            if abajo is not None:
                abajo = "#%02x%02x%02x" % tuple(np.median(pintar(tex[rutas["izq"]], abajo, a["zona"])[0], axis=0).astype(int))
            return item, {n: pintar(tex[rutas[n]], m, a["zona"]) for n, m in moldes[forma].items()}, abajo, None
        except Exception as e:  # una livery dañada no tumba las demás
            return item, None, None, f"{type(e).__name__}: {e}"

    os.makedirs(salida, exist_ok=True)
    guardados, lisos, usados = [], [], {}
    with ThreadPoolExecutor(4) as grupo:
        for (forma, rutas, carpeta), caras, abajo, error in grupo.map(una, [t for t in liveries if t[0] in moldes]):
            avion = AVIONES[forma]["avion"]
            titulo, atc, icao, _ = datos_livery(carpeta)
            pq = paquete(rutas["izq"])
            if error:
                fallos.append((pq, error))
                continue
            if max(pintado(c) for c in caras.values()) < .015:      # el ave chiquita de Avianca es el 3 %
                lisos.append(titulo or pq)
                continue
            slug = aerolinea((titulo, atc, pq), icao, tabla, por_icao)
            nombre = slug or normalizar(titulo or pq)[:40]
            n = usados[(nombre, avion)] = usados.get((nombre, avion), 0) + 1
            clave = f"{nombre}__{avion}" + (f"__{n}" if n > 1 else "")
            archivos = {}
            for cara, im in caras.items():
                archivos[cara] = f"{clave}__{cara}.png"
                Image.fromarray(im).save(os.path.join(salida, archivos[cara]))
            guardados.append({"aerolinea": nombre, "en_la_app": slug in datos, "avion": avion, "variante": n,
                              "archivos": archivos, "titulo": titulo, "paquete": pq,
                              **({"cimitarra": abajo} if abajo else {})})
    with open(os.path.join(salida, "indice.json"), "w", encoding="utf-8") as f:
        json.dump(guardados, f, ensure_ascii=False, indent=2)
    muestra(guardados, salida)
    return guardados, lisos, fallos


def muestra(guardados, salida):
    """Todas juntas en una hoja: a la izquierda el ala izquierda y a la derecha la derecha."""
    c, col = 150, 5
    hoja = Image.new("RGB", (col * (2 * c + 16), max(1, -(-len(guardados) // col)) * (c + 26)), (28, 30, 36))
    d = ImageDraw.Draw(hoja)
    for i, g in enumerate(guardados):
        x, y = i % col * (2 * c + 16) + 6, i // col * (c + 26) + 4
        for k, cara in enumerate(("izq", "der")):
            with Image.open(os.path.join(salida, g["archivos"][cara])) as im:
                hoja.paste(im.resize((c, c)), (x + k * (c + 3), y))
        d.text((x, y + c + 3), f"{g['aerolinea']} {g['avion']}" + (f" #{g['variante']}" if g["variante"] > 1 else ""),
               fill=(255, 220, 120))
    hoja.save(os.path.join(salida, "muestra.jpg"), quality=92)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    base = sys.argv[1] if len(sys.argv) > 1 else ADDONS
    if not os.path.isdir(base):
        paquetes = carpeta_paquetes()
        base = os.path.join(paquetes, "Community") if paquetes and len(sys.argv) < 2 else base
    if not os.path.isdir(base):
        print(f"No existe la carpeta {base}. Pásala así: sacar-sharklets.bat \"X:\\mis addons\"")
        return 1
    print(f"Buscando liveries en {base} ...", flush=True)
    liveries, modelos = recorrer(base)
    cuenta = Counter(AVIONES[f]["avion"] for f, _, _ in liveries)
    print(f"{len(liveries)} liveries con sharklet ("
          + ", ".join(f"{n} de {a}" for a, n in sorted(cuenta.items())) + "). Sacando los dibujos...", flush=True)
    if not liveries:
        return 1
    guardados, lisos, fallos = sacar(liveries, modelos)
    print()
    for g in guardados:
        nota = "" if g["en_la_app"] else "   (la app no tiene esta aerolínea)"
        print(f"  [OK] {g['avion']:8} {g['aerolinea']}{nota}")
    print(f"\n{len(guardados)} con dibujo, {len(lisos)} con el sharklet liso (no hay nada que sacar).")
    for quien, por_que in fallos:
        print(f"  [FALLO] {quien}: {por_que}")
    print(f"Quedaron en {SALIDA}  ({time.time() - t0:.0f} s)")
    return 0 if guardados else 1


if __name__ == "__main__":
    sys.exit(main())
