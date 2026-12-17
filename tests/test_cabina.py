"""Anuncios de cabina (Etapa B): detector de fases, textos y /api/cabina.

Los vuelos salen del simulador de la Fase 0 (tools/fase0/simular_vuelo.py), que marca en
cada fila la fase "de verdad"; acá se pasan a 1 Hz, como el hilo de la cabina."""
import json
import os
import re
import sys

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "tools", "fase0"))
import simular_vuelo as sv  # noqa: E402

from server import cabina, fases  # noqa: E402

SECUENCIA = ["embarque", "seguridad", "despegue", "cinturones", "crucero", "descenso",
             "aproximacion", "rodaje_llegada", "llegada"]

VIAJE = {"viaje": {"aerolinea": "satena", "aerolinea_nombre": "Satena", "tramos": [
    {"vuelo": "9R 1132", "origen": "SKRG", "destino": "SKBO", "origen_nombre": "Rionegro",
     "destino_nombre": "Bogotá", "sta": 43200}]}, "tramo": 0}


@pytest.fixture(autouse=True)
def cabina_limpia():
    cabina.reiniciar()
    yield
    cabina.reiniciar()


def volar(filas, est=VIAJE, cada=1.0, cambiar=None):
    """Pasa un vuelo simulado por la cabina. Devuelve los anuncios en orden."""
    dichos, ult = [], None
    t0 = float(filas[0]["t_pc"])
    for i, f in enumerate(filas):
        t = float(f["t_pc"])
        if ult is not None and t - ult < cada:
            continue
        ult = t
        f = dict(f, local_time=36000 + (t - t0))
        if cambiar:
            f = cambiar(i, f)
        dichos += cabina.procesar(f, t, est)
    return dichos


def claves(anuncios):
    return [a["clave"] for a in anuncios]


# ----------------------------------------------------------------------------
# Detector de fases
# ----------------------------------------------------------------------------

def fases_de(filas):
    d, out, ult = fases.DetectorFases(), [], None
    for f in filas:
        t = float(f["t_pc"])
        if ult is not None and t - ult < 1.0:
            continue
        ult = t
        out += [(e.get("fase") or e["evento"], f["fase_verdad"]) for e in d.paso(f, t)]
    return out


def test_fases_de_un_vuelo_normal_en_orden():
    vistas = [f for f, _ in fases_de(sv.simular()) if f in fases.FASES]
    assert vistas == fases.FASES


@pytest.mark.parametrize("nombre,kw", sv.EJEMPLOS)
def test_cada_fase_cae_cerca_de_la_verdad(nombre, kw):
    # La fase detectada tiene que coincidir con la del simulador o ser la vecina (los
    # umbrales no son los mismos: el detector no sabe lo que el simulador "piensa").
    vecinas = {
        "puerta": {"parqueado"}, "rodaje_salida": {"taxi_salida"}, "despegue": {"despegue"},
        "ascenso": {"ascenso"}, "crucero": {"crucero", "ascenso"},
        "descenso": {"descenso", "crucero"}, "aproximacion": {"descenso", "aproximacion"},
        "aterrizaje": {"toque", "aproximacion"}, "rodaje_llegada": {"frenado", "taxi_llegada"},
        "llegada": {"parqueado_llegada"},
    }
    for fase, verdad in fases_de(sv.simular(**kw)):
        if fase in vecinas:
            assert verdad in vecinas[fase], (nombre, fase, verdad)


def test_motor_y_al_aire_no_inventa_un_crucero_en_el_circuito():
    evs = [f for f, _ in fases_de(sv.simular(escenario="motor_y_al_aire", semilla=3))]
    i = evs.index("motor_y_al_aire")
    assert "crucero" not in evs[i:] and "descenso" not in evs[i:]
    assert evs[-3:] == ["aterrizaje", "rodaje_llegada", "llegada"]


def test_rebote_se_avisa_y_no_es_un_despegue():
    evs = [f for f, _ in fases_de(sv.simular(escenario="rebote", toque_fpm=-480, semilla=4))]
    assert evs.count("toque") == 1 and "rebote" in evs
    assert evs[evs.index("toque"):].count("ascenso") == 0


def test_baches_en_crucero_no_son_descenso():
    d = fases.DetectorFases()
    base = {"lat": 5.0, "lon": -75.0, "alt": 30000, "agl": 29000, "gs": 450, "vs": 0, "on_ground": 0}
    d.paso(base, 0)
    assert d.fase == "crucero"
    for t in range(1, 200):
        lon = -75.0 + t * 0.002
        vs = -900 if t % 15 < 5 else 0      # 5 s bajando cada 15: turbulencia
        d.paso(dict(base, lon=lon, vs=vs), t)
    assert d.fase == "crucero"


