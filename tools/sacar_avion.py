"""
sacar_avion.py — Un avión de tus addons, visto por fuera, para la cámara de spotting (beta, 2027-01-01).

    python tools/sacar_avion.py [nombre]        # sin nombre, todos los de AVIONES

Lee el modelo exterior y la livery de D:\\MSFS_Addons (o Community) y deja `data/spotting/<nombre>.glb` con sus luces en
`<nombre>.json`. Solo lee: los addons no se tocan. Los modelos y dibujos son de sus autores, por eso van fuera de git.

Lo que cuesta ver de un glTF de MSFS:
- los triángulos giran al revés que en glTF;
- las uv son medios decimales aunque el archivo diga «entero corto»;
- muchas piezas comparten un solo montón de vértices y `ASOBO_primitive` dice qué pedazo es de cada una;
- los huesos de cada vértice se cuentan desde 1, no desde 0 (con 0 el ala salía corrida un hueso);
- las texturas son DDS, y una livery trae solo las que cambia: las demás se buscan en su `texture.CFG`.
"""
import io
import json
import os
import re
import struct
import sys

import numpy as np
from PIL import Image

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(AQUI, "data", "spotting")
BASES = [r"D:\MSFS_Addons", r"D:\FS2020\Community"]

# modelo: el más liviano que todavía mueva los flaps (el LOD01; del 02 en adelante van pegados al ala).
# bulto: piezas con miles de triángulos que nunca se ven de cerca (ruedas, patas): se simplifican a esa cuadrícula, en metros.
# sobra: lo mismo que quita, pero por el nombre del material.
# quita: piezas que solo se ven en tierra o que repiten otra (la rueda borrosa). mueve: animaciones que se guardan.
AVIONES = {
    "a330neo-avianca": {
        "modelo": r"headwindsim-aircraft-a330-900\SimObjects\Airplanes\Headwind_A330neo\model\A330NEO_LOD01.gltf",
        "texturas": [r"headwind-a330neo-AVA Pack - 4K\SimObjects\Airplanes\HWD-A339 AVA 2023\texture.AVA",
                     r"headwind-a330neo-AVA Pack - 4K\SimObjects\Airplanes\HWD-A339 AVA Base",
                     r"headwindsim-aircraft-a330-900\SimObjects\Airplanes\Headwind_A330neo\texture"],
        "quita": r"^GROUND|GPUPIPE|WHEELS?.*BLURRED|PROP_SLOW|PROP_STILL|elecstaticside|cargo_decal",
        "sobra": r"PLOTS",                              # los conos de la plataforma: volaban debajo del ala
        "mueve": r"^[lrc]_gear$|^N1_\d_anim$|^[lr]_(slat|flap|aileron)_percent_key$|^[lr]_spoiler_key$|^rudder_percent_key$|^elevator_percent_key$",
        "bulto": (r"WHEEL|^node39$|^node25$|^node225$|^node116$", .03),
        # Los sonidos del motor: [para qué, número de la grabación]. Los nombres no vienen en el archivo; se escogieron por cómo
        # suenan (qué tan graves y qué tan parejas), así que si alguna no cuadra al oído, se cambia el número aquí
        "sonido": (r"headwindsim-aircraft-a330-900\SimObjects\Airplanes\Headwind_A330neo\sound\A330_NEO_Sp.PC.pck",
                   {"lejos": 838143257, "trueno": 136874748, "rugido": 607506703, "soplido": 52315375, "aire": 500856833}),
        "grandes": r"FRONT_ALBD|MID_ALBD|REAR_ALBD|TAIL_ALBD|WING_MAIN_ALBD|ENGINE_1_ALBD|SHARKLET_ALBD|BOTTOM_ALBD",
    },
}

TIPOS = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
CUANTOS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def donde(rel):
    for b in BASES:
        if os.path.exists(os.path.join(b, rel)):
            return os.path.join(b, rel)
    raise SystemExit("No encuentro " + rel)


