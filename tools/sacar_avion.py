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
import functools
import io
import json
import os
import re
import struct
import sys
import wave

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sonidos_avion  # noqa: E402

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(AQUI, "data", "spotting")
BASES = [r"D:\MSFS_Addons", r"D:\FS2020\Community", r"D:\FS2020\Official\Steam"]

# Lo que nunca va, en cualquier avión: carros de la plataforma, conos, tapas, ruedas borrosas, hélices borrosas.
# Ojo con las puertas: `DOOR_PASSENGER` es la puerta y no un pasajero. Por quitarla, los A320 y el 747 volaban con un hueco (2027-01-01)
SOBRA = (r"^GROUND|GPU(?!_door$)|WHEELS?.*BLUR|N1_\d_(slow|blur)|PROP.*(SLOW|BLUR)|elecstatic|cargo_decal|cho[ck]ke?s?|\bcone|cones|stair(?!_door$)|tail_?stand|pushback|pitot.*cover|engine.*cover"
         r"|remove_?before|fan_(?:blurred|slow|medium)|\bGSE|jetway|pilot|_pax_|(?<!door_)passenger(?!_?door)|FSDT|hotspot|collision|heatblur|heat_blur|contrail|marshal|wheel_?chock|seat|galley|lavator|curtain|overhead|^bin_|trolley|cabin|interior|_inside|yoke|throttle|pedal")
