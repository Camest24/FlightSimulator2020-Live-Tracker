"""Copiloto (server/copiloto.py y /api/copiloto): los números salen de los datos, nunca de la IA."""
import io
import json
import re
import urllib.error
import urllib.request

import pytest

import app as appmod
from server import cabina, copiloto, despacho, flight_store, imprevistos, metar, navdata, pasajeros, perfiles

RAW = "METAR SKBO 221500Z 31006KT 9999 SCT020 16/09 Q1027 RMK A3033"
METAR_OK = {"ok": True, "icao": "SKBO", "raw": RAW, "hace_min": 10, "partes": metar.decodificar(RAW)}
VUELO = {"destino_icao": "SKBO", "destino_nombre": "Bogotá", "nm_restantes": 116, "techo_ft": 22000,
         "fuente_techo": "estimado", "tod_nm": 39, "tod_min": 9, "tod_dest_nm": 45, "eta_min": 24, "rumbo_mag": 132,
         "alt": 14200, "ias": 286, "vs": 1500, "on_ground": False, "fuel_gal": 3000, "endurance_min": 200,
         "vel_sug_kt": 280, "metar": METAR_OK}


@pytest.mark.parametrize("frase,que", [
    ("a que altura me recomiendas ir", "altura"), ("léeme el METAR de esta zona", "metar_cerca"),
    ("¿Cómo está el clima en Bogotá?", "metar_destino"), ("¿cuándo empiezo a bajar?", "bajar"),
    ("¿Cómo vamos?", "como_vamos"), ("alcanza el combustible?", "combustible"),
    ("qué velocidad llevo", "velocidad"), ("¿cómo está el avión?", "avion"), ("¿tiene reportes de mantenimiento?", "avion"), ("cuéntame un chiste", "chiste"), ("¿qué opinas de la vida?", None), ("", None)])
def test_entender(frase, que):
    assert copiloto.entender(frase) == que


@pytest.mark.parametrize("techo,rumbo,fuente,sale", [
    (22000, 132, "estimado", 21000), (22000, 270, "estimado", 22000), (35000, 270, "plan", 35000),
    (35000, 270, "tuyo", 35000), (12400, 90, "estimado", 12000), (24000, None, "estimado", 24000),
    (42000, 90, "estimado", 41000), (42000, 270, "estimado", 40000), (43000, 270, "estimado", 43000)])
def test_nivel_recomendado(techo, rumbo, fuente, sale):
    assert copiloto.nivel_recomendado(techo, rumbo, fuente) == sale


@pytest.mark.parametrize("que", ["avion", "altura", "bajar", "como_vamos", "combustible", "velocidad", "metar_destino"])
def test_sin_datos_no_inventa_ningun_numero(que):
    r = copiloto.responder(que, {})
    assert r["texto"] and not re.search(r"\d", r["texto"])


def test_las_respuestas_usan_los_datos():
    di = lambda q, **m: copiloto.responder(q, dict(VUELO, **m))["texto"]
    assert "FL210" in di("altura") and "215 km" in di("altura") and "impar" in di("altura")
    assert "FL220" in di("altura")                       # explica por qué no es la de la pantalla
    assert "pantalla" not in di("altura", rumbo_mag=270)
    baja = di("altura", techo_ft=18000)
    assert "17.000 pies" in baja and "impar" in baja and "FL180" in baja
    assert "Subiendo por 14.200" in di("como_vamos") and "Nivelados a 14.200" in di("como_vamos", vs=0)
    assert "72 km" in di("bajar") and "9 minutos" in di("bajar")
    assert di("bajar", tod_nm=None, vs=-1500) == "Ya vamos bajando."
    assert "Ya toca" in di("bajar", tod_nm=None, vs=0)
    assert "en tierra" in di("bajar", on_ground=True)
    assert "14.200 pies" in di("como_vamos") and "Bogotá" in di("como_vamos")
    assert "sobrados" in di("combustible")
    assert "justos" in di("combustible", endurance_min=40)
    assert "alterno" in di("combustible", endurance_min=10)
    assert "280 nudos" in di("velocidad")


