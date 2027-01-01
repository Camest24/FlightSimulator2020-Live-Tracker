"""La hora de llegada es la del destino. Volando de España a Cabo Verde los pasajeros y el copiloto decían «llegamos a las
5:50» con el reloj de España; allá eran dos horas menos. Y con los dos relojes mezclados un vuelo puntual salía retrasado."""
import calendar

import pytest

import app as appmod
from server import cabina, copiloto, core, despacho, husos, navdata, pasajeros, ventanilla

# código, ciudad, lat, lon, país, región
LUGARES = [("LEMD", "Madrid", 40.47, -3.56, "ES", "ES-MD"), ("LEBL", "Barcelona", 41.30, 2.08, "ES", "ES-CT"),
           ("GCLP", "Las Palmas", 27.93, -15.39, "ES", "ES-CN"), ("GVAC", "Espargos", 16.74, -22.95, "CV", "CV-SL"),
           ("RJTT", "Tokyo", 35.55, 139.78, "JP", "JP-13"), ("SKBO", "Bogotá", 4.70, -74.15, "CO", "CO-CUN"),
           ("SKRG", "Medellín", 6.16, -75.42, "CO", "CO-ANT"), ("KMIA", "Miami", 25.79, -80.29, "US", "US-FL"),
           ("KBNA", "Nashville", 36.12, -86.68, "US", "US-TN"), ("KCHA", "Chattanooga", 35.04, -85.20, "US", "US-TN"),
           ("KPNS", "Pensacola", 30.47, -87.19, "US", "US-FL"), ("VIDP", "Delhi", 28.57, 77.10, "IN", "IN-DL"),
           ("EGLL", "London", 51.47, -0.46, "GB", "GB-ENG"), ("XXXX", "Sin país", 10.0, 10.0, "", "")]
ENERO, JULIO = (calendar.timegm((2027, m, 10, 12, 0, 0)) for m in (1, 7))


@pytest.fixture(autouse=True)
def mundo():
    navdata.NAV.update(ready=True, airports=[{"icao": i, "name": c, "city": c, "lat": la, "lon": lo, "elev_ft": "100", "pais": p, "country": p,
                                              "region": r, "type": "large_airport", "runways": []} for i, c, la, lo, p, r in LUGARES])


@pytest.mark.parametrize("icao,t,horas,dice", [
    ("GVAC", ENERO, -1, "hora de Cabo Verde"), ("GVAC", JULIO, -1, "hora de Cabo Verde"), ("RJTT", ENERO, 9, "hora de Japón"),
    ("LEMD", ENERO, 1, "hora de España"), ("LEMD", JULIO, 2, "hora de España"), ("GCLP", ENERO, 0, "hora de Canarias"),
    ("SKBO", JULIO, -5, "hora de Colombia"), ("KMIA", ENERO, -5, "hora de Miami"), ("KMIA", JULIO, -4, "hora de Miami"),
    ("KBNA", ENERO, -6, None), ("KCHA", ENERO, -5, None), ("KPNS", ENERO, -6, None), ("VIDP", ENERO, 5.5, "hora de la India"),
    ("EGLL", JULIO, 1, "hora del Reino Unido")])
def test_la_hora_de_cada_sitio(icao, t, horas, dice):
    d = husos.de(icao, t)
    assert d["s"] == horas * 3600 and (dice is None or d["hora_de"] == dice)


def test_lo_que_no_se_sabe_no_se_adivina():
    assert husos.de("XXXX") is None and husos.de("ZZZZ") is None and husos.de(None) is None and husos.cambio("LEMD", "ZZZZ") == 0
    assert husos.zona({"pais": "US", "region": "", "lat": 40, "lon": -100}) is None


def test_un_anio_raro_en_el_juego_no_lo_rompe():
    for anio in (1971, 2012, 2060):
        assert husos.de("LEMD", calendar.timegm((anio, 7, 10, 12, 0, 0)))["s"] == 7200


def test_el_horario_de_salida_sobre_el_reloj_cruzando_husos():
    assert husos.reloj_de_salida({"local_time": 100, "zulu_time": 50000, "despegue": {"huso_s": 3600}}) == 53600
    assert husos.reloj_de_salida({"local_time": 100, "zulu_time": None, "despegue": {"huso_s": 3600}}) == 100
    assert husos.reloj_de_salida({"local_time": 100}) == 100