# modelo: el más liviano que todavía mueva los flaps (el LOD01; del 02 en adelante van pegados al ala).
# bulto: piezas con miles de triángulos que nunca se ven de cerca (ruedas, patas): se simplifican a esa cuadrícula, en metros.
# sobra: lo mismo que quita, pero por el nombre del material.
# cortina: [cola, nariz, piso, techo] de una pared oscura a lo largo de la cabina; sin sillas adentro se veía el paisaje por las ventanas.
# quita: piezas que solo se ven en tierra o que repiten otra (la rueda borrosa). mueve: animaciones que se guardan.
# El motor de cada uno, del paquete de su propio addon: ver sonidos_avion.py. El 787 híbrido del usuario usa en el juego el del 787-10
LEAP = r"flybywire-aircraft-a320-neo\SimObjects\AirPlanes\FlyByWire_A320_NEO\sound\A320_LEAP_Sp.PC.pck"
TRENT = r"headwindsim-aircraft-a330-900\SimObjects\Airplanes\Headwind_A330neo\sound\A330_NEO_Sp.PC.pck"
CFM56 = r"pmdg-aircraft-738\SimObjects\Airplanes\PMDG 737-800\sound\PMDG_738.PC.PCK"
GENX = r"asobo-aircraft-b787-10\SimObjects\Airplanes\Asobo_B787_10\sound\Asobo_B787_10.PC.PCK"
JUMBO = r"captainsim-aircraft-m773\SimObjects\Airplanes\CS_B777-300ER_GE115B\sound_cs\Asobo_B747_8i.PC.PCK"
GE90 = r"captainsim-aircraft-m773\SimObjects\Airplanes\CS_B777-300ER_GE115B\sound\B777_Sp.PC.pck"
CF34 = r"virtualcol-aircraft-emb170\SimObjects\Airplanes\Vcolemb170_aircraft\sound\VIRTUALCOL_E170_AIRCRAFT.PC.PCK"
# El aire que corta el avión, visto de afuera: el mismo para todos, más grave cuanto más grande (`aire` en spotting.js)
AIRE = (LEAP, 465893408)
# El ATR se queda como estaba porque al usuario le gusta así: la hélice la hace la página y estas van de fondo, bajitas
TURBINA = (TRENT, {"lejos": 838143257, "trueno": 136874748, "rugido": 607506703, "soplido": 52315375, "aire": (LEAP, 500856833)})
AVIONES = {
    "a330neo-avianca": {
        "titulo": "A330-900", "aerolinea": "Avianca",
        "modelo": r"headwindsim-aircraft-a330-900\SimObjects\Airplanes\Headwind_A330neo\model\A330NEO_LOD01.gltf",
        "texturas": [r"headwind-a330neo-AVA Pack - 4K\SimObjects\Airplanes\HWD-A339 AVA 2023\texture.AVA",
                     r"headwind-a330neo-AVA Pack - 4K\SimObjects\Airplanes\HWD-A339 AVA Base",
                     r"headwindsim-aircraft-a330-900\SimObjects\Airplanes\Headwind_A330neo\texture"],
        "quita": r"^GROUND|CHOKES|GPUPIPE|WHEELS?.*BLURRED|PROP_SLOW|PROP_STILL|elecstaticside|cargo_decal",
        "sobra": r"PLOTS",                              # los conos de la plataforma: volaban debajo del ala
        "mueve": r"^[lrc]_gear$|^N1_\d_anim$|^[lr]_(slat|flap|aileron)_percent_key$|^[lr]_spoiler_key$|^rudder_percent_key$|^elevator_percent_key$",
        "bulto": (r"WHEEL|^node39$|^node25$|^node225$|^node116$", .03),
        "sonido": TRENT,
        "grandes": r"FRONT_ALBD|MID_ALBD|REAR_ALBD|TAIL_ALBD|WING_MAIN_ALBD|ENGINE_1_ALBD|SHARKLET_ALBD|BOTTOM_ALBD",
    },
    # Los demás llevan una sola livery: `pintura` es la carpeta de la livery y las texturas que no trae se buscan por su texture.CFG
    "a320neo-avianca": {
        "titulo": "A320neo", "aerolinea": "Avianca",
        "modelo": r"flybywire-aircraft-a320-neo\SimObjects\AirPlanes\FlyByWire_A320_NEO\model\A320_NEO_LOD01.gltf",
        "pintura": r"RE_Liveries_FBW A32NX_Avianca Colombia (N765AV)\SimObjects\AirPlanes\FBW_A32NX_Avianca Colombia (N765AV)\TEXTURE.Avianca Colombia (N765AV)",
        "sonido": LEAP,
    },
    "a320neo-vivaaerobus": {
        "titulo": "A320neo", "aerolinea": "Viva Aerobus",
        "modelo": r"flybywire-aircraft-a320-neo\SimObjects\AirPlanes\FlyByWire_A320_NEO\model\A320_NEO_LOD01.gltf",
        "pintura": r"CAFS_A320N_VivaAerobus\SimObjects\Airplanes\CAFS-A320neo-VivaAerobus(XA-VIJ)\TEXTURE.VivaAerobus_XA-VIJ",
        "sonido": LEAP,
    },
    "b738-wingo": {
        "sonido": CFM56, "titulo": "737-800", "aerolinea": "Wingo",
        "modelo": r"pmdg-aircraft-738\SimObjects\Airplanes\PMDG 737-800\model.SSW\PMDG_738NG3_SSW_LOD1.gltf",
        "quita": SOBRA + r"|^Object328$|hose|drogue",
        "sobra": r"PLOTS|COCKPIT|INTERIOR|_VC_|CABIN_SEAT|COLLISION|PASSENGER(?!_?DOOR)|PILOT|TPX200S|GPP|GPU|TPU",   # el tractor y las plantas que trae en la nariz
        "cortina": (-15, 11.6, .8, 2.1),
        # Object328: las sillas, 32 mil triángulos que no se ven desde afuera
        "pintura": r"pmdg-aircraft-738-liveries\SimObjects\Airplanes\dpd_wingp_HP-1715CMP_DczyQ\texture.wingp_HP-1715CMP",
    },
    # El 787 es un híbrido que armó el usuario (D:\787-hibrido): cada livery usa su propia versión del modelo, la que dice su aircraft.cfg.
    # Con la de otra salían dos fuselajes y el letrero partido
    "b788-avianca": {
        "sonido": GENX, "titulo": "787-8", "aerolinea": "Avianca",
        "modelo": r"kuro-b787-8-legacy\SimObjects\Airplanes\Kuro_B787_8_Legacy\model.v1\B787_lod1.gltf",
        "grueso": 1.6,
        "pintura": r"kuro-b787-8-legacy\SimObjects\Airplanes\Kuro_B787_8_Legacy\texture.AVA",
    },
    "b788-latam": {
        "sonido": GENX, "titulo": "787-8", "aerolinea": "LATAM",
        "modelo": r"kuro-b787-8-legacy\SimObjects\Airplanes\Kuro_B787_8_Legacy\model.v2.GE\B787_lod1.gltf",
        "grueso": 1.6,
        "pintura": r"Kuro_B787-8_LATAM_CCBBB-legacy\SimObjects\Airplanes\Kuro_B787_8_Legacy-LATAM_CCBBB\TEXTURE.LANCCBBB",
    },
    "b748-lufthansa": {
        "sonido": JUMBO, "titulo": "747-8", "aerolinea": "Lufthansa",
        "modelo": r"Asobo_B747_8i_Lufthansa-Adi\SimObjects\Airplanes\dlhadi\model.dlhadi\747_8I_LOD01.gltf",
        "grueso": 1.8,
        "pintura": r"Asobo_B747_8i_Lufthansa-Adi\SimObjects\Airplanes\dlhadi\texture.dlhadi",
    },
    "b77w-aeroflot": {
        "sonido": GE90, "titulo": "777-300ER", "aerolinea": "Aeroflot",
        "modelo": r"captainsim-aircraft-m773\SimObjects\Airplanes\CS_B777-300ER_GE115B\model\m773_305.gltf",
        "pintura": r"CS_B773_AeroflotSK\SimObjects\Airplanes\CS-B773-AFL\TEXTURE.AFL",
    },
    "at76-satena": {
        "sonido": TURBINA, "titulo": "ATR 72", "aerolinea": "SATENA",
        "modelo": [r"microsoft-aircraft-atr\SimObjects\Airplanes\Microsoft_ATR_Common\model\ATR_72_600_LOD01.gltf",
                   r"microsoft-aircraft-atr\SimObjects\Airplanes\Microsoft_ATR_72_600\model\ATR_72_600_Livery_LOD01.gltf"],
        "cortina": (-10, 6.5, .1, 1.15),
        "pintura": r"asobo-at76-Satena\SimObjects\Airplanes\SATENA_AT76\TEXTURE.SATENA",
    },
    "e170-hop": {
        "sonido": CF34, "titulo": "E170", "aerolinea": "HOP!",
        "modelo": r"virtualcol-aircraft-emb170\SimObjects\Airplanes\Vcolemb170_aircraft\model\Vcol_emb170_5.gltf",
        "cortina": (-9.5, 9.2, .2, 1.45),
        "pintura": r"virtualcol-aircraft-emb170\SimObjects\Airplanes\Vcolemb170_aircraft\texture.hop",
    },
}
# Cada autor le pone a las piezas el nombre que quiere. La página solo conoce estos
MUEVE = [(r"^l_gear$|^Gear_Left$", "l_gear"), (r"^r_gear$|^Gear_Right$", "r_gear"), (r"^c_gear$|^Gear_Center$|^b_gear$", "c_gear"),
         (r"^l_flap_percent_key$|^ngx_left_.*trail_flaps$", "l_flap_percent_key"), (r"^r_flap_percent_key$|^ngx_right_.*trail_flaps$", "r_flap_percent_key"),
         (r"^l_slats?(_percent_key)?$|^Left_slats$|^ngx_left_.*leslats$|^l_lead_edge", "l_slat_percent_key"),
         (r"^r_slats?(_percent_key)?$|^Right_slats$|^ngx_right_.*leslats$|^r_lead_edge", "r_slat_percent_key"),
         (r"^l_spoiler_key$|^ngx_left_spoiler_\d+$|^spoiler_ground.*_l$", "l_spoiler_key"), (r"^r_spoiler_key$|^ngx_right_spoiler_\d+$|^spoiler_ground.*_r$", "r_spoiler_key"),
         (r"^l_aileron_percent_key$|^Aileron_Left$", "l_aileron_percent_key"), (r"^r_aileron_percent_key$|^Aileron_Right$", "r_aileron_percent_key"),
         (r"^rudder(_percent)?_key$", "rudder_percent_key"), (r"^([lr]_)?elevator(_percent)?_key$", "elevator_percent_key"),
         (r"^N1_\d_(anim|still)$", "N1_anim"), (r"^prop\d_anim$", "helice_anim")]
