"""
sharklets.py — El dibujo de la punta del ala de tus liveries, para la vista de pasajero.

Las imágenes las saca `sacar-sharklets.bat` (tools/sacar_sharklets.py) y viven en data/sharklets, fuera de git:
son de los autores de las liveries. Sin ellas la vista usa su propio diseño, como siempre.
"""

import json
import os

from server.core import DATA_DIR

CARPETA = os.path.join(DATA_DIR, "sharklets")


# Si no hay del mismo A330 sirve el del otro: es la misma aerolínea, y es mejor que un diseño inventado
PARIENTE = {"a330": "a330neo", "a330neo": "a330"}


def de(avion, aerolinea, titulo=None):
    """{"izq": archivo, "der": archivo, "t": versión, "cimitarra": color o None} de esa aerolínea en ese avión, o {} si no hay.

    Si hay varias (Viva Aerobus trae la roja y la de mariposas) gana la que tienes cargada en el simulador."""
    ruta = os.path.join(CARPETA, "indice.json")
    try:
        with open(ruta, encoding="utf-8") as f:
            todas = [g for g in json.load(f) if g["aerolinea"] == aerolinea]
        suyas = [g for g in todas if g["avion"] == avion] or [g for g in todas if g["avion"] == PARIENTE.get(avion)]
        if not suyas:
            return {}
        g = next((g for g in suyas if titulo and g.get("titulo") == titulo), suyas[0])
        return {"izq": g["archivos"]["izq"], "der": g["archivos"]["der"], "t": int(os.path.getmtime(ruta)),
                "cimitarra": g.get("cimitarra")}  # color de la aletica de abajo del 737 de punta partida
    except (OSError, ValueError, KeyError, TypeError):
        return {}
