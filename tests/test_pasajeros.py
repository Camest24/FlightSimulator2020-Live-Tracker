"""Pasajeros (Etapa E): humor, puntaje, comentarios y reseña."""
import json
import os
import sys

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "tools", "fase0"))
import simular_vuelo as sv  # noqa: E402

from server import cabina, flota, pasajeros  # noqa: E402

VIAJE = {"viaje": {"aerolinea": "satena", "aerolinea_nombre": "Satena", "tipo": "AT76", "tramos": [
    {"vuelo": "9R 1132", "origen": "SKRG", "destino": "SKBO", "origen_nombre": "Rionegro",
     "destino_nombre": "Bogotá", "sta": 36000 + 1900}]}, "tramo": 0}


def volar(kw, est=VIAJE, cambiar=None):
    filas = sv.simular(**kw)
    ult, t0 = None, float(filas[0]["t_pc"])
    for i, f in enumerate(filas):
        t = float(f["t_pc"])
        if ult is not None and t - ult < 1:
            continue
        ult = t
        f = dict(f, local_time=36000 + (t - t0))
        if cambiar:
            f = cambiar(i, f)
        cabina.procesar(f, t, est)
    return cabina.resumen_pasajeros()


# ----------------------------------------------------------------------------
# Piezas
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("fpm,clase", [(-40, "muy_suave"), (-200, "suave"), (-300, "firme"),
                                       (-500, "duro"), (-700, "muy_duro")])
def test_clase_aterrizaje(fpm, clase):
    assert pasajeros.clase_aterrizaje(fpm)[0] == clase


def test_widebody_tolera_un_toque_mas_firme():
    assert pasajeros.clase_aterrizaje(-280)[0] == "firme"
    assert pasajeros.clase_aterrizaje(-280, "widebody")[0] == "suave"


def test_notas_y_estados():
    assert [pasajeros.nota(p) for p in (110, 97, 90, 80, 70, 10)] == ["S+", "S", "A", "B", "C", "D"]
    assert pasajeros.estado_humor(10) == "Furiosos" and pasajeros.estado_humor(100) == "Encantados"


def base(**kw):
    m = {"lat": 5.0, "lon": -75.0, "alt": 20000, "agl": 15000, "gs": 400, "ias": 250, "vs": 0,
         "bank": 0, "on_ground": False, "sim_rate": 1}
    m.update(kw)
    return m


def test_el_humor_vuelve_solo_a_la_base():
    p = pasajeros.Pasajeros()
    p.paso(base(), 0, "crucero")
    p._impulso(-30)
    for t in range(1, 1800):
        p.paso(base(), t, "crucero")
    assert abs(p.humor - pasajeros.HUMOR_BASE) < 2


def test_inclinacion_fuerte_castiga_y_asusta():
    p = pasajeros.Pasajeros()
    nuevos = []
    for t in range(10):
        nuevos += p.paso(base(bank=50), t, "crucero")
    assert [c["clave"] for c in nuevos] == ["banco_fuerte"]
    assert p.puntos[0][1] == "Inclinación de más de 45°" and p.puntos[0][2] == -8
    assert p.humor < 65 and p.resumen()["nervios"]


def test_a_4x_no_cuentan_los_castigos_chicos():
    p = pasajeros.Pasajeros()
    for t in range(30):
        p.paso(base(bank=50, sim_rate=4), t, "crucero")
    assert p.puntos == []


def test_modo_chill_castiga_la_mitad_y_auto_es_chill_en_privados():
    p = pasajeros.Pasajeros()
    p.modo = "chill"
    for t in range(10):
        p.paso(base(bank=50), t, "crucero")
    assert p.puntos[0][2] == -4
    p = pasajeros.Pasajeros()
    p.paso(base(), 0, "crucero", ctx={"categoria": "privado"})
    assert p.modo_efectivo() == "chill"
    p.paso(base(), 1, "crucero", ctx={"categoria": "widebody"})
    assert p.modo_efectivo() == "estandar"