# y las luces: [qué dice el nombre, cómo se llama aquí]. {} es el lado: Left/Right según de qué lado quede
LUCES = [(r"nav.*tail|trailing_nav|tail.*nav", "NavigationTail{}"), (r"strobe.*tail|tail.*strobe", "StrobeTail"), (r"beacon.*(top|upper)|(top|upper).*beacon", "BeaconTop"),
         (r"beacon.*(belly|lower)|(belly|lower).*beacon", "BeaconBelly"), (r"nav.*(red|left|green|right|wing)|position_(left|right)", "Navigation*Point"),
         (r"strobe", "StrobeWing{}OuterPoint"), (r"logo", "Logo{}"), (r"landing|_ll_(wing|left|right)", "Landing{}"), (r"turn_?off", "RunwayTurnOff{}"),
         (r"taxi|take_?off|nose_gear|cgear", "Taxi_L"), (r"wing_inspection|wing_?(left|right)|^LIGHT_(ASOBO_)?WING|engine_?(left|right)", "Wing{}")]


def como(nombre, tabla):
    return next((a for p, a in tabla if re.search(p, nombre or "", re.I)), None)


def luces_de(M):
    """Las luces del modelo con los nombres que entiende la página. La primera de cada una manda; `_POS` y `Point` son más exactas."""
    r = {}
    for i, n in enumerate(M.N):
        nom = n.get("name", "")
        if not nom.upper().startswith("LIGHT"):
            continue
        q = como(re.sub(r"ASOBO_|VCOL_", "", nom, flags=re.I), LUCES)
        if not q:
            continue
        p = [round(float(x), 3) for x in M.hasta(i)[:3, 3]]
        izq = p[0] > 0
        q = q.replace("*", "Red" if izq else "Green").replace("{}", "Left" if izq else "Right")
        if q not in r or re.search(r"pos$|point$", nom, re.I):
            r[q] = p
    return r


