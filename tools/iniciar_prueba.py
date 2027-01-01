"""El menú de iniciar-prueba.bat: se escoge qué probar y el navegador se abre solo en esa página.

    python tools/iniciar_prueba.py             el menú
    python tools/iniciar_prueba.py spotting    directo, por el `id` de tools/pruebas.json ("ultimo" también vale)

Las opciones viven en tools/pruebas.json. `ultimo` es lo que quedó por mostrarle al usuario en la entrega más reciente:
se cambia en cada entrega y sale con Enter. Cada prueba tiene:
    pagina      lo que se abre. `/?abre=pasaporte` entra directo a esa pestaña del modo aerolínea; `/?abre=#id` toca ese botón
    acciones    botones del avión de prueba que se tocan antes de abrir, p. ej. [["saltar", "vuelo"]]
    programa    si no corre sobre prueba_cabina.py (la demo, el avión quieto)

El servidor corre aparte y lo que escribe va a data/prueba/servidor.log: con un pedido cada 100 ms el menú no se alcanzaba a leer.
Por eso se puede pasar de una prueba a otra sin volver a arrancar, salvo que cambie el programa.
"""
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
LISTA = os.path.join(AQUI, "pruebas.json")
REGISTRO = os.path.join(RAIZ, "data", "prueba", "servidor.log")
PUERTO = 5001
PRUEBA = ["tools/prueba_cabina.py"]
_SIN_REVISAR = ssl._create_unverified_context()       # solo para hablar con este mismo PC: el certificado es hecho en casa


def leer(ruta=None):
    with open(ruta or LISTA, encoding="utf-8") as f:
        d = json.load(f)
    return d.get("ultimo"), d["pruebas"]


def escoger(texto, ultimo, pruebas):
    """Lo que se escribió en el menú -> la prueba, o None si no se entiende. Enter es `ultimo`."""
    t = (texto or "").strip().lower()
    if t in ("", "ultimo", "último"):
        return ultimo or pruebas[0]
    if t.isdigit():
        return pruebas[int(t) - 1] if 1 <= int(t) <= len(pruebas) else None
    return next((p for p in pruebas if p["id"] == t), None)


def enlace(base, pagina):
    return base + urllib.parse.quote(pagina, safe="/?&=#%:,")


# ----------------------------------------------------------------------------
# El puerto: no cerrarle al usuario la app de verdad en pleno vuelo
# ----------------------------------------------------------------------------

def ocupantes(puerto):
    """[(pid, línea de comando)] de lo que escucha en ese puerto."""
    sale = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace").stdout
    pids = {m.group(1) for m in re.finditer(r"^\s*TCP\s+\S+:%d\s+\S+:0\s+\S+\s+(\d+)\s*$" % puerto, sale, re.M)}
    r = []
    for pid in sorted(pids - {"0"}):
        q = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process -Filter 'ProcessId=%s').CommandLine" % pid],
                           capture_output=True, text=True, errors="replace")
        r.append((int(pid), q.stdout.strip()))
    return r


def es_de_prueba(linea):
    return any(n in linea for n in ("prueba_cabina.py", "demo_medellin.py")) or ("app.py" in linea and "--debug" in linea)


def despejar(puerto, preguntar=input):
    """Cierra una prueba vieja sin preguntar; cualquier otra cosa (la app con MSFS) solo si el usuario dice que sí."""
    for pid, linea in ocupantes(puerto):
        if not es_de_prueba(linea):
            que = "la app de verdad (la de volar con MSFS)" if "app.py" in linea else "otro programa: " + (linea or "pid %d" % pid)
            if preguntar("\n  Está abierta %s.\n  ¿La cierro para hacer la prueba? (s/n): " % que).strip().lower() not in ("s", "si", "sí"):
                return False
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    return True


# ----------------------------------------------------------------------------
# El servidor
# ----------------------------------------------------------------------------