def test_presupuesto_de_comentarios():
    p = pasajeros.Pasajeros()
    dichos = []
    for t in range(0, 600):
        bank = 35 if (t // 100) % 2 == 0 else 0      # una curva fuerte cada 200 s
        dichos += p.paso(base(bank=bank), t, "crucero")
    assert 1 <= len(dichos) <= 3
    assert all(b["t"] - a["t"] >= pasajeros.COMENTARIO_PAUSA for a, b in zip(dichos, dichos[1:]))


def test_el_fpm_del_toque_llega_despues_y_el_viejo_no_sirve():
    p = pasajeros.Pasajeros()
    viejo = {"fpm": -900, "t": 50}                    # de un vuelo anterior
    p.paso(base(vs=-150, aterrizaje=viejo), 99, "aproximacion")
    p.paso(base(on_ground=True, aterrizaje=viejo), 100, "aterrizaje", eventos=[{"evento": "toque"}])
    assert p.puntos == []                             # espera: el -900 es viejo
    p.paso(base(on_ground=True, aterrizaje={"fpm": -120, "t": 100.5}), 102, "aterrizaje")
    assert p.puntos[0][1].startswith("Aterrizaje suave")


def test_si_nunca_llega_el_fpm_usa_la_ultima_vs_en_el_aire():
    p = pasajeros.Pasajeros()
    p.paso(base(vs=-520), 99, "aproximacion")
    p.paso(base(on_ground=True), 100, "aterrizaje", eventos=[{"evento": "toque"}])
    for t in range(101, 112):
        p.paso(base(on_ground=True), t, "aterrizaje")
    assert p.puntos[0][1] == "Aterrizaje duro (-520 ft/min)"


# ----------------------------------------------------------------------------
# Vuelos enteros (por la cabina, como en la app)
# ----------------------------------------------------------------------------

def test_vuelo_bueno_cinco_estrellas():
    r = volar({})
    z = r["resena"]
    assert z["estrellas"] == 5 and z["nota"] == "S+"
    assert [c["clave"] for c in r["comentarios"]] == ["despegue", "aterrizaje_suave", "llegada_bien"]
    assert ("Llegada a tiempo", 5) in [(m["motivo"], m["puntos"]) for m in z["motivos"]]


def test_aterrizaje_duro_con_rebote():
    r = volar(dict(escenario="rebote", toque_fpm=-480, semilla=4))
    z = r["resena"]
    motivos = [m["motivo"] for m in z["motivos"]]
    assert motivos[0].startswith("Aterrizaje duro") and "Rebote al aterrizar" in motivos
    assert z["nota"] == "C" and z["estrellas"] <= 3
    assert "rebote" in [c["clave"] for c in r["comentarios"]]


def test_llegar_tarde_resta():
    est = json.loads(json.dumps(VIAJE))
    est["viaje"]["tramos"][0]["sta"] = 36000 + 600          # imposible: llega ~22 min tarde
    z = volar({}, est)["resena"]
    tarde = [m for m in z["motivos"] if m["motivo"].startswith("Llegada")][0]
    assert "tarde" in tarde["motivo"] and tarde["puntos"] < 0


def test_vuelo_de_carga_sin_pasajeros():
    est = json.loads(json.dumps(VIAJE))
    est["viaje"]["aerolinea"] = "avianca_cargo"
    r = volar({}, est)
    assert r["sin_pasajeros"] and r["comentarios"] == []
    assert r["resena"]["texto"] is None and r["resena"]["puntaje"] > 0


def test_el_resultado_va_una_vez_al_historial():
    volar({})
    r = cabina.resultado_para_archivar()
    assert r["estrellas"] == 5
    assert cabina.resultado_para_archivar() is None


def test_archivar_antes_de_la_puerta_arma_la_resena_ahi():
    filas = sv.simular()
    i = next(i for i, f in enumerate(filas) if f["fase_verdad"] == "frenado") + 40
    ult, t0 = None, float(filas[0]["t_pc"])
    for f in filas[:i]:
        t = float(f["t_pc"])
        if ult is not None and t - ult < 1:
            continue
        ult = t
        cabina.procesar(dict(f, local_time=36000 + (t - t0)), t, VIAJE)
    assert cabina._detector.fase in ("aterrizaje", "rodaje_llegada")   # no llegó a la puerta
    r = cabina.resultado_para_archivar()
    assert r and r["puntaje"] == 100 and r["estrellas"] >= 4   # aterrizaje suave: 0 puntos
    assert cabina.resultado_para_archivar() is None


# ----------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------

def test_api_pasajeros_y_modo(cliente, datos_temporales):
    d = cliente.get("/api/cabina").get_json()
    assert d["pasajeros"]["humor"] == 75 and d["pasajeros"]["modo"] == "auto"
    r = cliente.post("/api/cabina/modo", json={"modo": "exigente"}).get_json()
    assert r["ok"] and r["pasajeros"]["modo_efectivo"] == "exigente"
    assert json.load(open(datos_temporales / "cabina.json", encoding="utf-8"))["modo"] == "exigente"
    cabina._pasajeros.modo = "auto"
    assert cabina.cargar_modo() == "exigente"
    assert cliente.post("/api/cabina/modo", json={"modo": "loco"}).status_code == 400


def test_api_comentarios_desde(cliente):
    volar({})
    todos = cliente.get("/api/cabina").get_json()["pasajeros"]["comentarios"]
    assert len(todos) == 3
    d = cliente.get("/api/cabina?desde_com=%d" % todos[0]["id"]).get_json()["pasajeros"]
    assert len(d["comentarios"]) == 2 and d["ultimo_comentario"] == todos[-1]["id"]


def test_a_sim_rate_alto_la_resena_espera_al_archivado():
    # A 16x la cabina pasa de "llegada" a "puerta" (180 s de sim) en segundos reales;
    # la reseña tiene que seguir ahí cuando la app archive (~45 s reales después).
    filas = sv.simular()
    ult, t0 = None, float(filas[0]["t_pc"])
    ultima = filas[-1]
    for f in filas:
        t = float(f["t_pc"])
        if ult is not None and t - ult < 1:
            continue
        ult = t
        cabina.procesar(dict(f, sim_rate=16, local_time=36000 + (t - t0)), t0 + (t - t0) / 16, VIAJE)
    t_fin = t0 + (float(ultima["t_pc"]) - t0) / 16
    for k in range(60):     # un minuto real quieto en la puerta, a 16x
        cabina.procesar(dict(ultima, sim_rate=16), t_fin + k + 1, VIAJE)
    assert cabina._detector.fase == "puerta"
    assert cabina.resumen_pasajeros()["resena"]["estrellas"] == 5    # el panel la sigue mostrando
    assert cabina.resultado_para_archivar()["estrellas"] == 5


# ---------------------------------------------------------------------------
# Mapa de asientos y quién dice cada comentario (idea del usuario)
# ---------------------------------------------------------------------------

def test_asientos_del_vuelo_y_quien_comenta():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=3)
    n = len(p.asientos)
    assert 0.72 * 180 - 1 <= n <= 0.96 * 180
    assert all(-pasajeros.CARACTER <= c <= pasajeros.CARACTER for c in p.asientos.values())
    q = pasajeros.Pasajeros()
    q.reiniciar(semilla=3)
    assert q.asientos == p.asientos                          # misma semilla, mismo avión
    c = p._comentar("despegue", 0.0, grande=True)
    assert c["asiento"] in p.asientos
    r = p.resumen()
    assert r["asientos"] == p.asientos and r["filas"] == 30 and r["letras"] == "ABCDEF"
    # Las quejas salen sobre todo de los nerviosos
    p._rng.seed(1)
    quejas = [p._quien("mal") for _ in range(400)]
    prom = sum(p.asientos[a] for a in quejas) / len(quejas)
    assert prom < -3