def test_metar_leido_y_como_se_dice():
    r = copiloto.responder("metar_destino", dict(VUELO, metar_nombre="Bogotá"))
    assert r["raw"] == RAW
    assert "Viento del noroeste a 6 nudos" in r["texto"] and "2.000 ft" in r["texto"]
    assert "A3033" not in r["texto"] and "221500Z" not in r["texto"]
    assert "2000 pies" in r["voz"]
    assert copiloto.para_voz("Te recomiendo FL210.") == "Te recomiendo nivel 2 1 0."


def test_aeropuerto_nombrado():
    aps = [{"icao": "SKCL", "city": "Cali", "type": "large_airport"},
           {"icao": "SKBO", "city": "Bogota", "type": "large_airport"},
           {"icao": "XX01", "city": "Cali", "type": "small_airport"}]
    assert copiloto.buscar_aeropuerto("el metar de Cali", aps)["icao"] == "SKCL"
    assert copiloto.buscar_aeropuerto("metar SKBO", aps)["icao"] == "SKBO"
    assert copiloto.buscar_aeropuerto("léeme el metar", aps) is None


# ---- IA ----
def _ia(monkeypatch, dice, proveedor="gemini"):
    pedidos = []

    def abrir(req, timeout=None):
        pedidos.append(json.loads(req.data))
        if isinstance(dice, Exception):
            raise dice
        d = ({"candidates": [{"content": {"parts": [{"text": dice}]}}]} if proveedor == "gemini"
             else {"choices": [{"message": {"content": dice}}]})
        return io.BytesIO(json.dumps(d).encode())
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: (proveedor, "clave-secreta"))
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    return pedidos


def test_ia_sin_clave_o_con_error(monkeypatch, capsys):
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: (None, None))
    assert copiloto.preguntar_ia("hola", VUELO) is None
    _ia(monkeypatch, OSError("falló clave-secreta"))
    assert copiloto.preguntar_ia("hola", VUELO) is None
    assert "clave-secreta" not in capsys.readouterr().out


@pytest.mark.parametrize("dice,vale", [
    ("Tranquilo, capi, faltan 215 km.", True), ("Quedan unos 220 km.", True), ("Sube a FL350.", False),
    ("Sube a 35.000 pies.", False), ("Hay viento de 45 nudos.", False), ("Bajo 10.000 pies, 250 nudos.", True),
    ("Sube a treinta mil pies.", False), ("Los flaps dan más sustentación.", True), ("", False)])
@pytest.mark.parametrize("proveedor", ["gemini", "groq"])
def test_la_ia_no_puede_inventar_cifras(monkeypatch, dice, vale, proveedor):
    _ia(monkeypatch, dice, proveedor)
    assert copiloto.preguntar_ia("¿algo?", VUELO) == (dice if vale else None)


def test_la_ia_recuerda_solo_lo_ultimo(monkeypatch):
    pedidos = _ia(monkeypatch, "Claro.")
    copiloto.preguntar_ia("¿y eso?", VUELO, [{"de": "copiloto" if i % 2 else "tu", "texto": "t%d" % i} for i in range(20)])
    c = pedidos[0]["contents"]
    assert len(c) == 7 and c[0]["role"] == "user" and "HECHOS" in c[-1]["parts"][0]["text"]


# ---- Ruta ----
@pytest.fixture
def volando(monkeypatch):
    appmod.state.update(lat=6.1, lon=-75.4, alt=14200, vs=1500, on_ground=False, ias=286)
    monkeypatch.setitem(navdata.NAV, "airports", [
        {"icao": "SKBO", "city": "Bogotá", "name": "El Dorado", "type": "large_airport", "lat": 4.7, "lon": -74.1}])


GUIA = {k: VUELO[k] for k in ("techo_ft", "fuente_techo", "tod_nm", "tod_min", "eta_min", "nm_restantes", "rumbo_mag")}


