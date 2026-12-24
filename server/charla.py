"""Motivos para hablar con los pasajeros, y que se acuerden de lo que les dijiste.

De vez en cuando alguien le pregunta algo al capitán (tiene miedo, cumple años, pierde la conexión).
Si le contestas por el micrófono, contesta esa misma persona y se acuerda al llegar. Si no le
contestas no pasa nada: nunca resta (los dilemas viejos castigaban y se sacaron por eso).

También escribe con la IA, una sola vez por vuelo, comentarios para esta ruta y esta gente: las
frases fijas eran cinco por momento y a los pocos vuelos sonaban a grabación.

Todas las funciones reciben el objeto `Pasajeros`; lo que se guarda va en `p.charla` (solo datos:
en_vuelo.py lo escribe en el disco)."""
import json
import os
import random
import re
import threading

from server import flota

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "charlas.json"), encoding="utf-8") as _f:
    DATOS = json.load(_f)
MOTIVOS = DATOS["motivos"]

VIGENCIA_S = 240.0           # s reales para contestarle
ESPERA_FASE_S = 90.0         # s de sim desde que empezó la fase
AZAR_S = 240.0               # en promedio, s reales de espera desde que ya puede preguntar
LIMITES = {"carrera": (2, 600.0), "casual_hermano": (4, 240.0)}   # preguntas por vuelo y s reales entre ellas
DICHO_MAX = 12
MODELO_PROPIAS = "openai/gpt-oss-120b"   # el que mejor escribe; es un pedido por vuelo
EVENTOS_IA = ("nivelacion_crucero", "silencio_piloto", "crucero_largo", "inicio_descenso", "aproximacion_ciudad")

# Así empieza un anuncio para todos: no es la respuesta a quien preguntó
_PARA_TODOS = re.compile(r"^\s*(damas|senor(es|as) pasajer|senoras y senores|estimad[oa]s|atencion|tripulacion|"
                         r"buen[oa]s (dias|tardes|noches)[, ]+(a todos|damas|senor|pasajer))")


# Lo que la IA no puede saber al escribirlo antes de que pase
_INVENTOS = re.compile(r"\d|turbulen|tormenta|lluvi|llov|nublad|temperatura|motor|fuego|humo|emergencia|retras")


def nueva():
    return {"peticion": None, "hechas": [], "ult_t": None, "hablado": {}, "dicho": [], "recordado": False,
            "propias": {}, "pedidas": False}


def _con_destino(frases, destino):
    return [f.replace("{destino}", destino) if destino else f for f in frases if destino or "{destino}" not in f]


def vigente(p):
    """La pregunta que espera respuesta, o None."""
    q = p.charla["peticion"]
    if not q or q["asiento"] not in p.asientos or (p.ult_t or 0.0) - q["t"] > VIGENCIA_S:
        return None
    return q


def paso(p, fase, dt, t, ctx, escala):
    """Una vuelta: la pregunta nueva o el recuerdo al llegar. Devuelve el comentario o None.
    `dt` va en segundos de sim; `t` y los tiempos entre preguntas son reales."""
    ch = p.charla
    if escala <= 0 or dt <= 0 or p.sin_pasajeros or not p.asientos or p.estado_emergencia != "NORMAL":
        return None
    if fase == "rodaje_llegada":
        return _recordar_al_llegar(p) if p.t_sim - p.fase_desde >= 20 else None
    tope, entre = LIMITES[p.perfil_vuelo if p.perfil_vuelo in LIMITES else "carrera"]
    if (p.modo_nocturno_silencio or vigente(p) or len(ch["hechas"]) >= tope or p.t_sim - p.fase_desde < ESPERA_FASE_S
            or (ch["ult_t"] is not None and t - ch["ult_t"] < entre)):
        return None
    if p._rng.random() >= min(1.0, escala / AZAR_S):     # una vuelta por segundo
        return None
    return preguntar(p, fase, t, (ctx or {}).get("destino"))


def preguntar(p, fase, t, destino=None, clave=None):
    opciones = []
    for k, m in MOTIVOS.items():
        if clave and k != clave or k in p.charla["hechas"] or fase not in m["fases"] or m.get("solo") not in (None, p.perfil_vuelo):
            continue
        quienes = [a for a in sorted(p._adultos()) if p.perfiles.get(a) in m["perfiles"] and a not in p.charla["hablado"]]
        if quienes:
            opciones.append((k, quienes))
    if not opciones:
        return None
    k, quienes = p._rng.choices(opciones, weights=[MOTIVOS[o[0]]["peso"] for o in opciones])[0]
    asiento = p._rng.choice(quienes)
    texto = p._elegir_frase_unica(_con_destino(MOTIVOS[k]["pide"], destino))
    if not texto:
        return None
    p.charla["hechas"].append(k)
    p.charla["ult_t"] = t
    p.charla["peticion"] = {"clave": k, "asiento": asiento, "nombre": p.nombres.get(asiento), "texto": texto, "t": t}
    return p.decir(texto, "bien", asiento, clave="pide_" + k)


