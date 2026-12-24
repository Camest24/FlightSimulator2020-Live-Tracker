"""
entrega.py — Cómo salen las respuestas hacia el iPad: qué puede guardar el navegador, compresión y conexiones.

El servidor que trae Flask tiene dos problemas para esta app:
- Cierra la conexión después de cada respuesta. Con HTTPS, cada pedido (varios por segundo, todo el vuelo) repetía el
  saludo de seguridad entero: tiempo, procesador y batería del iPad.
- Hace ese saludo en el mismo hilo que recibe a todos. Un aparato que abría la conexión y no la terminaba (el iPad que
  se duerme, un navegador que se adelanta) dejaba la app congelada para todos hasta que se le ocurriera cerrarla.
Aquí la conexión se reusa y cada saludo va en su propio hilo, con límite de tiempo.
"""
import errno
import gzip
import io
import socket
import threading
import time

from flask import request
from werkzeug.exceptions import InternalServerError
from werkzeug.serving import WSGIRequestHandler, make_server

SE_COMPRIME = ("text/", "application/javascript", "application/json", "application/manifest+json", "image/svg+xml")
MINIMO = 1400               # menos que esto cabe en un solo paquete: comprimirlo no gana nada
SALUDO_S = 10               # para terminar el saludo HTTPS
OCIOSA_S = 60               # cuánto se espera el siguiente pedido antes de soltar la conexión
SOBRANTE = 1_000_000        # hasta aquí se lee y se bota lo que nadie leyó de un pedido; más, se cierra
REINTENTO_S = 2             # con el puerto ocupado, cada cuánto se vuelve a pedir

_hechos = {}                # archivos ya comprimidos: ruta -> (etag, bytes)
_lock = threading.Lock()


def preparar(resp):
    """Para `after_request`. Lo que no dice nada (datos en vivo, la página) no se guarda nunca. Los archivos sí, pero
    el navegador pregunta cada vez si cambiaron: nunca sale una versión vieja y no se vuelve a bajar lo mismo."""
    if "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"
    if (resp.status_code == 200 and request.method == "GET" and "Range" not in request.headers
            and "Content-Encoding" not in resp.headers and (resp.mimetype or "").startswith(SE_COMPRIME)
            and (resp.content_length or 0) >= MINIMO):
        resp.vary.add("Accept-Encoding")
        if request.accept_encodings["gzip"] > 0:
            _comprimir(resp)
    return resp


def _comprimir(resp):
    archivo, etag = resp.direct_passthrough, resp.get_etag()[0]
    if archivo and etag:
        with _lock:
            ya = _hechos.get(request.path)
        if ya and ya[0] == etag:
            resp.response.close()        # el archivo que abrió Flask y ya no hace falta
            resp.direct_passthrough = False
            resp.set_data(ya[1])
            resp.headers["Content-Encoding"] = "gzip"
            return
    resp.direct_passthrough = False
    datos = gzip.compress(resp.get_data(), 6 if archivo else 4)
    if archivo and etag:
        with _lock:
            _hechos[request.path] = (etag, datos)
    resp.set_data(datos)
    resp.headers["Content-Encoding"] = "gzip"


class _Cuerpo(io.RawIOBase):
    """Lo que manda el navegador en un pedido, y ni un byte más: lo que sigue ya es el pedido siguiente."""

    def __init__(self, rfile, cuanto):
        self.rfile, self.falta = rfile, cuanto

    def readable(self):
        return True

    def readinto(self, b):
        n = min(len(b), self.falta)
        if n <= 0:
            return 0
        datos = self.rfile.read(n)
        if not datos:
            self.falta = 0
            return 0
        self.falta -= len(datos)
        b[:len(datos)] = datos
        return len(datos)


