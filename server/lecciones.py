"""Clases paso a paso del copiloto ("enséñame el MCDU") y dudas sueltas del MCDU del A320.

El usuario lo pidió el 2026-12-22: "debería saber cómo manejarlo perfectamente". Los pasos están
en server/datos/lecciones.json, escritos a mano: la IA nunca da pasos de cabina. Va un paso por
mensaje, porque se siguen con las manos en la cabina, y entre paso y paso se le puede preguntar
cualquier otra cosa sin perder el lugar."""
import json
import os
import re

from server import archivos, copiloto, flota, simbrief

ARCHIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "lecciones.json")
AVANCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "lecciones.json")
BOTONES = ["Siguiente", "No me sale", "Atrás", "Salir"]
_MCDU = r"(m ?c ?d ?u|emecedeu|mcd|mc du|fmgc|fms|fmc|cdu|computador[a]? de (vuelo|abordo|a bordo))"
_ENSENA = r"(ensena\w*|ayuda\w*|guia\w*|explica\w*|leccion|clase|paso a paso|como (se )?(us|manej|program|prepar|configur|funcion|llen)\w*|no se (us|manej)\w*)"
# Sin nombrar el MCDU hace falta un verbo de teclear: "¿cómo va la ruta?" no pregunta por una tecla
_TECLEA = r"\b(pon(go|er|erle)|met(o|er)|carg(o|ar)|borr(o|ar)|quit(o|ar)|cambi(o|ar)|inserto|insertar|escribo|escribir|programo|programar|ensename|selecciono|escojo)\b"
_PIDE = r"\b(como|donde|boton|ensename|explicame|ayudame|no me deja|no me sale|se me olvido|pasos|borro|borrar|quito|pongo|meto|cargo|sale|dice)\b"
# Solo estas dudas se entienden sin nombrar el MCDU: "¿cómo está el combustible?" o "¿cómo va la
# ruta?" preguntan por el vuelo, no por una casilla
_SIN_NOMBRARLO = {"simbrief", "discontinuidad", "directo", "mensajes", "llegada_star", "salida_sid", "aerovia",
                  "velocidades", "indice", "ruta"}

_datos = None
actual = {"clave": None, "paso": 0, "dictado": None}      # la clase abierta


def _avance():
    """OSError = el archivo está ocupado ahora mismo, no es que no haya nada anotado."""
    try:
        return archivos.leer_json(AVANCE, dict)
    except (FileNotFoundError, ValueError):
        return {}


def _anotar(vuelo, paso):
    """Por dónde va cada piloto en cada clase, para seguir otro día. None: la terminó o la empieza de nuevo."""
    clave = actual["clave"]
    if not clave or clave == "dictado" or not AVANCE:
        return
    try:
        d = _avance()
        mio = d.setdefault(str(vuelo.get("perfil") or "p1"), {})
        if paso:
            mio[clave] = paso
        else:
            mio.pop(clave, None)
        archivos.escribir_json(AVANCE, d, copia=True)
    except OSError as e:
        print("[Clases] no pude anotar el paso: %s" % e, flush=True)


def paso_actual():
    """Lo que se está haciendo en la clase abierta, para cuando el copiloto mira la pantalla."""
    return _leccion()["pasos"][actual["paso"]]["haz"] if actual["clave"] else ""


def datos():
    global _datos
    if _datos is None:
        with open(ARCHIVO, encoding="utf-8") as f:
            _datos = json.load(f)
    return _datos


def _llenar(texto, vuelo):
    o, d, c = vuelo.get("origen"), vuelo.get("destino"), vuelo.get("crucero_ft")
    ruta = "%s/%s" % (o, d) if o and d else "origen y destino, como SKRG/SKBO,"
    return texto.replace("{ruta}", ruta).replace("{crucero}", "%d" % round(c / 100) if c else "por ejemplo 350")


def _leccion():
    return actual["dictado"] if actual["clave"] == "dictado" else datos()["lecciones"][actual["clave"]]