def _pregunta(cliente, texto, **mas):
    return cliente.post("/api/copiloto", json=dict({"texto": texto, "guia": dict(GUIA, destino="SKBO")}, **mas))


def test_ruta_altura_y_no_toca_a_los_pasajeros(cliente, volando):
    antes = cabina._pasajeros.humor, list(cabina._pasajeros.comentarios)
    d = _pregunta(cliente, "¿a qué altura voy?").get_json()
    assert d["ok"] and d["fuente"] == "datos" and "FL210" in d["texto"]
    assert (cabina._pasajeros.humor, cabina._pasajeros.comentarios) == antes


def test_ruta_metar_del_destino_y_de_aqui(cliente, volando, monkeypatch):
    pedidos = []
    monkeypatch.setattr(metar, "por_icao", lambda i: pedidos.append(i) or METAR_OK)
    monkeypatch.setattr(metar, "cercano", lambda la, lo: pedidos.append((la, lo)) or METAR_OK)
    assert _pregunta(cliente, "léeme el METAR").get_json()["raw"] == RAW
    _pregunta(cliente, "METAR de esta zona")
    assert pedidos == ["SKBO", (6.1, -75.4)]


def test_ruta_metar_caido_y_pregunta_rara_sin_ia(cliente, volando, monkeypatch):
    monkeypatch.setattr(metar, "por_icao", lambda i: {"ok": False, "motivo": "Sin conexión con el servicio del METAR."})
    assert "Sin conexión" in _pregunta(cliente, "METAR del destino").get_json()["texto"]
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: (None, None))
    assert _pregunta(cliente, "¿qué opinas de la vida?").get_json()["texto"] == copiloto.NO_SE


@pytest.mark.parametrize("cuerpo", [{}, {"texto": "  "}, [], {"texto": None}])
def test_ruta_sin_pregunta(cliente, cuerpo):
    assert cliente.post("/api/copiloto", json=cuerpo).status_code == 400


def test_ruta_con_guia_rota_no_revienta(cliente, volando):
    for guia in (None, "x", {"techo_ft": "alto", "tod_nm": [], "destino": 5}):
        assert _pregunta(cliente, "¿a qué altura voy?", guia=guia).status_code == 200


# ---- Quién es ----
def test_copiloto_del_dia_fijo_y_se_repite_en_un_grupo():
    dias = ["2026-12-%02d" % d for d in range(1, 31)]
    nombres = [copiloto.de_hoy("p1", d, [])["nombre"] for d in dias]
    assert nombres == [copiloto.de_hoy("p1", d, [])["nombre"] for d in dias]
    assert 4 <= len(set(nombres)) <= copiloto.GRUPO
    n = nombres[0]
    h = [{"copiloto": {"nombre": n, "perfil": "p1"}}, {"copiloto": {"nombre": n, "perfil": "p2"}},
         {"copiloto": {"nombre": n, "perfil": "p1"}, "duplicado": True}, {}, {"copiloto": None}]
    assert copiloto.de_hoy("p1", dias[0], h)["vuelos_juntos"] == 1


def _viaje(semilla, tramo=0, **k):
    fl = {"avianca": {"nombre": "Avianca", "tipos": {"A20N": ["x"]}}}
    for s in range(semilla, semilla + 300):
        v = despacho.generar_viaje("avianca", "SKBO", fl, s, hora_sim=30000, tramos=3, alcance="nacional")
        if len(v["tramos"]) == 3:
            return dict(despacho.estado_vacio(), dia="2026-12-22", viaje=dict(v, **k), tramo=tramo)


def test_el_mismo_copiloto_en_todo_el_viaje_y_otro_en_el_siguiente():
    quien = lambda e: copiloto.de_hoy("p1", "2026-12-22", [], e)["nombre"]      # noqa: E731
    assert len({quien(_viaje(1, t)) for t in range(4)}) == 1        # el 3 es el viaje ya terminado
    assert quien(_viaje(1)) == copiloto.de_hoy("p1", "2026-12-23", [], _viaje(1))["nombre"]    # pasa la medianoche
    assert len({quien(_viaje(s)) for s in range(1, 9000, 700)}) >= 3


