"""El motor de cada avión como suena por fuera en el juego, sacado del paquete de sonidos (.pck) de su propio addon. Solo lee.

Un avión no trae «el sonido del motor»: trae decenas de grabaciones y, para cada una, las curvas que dicen a qué potencia suena, qué tan
duro, qué tan aguda y hasta cuántos metros se oye. Aquí se leen esas curvas y se arma la misma mezcla del juego en dos momentos
(aproximando y despegando), separada en lo que sale por delante (el ventilador) y por detrás (el chorro).

- Hasta el 2027-01-01 se escogían a mano entre las pocas que venían sin comprimir, y varias resultaron ser de ADENTRO de la cabina (las
  dos graves del A320 se oyen a 15 m, la del 777 a 30). Por eso todos sonaban parecido y apagado. El alcance (`lejos`) las separa.
- Casi todas vienen en Vorbis de Wwise, que Python no abre: lo hace vgmstream (gratis, vgmstream.org), que va en data/vgmstream/.
- Los nombres de los eventos del sound.xml no casan con los números del paquete; los de las variables del juego (SIMVAR_...) sí."""
import os
import re
import struct
import subprocess
import tempfile
import wave

import numpy as np

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VGM = os.path.join(AQUI, "data", "vgmstream", "vgmstream-cli.exe")
HZ = 44100
# En qué momento se arma cada mezcla. N1 y N2 en porcentaje, las vueltas de 0 a 1, el empuje en libras y la velocidad en nudos
BAJA = {"TURB_ENG_N1": 50, "TURB_ENG_N2": 76, "GENERAL_ENG_PCT_MAX_RPM": .6, "TURB_ENG_JET_THRUST": 12000, "AIRSPEED_TRUE": 140,
        "GENERAL_ENG_COMBUSTION_SOUND_PERCENT": 1, "TURB_ENG_REVERSE_NOZZLE_PERCENT": 0, "PLANE_ALTITUDE": 1000}
ALTA = dict(BAJA, TURB_ENG_N1=92, TURB_ENG_N2=97, GENERAL_ENG_PCT_MAX_RPM=.95, TURB_ENG_JET_THRUST=50000, AIRSPEED_TRUE=155)
# El ATR: lo que suena es la hélice, que da 970 vueltas por minuto aproximando y 1.200 despegando (seis palas: 97 y 120 golpes por segundo).
# Los valores caen justo donde cada grabación suena sola, así ninguna hay que estirarla
HELICE_BAJA = dict(BAJA, TURB_ENG_N1=70, TURB_ENG_N2=80, GENERAL_ENG_PCT_MAX_RPM=.82, PROP_RPM=970, PROP_BETA=.35, TURB_ENG_MAX_TORQUE_PERCENT=.3)
HELICE_ALTA = dict(HELICE_BAJA, TURB_ENG_N1=100, TURB_ENG_N2=98.3, GENERAL_ENG_PCT_MAX_RPM=1, PROP_RPM=1200, TURB_ENG_MAX_TORQUE_PERCENT=.95)
PALAS = 6
DE_MOTOR = {"TURB_ENG_N1", "TURB_ENG_N2", "GENERAL_ENG_PCT_MAX_RPM", "TURB_ENG_JET_THRUST", "PROP_RPM"}
AFUERA = 1000                                           # metros: lo que se oye a menos de esto es de cabina o de estar al lado
SONIDO, MEZCLA, ALCANCE, PAPAS = 2, 9, 14, (5, 6, 7, 9)


def hash_wwise(s):
    h = 2166136261
    for c in s.lower().encode():
        h = ((h * 16777619) & 0xffffffff) ^ c
    return h


def variables(momento):
    return {struct.pack("<I", hash_wwise("SIMVAR_" + v)): v for v in momento}


VARIABLES = variables(BAJA)