def test_pausa_y_menu_no_cuentan():
    d = fases.DetectorFases()
    assert d.paso({"lat": None, "lon": None}, 0) == []
    assert d.paso({"lat": 5, "lon": -75, "pausado": True, "on_ground": 1, "gs": 0}, 1) == []
    assert d.fase is None


def test_teletransporte_se_ubica_en_silencio():
    d = fases.DetectorFases()
    d.paso({"lat": 6.16, "lon": -75.42, "alt": 7025, "agl": 0, "gs": 0, "vs": 0, "on_ground": 1}, 0)
    evs = d.paso({"lat": 10.4, "lon": -75.5, "alt": 33000, "agl": 33000, "gs": 460, "vs": 0,
                  "on_ground": 0}, 1)
    assert evs[0]["evento"] == "salto"
    assert evs[1] == {"evento": "fase", "fase": "crucero", "t": 1, "silencioso": True}


def test_la_llegada_larga_vuelve_a_ser_puerta_para_el_vuelo_siguiente():
    d = fases.DetectorFases()
    d.fase, d.desde = "llegada", 0
    d.ultimo_pos, d.ultimo_t = (4.70, -74.14), 0
    evs = d.paso({"lat": 4.70, "lon": -74.14, "alt": 8360, "agl": 0, "gs": 0, "vs": 0,
                  "on_ground": 1}, fases.T_VUELTA_PUERTA + 1)
    assert d.fase == "puerta" and evs[0]["silencioso"]


# ----------------------------------------------------------------------------
# Anuncios de un vuelo entero
# ----------------------------------------------------------------------------

def test_vuelo_normal_dice_todos_los_anuncios_una_vez_y_en_orden():
    assert claves(volar(sv.simular())) == SECUENCIA


def test_a_4x_tambien():
    assert claves(volar(sv.simular(**sv.EJEMPLOS[2][1]))) == SECUENCIA


def test_motor_y_al_aire_avisa_el_capitan():
    dichos = volar(sv.simular(escenario="motor_y_al_aire", semilla=3))
    c = claves(dichos)
    assert c == SECUENCIA[:7] + ["motor_y_al_aire"] + SECUENCIA[7:]
    assert dichos[7]["quien"] == "capitan"


def test_los_textos_llevan_los_datos_del_despacho():
    d = {a["clave"]: a for a in volar(sv.simular())}
    assert "Satena" in d["embarque"]["texto"] and "9R 1132" in d["embarque"]["texto"]
    assert "Bogotá" in d["rodaje_llegada"]["texto"]
    assert "veinticuatro mil pies" in d["crucero"]["texto"]
    assert d["crucero"]["quien"] == "capitan" and d["seguridad"]["campana"] == 2
    assert d["embarque"]["voz"] == "es-MX"
    for a in d.values():
        assert "{" not in a["texto"] and "[" not in a["texto"], a


def test_arrancar_la_app_en_pleno_crucero_no_repite_lo_de_antes():
    filas = sv.simular()
    i = next(i for i, f in enumerate(filas) if f["fase_verdad"] == "crucero") + 100
    assert claves(volar(filas[i:])) == ["descenso", "aproximacion", "rodaje_llegada", "llegada"]


def test_aerolinea_de_carga_no_tiene_anuncios_de_pasajeros():
    est = json.loads(json.dumps(VIAJE))
    est["viaje"]["aerolinea"] = "avianca_cargo"
    assert volar(sv.simular(), est) == []


def test_sin_despacho_usa_la_aerolinea_del_titulo_del_avion():
    dichos = volar(sv.simular(), {}, cambiar=lambda i, f: dict(f, aircraft="Airbus A320neo Avianca"))
    assert claves(dichos) == SECUENCIA
    assert any("Avianca" in a["texto"] for a in dichos)
    for a in dichos:   # sin destino: las partes con {destino} se omiten
        assert "{" not in a["texto"] and "[" not in a["texto"], a


def test_sin_aerolinea_ni_despacho_hay_textos_genericos():
    dichos = volar(sv.simular(), {}, cambiar=lambda i, f: dict(f, aircraft="Cessna 172"))
    assert claves(dichos) == SECUENCIA


def test_aerolinea_en_ingles_habla_en_ingles():
    est = json.loads(json.dumps(VIAJE))
    est["viaje"].update(aerolinea="british_airways", aerolinea_nombre="British Airways")
    d = {a["clave"]: a for a in volar(sv.simular(), est)}
    assert d["crucero"]["voz"] == "en-GB"
    assert "24,000 feet" in d["crucero"]["texto"]
    assert "captain" in d["crucero"]["texto"]