def test_el_relevo_cambia_desde_esa_escala_y_avisa_solo_ahi():
    quien = lambda t: copiloto.de_hoy("p1", "x", [], _viaje(1, t, relevo_en=1))["nombre"]      # noqa: E731
    assert quien(0) != quien(1) == quien(2) == quien(3)
    assert copiloto.aviso_relevo("p1", _viaje(1, 1, relevo_en=1)) == {"sale": quien(0), "entra": quien(1)}
    assert [copiloto.aviso_relevo("p1", _viaje(1, t, relevo_en=1)) for t in (0, 2, 3)] == [None] * 3


def test_el_relevo_es_raro_y_nunca_antes_del_primer_tramo():
    n = sum("relevo_en" in imprevistos.relevar(dict(_viaje(1, 1), dia=str(d)))["viaje"] for d in range(1500))
    assert 60 <= n <= 145
    assert all("relevo_en" not in imprevistos.relevar(dict(_viaje(1, t), dia=str(d)))["viaje"] for t in (0, 3) for d in range(60))


def test_el_vuelo_se_guarda_con_quien_lo_volo_aunque_despues_haya_relevo(monkeypatch):
    # Otras pruebas dejan puesto el perfil del hermano, que a propósito no guarda copiloto
    from server import cabina
    monkeypatch.setattr(cabina._pasajeros, "perfil_vuelo", "carrera")
    est = _viaje(1)
    t, antes = est["viaje"]["tramos"][0], copiloto.de_hoy(perfiles.activo(perfiles.cargar())["id"], "x", [], est)["nombre"]
    despacho.guardar(est)
    monkeypatch.setattr(imprevistos, "PROB_RELEVO", 1)
    monkeypatch.setattr(imprevistos, "PROB", 0)
    aps = iter([{"icao": t["origen"], "name": "A"}, {"icao": t["destino"], "name": "B"}])
    monkeypatch.setattr(flight_store, "nearest_airport", lambda *a, **k: next(aps, None))
    appmod.state.update(flight_start=1797000000.0, max_alt=9000)
    appmod.route[:] = [[6.0 + i * 0.02, -75.0, 9000] for i in range(20)]
    assert flight_store.archive_flight_to_history()
    assert flight_store.read_history()[-1]["copiloto"]["nombre"] == antes
    ahora = despacho.cargar()
    assert ahora["tramo"] == 1 and ahora["viaje"]["relevo_en"] == 1


@pytest.mark.parametrize("perfil,guarda", [("carrera", True), ("casual_hermano", False)])
def test_el_vuelo_guarda_con_quien_se_volo(perfil, guarda):
    cabina._pasajeros.perfil_vuelo = perfil
    appmod.state.update(flight_start=1797000000.0, max_alt=9000)
    appmod.route[:] = [[6.0 + i * 0.02, -75.0, 9000] for i in range(20)]
    try:
        assert flight_store.archive_flight_to_history()
    finally:
        cabina._pasajeros.perfil_vuelo = "carrera"
    assert bool(flight_store.read_history()[-1].get("copiloto")) is guarda


# ---- Guía de cabina por avión ----
@pytest.mark.parametrize("frase,tema", [
    ("oye cómo activo el autopilot aquí", "autopiloto"), ("¿dónde está el piloto automático?", "autopiloto"),
    ("cómo armo los spoilers", "spoilers"), ("cómo bajo los flaps", "flaps"), ("cómo bajo el tren", "tren"),
    ("cómo enciendo los motores", "motores"), ("cómo prendo el APU", "apu"), ("cómo preparo el ILS", "ils"),
    ("cómo cambio la altura", "altitud"), ("cómo pongo el freno automático", "autobrake"),
    ("cómo hago motor y al aire", "al_aire"), ("cómo funciona el autothrottle", "empuje"),
    ("¿a qué altura voy?", None), ("¿cómo vamos de altura?", None), ("¿cómo está el combustible?", None),
    ("¿qué velocidad llevo?", None), ("¿cómo está el clima?", None), ("cuándo empiezo a bajar", None)])