def leer(ruta):
    """({número: grabación}, {número: (clase, cuerpo)}) de un .pck."""
    with open(ruta, "rb") as f:
        d = f.read()
    grab, obj, q = {}, {}, d.find(b"BKHD")
    while q >= 0:
        p, indice = q, None
        while p + 8 <= len(d):
            marca, n = d[p:p + 4], struct.unpack("<I", d[p + 4:p + 8])[0]
            if not re.fullmatch(rb"[A-Z]{4}", marca) or p + 8 + n > len(d) or (marca == b"BKHD" and p != q):
                break
            c = p + 8
            if marca == b"DIDX":
                indice = (c, n)
            elif marca == b"DATA" and indice:
                for k in range(indice[0], sum(indice), 12):
                    num, a, largo = struct.unpack("<III", d[k:k + 12])
                    grab[num] = d[c + a:c + a + largo]
            elif marca == b"HIRC":
                x = c + 4
                for _ in range(struct.unpack("<I", d[c:c + 4])[0]):
                    clase, largo, num = struct.unpack("<BII", d[x:x + 9])
                    obj[num] = (clase, d[x + 9:x + 5 + largo])
                    x += 5 + largo
            p = c + n
        q = d.find(b"BKHD", q + 4)
    a, b = struct.unpack("<II", d[12:20])               # las grabaciones largas van sueltas, fuera de los bancos
    s = 28 + a + b
    for k in range(struct.unpack("<I", d[s:s + 4])[0]):
        num, bloque, largo, donde, _ = struct.unpack("<IIIII", d[s + 4 + k * 20:s + 24 + k * 20])
        w = d[bloque * donde:bloque * donde + largo]
        if w[:4] == b"RIFF":
            grab[num] = w
    return grab, obj


def puntos(b, k, n):
    """Una curva: n puntos (x, y, forma), o None si ahí no hay una."""
    if not 2 <= n < 24 or k + 12 * n > len(b):
        return None
    q = [struct.unpack("<ffI", b[k + 12 * j:k + 12 + 12 * j]) for j in range(n)]
    if any(q[j][0] > q[j + 1][0] for j in range(n - 1)) or any(f > 9 or abs(x) > 1e6 or abs(y) > 1e5 for x, y, f in q):
        return None
    return [(x, y) for x, y, _ in q]


def curvas(b, cuales=VARIABLES):
    """[(variable, qué mueve, curva)]: 0 el volumen, 2 el tono (centésimas de semitono), 3 y 4 los filtros."""
    r = []
    for h, v in cuales.items():
        k = b.find(h)
        while k >= 0:
            for s in range(8, 16):
                q = k + s + 2 <= len(b) and puntos(b, k + s + 2, struct.unpack("<H", b[k + s:k + s + 2])[0])
                if q:
                    r.append((v, b[k + 6], q))
                    break
            k = b.find(h, k + 1)
    return r


def cruce(b, hijo, cuales=VARIABLES):
    """En una mezcla de varias grabaciones, a qué potencia entra y sale esta: [(variable, curva)]."""
    z, r = struct.pack("<I", hijo), []
    k = b.find(z)
    while k >= 0:
        q = k + 8 <= len(b) and puntos(b, k + 8, struct.unpack("<I", b[k + 4:k + 8])[0])
        if q and all(-1 <= y <= 1.01 for _, y in q):
            donde, v = max((b.rfind(h, 0, k), v) for h, v in cuales.items())
            if donde >= 0:
                r.append((v, q))
        k = b.find(z, k + 1)
    return r


def alcance(b):
    """Hasta cuántos metros se oye."""
    m, k = 0, 0
    while k + 3 < len(b):
        n = struct.unpack("<H", b[k + 1:k + 3])[0]
        q = b[k] <= 4 and puntos(b, k + 3, n)
        if q and q[0][0] == 0:
            m = max(m, q[-1][0])
            k += 3 + 12 * n
        else:
            k += 1
    return m


def cabeza(clase, b, obj):
    """(quién lo contiene, {propiedad: valor de fábrica})."""
    o = 14 if clase == SONIDO else 0
    q = o + 2 + (1 + 7 * b[o + 1] if b[o + 1] else 0)
    for p in (q + 1, q, q + 2, q + 3):
        if p + 10 > len(b):
            break
        papa, n = struct.unpack("<I", b[p + 4:p + 8])[0], b[p + 9]
        if (papa == 0 or obj.get(papa, (0,))[0] in PAPAS) and n <= 12 and p + 10 + 5 * n <= len(b):
            return papa, dict(zip(b[p + 10:p + 10 + n], struct.unpack("<%df" % n, b[p + 10 + n:p + 10 + 5 * n])))
    return 0, {}


def en(curva, x):
    return float(np.interp(x, *zip(*curva)))