class Servidor:
    def __init__(self, extra=()):
        self.p, self.programa, self.base, self.extra = None, None, None, list(extra)

    def vivo(self):
        return self.p is not None and self.p.poll() is None

    def cerrar(self):
        if self.vivo():          # con /T: la demo se reinicia sola y deja un hijo
            subprocess.run(["taskkill", "/PID", str(self.p.pid), "/T", "/F"], capture_output=True)
            self.p.wait(10)
        self.p = self.base = None

    def arrancar(self, programa, preguntar=input):
        """True si quedó contestando. Si ya corre ese mismo programa no hace nada."""
        if self.vivo() and self.programa == programa and self.base:
            return True
        self.cerrar()
        if not despejar(PUERTO, preguntar):
            return False
        os.makedirs(os.path.dirname(REGISTRO), exist_ok=True)
        with open(REGISTRO, "wb") as f:
            self.p = subprocess.Popen([sys.executable, "-u", os.path.join(RAIZ, programa[0])] + programa[1:] + self.extra, cwd=RAIZ,
                                      stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.programa = programa
        limite = time.monotonic() + 90
        while time.monotonic() < limite and self.vivo():
            for proto in ("https", "http"):
                try:
                    urllib.request.urlopen("%s://localhost:%d/static/favicon-no" % (proto, PUERTO), timeout=3, context=_SIN_REVISAR if proto == "https" else None)
                except urllib.error.HTTPError:
                    pass                     # contestó, aunque sea «eso no existe»: ya está arriba
                except (OSError, ValueError):
                    continue
                except Exception:            # http contra un puerto https devuelve basura, no un error de red
                    continue
                self.base = "%s://localhost:%d" % (proto, PUERTO)
                return True
            time.sleep(.3)
        return False

    def tocar(self, accion, valor=None, espera=25):
        """Un botón del avión de prueba. Los aeropuertos cargan después de la página, así que insiste un rato. Devuelve el motivo si no se pudo."""
        pide = urllib.request.Request(self.base + "/prueba/accion", json.dumps({"accion": accion, "valor": valor}).encode(), {"Content-Type": "application/json"})
        limite, motivo = time.monotonic() + espera, None
        while True:
            try:
                with urllib.request.urlopen(pide, timeout=10, context=_SIN_REVISAR if self.base.startswith("https") else None) as r:
                    d = json.load(r)
                if d.get("ok"):
                    return None
                motivo = d.get("motivo") or "no quiso"
            except (OSError, ValueError) as e:
                motivo = str(e)
            if time.monotonic() > limite:
                return motivo
            time.sleep(1)

    def final_del_registro(self, n=12):
        try:
            with open(REGISTRO, encoding="utf-8", errors="replace") as f:
                return "".join(f.readlines()[-n:])
        except OSError:
            return ""


def probar(srv, prueba, abrir=webbrowser.open, preguntar=input):
    """Arranca lo que haga falta y abre la página. True si se abrió."""
    print("\n  Abriendo: %s..." % prueba["titulo"], flush=True)
    if not srv.arrancar(list(prueba.get("programa") or PRUEBA), preguntar):
        if srv.p is not None:
            print("\n  No arrancó. Lo último que dijo:\n\n" + srv.final_del_registro())
        return False
    for a in prueba.get("acciones") or ():
        motivo = srv.tocar(*a)
        if motivo:
            print("  El avión de prueba no pudo (%s): %s" % (" ".join(map(str, a)), motivo))
    url = enlace(srv.base, prueba["pagina"])
    abrir(url)
    print("  Listo: " + url)
    for m in prueba.get("mira") or ():
        print("    - " + m)
    return True


def pintar(ultimo, pruebas, abierta):
    print("\n  MSFS Live - ¿qué quieres probar?   (avión de mentira: no toca tu historial)\n")
    if ultimo:
        print("   Enter  LO NUEVO: " + ultimo["titulo"])
    for i, p in enumerate(pruebas, 1):
        print("   %5d  %-36s %s%s" % (i, p["titulo"], p.get("que", ""), "   <- abierta" if p is abierta else ""))
    print("   %5d  Salir" % 0)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    directo = next((a for a in args if not a.startswith("-")), None)
    srv, abierta = Servidor([a for a in args if a.startswith("-")]), None
    try:
        while True:
            ultimo, pruebas = leer()          # cada vez: si cambia con la ventana abierta, sale lo nuevo
            if directo is None:
                pintar(ultimo, pruebas, abierta and next((p for p in pruebas if p["id"] == abierta), None))
                texto = input("\n  Número: ")
            else:
                texto, directo = directo, None
            if texto.strip().lower() in ("0", "salir"):
                return 0
            prueba = escoger(texto, ultimo, pruebas)
            if not prueba:
                print("\n  Esa opción no existe.")
            elif probar(srv, prueba):
                abierta = prueba.get("id")
    except (KeyboardInterrupt, EOFError):
        return 0
    finally:
        srv.cerrar()


if __name__ == "__main__":
    sys.exit(main())