def _deletrear(t):
    """OPKET o W9 en letras sueltas: así se pueden ir tecleando mientras se oyen."""
    return re.sub(r"\b(?=[A-Z0-9]*[A-Z])(?!(?:INIT|RTE|PERF|SID|STAR|MCDU)\b)[A-Z0-9]{2,7}\b", lambda m: ", ".join(m.group(0)), t)


def _paso(vuelo, antes=""):
    _anotar(vuelo, actual["paso"])
    lec = _leccion()
    p = lec["pasos"][actual["paso"]]
    haz = _llenar(" ".join(x for x in (p["haz"], p.get("donde"), p.get("duda")) if x), vuelo)
    cab = "Paso %d de %d. " % (actual["paso"] + 1, len(lec["pasos"]))
    # En voz va solo lo que hay que hacer; lo que debe salir se lee en el panel
    dicho = _deletrear(haz) if actual["clave"] == "dictado" else haz
    return {"texto": antes + cab + haz + "\nDebe salir: " + p["sale"], "voz": antes + cab + dicho, "botones": BOTONES}


def _abrir(clave, tipo, vuelo):
    lec = datos()["lecciones"][clave]
    if tipo and tipo not in lec["tipos"]:
        return {"texto": "Esa clase es de otro avión: %s. Carga ese avión y la hacemos." % lec["nombre"]}
    try:
        iba = _avance().get(str(vuelo.get("perfil") or "p1"), {}).get(clave)
    except OSError:
        iba = None
    if isinstance(iba, int) and 0 < iba < len(lec["pasos"]):
        actual.update(clave=clave, paso=iba)
        return {"texto": "%s. La otra vez quedamos en el paso %d de %d. ¿Seguimos ahí?" % (lec["nombre"], iba + 1, len(lec["pasos"])),
                "botones": ["Sí, sigamos", "Desde el principio", "Salir"]}
    actual.update(clave=clave, paso=0)
    return _paso(vuelo, lec["nombre"] + ". " + lec["aviso"] + " ")


def _seguir(t, vuelo):
    """Lo que se dice en medio de una clase. None = era otra cosa."""
    pasos = _leccion()["pasos"]
    n = re.fullmatch(r"(?:ve al |ir al |vamos al |el )?paso (\d{1,2})", t)
    if n:
        if not 1 <= int(n.group(1)) <= len(pasos):
            return {"texto": "Esta clase tiene %d pasos." % len(pasos), "botones": BOTONES}
        actual["paso"] = int(n.group(1)) - 1
        return _paso(vuelo)
    if re.fullmatch(r"(ok |bueno |listo |ya )*(siguiente|sigue|sigamos|continua|listo|ya|ya esta|ya quedo|hecho|ok|proximo|que sigue)( paso| capi)?", t):
        if actual["paso"] + 1 >= len(pasos):
            _anotar(vuelo, None)
            actual["clave"] = None
            return {"texto": "Eso era todo, capi. Quedó listo."}
        actual["paso"] += 1
        return _paso(vuelo)
    if re.fullmatch(r"(desde el (principio|comienzo|inicio)|de cero|empecemos de nuevo)", t):
        actual["paso"] = 0
        return _paso(vuelo)
    if re.fullmatch(r"si (sigamos|seguimos|sigue|ahi)", t):
        return _paso(vuelo)
    if re.fullmatch(r"(repite|repitelo|repiteme|otra vez|de nuevo|como)( el paso| por favor)?", t):
        return _paso(vuelo)
    if re.fullmatch(r"(atras|anterior|devuelvete|el anterior|paso anterior|volver)", t):
        actual["paso"] = max(0, actual["paso"] - 1)
        return _paso(vuelo)
    if re.fullmatch(r"(eso )?no (me )?(sale|deja|aparece|funciona|funciono|sirve|salio|quedo)( nada| eso)?", t):
        return {"texto": _llenar(pasos[actual["paso"]]["falla"], vuelo), "botones": BOTONES}
    if re.fullmatch(r"(salir|sal|termina|terminar|terminemos|para la (clase|leccion)|cancela(r)?|dejalo asi|ya no mas)( la (clase|leccion))?", t):
        actual["clave"] = None
        return {"texto": "Listo, dejamos la clase ahí."}
    return None