def luces_a_ojo(r, po):
    """Las que el modelo no trae (el 777 no trae ninguna): salen de la forma del avión."""
    ala, cola = po[np.argmax(po[:, 0])], po[np.argmin(po[:, 2])]
    medio = po[(abs(po[:, 0]) < .6) & (abs(po[:, 2] - ala[2] * .4) < 1.5)]
    alto, bajo = float(medio[:, 1].max()), float(medio[:, 1].min())
    proa, ancho = float(po[:, 2].max()), float(ala[0])
    x, y, z = [float(v) for v in ala]
    dudas = {"NavigationRedPoint": [x, y, z], "NavigationGreenPoint": [-x, y, z], "StrobeWingLeftOuterPoint": [x, y, z - .15], "StrobeWingRightOuterPoint": [-x, y, z - .15],
             "NavigationTailLeft": [float(v) for v in cola], "StrobeTail": [float(v) for v in cola], "BeaconTop": [0, alto + .1, z * .4], "BeaconBelly": [0, bajo - .1, z * .4],
             "LandingLeft": [ancho * .11, bajo * .15, proa * .1], "LandingRight": [-ancho * .11, bajo * .15, proa * .1], "Taxi_L": [0, bajo - .9, proa * .78],
             "WingLeft": [ancho * .09, 0, proa * .4], "WingRight": [-ancho * .09, 0, proa * .4]}
    faltan = [k for k in dudas if k not in r]
    r.update({k: [round(v, 3) for v in dudas[k]] for k in faltan})
    return faltan


def motores_de(modelos):
    """Dónde va cada motor: el centro de lo que gira. De ahí salen las estelas."""
    r = []
    for M in modelos:
        for a in M.g.get("animations", []):
            if re.search(r"^N[12]_\d|^prop\d", a.get("name") or "", re.I):
                for c in a["channels"]:
                    p = M.hasta(c["target"]["node"])[:3, 3]
                    if abs(p[0]) > 2 and all(abs(p[0] - q[0]) > 1.5 for q in r):
                        r.append([round(float(x), 2) for x in p])
    return sorted(r)


