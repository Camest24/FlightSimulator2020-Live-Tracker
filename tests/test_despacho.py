"""Pruebas del despacho de aerolínea (Etapa A del plan de cabina).

server/flota.py (tu flota), server/despacho.py (reglas, generador, rotación, puntualidad),
el enganche con el historial y las rutas /api/despacho*. Sin MSFS, sin internet y sin
tocar data/ (conftest apunta despacho.ESTADO_FILE y FLOTA_FILE a una carpeta temporal).
"""
import json
import os

import pytest

from server import despacho, flight_store, flota
from server.core import route, state

# Una flota de prueba con todos los tipos que usa el usuario.
FLOTA_TXT = """# prueba
Avianca | A320neo | FBW A320 Avianca N765AV
Avianca | A330-300 | PMP A330 Avianca
Avianca | Boeing 787-8 | Kuro 787 Avianca
LATAM | A20N | FBW A320NX LATAM PR-XBI
JetSMART | A320neo | FBW A320NX JetSMART CC-AWX
Satena | ATR 72-600 | ATR72-600 SATENA
Satena | ATR 42-600 | ATR-42-600_SATENA
Satena | Embraer 170 | Virtualcol E170 Satena
ACES | 737-800 | PMDG 737-800 ACES Colombia
"""


@pytest.fixture
def mi_flota():
    entradas, errores = flota.leer_texto(FLOTA_TXT)
    assert errores == []
    return flota.resumen(entradas)


# ---------------------------------------------------------------------------
# Flota (A1, A2)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("atc,titulo,esperado", [
    ("Avianca", "", "avianca"),
    ("AVIANCA", "Airbus A320", "avianca"),
    ("ROCKSMART", "", "jetsmart"),
    ("TAM", "", "latam"),
    ("AEROREPUBLICA", "PMDG 737-800 WINGO", "wingo"),
    ("", "FBW A320NX JetSMART CC-AWX", "jetsmart"),
    ("", "Airbus A330-300 Avianca Cargo N332QT", "avianca_cargo"),
    ("Avianca", "Airbus A330-300 Avianca Cargo", "avianca_cargo"),  # la librea de carga gana
    ("", "ATR72-600 SATENA", "satena"),
    ("", "Asobo A320neo House", None),
    ("Aerolíneas Argentinas", "", "aerolineas_argentinas"),
])
def test_identificar_aerolinea(atc, titulo, esperado):
    assert flota.identificar(atc, titulo) == esperado


@pytest.mark.parametrize("texto,tipo", [
    ("Airbus A320neo", "A20N"), ("A32NX", "A20N"), ("FBW A320NX JetSMART", "A20N"),
    ("Airbus A321", "A321"), ("Boeing 737-800", "B738"), ("PMDG 737-700BBJ", "B737"),
    ("ATR 72-600", "AT76"), ("ATR-42-600_SATENA", "AT46"), ("Embraer 175", "E175"),
    ("Airbus A330-900neo", "A339"), ("Airbus A330-200", "A332"), ("Airbus A330-300 / P2F", "A333"),
    ("Airbus A350-900", "A359"), ("Boeing 747-8i / 8F", "B748"), ("Boeing 747-400", "B744"),
    ("Boeing 787-10", "B78X"), ("Boeing 787-8", "B788"), ("Boeing 777-300ER", "B77W"),
    ("Beechcraft King Air 350", "B350"), ("a20n", "A20N"), ("Antonov An-225", None),
])
def test_normalizar_tipo(texto, tipo):
    assert flota.normalizar_tipo(texto) == tipo


def test_leer_formato_pipe_con_errores_por_linea():
    txt = ("Avianca | A320neo | Librea 1\n"
           "Avianca | A320neo | Librea 1\n"       # repetida: cuenta una vez
           "Satena | Zeppelin | Librea X\n"       # tipo desconocido
           "Solo dos | partes\n"
           "Mi Aerolínea Inventada | 737-800 | Algo\n")
    entradas, errores = flota.leer_texto(txt)
    assert [(e["aerolinea"], e["tipo"]) for e in entradas] == [
        ("avianca", "A20N"), ("mi_aerolinea_inventada", "B738")]
    assert entradas[1]["aerolinea_nombre"] == "Mi Aerolínea Inventada"
    assert len(errores) == 2
    assert errores[0].startswith("línea 3") and errores[1].startswith("línea 4")