def clave_mensaje(t):
    """¿Nombra un mensaje del MCDU? ("me sale NOT ALLOWED")"""
    return re.search(r"\b(not in database|not allowed|format error|entry out of range|check takeoff|mismatch|discontinuity)\b", t)


def responder(texto, tipo, titulo, vuelo):
    """Respuesta de una clase o de una duda del MCDU: {"texto", "voz"?, "botones"?}. None = no es de aquí.
    vuelo: {"origen", "destino", "crucero_ft"}, lo que se sepa."""
    t = " ".join(re.sub(r"[^\w ]", " ", copiloto._pregunta(texto)).split())
    tipo = str(tipo or "").upper()
    if not any(tipo in x["tipos"] for x in datos()["lecciones"].values()):
        tipo = flota.normalizar_tipo(tipo, titulo or "") or tipo
    if actual["clave"]:
        r = _seguir(t, vuelo)
        if r:
            return r
    if re.match(r"(por favor )?(me )?(trae|traeme|traer|carga|cargar|cargame|pon|ponme|actualiza)\b.*\bsimbrief\b", t):
        return {"texto": "Voy por tu plan de simBrief.", "accion": "simbrief"}
    if re.search(r"\b(dicta|dictame|dictar|dicte)\b", t) and not re.search(r"\bmetar\b", t):
        plan = simbrief.leer().get("plan")
        if not plan:
            return {"texto": "Todavía no tengo un plan. Tráelo de simBrief en el engranaje, y te lo dicto."}
        actual.update(clave="dictado", paso=0, dictado={"pasos": simbrief.dictado(plan)})
        return _paso(vuelo, "Plan de simBrief, %s a %s. " % (plan["origen"], plan["destino"]))
    a320 = tipo in datos()["lecciones"]["mcdu"]["tipos"]
    if re.search(r"\b(prend|encend|enciend|arranc)\w*\b.*\b(cero|frio|apagado|cold)\b|\bcold and dark\b|\bleccion (1|uno)\b", t) \
            and (re.search(r"\b737\b", t) or not tipo or tipo in datos()["lecciones"]["737_frio"]["tipos"]):
        return _abrir("737_frio", tipo, vuelo)
    if (a320 or not tipo) and re.search(r"\bsimbrief\b", t) and (re.search(r"\b" + _ENSENA + r"\b", t)
                                                                  or re.search(r"\bcomo\b.*" + _TECLEA + r"|\bcomo (paso|importo|traigo)\b", t)):
        return _abrir("simbrief_fbw", tipo, vuelo)
    if re.search(r"\b(f ?c ?u|efeceu|panel del autopiloto)\b", t) and re.search(r"\b" + _ENSENA + r"\b", t):
        return _abrir("fcu", tipo, vuelo)
    nombra = re.search(r"\b" + _MCDU + r"\b", t)
    if re.search(r"\b(que es|que significa|para que sirve)\b", t) and not (nombra and re.search(_PIDE, t)):
        return None                                          # lo contesta el glosario
    if (a320 or nombra) and re.search(r"\b" + _ENSENA + r"\b", t) and re.search(r"\b(prepar\w*|leccion|clase|ensena\w*) .*\bllegada\b", t):
        return _abrir("mcdu_llegada", tipo, vuelo)
    if not nombra and not (a320 and (re.search(_TECLEA, t) or (clave_mensaje(t) and re.search(_PIDE, t)))):
        return None
    if nombra and tipo and not a320:
        return {"texto": "El MCDU me lo sé en el A320. El de este avión todavía no lo tengo, y prefiero no mandarte a una tecla que no es."}
    for clave, patron, dicho in datos()["mcdu"]:
        if (nombra or clave in _SIN_NOMBRARLO) and re.search(r"\b(?:" + patron + r")\b", t):
            return {"texto": _llenar(dicho, vuelo)}
    return _abrir("mcdu", tipo, vuelo) if nombra else None