def carpetas_de(pintura):
    """La livery y, detrás, las carpetas que nombra su texture.CFG, en el orden del juego. El juego junta todos los paquetes en uno solo."""
    r, cola = [], [pintura]
    while cola:
        c = cola.pop(0)
        todas = [c] if c == pintura else []
        virtual = os.path.normpath(c.split(os.sep, 1)[1]) if os.sep in c else c
        if c != pintura:
            for b in BASES:
                todas += [os.path.join(b, q, virtual) for q in sorted(os.listdir(b)) if os.path.isdir(os.path.join(b, q, virtual))] if os.path.isdir(b) else []
        else:
            todas = [donde(c)]
        for t in todas:
            if any(os.path.normcase(t) == os.path.normcase(x) for x in r):
                continue
            r.append(t)
            cfg = next((os.path.join(t, f) for f in os.listdir(t) if f.lower() == "texture.cfg"), None)
            if cfg and c == pintura:
                with open(cfg, encoding="utf-8", errors="ignore") as f:
                    for x in re.findall(r"^\s*fallback\.\d+\s*=\s*([^;\r\n]+?)\s*(?://.*)?$", f.read(), re.M):
                        v = os.path.normpath(os.path.join(virtual, x.strip()))
                        if not re.search(r"GroundVehicles|Gauges|AS1000", v, re.I) and not v.startswith(".."):
                            cola.append("x" + os.sep + v)
    return r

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
        else:                            # sin comprimir: Pillow la lee píxel por píxel (un minuto por textura del ATR)
            bits, *mascaras = struct.unpack("<5I", d[88:108])
            if bits == 32 and sorted(mascaras[:3]) == [0xFF, 0xFF00, 0xFF0000]:
                while max(ancho, alto) > lado and copias > 1:
                    largo += ancho * alto * 4
                    ancho, alto, copias = max(1, ancho // 2), max(1, alto // 2), copias - 1
                p = np.frombuffer(bytes(d[largo:largo + ancho * alto * 4]), "u1").reshape(alto, ancho, 4)
                p = np.ascontiguousarray(p[..., [0, 1, 2, 3] if mascaras[0] == 0xFF else [2, 1, 0, 3]])
                im = Image.fromarray(p, "RGBA") if mascaras[3] else Image.fromarray(np.ascontiguousarray(p[..., :3]), "RGB")
                return im.resize((min(lado, ancho), min(lado, alto)), Image.LANCZOS) if max(ancho, alto) > lado else im
        im = Image.open(io.BytesIO(bytes(d)))
        im.load()
        return im if max(im.size) <= lado else im.resize((lado, max(1, im.height * lado // im.width)), Image.LANCZOS)
    print("   falta", nombre)
    return None


def simplificar(po, no, uv, tri, celda):
    """Junta los vértices que caen en la misma celda y bota los triángulos que se aplastan.
    El punto queda uno solo, pero cada pedazo de la pintura conserva el suyo: juntarlos sin mirar la pintura le ponía al casco
    alrededor de cada ventana el dibujo del marco, y el letrero del A320 de Avianca salía cortado en cada ventana (2027-01-01)."""
    def medias(de, a):
        n = np.bincount(de)
        return np.stack([np.bincount(de, a[:, i]) for i in range(a.shape[1])], 1) / n[:, None]
    _, sitio = np.unique(np.round(po / celda).astype(np.int64), axis=0, return_inverse=True)
    sitio = sitio.ravel()
    k = np.c_[sitio, np.round(no * 1.2).astype(np.int64), np.round(uv * 60).astype(np.int64)]
    _, primero, cual = np.unique(k, axis=0, return_index=True, return_inverse=True)
    cual = cual.ravel()
    s = sitio[tri]
    t = cual[tri][(s[:, 0] != s[:, 1]) & (s[:, 1] != s[:, 2]) & (s[:, 0] != s[:, 2])]
    n = medias(cual, no)
    return medias(sitio, po)[sitio[primero]], n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9), medias(cual, uv).astype("<f4"), t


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


@functools.lru_cache(None)
def motor(ruta):
    """La mezcla de afuera de ese motor: dos aviones pueden llevar el mismo."""
    return sonidos_avion.mezclas(donde(ruta))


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


def sonar(nombre, sonido):
    """Los .wav de un avión: la mezcla de afuera de su motor y el aire. El ATR lleva grabaciones escogidas a mano."""
    if not isinstance(sonido, str):
        return sueltas(nombre, *sonido)
    r = sueltas(nombre, AIRE[0], {"aire": AIRE[1]})
    for que, x in motor(sonido).items():
        r[que] = "%s-%s.wav" % (nombre, que)
        sonidos_avion.guardar(os.path.join(SALIDA, r[que]), x)
    for f in os.listdir(SALIDA):                         # las de antes, que ya nadie pide
        if re.fullmatch(re.escape(nombre) + r"-(lejos|trueno|rugido|soplido)\.wav", f):
            os.remove(os.path.join(SALIDA, f))
    return r


def sueltas(nombre, ruta, cuales):
    """Un .wav por grabación, de 11 s como mucho, que se repite sin que se note la costura y todas al mismo volumen."""
    r, leidos = {}, {}

    def una(ruta, cual):
        if isinstance(cual, tuple):
            return una(*cual)
        if isinstance(cual, list):                      # dos motores distintos a la vez, cada uno más de su lado
            (hz, a), (_, b) = (una(ruta, k) for k in cual)
            n = min(len(a), len(b))
            return hz, a[:n] * [.8, .45] + b[:n] * [.45, .8]
        if isinstance(cual, str):
            with wave.open(os.path.join(donde(ruta), cual)) as w:
                hz, canales, ancho, d = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())
            x = (np.frombuffer(d, "u1") / 128 - 1 if ancho == 1 else np.frombuffer(d, "<i2") / 32768).reshape(-1, canales)
            return hz, np.repeat(x, 2, 1) if canales == 1 else x[:, :2]
        if ruta not in leidos:
            leidos[ruta] = grabaciones(donde(ruta))
        if cual not in leidos[ruta]:                    # las comprimidas
            return sonidos_avion.HZ, sonidos_avion.abrir(sonidos_avion.leer(donde(ruta))[0][cual])
        return leidos[ruta][cual]

    for que, cual in cuales.items():
        hz, x = una(ruta, cual)
        x = x - x.mean(0)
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


def oscuro(G, puntos, tri, mira):
    """Una pared negra adentro del avión. Va con las dos caras dibujadas: la página no pinta el revés de nada.
    `mira`: hacia dónde da. De canto hasta lo negro brilla, así que tiene que ser la de verdad."""
    if not any(m["name"] == "cortina" for m in G.j["materials"]):
        G.j["materials"].append({"name": "cortina", "pbrMetallicRoughness": {"baseColorFactor": [.012, .014, .018, 1], "metallicFactor": 0, "roughnessFactor": 1}})
    mat = next(i for i, m in enumerate(G.j["materials"]) if m["name"] == "cortina")
    po, tri, n = np.array(puntos, "<f4"), np.array(tri, "<u4"), len(puntos)
    G.j["meshes"].append({"primitives": [{"material": mat, "indices": G.dato(np.concatenate([tri, tri[:, ::-1]]).ravel(), "SCALAR"), "attributes": {
        "POSITION": G.dato(po, "VEC3", True), "NORMAL": G.dato(np.tile(np.array([mira], "<f4"), (n, 1)), "VEC3"), "TEXCOORD_0": G.dato(np.zeros((n, 2), "<f4"), "VEC2")}}]})
    G.j["scenes"][0]["nodes"].append(len(G.j["nodes"]))
    G.j["nodes"].append({"name": "cortina", "mesh": len(G.j["meshes"]) - 1})


def tapar(G, todo, cual):
    """Sin nada adentro, por las ventanas se veía el paisaje del otro lado. En la cabina de pasajeros, una pared a lo largo (`cortina`);
    en la de pilotos, para todos, otra que sigue la curva del techo y un mamparo atrás, que es el que se ve de frente."""
    if "cortina" in cual:
        z0, z1, y0, y1 = cual["cortina"]
        oscuro(G, [[0, y0, z0], [0, y0, z1], [0, y1, z1], [0, y1, z0]], [[0, 1, 2], [0, 2, 3]], [1, 0, 0])
    medio = todo[abs(todo[:, 0]) < .3]
    punta = medio[medio[:, 2].argmax()]
    z = punta[2] - np.arange(.6, 9.2, .4)
    franja = [medio[(medio[:, 2] > q) & (medio[:, 2] < q + .7)][:, 1] for q in z]          # lo de adelante, que es más bajo: así nunca se asoma por el parabrisas
    techo = np.interp(-z, [-q for q, f in zip(z, franja) if len(f)], [f.max() for f in franja if len(f)])
    techo = np.minimum.accumulate(techo[::-1])[::-1] - .3          # hacia la nariz el techo solo baja: así una antena no cuenta
    atras = next(i for i in range(len(z)) if techo[i] > techo[-1] - .2)
    atras = min(len(z) - 1, atras + 1)
    sirve = [i for i in range(atras + 1) if techo[i] > punta[1] + .1]
    p = [q for i in sirve for q in ([0, punta[1], z[i]], [0, techo[i], z[i]])]
    oscuro(G, p, [t for k in range(0, len(p) - 2, 2) for t in ([k, k + 1, k + 2], [k + 1, k + 3, k + 2])], [1, 0, 0])
    aro = todo[(abs(todo[:, 2] - z[atras]) < .5) & (abs(todo[:, 0]) < 4)]
    ancho, piso = abs(aro[:, 0]).max() - .2, aro[:, 1].min() + .3
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    oscuro(G, [[np.cos(a) * ancho, (techo[atras] + piso) / 2 + np.sin(a) * (techo[atras] - piso) / 2, z[atras]] for a in ang], [[0, k, k + 1] for k in range(1, 23)], [0, 0, 1])
    print("   cabina tapada: punta %.1f, mamparo %.1f m atrás, ancho %.1f, de %.1f a %.1f" % (punta[2], punta[2] - z[atras], ancho, piso, techo[atras]))


def sacar(nombre, cual):
    print(nombre)
    modelos = [Modelo(donde(m)) for m in (cual["modelo"] if isinstance(cual["modelo"], list) else [cual["modelo"]])]
    carpetas = [donde(t) for t in cual["texturas"]] if "texturas" in cual else carpetas_de(cual["pintura"])
    G, tex, casco, luces, cuenta, total = Glb(), {}, [], {}, {}, 0
    for M in modelos:
        total += un_modelo(M, cual, G, tex, carpetas, casco, cuenta)
        luces.update(luces_de(M) if "pintura" in cual else {
            n["name"].replace("LIGHT_ASOBO_", ""): [round(float(x), 3) for x in M.hasta(i)[:3, 3]] for i, n in enumerate(M.N) if re.match("LIGHT_ASOBO|FX_", n.get("name", ""))})
    todo = np.concatenate(casco)
    tapar(G, todo, cual)
    faltan = luces_a_ojo(luces, todo) if "pintura" in cual else []
    motores = motores_de(modelos)
    if faltan:
        print("   luces puestas a ojo:", ", ".join(faltan))
    os.makedirs(SALIDA, exist_ok=True)
    G.guardar(os.path.join(SALIDA, nombre + ".glb"))
    with open(os.path.join(SALIDA, nombre + ".json"), "w", encoding="utf-8") as f:
        json.dump({"luces": luces, "motores": motores, "sonidos": sonar(nombre, cual["sonido"]) if cual.get("sonido") else {}, "caja": [todo.min(0).round(2).tolist(), todo.max(0).round(2).tolist()]}, f, indent=1)
    print("   %d triángulos, %d materiales, %.1f MB" % (total, len(G.j["materials"]), os.path.getsize(os.path.join(SALIDA, nombre + ".glb")) / 1e6))
    print("   lo más pesado:", ", ".join("%s %d" % (k, v) for k, v in sorted(cuenta.items(), key=lambda x: -x[1])[:14]))
    print("   caja", todo.min(0).round(1), todo.max(0).round(1))


def numeros(v):
    return v if v.dtype.kind == "f" else np.maximum(v / float(np.iinfo(v.dtype).max), -1)


def mueve_algo(M, q, destino):
    v, n = numeros(M.leer(q["output"])).astype(float), M.N[destino["node"]]
    ya = np.array(n.get(destino["path"], {"rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}.get(destino["path"], [0, 0, 0])), float)
    if destino["path"] == "rotation":
        return bool((1 - abs(v @ ya)).max() > 1e-6)
    return bool(abs(v - ya).max() > 1e-3)


def repartir(M, huesos, vivos, jo, pe, po, no, uv, tri):
    """Una pieza de varios huesos, partida entre los que se mueven (y el casco): así el flap baja aunque el ala no se doble."""
    fuerte = jo[np.arange(len(jo)), pe.argmax(1)]
    duenos = []
    for h in huesos:
        while h is not None and h not in vivos:
            h = M.padre.get(h)
        duenos.append(-1 if h is None else h)
    # El motor del A330 apunta a un hueso más de los que hay: eso es «a ninguno», o sea pegado al casco
    de = np.array(duenos + [-1])[np.minimum(fuerte, len(duenos))][tri]
    de = np.where(de[:, 1] == de[:, 2], de[:, 1], de[:, 0])
    r = []
    for d in np.unique(de):
        usa, t = np.unique(tri[de == d], return_inverse=True)
        q, w = po[usa], no[usa]
        if d >= 0:
            m = np.linalg.inv(M.hasta(int(d)))
            q, w = q @ m[:3, :3].T + m[:3, 3], w @ np.linalg.inv(m[:3, :3])
            w /= np.maximum(np.linalg.norm(w, axis=1, keepdims=True), 1e-9)
        r.append((int(d) if d >= 0 else None, q, w, uv[usa], t.reshape(-1, 3)))
    return r


def un_modelo(M, cual, G, tex, carpetas, casco, cuenta):
    quita, sobra = cual.get("quita", SOBRA), cual.get("sobra", r"PLOTS|COCKPIT|INTERIOR|_VC_|CABIN_SEAT|COLLISION|PASSENGER(?!_?DOOR)|PILOT|PROTECT_WHEEL")
    g, N = M.g, M.N
    anim = [(a, a["name"] if "mueve" in cual else como(a.get("name"), MUEVE)) for a in g.get("animations", []) if (re.search(cual["mueve"], a.get("name") or "") if "mueve" in cual else como(a.get("name"), MUEVE))]
    # Un canal que no se mueve (los 22 huesos del ala del A330 vienen dentro de los slats) no cuenta: partiría el ala por nada
    anim = [(a, k, [(a["samplers"][c["sampler"]], c["target"]) for c in a["channels"] if mueve_algo(M, a["samplers"][c["sampler"]], c["target"])]) for a, k in anim]
    movidos = {d["node"] for _, _, l in anim for _, d in l}
    tren = {d["node"] for _, k, l in anim if "gear" in k for _, d in l}
    # Se guardan los nudos que se mueven y los que los cargan; todo lo demás se junta en una sola pieza por material
    vivos = set()
    for i in movidos:
        while i is not None:
            vivos.add(i)
            i = M.padre.get(i)
    grupos = {}
    for ni, n in enumerate(N):
        if n.get("mesh") is None or re.search(quita, n.get("name", ""), re.I):
            continue
        varios = "skin" in n and len(g["skins"][n["skin"]]["joints"]) > 1
        if varios:
            # Las piezas con varios huesos (alas que se doblan, flaps) vienen puestas en el marco del PADRE del primer hueso, no en
            # el suyo: con la cuenta normal del formato los flaps del A320 y la cola del 737 salían a diez metros del avión
            huesos = g["skins"][n["skin"]]["joints"]
            hueso, pega = None, M.hasta(M.padre[huesos[0]]) if M.padre.get(huesos[0]) is not None else np.eye(4)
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
            ini = e.get("StartIndex") or 0
            ix = ix[ini:ini + (e.get("PrimitiveCount") or len(ix) // 3) * 3] + (e.get("BaseVertexIndex") or 0)
            if not len(ix) or re.search(sobra, g["materials"][p["material"]]["name"], re.I) or ("pintura" in cual and re.search("frost|rain|_wet", n.get("name", "") + g["materials"][p["material"]]["name"], re.I)):
                continue
            usa, ix = np.unique(ix, return_inverse=True)
            po = M.leer(at["POSITION"])[usa, :3].astype(float)
            no = M.leer(at["NORMAL"])[usa, :3].astype(float)
            uv = M.leer(at["TEXCOORD_0"])[usa]
            uv = (uv.view("<f2") if uv.dtype.itemsize == 2 else uv).astype("<f4")
            po = po @ m[:3, :3].T + m[:3, 3]
            no = no @ np.linalg.inv(m[:3, :3])
            no /= np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-9)
            tri = ix.reshape(-1, 3)
            if np.linalg.det(m[:3, :3]) > 0:
                tri = tri[:, ::-1]                      # los triángulos de MSFS giran al revés
            partes = [(dueno, po, no, uv, tri)]
            if varios:
                partes = repartir(M, huesos, vivos, M.leer(at["JOINTS_0"])[usa].astype(int), M.leer(at["WEIGHTS_0"])[usa], po, no, uv, tri)
            for de, po, no, uv, tri in partes:
                if "bulto" in cual:
                    if re.search(cual["bulto"][0], n.get("name", "")):
                        po, no, uv, tri = simplificar(po, no, uv, tri, cual["bulto"][1])
                elif len(tri) > 400:          # lo que tiene más detalle del que se alcanza a ver: triángulos de un par de centímetros
                    lados = np.linalg.norm(po[tri[:, 0]] - po[tri[:, 1]], axis=1)
                    if np.median(lados) < .09 * cual.get("grueso", 1):
                        po, no, uv, tri = simplificar(po, no, uv, tri, cual.get("grueso", 1) * (.03 if re.search("wheel|tire|tyre|gear|strut|brake|blade|fan", n.get("name", "") + g["materials"][p["material"]]["name"], re.I) else .02))
                if os.environ.get("LEJOS"):
                    t = M.hasta(de) if de is not None else np.eye(4)
                    w = po @ t[:3, :3].T + t[:3, 3]
                    print("   LEJOS " + "  ".join("%6.2f a %6.2f" % q for q in zip(w.min(0), w.max(0))), len(tri), n.get("name"), "|", g["materials"][p["material"]]["name"], "| huesos" if varios else "")
                cuenta[n.get("name", "")] = cuenta.get(n.get("name", ""), 0) + len(tri)
                grupos.setdefault((de, p["material"]), []).append((po, no, uv, tri))
    mats = {}

    def textura(nom, lado, arregla=None):
        if not nom:
            return None
        if nom not in tex:
            im = abrir_dds(carpetas, nom, lado)
            tex[nom] = None if im is None else G.textura(arregla(im) if arregla else im)
        return tex[nom]

    def calada(nom):
        im = abrir_dds(carpetas, nom, 64) if nom else None
        return im is not None and "A" in im.mode and im.getchannel("A").getextrema()[0] < 30

    def material(i):
        if i in mats:
            return mats[i]
        m = g["materials"][i]
        b = m.get("pbrMetallicRoughness", {})
        nom = M.imagen(b.get("baseColorTexture"))
        q = {"baseColorFactor": b.get("baseColorFactor", [1, 1, 1, 1]), "metallicFactor": b.get("metallicFactor", 1), "roughnessFactor": b.get("roughnessFactor", 1)}
        t = textura(nom, 2048 if nom and re.search(cual.get("grandes", r"FUSE|LIVERY|FRONT|MID_|REAR|TAIL|WING|ENGINE|EXT|BODY|_0[1-6]_|AIRFRAME"), nom, re.I) else 1024)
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
        elif re.search("decal|hublot", m["name"], re.I) and calada(nom):
            r["alphaMode"] = "MASK"                     # calcomanías con fondo transparente que no lo avisan: las ventanas del 747 salían con un cuadro blanco sobre el azul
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
    # Lo que se mueve junto (las tres tajadas de un flap, las dos puertas del tren) queda en una sola animación, de 0 a 1
    for nom_a in dict.fromkeys(k for _, k, l in anim if l):
        s, ca = [], []
        for _, k, l in anim:
            if k != nom_a or not l:
                continue
            todos = [M.leer(q["input"]) for q, _ in l]
            a0, a1 = min(float(t.min()) for t in todos), max(float(t.max()) for t in todos)
            for (q, d), t in zip(l, todos):
                if any(x["target"] == {"node": nuevo[d["node"]], "path": d["path"]} for x in ca):
                    continue
                v = numeros(M.leer(q["output"])).astype("<f4")
                s.append({"input": G.dato(((t - a0) / max(a1 - a0, 1e-6)).astype("<f4"), "SCALAR", True), "output": G.dato(v, "VEC4" if d["path"] == "rotation" else "VEC3"),
                          "interpolation": q.get("interpolation", "LINEAR")})
                ca.append({"sampler": len(s) - 1, "target": {"node": nuevo[d["node"]], "path": d["path"]}})
        G.j["animations"].append({"name": nom_a, "samplers": s, "channels": ca})
    for (d, _), l in grupos.items():
        q = d
        while q is not None and q not in tren:
            q = M.padre.get(q)
        if q is None:                                   # todo menos el tren: abajo estorba para medir la panza
            m = np.eye(4) if d is None else M.hasta(d)
            casco += [x[0] @ m[:3, :3].T + m[:3, 3] for x in l]
    return total


if __name__ == "__main__":
    solo = "--sonido" in sys.argv                       # --sonido: rehace nada más las grabaciones de los que ya están sacados
    for n in [a for a in sys.argv[1:] if a[:2] != "--"] or AVIONES:
        try:
            if solo:
                ruta = os.path.join(SALIDA, n + ".json")
                if os.path.exists(ruta) and AVIONES[n].get("sonido"):
                    with open(ruta, encoding="utf-8") as f:
                        ficha = json.load(f)
                    ficha["sonidos"] = sonar(n, AVIONES[n]["sonido"])
                    with open(ruta, "w", encoding="utf-8") as f:
                        json.dump(ficha, f, indent=1)
                    print(n, "sonidos listos")
                continue
            sacar(n, AVIONES[n])
        except SystemExit as e:          # ese addon no está en este PC: se sigue con los demás
            print(n, "->", e)
    lista = []
    for n, a in AVIONES.items():
        if os.path.exists(os.path.join(SALIDA, n + ".glb")):
            lista.append({"id": n, "titulo": a.get("titulo", n), "aerolinea": a.get("aerolinea", "")})
    with open(os.path.join(SALIDA, "aviones.json"), "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=1)
