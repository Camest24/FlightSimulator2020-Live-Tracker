"""Ventanilla: el paquete único que recibe la vista de pasajero (server/ventanilla.py)."""
import math
import zlib

import pytest

import app as appmod
from server import ventanilla
from tests import simfalso

PLANO = {"tipo": "A20N", "nombre": "A320neo", "familia": "narrowbody", "alas": {"desde_fila": 9, "hasta_fila": 16},
         "zonas": [{"clase": "j", "filas": 3, "letras": "AC_DF"}, {"clase": "y", "filas": 27, "letras": "ABC_DEF"}]}
VOLANDO = {"connected": True, "sin_posicion": False, "lat": 6.2, "lon": -75.5, "alt": 30000.0, "alt_real": 31000.0, "agl": 24000.0,
           "heading": 90.0, "bank": 5.0, "pitch": 2.0, "gs": 420.0, "on_ground": False, "leido": 1000.0, "zulu_time": 61200, "zulu_dia": 80}


def test_sin_avion_no_inventa_nada():
    assert ventanilla.vuelo({}, {}) == {"ok": True, "hay": False}
    assert ventanilla.vuelo(dict(VOLANDO, sin_posicion=True), {})["hay"] is False
    v = ventanilla.vuelo(dict(VOLANDO, alt_real=None, zulu_time=None), {})
    assert v["alt"] == 30000.0 and v["sol"] is None and v["viaje"]["nm"] is None and v["aire"]["nube"] is None


def test_el_paquete_lleva_el_vuelo_completo():
    v = ventanilla.vuelo(VOLANDO, {"destino_icao": "SKBO", "destino": "Bogotá"}, lambda i: (4.70, -74.15))
    assert v["t"] == 1000.0 and v["alt"] == 31000.0 and v["cabeceo"] == 2.0 and v["cinturones"] is False
    assert 110 < v["viaje"]["nm"] < 130 and v["viaje"]["min"] == round(v["viaje"]["nm"] / 420 * 60)
    assert ventanilla.vuelo(dict(VOLANDO, agl=3000.0), {})["cinturones"] is True
    assert ventanilla.vuelo(dict(VOLANDO, agl=3000.0, cinturones=False), {})["cinturones"] is False


def test_el_sol_sale_por_el_este_y_se_pone_por_el_oeste():
    manana, medio, tarde, noche = (ventanilla.sol(6.2, -75.5, h * 3600 % 86400, 80) for h in (12.5, 17.1, 21.5, 5))
    assert 60 < manana["az"] < 120 and 10 < manana["el"] < 35
    assert medio["el"] > 80
    assert 240 < tarde["az"] < 300 and 10 < tarde["el"] < 35
    assert noche["el"] < -60


def test_la_cabina_trae_a_la_gente_y_los_cargueros_no_tienen_vista():
    pax = {"asientos": {"1A": 3, "14C": -5}, "generos": {"1A": "F"}, "nombres": {"1A": "Ana Ruiz"}, "edades": {"14C": 70}, "vuelo_n": 2, "desembarque": {"asientos_fuera": ["1A"]}}
    c = ventanilla.cabina(PLANO, pax, {"slug": "avianca", "aerolinea": "Avianca"})
    assert c["se_puede"] and c["pasillos"] == 1 and c["ala_filas"] == [9, 16] and c["fuera"] == ["1A"]
    assert c["gente"] == [["14C", None, 70, None], ["1A", "F", None, zlib.crc32(b"Ana Ruiz")]] and c["logo"].endswith("AV.png")
    assert ventanilla.cabina(PLANO, dict(pax, sin_pasajeros=True), {})["se_puede"] is False
    assert ventanilla.cabina(dict(PLANO, familia="avioneta"), pax, {})["se_puede"] is False


def test_el_animo_de_cada_uno_y_el_miedo_en_emergencia():
    c = ventanilla.cabina(PLANO, {"asientos": {"1A": 18, "2A": -18}, "humor": 90, "estado_emergencia": "EMERGENCIA_ACTIVA"}, {})
    assert c["animo"] == {"1A": 100, "2A": 72} and c["emergencia"] is True
    assert ventanilla.cabina(PLANO, {"asientos": {"1A": 0}}, {})["animo"] == {}