def test_tema_de_cabina(frase, tema):
    assert copiloto.tema_cabina(frase) == tema


def test_todas_las_guias_tienen_todos_los_temas():
    with open(copiloto.GUIAS_FILE, encoding="utf-8") as f:
        guias = {k: g for k, g in json.load(f).items() if k != "_nota"}
    tipos = [t for g in guias.values() for t in g["tipos"]]
    assert len(tipos) == len(set(tipos))
    for k, g in guias.items():
        assert set(g["temas"]) == {t for t, _ in copiloto.TEMAS}, k
        assert all(20 < len(x) < 420 for x in g["temas"].values()), k


@pytest.mark.parametrize("icao,titulo,dice", [
    ("A20N", "", "AP1"), ("B738", "", "CMD A"), (None, "PMDG 737-800 WINGO (HP-1715CMP)", "CMD A"),
    ("AT46", "", "Botón AP"), (None, "Boeing 787-10 Aeromexico Quetzalcoatl", "A/P")])
def test_cada_avion_con_sus_botones(icao, titulo, dice):
    assert dice in copiloto.responder_cabina("autopiloto", copiloto.guia_avion(icao, titulo))["texto"]


def test_ruta_cabina_del_avion_cargado_y_avion_sin_guia(cliente, volando):
    appmod.state.update(ac_icao="B738", aircraft="PMDG 737-800")
    d = _pregunta(cliente, "oye cómo activo el autopilot aquí").get_json()
    assert d["fuente"] == "guia" and "CMD A" in d["texto"]
    appmod.state.update(ac_icao="DR40", aircraft="DR400 Asobo")
    d = _pregunta(cliente, "cómo activo el autopiloto").get_json()
    assert "todavía no tengo la guía" in d["texto"] and "Botón" not in d["texto"]


@pytest.mark.parametrize("dice", ["Prende el APU BLEED para la luz beacon.", "Activa el autopiloto y listo.",
                                  "Jala la perilla SPD.", "Baja el tren.", "Verifica el FCU."])
def test_la_ia_no_da_pasos_de_cabina(monkeypatch, dice):
    _ia(monkeypatch, dice)
    assert copiloto.preguntar_ia("¿y eso cómo es?", VUELO) == copiloto.NO_SE_CABINA


def test_la_ia_prueba_otro_modelo_si_no_hay_cupo(monkeypatch):
    llamadas = []

    def abrir(req, timeout=None):
        llamadas.append(json.loads(req.data)["model"])
        if len(llamadas) == 1:
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, None)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "Claro,\n\ncapi."}}]}).encode())
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: ("groq", "k"))
    monkeypatch.setattr(copiloto, "_modelos_groq", lambda: ["a", "b"])
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    assert copiloto.preguntar_ia("¿algo?", VUELO) == "Claro, capi." and llamadas == ["a", "b"]