class Manejador(WSGIRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = OCIOSA_S
    # Sin esto, con la conexión abierta, Windows junta los paquetes chicos y cada respuesta espera hasta 200 ms
    disable_nagle_algorithm = True

    wbufsize = 65536            # cabecera y contenido salen juntos

    def handle(self):
        if self.server.ssl_context is not None:
            try:
                self.request.settimeout(SALUDO_S)
                self.request.do_handshake()
                self.request.settimeout(OCIOSA_S)
            except OSError:          # se arrepintió, no confía en el certificado o se durmió: no hay a quién contestarle
                return
        super().handle()

    def log_error(self, format, *args):
        if not str(format).startswith("Request timed out"):      # se quedó callada: es lo normal
            super().log_error(format, *args)

    def run_wsgi(self):
        if self.headers.get("Expect", "").lower().strip() == "100-continue":
            self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        entorno = self.environ = self.make_environ()
        try:
            largo = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            largo, self.close_connection = 0, True
        cuerpo = None
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True              # por trozos: no se sabe dónde termina
        else:
            cuerpo = _Cuerpo(self.rfile, largo)
            entorno["wsgi.input"], entorno["wsgi.input_terminated"] = io.BufferedReader(cuerpo), True
        estado, empezo, enviado = [], False, 0

        def start_response(status, headers, exc_info=None):
            if exc_info and empezo:
                raise exc_info[1].with_traceback(exc_info[2])
            estado[:] = [status, headers]
            return escribir

        def cabeza():
            nonlocal empezo
            empezo = True
            codigo, _, texto = estado[0].partition(" ")
            codigo, nombres = int(codigo), {k.lower() for k, _ in estado[1]}
            # Si no dice cuánto mide, el final se marca cerrando
            if "content-length" not in nombres and codigo not in (204, 304) and self.command != "HEAD":
                self.close_connection = True
            if cuerpo is not None and cuerpo.falta > SOBRANTE:
                self.close_connection = True
            self.send_response(codigo, texto)
            for k, v in estado[1]:
                self.send_header(k, v)
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()

        def escribir(datos):
            nonlocal enviado
            if not empezo:
                cabeza()
            if datos and self.command != "HEAD":
                enviado += len(datos)
                self.wfile.write(datos)
                self.wfile.flush()

        def atender(app):
            salida = app(entorno, start_response)
            try:
                for datos in salida:
                    escribir(datos)
                if not empezo:
                    cabeza()
                # Un video que se cortó a la mitad: hay que cerrar, o el navegador espera para siempre lo que falta
                dijo = {k.lower(): v for k, v in estado[1]}.get("content-length")
                if self.command != "HEAD" and dijo is not None and int(dijo) != enviado and not estado[0].startswith("304"):
                    self.close_connection = True
            finally:
                if hasattr(salida, "close"):
                    salida.close()

        try:
            atender(self.server.app)
            self.wfile.flush()
            while cuerpo is not None and cuerpo.falta and not self.close_connection:
                if not cuerpo.read(min(65536, cuerpo.falta)):
                    self.close_connection = True
        except (ConnectionError, TimeoutError) as e:
            self.close_connection = True
            self.connection_dropped(e, entorno)
        except Exception as e:
            self.close_connection = True
            if not empezo:
                try:
                    atender(InternalServerError())
                    self.wfile.flush()
                except Exception:
                    pass
            self.server.log("error", "Error al responder %s: %r", self.path, e)


def _puerto(host, port):
    """El puerto, para esta copia sola. Tal como lo pide Flask, Windows deja que dos programas escuchen en el mismo
    y reparte los pedidos entre los dos: el iPad veía a ratos una app y a ratos la otra."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind((host, port))
        s.listen(128)
    except OSError:
        s.close()
        raise
    return s


def crear(app, host, port, ssl_context=None):
    with _puerto(host, port) as s:              # el servidor se queda con un duplicado
        srv = make_server(host, port, app, threaded=True, request_handler=Manejador, ssl_context=ssl_context, fd=s.fileno())
    srv.server_name, srv.server_port = srv.server_address[:2]      # recibiéndolo ya abierto, werkzeug no los pone
    if ssl_context is not None:
        srv.socket.do_handshake_on_connect = False       # el saludo lo hace cada hilo (Manejador.setup)
    return srv


def servir(app, host, port, ssl_context=None):
    """Lo mismo que `app.run`, sin el modo de desarrollo: ese muestra el código por dentro a toda la red si algo falla."""
    app.config["TEMPLATES_AUTO_RELOAD"] = True           # como antes: un cambio en la plantilla se ve al recargar
    avisado = False
    while True:
        try:
            srv = crear(app, host, port, ssl_context)
            break
        except OSError as e:
            if e.errno not in (errno.EADDRINUSE, errno.EACCES):
                raise
            # No se cierra: con la de prueba abierta y MSFS volando, el vuelo se sigue anotando igual
            if not avisado:
                print("El puerto %d lo tiene otro programa (¿quedó abierta la de prueba?). Sigo funcionando y entro "
                      "apenas lo suelte." % port, flush=True)
                avisado = True
            time.sleep(REINTENTO_S)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