def test_leer_seccion_aerolineas_del_txt_del_usuario():
    txt = ("﻿MIS AVIONES Y AEROLÍNEAS\n\n=== AVIONES (2) ===\n\n- Airbus A320neo\n"
           "    Avianca, LATAM\n- ATR 72-600\n\n=== AEROLÍNEAS (3) ===\n\n"
           "- Avianca: Airbus A320neo, Airbus A330-200\n- Satena: ATR 42-600, ATR 72-600\n"
           "- LATAM: Airbus A320neo\n")
    entradas, errores = flota.leer_texto(txt)
    assert errores == []
    r = flota.resumen(entradas)
    assert set(r["avianca"]["tipos"]) == {"A20N", "A332"}
    assert set(r["satena"]["tipos"]) == {"AT46", "AT76"}
    assert r["latam"]["tipos"] == {"A20N": []}   # sin libreas: el formato no las trae


def test_generar_flota_desde_disco(tmp_path):
    def librea(paquete, cfg):
        d = tmp_path / "Community" / paquete / "SimObjects" / "Airplanes" / "x"
        d.mkdir(parents=True)
        (d / "aircraft.cfg").write_text(cfg, encoding="utf-8")
    librea("fbw-jetsmart", '[GENERAL]\nui_type = "A320neo"\n[FLTSIM.0]\n'
                           'title = "FBW A320NX JetSMART CC-AWX"\natc_airline = ""\n')
    librea("satena", '[FLTSIM.0]\ntitle = "ATR72-600 SATENA"\nui_type = ATR 72-600\n'
                     'atc_airline = "SATENA72"\natc_id = "SATENA72"\natc_flight_number = "SATENA72"\n')
    librea("rara", '[FLTSIM.0]\ntitle = "Avión de prueba"\nui_type = "A320"\natc_airline = ""\n')
    librea("otra", '[FLTSIM.0]\ntitle = "Boeing 737-800 Fly Dubai"\nui_type = "737-800"\n'
                   'atc_airline = "Dubai"\n')
    entradas, n = flota.generar_desde_disco([str(tmp_path / "Community")])
    assert n == 4
    got = sorted((e["aerolinea"], e["tipo"]) for e in entradas)
    assert got == [("dubai", "B738"), ("jetsmart", "A20N"), ("satena", "AT76")]
    ruta = str(tmp_path / "flota.txt")
    flota.escribir(ruta, entradas)
    releidas, errores = flota.leer(ruta)
    assert errores == [] and len(releidas) == 3   # lo que se escribe se vuelve a leer igual


# ---------------------------------------------------------------------------
# Redes de rutas (A4)
# ---------------------------------------------------------------------------

def test_cada_aeropuerto_de_las_redes_existe_y_tiene_pista():
    for slug, red in despacho.REDES.items():
        assert slug in flota.AEROLINEAS, slug
        for base, destinos in red["bases"].items():
            for icao in [base, *destinos]:
                a = despacho.AEROPUERTOS.get(icao)
                assert a, "%s: %s no está en aeropuertos_redes.json" % (slug, icao)
                assert a["pista_max_m"] > 0, icao
            assert destinos, base


def test_destinos_red_en_los_dos_sentidos():
    desde_bog = despacho.destinos_red("satena", "SKBO")
    assert "SKUI" in desde_bog and "SKMD" in desde_bog
    assert despacho.destinos_red("satena", "SKUI") == {"SKBO": 2, "SKMD": 2}
    assert despacho.destinos_red("satena", "SKRG") == {}
    assert despacho.destinos_red("aerolinea_sin_red", "SKBO") == {}


# ---------------------------------------------------------------------------
# Reglas avión ↔ ruta (A5)
# ---------------------------------------------------------------------------

def _ap(i):
    return despacho.aeropuerto(i)


def test_reglas_basicas():
    assert despacho.puede_volar("A20N", _ap("SKRG"), _ap("SKBO")) == (True, None)
    ok, motivo = despacho.puede_volar("AT76", _ap("SKRG"), _ap("KMIA"))
    assert not ok and "alcance" in motivo
    ok, motivo = despacho.puede_volar("A333", _ap("SKBO"), _ap("SKRG"))
    assert not ok and "corto" in motivo
    ok, motivo = despacho.puede_volar("A20N", _ap("SKBO"), _ap("SKUI"))  # Quibdó: 1400 m
    assert not ok and "pista" in motivo
    assert despacho.puede_volar("AT76", _ap("SKBO"), _ap("SKUI"))[0]


