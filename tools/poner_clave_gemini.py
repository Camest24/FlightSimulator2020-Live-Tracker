"""Guarda la clave de Gemini en data/api_keys.env (poner-clave-gemini.bat).

La prueba con Google antes de guardarla y no toca las otras claves del archivo. Nunca la vuelve a
mostrar: ni en la pantalla ni en los errores."""
import json
import os
import re
import sys
import urllib.error
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from server import pasajeros  # noqa: E402

NOMBRE = "GEMINI_API_KEY"


def limpiar(texto):
    """La clave pegada, sin comillas, espacios ni el "GEMINI_API_KEY=" de adelante."""
    t = re.sub(r"[\s\"'\x00-\x1f]", "", str(texto or ""))
    return t[len(NOMBRE) + 1:] if t.upper().startswith(NOMBRE + "=") else t


def parece_clave(clave):
    return bool(re.fullmatch(r"[A-Za-z0-9_.\-]{30,200}", clave))


def probar(clave):
    """(sirve, mensaje). Pide una palabra al mismo modelo que usa la app."""
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % pasajeros.IA_GEMINI_MODEL
    req = urllib.request.Request(url, method="POST", data=json.dumps(
        {"contents": [{"parts": [{"text": "Responde solo: ok"}]}]}).encode("utf-8"), headers={
            "Content-Type": "application/json", "x-goog-api-key": clave, "User-Agent": pasajeros.IA_USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True, "Google acepta la clave."
    except urllib.error.HTTPError as e:
        if e.code == 429:
            return True, "La clave es buena, pero ahora mismo no tiene cupo."
        if e.code in (400, 401, 403):
            return False, "Google no acepta esa clave. Copiala otra vez completa."
        return False, "Google contesto con el error %d. Prueba mas tarde." % e.code
    except OSError:
        return False, "No hay conexion con Google. Revisa el internet."


def guardar(clave, archivo):
    """Cambia o agrega solo la linea de Gemini; lo demas queda igual."""
    lineas = []
    if os.path.isfile(archivo):
        with open(archivo, encoding="utf-8") as f:
            lineas = f.read().splitlines()
    lineas = [x for x in lineas if x.split("=", 1)[0].strip() != NOMBRE] + ["%s=%s" % (NOMBRE, clave)]
    os.makedirs(os.path.dirname(archivo), exist_ok=True)
    tmp = archivo + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    os.replace(tmp, archivo)          # de una vez: si se corta a la mitad, no se pierde la clave de Groq


def main():
    print("\n  Clave de Gemini para el copiloto\n")
    print("  1. Abre https://aistudio.google.com/apikey y crea una clave (es gratis).")
    print("  2. Copiala, pegala aqui con clic derecho y dale Enter.\n")
    print("  OJO: no es la contrasena de tu cuenta de Google. Esa no la escribas aqui.\n")
    clave = limpiar(input("  Clave: "))
    os.system("cls" if os.name == "nt" else "clear")      # que no quede a la vista
    if not clave:
        print("\n  No escribiste nada. No cambie nada.")
        return 1
    if not parece_clave(clave):
        print("\n  Eso no parece una clave de Gemini (son unas 40 letras y numeros). No guarde nada.")
        return 1
    print("\n  Probando la clave con Google...")
    sirve, dice = probar(clave)
    print("  " + dice)
    if not sirve:
        print("  No guarde nada.")
        return 1
    guardar(clave, pasajeros.API_KEYS_FILE)
    print("\n  Listo, quedo guardada en este PC.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