def receta(obj, momento):
    """Qué grabaciones del motor suenan por fuera en ese momento: [(número, fuerza, tono, paso bajo, paso alto, si es de la hélice)]."""
    cuales = variables(momento)
    lejos = {struct.pack("<I", i): alcance(b) for i, (c, b) in obj.items() if c == ALCANCE}
    r, ya = [], {}
    for num, (clase, b) in obj.items():
        if clase != SONIDO:
            continue
        fuerza, p, metros, de, x, hijo, pasos = 1, {2: 0, 3: 0, 4: 0}, None, set(), num, None, 0
        while x in obj and pasos < 15:
            c, cuerpo = obj[x]
            if x not in ya:                             # las mezclas de arriba se repiten cientos de veces
                ya[x] = cabeza(c, cuerpo, obj) + (curvas(cuerpo, cuales),)
            papa, fijo, suyas = ya[x]
            fuerza *= 10 ** (fijo.get(0, 0) / 20)
            for k in p:
                p[k] += fijo.get(k, 0)
            for v, que, curva in suyas:
                y = en(curva, momento[v])
                de.add(v)
                if que == 0:                            # el volumen va de -1 (nada) a 0 (como está) y de ahí para arriba
                    fuerza *= max(0, 1 + y) if y <= 0 else 1 / max(.05, 1 - y)
                elif que in p:
                    p[que] += y
            for v, curva in cruce(cuerpo, hijo, cuales) if c == MEZCLA and hijo else ():
                fuerza *= max(0, en(curva, momento[v]))
                de.add(v)
            if metros is None:
                metros = next((m for h, m in lejos.items() if h in cuerpo), None)
            x, hijo, pasos = papa, x, pasos + 1
        if de & DE_MOTOR and (metros or 0) >= AFUERA and fuerza > .01:
            r.append((struct.unpack("<I", b[5:9])[0], fuerza, p[2], max(0, min(100, p[3])), max(0, min(100, p[4])), "PROP_RPM" in de))
    tope = max((f for _, f, *_ in r), default=0)
    return sorted((x for x in r if x[1] > tope * .04), key=lambda x: (-x[1], x[2], x[0]))


def abrir(wem):
    """Una grabación en estéreo, de -1 a 1, a 44.100."""
    with tempfile.TemporaryDirectory() as t:
        a, b = os.path.join(t, "a.wem"), os.path.join(t, "b.wav")
        with open(a, "wb") as f:
            f.write(wem)
        subprocess.run([VGM, "-i", "-o", b, a], check=True, capture_output=True)
        with open(b, "rb") as f:
            d = f.read()
    j, q = d.find(b"fmt "), d.find(b"data")
    tipo, canales, hz = struct.unpack("<HHI", d[j + 8:j + 16])
    bits = struct.unpack("<H", d[j + 22:j + 24])[0]
    n = struct.unpack("<I", d[q + 4:q + 8])[0]
    x = np.frombuffer(d[q + 8:q + 8 + n], "<f4" if bits == 32 else "<i2").astype(float) / (1 if bits == 32 else 32768)
    x = x[:len(x) // canales * canales].reshape(-1, canales)[:hz * 12, :2]          # las hay de un minuto: con esto sobra
    if hz != HZ:
        x = correr(x, hz / HZ)
    return x


def correr(x, k):
    """La misma grabación k veces más rápida (más aguda). Se estira por cuatro antes, para que no salgan pitos que no son."""
    n = len(x)
    F = np.fft.rfft(x, axis=0)
    if k > 1:
        F[int(len(F) / k):] = 0
    G = np.zeros((n * 2 + 1, x.shape[1]), complex)
    G[:len(F)] = F
    fino, t = np.fft.irfft(G, n * 4, axis=0) * 4, np.arange(int((n - 2) / k)) * k * 4
    return np.stack([np.interp(t, np.arange(n * 4), fino[:, c]) for c in range(x.shape[1])], 1)


def repetir(x, n):
    """La misma grabación hasta completar n muestras, fundida donde se junta."""
    m = min(len(x) // 4, HZ // 2)
    k = np.sqrt(np.linspace(0, 1, m))[:, None]
    r = x
    while len(r) < n:
        r = np.concatenate([r[:-m], r[-m:] * k[::-1] + x[:m] * k, x[m:]])
    return r[:n]


def afinar(x, nota):
    """Cuánto hay que correr una grabación de hélice para que sus palas den exactamente esa nota. Cada motor se grabó con sus vueltas."""
    n = 1 << 20
    P = np.abs(np.fft.rfft(x.mean(1)[:n] * np.hanning(min(n, len(x))), n))
    f = np.fft.rfftfreq(n, 1 / HZ)
    k = (f > nota * .94) & (f < nota * 1.06)
    return nota / f[k][P[k].argmax()]


def oido(f):
    """Lo que el oído le quita a cada nota (curva A, en veces)."""
    f2 = np.maximum(f, 1.) ** 2
    return 1.26 * 12194 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194 ** 2))