def test_el_folleto_va_en_el_idioma_del_avion():
    i = ventanilla.idioma
    assert i("avianca", "N567AV") == "es"            # manda la aerolínea, no la matrícula alquilada
    assert (i("klm", None), i("emirates", None), i("azul", None), i("air_france", None)) == ("nl", "ar", "pt", "fr")
    assert (i(None, "B-1234"), i(None, "JA801A"), i(None, "HK-5321"), i(None, "D-AIMA"), i(None, None)) == ("zh", "ja", "es", "de", "en")
    ap = {"icao": "SKSP", "name": "Gustavo Rojas Pinilla", "city": "San Andrés", "pais": "CO", "elev_ft": "19", "lat": 12.58, "lon": -81.71}
    f = ventanilla.folleto({"aircraft": "A320 B-1234"}, {"destino_icao": "SKSP"}, lambda c: ap)
    assert f["idioma"] == "zh" and f["matricula"] == "B-1234" and f["destino"]["elev_m"] == 6 and f["origen"] is None
    assert ventanilla.folleto({}, {"destino_icao": "XXXX"})["destino"] is None


def test_del_simulador_a_la_ventanilla(cliente, monkeypatch, reloj):
    sim = simfalso.SimFalso(PLANE_PITCH_DEGREES=-math.radians(3), PLANE_ALTITUDE=7100.0, TRAILING_EDGE_FLAPS_LEFT_PERCENT=.5,
                            AMBIENT_IN_CLOUD=1, SPOILERS_LEFT_POSITION=0.0, G_FORCE=1.1, SIM_ON_GROUND=0)   # en el suelo esa nube no se cree
    simfalso.correr_telemetria(monkeypatch, reloj, sim, 3)
    v = cliente.get("/api/ventanilla?cabina=1").get_json()
    assert v["hay"] and round(v["cabeceo"], 2) == 3 and v["alt"] == 7100.0 and v["flaps"] == .5 and v["aire"]["nube"] is True and v["t"]
    assert "cabina" in v and "cabina" not in cliente.get("/api/ventanilla").get_json()


def test_solo_se_espera_lo_que_mueve_al_avion():
    """Cada lectura que se espera cuesta un cuadro del sim. El viento y la fuerza G se esperaban sin
    querer y la posición llegaba a la mitad del ritmo (2026-12-23)."""
    import inspect
    import re
    leidas = set(re.findall(r'_safe_get\(aq, "([A-Z_]+)"\)', inspect.getsource(appmod.telemetry_loop)))
    assert leidas - set(appmod.FRECUENCIA_S) == {"INDICATED_ALTITUDE", "PLANE_HEADING_DEGREES_TRUE", "PLANE_BANK_DEGREES",
                                                 "PLANE_PITCH_DEGREES", "PLANE_ALTITUDE", "GROUND_VELOCITY", "VERTICAL_SPEED"}


def test_luces_de_ciudad_para_la_noche(monkeypatch):
    """La vista prende las luces sola: el mosaico no depende de la hora, y si la NASA no contesta no se guarda vacío."""
    np = pytest.importorskip("numpy")
    from server import noche
    monkeypatch.setattr(noche, "_cache", noche.OrderedDict())
    monkeypatch.setattr(noche, "_nasa", lambda z, x, y: None)
    assert noche.mosaico("ciudad", 8, 75, 124, 0, 1) is None
    foto = np.zeros((256, 256, 3), dtype=np.float32)
    foto[:, 128:] = 250
    monkeypatch.setattr(noche, "_nasa", lambda z, x, y: foto)
    im = noche.Image.open(noche.io.BytesIO(noche.mosaico("ciudad", 8, 75, 124, 0, 1)))
    assert im.mode == "L" and im.getpixel((10, 10)) == 0 and im.getpixel((200, 10)) == 255


def test_el_piso_de_arriba_llega_con_su_numero_de_fila():
    from server import pasajeros
    plano = pasajeros.plano_para("B748")
    c = ventanilla.cabina(plano, {"asientos": {"81A": 0, "14A": 0}}, {})
    assert c["se_puede"] and [z.get("desde") for z in c["zonas"]] == [None, None, None, 81]


def test_las_filas_de_salida_llegan_a_la_vista():
    """Van más separadas y con su letrero; lo que no sea un número de fila no llega."""
    pax = {"asientos": {"1A": 0}}
    assert ventanilla.cabina(dict(PLANO, salidas=[12, "x", 13]), pax, {})["salidas"] == [12, 13]
    assert ventanilla.cabina({k: v for k, v in PLANO.items() if k != "salidas"}, pax, {})["salidas"] == []