class Modelo:
    def __init__(self, ruta):
        with open(ruta, encoding="utf-8") as f:
            self.g = json.load(f)
        with open(os.path.join(os.path.dirname(ruta), self.g["buffers"][0]["uri"]), "rb") as f:
            self.bin = np.frombuffer(f.read(), np.uint8)
        self.N = self.g["nodes"]
        self.padre = {c: i for i, n in enumerate(self.N) for c in n.get("children", [])}

    def leer(self, i):
        a = self.g["accessors"][i]
        v = self.g["bufferViews"][a["bufferView"]]
        t, n = np.dtype(TIPOS[a["componentType"]]), CUANTOS[a["type"]]
        ini = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        r = np.lib.stride_tricks.as_strided(self.bin[ini:], shape=(a["count"], t.itemsize * n), strides=(v.get("byteStride") or t.itemsize * n, 1))
        return np.ascontiguousarray(r).view(t).reshape(-1, n)

    def local(self, i):
        n = self.N[i]
        x, y, z, w = n.get("rotation", [0, 0, 0, 1])
        m = np.eye(4)
        m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                              [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                              [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n.get("scale", [1, 1, 1]))
        m[:3, 3] = n.get("translation", [0, 0, 0])
        return m

    def hasta(self, i, tope=None):
        """La matriz de `i` vista desde `tope` (o desde el avión entero)."""
        m = np.eye(4)
        while i is not None and i != tope:
            m, i = self.local(i) @ m, self.padre.get(i)
        return m

    def imagen(self, t):
        if not t:
            return None
        t = self.g["textures"][t["index"]]
        k = t["source"] if "source" in t else t["extensions"]["MSFT_texture_dds"]["source"]
        return os.path.basename(self.g["images"][k]["uri"])


def abrir_dds(carpetas, nombre, lado):
    """La textura, ya reducida a `lado`. Usa la copia pequeña que trae el archivo: la grande tarda y pesa."""
    for c in carpetas:
        hay = next((f for f in os.listdir(c) if f.upper() == nombre.upper()), None)
        if not hay:
            continue
        with open(os.path.join(c, hay), "rb") as f:
            d = bytearray(f.read())
        alto, ancho = struct.unpack("<II", d[12:20])
        copias, tipo = max(1, struct.unpack("<I", d[28:32])[0]), bytes(d[84:88])
        largo = 148 if tipo == b"DX10" else 128
        formato = struct.unpack("<I", d[128:132])[0] if largo == 148 else 0
        if tipo != b"\0\0\0\0":
            bloque = 8 if tipo in (b"DXT1", b"ATI1", b"BC4U") or formato in (70, 71, 72, 79, 80, 81) else 16
            pos = largo
            while max(ancho, alto) > lado and copias > 1:
                pos += ((ancho + 3) // 4) * ((alto + 3) // 4) * bloque
                ancho, alto, copias = max(1, ancho // 2), max(1, alto // 2), copias - 1
            n = ((ancho + 3) // 4) * ((alto + 3) // 4) * bloque
            cab = d[:largo]
            cab[12:20], cab[20:24], cab[28:32] = struct.pack("<II", alto, ancho), struct.pack("<I", n), struct.pack("<I", 1)
            cab[108:112] = struct.pack("<I", 0x1000)
            if formato in (72, 75, 78):  # las mismas BC1/2/3 marcadas como sRGB: Pillow no las conoce
                cab[128:132] = struct.pack("<I", formato - 1)
            d = cab + d[pos:pos + n]
        im = Image.open(io.BytesIO(bytes(d)))
        im.load()
        return im if max(im.size) <= lado else im.resize((lado, max(1, im.height * lado // im.width)), Image.LANCZOS)
    print("   falta", nombre)
    return None


def simplificar(po, no, uv, tri, celda):
    """Junta los vértices que caen en la misma celda y miran para el mismo lado, y bota los triángulos que se aplastan."""
    k = np.c_[np.round(po / celda), np.round(no * 1.2)].astype(np.int64)
    _, cual, cuantos = np.unique(k, axis=0, return_inverse=True, return_counts=True)
    cual = cual.ravel()
    def junta(a):
        return np.stack([np.bincount(cual, a[:, i]) for i in range(a.shape[1])], 1) / cuantos[:, None]
    primero = np.zeros(len(cuantos), int)
    primero[cual[::-1]] = np.arange(len(cual))[::-1]
    t = cual[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    n = junta(no)
    return junta(po), n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9), uv[primero], t


class Glb:
    """Lo mínimo para escribir un .glb."""
    def __init__(self):
        self.j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "textures": [],
                  "images": [], "samplers": [{"magFilter": 9729, "minFilter": 9987}], "accessors": [], "bufferViews": [], "animations": []}
        self.b = bytearray()

    def vista(self, datos):
        self.b += b"\0" * (-len(self.b) % 4)
        self.j["bufferViews"].append({"buffer": 0, "byteOffset": len(self.b), "byteLength": len(datos)})
        self.b += datos
        return len(self.j["bufferViews"]) - 1

    def dato(self, a, tipo, caja=False):
        c = {np.dtype("<f4"): 5126, np.dtype("<u4"): 5125}[a.dtype]
        d = {"bufferView": self.vista(a.tobytes()), "componentType": c, "count": len(a), "type": tipo}
        if caja:
            d["min"], d["max"] = np.atleast_1d(a.min(0)).tolist(), np.atleast_1d(a.max(0)).tolist()
        self.j["accessors"].append(d)
        return len(self.j["accessors"]) - 1

    def textura(self, im):
        s = io.BytesIO()
        transparente = im.mode == "RGBA" and im.getextrema()[3][0] < 250
        im.save(s, "PNG") if transparente else im.convert("RGB").save(s, "JPEG", quality=88)
        self.j["images"].append({"bufferView": self.vista(s.getvalue()), "mimeType": "image/png" if transparente else "image/jpeg"})
        self.j["textures"].append({"source": len(self.j["images"]) - 1, "sampler": 0})
        return len(self.j["textures"]) - 1

    def guardar(self, ruta):
        self.b += b"\0" * (-len(self.b) % 4)
        self.j["buffers"] = [{"byteLength": len(self.b)}]
        t = json.dumps({k: v for k, v in self.j.items() if v != []}, separators=(",", ":")).encode()
        t += b" " * (-len(t) % 4)
        with open(ruta, "wb") as f:
            f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(t) + len(self.b)) + struct.pack("<I4s", len(t), b"JSON") + t
                    + struct.pack("<I4s", len(self.b), b"BIN\0") + self.b)


def grabaciones(ruta):
    """Las que vienen sin comprimir en un .pck de Wwise: {número: (hz, muestras de -1 a 1, en estéreo)}. Solo lee."""
    with open(ruta, "rb") as f:
        d = f.read()
    l1 = struct.unpack("<I", d[12:16])[0]
    _, bloque, _, donde_esta, _ = struct.unpack("<IIIII", d[28 + l1 + 4:28 + l1 + 24])
    b, p, partes, r = d[donde_esta * bloque:], 0, {}, {}
    while p + 8 <= len(b) and len(partes) < 3:
        n = struct.unpack("<I", b[p + 4:p + 8])[0]
        partes[b[p:p + 4]] = (p + 8, n)
        p += 8 + n
    ini, n = partes[b"DIDX"]
    for k in range(ini, ini + n, 12):
        num, a, largo = struct.unpack("<III", b[k:k + 12])
        w = b[partes[b"DATA"][0] + a:][:largo]
        j, q = w.find(b"fmt "), w.find(b"data")
        tipo, canales, hz = struct.unpack("<HHI", w[j + 8:j + 16])
        if tipo == 0xFFFE and canales == 2:
            n2 = struct.unpack("<I", w[q + 4:q + 8])[0]
            r[num] = (hz, np.frombuffer(w[q + 8:q + 8 + n2 - n2 % 4], "<i2").reshape(-1, 2) / 32768)
    return r


def sonar(nombre, ruta, cuales):
    """Un .wav por grabación, de 11 s como mucho, que se repite sin que se note la costura y todas al mismo volumen."""
    todas, r = grabaciones(donde(ruta)), {}
    for que, num in cuales.items():
        hz, x = todas[num]
        x = x[:hz * 11]
        m = int(hz * min(.6, len(x) / hz / 6))
        k = np.sqrt(np.linspace(0, 1, m))[:, None]
        x = np.concatenate([x[:m] * k + x[-m:] * k[::-1], x[m:-m]])
        x = np.clip(x * .16 / np.sqrt((x ** 2).mean()), -1, 1)
        d = (x * 32767).astype("<i2").tobytes()
        r[que] = "%s-%s.wav" % (nombre, que)
        with open(os.path.join(SALIDA, r[que]), "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", 36 + len(d)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, hz, hz * 4, 4, 16) + b"data" + struct.pack("<I", len(d)) + d)
    return r


def sacar(nombre, cual):
    print(nombre)
    M = Modelo(donde(cual["modelo"]))
    carpetas = [donde(t) for t in cual["texturas"]]
    g, N = M.g, M.N
    anim = [a for a in g.get("animations", []) if re.search(cual["mueve"], a.get("name") or "")]
    movidos = {c["target"]["node"] for a in anim for c in a["channels"]}
    # Se guardan los nudos que se mueven y los que los cargan; todo lo demás se junta en una sola pieza por material
    vivos = set()
    for i in movidos:
        while i is not None:
            vivos.add(i)
            i = M.padre.get(i)
    grupos = {}
    for ni, n in enumerate(N):
        if "mesh" not in n or re.search(cual["quita"], n.get("name", ""), re.I):
            continue
        varios = "skin" in n and len(g["skins"][n["skin"]]["joints"]) > 1
        if varios:                                      # el ala que se dobla (22 huesos): queda en su forma de reposo
            s = g["skins"][n["skin"]]
            pegas = M.leer(s["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
            huesos = np.stack([M.hasta(h) @ b for h, b in zip(s["joints"], pegas)])
            hueso, pega = None, np.eye(4)
        elif "skin" in n:                               # piezas amarradas a un solo hueso: van pegadas a él
            s = g["skins"][n["skin"]]
            hueso, pega = s["joints"][0], M.leer(s["inverseBindMatrices"])[0].reshape(4, 4).T.astype(float)
        else:
            hueso, pega = ni, np.eye(4)
        dueno = hueso
        while dueno is not None and dueno not in vivos:
            dueno = M.padre.get(dueno)
        m = pega if hueso is None else M.hasta(hueso, dueno) @ pega
        for p in g["meshes"][n["mesh"]]["primitives"]:
            e, at = (p.get("extras") or {}).get("ASOBO_primitive") or {}, p["attributes"]
            ix = M.leer(p["indices"]).ravel().astype(np.int64)
            ini = e.get("StartIndex", 0)
            ix = ix[ini:ini + e.get("PrimitiveCount", len(ix) // 3) * 3] + e.get("BaseVertexIndex", 0)
            if not len(ix) or re.search(cual["sobra"], g["materials"][p["material"]]["name"]):
                continue
            usa, ix = np.unique(ix, return_inverse=True)
            po = M.leer(at["POSITION"])[usa, :3].astype(float)
            no = M.leer(at["NORMAL"])[usa, :3].astype(float)
            uv = M.leer(at["TEXCOORD_0"])[usa]
            uv = (uv.view("<f2") if uv.dtype.itemsize == 2 else uv).astype("<f4")
            if varios:
                jo, pe = M.leer(at["JOINTS_0"])[usa].astype(int), M.leer(at["WEIGHTS_0"])[usa]
                pe = pe.astype(float) / (1 if pe.dtype.kind == "f" else np.iinfo(pe.dtype).max)
                jo = np.maximum(jo[:, :pe.shape[1]] - 1, 0)      # MSFS cuenta los huesos desde 1
                fuera = (jo >= len(huesos)) & (pe > .01)
                if fuera.any():
                    print("   ojo:", n["name"], fuera.sum(), "vértices con un hueso que no existe")
                jo = np.minimum(jo, len(huesos) - 1)
                mm = (huesos[jo] * pe[:, :, None, None]).sum(1) / np.maximum(pe.sum(1), 1e-6)[:, None, None]
                po = np.einsum("nij,nj->ni", mm[:, :3, :3], po) + mm[:, :3, 3]
                no = np.einsum("nij,nj->ni", mm[:, :3, :3], no)
            po = po @ m[:3, :3].T + m[:3, 3]
            no = no @ np.linalg.inv(m[:3, :3])
            no /= np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-9)
            tri = ix.reshape(-1, 3)
            if np.linalg.det(m[:3, :3]) > 0:
                tri = tri[:, ::-1]                      # los triángulos de MSFS giran al revés
            if re.search(cual["bulto"][0], n.get("name", "")):
                po, no, uv, tri = simplificar(po, no, uv, tri, cual["bulto"][1])
            grupos.setdefault((dueno, p["material"]), []).append((po, no, uv, tri))
    G = Glb()
    mats, tex = {}, {}

    def textura(nom, lado, arregla=None):
        if not nom:
            return None
        if nom not in tex:
            im = abrir_dds(carpetas, nom, lado)
            tex[nom] = None if im is None else G.textura(arregla(im) if arregla else im)
        return tex[nom]

    def material(i):
        if i in mats:
            return mats[i]
        m = g["materials"][i]
        b = m.get("pbrMetallicRoughness", {})
        nom = M.imagen(b.get("baseColorTexture"))
        q = {"baseColorFactor": b.get("baseColorFactor", [1, 1, 1, 1]), "metallicFactor": b.get("metallicFactor", 1), "roughnessFactor": b.get("roughnessFactor", 1)}
        t = textura(nom, 2048 if nom and re.search(cual["grandes"], nom, re.I) else 1024)
        if t is not None:
            q["baseColorTexture"] = {"index": t}
        r = {"name": m["name"], "pbrMetallicRoughness": q}
        t = textura(M.imagen(b.get("metallicRoughnessTexture")), 1024)
        if t is not None:
            q["metallicRoughnessTexture"] = {"index": t}
            r["occlusionTexture"] = {"index": t}
        else:
            q["metallicFactor"], q["roughnessFactor"] = 0, .6
        t = textura(M.imagen(m.get("emissiveTexture")), 1024)       # las ventanas prendidas; la página decide cuánto
        if t is not None:
            r["emissiveTexture"], r["emissiveFactor"] = {"index": t}, [1, 1, 1]
        if m.get("alphaMode") in ("BLEND", "MASK"):
            r["alphaMode"] = m["alphaMode"]
        G.j["materials"].append(r)
        mats[i] = len(G.j["materials"]) - 1
        return mats[i]

    nuevo = {}
    for i in sorted(vivos):
        nuevo[i] = len(G.j["nodes"])
        G.j["nodes"].append({k: N[i][k] for k in ("name", "translation", "rotation", "scale") if k in N[i]})
    for i in vivos:
        p = M.padre.get(i)
        (G.j["nodes"][nuevo[p]].setdefault("children", []) if p is not None else G.j["scenes"][0]["nodes"]).append(nuevo[i])
    total = 0
    for dueno in {d for d, _ in grupos}:
        prims = []
        for (d, mat), l in grupos.items():
            if d != dueno:
                continue
            n = np.cumsum([0] + [len(x[0]) for x in l])
            tri = np.concatenate([x[3] + k for x, k in zip(l, n)]).astype("<u4").ravel()
            total += len(tri) // 3
            prims.append({"material": material(mat), "indices": G.dato(tri, "SCALAR"), "attributes": {
                "POSITION": G.dato(np.concatenate([x[0] for x in l]).astype("<f4"), "VEC3", True),
                "NORMAL": G.dato(np.concatenate([x[1] for x in l]).astype("<f4"), "VEC3"),
                "TEXCOORD_0": G.dato(np.concatenate([x[2] for x in l]).astype("<f4"), "VEC2")}})
        G.j["meshes"].append({"primitives": prims})
        if dueno is None:
            G.j["scenes"][0]["nodes"].append(len(G.j["nodes"]))
            G.j["nodes"].append({"name": "casco", "mesh": len(G.j["meshes"]) - 1})
        else:
            G.j["nodes"][nuevo[dueno]]["mesh"] = len(G.j["meshes"]) - 1
    for a in anim:
        s, ca = [], []
        for c in a["channels"]:
            q = a["samplers"][c["sampler"]]
            t, v = M.leer(q["input"]).astype("<f4"), M.leer(q["output"])
            v = (v if v.dtype.kind == "f" else np.maximum(v / float(np.iinfo(v.dtype).max), -1)).astype("<f4")
            s.append({"input": G.dato(t, "SCALAR", True), "output": G.dato(v, "VEC4" if c["target"]["path"] == "rotation" else "VEC3"),
                      "interpolation": q.get("interpolation", "LINEAR")})
            ca.append({"sampler": len(s) - 1, "target": {"node": nuevo[c["target"]["node"]], "path": c["target"]["path"]}})
        G.j["animations"].append({"name": a.get("name"), "samplers": s, "channels": ca})
    luces = {n["name"].replace("LIGHT_ASOBO_", ""): [round(float(x), 3) for x in M.hasta(i)[:3, 3]] for i, n in enumerate(N)
             if re.match("LIGHT_ASOBO|FX_", n.get("name", ""))}
    os.makedirs(SALIDA, exist_ok=True)
    G.guardar(os.path.join(SALIDA, nombre + ".glb"))
    todo = np.concatenate([x[0] for (d, _), l in grupos.items() if d is None for x in l])
    with open(os.path.join(SALIDA, nombre + ".json"), "w", encoding="utf-8") as f:
        json.dump({"luces": luces, "sonidos": sonar(nombre, *cual["sonido"]) if cual.get("sonido") else {}, "caja": [todo.min(0).round(2).tolist(), todo.max(0).round(2).tolist()]}, f, indent=1)
    print("   %d triángulos, %d materiales, %d piezas, %.1f MB" % (total, len(mats), len(grupos), os.path.getsize(os.path.join(SALIDA, nombre + ".glb")) / 1e6))
    print("   caja", todo.min(0).round(1), todo.max(0).round(1))


if __name__ == "__main__":
    for n in sys.argv[1:] or AVIONES:
        sacar(n, AVIONES[n])