def mezclas(ruta, seg=9, cuenta=None, momentos=(BAJA, ALTA)):
    """{"frente", "frenteAlto", "atras", "atrasAlto"}: la mezcla de afuera, en estéreo y lista para repetirse.

    Con hélice, todas las grabaciones se ponen en la misma nota: el vaivén entre los dos motores lo hace la página con su segunda copia,
    y si cada una viniera con la suya se pisarían tres vaivenes distintos."""
    grab, obj = leer(ruta)
    leidas, n, r = {}, HZ * (seg + 1), {}
    f = np.fft.rfftfreq(n, 1 / HZ)
    for cola, momento in zip(("", "Alto"), momentos):
        capas, lado = [], 0
        for num, fuerza, tono, bajo, alto, palas in receta(obj, momento):
            if num not in grab:
                continue
            if num not in leidas:
                leidas[num] = abrir(grab[num])
            k = 2 ** (tono / 1200)
            if "PROP_RPM" in momento:                   # en el ATR cada una ya viene en el tono de su potencia (medido): no se le suma la curva
                k = afinar(leidas[num], momento["PROP_RPM"] * PALAS / 60) if palas else 1
            x = repetir(correr(leidas[num], k), n)
            F = np.fft.rfft(x - x.mean(0), axis=0)
            pasa = 1 / np.sqrt(1 + (f / (20000 * .0065 ** (bajo / 100))) ** 4)
            if alto > 1:
                pasa = pasa / np.sqrt(1 + (25 * np.exp(alto * .066) / np.maximum(f, 1)) ** 4)
            F *= pasa[:, None] * fuerza
            x = np.fft.irfft(F, n, axis=0)
            if x.shape[1] == 1:                         # un motor: más de su lado. Vienen por parejas, una por motor
                x = x * ([.85, .45] if lado % 2 else [.45, .85])
                lado += 1
            e = (np.abs(F) ** 2).sum(1) * oido(f)
            centro = np.exp((e[1:] * np.log(f[1:])).sum() / max(1e-12, e[1:].sum()))
            capas.append((centro, x))
            if cuenta is not None:
                cuenta.append((cola or "Bajo", num, round(fuerza, 2), round(tono), round(centro)))
        # Lo agudo lo hace el ventilador y sale por delante; lo grave lo hace el chorro y sale por detrás. Se compara con las otras
        # grabaciones del mismo avión: en el E170 todas son agudas y con una medida fija quedaban todas adelante
        medio = float(np.clip(np.median([c for c, _ in capas]), 600, 2300))
        frente, atras = np.zeros((n, 2)), np.zeros((n, 2))
        for centro, x in capas:
            k = float(np.clip(.5 + .55 * np.log2(centro / medio), .1, .9))
            frente += x * np.sqrt(k)
            atras += x * np.sqrt(1 - k)
        for que, x in (("frente", frente), ("atras", atras)):
            m = HZ // 2
            k = np.sqrt(np.linspace(0, 1, m))[:, None]
            x = np.concatenate([x[:m] * k + x[-m:] * k[::-1], x[m:-m]])
            # Una hinchazón de la grabación se repetiría cada nueve segundos: se empareja, no del todo porque ese vaivén es de verdad
            v = np.pad((x ** 2).sum(1), HZ // 2, "wrap").cumsum()
            v = np.sqrt((v[HZ:] - v[:-HZ]) / HZ)
            x = x * ((v.mean() / np.maximum(v, 1e-9)) ** .7)[:len(x), None]
            # Todas igual de duras para el oído, no para el papel: lo muy grave pesa en los números y casi no se oye
            P = (np.abs(np.fft.rfft(x, axis=0)) ** 2).sum(1)
            g = np.fft.rfftfreq(len(x), 1 / HZ)
            duro = np.sqrt((x ** 2).mean()) * (((P * oido(g) ** 2).sum() / P.sum()) ** .25)
            r[que + cola] = np.clip(x * .13 / max(1e-9, duro), -1, 1)
    return r


def guardar(ruta, x, hz=HZ):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(hz)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
