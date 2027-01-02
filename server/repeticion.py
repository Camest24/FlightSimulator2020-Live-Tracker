"""
repeticion.py — Grabación liviana y reproducción de vuelos (Fase 5 / IDEA 1).

Principio de diseño:
    EN VIVO:     simulador -> datos -> cabina y mapa
    REPETICIÓN:  archivo   -> datos -> cabina y mapa

La vista 3D y el mapa no necesitan saber de dónde llegan los datos: durante una repetición,
`/api/state`, `/api/route`, `/api/ventanilla` y `/api/cabina` leen el cuadro interpolado
de aquí. En repetición jamás se envían órdenes al simulador, jamás se llama a la IA ni se
tocan el historial, el despacho, las horas o los daños de la carrera.

Formato compacto (< 5 MB por hora; típico 0,2–0,8 MB/h):
- Compara contra el ÚLTIMO VALOR GUARDADO (no contra la muestra anterior) para no perder
  cambios lentos.
- En crucero estable guarda cada ~3 s; en despegue, aproximación y aterrizaje guarda todo.
- Cada 30 s guarda una foto completa (`kf: 1`) para saltar a cualquier segundo al instante.
- Vuelca periódicamente a `_en_curso.jsonl` para no perder el vuelo si la app se cierra; al abrirla de nuevo
  `Grabador.retomar` lo lee y sigue donde iba. El archivo se borra al terminar cada vuelo (antes crecía para siempre).
- Un vuelo por grabación: empieza otra cuando la app empieza otro rastro, y el que terminó se guarda solo
  (`auto_*`, los últimos `AUTOS`). Antes dos vuelos seguidos quedaban pegados con el nombre del segundo.
- Al guardar comprime en gzip (`data/repeticiones/<id>.rep.json.gz`).
"""

import bisect
import gzip
import json
import math
import os
import re
import threading
import time

from server.core import DATA_DIR

CARPETA = os.path.join(DATA_DIR, "repeticiones")
VERSION = 1

# Umbrales por campo continuo: solo se graba si se apartó más que esto del ÚLTIMO valor guardado
UMBRAL = {
    "lat": 0.00003,
    "lon": 0.00003,
    "alt": 5.0,
    "alt_real": 5.0,
    "agl": 5.0,
    "heading": 0.5,
    "pitch": 0.2,
    "bank": 0.2,
    "gs": 1.5,
    "ias": 1.5,
    "vs": 30.0,
    "g_force": 0.04,
    "flaps": 0.02,
    "frenos_aire": 0.05,
    "gear_pct": 0.05,
    "aleron": 0.04,
    "motores": 0.05,
    "peso_rel": 0.02,
    "local_time": 10.0,
    "zulu_time": 10.0,
    "wind_kt": 2.0,
    "wind_dir": 3.0,
    "visibility_m": 500.0,
    "temp_c": 1.0,
    "fuel_gal": 3.0,
    "fuel_capacity": 1.0,
    "endurance_min": 3.0,
    "elapsed_min": 0.25,
    "distance_nm": 0.3,
}

# Campos discretos: se graban apenas cambian (en reproducción NO se interpolan linealmente)
DISCRETOS = ("on_ground", "lights", "cinturones", "en_nube", "precip", "pausado", "zulu_dia", "zulu_anio", "sim_rate")

# Campos que usan interpolación lineal suave entre cuadros
CONTINUOS = ("lat", "lon", "alt", "alt_real", "agl", "pitch", "bank", "gs", "ias", "vs",
             "g_force", "aleron", "peso_rel", "local_time", "zulu_time", "wind_kt", "visibility_m", "temp_c",
             "fuel_gal", "fuel_capacity", "endurance_min", "elapsed_min", "distance_nm")

# Campos angulares 0..360: interpolación por el camino más corto (359° -> 1° = +2°)
ANGULARES = ("heading", "wind_dir")

# Campos mecánicos: se pasan por escalón para que la cabina use sus propias animaciones suaves
MECANICOS = ("flaps", "frenos_aire", "gear_pct", "motores")

TODOS_CAMPOS = tuple(UMBRAL.keys()) + DISCRETOS

KEYFRAME_CADA_S = 30.0
VOLCAR_CADA_S = 10.0
CRUCERO_CADA_S = 3.0
TRANSICION_CADA_S = 0.5
DINAMICO_CADA_S = 0.1
SEGUNDOS_ANTES_ATERRIZAJE = 120.0
MAX_CUADROS = 120000
VOLO_S = 60.0                # menos que esto en el aire no es un vuelo: un salto, una prueba
AUTOS = 5                    # los guardados solos que se conservan; los que guarda el piloto no se tocan
RUTA_PUNTOS = 600
PRIMER_ANUNCIO = 900001      # lejos de los números de la cabina de verdad
ANUNCIO_FRESCO_S = 20.0      # al saltar de un momento a otro no se dicen todos los de en medio


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _redondear(k, v):
    if v is None or isinstance(v, (bool, dict, str, list)):
        return v
    if k in ("lat", "lon"):
        return round(float(v), 5)
    if k in ("pitch", "bank", "heading", "g_force", "flaps", "frenos_aire", "gear_pct", "aleron", "motores", "peso_rel",
             "elapsed_min", "distance_nm"):
        return round(float(v), 2)
    return round(float(v), 1)


def _ang_dif(a, b):
    """Diferencia más corta en grados entre dos rumbos (-180..180]."""
    return (b - a + 540.0) % 360.0 - 180.0


def interpolar_angulo(a, b, u):
    """Camino más corto entre dos rumbos 0..360 (359 -> 1 avanza +2°)."""
    return (a + _ang_dif(a, b) * u) % 360.0


def _id_seguro(s):
    s = re.sub(r"[^a-zA-Z0-9_-]", "", str(s or ""))
    return s[:64]


def _extraer(est):
    out = {}
    for k in TODOS_CAMPOS:
        v = est.get(k)
        if k == "lights" and isinstance(v, dict):
            out[k] = {lk: bool(lv) for lk, lv in v.items()}
        elif k in DISCRETOS:
            out[k] = v
        else:
            nv = _num(v)
            if nv is not None:
                out[k] = _redondear(k, nv)
    return out


