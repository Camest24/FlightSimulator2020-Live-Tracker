# Pendientes técnicos del modo aerolínea: aerolínea e idioma a mano, audio propio por
# aerolínea y la señal de cinturones del avión.
import json
import os

from server import cabina, despacho


def _vuelo():
    return {"embarque": False, "cinturones": False, "fase_desde": None, "senal": None, "senal_vista": False}


# ---------------------------------------------------------------------------
# Señal de cinturones
# ---------------------------------------------------------------------------
def test_sin_senal_mandan_los_10k():
    v = _vuelo()
    assert cabina.senal_cinturones(None, True, "ascenso", v) == []
    assert cabina.claves_de_eventos([{"evento": "10k_subiendo"}], 0, v) == ["cinturones"]


def test_una_senal_que_nunca_se_prende_no_se_cree():
    v = _vuelo()
    assert cabina.senal_cinturones(False, False, "puerta", v) == []
    assert cabina.senal_cinturones(False, True, "ascenso", v) == []
    assert cabina.claves_de_eventos([{"evento": "10k_subiendo"}], 0, v) == ["cinturones"]


def test_con_senal_el_anuncio_sale_al_apagarla_y_vuelve_a_prenderse_en_crucero():
    v = _vuelo()
    cabina.senal_cinturones(True, False, "puerta", v)
    assert cabina.claves_de_eventos([{"evento": "10k_subiendo"}], 0, v) == []      # espera a la señal
    assert cabina.claves_de_eventos([{"evento": "fase", "fase": "crucero"}], 0, v) == ["crucero"]
    assert cabina.senal_cinturones(False, True, "crucero", v) == ["cinturones"]
    assert cabina.senal_cinturones(True, True, "crucero", v) == ["cinturones_on"]
    assert cabina.senal_cinturones(False, True, "crucero", v) == ["cinturones"]
    assert cabina.senal_cinturones(True, True, "descenso", v) == []                 # bajando, ya se avisa
    assert cabina.armar("cinturones_on", {"idioma": "es", "estilo": "completo"})


# ---------------------------------------------------------------------------
# Aerolínea e idioma a mano
# ---------------------------------------------------------------------------
def test_manual_sin_despacho_y_el_despacho_manda():
    assert cabina.poner_manual("latam", "en")
    ctx = cabina.contexto({"aircraft": "Airbus A320 Avianca"})
    assert ctx["slug"] == "latam" and ctx["idioma"] == "en" and ctx["voz"].startswith("en")
    est = dict(despacho.estado_vacio(), viaje={"aerolinea": "satena", "aerolinea_nombre": "Satena",
                                              "tramos": [{"vuelo": "NSE1", "estado": "pendiente"}]}, tramo=0)
    if despacho.viaje_activo(est):
        assert cabina.contexto({}, est)["slug"] == "satena"
    assert not cabina.poner_manual("no_existe", None) and not cabina.poner_manual(None, "fr")


def test_manual_se_guarda_con_el_modo(datos_temporales):
    cabina.poner_modo("exigente")
    cabina.poner_manual("avianca", None)
    cfg = json.load(open(cabina.CONFIG_FILE, encoding="utf-8"))
    assert cfg == {"modo": "exigente", "aerolinea": "avianca", "idioma": None}
    cabina.manual.update(aerolinea=None)
    cabina.cargar_modo()
    assert cabina.manual["aerolinea"] == "avianca"


def test_api_manual(cliente):
    r = cliente.get("/api/cabina/manual").get_json()
    assert r["ok"] and r["aerolinea"] is None and any(o["slug"] == "avianca" for o in r["opciones"])
    assert not any(o["slug"].startswith("_") for o in r["opciones"])
    r = cliente.post("/api/cabina/manual", json={"aerolinea": "", "idioma": "en"}).get_json()
    assert r["idioma"] == "en" and r["aerolinea"] is None
    assert cliente.post("/api/cabina/manual", json={"idioma": "xx"}).status_code == 400


# ---------------------------------------------------------------------------
# Audio propio
# ---------------------------------------------------------------------------
def _grabar(*nombres):
    carpeta = os.path.join(cabina.AUDIO_DIR, "avianca")
    os.makedirs(carpeta, exist_ok=True)
    for n in nombres:
        with open(os.path.join(carpeta, n), "wb") as f:
            f.write(b"ID3")


def test_audio_propio_con_variantes():
    assert cabina.audio_para("avianca", "despegue") is None
    _grabar("despegue.mp3", "despegue_2.mp3", "despegue_largo.mp3", "crucero.wav")
    assert cabina.audio_para("avianca", "despegue", 0) == "despegue.mp3"
    assert cabina.audio_para("avianca", "despegue", 1) == "despegue_2.mp3"
    assert cabina.audio_para("avianca", "despegue", 2) == "despegue.mp3"
    assert cabina.audio_para("avianca", "crucero") is None
    assert cabina.audio_para("../x", "despegue") is None


def test_el_anuncio_lleva_su_audio_y_la_ruta_lo_sirve(cliente):
    _grabar("despegue.mp3")
    cabina.poner_manual("avianca", None)
    a = cabina.probar("despegue", {"aircraft": ""})
    assert a["audio"] == "/api/cabina/audio/avianca/despegue.mp3"
    assert cabina.probar("crucero", {"aircraft": ""})["audio"] is None
    r = cliente.get(a["audio"])
    assert r.status_code == 200 and r.data == b"ID3"
    r.close()
    assert cliente.get("/api/cabina/audio/avianca/nada.mp3").status_code == 404
    assert cliente.get("/api/cabina/audio/avianca/despegue.txt").status_code == 404
