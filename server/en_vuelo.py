"""La cabina sobrevive a un reinicio de la app en pleno vuelo.

El rastro y el viaje ya se guardaban, pero los pasajeros (ánimo, puntaje, quién va sentado dónde)
y los anuncios ya dichos vivían solo en memoria: reiniciar a mitad del vuelo los cambiaba por otros
(2026-12-22, el usuario pidió reiniciar volando y que no se le borrara nada).

ARCHIVO queda en None salvo en la app de verdad (lo pone app.py al arrancar): ni las pruebas ni la
demo deben tocar el vuelo real."""
import io
import os
import pickle

from server import cabina
from server.geo import _haversine_nm

ARCHIVO = None
CADA_S = 10.0
VIGENCIA_S = 900.0           # más viejo que esto es otro vuelo
VIGENCIA_VOLANDO_S = 3 * 3600.0      # salvo que se cortara volando y siga volando (como app._retomar_vuelo)
_DICTS = ("cabina", "_resultado", "_vuelo", "_rotacion", "_especial", "_tramo_volado", "_estado_voz_flags", "_turnaround")
_OBJETOS = ("_detector", "_crucero", "_pasajeros")
_reloj = {"guardado": 0.0, "pendiente": None}


class _Lector(pickle.Unpickler):
    """Solo datos: el archivo no puede traer otras clases."""

    def find_class(self, modulo, nombre):
        if (modulo, nombre) in (("random", "Random"), ("collections", "deque"), ("builtins", "set")):
            return super().find_class(modulo, nombre)
        raise pickle.UnpicklingError("clase no permitida: %s.%s" % (modulo, nombre))


def foto(muestra, t):
    with cabina.lock_cabina:
        d = {k: dict(getattr(cabina, k)) for k in _DICTS}
        for k in _OBJETOS:
            d[k] = {a: v for a, v in vars(getattr(cabina, k)).items() if not callable(v)}
        d["sim"] = {"t": t, "avion": muestra.get("aircraft"), "lat": muestra.get("lat"), "lon": muestra.get("lon"),
                    "volando": muestra.get("on_ground") is False}
        return pickle.dumps(d)


def guardar(muestra, t):
    """Desde el hilo de la cabina, cada 10 s y solo con el avión en el mapa."""
    if not ARCHIVO or t - _reloj["guardado"] < CADA_S or not muestra.get("connected") or muestra.get("lat") is None:
        return
    _reloj["guardado"] = t
    tmp = ARCHIVO + ".tmp"
    with open(tmp, "wb") as f:
        f.write(foto(muestra, t))
    os.replace(tmp, ARCHIVO)


def _vigente(d, t):
    return 0 <= t - d["sim"]["t"] <= (VIGENCIA_VOLANDO_S if d["sim"].get("volando") else VIGENCIA_S)


def abrir(t):
    """Al arrancar: deja lista la foto si es reciente."""
    try:
        with open(ARCHIVO, "rb") as f:
            d = _Lector(io.BytesIO(f.read())).load()
        _reloj["pendiente"] = d if _vigente(d, t) else None
    except Exception:   # un archivo a medias puede dar cualquier error, y esto corre antes del bucle
        _reloj["pendiente"] = None


def retomar(muestra, t):
    """True mientras haya que esperar al simulador para saber si es el mismo vuelo."""
    d = _reloj["pendiente"]
    if d is None:
        return False
    if not _vigente(d, t):
        _reloj["pendiente"] = None
        return False
    if not muestra.get("connected") or muestra.get("lat") is None or not muestra.get("aircraft"):
        return True
    _reloj["pendiente"] = None
    s = d["sim"]
    if t - s["t"] > VIGENCIA_S and muestra.get("on_ground") is not False:
        return False
    lejos = _haversine_nm(s["lat"], s["lon"], muestra["lat"], muestra["lon"])
    # 0,2 NM por segundo son 720 nudos; el sim puede ir acelerado
    if muestra["aircraft"] != s["avion"] or lejos > 20 + (t - s["t"]) * 0.2 * max(1.0, muestra.get("sim_rate") or 1.0):
        return False
    with cabina.lock_cabina:
        for k in _DICTS:
            getattr(cabina, k).clear()
            getattr(cabina, k).update(d[k])
        for k in _OBJETOS:
            vars(getattr(cabina, k)).update(d[k])
    print("Cabina retomada: el vuelo sigue donde iba.", flush=True)
    return False
