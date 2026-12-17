# ----------------------------------------------------------------------------
# Dilemas (Fase 5 del plan de cabina)
# ----------------------------------------------------------------------------
# De vez en cuando le llega al piloto una decisión (server/datos/dilemas.json): esperar a
# pasajeros de una conexión, un pasajero enfermo, suspender el servicio por mal tiempo...
# Aparece en la pestaña Pasajeros con un botón por opción. Lo que elijas mueve el humor y
# el puntaje del vuelo (con su motivo en la reseña) y el pasajero responde con un
# comentario. Si no contestas a tiempo, se aplica la opción `defecto`.
#
# Corre dentro de cabina.procesar, sobre los Pasajeros del vuelo (usa su humor, sus puntos,
# sus asientos y nombres). Como mucho MAX_POR_VUELO por vuelo, con una pausa entre uno y
# otro. Nada en vuelos de carga. Tiempos de sim (Pasajeros.t_sim).

import json
import os
import random

with open(os.path.join(os.path.dirname(__file__), "datos", "dilemas.json"), encoding="utf-8") as _f:
    DATOS = json.load(_f)["dilemas"]
POR_ID = {d["id"]: d for d in DATOS}

MAX_POR_VUELO = 2
PAUSA_S = 600.0            # s de sim entre un dilema y el siguiente
PLAZO_S = 300.0            # s de sim para contestar
PROB_POR_MIN = 0.06        # por minuto de sim en una fase donde puede aparecer
GRACIA_FASE_S = 45.0       # no apenas empieza la fase (la puerta recién llegada, el crucero recién nivelado)


class Dilemas:
    def __init__(self, semilla=None):
        self.reiniciar(semilla)

    def reiniciar(self, semilla=None):
        self.rng = random.Random(semilla)
        self.pendiente = None       # {id, dilema, texto, opciones, asiento, nombre, hasta}
        self.hechos = []            # [{dilema, opcion, motivo}] de este vuelo
        self.ult_t = None
        self.ultimo_id = 0

    def _texto(self, plantilla, asiento, nombre):
        return plantilla.replace("{nombre}", nombre or "Un pasajero").replace("{asiento}", asiento or "?")

    def abrir(self, d, pax):
        """Abre el dilema d (dict de dilemas.json) con un pasajero al azar."""
        asiento = self.rng.choice(sorted(pax.asientos)) if pax.asientos else None
        nombre = pax.nombres.get(asiento)
        idioma = pax.idioma if pax.idioma in ("es", "en") else "es"
        self.ultimo_id += 1
        self.pendiente = {
            "id": self.ultimo_id, "dilema": d["id"], "texto": self._texto(d[idioma], asiento, nombre),
            "opciones": [{"id": o["id"], "texto": o[idioma]} for o in d["opciones"]],
            "asiento": asiento, "nombre": nombre, "hasta": pax.t_sim + PLAZO_S, "desde": pax.t_sim}
        return self.pendiente

    def paso(self, pax, fase, t_fase):
        """Una vuelta. t_fase: s de sim que lleva la fase actual. Devuelve el dilema abierto
        ahora, o None."""
        t = pax.t_sim
        dt = 0.0 if self.ult_t is None else max(0.0, t - self.ult_t)
        self.ult_t = t
        if self.pendiente:
            if t >= self.pendiente["hasta"]:
                d = POR_ID[self.pendiente["dilema"]]
                self.elegir(pax, self.pendiente["id"], d["defecto"])
            return None
        if pax.sin_pasajeros or len(self.hechos) >= MAX_POR_VUELO or not dt or t_fase < GRACIA_FASE_S:
            return None
        if self.hechos and t - self.hechos[-1]["t"] < PAUSA_S:
            return None
        ya = {h["dilema"] for h in self.hechos}
        posibles = [d for d in DATOS if fase in d["fases"] and d["id"] not in ya]
        if not posibles or self.rng.random() >= PROB_POR_MIN * dt / 60.0:
            return None
        return self.abrir(self.rng.choice(posibles), pax)

    def elegir(self, pax, did, opcion):
        """Aplica la opción elegida. Devuelve el comentario del pasajero (o None);
        ValueError si el dilema ya no está o la opción no existe."""
        p = self.pendiente
        if not p or p["id"] != did:
            raise ValueError("Esa decisión ya no está pendiente.")
        d = POR_ID[p["dilema"]]
        o = next((x for x in d["opciones"] if x["id"] == opcion), None)
        if not o:
            raise ValueError("Opción desconocida: %s" % opcion)
        self.pendiente = None
        efecto, dice = o, o.get("dice")
        r = o.get("riesgo")
        if r and self.rng.random() < r["prob"]:
            efecto, dice = r, r.get("dice")
        if efecto.get("humor"):
            pax._impulso(efecto["humor"])
        if efecto.get("puntos") and efecto.get("motivo"):
            pax._puntos("dilemas", efecto["motivo"], efecto["puntos"])
        self.hechos.append({"dilema": d["id"], "opcion": opcion, "motivo": efecto.get("motivo"), "t": pax.t_sim})
        if not dice:
            return None
        idioma = pax.idioma if pax.idioma in ("es", "en") else "es"
        return pax.decir(dice[idioma], "mal" if (efecto.get("humor") or 0) < 0 else "bien", p["asiento"])

    def resumen(self, pax):
        if not self.pendiente:
            return None
        return dict(self.pendiente, quedan_s=max(0, round(self.pendiente["hasta"] - pax.t_sim)))
