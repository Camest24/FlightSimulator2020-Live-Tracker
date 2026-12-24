"""
youtube.py — Los videos de YouTube guardados para la pantalla del asiento (vista de pasajero).

Se pega un enlace (video, corto, en vivo o lista) y queda en la lista, sin clave y sin entrar a ninguna cuenta: Google no
deja iniciar sesión dentro de otra página, y aquí nunca se pide una contraseña. El título lo da oEmbed, que es público.
El video lo pone el reproductor oficial de YouTube en la página; por este PC solo pasan las miniaturas, porque un lienzo
con imágenes de otro sitio no se puede usar como textura.
"""

import json
import os
import re
import threading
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


def lista():
    try:
        with open(ARCHIVO, encoding="utf-8") as f:
            d = json.load(f)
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


def guardar(enlace):
    """Lo agrega de primero (si ya estaba, lo sube) y devuelve la lista."""
    que = entender(enlace)
    if not que:
        raise YoutubeError("Eso no es un enlace de YouTube.")
    d = _oembed(que)
    m = re.search(r"/vi(?:_webp)?/([A-Za-z0-9_-]{11})/", str(d.get("thumbnail_url") or ""))
    x = dict(que, id=que.get("lista") or que["video"], titulo=str(d.get("title") or "YouTube")[:120], de=str(d.get("author_name") or "")[:60],
             mini=que.get("video") or (m.group(1) if m else ""))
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
    """La miniatura (bytes) de un video, o None."""
    if not _VIDEO.fullmatch(video or ""):
        return None
    try:
        with urllib.request.urlopen("https://i.ytimg.com/vi/%s/mqdefault.jpg" % video, timeout=8) as r:
            return r.read(400000)
    except OSError:
        return None
