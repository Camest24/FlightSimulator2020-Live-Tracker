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
- Vuelca periódicamente a `_en_curso.jsonl` para no perder el vuelo si la app se cierra.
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
ARCHIVO_CURSO = os.path.join(CARPETA, "_en_curso.jsonl")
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
}

# Campos discretos: se graban apenas cambian (en reproducción NO se interpolan linealmente)
DISCRETOS = ("on_ground", "lights", "cinturones", "en_nube", "precip", "pausado", "zulu_dia", "zulu_anio", "sim_rate")

# Campos que usan interpolación lineal suave entre cuadros
CONTINUOS = ("lat", "lon", "alt", "alt_real", "agl", "pitch", "bank", "gs", "ias", "vs",
             "g_force", "aleron", "peso_rel", "local_time", "zulu_time", "wind_kt", "visibility_m", "temp_c")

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


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _redondear(k, v):
    if v is None or isinstance(v, (bool, dict, str, list)):
        return v
    if k in ("lat", "lon"):
        return round(float(v), 5)
    if k in ("pitch", "bank", "heading", "g_force", "flaps", "frenos_aire", "gear_pct", "aleron", "motores", "peso_rel"):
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


class Grabador:
    """Graba el vuelo en curso en memoria y vuelca a disco periódicamente para resistir cierres."""

    def __init__(self, carpeta=None):
        self.carpeta = carpeta or CARPETA
        self.lock = threading.Lock()
        self.reiniciar()

    def reiniciar(self, borrar_curso=False):
        self.t0 = None
        self.ultimo_t = -1e9
        self.ultimo_kf = -1e9
        self.ultimo_volcado = 0.0
        self.volcados = 0
        self.ultimo_val = {}
        self.cuadros = []
        self.eventos = []
        self.ruta = []
        self.contexto = {}
        self.cabina = None
        self.folleto = None
        self.t_despegue = None
        self.t_aterrizaje = None
        self._estaba_tierra = None
        self._anuncios_vistos = set()
        if borrar_curso:
            p = os.path.join(self.carpeta, "_en_curso.jsonl")
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass

    def muestrear(self, est, ahora=None, contexto=None, cabina=None, folleto=None, anuncios=None):
        """Procesa una lectura de telemetría; guarda solo si venció la cadencia y cambió algo."""
        if not est or not est.get("connected") or est.get("sin_posicion"):
            return False
        if _num(est.get("lat")) is None or _num(est.get("lon")) is None:
            return False
        ahora = time.time() if ahora is None else float(ahora)
        d = _extraer(est)
        with self.lock:
            if len(self.cuadros) >= MAX_CUADROS:
                return False
            if self.t0 is None:
                self.t0 = ahora
                self.ultimo_volcado = ahora
            t = round(max(0.0, ahora - self.t0), 2)

            if contexto:
                self.contexto = dict(contexto)
            if est.get("aircraft"):
                self.contexto.setdefault("aircraft", est.get("aircraft"))
                self.contexto["aircraft"] = est.get("aircraft")
            if est.get("ac_icao"):
                self.contexto["ac_icao"] = est.get("ac_icao")
            if cabina and cabina.get("se_puede"):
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
            if "lat" in cuadro or "lon" in cuadro:
                lat, lon = self.ultimo_val.get("lat"), self.ultimo_val.get("lon")
                alt = self.ultimo_val.get("alt") or 0
                if lat is not None and lon is not None:
                    if not self.ruta or abs(lat - self.ruta[-1][0]) > 0.002 or abs(lon - self.ruta[-1][1]) > 0.002:
                        self.ruta.append([lat, lon, round(alt)])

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
        if self.volcados >= len(self.cuadros):
            return
        try:
            os.makedirs(self.carpeta, exist_ok=True)
            p = os.path.join(self.carpeta, "_en_curso.jsonl")
            with open(p, "a", encoding="utf-8") as f:
                for c in self.cuadros[self.volcados:]:
                    f.write(json.dumps(c, separators=(",", ":"), ensure_ascii=False) + "\n")
            self.volcados = len(self.cuadros)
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

    def guardar(self, id_rep=None, solo_aterrizaje=False, titulo=None):
        """Comprime y guarda la grabación actual en data/repeticiones/<id>.rep.json.gz."""
        with self.lock:
            if len(self.cuadros) < 2:
                return {"ok": False, "error": "Todavía no hay suficientes datos de vuelo para guardar."}
            cuadros = [dict(c) for c in self.cuadros]
            eventos = [dict(e) for e in self.eventos]
            t_des, t_at = self.t_despegue, self.t_aterrizaje
            if solo_aterrizaje:
                cuadros, eventos, t_des, t_at = self._recortar_aterrizaje(cuadros, eventos, t_at)
            dur = cuadros[-1]["t"] if cuadros else 0.0
            ctx = dict(self.contexto)
            ori = ctx.get("origen_icao") or ctx.get("origen") or ""
            dst = ctx.get("destino_icao") or ctx.get("destino") or ""
            rid = _id_seguro(id_rep) or ("rep_%d_%s%s" % (int(time.time()), (ori or "VLO")[:4], ("_" + dst[:4]) if dst else ""))
            if solo_aterrizaje and not rid.endswith("_at"):
                rid += "_at"
            etiqueta = titulo or (("%s → %s" % (ori, dst)) if ori and dst else (ctx.get("aircraft") or "Vuelo grabado"))
            if solo_aterrizaje:
                etiqueta += " (aterrizaje)"
            paquete = {
                "version": VERSION,
                "id": rid,
                "titulo": etiqueta,
                "creado": int(time.time()),
                "solo_aterrizaje": bool(solo_aterrizaje),
                "duracion": round(dur, 2),
                "t_despegue": t_des,
                "t_aterrizaje": t_at,
                "contexto": ctx,
                "cabina": self.cabina,
                "folleto": self.folleto,
                "ruta": self.ruta[-600:],
                "eventos": eventos,
                "cuadros": cuadros,
            }
        os.makedirs(self.carpeta, exist_ok=True)
        ruta_gz = os.path.join(self.carpeta, rid + ".rep.json.gz")
        bruto = json.dumps(paquete, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        comprimido = gzip.compress(bruto, compresslevel=6)
        tmp = ruta_gz + ".tmp"
        with open(tmp, "wb") as f:
            f.write(comprimido)
        os.replace(tmp, ruta_gz)
        return {
            "ok": True,
            "id": rid,
            "titulo": etiqueta,
            "archivo": ruta_gz,
            "duracion": paquete["duracion"],
            "cuadros": len(cuadros),
            "tamano_bytes": len(comprimido),
            "tamano_kb": round(len(comprimido) / 1024.0, 1),
        }


class Reproductor:
    """Reproduce una repetición con interpolación suave y búsqueda O(log N) mediante keyframes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.paquete = None
        self.cuadros = []
        self.ts = []
        self.kf_ts = []
        self.kf_idx = []
        self.t = 0.0
        self.vel = 1.0
        self.pausado = False
        self._ultimo_reloj = None
        self._ev_idx = 0
        self._anuncio_id = 900000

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
        with self.lock:
            self.paquete = paquete
            self.cuadros = cuadros
            self.ts = ts
            self.kf_ts = kf_ts
            self.kf_idx = kf_idx
            self.t = 0.0
            self.vel = 1.0
            self.pausado = False
            self._ultimo_reloj = time.time() if ahora is None else float(ahora)
            self._ev_idx = 0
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
                    self._sincronizar_eventos(0.0)
                self.pausado = False
            elif accion == "alternar":
                if self.pausado and self.t >= dur - 0.05:
                    self.t = 0.0
                    self._sincronizar_eventos(0.0)
                self.pausado = not self.pausado
            elif accion == "vel":
                try:
                    v = float(valor)
                except (TypeError, ValueError):
                    v = 1.0
                self.vel = v if v in (0.5, 1.0, 2.0, 4.0) else 1.0
            elif accion == "ir":
                try:
                    nt = float(valor)
                except (TypeError, ValueError):
                    nt = 0.0
                self.t = max(0.0, min(dur, nt))
                self._sincronizar_eventos(self.t)
            elif accion == "despegue":
                td = self.paquete.get("t_despegue")
                self.t = max(0.0, min(dur, (float(td) - 15.0) if td is not None else 0.0))
                self._sincronizar_eventos(self.t)
            elif accion == "aterrizaje":
                ta = self.paquete.get("t_aterrizaje")
                self.t = max(0.0, min(dur, (float(ta) - SEGUNDOS_ANTES_ATERRIZAJE) if ta is not None else max(0.0, dur - SEGUNDOS_ANTES_ATERRIZAJE)))
                self._sincronizar_eventos(self.t)
            elif accion == "salir":
                self.paquete = None
                self.cuadros = []
                self.ts = []
                self.kf_ts = []
                self.kf_idx = []
                return {"ok": True, "activo": False}
            return {"ok": True, "info": self._info_sin_lock()}

    def _sincronizar_eventos(self, t):
        evs = self.paquete.get("eventos") or []
        i = 0
        while i < len(evs) and float(evs[i].get("t") or 0.0) < t:
            i += 1
        self._ev_idx = i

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
                "aircraft": (self.paquete.get("contexto") or {}).get("aircraft") or "Boeing 787-8",
                "ac_icao": (self.paquete.get("contexto") or {}).get("ac_icao") or "B788",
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
            # Campos extra que espera telemetry.js / ventanilla.py
            est["vertical_speed"] = est.get("vs", 0.0)
            est["repeticion_info"] = self._info_sin_lock()
            return est

    def anuncios_pendientes(self, ahora=None):
        """Entrega los anuncios grabados cuyo instante ya llegó, sin llamar a la IA."""
        ahora = time.time() if ahora is None else float(ahora)
        with self.lock:
            if self.paquete is None:
                return []
            self._avanzar_sin_lock(ahora)
            evs = self.paquete.get("eventos") or []
            out = []
            while self._ev_idx < len(evs) and float(evs[self._ev_idx].get("t") or 0.0) <= self.t:
                e = evs[self._ev_idx]
                self._ev_idx += 1
                if e.get("tipo") == "anuncio":
                    self._anuncio_id += 1
                    out.append({
                        "id": self._anuncio_id,
                        "t": ahora,
                        "quien": e.get("quien") or "tripulacion",
                        "texto": e.get("texto") or "",
                        "campana": e.get("campana"),
                        "voz": e.get("voz") or "es-MX",
                        "fase": e.get("fase"),
                    })
            return out

    def datos_vista(self):
        with self.lock:
            if self.paquete is None:
                return None, None, None, []
            return (
                dict(self.paquete.get("contexto") or {}),
                self.paquete.get("cabina"),
                self.paquete.get("folleto"),
                list(self.paquete.get("ruta") or []),
            )

    def _info_sin_lock(self):
        if self.paquete is None:
            return None
        dur = float(self.paquete.get("duracion") or (self.ts[-1] if self.ts else 0.0))
        return {
            "activo": True,
            "id": self.paquete.get("id"),
            "titulo": self.paquete.get("titulo") or "Repetición",
            "t": round(self.t, 1),
            "duracion": round(dur, 1),
            "vel": self.vel,
            "pausado": self.pausado,
            "t_despegue": self.paquete.get("t_despegue"),
            "t_aterrizaje": self.paquete.get("t_aterrizaje"),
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


def crear_aterrizaje_muestra():
    """Genera una repetición de muestra realista de 3 min (aproximación y aterrizaje en SKRG) para probar sin MSFS."""
    g = Grabador(carpeta=CARPETA)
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
            "aircraft": ctx["aircraft"], "ac_icao": ctx["ac_icao"],
        }, ahora=t0 + sec, contexto=ctx, cabina=cab, folleto=fol, anuncios=anuncios)
    return {
        "version": VERSION, "id": "muestra_skrg", "titulo": "Muestra · Aterrizaje en SKRG (Medellín)",
        "creado": int(time.time()), "solo_aterrizaje": True, "duracion": 180.0,
        "t_despegue": None, "t_aterrizaje": 145.0, "contexto": ctx, "cabina": cab, "folleto": fol,
        "ruta": g.ruta, "eventos": g.eventos, "cuadros": g.cuadros,
    }


# Instancias globales usadas por app.py
grabador = Grabador()
reproductor = Reproductor()