def test_miles_de_asignaciones_ninguna_rompe_una_regla(mi_flota):
    posiciones = {"avianca": ["SKBO", "SKRG", "SKCL"], "latam": ["SKBO", "SKRG"],
                  "jetsmart": ["SKRG", "SKBO"], "satena": ["SKBO", "SKMD", "SKCL", "SKSP"]}
    n = 0
    for semilla in range(400):
        for slug, poss in posiciones.items():
            pos = poss[semilla % len(poss)]
            v = despacho.generar_viaje(slug, pos, mi_flota, semilla, hora_sim=8 * 3600)
            assert v["tipo"] in mi_flota[slug]["tipos"]          # nunca un avión que no tienes
            assert v["librea"] in mi_flota[slug]["tipos"][v["tipo"]]
            assert v["tramos"] and v["tramos"][0]["origen"] == pos
            for a, b in zip(v["tramos"], v["tramos"][1:]):
                assert b["origen"] == a["destino"]               # los tramos encadenan
            assert sum(t["bloque_min"] for t in v["tramos"][1:]) <= despacho.MAX_BLOQUE_DIA_MIN
            for t in v["tramos"]:
                assert despacho.puede_volar(v["tipo"], _ap(t["origen"]), _ap(t["destino"]))[0]
                assert t["destino"] in despacho.destinos_red(slug, t["origen"])
                n += 1
    assert n > 3000


# ---------------------------------------------------------------------------
# Generador (A6)
# ---------------------------------------------------------------------------

def test_misma_semilla_mismo_viaje(mi_flota):
    a = despacho.generar_viaje("avianca", "SKRG", mi_flota, 42, hora_sim=36000)
    b = despacho.generar_viaje("avianca", "SKRG", mi_flota, 42, hora_sim=36000)
    assert a == b
    distintos = {json.dumps(despacho.generar_viaje("avianca", "SKRG", mi_flota, s)["tramos"])
                 for s in range(30)}
    assert len(distintos) > 5


def test_tiempo_disponible(mi_flota):
    for s in range(100):
        v = despacho.generar_viaje("jetsmart", "SKRG", mi_flota, s, minutos=90)
        tipo = v["tipo"]
        total = sum(t["bloque_min"] for t in v["tramos"])
        total += despacho.escala_min("jetsmart", tipo) * (len(v["tramos"]) - 1)
        assert total <= 90 + despacho.escala_min("jetsmart", tipo)
        assert v["tramos"][0]["bloque_min"] <= 90
    with pytest.raises(despacho.DespachoError, match="quepan en 20 min"):
        despacho.generar_viaje("jetsmart", "SKRG", mi_flota, 1, minutos=20)


def test_horario_y_numeros_de_vuelo(mi_flota):
    v = despacho.generar_viaje("latam", "SKBO", mi_flota, 3, hora_sim=10 * 3600 + 7 * 60)
    t0 = v["tramos"][0]
    assert t0["std"] == 10 * 3600 + 15 * 60      # 10:07 + 10 min, al 5 más cercano -> 10:15
    assert t0["sta"] == t0["std"] + t0["bloque_min"] * 60
    if len(v["tramos"]) > 1:
        assert v["tramos"][1]["std"] >= t0["sta"]  # sale después de llegar (más la escala)
        n0 = int(t0["vuelo"].split()[1])
        assert v["tramos"][1]["vuelo"] == "LA %d" % (n0 + 1)
    assert t0["vuelo"].startswith("LA ")


def test_mensajes_de_error(mi_flota):
    with pytest.raises(despacho.DespachoError, match="No tienes aviones de Wingo"):
        despacho.generar_viaje("wingo", "SKBO", mi_flota, 1)
    with pytest.raises(despacho.DespachoError, match="Satena no opera desde SKRG"):
        despacho.generar_viaje("satena", "SKRG", mi_flota, 1)
    with pytest.raises(despacho.DespachoError, match="No conozco el aeropuerto XXXX"):
        despacho.generar_viaje("satena", "XXXX", mi_flota, 1)


def test_aerolinea_sin_red_usa_respaldo(mi_flota):
    # ACES no tiene red cargada (Copa sí desde 2026-12-21): vuela a aeropuertos de la misma región ICAO.
    def respaldo(icao):
        return {"SKBO": 2, "SKCG": 2, "SKSP": 1}
    v = despacho.generar_viaje("aces", "SKRG", mi_flota, 5, respaldo=respaldo)
    assert v["sin_red"] and v["tramos"]
    nav = [{"icao": "SKBO", "type": "large_airport"}, {"icao": "SKMD", "type": "medium_airport"},
           {"icao": "SKZZ", "type": "small_airport"}, {"icao": "KMIA", "type": "large_airport"}]
    assert despacho.destinos_respaldo("SKRG", nav) == {"SKBO": 2, "SKMD": 1}