# ---------------------------------------------------------------- Todos dicen la misma hora
pos = lambda i: next((la, lo) for c, _, la, lo, _, _ in LUGARES if c == i)


def viaje(o, d, std=39600, blq=285):
    return {"aerolinea": "iberia", "tramo": 0, "viaje": {"aerolinea": "iberia", "aerolinea_nombre": "Iberia", "tipo": "A20N", "tramos": [
        {"vuelo": "IB1", "origen": o, "destino": d, "origen_nombre": o, "destino_nombre": d, "std": std, "sta": (std + blq * 60) % 86400,
         "bloque_min": blq, "nm": 1800, "dist_nm": 1800,
         "destino_lat": pos(d)[0], "destino_lon": pos(d)[1]}]}}


# A mitad del océano, a las 13:20 Zulu (14:20 en Madrid): 975 millas a 450 kt son 2 h 10
MITAD = {"connected": True, "lat": 29.0, "lon": -13.0, "alt": 36000.0, "agl": 36000.0, "gs": 450.0, "ias": 260.0, "vs": 0.0, "on_ground": False,
         "zulu_time": 48000, "local_time": 48000, "zulu_dia": 10, "zulu_anio": 2027, "sim_rate": 1, "despegue": {"real": 1, "sim_local": 39900, "huso_s": 3600}}


def test_el_anuncio_de_la_llegada_va_con_la_hora_de_alla():
    ctx = cabina.contexto(MITAD, viaje("LEMD", "GVAC"))
    assert ctx["huso"] == "hora de Cabo Verde" and ctx["huso_s"] == -3600
    assert ctx["llegada"] == cabina.hora_txt(39600 + 285 * 60 - 7200)        # 15:45 en Madrid, 13:45 allá
    assert cabina._eta_dicha(ctx).endswith("hora de Cabo Verde")
    d = cabina._crucero.datos(MITAD, ctx["destino_pos"], None, "es", ctx["huso_s"])
    sin = cabina._crucero.datos(dict(MITAD, local_time=51600), ctx["destino_pos"], None, "es")
    h = lambda x: int(x["llegada"].split(":")[0]) * 60 + int(x["llegada"].split(":")[1])
    assert h(sin) - h(d) == 120


def test_en_ingles_y_en_un_vuelo_nacional():
    assert "huso" not in cabina.contexto(MITAD, viaje("LEMD", "LEBL"))
    assert cabina.contexto(MITAD, viaje("LEMD", "LEBL"))["llegada"] == cabina.hora_txt(39600 + 285 * 60)
    assert cabina.contexto(MITAD, viaje("LEMD", "GCLP"))["huso"] == "hora de Canarias"
    assert husos.de("RJTT")["en"] == "Japan time"


def test_ningun_anuncio_deja_el_hueco_a_la_vista():
    """Los textos con la hora se arman con y sin huso, sin llaves ni comas sueltas."""
    con, sin = ({"llegada": "13:45", "huso": h} for h in ("hora de Cabo Verde", None))
    n = 0
    def textos(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, (dict, list)):
            for y in (x.values() if isinstance(x, dict) else x):
                yield from textos(y)
    for t in textos(cabina.TEXTOS):
        if "{huso}" not in t:
            continue
        n += 1
        a, b = (cabina.rellenar(t, dict({c: "X" for c in cabina._CAMPO.findall(t)}, **k)) for k in (con, sin))
        assert "13:45, hora de Cabo Verde" in a and "{" not in a and "[" not in a
        assert "13:45" in b and "hora de" not in b and "{" not in b and "[" not in b
    assert n >= 7


def test_el_copiloto_dice_de_donde_es_la_hora(cliente):
    core.state.update(MITAD)
    def di(**g):
        r = cliente.post("/api/copiloto", json={"texto": "¿cómo vamos?", "guia": dict(
            {"destino": "GVAC", "nm_restantes": 975, "eta_min": 130}, **g)}).get_json()
        return r["texto"]
    assert "a eso de las 2:30 de la tarde, hora de Cabo Verde" in di(llega="2:30 de la tarde", llega_de="hora de Cabo Verde")
    assert "hora de" not in di(llega="2:30 de la tarde")
    assert "a eso de las 12:30 de la madrugada, hora de Japón" in di(llega="12:30 de la madrugada", llega_de="hora de Japón")
    assert "<b>" not in di(llega="2:30 de la tarde", llega_de="hora <b>x</b>")