def es_para_todos(texto):
    return bool(_PARA_TODOS.match(flota.normalizar(texto)))


def responde_a_peticion(p, texto):
    """El pasajero que preguntó, si lo que dijo el capitán puede ser su respuesta."""
    q = vigente(p)
    return q["asiento"] if q and not es_para_todos(texto) else None


def respuesta_local(p, asiento, texto):
    """(frase, tono, ánimo) de quien habló con el capitán, sin IA. None si no hay nada propio."""
    q = vigente(p)
    if q and q["asiento"] == asiento:
        m = MOTIVOS[q["clave"]]
        norm = flota.normalizar(texto)
        acerto = any(w in norm for w in m["palabras"])
        return p._elegir_frase_unica(m["contento" if acerto else "despistado"]), "bien", 6 if acerto else 2
    frases = DATOS["contestan"].get(p.perfiles.get(asiento))
    return (p._elegir_frase_unica(frases), "bien", 2) if frases else None


def anotar(p, texto, asiento=None):
    """Lo que dijo el capitán, y a quién. Contestada la pregunta, ya no espera más."""
    ch = p.charla
    ch["dicho"].append({"t": p.ult_t or 0.0, "texto": str(texto)[:200], "asiento": asiento})
    del ch["dicho"][:-DICHO_MAX]
    if asiento:
        q = vigente(p)
        era_suya = bool(q and q["asiento"] == asiento)
        previa = ch["hablado"].get(asiento) or {}
        ch["hablado"][asiento] = {"clave": q["clave"] if era_suya else previa.get("clave"), "texto": str(texto)[:200]}
        if era_suya:
            ch["peticion"] = None


def _recordar_al_llegar(p):
    ch = p.charla
    vivos = [a for a in ch["hablado"] if a in p.asientos]
    if ch["recordado"] or not vivos:
        return None
    ch["recordado"] = True
    con_motivo = [a for a in vivos if ch["hablado"][a].get("clave")]
    asiento = p._rng.choice(con_motivo or vivos)
    clave = ch["hablado"][asiento].get("clave")
    p._impulso(3)
    return p.decir(p._rng.choice(MOTIVOS[clave]["recuerdo"] if clave else DATOS["recuerdo_general"]),
                   "bien", asiento, clave="recuerdo")


# ---------------------------------------------------------------------------
# Lo que la IA necesita saber para que contesten personas y no un coro
# ---------------------------------------------------------------------------
def _ficha(p, asiento):
    from server import pasajeros
    perfil = p.perfiles.get(asiento)
    etiqueta = pasajeros.PERSONALIDADES.get(perfil, {}).get("etiqueta", "")
    sexo = {"F": "mujer", "M": "hombre"}.get(p.generos.get(asiento), "")
    datos = ", ".join(str(x) for x in (sexo, "%s años" % p.edades[asiento] if p.edades.get(asiento) else "",
                                       "%s (%s)" % (etiqueta, perfil)) if x)
    return "%s %s: %s" % (asiento, p.nombres.get(asiento) or "", datos)


def a_bordo(p, n=6):
    """Los que ya hablaron o hablaron con el capitán, y otros distintos entre sí."""
    if p.sin_pasajeros or not p.asientos:
        return []
    elegidos = []
    q = vigente(p)
    recientes = [c.get("asiento") for c in reversed(p.comentarios)][:3]
    for a in ([q["asiento"]] if q else []) + list(reversed(list(p.charla["hablado"])))[:2] + recientes:
        if a in p.asientos and a not in elegidos:
            elegidos.append(a)
    # Azar aparte: preguntarle a la IA no debe cambiar lo que pasa después en el vuelo
    resto = [a for a in sorted(p.asientos) if a not in elegidos]
    random.Random("%s|%s" % (len(p.comentarios), p.ultimo_id)).shuffle(resto)
    vistos = {p.perfiles.get(a) for a in elegidos}
    for a in resto:
        if len(elegidos) >= n:
            break
        if p.perfiles.get(a) not in vistos:
            vistos.add(p.perfiles.get(a))
            elegidos.append(a)
    return [_ficha(p, a) for a in elegidos]


def dialogo(p, n=10):
    """Los últimos turnos del vuelo, en orden: capitán y pasajeros."""
    turnos = [(d["t"], "Capitán" + (" a %s" % d["asiento"] if d["asiento"] else ""), d["texto"]) for d in p.charla["dicho"]]
    turnos += [(c.get("t") or 0.0, "%s %s" % (c.get("asiento"), (c.get("nombre") or "").split(" ")[0]), c["texto"])
               for c in p.comentarios if c.get("asiento")]
    turnos.sort(key=lambda x: x[0])
    return ["%s: %s" % (quien.strip(), txt) for _, quien, txt in turnos[-n:]]