def _cadencia(d):
    """Intervalo mínimo entre muestras: en crucero estable 3 s; en despegue/aproximación/aterrizaje 0,1 s."""
    if d.get("on_ground"):
        return DINAMICO_CADA_S
    agl = _num(d.get("agl"))
    vs = abs(_num(d.get("vs")) or 0.0)
    bank = abs(_num(d.get("bank")) or 0.0)
    if (agl is not None and agl < 6000.0) or vs > 400.0 or bank > 5.0:
        return DINAMICO_CADA_S
    if (agl is None or agl > 10000.0) and vs < 200.0 and bank < 3.0:
        return CRUCERO_CADA_S
    return TRANSICION_CADA_S


def _cambio_significativo(k, nuevo, anterior):
    if anterior is None:
        return nuevo is not None
    if nuevo is None:
        return False
    if k in DISCRETOS:
        return nuevo != anterior
    if k in ANGULARES:
        return abs(_ang_dif(float(anterior), float(nuevo))) >= UMBRAL[k]
    return abs(float(nuevo) - float(anterior)) >= UMBRAL[k]


def _distancia_nm(a_lat, a_lon, b_lat, b_lon):
    x = math.radians(b_lon - a_lon) * math.cos(math.radians((a_lat + b_lat) / 2.0))
    return math.hypot(x, math.radians(b_lat - a_lat)) * 3440.065


def _hitos(cuadros):
    """(t_despegue, t_aterrizaje, valores al final) de una lista de cuadros: el primer despegue y el último toque."""
    acc, tierra, des, ate = {}, None, None, None
    for c in cuadros:
        acc.update((k, v) for k, v in c.items() if k not in ("t", "kf"))
        ahora = bool(acc.get("on_ground"))
        if tierra is True and not ahora and des is None:
            des = c["t"]
        elif tierra is False and ahora:
            ate = c["t"]
        tierra = ahora
    return des, ate, acc


def _volo(cuadros, des, ate):
    if not cuadros:
        return False
    if des is None and cuadros[0].get("on_ground") is False:
        des = 0.0                    # ya iba en el aire al empezar a grabar
    return des is not None and (ate if ate is not None and ate > des else cuadros[-1]["t"]) - des >= VOLO_S


def _rastro(cuadros):
    """[t, lat, lon, alt] de por dónde pasó, con tope de puntos: el mapa dibuja solo hasta donde va la repetición."""
    acc, out = {}, []
    for c in cuadros:
        acc.update((k, c[k]) for k in ("lat", "lon", "alt") if c.get(k) is not None)
        if acc.get("lat") is None or acc.get("lon") is None:
            continue
        if not out or abs(acc["lat"] - out[-1][1]) > 0.002 or abs(acc["lon"] - out[-1][2]) > 0.002:
            out.append([c["t"], acc["lat"], acc["lon"], round(acc.get("alt") or 0)])
    if len(out) > RUTA_PUNTOS:
        n = len(out) - 1
        out = [out[round(i * n / (RUTA_PUNTOS - 1))] for i in range(RUTA_PUNTOS)]
    return out


def _escribir(paquete, carpeta):
    """Comprime el paquete en `<id>.rep.json.gz` y devuelve lo que le interesa a la página."""
    os.makedirs(carpeta, exist_ok=True)
    ruta_gz = os.path.join(carpeta, paquete["id"] + ".rep.json.gz")
    comprimido = gzip.compress(json.dumps(paquete, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), compresslevel=6)
    tmp = ruta_gz + ".tmp"
    with open(tmp, "wb") as f:
        f.write(comprimido)
    os.replace(tmp, ruta_gz)
    return {"ok": True, "id": paquete["id"], "titulo": paquete["titulo"], "archivo": ruta_gz, "duracion": paquete["duracion"],
            "cuadros": len(paquete["cuadros"]), "tamano_bytes": len(comprimido), "tamano_kb": round(len(comprimido) / 1024.0, 1)}


def _podar_autos(carpeta):
    autos = sorted(f for f in os.listdir(carpeta) if f.startswith("auto_") and f.endswith(".rep.json.gz"))
    for f in autos[:-AUTOS]:
        try:
            os.remove(os.path.join(carpeta, f))
        except OSError:
            pass


