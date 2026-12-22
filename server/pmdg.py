"""Lee el panel del piloto automático (MCP) del PMDG 737 con su SDK oficial.

Los PMDG no publican su piloto automático en las variables de siempre: mandan un bloque de datos
("client data") y solo si `737_Options.ini` tiene `[SDK] EnableDataBroadcast=1`. python-simconnect
no sabe recibir ese tipo de mensaje, por eso va una conexión propia, como la de live_airways.py.
Se abre al dar una orden y se cierra al terminar: en vuelo normal no gasta nada.
"""
import ctypes
import os
import struct
import threading
import time

NOMBRE = b"PMDG_NG3_Data"
TAMANO = 916                 # sizeof(PMDG_NG3_Data) en el SDK de oct 2022, igual en el 737-700 y el -800
AREA, DEFINICION, PEDIDO = 0x4E473331, 0x4E473332, 1
# La pantalla del CDU del capitán es otro bloque, que pide además `EnableCDUBroadcast.0=1`
CDU = (b"PMDG_NG3_CDU_0", 0x4E473335, 0x4E473338, 2)
COLUMNAS, FILAS = 24, 14
TAMANO_CDU = COLUMNAS * FILAS * 3 + 1
RECV_OPEN, RECV_CLIENT_DATA = 2, 16
CABECERA = 40                # 10 DWORD de SIMCONNECT_RECV_CLIENT_DATA antes de los datos
UNA_VEZ = 1

# Posición y formato de cada dato dentro del bloque (offsetof de PMDG_NG3_SDK.h)
CAMPOS = {"vel": (420, "<f"), "vel_apagada": (424, "<B"), "rumbo": (428, "<H"), "alt": (430, "<H"), "vs": (432, "<h"),
          "vs_apagada": (434, "<B"), "lvl_chg": (446, "<B"), "hdg_sel": (447, "<B"), "vs_luz": (452, "<B"),
          "cmd_a": (453, "<B"), "cmd_b": (455, "<B"), "comb_c": (116, "<f"), "comb_i": (120, "<f"),
          "comb_d": (124, "<f"), "en_kg": (656, "<B"), "con_corriente": (457, "<B"), "modelo": (654, "<H")}


def decodificar(datos):
    """El bloque crudo -> dict, o None si está vacío (el avión no está mandando datos)."""
    if not datos or len(datos) < TAMANO:
        return None
    d = {k: struct.unpack_from(f, datos, pos)[0] for k, (pos, f) in CAMPOS.items()}
    return d if d["modelo"] else None


def decodificar_cdu(datos):
    """Las 14 filas de la pantalla, o None si está apagada. Viene por columnas, 3 bytes por letra."""
    if not datos or len(datos) < TAMANO_CDU or not datos[TAMANO_CDU - 1]:
        return None
    return ["".join(chr(c) if 32 <= c < 127 else " " for c in (datos[(col * FILAS + f) * 3] for col in range(COLUMNAS)))
            for f in range(FILAS)]


class Lector:
    """`with Lector() as l: l.leer()`. leer() da None si el PMDG no contesta."""

    def __init__(self, dll=None):
        if dll is None:
            import SimConnect
            dll = ctypes.WinDLL(os.path.join(os.path.dirname(SimConnect.__file__), "SimConnect.dll"))
        self.dll, self.h = dll, ctypes.c_void_p()
        self._abierto, self._llego, self._datos = threading.Event(), threading.Event(), {}
        self._cb = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p)(self._mensaje)

    def _mensaje(self, p, largo, _ctx):
        try:
            tipo = struct.unpack("<I", ctypes.string_at(p + 8, 4))[0]
            if tipo == RECV_OPEN:
                self._abierto.set()
            elif tipo == RECV_CLIENT_DATA and largo >= CABECERA:
                pedido = struct.unpack("<I", ctypes.string_at(p + 12, 4))[0]
                self._datos[pedido] = ctypes.string_at(p + CABECERA, min(TAMANO_CDU, largo - CABECERA))
                self._llego.set()
        except Exception:
            pass             # una excepción dentro de un callback de C no tiene a dónde ir

    def _esperar(self, evento, segundos):
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            self.dll.SimConnect_CallDispatch(self.h, self._cb, None)
            if evento.is_set():
                return True
            time.sleep(0.02)
        return False

    def __enter__(self):
        d, u = self.dll, ctypes.c_ulong
        if d.SimConnect_Open(ctypes.byref(self.h), b"MSFS Live - PMDG", None, u(0), None, u(0)) != 0:
            raise ConnectionError("SimConnect no abrió")
        if not self._esperar(self._abierto, 3.0):
            self.__exit__()
            raise ConnectionError("SimConnect no contestó")
        for nombre, area, defi, tam in ((NOMBRE, AREA, DEFINICION, TAMANO), CDU[:3] + (TAMANO_CDU,)):
            d.SimConnect_MapClientDataNameToID(self.h, nombre, u(area))
            d.SimConnect_AddToClientDataDefinition(self.h, u(defi), u(0), u(tam), ctypes.c_float(0), u(0))
        return self

    def _pedir(self, area, pedido, defi, segundos):
        u, fin = ctypes.c_ulong, time.monotonic() + segundos
        self._datos.pop(pedido, None)
        self._llego.clear()
        self.dll.SimConnect_RequestClientData(self.h, u(area), u(pedido), u(defi), u(UNA_VEZ), u(0), u(0), u(0), u(0))
        # Puede llegar primero la respuesta atrasada del otro bloque
        while pedido not in self._datos and self._esperar(self._llego, fin - time.monotonic()):
            self._llego.clear()
        return self._datos.get(pedido)

    def leer(self, segundos=1.0):
        return decodificar(self._pedir(AREA, PEDIDO, DEFINICION, segundos))

    def leer_cdu(self, segundos=1.0):
        return decodificar_cdu(self._pedir(CDU[1], CDU[3], CDU[2], segundos))

    def __exit__(self, *_):
        self.dll.SimConnect_Close(self.h)