def test_la_pantalla_del_asiento():
    v = ventanilla.vuelo(MITAD, {"origen_icao": "LEMD", "destino_icao": "GVAC", "destino": "Cabo Verde", "destino_pos": (16.74, -22.95)}, lambda i: None)["viaje"]
    m = 48000 // 60 - 60 + v["min"]
    assert v["llega"] == "%02d:%02d" % (m // 60, m % 60) and v["llega_de"] == "Cabo Verde"
    v = ventanilla.vuelo(MITAD, {"origen_icao": "LEMD", "destino_icao": "LEBL", "destino_pos": (41.3, 2.08)}, lambda i: None)["viaje"]
    assert v["llega_de"] is None


# ---------------------------------------------------------------- Lo que le llega a la página
def test_la_ruta_del_huso(cliente):
    core.state.update(MITAD)
    assert cliente.get("/api/huso?icao=rjtt").get_json()["hora_de"] == "hora de Japón"
    assert cliente.get("/api/huso?lat=35.6&lon=139.5").get_json()["s"] == 32400          # un punto: el aeropuerto más cercano
    for q in ("", "?icao=ZZZZ", "?lat=0&lon=-150", "?lat=nan&lon=nan", "?lat=x&lon=1"):
        assert cliente.get("/api/huso" + q).get_json() == {}


def test_el_viaje_se_muestra_en_hora_de_alla_y_se_guarda_en_la_de_salida():
    est = viaje("LEMD", "GVAC")
    sta = est["viaje"]["tramos"][0]["sta"]
    core.state.update(zulu_dia=10, zulu_anio=2027, zulu_time=40000)
    t = appmod._llegadas_de_alla(est)["viaje"]["tramos"][0]
    assert t["llega_h"] == sta - 7200 and t["llega_de"] == "hora de Cabo Verde" and t["sta"] == sta
    assert "llega_h" not in est["viaje"]["tramos"][0]
    assert "llega_h" not in appmod._llegadas_de_alla(viaje("SKRG", "SKBO"))["viaje"]["tramos"][0]
    assert appmod._llegadas_de_alla({"viaje": None}) == {"viaje": None}


# ---------------------------------------------------------------- Retrasos que no eran
@pytest.mark.parametrize("rate", [1, 4])
def test_llegar_a_tiempo_a_otro_huso_no_es_un_retraso(rate):
    """LEMD → RJTT: a la hora del horario allá ya son ocho horas más, y hacia Cabo Verde dos menos."""
    for destino, alla in (("RJTT", 9), ("GVAC", -1)):
        p = pasajeros.Pasajeros()
        est = viaje("LEMD", destino)
        sta = est["viaje"]["tramos"][0]["sta"]
        zulu = (sta - 3600 - 1200) % 86400                       # faltan 20 minutos para la hora del horario
        m = dict(MITAD, zulu_time=zulu, local_time=(zulu + alla * 3600) % 86400, sim_rate=rate)
        p._esp_eventos_recientes = []
        assert p._detectar_evento_espontaneo(m, "crucero", {"sta": sta}, 1.0) != "retraso_en_ruta"
        tarde = dict(m, zulu_time=(zulu + 3600) % 86400, local_time=(zulu + 3600 + alla * 3600) % 86400)
        assert p._detectar_evento_espontaneo(tarde, "crucero", {"sta": sta}, 1.0) == "retraso_en_ruta"


def test_el_tramo_que_sigue_sale_en_la_hora_de_alla():
    est = viaje("LEMD", "GVAC")
    v = est["viaje"]
    v["tramos"].append(dict(v["tramos"][0], vuelo="IB2", origen="GVAC", destino="LEMD"))
    for t in v["tramos"]:
        t.update(std=None, sta=None)
    core.state.update(zulu_dia=10, zulu_anio=2027, zulu_time=40000)
    assert husos.cambio("LEMD", "GVAC") == -7200 and husos.cambio("GVAC", "LEMD") == 7200
    despacho.poner_en_hora(est, 39600)
    a, b = v["tramos"]
    assert ((b["std"] - (a["sta"] - 7200)) % 86400) / 60 == pytest.approx(despacho.escala_min("iberia", "A20N"), abs=6)
