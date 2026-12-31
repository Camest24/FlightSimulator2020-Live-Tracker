"""Vuelos especiales: Navidad, hinchas y tu primer vuelo a un destino.

Lógica pura. Cambian quién sube, cuántos van, lo que comentan y un anuncio; nunca el puntaje, la
ruta ni el horario. El mismo tramo da siempre lo mismo: el azar sale de una semilla del viaje y
no del momento en que se pregunta, para que reiniciar la app no cambie a los pasajeros.
"""
import json
import os
import random

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "especiales.json"), encoding="utf-8") as _f:
    CATALOGO = {k: v for k, v in json.load(_f).items() if not k.startswith("_")}
# La gente de los eventos que pide el piloto (server/eventos.py) habla y se sienta igual que la de un vuelo especial
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "eventos.json"), encoding="utf-8") as _f:
    CATALOGO.update({"evento_" + k: dict(e["gente"], icono=e["icono"], titulo=e["nombre"], detalle=e["detalle"])
                     for k, e in json.load(_f)["eventos"].items()})

UNO_DE_HINCHAS = 40          # 1 de cada 40 vuelos nacionales (con 15 al usuario le pareció mucho)
# Con el pasaporte casi vacío todos los destinos son nuevos: no tendría nada de especial
SELLOS_MIN = 3
MOMENTOS = ("tierra", "crucero", "llegada")


def es_navidad(dia_anio):
    """Del 16 de diciembre al 6 de enero. `dia_anio`: el del sim (1 a 366), que no trae el año:
    en un bisiesto empieza el 15."""
    return isinstance(dia_anio, int) and (dia_anio >= 350 or 1 <= dia_anio <= 6)


def del_vuelo(semilla, dia_anio, nacional, destino_icao, destino, visitados):
    """El especial de un tramo de pasajeros, o None. `visitados`: aeropuertos con sello."""
    rnd = random.Random("especial|%s" % semilla)
    hinchas, turno = rnd.random() < 1.0 / UNO_DE_HINCHAS, rnd.random()
    primero = bool(destino_icao) and len(visitados) >= SELLOS_MIN and destino_icao not in visitados
    if hinchas and nacional:
        return armar("hinchas", destino)
    if es_navidad(dia_anio) and not (primero and turno < 0.5):   # a medias, para que en fiestas salgan los dos
        return armar("navidad", destino)
    return armar("primer_vuelo", destino or destino_icao) if primero else None


def armar(clave, destino=None):
    d = CATALOGO[clave]
    return {"clave": clave, "icono": d["icono"], "titulo": d["titulo"].replace("{destino}", destino or "este destino"),
            "detalle": d["detalle"], "etiqueta": d.get("etiqueta"), "grupo_txt": d.get("grupo_txt"), "destino": destino}


def frases(especial, momento, idioma):
    """Las de ese momento, con el destino puesto; sin destino, solo las que no lo nombran."""
    f = CATALOGO[especial["clave"]]["frases"]
    destino = especial.get("destino")
    return [t.replace("{destino}", destino or "") for t in (f.get(idioma) or f["es"])[momento] if destino or "{destino}" not in t]