# ---------------------------------------------------------------------------
# Rotación (A7) y puntualidad (A10)
# ---------------------------------------------------------------------------

def _asignar(est, mi_flota, slug="satena", pos="SKBO", semilla=7, hoy="2026-12-17"):
    return despacho.asignar(est, slug, pos, mi_flota, hoy, semilla, hora_sim=10 * 3600)


def test_cambios_por_dia(mi_flota):
    est = _asignar(despacho.estado_vacio(), mi_flota)
    assert est["cambios_usados"] == 0 and despacho.viaje_activo(est)
    est = _asignar(est, mi_flota, semilla=8)                 # cambiar el viaje: gasta el cambio
    assert est["cambios_usados"] == 1
    with pytest.raises(despacho.DespachoError, match="cambio de hoy"):
        _asignar(est, mi_flota, semilla=9)
    est = _asignar(est, mi_flota, semilla=9, hoy="2026-12-18")  # día nuevo: vuelve a haber
    assert est["cambios_usados"] == 1 and est["dia"] == "2026-12-18"
    est = despacho.cancelar(est)
    assert not despacho.viaje_activo(est)
    assert _asignar(est, mi_flota, semilla=10, hoy="2026-12-18")["cambios_usados"] == 1


def _vuelo(t, despegue=None, minutos=None, a=None):
    return {"id": 1, "from_icao": t["origen"], "to_icao": a or t["destino"],
            "takeoff_sim_local": despegue, "flight_min": minutos, "landing_fpm": -150}


def test_tramo_hecho_mueve_la_posicion_y_mide_la_puntualidad(mi_flota):
    est = _asignar(despacho.estado_vacio(), mi_flota)
    t = est["viaje"]["tramos"][0]
    vuela = t["bloque_min"] - 20
    # Despega 10 min después de la salida programada: llega antes de la hora + 15.
    est2, info = despacho.al_archivar(est, _vuelo(t, t["std"] + 600, vuela))
    assert info["vuelo"] == t["vuelo"] and info["a_tiempo"] is True and not info["desviado"]
    assert est2["posicion"] == t["destino"] and est2["tramo"] == 1
    assert est2["viaje"]["tramos"][0]["estado"] == "hecho"
    assert est["tramo"] == 0                                  # el original no se tocó
    # Despega una hora tarde: retrasado.
    _, info = despacho.al_archivar(est, _vuelo(t, t["std"] + 3600, vuela))
    assert info["a_tiempo"] is False and info["retraso_min"] > 15


def test_puntualidad_cruzando_medianoche():
    assert despacho._dif_reloj_min(10 * 60, 86400 - 10 * 60) == 20
    assert despacho._dif_reloj_min(86400 - 10 * 60, 10 * 60) == -20


def test_desvio_y_vuelo_ajeno(mi_flota):
    est = _asignar(despacho.estado_vacio(), mi_flota)
    t = est["viaje"]["tramos"][0]
    # Un paseo desde otro aeropuerto no toca el viaje.
    est2, info = despacho.al_archivar(est, {"from_icao": "SKRG", "to_icao": "SKRG"})
    assert info is None and est2["tramo"] == 0
    # Sale del origen pero aterriza en otro lado: desvío, se cancela el resto.
    est3, info = despacho.al_archivar(est, _vuelo(t, a="SKCL"))
    assert info["desviado"] and est3["posicion"] == "SKCL"
    assert not despacho.viaje_activo(est3)
    assert all(x["estado"] == "cancelado" for x in est3["viaje"]["tramos"][1:])


def test_alias_de_codigo_lima():
    # MSFS y la red dicen SPJC; OurAirports (y por lo tanto el historial) dice SPIM.
    assert despacho._mismo_aeropuerto("SPIM", "SPJC")
    assert not despacho._mismo_aeropuerto("SKBO", "SKRG")


