"""Voz y oído del PC, para cuando el navegador no tiene.

El usuario abre la app en el navegador de VS Code, que se queda mudo con speechSynthesis y no
presta el micrófono (2026-12-22: "los bots no hablan", el copiloto se quedaba en "Te escucho").
Entonces la voz la hacen las voces de Windows (voz_windows.ps1) y la página la recibe como un
WAV: así además pasa por el efecto de radio, que a la voz del navegador no se le puede poner.
El micrófono lo graba winmm, solo si lo pide una página abierta en este mismo PC."""
import array
import base64
import collections
import ctypes
import json
import math
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voz_windows.ps1")
MAX_TEXTO = 1200
ESPERA_S = 12.0              # la primera vez carga las voces; con el PC cargado por el juego tarda más
MAX_CACHE = 40               # frases repetidas ("Cabina asegurada"): ~200 KB cada una


class SinVoz(Exception):
    """No hay con qué hablar en ese idioma: la página usa la voz del navegador."""


# ----------------------------------------------------------------------------
# Hablar
# ----------------------------------------------------------------------------
_lock = threading.Lock()
_proc = None
_salida = None
_cache = collections.OrderedDict()


def _leer(proc, cola):
    for linea in proc.stdout:
        cola.put(linea)
    cola.put(None)


def _abrir():
    global _proc, _salida
    if _proc is None or _proc.poll() is not None:
        _proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _salida = queue.Queue()
        threading.Thread(target=_leer, args=(_proc, _salida), daemon=True).start()
    return _proc


def cerrar():
    global _proc
    if _proc is not None:
        try:
            _proc.kill()
        except OSError:
            pass
        _proc = None


def _pedir(pedido):
    """Una frase al proceso de voces. bytes del WAV, o SinVoz."""
    try:
        p = _abrir()
        p.stdin.write(base64.b64encode(json.dumps(pedido).encode("utf-8")) + b"\n")
        p.stdin.flush()
        r = _salida.get(timeout=ESPERA_S)
    except (OSError, queue.Empty) as e:
        cerrar()                     # si no, la respuesta atrasada saldría en la frase siguiente
        raise SinVoz("las voces de Windows no contestan") from e
    if r is None:
        cerrar()
        raise SinVoz("las voces de Windows se cerraron")
    if r.startswith(b"ERROR"):
        raise SinVoz(r.decode("utf-8", "replace").strip()[6:])
    return base64.b64decode(r)


def decir(texto, lang="es-MX", genero="Female", ritmo=1.0, tono=1.0):
    """WAV de esa frase con una voz de Windows."""
    texto = " ".join(str(texto or "").split())[:MAX_TEXTO]
    if not texto:
        raise ValueError("Falta el texto.")
    if sys.platform != "win32":
        raise SinVoz("solo en Windows")
    pedido = {"texto": texto, "lang": str(lang or "es-MX")[:10],
              "genero": "Male" if genero == "Male" else "Female",
              "ritmo": round(min(1.6, max(0.6, float(ritmo))), 2), "tono": round(min(1.6, max(0.5, float(tono))), 2)}
    clave = tuple(pedido.values())
    with _lock:
        if clave not in _cache:
            _cache[clave] = _pedir(pedido)
            while len(_cache) > MAX_CACHE:
                _cache.popitem(last=False)
        _cache.move_to_end(clave)
        return _cache[clave]


# ----------------------------------------------------------------------------
# Oír
# ----------------------------------------------------------------------------
OIR_MAX_S = 15.0
SIN_VOZ_S = 7.0              # nadie habló en este rato: se cierra
SILENCIO_S = 1.5             # callado después de hablar: se manda
UMBRAL = 0.02                # el mismo de la página (CAB_VAD_UMBRAL)
_oyendo = threading.Lock()
_parar = threading.Event()
_descartar = threading.Event()


class Silencio:
    """¿Ya terminó de hablar? El ruido de fondo se mide sobre la marcha (lo más bajo de los
    últimos segundos): con los motores del simulador sonando, un umbral fijo nunca oía el
    silencio y el micrófono no se cerraba."""

    def __init__(self):
        self.ventana = collections.deque(maxlen=25)
        self.hablo, self.desde = False, None

    def paso(self, nivel, t):
        self.ventana.append(nivel)
        if nivel >= max(UMBRAL, min(0.2, min(self.ventana) * 2)):
            self.hablo, self.desde = True, None
        elif self.desde is None:
            self.desde = t
        return self.hablo and self.desde is not None and t - self.desde >= SILENCIO_S


def _mci(orden):
    buf = ctypes.create_unicode_buffer(128)
    err = ctypes.windll.winmm.mciSendStringW(orden, buf, 128, None)
    if err:
        msg = ctypes.create_unicode_buffer(256)
        ctypes.windll.winmm.mciGetErrorStringW(err, msg, 256)
        raise OSError(msg.value or "error %d" % err)
    return buf.value


def _nivel():
    """El pico de ~100 ms, de 0 a 1. winmm solo da la muestra de ese instante: se miran varias."""
    pico = 0
    for _ in range(10):
        v = int(_mci("status oido level") or 0)
        pico = max(pico, abs(v - 65536 if v > 32767 else v))
        time.sleep(0.01)
    return pico / 32768.0


def _grabar(ruta):
    # winmm exige que todo salga del mismo hilo: por eso el pedido entero espera aquí
    _mci("open new type waveaudio alias oido")
    try:
        _mci("set oido time format ms bitspersample 16 channels 1 samplespersec 16000 "
             "bytespersec 32000 alignment 2")
        _mci("record oido")
        t0, vad = time.monotonic(), Silencio()
        while not _parar.is_set():
            t = time.monotonic() - t0
            if vad.paso(_nivel(), t) or t >= OIR_MAX_S or (t >= SIN_VOZ_S and not vad.hablo):
                break
        _mci("stop oido")
        if not _descartar.is_set():
            _mci('save oido "%s"' % ruta)
    finally:
        try:
            _mci("close oido")
        except OSError:
            pass


def _volumen(wav):
    """El rato más fuerte del WAV (RMS de 0,1 s, de 0 a 1)."""
    with wave.open(wav, "rb") as w:
        n, mejor = max(1, w.getframerate() // 10), 0.0
        while True:
            m = array.array("h", w.readframes(n))
            if not m:
                return mejor
            mejor = max(mejor, math.sqrt(sum(x * x for x in m) / len(m)) / 32768.0)


def oir():
    """Graba del micrófono del PC hasta que haya silencio. bytes del WAV, None si no se oyó nada
    (o se canceló). OSError si no hay micrófono; RuntimeError si ya está grabando."""
    if not _oyendo.acquire(blocking=False):
        raise RuntimeError("Ya te estoy escuchando.")
    ruta = os.path.join(tempfile.gettempdir(), "msfs-live-%s.wav" % uuid.uuid4().hex)
    try:
        _parar.clear()
        _descartar.clear()
        _grabar(ruta)
        if _descartar.is_set() or _volumen(ruta) < UMBRAL / 4:
            return None
        with open(ruta, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(ruta):
            os.remove(ruta)              # lo que dijo el piloto no se queda en el disco
        _oyendo.release()


def parar(descartar=False):
    if descartar:
        _descartar.set()
    _parar.set()