class Grabador:
    """Graba el vuelo en curso en memoria y vuelca a disco periódicamente para resistir cierres."""

    def __init__(self, carpeta=None, respaldo=True):
        self.carpeta = carpeta or CARPETA
        self.respaldo = respaldo         # la muestra no es un vuelo: escribía en el respaldo del de verdad
        self.lock = threading.Lock()
        self._anuncios_vistos = set()    # sigue de un vuelo a otro: los últimos del anterior no son de este
        self.hilo = None
        self.reiniciar()

    def reiniciar(self):
        self.inicio = None
        self.t0 = None
        self.ultimo_t = -1e9
        self.ultimo_kf = -1e9
        self.ultimo_volcado = 0.0
        self.volcados = 0
        self.ev_volcados = 0
        self.falta_cabecera = True
        self.ultimo_val = {}
        self.cuadros = []
        self.eventos = []
        self.contexto = {}
        self.cabina = None
        self.folleto = None
        self.t_despegue = None
        self.t_aterrizaje = None
        self._estaba_tierra = None
        self.vuelo = None                # qué rastro de la app se está grabando (flight_store.ciclo["n"])
        self.cerrado = False             # ya terminó: no se graba el avión parqueado
        self.tras_archivo = False        # empezó a rodar otro vuelo antes de que la app limpiara el rastro
        self.auto_id = None
        self._retomado = False

    # ---- De un vuelo a otro ----
    def _cerrar_sin_lock(self):
        """Terminó este vuelo: si voló, se guarda solo (en un hilo, que comprimir tarda) y el respaldo sobra."""
        self.cerrado = True
        if not self.respaldo:
            return
        curso = os.path.join(self.carpeta, "_en_curso.jsonl")
        paquete = None
        if _volo(self.cuadros, self.t_despegue, self.t_aterrizaje):
            self.auto_id = "auto_%d%s" % (int(time.time()), self._sufijo())
            paquete = self._paquete(self.auto_id, None, list(self.cuadros), list(self.eventos), self.t_despegue, self.t_aterrizaje)
            paquete["auto"] = True
            aparte = os.path.join(self.carpeta, "_cerrando_%d.jsonl" % int(time.time() * 1000))
            self._volcar_pendientes()
            try:                         # el vuelo siguiente ya puede escribir el suyo mientras este se comprime
                os.replace(curso, aparte)
            except OSError:
                aparte = None

            def guardar():
                try:
                    _escribir(paquete, self.carpeta)
                    _podar_autos(self.carpeta)
                    if aparte:
                        os.remove(aparte)
                except OSError as e:
                    print("No pude guardar la repetición:", e, flush=True)
            self.hilo = threading.Thread(target=guardar, daemon=True)
            self.hilo.start()
        else:
            self._borrar(curso)

    @staticmethod
    def _borrar(ruta):
        try:
            os.remove(ruta)
        except OSError:
            pass

    def _nuevo_sin_lock(self, vuelo):
        if self.cuadros and not self.cerrado:
            self._cerrar_sin_lock()
        self.reiniciar()
        self.vuelo = vuelo

    def _de_cual_vuelo(self, est, vuelo, terminado):
        """¿Esta lectura sigue el vuelo que se graba, empieza otro, o no se graba (False)? Quien sabe si es otro vuelo
        es la app (`vuelo`, `terminado`), con sus reglas de siempre."""
        if vuelo is None:
            return True
        if self.vuelo is None:
            self.vuelo = vuelo
        if self._retomado:
            self._retomado = False
            lat, lon = self.ultimo_val.get("lat"), self.ultimo_val.get("lon")
            if self.t_despegue is None and lat is not None and _distancia_nm(lat, lon, est["lat"], est["lon"]) > 3:
                self._nuevo_sin_lock(vuelo)
        nave, antes = est.get("aircraft"), self.contexto.get("aircraft")
        otra = bool(nave and antes and nave != antes and est.get("on_ground"))
        # La app limpia el rastro al despegar; este vuelo ya venía grabándose desde que empezó a rodar
        if otra or (vuelo != self.vuelo and not (self.tras_archivo and not terminado)):
            self._nuevo_sin_lock(vuelo)
        self.vuelo = vuelo
        if not terminado:
            self.tras_archivo = False
        elif not self.tras_archivo:
            if self.cuadros and not self.cerrado:
                self._cerrar_sin_lock()
            if est.get("on_ground") is not False and (_num(est.get("gs")) or 0) <= 1:
                return False
            self._nuevo_sin_lock(vuelo)
            self.tras_archivo = True
        return True

    # ---- Al abrir la app ----
    def retomar(self):
        """Lee el respaldo que quedó si la app se cerró en medio del vuelo y sigue grabando ahí. Los respaldos de antes
        (sin cabecera, con varios vuelos pegados) se separan: los completos se guardan y el archivo queda aparte.
        Devuelve los ids guardados sin nombre (`nombrar`)."""
        curso = os.path.join(self.carpeta, "_en_curso.jsonl")
        with self.lock:
            sueltos = []
            for f in (os.listdir(self.carpeta) if os.path.isdir(self.carpeta) else []):
                if f.startswith("_cerrando_"):       # la app se cerró mientras comprimía
                    ruta = os.path.join(self.carpeta, f)
                    sueltos += [(p, ruta) for p in self._leer(ruta)]
            guardados = []
            for p, ruta in sueltos:
                guardados += self._rescatar(p)
                self._borrar(ruta)
            partes = self._leer(curso)
            if not partes:
                return guardados
            sigue = partes.pop() if partes[-1]["inicio"] else None
            for p in partes:
                guardados += self._rescatar(p)
            if any(not p["inicio"] for p in partes):
                viejo = os.path.join(self.carpeta, "_en_curso.viejo.jsonl")
                if os.path.exists(viejo):
                    viejo = os.path.join(self.carpeta, "_en_curso.viejo.%d.jsonl" % int(time.time()))
                os.replace(curso, viejo)
            if sigue:
                self.reiniciar()
                self.inicio, self.cuadros, self.eventos = sigue["inicio"], sigue["cuadros"], sigue["eventos"]
                self.contexto, self.cabina, self.folleto = sigue["contexto"], sigue["cabina"], sigue["folleto"]
                self.t_despegue, self.t_aterrizaje, self.ultimo_val = _hitos(self.cuadros)
                self._estaba_tierra = bool(self.ultimo_val.get("on_ground"))
                self.ultimo_t = self.cuadros[-1]["t"]
                self.vuelo, self._retomado = 0, True
                if partes:                           # el archivo traía más: queda solo el que sigue
                    self._borrar(curso)
                    self._volcar_pendientes()
                else:
                    self.volcados, self.ev_volcados, self.falta_cabecera = len(self.cuadros), len(self.eventos), False
            return guardados

    def _rescatar(self, p):
        des, ate, _ = _hitos(p["cuadros"])
        # Sin cabecera no se sabe de dónde salió ese pedazo: solo vale si está completo, del despegue al aterrizaje
        if not _volo(p["cuadros"], des, ate) or (not p["inicio"] and (des is None or ate is None or ate < des)):
            return []
        antes = self.contexto, self.cabina, self.folleto
        self.contexto, self.cabina, self.folleto = p["contexto"], p["cabina"], p["folleto"]
        rid = "rescatado_%d_%d" % (int(time.time()), len(p["cuadros"]))
        try:
            paquete = self._paquete(rid, None if p["contexto"] else "Vuelo recuperado", p["cuadros"], p["eventos"], des, ate)
            _escribir(paquete, self.carpeta)
        finally:
            self.contexto, self.cabina, self.folleto = antes
        return [] if p["contexto"].get("origen_icao") else [rid]

    @staticmethod
    def _leer(ruta):
        """Los vuelos de un respaldo. Cada uno empieza con su cabecera; sin ella (los de antes), cuando el tiempo vuelve atrás."""
        partes, p, ult = [], None, 0.0
        try:
            with open(ruta, encoding="utf-8") as f:
                for linea in f:
                    try:
                        c = json.loads(linea)
                    except ValueError:
                        continue                     # la última línea queda cortada si se fue la luz
                    if not isinstance(c, dict):
                        continue
                    v = c.get("vuelo")
                    nueva = v.get("inicio") != (p or {}).get("inicio") if isinstance(v, dict) else \
                        "t" in c and (p is None or not p["inicio"] and c["t"] < ult)
                    if nueva:
                        p = {"inicio": (v or {}).get("inicio"), "cuadros": [], "eventos": [], "contexto": {}, "cabina": None, "folleto": None}
                        partes.append(p)
                    if isinstance(v, dict):
                        p.update({k: v[k] for k in ("contexto", "cabina", "folleto") if v.get(k)})
                    elif isinstance(c.get("ev"), dict):
                        if p:
                            p["eventos"].append(c["ev"])
                    elif "t" in c:
                        p["cuadros"].append(c)
                        ult = c["t"]
        except OSError:
            return []
        return [x for x in partes if x["cuadros"]]

    def muestrear(self, est, ahora=None, contexto=None, cabina=None, folleto=None, anuncios=None, vuelo=None, terminado=False):
        """Procesa una lectura de telemetría; guarda solo si venció la cadencia y cambió algo.
        `vuelo`: el número del rastro de la app; `terminado`: la app ya archivó ese vuelo."""
        if not est or not est.get("connected") or est.get("sin_posicion"):
            return False
        if _num(est.get("lat")) is None or _num(est.get("lon")) is None:
            return False
        ahora = time.time() if ahora is None else float(ahora)
        d = _extraer(est)
        with self.lock:
            if not self._de_cual_vuelo(est, vuelo, terminado) or len(self.cuadros) >= MAX_CUADROS:
                return False
            if self.t0 is None:
                # Retomado: el rato con la app cerrada no se cuenta
                self.t0 = ahora - self.cuadros[-1]["t"] - 1.0 if self.cuadros else ahora
                self.inicio = self.inicio or int(ahora * 1000)
                self.ultimo_volcado = ahora
            t = round(max(0.0, ahora - self.t0), 2)

            if contexto:
                if any(contexto.get(k) != self.contexto.get(k) for k in ("origen_icao", "destino_icao", "vuelo")):
                    self.falta_cabecera = True
                self.contexto = dict(contexto)
            if est.get("aircraft"):
                self.contexto["aircraft"] = est.get("aircraft")
            if est.get("ac_icao"):
                self.contexto["ac_icao"] = est.get("ac_icao")
            if cabina and cabina.get("se_puede"):
                self.falta_cabecera = self.falta_cabecera or not self.cabina
                self.cabina = cabina
            if folleto:
                self.folleto = folleto

            # Registra despegue y aterrizaje
            en_tierra = bool(d.get("on_ground"))
            if self._estaba_tierra is True and not en_tierra and self.t_despegue is None:
                self.t_despegue = t
            elif self._estaba_tierra is False and en_tierra:
                self.t_aterrizaje = t
            self._estaba_tierra = en_tierra

            # Registra eventos / anuncios nuevos con su timestamp exacto
            if anuncios:
                for a in anuncios:
                    aid = a.get("id")
                    if aid is not None and aid in self._anuncios_vistos:
                        continue
                    if aid is not None:
                        self._anuncios_vistos.add(aid)
                    self.eventos.append({
                        "t": t,
                        "tipo": "anuncio",
                        "quien": a.get("quien") or "tripulacion",
                        "texto": a.get("texto") or "",
                        "campana": a.get("campana"),
                        "voz": a.get("voz"),
                        "fase": a.get("fase"),
                    })

            es_kf = (not self.cuadros) or (t - self.ultimo_kf >= KEYFRAME_CADA_S)
            if not es_kf and (t - self.ultimo_t) < _cadencia(d):
                return False

            if es_kf:
                cuadro = dict(d)
                cuadro["t"] = t
                cuadro["kf"] = 1
                self.ultimo_val.update(d)
                self.ultimo_kf = t
            else:
                delta = {}
                for k, v in d.items():
                    if _cambio_significativo(k, v, self.ultimo_val.get(k)):
                        delta[k] = v
                if not delta:
                    return False
                self.ultimo_val.update(delta)
                cuadro = delta
                cuadro["t"] = t

            self.cuadros.append(cuadro)
            self.ultimo_t = t
            if ahora - self.ultimo_volcado >= VOLCAR_CADA_S:
                self._volcar_pendientes()
                self.ultimo_volcado = ahora
            return True

    def registrar_evento(self, tipo, datos, ahora=None):
        """Agrega un evento (turbulencia, reacción, diálogo) al instante exacto de la grabación."""
        with self.lock:
            if self.t0 is None:
                return
            t = round(max(0.0, (time.time() if ahora is None else float(ahora)) - self.t0), 2)
            ev = dict(datos or {})
            ev["t"] = t
            ev["tipo"] = tipo
            self.eventos.append(ev)

    def _volcar_pendientes(self):
        if not self.respaldo or self.volcados >= len(self.cuadros):
            return
        try:
            os.makedirs(self.carpeta, exist_ok=True)
            lineas = []
            if self.falta_cabecera:
                lineas.append({"vuelo": {"inicio": self.inicio, "contexto": self.contexto, "cabina": self.cabina, "folleto": self.folleto}})
            lineas += self.cuadros[self.volcados:]
            lineas += [{"ev": e} for e in self.eventos[self.ev_volcados:]]
            with open(os.path.join(self.carpeta, "_en_curso.jsonl"), "a", encoding="utf-8") as f:
                f.write("".join(json.dumps(x, separators=(",", ":"), ensure_ascii=False) + "\n" for x in lineas))
            self.volcados, self.ev_volcados, self.falta_cabecera = len(self.cuadros), len(self.eventos), False
        except OSError:
            pass

    def estado_grabacion(self):
        with self.lock:
            dur = self.cuadros[-1]["t"] if self.cuadros else 0.0
            return {
                "grabando": bool(self.cuadros),
                "cuadros": len(self.cuadros),
                "duracion": round(dur, 1),
                "t_despegue": self.t_despegue,
                "t_aterrizaje": self.t_aterrizaje,
                "eventos": len(self.eventos),
            }

    def _recortar_aterrizaje(self, cuadros, eventos, t_aterrizaje):
        """Extrae los últimos ~3,5 min alrededor del aterrizaje, rebasando timestamps a 0."""
        if not cuadros:
            return [], [], None, None
        fin = (t_aterrizaje + 30.0) if t_aterrizaje is not None else cuadros[-1]["t"]
        ini = max(0.0, fin - 210.0)
        # Reconstruye estado acumulado hasta `ini` para arrancar con un keyframe limpio
        acc = {}
        out = []
        for c in cuadros:
            for k, v in c.items():
                if k not in ("t", "kf"):
                    acc[k] = v
            if c["t"] < ini:
                continue
            if c["t"] > fin:
                break
            nt = round(c["t"] - ini, 2)
            if not out:
                kf = dict(acc)
                kf["t"] = 0.0
                kf["kf"] = 1
                out.append(kf)
            else:
                nc = dict(c)
                nc["t"] = nt
                out.append(nc)
        if not out:
            kf = dict(acc)
            kf["t"] = 0.0
            kf["kf"] = 1
            out.append(kf)
        evs = []
        for e in eventos:
            if ini <= e["t"] <= fin:
                ne = dict(e)
                ne["t"] = round(e["t"] - ini, 2)
                evs.append(ne)
        t_at = round(t_aterrizaje - ini, 2) if t_aterrizaje is not None and t_aterrizaje >= ini else out[-1]["t"]
        return out, evs, None, t_at

    def _sufijo(self):
        ori = _id_seguro(self.contexto.get("origen_icao") or "")[:4]
        dst = _id_seguro(self.contexto.get("destino_icao") or "")[:4]
        return "_%s%s" % (ori or "VLO", "_" + dst if dst else "")

    def _paquete(self, rid, titulo, cuadros, eventos, t_des, t_at, solo_aterrizaje=False):
        ctx = dict(self.contexto)
        ori = ctx.get("origen_icao") or ctx.get("origen") or ""
        dst = ctx.get("destino_icao") or ctx.get("destino") or ""
        etiqueta = titulo or (("%s → %s" % (ori, dst)) if ori and dst else (ctx.get("aircraft") or "Vuelo grabado"))
        return {
            "version": VERSION, "id": rid, "titulo": etiqueta + (" (aterrizaje)" if solo_aterrizaje else ""),
            "creado": int(time.time()), "solo_aterrizaje": bool(solo_aterrizaje),
            "duracion": round(cuadros[-1]["t"] if cuadros else 0.0, 2), "t_despegue": t_des, "t_aterrizaje": t_at,
            "contexto": ctx, "cabina": self.cabina, "folleto": self.folleto, "eventos": eventos, "cuadros": cuadros,
        }

    def actual(self):
        """El vuelo que está en memoria, listo para verlo sin guardarlo. None si todavía no ha volado."""
        with self.lock:
            if len(self.cuadros) < 2 or self.t_despegue is None:
                return None
            return self._paquete("actual", None, [dict(c) for c in self.cuadros], [dict(e) for e in self.eventos],
                                 self.t_despegue, self.t_aterrizaje)

    def guardar(self, id_rep=None, solo_aterrizaje=False, titulo=None):
        """Comprime y guarda la grabación actual en data/repeticiones/<id>.rep.json.gz."""
        with self.lock:
            if len(self.cuadros) < 2:
                return {"ok": False, "error": "Todavía no hay suficientes datos de vuelo para guardar."}
            cuadros, eventos = list(self.cuadros), list(self.eventos)
            t_des, t_at = self.t_despegue, self.t_aterrizaje
            if solo_aterrizaje:
                cuadros, eventos, t_des, t_at = self._recortar_aterrizaje(cuadros, eventos, t_at)
            rid = _id_seguro(id_rep) or ("rep_%d%s" % (int(time.time()), self._sufijo()))
            if solo_aterrizaje and not rid.endswith("_at"):
                rid += "_at"
            paquete = self._paquete(rid, titulo, cuadros, eventos, t_des, t_at, solo_aterrizaje)
            auto = None if solo_aterrizaje else self.auto_id
        hecho = _escribir(paquete, self.carpeta)
        if auto:                                     # el mismo vuelo, que se había guardado solo
            if self.hilo:
                self.hilo.join(10)
            borrar(auto, self.carpeta)
        return hecho


