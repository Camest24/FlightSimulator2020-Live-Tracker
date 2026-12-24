"""
cine.py — Las películas y la música de la pantalla del asiento.

Todo es libre de verdad: dominio público, o cortos de la Blender Foundation (Creative Commons Atribución).
Viven en Internet Archive. Pasan por este PC porque la pantalla es una textura y el navegador no deja
pintar un video de otro sitio; aquí no se guarda nada. Solo se sirve lo que está en CATALOGO.
"""

import urllib.error
import urllib.parse
import urllib.request

BASE = "https://archive.org/download/"
# id: (ruta en Internet Archive, titulo, año, minutos, de quién es)
PELICULAS = {
    "bunny": ("BigBuckBunny_124/Content/big_buck_bunny_720p_surround.mp4", "Big Buck Bunny", 2008, 10, "Blender Foundation, CC BY 3.0"),
    "sintel": ("Sintel/sintel-2048-stereo.mp4", "Sintel", 2010, 15, "Blender Foundation, CC BY 3.0"),
    "acero": ("Tears-of-Steel/tears_of_steel_720p.mp4", "Tears of Steel", 2012, 12, "Blender Foundation, CC BY 3.0"),
    "llama": ("Caminandes1LlamaDrama/01_llama_drama_1080p.mp4", "Caminandes: Llama Drama", 2013, 2, "Blender Foundation, CC BY 3.0"),
    "elefantes": ("ElephantsDream/ed_1024.mp4", "Elephants Dream", 2006, 11, "Blender Foundation, CC BY 2.5"),
    "luna": ("ATripToTheMoonGeorgeMelies/A Trip to the Moon-George Méliès.mp4", "Le Voyage dans la Lune", 1902, 13, "Georges Méliès, dominio público"),
    "general": ("The_General_Buster_Keaton/The_General.mp4", "The General", 1926, 79, "Buster Keaton, dominio público"),
}
MUSICA = {
    "n92": ("musopen-chopin/Nocturne Op. 9 no. 2 in E flat major.mp3", "Nocturne Op. 9 n.º 2"),
    "n91": ("musopen-chopin/NocturneOp.9No.1InBFlatMinor.mp3", "Nocturne Op. 9 n.º 1"),
    "n272": ("musopen-chopin/NocturneOp27No2.mp3", "Nocturne Op. 27 n.º 2"),
    "p15": ("musopen-chopin/Prelude Op. 28 no. 15.mp3", "Prélude Op. 28 n.º 15"),
    "vals": ("musopen-chopin/Grande Valse Brilliante Op.18 In E flat major.mp3", "Grande valse brillante"),
    "fant": ("musopen-chopin/Fantasie Impromptu Op. 66.mp3", "Fantaisie-Impromptu"),
    "bal1": ("musopen-chopin/Ballade no. 1 - Op. 23.mp3", "Ballade n.º 1"),
    "polo": ("musopen-chopin/PolonaiseOp.53InAFlatMajorheroic.mp3", "Polonaise héroïque"),
}
PASAN = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")


def lista():
    return {"peliculas": [{"id": k, "titulo": v[1], "anio": v[2], "min": v[3], "de": v[4]} for k, v in PELICULAS.items()],
            "musica": [{"id": k, "titulo": v[1], "de": "Chopin"} for k, v in MUSICA.items()]}


def abrir(cual, rango=None):
    """(código, cabeceras, pedazos) de esa película o canción, o None si no está en la lista.
    `rango` es la cabecera Range del navegador: el iPad no reproduce nada sin ella."""
    x = PELICULAS.get(cual) or MUSICA.get(cual)
    if not x:
        return None
    req = urllib.request.Request(BASE + urllib.parse.quote(x[0]), headers={"User-Agent": "msfs-live-tracker"})
    if rango:
        req.add_header("Range", rango)
    try:
        r = urllib.request.urlopen(req, timeout=15)
    except urllib.error.HTTPError as e:
        return e.code, {}, iter(())
    except OSError:
        return 502, {}, iter(())

    def pedazos():
        with r:
            while True:
                try:
                    b = r.read(65536)
                except OSError:                 # se cayó a mitad: el navegador vuelve a pedir desde ahí
                    return
                if not b:
                    return
                yield b
    return r.status, {k: r.headers[k] for k in PASAN if r.headers.get(k)}, pedazos()