# ---- Preguntas de verdad (2026-12-22) ----
# Cómo pregunta el usuario, con errores y sin tildes. Cada una dio una respuesta mala alguna vez o es de
# las de siempre: lo que falle aquí se nota volando. Sin IA: todas tienen que salir de los datos o las guías.
PREGUNTAS = [
    ("léeme el metal", "metar_destino", "Bogotá"), ("Dame el meta de Bogotá", "metar_destino", "Bogotá"),
    ("metal del destino", "metar_destino", "Bogotá"), ("que dice el metarde bogota", "metar_destino", "Bogotá"),
    ("como esta el cielo alla donde vamos", "metar_destino", "Bogotá"), ("vamos tarde?", "como_vamos", "Bogotá"),
    ("a q altura voy bien", "altura", "FL210"), ("estoy muy bajo?", "altura", "Vamos por"), ("que nivel de vuelo pongo", "altura", "FL210"),
    ("cuando desciendo", "bajar", "72 km"), ("ya puedo bajar?", "bajar", "72 km"),
    ("con que regimen bajo", "regimen", "1.600 pies por minuto"), ("cuanto me falta", "como_vamos", "Bogotá"),
    ("voy bien?", "como_vamos", "Bogotá"), ("a que hora llegamos", "como_vamos", "24 minutos"),
    ("como esta el clima en bogota", "metar_destino", "Bogotá"), ("COMO ESTA EL CLIMA EN BOGOTA", "metar_destino", "Bogotá"),
    ("que pista uso para aterrizar", "pista", "la 31L"), ("me alcanza el conbustible", "combustible", "sobrados"),
    ("a que velocidad aterrizo", "velocidad_final", "VAPP"), ("voy muy rapido?", "velocidad", "286"),
    ("oye coimo activo el autopilot aqui", "autopiloto", "AP1"), ("como pongo el autopliloto", "autopiloto", "AP1"),
    ("el autopiloto no prende", "autopiloto", "AP1"), ("como apago los motores", "apagar", "OFF"),
    ("como prendo los motores", "motores", "IGN/START"), ("cuando bajo el tren", "tren_cuando", "2.000 pies"),
    ("como bajo el tren", "tren", "Palanca del tren"), ("cuando pongo los flaps", "flaps_cuando", "alineado"),
    ("como pongo los flaps", "flaps", "VFE NEXT"), ("como prendo las luces", "luces", "Beacon"),
    ("como freno", "frenar", "reversa"), ("como salgo de una perdida", "perdida", "baja la nariz"),
    ("que hago si se apaga un motor", "falla_motor", "vuela el avión"), ("se me apago un motor", "falla_motor", "vuela el avión"),
    ("que hago si hay turbulencia", "turbulencia", "cinturones"), ("que significa QNH", "glosario", "presión"),
    ("que es el tod", "glosario", "empezamos a bajar"), ("que es un ILS", "glosario", "señales de radio"),
    ("que montaña es esa", "paisaje", "no sale en mis datos"), ("donde estamos", "donde", "Bogotá (SKBO)"), ("que aeropuerto tengo cerca", "donde", "sureste"),
    ("a donde vamos", "destino", "Vamos para Bogotá"), ("que avion es este", "que_avion", "A320"),
    ("cual es la altura maxima de este avion", "techo_avion", "REC MAX"), ("puedo volar mas alto", "techo_avion", "REC MAX"),
    ("estoy listo para aterrizar?", "que_sigue", "tren abajo"), ("que hago ahora", "que_sigue", "tren abajo"),
    ("frecuencia de la torre de bogota", "frecuencia", "ATC"), ("como te llamas", "quien", "copiloto"),
    ("hola", "hola", "capi"), ("gracias", "gracias", "gusto"), ("como esta el avion", "avion", "nuevo"),
]


@pytest.mark.parametrize("frase,que,dice", PREGUNTAS)
def test_preguntas_de_verdad(cliente, volando, monkeypatch, frase, que, dice):
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: (None, None))
    monkeypatch.setattr(metar, "por_icao", lambda i: METAR_OK if i == "SKBO" else pytest.fail(i))
    monkeypatch.setattr(metar, "cercano", lambda la, lo: pytest.fail("no pidió el de aquí"))
    monkeypatch.setitem(navdata.NAV, "ready", True)
    navdata.NAV["airports"].insert(0, {"icao": "ESTA", "city": "Ängelholm", "type": "medium_airport", "lat": 56.3, "lon": 12.8})
    navdata.NAV["airports"][1]["runways"] = [{"name": "13R/31L", "hdg": 129, "len_m": 3800}, {"name": "13L/31R", "hdg": 129, "len_m": 3700}]
    appmod.state.update(ac_icao="A20N", aircraft="Airbus A320 Neo Avianca", gs=330, endurance_min=200)
    monkeypatch.setitem(cabina.cabina, "fase", "aproximacion")
    d = _pregunta(cliente, frase).get_json()
    assert (d["intencion"], dice in d["texto"]) == (que, True), d