class Reproductor:
    """Reproduce una repetición con interpolación suave y búsqueda O(log N) mediante keyframes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.paquete = None
        self.cuadros = []
        self.dist = []
        self.rastro = []
        self.ts = []
        self.kf_ts = []
        self.kf_idx = []
        self.t = 0.0
        self.vel = 1.0
        self.sitios = (None, None)
        self.pausado = False
        self._ultimo_reloj = None

    @property
    def activo(self):
        return self.paquete is not None

    def cargar(self, paquete, ahora=None):
        """Carga un paquete ya leído (dict) y prepara el índice de keyframes."""
        cuadros = paquete.get("cuadros") or []
        if not cuadros:
            return {"ok": False, "error": "La repetición no tiene cuadros."}
        ts = [float(c["t"]) for c in cuadros]
        kf_ts, kf_idx = [], []
        for i, c in enumerate(cuadros):
            if c.get("kf") or i == 0:
                kf_ts.append(ts[i])
                kf_idx.append(i)
        nm, dist, ult = 0.0, [], None
        for c in cuadros:                    # las grabaciones de antes no traen la distancia: se suma del camino
            if c.get("lat") is not None or c.get("lon") is not None:
                p = (c.get("lat", ult[0] if ult else None), c.get("lon", ult[1] if ult else None))
                if ult and None not in p and None not in ult:
                    nm += _distancia_nm(*ult, *p)
                ult = p
            dist.append(nm)
        with self.lock:
            self.dist, self.rastro = dist, _rastro(cuadros)
            self.paquete = paquete
            self.cuadros = cuadros
            self.ts = ts
            self.kf_ts = kf_ts
            self.kf_idx = kf_idx
            self.t = 0.0
            self.vel = 1.0
            self.pausado = False
            self._ultimo_reloj = time.time() if ahora is None else float(ahora)
            self.sitios = (self._sitio(paquete.get("t_despegue")), self._sitio(paquete.get("t_aterrizaje")))
            return {"ok": True, "info": self._info_sin_lock()}

    def cargar_archivo(self, ruta_gz, ahora=None):
        if not os.path.exists(ruta_gz):
            return {"ok": False, "error": "No existe esa repetición."}
        try:
            with gzip.open(ruta_gz, "rt", encoding="utf-8") as f:
                paquete = json.load(f)
        except Exception as e:
            return {"ok": False, "error": "Archivo de repetición dañado: %s" % e}
        return self.cargar(paquete, ahora=ahora)

    def detener(self):
        with self.lock:
            self.paquete = None
            self.cuadros = []
            self.ts = []
            self.kf_ts = []
            self.kf_idx = []
            self.t = 0.0
            self.pausado = False
            self._ultimo_reloj = None

    def _avanzar_sin_lock(self, ahora):
        if self.paquete is None:
            return
        if self._ultimo_reloj is None:
            self._ultimo_reloj = ahora
            return
        dt = max(0.0, min(1.0, ahora - self._ultimo_reloj))
        self._ultimo_reloj = ahora
        if not self.pausado:
            dur = float(self.paquete.get("duracion") or (self.ts[-1] if self.ts else 0.0))
            self.t = min(dur, self.t + dt * self.vel)
            if self.t >= dur:
                self.pausado = True

    def controlar(self, accion, valor=None, ahora=None):
        ahora = time.time() if ahora is None else float(ahora)
        with self.lock:
            if self.paquete is None:
                return {"ok": False, "error": "No hay ninguna repetición activa."}
            self._avanzar_sin_lock(ahora)
            dur = float(self.paquete.get("duracion") or (self.ts[-1] if self.ts else 0.0))
            if accion == "pausa":
                self.pausado = True
            elif accion == "seguir":
                if self.t >= dur - 0.05:
                    self.t = 0.0
                self.pausado = False
            elif accion == "alternar":
                if self.pausado and self.t >= dur - 0.05:
                    self.t = 0.0
                self.pausado = not self.pausado
            elif accion == "vel":
                try:
                    v = float(valor)
                except (TypeError, ValueError):
                    v = 1.0
                self.vel = v if v in (0.25, 0.5, 1.0, 2.0, 4.0) else 1.0
            elif accion == "ir":
                try:
                    nt = float(valor)
                except (TypeError, ValueError):
                    nt = 0.0
                self.t = max(0.0, min(dur, nt))
            elif accion == "despegue":
                td = self.paquete.get("t_despegue")
                self.t = max(0.0, min(dur, (float(td) - 15.0) if td is not None else 0.0))
            elif accion == "aterrizaje":
                ta = self.paquete.get("t_aterrizaje")
                self.t = max(0.0, min(dur, (float(ta) - SEGUNDOS_ANTES_ATERRIZAJE) if ta is not None else max(0.0, dur - SEGUNDOS_ANTES_ATERRIZAJE)))
            elif accion == "salir":
                self.paquete = None
                self.cuadros = []
                self.ts = []
                self.kf_ts = []
                self.kf_idx = []
                return {"ok": True, "activo": False}
            return {"ok": True, "info": self._info_sin_lock()}

    def _reconstruir_en(self, t):
        """Reconstruye (estado_en_i, estado_en_i1, t0, t1) desde el keyframe <= t en O(log N)."""
        pos = bisect.bisect_right(self.ts, t) - 1
        pos = max(0, min(len(self.cuadros) - 1, pos))
        kpos = bisect.bisect_right(self.kf_ts, self.ts[pos]) - 1
        kpos = max(0, kpos)
        acc = {}
        for j in range(self.kf_idx[kpos], pos + 1):
            for k, v in self.cuadros[j].items():
                if k not in ("t", "kf"):
                    acc[k] = v
        nxt = dict(acc)
        t0 = self.ts[pos]
        if pos + 1 < len(self.cuadros):
            for k, v in self.cuadros[pos + 1].items():
                if k not in ("t", "kf"):
                    nxt[k] = v
            t1 = self.ts[pos + 1]
        else:
            t1 = t0
        return acc, nxt, t0, t1

    def estado(self, ahora=None):
        """Devuelve un dict compatible con `app.state` interpolado al instante actual de reproducción."""
        ahora = time.time() if ahora is None else float(ahora)
        with self.lock:
            if self.paquete is None:
                return None
            self._avanzar_sin_lock(ahora)
            f0, f1, t0, t1 = self._reconstruir_en(self.t)
            u = 0.0 if t1 <= t0 else max(0.0, min(1.0, (self.t - t0) / (t1 - t0)))
            est = {
                "connected": True,
                "sin_posicion": False,
                "repeticion": True,
                "leido": ahora,
                "pausado": bool(self.pausado),
                "sim_rate": self.vel,
                "aircraft": (self.paquete.get("contexto") or {}).get("aircraft"),
                "ac_icao": (self.paquete.get("contexto") or {}).get("ac_icao"),
            }
            for k in DISCRETOS + MECANICOS:
                if k in f0 and k not in ("pausado", "sim_rate"):
                    est[k] = f0[k]
            for k in CONTINUOS:
                v0, v1 = _num(f0.get(k)), _num(f1.get(k))
                if v0 is not None and v1 is not None:
                    est[k] = v0 + (v1 - v0) * u
                elif v0 is not None:
                    est[k] = v0
            for k in ANGULARES:
                v0, v1 = _num(f0.get(k)), _num(f1.get(k))
                if v0 is not None and v1 is not None:
                    est[k] = interpolar_angulo(v0, v1, u)
                elif v0 is not None:
                    est[k] = v0
            # Una grabación de antes no trae estos: el tiempo y la distancia salen de ella misma; el combustible no se inventa
            if "elapsed_min" not in est:
                est["elapsed_min"] = self.t / 60.0
            if "distance_nm" not in est:
                est["distance_nm"] = self.dist[max(0, bisect.bisect_right(self.ts, self.t) - 1)]
            for k in ("fuel_gal", "fuel_capacity", "endurance_min"):
                est.setdefault(k, None)
            # Campos extra que espera telemetry.js / ventanilla.py
            est["vertical_speed"] = est.get("vs", 0.0)
            est["repeticion_info"] = self._info_sin_lock()
            return est

    def anuncios_desde(self, desde, ahora=None):
        """(último id, anuncios nuevos) para quien ya tiene hasta `desde`, sin llamar a la IA. Pedir no los gasta: la app
        los pide desde varios sitios y el primero se los llevaba, así que la mayoría no sonaba nunca."""
        ahora = time.time() if ahora is None else float(ahora)
        with self.lock:
            if self.paquete is None:
                return 0, []
            self._avanzar_sin_lock(ahora)
            ult, out = PRIMER_ANUNCIO - 1, []
            for i, e in enumerate(self.paquete.get("eventos") or []):
                t = float(e.get("t") or 0.0)
                if t > self.t:
                    continue
                ult = max(ult, PRIMER_ANUNCIO + i)
                if e.get("tipo") == "anuncio" and PRIMER_ANUNCIO + i > desde and t > self.t - ANUNCIO_FRESCO_S * self.vel:
                    out.append({"id": PRIMER_ANUNCIO + i, "t": ahora, "quien": e.get("quien") or "tripulacion",
                                "texto": e.get("texto") or "", "campana": e.get("campana"), "voz": e.get("voz") or "es-MX",
                                "fase": e.get("fase")})
            return ult, out

    def datos_vista(self):
        with self.lock:
            if self.paquete is None:
                return None, None, None, []
            return (
                dict(self.paquete.get("contexto") or {}),
                self.paquete.get("cabina"),
                self.paquete.get("folleto"),
                [p[1:] for p in self.rastro if p[0] <= self.t],
            )

    def _sitio(self, t):
        """Dónde iba el avión en ese segundo y para dónde miraba: la app pone ahí cerca la cámara en tierra."""
        if t is None or not self.cuadros:
            return None
        f = self._reconstruir_en(float(t))[0]
        p = [_num(f.get(k)) for k in ("lat", "lon", "heading")]
        return None if None in p else p

    def _silla(self):
        """La ventana de la mitad del avión grabado: la del vuelo de ahora puede no existir allá."""
        cab = self.paquete.get("cabina") or {}
        if not cab.get("se_puede"):
            return None
        ids = [g[0] for g in cab.get("gente") or []]
        ids = [i for i in ids if i.endswith("A")] or ids
        ids.sort(key=lambda i: int(re.sub(r"\D", "", i) or 0))
        return ids[len(ids) // 2] if ids else None

    def _info_sin_lock(self):
        if self.paquete is None:
            return None
        dur = float(self.paquete.get("duracion") or (self.ts[-1] if self.ts else 0.0))
        return {
            "activo": True,
            "id": self.paquete.get("id"),
            "titulo": self.paquete.get("titulo") or "Repetición",
            "silla": self._silla(),
            "t": round(self.t, 1),
            "duracion": round(dur, 1),
            "vel": self.vel,
            "pausado": self.pausado,
            "t_despegue": self.paquete.get("t_despegue"),
            "t_aterrizaje": self.paquete.get("t_aterrizaje"),
            "sitio_despegue": self.sitios[0],
            "sitio_aterrizaje": self.sitios[1],
        }

    def info(self, ahora=None):
        ahora = time.time() if ahora is None else float(ahora)
        with self.lock:
            if self.paquete is None:
                return None
            self._avanzar_sin_lock(ahora)
            return self._info_sin_lock()


def listar(carpeta=None):
    """Lista las repeticiones guardadas en disco (más recientes primero)."""
    carpeta = carpeta or CARPETA
    if not os.path.isdir(carpeta):
        return []
    out = []
    for fn in os.listdir(carpeta):
        if not fn.endswith(".rep.json.gz"):
            continue
        ruta = os.path.join(carpeta, fn)
        try:
            tam = os.path.getsize(ruta)
            with gzip.open(ruta, "rt", encoding="utf-8") as f:
                p = json.load(f)
            out.append({
                "id": p.get("id") or fn[:-12],
                "titulo": p.get("titulo") or fn[:-12],
                "creado": p.get("creado") or int(os.path.getmtime(ruta)),
                "duracion": p.get("duracion") or 0,
                "solo_aterrizaje": bool(p.get("solo_aterrizaje")),
                "auto": bool(p.get("auto")),
                "cabina": bool((p.get("cabina") or {}).get("se_puede")),
                "tamano_kb": round(tam / 1024.0, 1),
                "cuadros": len(p.get("cuadros") or []),
                "aircraft": (p.get("contexto") or {}).get("aircraft"),
                "aerolinea": (p.get("contexto") or {}).get("aerolinea"),
                "t_despegue": p.get("t_despegue"),
                "t_aterrizaje": p.get("t_aterrizaje"),
            })
        except Exception:
            continue
    return sorted(out, key=lambda x: x["creado"], reverse=True)


def borrar(id_rep, carpeta=None):
    carpeta = carpeta or CARPETA
    rid = _id_seguro(id_rep)
    if not rid:
        return False
    ruta = os.path.join(carpeta, rid + ".rep.json.gz")
    if os.path.exists(ruta):
        os.remove(ruta)
        return True
    return False


def nombrar(id_rep, lugar, carpeta=None):
    """A un vuelo recuperado sin nombre le pone de dónde salió y adónde llegó. `lugar(lat, lon)` da el aeropuerto."""
    carpeta = carpeta or CARPETA
    with gzip.open(os.path.join(carpeta, _id_seguro(id_rep) + ".rep.json.gz"), "rt", encoding="utf-8") as f:
        p = json.load(f)
    rastro = _rastro(p["cuadros"])
    a, b = (lugar(q[1], q[2]) for q in (rastro[0], rastro[-1]))
    if not a or not b:
        return False
    p["contexto"].update(origen_icao=a["icao"], origen=a.get("city") or a.get("name"),
                         destino_icao=b["icao"], destino=b.get("city") or b.get("name"), destino_pos=[b["lat"], b["lon"]])
    p["titulo"] = "%s → %s" % (a["icao"], b["icao"])
    return _escribir(p, carpeta)["ok"]


def crear_aterrizaje_muestra():
    """Genera una repetición de muestra realista de 3 min (aproximación y aterrizaje en SKRG) para probar sin MSFS."""
    g = Grabador(respaldo=False)
    # Aproximación final a pista 01 de SKRG (6.1645, -75.4231, elev 7025 ft) desde el sur
    t0 = 1000.0
    ctx = {
        "aerolinea": "Avianca", "slug": "avianca", "vuelo": "AV9314",
        "origen_icao": "SKBO", "origen": "Bogotá", "destino_icao": "SKRG", "destino": "Medellín",
        "destino_pos": [6.1645, -75.4231], "aircraft": "Airbus A320neo Avianca", "ac_icao": "A20N",
    }
    cab = {
        "se_puede": True, "tipo": "A20N", "nombre": "Airbus A320neo",
        "zonas": [{"filas": 3, "letras": "AC_DF", "clase": "j"}, {"filas": 25, "letras": "ABC_DEF", "clase": "y"}],
        "pasillos": 1, "ala_filas": [10, 17], "salidas": [12, 13],
        "slug": "avianca", "logo": "/static/logos/AV.png", "vuelo_n": 1,
        "gente": [["14A", "M", 32, 12345], ["14B", "F", 29, 23456], ["14C", "M", 44, 34567], ["15A", "F", 35, 45678]],
        "animo": {"14A": 82, "14B": 79, "14C": 80, "15A": 85},
        "emergencia": False, "revisan": False, "fuera": [], "embarca": False, "puede_embarcar": False,
    }
    fol = {
        "idioma": "es", "matricula": "HK-5388", "aerolinea": "Avianca", "slug": "avianca", "pais": "CO",
        "origen": {"icao": "SKBO", "nombre": "El Dorado", "ciudad": "Bogotá", "pais": "CO", "elev_m": 2548, "pos": [4.7016, -74.1469]},
        "destino": {"icao": "SKRG", "nombre": "José María Córdova", "ciudad": "Medellín", "pais": "CO", "elev_m": 2142, "pos": [6.1645, -75.4231]},
    }
    # 180 s: 0..145 s aproximación final, 145 s toque de ruedas, 145..180 s frenado/rodaje
    for sec in range(0, 181):
        en_tierra = sec >= 145
        u = min(1.0, sec / 145.0)
        lat = 6.02 + (6.1645 - 6.02) * u + (max(0, sec - 145) * 0.00025 if en_tierra else 0.0)
        lon = -75.435 + (-75.4231 - -75.435) * u
        agl = 0.0 if en_tierra else max(0.0, 3200.0 * (1.0 - u))
        alt = 7025.0 + agl
        gs = max(12.0, 138.0 - (sec - 145) * 3.6) if en_tierra else (185.0 - 45.0 * u)
        vs = 0.0 if en_tierra else (-750.0 if sec < 138 else -220.0)
        flaps = 0.35 if sec < 55 else (0.7 if sec < 100 else 1.0)
        frenos = 1.0 if (145 <= sec <= 165) else 0.0
        anuncios = None
        if sec == 15:
            anuncios = [{"id": 1, "quien": "tripulacion", "texto": "Tripulación, preparar cabina para el aterrizaje en Medellín.", "campana": 2, "voz": "es-MX", "fase": "aproximacion"}]
        elif sec == 155:
            anuncios = [{"id": 2, "quien": "tripulacion", "texto": "Bienvenidos a Medellín. Permanezcan sentados hasta que se apague la señal de cinturones.", "campana": 1, "voz": "es-MX", "fase": "tierra"}]
        g.muestrear({
            "connected": True, "sin_posicion": False, "lat": lat, "lon": lon, "alt": alt, "alt_real": alt, "agl": agl,
            "heading": (5.0 + math.sin(sec * 0.05) * 1.2) % 360, "pitch": 0.5 if en_tierra else (2.5 if sec > 138 else -1.8),
            "bank": 0.0 if en_tierra else math.sin(sec * 0.07) * 2.5, "gs": gs, "ias": gs - 8.0, "vs": vs,
            "g_force": 1.35 if sec == 145 else 1.0, "on_ground": en_tierra, "flaps": flaps, "frenos_aire": frenos,
            "gear_pct": 1.0 if sec >= 70 else 0.0, "motores": 1.0, "aleron": 0.0, "peso_rel": 0.62,
            "lights": {"landing": not en_tierra or sec < 165, "taxi": en_tierra, "beacon": True, "strobe": not en_tierra, "nav": True},
            "cinturones": True, "local_time": 16 * 3600 + 25 * 60 + sec, "zulu_time": 21 * 3600 + 25 * 60 + sec,
            "zulu_dia": 360, "zulu_anio": 2026, "wind_kt": 8.0, "wind_dir": 20.0, "visibility_m": 18000.0,
            "en_nube": False, "precip": 0.0, "temp_c": 18.0, "pausado": False, "sim_rate": 1.0,
            "fuel_gal": 1540.0 - sec * 0.18, "fuel_capacity": 6275.0, "endurance_min": 118.0 - sec / 60.0,
            "elapsed_min": 38.0 + sec / 60.0, "distance_nm": 121.0 + 8.7 * u,
            "aircraft": ctx["aircraft"], "ac_icao": ctx["ac_icao"],
        }, ahora=t0 + sec, contexto=ctx, cabina=cab, folleto=fol, anuncios=anuncios)
    return {
        "version": VERSION, "id": "muestra_skrg", "titulo": "Muestra · Aterrizaje en SKRG (Medellín)",
        "creado": int(time.time()), "solo_aterrizaje": True, "duracion": 180.0,
        "t_despegue": None, "t_aterrizaje": 145.0, "contexto": ctx, "cabina": cab, "folleto": fol,
        "eventos": g.eventos, "cuadros": g.cuadros,
    }


# Instancias globales usadas por app.py
grabador = Grabador()
reproductor = Reproductor()