def test_pasajeros_con_nombre_segun_el_idioma():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=5)
    p.paso({"lat": 6.0, "lon": -75.0, "on_ground": True}, 0.0, "puerta",
           ctx={"idioma": "es", "slug": "avianca", "aerolinea": "Avianca"})
    assert set(p.nombres) == set(p.asientos) and len(set(p.nombres.values())) == len(p.nombres)
    hispanos = sum(n.split()[0] in pasajeros.NOMBRES["es_latam"]["nombres"] for n in p.nombres.values())
    assert hispanos > 0.7 * len(p.nombres)
    c = p._comentar("despegue", 0.0, grande=True)
    assert c["nombre"] == p.nombres[c["asiento"]]
    assert p.resumen()["nombres"] == p.nombres
    # De carga: nadie
    q = pasajeros.Pasajeros()
    q.paso({"lat": 6.0, "lon": -75.0}, 0.0, "puerta", ctx={"estilo": "carga"})
    assert q.nombres == {}


def test_cabina_por_tipo_hora_y_peso():
    # Cada tipo de la flota tiene su cabina
    assert [t for t in flota.TIPOS if t not in pasajeros.CABINAS] == []
    assert len(pasajeros.asientos_de("AT76")) == 72 and len(pasajeros.asientos_de("B77W")) == 10 * 4 + 38 * 10
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=1)
    p.paso({"lat": None}, 0.0, "embarque", ctx={"tipo": "AT76", "hora_seg": 3 * 3600})
    assert p.tipo == "AT76" and all(a[-1] in "ABCD" for a in p.asientos)
    assert len(p.asientos) <= 0.55 * 72                       # de madrugada, medio vacío
    assert p.resumen()["zonas"][0]["letras"] == "AB_CD" and p.resumen()["cabina"] == "ATR 72-600"
    # Con carga útil, manda el peso
    p.paso({"lat": None}, 1.0, "embarque", ctx={"tipo": "AT76", "hora_seg": 3 * 3600, "carga_util_lb": 60 * 230})
    assert len(p.asientos) == 60 and set(p.nombres) == set(p.asientos)
    p.paso({"lat": None}, 2.0, "embarque", ctx={"tipo": "AT76", "carga_util_lb": 999 * 230})
    assert len(p.asientos) == 72                              # no más que los asientos
    # En el aire ya no se cambia a nadie
    p.en_el_aire = True
    p.paso({"lat": None}, 3.0, "crucero", ctx={"tipo": "B738", "carga_util_lb": 10 * 230})
    assert p.tipo == "AT76" and len(p.asientos) == 72
    assert pasajeros.ocupacion_para(7 * 3600) == (0.85, 1.00)


def test_region_de_los_nombres_segun_la_aerolinea():
    r = pasajeros.region_de
    assert r("latam", "LATAM") == "es_latam" and r(None, "Iberia") == "es_es" and r("azul") == "pt_br"
    assert r(None, "TAP") == "pt_br" and r(None, "Air France Cargo") == "fr" and r(None, "SWISS") == "de"
    assert r(None, "China Eastern") == "asia" and r(None, "Eastern") == "en" and r(None, "Turkish Airlines") == "mena"
    assert r(None, "KLM") == "eu_other" and r(None, "Airbus") == "default" and r(None, None) == "default"
    assert set(pasajeros.NOMBRES) == {"es_latam", "es_es", "pt_br", "en", "fr", "de", "it", "eu_other", "mena", "asia"}
