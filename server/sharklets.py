"""
sharklets.py — El dibujo de la punta del ala de tus liveries, para la vista de pasajero.

Las imágenes las saca `sacar-sharklets.bat` (tools/sacar_sharklets.py) y viven en data/sharklets, fuera de git:
son de los autores de las liveries. Sin ellas la vista usa su propio diseño, como siempre.
"""

import json
import os

from server.core import DATA_DIR

CARPETA = os.path.join(DATA_DIR, "sharklets")


def de(avion, aerolinea, titulo=None):
    """{"izq": archivo, "der": archivo, "t": versión} de esa aerolínea en ese avión, o {} si no hay.

    Si hay varias (Viva Aerobus trae la roja y la de mariposas) gana la que tienes cargada en el simulador."""
    ruta = os.path.join(CARPETA, "indice.json")
    try:
        with open(ruta, encoding="utf-8") as f:
            suyas = [g for g in json.load(f) if g["avion"] == avion and g["aerolinea"] == aerolinea]
        if not suyas:
            return {}
        g = next((g for g in suyas if titulo and g.get("titulo") == titulo), suyas[0])
        return {"izq": g["archivos"]["izq"], "der": g["archivos"]["der"], "t": int(os.path.getmtime(ruta))}
    except (OSError, ValueError, KeyError, TypeError):
        return {}
