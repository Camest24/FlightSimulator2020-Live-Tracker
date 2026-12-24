"""
youtube.py — Los videos de YouTube guardados para la pantalla del asiento (vista de pasajero).

Trae unos canales puestos (`DE_FABRICA`) y se agregan más por su nombre, o pegando un enlace (video, corto, en vivo o
lista). Un canal es una lista más: todo lo que sube queda en la lista «UULF» + su código, y el reproductor oficial la abre
de lo más nuevo a lo más viejo. No hay buscador: YouTube no deja que otros programas lean el suyo ni sus RSS (robots.txt)
sin una clave. Tampoco se entra a ninguna cuenta: Google no deja iniciar sesión dentro de otra página, y aquí nunca se
pide una contraseña. El título lo da oEmbed, que es público.
El video lo pone el reproductor oficial de YouTube en la página; por este PC solo pasan las miniaturas, porque un lienzo
con imágenes de otro sitio no se puede usar como textura.
"""

import json
import os
import re
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from server.core import DATA_DIR

ARCHIVO = os.path.join(DATA_DIR, "youtube.json")
TOPE = 40
_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
_LISTA = re.compile(r"(?:PL|UU|FL|OL|LL|RD)[A-Za-z0-9_-]{8,60}")
_SITIOS = ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtube-nocookie.com")
_lock = threading.Lock()
# Comprobados uno por uno el 2026-12-24: hay canales (la F1, por ejemplo) que no se dejan ver por fuera de YouTube
DE_FABRICA = [("Sam Chui", "fYCRj25JJQ41JGPqiqXmJw"), ("Luisito Comunica", "ECJDeK0MNapZbpaOzxrUPA"), ("Lofi Girl", "SJ4gkVC6NrvII8umztf0Ow"), ("alanxelmundo", "TJTpwrK4a-ajXs4-Wry09A"), ("dross", "NfpsqUhs3XH31wQ-Flratw"),
              ("National Geographic", "pVm7bg6pXKo1Pr6k5kxG9A"), ("En Pocas Palabras – Kurzgesagt", "ZcvCpFcLxOKGbMocVgLjEA"), ("Dude Perfect", "Rijo3ddMTht_IHyNSNXpNQ"), ("Red Bull", "blfuW_4rakIf2h6aqANefA"),
              ("Flightradar24", "x_PzGZuOMTtm57Deh_Z28Q"), ("BBC Earth", "wmZiChSryoWQCZMIQezgTg"), ("NoCopyrightSounds", "_aEa8K-EOJ3D6gOs7HcyNg"), ("TED", "AuUUnT6oDeKwE6v1NGQxug")]


class YoutubeError(Exception):
    """El texto se le muestra al usuario."""


def entender(enlace):
    """{"video": id} o {"lista": id} (o los dos) de lo que se haya pegado; None si no es de YouTube."""
    m = re.search(r"(?:https?://)?(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/\S*", str(enlace or ""))
    if not m:
        return None
    u = m.group(0)
    try:
        p = urllib.parse.urlparse(u if u.startswith("http") else "https://" + u)
    except ValueError:
        return None
    if (p.hostname or "") not in _SITIOS:
        return None
    q, trozos = urllib.parse.parse_qs(p.query), [t for t in p.path.split("/") if t]
    video = (q.get("v") or [""])[0]
    if not video and trozos:
        video = trozos[0] if p.hostname == "youtu.be" else trozos[1] if len(trozos) > 1 and trozos[0] in ("shorts", "live", "embed", "v") else ""
    r, lista = {}, (q.get("list") or [""])[0]
    if _VIDEO.fullmatch(video):
        r["video"] = video
    # «Ver más tarde» (WL) y los «Me gusta» son privados: el reproductor no los abre
    if _LISTA.fullmatch(lista) and not lista.startswith("LL"):
        r["lista"] = lista
    return r or None


def _canal(nombre, codigo):
    # Sin `mini` fija: la portada es la del último video, y la busca `mini()` con este mismo identificador
    # UULF: solo los videos normales. En «UU» van también los cortos, que muchas veces no se dejan ver por fuera de YouTube
    return {"id": "UULF" + codigo, "lista": "UULF" + codigo, "titulo": nombre, "de": "Canal", "mini": "UULF" + codigo}


