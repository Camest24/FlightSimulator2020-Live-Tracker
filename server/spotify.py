"""
spotify.py — Las listas de Spotify de la pantalla del asiento (vista de pasajero).

Trae unas puestas (`DE_FABRICA`) y se agregan las tuyas pegando su enlace. La música la pone el reproductor oficial de
Spotify en la página; por aquí solo pasan el nombre y la portada (oEmbed, que es público). Nunca se inicia sesión ni se
pide una contraseña: si ese navegador ya tiene tu cuenta abierta suenan completas, y si no, Spotify da un pedacito.
"""

import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from server.core import DATA_DIR

ARCHIVO = os.path.join(DATA_DIR, "spotify.json")
TOPE = 40
_ID = re.compile(r"(playlist|album|track|artist|episode|show)-[A-Za-z0-9]{22}")
_lock = threading.Lock()
_portadas = {}
# Comprobadas una por una el 2026-12-24
DE_FABRICA = [("Top 50: Colombia", "37i9dQZEVXbOa2lmxNORXQ"), ("Viva Latino", "37i9dQZF1DX10zKzsJ2jva"), ("Baila Reggaeton", "37i9dQZF1DWY7IeIP1cdjF"),
              ("lofi beats", "37i9dQZF1DWWQRwui0ExPn"), ("Top 50: Global", "37i9dQZEVXbMDoHDwVN2tF"), ("Chill Hits", "37i9dQZF1DX4WYpdgoIcn6"),
              ("Rock Classics", "37i9dQZF1DWXRqgorJj26U"), ("Peaceful Piano", "37i9dQZF1DX4sWSpwq3LiO"), ("Sleep", "37i9dQZF1DWZd79rJ6a7lp")]


class SpotifyError(Exception):
    """El texto se le muestra al usuario."""


def entender(enlace):
    """«playlist-37i9…» de un enlace de Spotify, o None. Los enlaces de compartir traen el idioma en medio (/intl-es/)."""
    m = re.search(r"(?:https?://)?open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?(playlist|album|track|artist|episode|show)/([A-Za-z0-9]{22})(?![A-Za-z0-9])", str(enlace or ""))
    if m and not re.search(r"[\w./-]", str(enlace)[max(0, m.start() - 1):m.start()]):
        return m.group(1) + "-" + m.group(2)
    m = re.fullmatch(r"\s*spotify:(playlist|album|track|artist|episode|show):([A-Za-z0-9]{22})\s*", str(enlace or ""))
    return m.group(1) + "-" + m.group(2) if m else None


def lista():
    try:
        with open(ARCHIVO, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return [{"id": "playlist-" + c, "titulo": n} for n, c in DE_FABRICA]
    except (OSError, ValueError):
        return []
    return [x for x in d if isinstance(x, dict) and _ID.fullmatch(str(x.get("id")))] if isinstance(d, list) else []


def _escribir(d):
    tmp = ARCHIVO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARCHIVO)


def _oembed(cual):
    u = "https://open.spotify.com/" + cual.replace("-", "/", 1)
    req = urllib.request.Request("https://open.spotify.com/oembed?url=" + urllib.parse.quote(u, safe=""), headers={"User-Agent": "msfs-live-tracker"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read(200000).decode("utf-8"))
    except urllib.error.HTTPError:
        raise SpotifyError("Eso no existe en Spotify o es privado.")
    except (OSError, ValueError):
        raise SpotifyError("No hay conexión con Spotify.")


def guardar(enlace):
    cual = entender(enlace)
    if not cual:
        raise SpotifyError("Pega el enlace de una lista, un álbum o una canción de Spotify.")
    x = {"id": cual, "titulo": str(_oembed(cual).get("title") or "Spotify")[:120]}
    with _lock:
        l = ([x] + [y for y in lista() if y["id"] != cual])[:TOPE]
        _escribir(l)
    return l


def quitar(cual):
    with _lock:
        l = [y for y in lista() if y["id"] != cual]
        _escribir(l)
    return l


def portada(cual):
    """La portada (bytes), o None. Se recuerda mientras la app esté abierta."""
    if not _ID.fullmatch(cual or ""):
        return None
    if cual not in _portadas:
        try:
            u = str(_oembed(cual).get("thumbnail_url") or "")
            # Solo de los servidores de portadas de Spotify, aunque la respuesta diga otra cosa
            if not re.match(r"https://[a-z0-9-]+\.(?:scdn\.co|spotifycdn\.com)/", u):
                return None
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "msfs-live-tracker"}), timeout=8) as r:
                _portadas[cual] = r.read(400000)
        except (SpotifyError, OSError):
            return None
    return _portadas[cual]