def lineas_ia(ctx):
    """Lo de arriba, puesto en el mensaje para la IA (viaja dentro del contexto del vuelo)."""
    c = ctx or {}
    out = ""
    if c.get("a_bordo"):
        out += "A bordo (usa estos asientos):\n" + "\n".join("- " + x for x in c["a_bordo"]) + "\n"
    if c.get("dialogo"):
        out += "Conversación hasta ahora:\n" + "\n".join(c["dialogo"]) + "\n"
    if c.get("pregunta_pendiente"):
        out += "El capitán le está contestando a la pregunta de %s\n" % c["pregunta_pendiente"]
    return out


def para_ia(p, texto):
    d = {"a_bordo": a_bordo(p), "dialogo": dialogo(p)}
    q = vigente(p)
    if q and responde_a_peticion(p, texto):
        d["pregunta_pendiente"] = "%s %s: «%s»" % (q["asiento"], q["nombre"] or "", q["texto"])
    return d


# ---------------------------------------------------------------------------
# Comentarios escritos por la IA para este vuelo (un solo pedido por vuelo)
# ---------------------------------------------------------------------------
PROMPT_PROPIAS = (
    "Escribes lo que comentan los pasajeros de un vuelo, oído al pasar. Español latinoamericano hablado, de gente "
    "distinta entre sí: cada quien según su edad y su carácter.\n"
    "Momentos: nivelacion_crucero (ya se niveló), silencio_piloto (hace rato no habla el capitán, con curiosidad, "
    "sin queja), crucero_largo (van a mitad de un vuelo largo), inicio_descenso (empieza a bajar), "
    "aproximacion_ciudad (ya casi aterriza).\n"
    "Escribe 2 por momento. Cada una de 5 a 16 palabras, con algo concreto y personal: a qué va, a quién va a ver, "
    "qué va a comer, qué le pasó, un chiste. Casi todas de buen ánimo; como mucho una queja en total, y con gracia.\n"
    "No describas al personaje ni nombres su carácter: que se note en lo que dice. Le hablan al del lado, a la familia o "
    "solos. Suenan así: «Mi abuela ya debe tener el sancocho en el fogón.» «¿Tú crees que si le pido otra galleta se nota?» "
    "«Le dije a mi jefe que estaba enfermo, no me etiqueten.» No copies estas.\n"
    "PROHIBIDO dar cifras, horas, alturas, clima, turbulencia, temperatura, fallas o lugares que no sean el origen y el destino: no los sabes. "
    "PROHIBIDO sonar a anuncio o a folleto.\n"
    'Responde SOLO con JSON: {"frases":[{"momento":"...","asiento":"...","texto":"..."}]}'
)


def leer_propias(p, data):
    """Se queda con lo que sirve: momento conocido, asiento a bordo y sin cifras inventadas."""
    out = {}
    lista = data.get("frases") if isinstance(data, dict) else None
    for f in lista if isinstance(lista, list) else []:
        if not isinstance(f, dict):
            continue
        txt = str(f.get("texto") or "").strip().strip("«»\"")
        if (f.get("momento") in EVENTOS_IA and f.get("asiento") in p.asientos and 8 <= len(txt) <= 160
                and not _INVENTOS.search(flota.normalizar(txt))):
            out.setdefault(f["momento"], []).append({"asiento": f["asiento"], "texto": txt})
    return out


def frase_propia(p, evento):
    """La saca de la lista: no se repite. None si no hay (sin clave, sin internet o sin cupo)."""
    lista = p.charla["propias"].get(evento) or []
    while lista:
        f = lista.pop(0)
        if f["asiento"] in p.asientos:
            return f
    return None


def preparar(p, fase, ctx, candado):
    """Desde el hilo de la cabina. Pide las frases una vez, al salir de la puerta, sin hacer esperar."""
    from server import pasajeros
    if (p.charla["pedidas"] or fase not in ("rodaje_salida", "despegue", "ascenso", "crucero") or p.sin_pasajeros
            or not p.nombres or not (ctx or {}).get("destino") or not pasajeros._config_ia_voz()[0]):
        return None
    with candado:
        p.charla["pedidas"] = True
        vuelo = p.vuelo_n
        gente = a_bordo(p, 10)
    pedido = "Vuelo de %s a %s.\nA bordo:\n%s" % (ctx.get("origen") or "?", ctx["destino"], "\n".join("- " + x for x in gente))

    def ir():
        data = pasajeros.pedir_json_ia(PROMPT_PROPIAS, pedido, timeout=25.0, modelo=MODELO_PROPIAS)
        if data:
            with candado:
                if p.vuelo_n == vuelo:        # mientras contestaba pudo empezar otro vuelo
                    p.charla["propias"] = leer_propias(p, data)
    h = threading.Thread(target=ir, daemon=True, name="charla-ia")
    h.start()
    return h