def test_archivar_un_vuelo_avanza_el_despacho(mi_flota, nav_colombia, reloj):
    est = _asignar(despacho.estado_vacio(), mi_flota, slug="latam", pos="SKRG", semilla=11)
    despacho.guardar(est)
    t = est["viaje"]["tramos"][0]
    o, d = despacho.aeropuerto(t["origen"]), despacho.aeropuerto(t["destino"])
    pasos = 300  # menos de 5 NM entre puntos: si no, el historial los toma por saltos
    for k in range(pasos + 1):
        f = k / pasos
        route.append([o["lat"] + (d["lat"] - o["lat"]) * f, o["lon"] + (d["lon"] - o["lon"]) * f, 10000])
    state["flight_start"] = reloj.time() - 3600
    assert flight_store.archive_flight_to_history()
    entrada = flight_store.read_history()[-1]
    assert entrada["despacho"]["vuelo"] == t["vuelo"]
    assert despacho.cargar()["posicion"] == t["destino"]
    # Y queda en la hoja de servicio (Etapa D), con el tipo de avión del viaje
    from server import servicio
    hoja = servicio.hoja(flight_store.read_history())
    assert hoja["totales"]["vuelos"] == 1 and hoja["ultimos"][0]["vuelo"] == t["vuelo"]
    assert entrada["despacho"]["tipo"] and hoja["aviones"][0]["tipo"] == entrada["despacho"]["tipo"]
    # Lleva de qué piloto es, y la hoja de otro piloto no lo cuenta (Etapa F)
    assert entrada["despacho"]["perfil"] == "p1"
    assert servicio.hoja(flight_store.read_history(), perfil="p2", primero="p1")["totales"]["vuelos"] == 0
    assert servicio.hoja(flight_store.read_history(), perfil="p1", primero="p1")["totales"]["vuelos"] == 1
    assert os.path.dirname(despacho.ESTADO_FILE) != os.path.join(os.getcwd(), "data")


# ---------------------------------------------------------------------------
# Rutas /api/despacho*
# ---------------------------------------------------------------------------

def test_api_sin_flota(cliente):
    r = cliente.get("/api/despacho").get_json()
    assert r["ok"] and r["flota"]["existe"] is False and r["estado"]["viaje"] is None
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": "satena", "posicion": "SKBO"}).get_json()
    assert r["ok"] is False and "No tienes aviones" in r["motivo"]


def test_api_asignar_y_cancelar(cliente):
    with open(despacho.FLOTA_FILE, "w", encoding="utf-8") as f:
        f.write(FLOTA_TXT)
    r = cliente.get("/api/despacho").get_json()
    slugs = [a["slug"] for a in r["flota"]["aerolineas"]]
    assert slugs[:4] == ["avianca", "jetsmart", "latam", "satena"]  # con red, primero
    assert "aces" in slugs
    r = cliente.post("/api/despacho/asignar",
                     json={"aerolinea": "satena", "posicion": "skbo", "minutos": "180"}).get_json()
    assert r["ok"], r
    v = r["estado"]["viaje"]
    assert v["aerolinea"] == "satena" and v["tramos"][0]["origen"] == "SKBO"
    assert os.path.exists(despacho.ESTADO_FILE)
    r = cliente.post("/api/despacho/cancelar").get_json()
    assert r["estado"]["viaje"] is None
    # Cancelado sin volar ningún tramo, el viaje no lo dejó contratado (2026-12-17)
    assert r["perfil"]["aerolinea"] is None
    # El viaje deja al piloto contratado por Satena (Etapa F): ya no vuela para otra
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": "satena", "posicion": "SKBO"}).get_json()
    assert r["ok"] and r["perfil"]["aerolinea"] == "satena"
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": "avianca", "posicion": "SKBO"}).get_json()
    assert r["ok"] is False and "solo le asignan vuelos de su aerolínea" in r["motivo"]
    # Renunciando, sí
    assert cliente.post("/api/perfiles/renunciar").get_json()["ok"]
    r = cliente.post("/api/despacho/asignar", json={"aerolinea": "avianca", "posicion": "SKBO"}).get_json()
    assert r["ok"] and r["perfil"]["aerolinea"] == "avianca"


def test_api_flota_no_pisa_la_existente(cliente):
    with open(despacho.FLOTA_FILE, "w", encoding="utf-8") as f:
        f.write(FLOTA_TXT)
    r = cliente.post("/api/despacho/flota", json={}).get_json()
    assert r["ok"] is False and "Ya tienes" in r["motivo"]


# ---------------------------------------------------------------------------
# Nacionales / internacionales (idea del usuario)
# ---------------------------------------------------------------------------