def test_pista_por_viento():
    ap = {"runways": [{"name": "18/36", "hdg": 180, "len_m": 2000}]}
    assert copiloto.pista_por_viento(ap, {"raw": "SKRG 36010KT"}) == ("36", 10)
    assert copiloto.pista_por_viento(ap, {"raw": "SKRG 17020G30KT"}) == ("18", 20)
    assert copiloto.pista_por_viento(ap, {"raw": "SKRG VRB02KT"}) is None and copiloto.pista_por_viento(None, None) is None


def test_los_saberes_estan_completos():
    from server import fases
    s = copiloto.saberes()
    assert set(s["fases"]) == set(fases.FASES)
    for x in s["saberes"] + [{"patron": p, "texto": d} for p, d in s["glosario"]]:
        re.compile(x["patron"])
        assert x["texto"].endswith(".") and len(x["texto"]) < 400


def test_metal_solo_es_metar_cuando_lo_parece():
    assert copiloto.entender("cuantos metros mide la pista") != "metar_destino"
    assert copiloto.entender("el avion es de puro metal?") is None


def test_dice_la_hora_y_el_retraso():
    di = lambda **m: copiloto.responder("como_vamos", dict(VUELO, **m))["texto"]
    assert "a eso de las 4:20 de la tarde. Vamos 10 minutos tarde." in di(llega="4:20 de la tarde", tarde_min=10)
    assert "a la hora" in di(llega="4:20 de la tarde", tarde_min=2) and "adelantados" in di(llega="4:20 de la tarde", tarde_min=-12)
    assert "a eso" not in di(llega="<b>x</b>")


def test_siglas_y_pistas_se_dicen_letra_por_letra():
    assert copiloto.para_voz("El ILS de la 31L en SKBO, AP1.") == (
        "El i ele ese de la 3 1 izquierda en ese ca be o, a pe 1.")


def test_el_remate_nunca_va_con_un_aviso(monkeypatch):
    monkeypatch.setattr(copiloto, "CHISPA", 1)
    assert copiloto.responder("combustible", VUELO)["texto"].endswith("empujar.")
    for q, m in (("combustible", {"endurance_min": 10}), ("combustible", {"endurance_min": 40}), ("altura", {"techo_ft": None})):
        assert copiloto.responder(q, dict(VUELO, **m))["texto"] == copiloto.RESPUESTAS[q](dict(VUELO, **m)).strip()
    assert not any(re.search(r"\d", c) for cs in copiloto.CHISPAS.values() for c in cs)


def _dice_la_ia(monkeypatch, texto):
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: ("groq", "k"))
    monkeypatch.setattr(copiloto, "_llamar", lambda *a: texto)


def test_la_ia_entiende_y_el_dato_lo_da_la_app(cliente, volando, monkeypatch):
    _dice_la_ia(monkeypatch, "DATO:combustible")
    d = _pregunta(cliente, "crees que nos rinde lo que hay ahi").get_json()
    assert (d["intencion"], d["fuente"]) == ("combustible", "datos") and "DATO" not in d["texto"]
    _dice_la_ia(monkeypatch, "DATO:clave_secreta")
    assert _pregunta(cliente, "crees que nos rinde lo que hay ahi").get_json()["texto"] == copiloto.NO_SE
    _dice_la_ia(monkeypatch, "<think>hmm</think>Yo también 😏")
    assert _pregunta(cliente, "estoy aburrido").get_json()["texto"] == "Yo también"


def test_lo_que_whisper_inventa_en_silencio_no_cuenta(monkeypatch):
    monkeypatch.setattr(pasajeros, "_config_stt", lambda: ("groq", "k"))
    for dicho, queda in (("Gracias por ver el video.", ""), ("METAR, ILS, FCU, MCDU", ""), ("Léeme el METAR.", "Léeme el METAR."),
                         ("Gracias.", "Gracias.")):
        monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None, x=dicho: io.BytesIO(json.dumps({"text": x}).encode()))
        assert pasajeros.transcribir_audio(b"x")["texto"] == queda