def lista():
    try:
        with open(ARCHIVO, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        # Nunca se ha tocado: los de fábrica. En cuanto agregue o quite algo, la lista queda escrita y es suya
        return [_canal(*c) for c in DE_FABRICA]
    except (OSError, ValueError):
        return []
    return [x for x in d if isinstance(x, dict) and x.get("id")] if isinstance(d, list) else []


def _escribir(d):
    tmp = ARCHIVO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARCHIVO)


def _oembed(que):
    u = "https://www.youtube.com/" + ("playlist?list=" + que["lista"] if "video" not in que else "watch?v=" + que["video"])
    req = urllib.request.Request("https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(u, safe=""), headers={"User-Agent": "msfs-live-tracker"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read(200000).decode("utf-8"))
    except urllib.error.HTTPError as e:
        # 401 y 403: el dueño no deja verlo por fuera de YouTube. 400 y 404: no existe o es privado
        raise YoutubeError("Ese video no se deja ver fuera de YouTube." if e.code in (401, 403) else "Ese video no existe o es privado.")
    except (OSError, ValueError):
        raise YoutubeError("No hay conexión con YouTube.")


def buscar_canal(texto):
    """El código (sin UC) del canal que se escribió: «Sam Chui», «@samchui» o su enlace. Solo vale el nombre exacto."""
    s = str(texto or "").strip()
    m = re.search(r"/channel/(UC[A-Za-z0-9_-]{22})", s)
    if m:
        return m.group(1)[2:]
    m = re.search(r"youtube\.com/@([^/?#\s]+)", s)
    s = urllib.parse.unquote(m.group(1)) if m else s
    if "/" in s or len(s) > 60:
        raise YoutubeError("Eso no es un canal ni un enlace de YouTube.")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    arroba = re.sub(r"[^A-Za-z0-9_.-]", "", s)
    if len(arroba) < 2:
        raise YoutubeError("Escribe el nombre del canal, o pega un enlace.")
    req = urllib.request.Request("https://www.youtube.com/@" + arroba, headers={"User-Agent": "Mozilla/5.0 msfs-live-tracker", "Accept-Language": "es"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            pagina = r.read(4000000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise YoutubeError("No encontré el canal @%s. Fíjate cómo sale su nombre con @ en YouTube." % arroba if e.code == 404 else "YouTube no contestó. Prueba otra vez.")
    except OSError:
        raise YoutubeError("No hay conexión con YouTube.")
    m = re.search(r'(?:channel_id=|"externalId":"|/channel/)(UC[A-Za-z0-9_-]{22})', pagina)
    if not m:
        raise YoutubeError("No encontré el canal @%s." % arroba)
    return m.group(1)[2:]


def guardar(enlace):
    """Agrega de primero lo que se pegó o el canal que se escribió (si ya estaba, lo sube) y devuelve la lista."""
    que = entender(enlace)
    canal = None if que else buscar_canal(enlace)
    if canal:
        que = {"lista": "UULF" + canal}
    try:
        d = _oembed(que)
    except YoutubeError as e:
        raise YoutubeError("Ese canal no se deja ver fuera de YouTube." if canal and "conexión" not in str(e) else str(e))
    m = re.search(r"/vi(?:_webp)?/([A-Za-z0-9_-]{11})/", str(d.get("thumbnail_url") or ""))
    x = dict(que, id=que.get("lista") or que["video"], titulo=str(d.get("title") or "YouTube")[:120], de=str(d.get("author_name") or "")[:60],
             mini=que.get("video") or (m.group(1) if m else ""))
    if canal:
        x = _canal(x["de"] or x["titulo"], canal)
    with _lock:
        l = [x] + [y for y in lista() if y["id"] != x["id"]]
        _escribir(l[:TOPE])
    return l[:TOPE]


def quitar(cual):
    with _lock:
        l = [y for y in lista() if y["id"] != cual]
        _escribir(l)
    return l


def mini(video):
    """La miniatura (bytes) de un video, o la del último de un canal (UULF...). None si no hay."""
    if re.fullmatch(r"UULF[A-Za-z0-9_-]{22}", video or ""):
        try:
            m = re.search(r"/vi(?:_webp)?/([A-Za-z0-9_-]{11})/", str(_oembed({"lista": video}).get("thumbnail_url") or ""))
        except YoutubeError:
            return None
        video = m.group(1) if m else ""
    if not _VIDEO.fullmatch(video or ""):
        return None
    try:
        with urllib.request.urlopen("https://i.ytimg.com/vi/%s/mqdefault.jpg" % video, timeout=8) as r:
            return r.read(400000)
    except OSError:
        return None