def test_no_repite_la_misma_frase_seguida():
    ctx = cabina.contexto({"alt": 30000, "local_time": 40000}, VIAJE)
    ctx["estilo"] = "completo"
    rot = {}
    a, b = cabina.armar("crucero", ctx, rot), cabina.armar("crucero", ctx, rot)
    assert a and b and a != b


# ----------------------------------------------------------------------------
# Textos
# ----------------------------------------------------------------------------

def test_rellenar_omite_lo_que_falta():
    p = "Bienvenidos a bordo[ del vuelo {vuelo}][ con destino a {destino}]."
    assert cabina.rellenar(p, {"vuelo": "AV 12"}) == "Bienvenidos a bordo del vuelo AV 12."
    assert cabina.rellenar(p, {}) == "Bienvenidos a bordo."
    assert cabina.rellenar("Gracias por volar con {aerolinea}.", {}) is None


@pytest.mark.parametrize("pies,texto", [
    (33000, "treinta y tres mil pies"), (24500, "veinticuatro mil quinientos pies"),
    (21000, "veintiún mil pies"), (1000, "mil pies"), (9500, "nueve mil quinientos pies"),
    (40100, "cuarenta mil pies"), (300, None),
])
def test_altitud_en_palabras(pies, texto):
    assert cabina.altitud_hablada(pies) == texto


def test_hora_y_saludo():
    assert cabina.hora_txt(14 * 3600 + 35 * 60) == "14:35"
    assert cabina.saludo(8 * 3600) == "Buenos días"
    assert cabina.saludo(15 * 3600) == "Buenas tardes"
    assert cabina.saludo(21 * 3600) == "Buenas noches"
    assert cabina.saludo(21 * 3600, "en") == "Good evening"


def test_todos_los_textos_se_pueden_decir_con_y_sin_datos():
    lleno = {"saludo": "Hola", "aerolinea": "Avianca", "vuelo": "AV 12", "origen": "Rionegro",
             "destino": "Bogotá", "altitud": "mil pies", "hora_local": "10:00", "llegada": "11:00"}
    for idioma in ("es", "en"):
        for clave in cabina.TEXTOS["quien"]:
            por_estilo = cabina.TEXTOS[idioma][clave]
            assert por_estilo.get("*"), (idioma, clave)
            for estilo, variantes in por_estilo.items():
                for p in variantes:
                    assert p.count("[") == p.count("]"), p
                    texto = cabina.rellenar(p, lleno)
                    assert texto and not re.search(r"[{}\[\]]", texto), (idioma, clave, p)
            # Sin ningún dato, alguna genérica tiene que servir (si no, ese anuncio se pierde)
            ctx = {"idioma": idioma, "estilo": "*", "saludo": "Hola"}
            assert cabina.armar(clave, ctx, {}), (idioma, clave)


def test_la_cabina_no_toca_el_simulador():
    # Regla 0: ni SimConnect ni variables nuevas; solo lee `state`.
    for nombre in ("cabina.py", "fases.py"):
        src = open(os.path.join(RAIZ, "server", nombre), encoding="utf-8").read()
        assert "SimConnect" not in src.replace("NO toca SimConnect", "")
        assert "aq." not in src and "sim_aq" not in src


# ----------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------

def test_api_cabina_y_desde(cliente):
    volar(sv.simular())
    d = cliente.get("/api/cabina").get_json()
    assert d["ultimo_id"] == len(SECUENCIA) and len(d["anuncios"]) == len(SECUENCIA)
    assert d["fase"] == "llegada" and d["ahora"] > 0
    d = cliente.get("/api/cabina?desde=7").get_json()
    assert [a["clave"] for a in d["anuncios"]] == SECUENCIA[7:]


def test_api_probar(cliente):
    r = cliente.post("/api/cabina/probar", json={"clave": "embarque"})
    assert r.status_code == 200 and r.get_json()["anuncio"]["clave"] == "embarque"
    assert cliente.get("/api/cabina?desde=0").get_json()["ultimo_id"] == 1
    assert cliente.post("/api/cabina/probar", json={"clave": "nada"}).status_code == 400


def test_corchetes_anidados_y_sin_doble_punto():
    p = "En crucero[ a {altitud}].[ Llegaremos a {destino}[ hacia las {llegada}].]"
    assert cabina.rellenar(p, {"altitud": "mil pies"}) == "En crucero a mil pies."
    assert cabina.rellenar(p, {"destino": "Cali", "llegada": "9:00"}) == \
        "En crucero. Llegaremos a Cali hacia las 9:00."
    assert cabina.rellenar(p, {"llegada": "9:00"}) == "En crucero."