def test_alcance_nacional_e_internacional(mi_flota):
    pais = lambda icao: despacho._pais(despacho.aeropuerto(icao))   # noqa: E731
    for semilla in range(1, 9):
        v = despacho.generar_viaje("avianca", "SKBO", mi_flota, semilla, alcance="nacional")
        assert v["tramos"] and all(pais(t["destino"]) == "CO" for t in v["tramos"])
        v = despacho.generar_viaje("avianca", "SKBO", mi_flota, semilla, alcance="internacional")
        assert pais(v["tramos"][0]["destino"]) != "CO" and v["alcance"] == "internacional"
    with pytest.raises(despacho.DespachoError, match="internacionales"):
        despacho.generar_viaje("satena", "SKBO", mi_flota, 1, alcance="internacional")
    with pytest.raises(despacho.DespachoError):
        despacho.asignar(despacho.estado_vacio(), "avianca", "SKBO", mi_flota, "h", 1,
                         alcance="lunar")


# ---------------------------------------------------------------------------
# Vuelos de carga (Fase 5)
# ---------------------------------------------------------------------------

def test_carga_lleva_manifiesto_y_los_de_pasajeros_no():
    entradas, _ = flota.leer_texto("Avianca Cargo | A330-300 | PMP A330 Avianca Cargo\nAvianca | A320neo | FBW\n")
    mia = flota.resumen(entradas)
    v = despacho.generar_viaje("avianca_cargo", "SKBO", mia, 3, respaldo=lambda i: {k: 1 for k in ("KMIA", "MMMX", "SPJC", "SKBO") if k != i})
    assert v["tramos"]
    for t in v["tramos"]:
        c = t["carga"]
        assert c["nombre"] and 45000 <= c["kg"] <= 100000 and isinstance(c["fragil"], bool)
    v = despacho.generar_viaje("avianca", "SKBO", mia, 3)
    assert all("carga" not in t for t in v["tramos"])


def test_carga_fragil_y_perecedera_en_el_puntaje():
    from server import pasajeros
    fragil = {"nombre": "Electrónica", "kg": 15000, "fragil": True, "perecedero": False}
    p = pasajeros.Pasajeros()
    p.paso({"lat": 6.0, "lon": -75.0}, 0.0, "puerta", ctx={"estilo": "carga", "carga": fragil})
    assert p.carga == fragil and p.factor() == 1.5
    p._puntos("suavidad", "golpe", -10)
    r = p.resumen()
    assert r["puntaje"] == 85 and r["estado_carga"] == "Bien, algún golpe" and r["carga"]["nombre"] == "Electrónica"
    q = pasajeros.Pasajeros()
    q.paso({"lat": 6.0, "lon": -75.0}, 0.0, "puerta", ctx={"estilo": "carga", "carga": dict(fragil, fragil=False, perecedero=True)})
    q._llegada({"local_time": 12 * 3600 + 45 * 60}, {"sta": 12 * 3600})
    assert sum(1 for _, m, _ in q.puntos if m == "Carga perecedera con retraso") == 1
    # De pasajeros: sin manifiesto ni estado de carga
    assert pasajeros.Pasajeros().resumen()["estado_carga"] is None


def test_los_aviones_nuevos_entran_solos_a_la_flota(tmp_path):
    def instalar(titulo, aero="Avianca"):
        d = tmp_path / "Community" / titulo
        d.mkdir(parents=True)
        (d / "aircraft.cfg").write_text('[FLTSIM.0]\ntitle="%s"\natc_airline="%s"\n' % (titulo, aero), encoding="utf-8")
    ruta, vistas, base = str(tmp_path / "flota.txt"), str(tmp_path / "vistas.json"), [str(tmp_path / "Community")]
    instalar("Airbus A320neo Avianca")
    assert flota.poner_al_dia(ruta, base, vistas) == []                       # sin flota no se inventa una
    (tmp_path / "flota.txt").write_text("# a mano\nAvianca | A20N | Airbus A320neo Avianca", encoding="utf-8")
    instalar("Airbus A330-900neo Avianca 2023")
    assert [e["tipo"] for e in flota.poner_al_dia(ruta, base, vistas)] == ["A339"]
    texto = (tmp_path / "flota.txt").read_text(encoding="utf-8")
    assert texto.startswith("# a mano\nAvianca | A20N | Airbus A320neo Avianca\n") and flota.leer(ruta)[1] == []
    assert sorted(flota.resumen(flota.leer(ruta)[0])["avianca"]["tipos"]) == ["A20N", "A339"]
    (tmp_path / "flota.txt").write_text("Avianca | A20N | Airbus A320neo Avianca\n", encoding="utf-8")
    assert flota.poner_al_dia(ruta, base, vistas) == []                       # la borró a mano: no vuelve
