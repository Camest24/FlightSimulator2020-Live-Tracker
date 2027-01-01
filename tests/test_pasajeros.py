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
    # B77W: la cabina real de server/datos/cabinas.json (2026-12-21), no la aproximada de antes
    assert len(pasajeros.asientos_de("AT76")) == 72 and len(pasajeros.asientos_de("B77W")) == 402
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


def test_personalidades_sesgo_y_triggers():
    esperadas = {"frecuente", "nervioso", "ejecutivo", "turista", "exigente", "durmiente",
                 "medico", "impaciente", "familia", "chistoso", "esceptico", "fanatico"}
    assert set(pasajeros.PERSONALIDADES) == esperadas
    assert set(pasajeros.EDAD_RANGO) == esperadas
    for cfg in pasajeros.PERSONALIDADES.values():
        lo, hi = cfg["sesgo"]
        assert cfg["peso"] > 0 and -pasajeros.CARACTER <= lo <= hi <= pasajeros.CARACTER
        assert cfg["etiqueta"] and cfg["triggers"]
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=7)
    assert set(p.perfiles) == set(p.asientos)
    assert p.resumen()["perfiles"] == p.perfiles
    for a, c in p.asientos.items():
        lo, hi = pasajeros.PERSONALIDADES[p.perfiles[a]]["sesgo"]
        assert lo <= c <= hi
    # Prioriza asientos con trigger coincidente en _quien y _comentar
    p.asientos = {"1A": -12, "1B": 10, "1C": 8}
    p.perfiles = {"1A": "nervioso", "1B": "turista", "1C": "durmiente"}
    p.nombres = {"1A": "Ana", "1B": "Luis", "1C": "Sol"}
    for _ in range(20):
        assert p._quien("mal", "turbulencia") == "1A"
        assert p._quien("bien", "despegue") == "1B"
    c = p._comentar("turbulencia", 10.0, grande=True)
    assert c["asiento"] == "1A"
    # Sin ningún asiento con trigger para la clave: fallback a la cabina entera
    assert p._quien("mal", "clave_sin_trigger") in p.asientos


def test_eventos_raros_definicion_y_desmayo_con_medico():
    ev = pasajeros.EVENTOS_RAROS
    assert set(ev) == {"desmayo", "crisis_panico", "pasajero_conflictivo", "amenaza"}
    assert ev["desmayo"]["requiere_desvio"] and ev["desmayo"]["bonus_si_hay_medico"]
    assert ev["desmayo"]["fases"] == ("crucero", "descenso")
    assert not ev["crisis_panico"]["requiere_desvio"] and ev["crisis_panico"]["prefiere"] == "nervioso"
    assert ev["crisis_panico"]["fases"] == ("ascenso", "crucero")
    assert ev["pasajero_conflictivo"]["requiere_desvio"] and ev["pasajero_conflictivo"]["prefiere"] == "exigente"
    assert ev["pasajero_conflictivo"]["fases"] == ("crucero",)

    # Desmayo con médico a bordo
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=11)
    p.asientos = {"1A": -5, "2B": 8}
    p.perfiles = {"1A": "turista", "2B": "medico"}
    p.nombres = {"1A": "Ana Ruiz", "2B": "Dra. Sofía Gil"}
    asientos_antes = dict(p.asientos)
    c = p._activar_evento_raro("desmayo", 100.0)
    assert c and c["clave"] == "desmayo" and "médico" in c["texto"].lower()
    assert p.evento_raro_usado and p.evento_raro["medico_a_bordo"] and p.evento_raro["medico_asiento"] == "2B"
    assert p.resumen()["requiere_desvio"] is True and p.resumen()["evento_raro"]["clave"] == "desmayo"
    assert p.asientos == asientos_antes and all(-18 <= v <= 18 for v in p.asientos.values())
    humor_con_medico = p.humor
    # Máximo uno por vuelo
    assert p._activar_evento_raro("crisis_panico", 200.0) is None

    # Desmayo sin médico a bordo: pega más al humor
    q = pasajeros.Pasajeros()
    q.reiniciar(semilla=11)
    q.asientos = {"1A": -5, "2B": 8}
    q.perfiles = {"1A": "turista", "2B": "frecuente"}
    q.nombres = {"1A": "Ana Ruiz", "2B": "Luis Mora"}
    c2 = q._activar_evento_raro("desmayo", 100.0)
    assert c2 and not q.evento_raro["medico_a_bordo"] and q.resumen()["requiere_desvio"] is True
    assert q.humor < humor_con_medico


def test_eventos_raros_preferencias_y_disparo_en_paso(monkeypatch):
    # crisis_panico prefiere nervioso; pasajero_conflictivo prefiere exigente
    # (sin edades: las del sorteo podían dejar un niño en 1A, y un niño no protagoniza un evento)
    p = pasajeros.Pasajeros()
    p.asientos = {"1A": -14, "1B": 10, "1C": -15}
    p.perfiles = {"1A": "nervioso", "1B": "turista", "1C": "exigente"}
    p.nombres = {"1A": "Nora", "1B": "Tito", "1C": "Eva"}
    p.edades = {}
    c = p._activar_evento_raro("crisis_panico", 50.0)
    assert c["asiento"] == "1A" and p.resumen()["requiere_desvio"] is False

    p.reiniciar(semilla=2)
    assert not p.evento_raro_usado and p.evento_raro is None
    p.asientos = {"1A": -14, "1B": 10, "1C": -15}
    p.perfiles = {"1A": "nervioso", "1B": "turista", "1C": "exigente"}
    p.nombres = {"1A": "Nora", "1B": "Tito", "1C": "Eva"}
    p.edades = {}
    c2 = p._activar_evento_raro("pasajero_conflictivo", 60.0)
    assert c2["asiento"] == "1C" and p.resumen()["requiere_desvio"] is True

    # Disparo vía paso() respetando fase, límite de 1 por vuelo y vuelos de carga
    monkeypatch.setattr(pasajeros, "EVENTO_RARO_ESCALA", 1_000_000.0)
    v = pasajeros.Pasajeros()
    v.reiniciar(semilla=3)
    v.paso(base(on_ground=True), 0, "puerta")
    v.paso(base(on_ground=True), 1, "puerta")
    assert not v.evento_raro_usado                            # en puerta no ocurre
    nuevos = v.paso(base(), 2, "crucero")
    assert v.evento_raro_usado and any(x["clave"] in pasajeros.EVENTOS_RAROS for x in nuevos)
    ev1 = v.evento_raro
    v.paso(base(), 3, "crucero")
    assert v.evento_raro == ev1                               # no se repite en el mismo vuelo
    assert all(-18 <= x <= 18 for x in v.asientos.values())

    # Carga: nunca ocurre
    carga = pasajeros.Pasajeros()
    carga.paso(base(), 0, "crucero", ctx={"estilo": "carga"})
    carga.paso(base(), 1, "crucero", ctx={"estilo": "carga"})
    assert not carga.evento_raro_usado and carga.evento_raro is None


def test_anuncio_voz_clasificacion_humor_y_reacciones(monkeypatch):
    assert pasajeros.clasificar_anuncio_voz("Atención, emergencia en motor derecho")["intencion"] == "emergencia_incidente"
    assert pasajeros.clasificar_anuncio_voz("Abróchense los cinturones por turbulencia")["intencion"] == "turbulencia_mal_clima"
    assert pasajeros.clasificar_anuncio_voz("Tripulación a sus puestos, suban las mesitas")["intencion"] == "seguridad_cabina"
    assert pasajeros.clasificar_anuncio_voz("Tenemos un retraso por tráfico aéreo")["intencion"] == "retraso_demora"
    assert pasajeros.clasificar_anuncio_voz("Estamos volando a 34 mil pies con cielo despejado")["intencion"] == "datos_vuelo"
    assert pasajeros.clasificar_anuncio_voz("Buenas tardes, bienvenidos a bordo")["intencion"] == "saludo_despedida"
    assert pasajeros.clasificar_anuncio_voz("¿Cuál es su color favorito?")["intencion"] == "broma_casual_random"
    assert pasajeros.clasificar_anuncio_voz("mmm")["intencion"] == "sin_sentido_ruido"

    # Sin micro-charla para probar selección directa + anti-repetición + memoria cruzada
    monkeypatch.setattr(pasajeros, "PROB_MICRO_CHARLA", 0.0)
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=9)
    p.asientos = {"1A": -12, "1B": 10, "1C": -8, "2A": -4}
    p.perfiles = {"1A": "nervioso", "1B": "turista", "1C": "impaciente", "2A": "ejecutivo"}
    p.nombres = {"1A": "Nora", "1B": "Tito", "1C": "Inés", "2A": "Carlos"}
    h0 = p.humor
    res = p.anuncio_voz("Tenemos un retraso de 20 minutos por congestión")
    assert res["intencion"] == "retraso_demora" and res["tono"] == "mal" and -10 <= res["delta_humor"] < 0
    assert p.humor < h0 and len(res["reacciones"]) == 2
    assert all(r["perfil"] in ("impaciente", "ejecutivo", "exigente", "esceptico", "durmiente") for r in res["reacciones"])
    assert len({r["asiento"] for r in res["reacciones"]}) == 2

    # Pregunta casual: jamás cae en muletilla robótica y no repite frases en el mismo vuelo
    r_broma1 = p.anuncio_voz("¿Cuál es su color favorito?")
    r_broma2 = p.anuncio_voz("¿Les gusta el café con leche?")
    assert r_broma1["intencion"] == "broma_casual_random" and r_broma2["intencion"] == "broma_casual_random"
    textos = [x["texto"] for x in r_broma1["reacciones"] + r_broma2["reacciones"]]
    assert len(set(textos)) == len(textos)
    assert all("gracias por la actualización" not in t.lower() for t in textos)

    # Referencia cruzada en memoria corta: promete cielo despejado y luego avisa turbulencia
    p.anuncio_voz("Volamos a 35 mil pies, cielo despejado y vuelo suave")
    r_cross = p.anuncio_voz("Abróchense los cinturones por turbulencia fuerte")
    assert r_cross["intencion"] == "turbulencia_mal_clima"
    assert r_cross["reacciones"][0]["texto"] in pasajeros.CABINA_VIVA["referencias_cruzadas"]["clima_contradicho"]

    # Micro-charla cruzada (responde_a apunta al asiento del primer pasajero)
    monkeypatch.setattr(pasajeros, "PROB_MICRO_CHARLA", 1.0)
    r_mc = p.anuncio_voz("¿Alguien quiere cantar karaoke?")
    assert r_mc["micro_charla"] is True and len(r_mc["reacciones"]) == 2
    assert r_mc["reacciones"][0]["responde_a"] is None
    assert r_mc["reacciones"][1]["responde_a"] == r_mc["reacciones"][0]["asiento"]

    # Carga: sin reacciones ni cambios de humor
    p.sin_pasajeros = True
    res3 = p.anuncio_voz("Emergencia")
    assert res3["delta_humor"] == 0 and res3["reacciones"] == []


def test_api_anuncio_voz(cliente):
    r_vacio = cliente.post("/api/anuncio_voz", json={"texto": "   "})
    assert r_vacio.status_code == 400 and not r_vacio.get_json()["ok"]

    r_turb = cliente.post("/api/anuncio_voz", json={"texto": "Señores pasajeros, ligera turbulencia, abrochen cinturones"})
    d = r_turb.get_json()
    assert r_turb.status_code == 200 and d["ok"]
    assert d["intencion"] == "turbulencia_mal_clima" and d["delta_humor"] < 0 and len(d["reacciones"]) >= 1
    assert d["pasajeros"]["humor"] < 75

    r_ok = cliente.post("/api/anuncio_voz", json={"texto": "Buenos días, bienvenidos a bordo"})
    d2 = r_ok.get_json()
    assert r_ok.status_code == 200 and d2["ok"] and d2["intencion"] == "saludo_despedida" and d2["delta_humor"] > 0

    r_cas = cliente.post("/api/anuncio_voz", json={"texto": "¿Cuál es su color favorito?"})
    d3 = r_cas.get_json()
    assert r_cas.status_code == 200 and d3["ok"] and d3["intencion"] == "broma_casual_random"


def test_parsear_respuesta_ia_acota_delta_y_valida_json():
    res = pasajeros._parsear_respuesta_ia(
        '```json\n{"intencion": "emergencia_incidente", "delta_humor": -99, "micro_charla": true, '
        '"reacciones": [{"personalidad": "medico", "tono": "bien", "texto": "Voy a ayudar.", "responde_a": null}, '
        '{"personalidad": "inventada", "tono": "mal", "texto": "Qué susto.", "responde_a": 0}]}\n```'
    )
    assert res["intencion"] == "emergencia_incidente" and res["delta_humor"] == -25 and res["tono"] == "mal"
    assert res["micro_charla"] is True
    assert res["reacciones"][0] == {"personalidad": "medico", "tono": "bien", "texto": "Voy a ayudar.", "responde_a": None}
    assert res["reacciones"][1] == {"personalidad": None, "tono": "mal", "texto": "Qué susto.", "responde_a": 0}

    # Rechaza muletillas robóticas prohibidas
    with pytest.raises(ValueError):
        pasajeros._parsear_respuesta_ia({
            "intencion": "datos_vuelo", "delta_humor": 2,
            "reacciones": [{"personalidad": "frecuente", "texto": "Gracias por la actualización, capitán."}],
        })

    res_pos = pasajeros._parsear_respuesta_ia(
        {"intencion": "broma_casual_random", "delta_humor": 80,
         "reacciones": [{"personalidad": "chistoso", "texto": "¡Qué alegría!"}]}
    )
    assert res_pos["delta_humor"] == 15 and res_pos["tono"] == "bien"

    for malo in ("no es json", "{}", '{"intencion":"x","delta_humor":0,"reacciones":[]}'):
        with pytest.raises(ValueError):
            pasajeros._parsear_respuesta_ia(malo)


def test_api_anuncio_voz_modo_ia_con_mock_y_fallback(cliente, monkeypatch):
    class RespFalsa:
        def __init__(self, body):
            self._body = json.dumps(body).encode("utf-8")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    # 1) Gemini Flash con mock de urlopen: inyecta reacciones en asientos compatibles
    llamadas = []

    def fake_gemini(req, timeout=None):
        llamadas.append((req.full_url, req.get_header("X-goog-api-key")))
        return RespFalsa({"candidates": [{"content": {"parts": [{"text": json.dumps({
            "intencion": "turbulencia_fuerte",
            "delta_humor": -40,
            "reacciones": [
                {"personalidad": "nervioso", "texto": "¡Me agarré fuerte del asiento!"},
                {"personalidad": "medico", "texto": "Tranquilos, respiren profundo."},
            ],
        })}]}}]})

    monkeypatch.setenv("GEMINI_API_KEY", "clave-prueba-gemini")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", fake_gemini)
    cabina._pasajeros.asientos = {"1A": -12, "2B": 8, "3C": 10}
    cabina._pasajeros.perfiles = {"1A": "nervioso", "2B": "medico", "3C": "turista"}
    cabina._pasajeros.nombres = {"1A": "Nora", "2B": "Dra. Paz", "3C": "Tito"}
    cabina._pasajeros.edades = {"1A": 40, "2B": 45, "3C": 30}        # se sorteaban: con un niño en la 3C la prueba fallaba a veces

    r = cliente.post("/api/anuncio_voz", json={"texto": "Agárrense, viene turbulencia fuerte", "modo": "ia"})
    d = r.get_json()
    assert r.status_code == 200 and d["ok"] and d["fuente"] == "ia" and d["proveedor"] == "gemini"
    assert d["delta_humor"] == -25                           # acotado a -25..+15
    assert [x["asiento"] for x in d["reacciones"]] == ["1A", "2B"]
    assert llamadas and "generativelanguage.googleapis.com" in llamadas[0][0] and llamadas[0][1] == "clave-prueba-gemini"

    # 2) Por defecto (sin modo="ia") NO llama a la IA aunque haya API key
    n_antes = len(llamadas)
    r_loc = cliente.post("/api/anuncio_voz", json={"texto": "Bienvenidos a bordo"})
    assert r_loc.get_json()["fuente"] == "local" and len(llamadas) == n_antes

    # 3) Groq con mock de urlopen
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "clave-prueba-groq")

    def fake_groq(req, timeout=None):
        assert "api.groq.com" in req.full_url and req.get_header("Authorization") == "Bearer clave-prueba-groq"
        return RespFalsa({"choices": [{"message": {"content": json.dumps({
            "intencion": "saludo_calido", "delta_humor": 20,
            "reacciones": [{"personalidad": "turista", "texto": "¡Qué buen capitán!"}],
        })}}]})

    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", fake_groq)
    r_g = cliente.post("/api/anuncio_voz", json={"texto": "Disfruten la vista", "modo": "ia"}).get_json()
    assert r_g["ok"] and r_g["fuente"] == "ia" and r_g["proveedor"] == "groq" and r_g["delta_humor"] == 15
    assert r_g["reacciones"][0]["asiento"] == "3C"

    # 4) Fallback automático a local si falla la red o no hay API key
    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("timeout")))
    r_fb = cliente.post("/api/anuncio_voz", json={"texto": "Tenemos un retraso por tráfico", "modo": "ia"}).get_json()
    assert r_fb["ok"] and r_fb["fuente"] == "local" and r_fb["intencion"] == "retraso_demora"

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    r_sin = cliente.post("/api/anuncio_voz", json={"texto": "Buenas tardes, bienvenidos", "modo": "ia"}).get_json()
    assert r_sin["ok"] and r_sin["fuente"] == "local" and r_sin["intencion"] == "saludo_despedida"


def test_el_sexo_cuadra_con_el_nombre():
    """Se sorteaba aparte: José salía mujer, en la charla y en la vista de pasajero (2026-12-23)."""
    p = pasajeros.Pasajeros()
    p._bautizar("es_latam", "SKRG", "SKBO")
    latam = pasajeros.NOMBRES["es_latam"]["nombres"]
    hombres = latam[:latam.index("Sofía")]
    vistos = [(n.split()[0] in hombres, p.generos[a]) for a, n in p.nombres.items() if n.split()[0] in latam[:20] + latam[80:]
              and n.split()[0] not in ("Andrea", "Juan")]        # un italiano Andrea es hombre y una china puede ser Juan
    assert len(vistos) > 40 and all(g == ("M" if h else "F") for h, g in vistos)
    assert len(set(p.generos.values())) == 2
    de = pasajeros.sexo_de
    assert de("José Ruiz") == "M" and de("Lucía Viva") == "F" and de("Ömer Asaf Kaya") == "M"
    assert de("Andrea Rossi", "it") == "M" and de("Andrea Gómez", "es_latam") == "F" and de("Juan Gil") == "M" and de("Zzz") is None
    p.inyectar_recurrentes([{"nombre": "José Pérez", "edad": 35, "genero": "F"}])
    assert p.generos[next(a for a, n in p.nombres.items() if n == "José Pérez")] == "M"


def test_hay_ninos_al_lado_de_su_familia():
    """Había familias pero ni un niño: lo notó el usuario (2026-12-23)."""
    vistos = 0
    for tipo in ("A20N", "B78X", "B748", "AT76"):
        p = pasajeros.Pasajeros()
        p.tipo = tipo
        p.reiniciar(semilla=5)
        p._bautizar("es_latam", "SKRG", "SKBO")
        for nino, adulto in p.con_adulto.items():
            assert 4 <= p.edades[nino] < pasajeros.NINO and p.edades[adulto] >= 18
            assert nino[:-1] == adulto[:-1] and nino in p.asientos and p.paises[nino] == p.paises[adulto]
            vistos += 1
        # Las frases sueltas son de adultos: hablan del trabajo y de la esposa
        assert not set(p._adultos()) & set(p.con_adulto) and p._quien("mal", "servicio") not in p.con_adulto
    assert vistos >= 8


def test_edad_y_genero_deterministas_por_asiento():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=19)
    q = pasajeros.Pasajeros()
    q.reiniciar(semilla=19)
    assert set(p.edades) == set(p.asientos) and set(p.generos) == set(p.asientos)
    assert p.edades == q.edades and p.generos == q.generos
    assert p.asientos == q.asientos and p.perfiles == q.perfiles
    assert all(-pasajeros.CARACTER <= c <= pasajeros.CARACTER for c in p.asientos.values())
    for a, edad in p.edades.items():
        elo, ehi = (4, pasajeros.NINO - 1) if a in p.con_adulto else pasajeros.EDAD_RANGO[p.perfiles[a]]
        assert isinstance(edad, int) and elo <= edad <= ehi
    assert all(g in pasajeros.GENEROS for g in p.generos.values())
    r = p.resumen()
    assert r["edades"] == p.edades and r["generos"] == p.generos
    # Al cambiar tipo/ocupación en tierra, edades y géneros se regeneran alineados con asientos
    p.paso({"lat": None}, 0.0, "embarque", ctx={"tipo": "AT76", "carga_util_lb": 40 * 230})
    assert len(p.asientos) == 40 and set(p.edades) == set(p.asientos) and set(p.generos) == set(p.asientos)


def test_api_stt_sin_clave_con_mock_y_sin_bloquear_lock(cliente, monkeypatch):
    import io

    # Sin audio -> 400
    r0 = cliente.post("/api/stt", data={})
    assert r0.status_code == 400 and not r0.get_json()["ok"]

    # Sin proveedor configurado -> 501 para caer a texto manual
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    r501 = cliente.post("/api/stt", data={"lang": "es", "audio": (io.BytesIO(b"OggS123"), "voz.webm")},
                        content_type="multipart/form-data")
    assert r501.status_code == 501 and not r501.get_json()["ok"]

    # Con Groq mockeado: transcribe en EN y no toca lock_cabina
    class RespStt:
        def __init__(self, body):
            self._b = json.dumps(body).encode("utf-8")

        def read(self):
            return self._b

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setenv("GROQ_API_KEY", "clave-stt-groq")
    lock_libre = []

    def fake_stt(req, timeout=None):
        assert "audio/transcriptions" in req.full_url and req.get_header("Authorization") == "Bearer clave-stt-groq"
        assert b'name="language"\r\n\r\nen\r\n' in req.data
        # Verifica que lock_cabina no esté retenido durante la llamada HTTP
        ok_lock = cabina.lock_cabina.acquire(blocking=False)
        lock_libre.append(ok_lock)
        if ok_lock:
            cabina.lock_cabina.release()
        return RespStt({"text": "Ladies and gentlemen, light turbulence ahead"})

    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", fake_stt)
    r_ok = cliente.post("/api/stt", data={"lang": "en", "audio": (io.BytesIO(b"RIFFdata"), "mic.webm")},
                        content_type="multipart/form-data")
    d = r_ok.get_json()
    assert r_ok.status_code == 200 and d["ok"] and d["lang"] == "en" and d["proveedor"] == "groq"
    assert d["texto"] == "Ladies and gentlemen, light turbulence ahead" and lock_libre == [True]

    # Fallo de red -> 502 claro
    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    r502 = cliente.post("/api/stt", data={"lang": "es", "audio": (io.BytesIO(b"RIFFdata"), "mic.webm")},
                        content_type="multipart/form-data")
    assert r502.status_code == 502 and not r502.get_json()["ok"]


def test_prueba_cabina_resolver_ssl_opcional(tmp_path):
    sys.path.insert(0, os.path.join(RAIZ, "tools"))
    import prueba_cabina as pc
    # Por defecto arranca en HTTPS (respaldo adhoc si no hay cert.pem/key.pem)
    assert pc.resolver_ssl([], {}, cert_dir=str(tmp_path)) == "adhoc"
    assert pc.resolver_ssl(["--https"], {}, cert_dir=str(tmp_path)) == "adhoc"
    # Desactivar HTTPS solo de forma explícita
    assert pc.resolver_ssl(["--no-https"], {}, cert_dir=str(tmp_path)) is None
    assert pc.resolver_ssl(["--http"], {}, cert_dir=str(tmp_path)) is None
    assert pc.resolver_ssl([], {"MSFS_HTTPS": "0"}, cert_dir=str(tmp_path)) is None
    # Prioriza data/prueba/cert.pem y key.pem (mkcert) cuando existen
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert.write_text("c", encoding="utf-8")
    key.write_text("k", encoding="utf-8")
    assert pc.resolver_ssl([], {}, cert_dir=str(tmp_path)) == (str(cert), str(key))
    assert pc.resolver_ssl(["--no-https"], {}, cert_dir=str(tmp_path)) is None
    # Mismo comportamiento en app.py (iniciar.bat)
    import app as appmod
    assert appmod.resolver_ssl([], {}, cert_dir=str(tmp_path)) == (str(cert), str(key))
    assert appmod.resolver_ssl(["--http"], {}, cert_dir=str(tmp_path)) is None
    assert appmod.resolver_ssl([], {}, cert_dir=str(tmp_path / "vacio")) == "adhoc"


def test_memoria_de_perfiles_y_eventos_raros_baja_prob():
    # Probabilidades bajas (~0.5%) en EVENTOS_RAROS
    probs = [cfg["prob"] for k, cfg in pasajeros.EVENTOS_RAROS.items() if k != "amenaza"]
    # La amenaza, una vez cada mil vuelos más o menos (son dos ventanas por hora de crucero)
    assert pasajeros.EVENTOS_RAROS["amenaza"]["prob"] == 0.0005
    assert all(0.003 <= pr <= 0.007 for pr in probs)
    assert abs(sum(probs) / len(probs) - 0.005) < 0.001

    # Memoria de perfiles dentro del vuelo: coherencia de reacciones y conexión con evento raro
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=15)
    p.asientos = {"1A": -12, "1B": -12, "2C": 10}
    p.perfiles = {"1A": "nervioso", "1B": "nervioso", "2C": "turista"}
    p.nombres = {"1A": "Ana", "1B": "Beto", "2C": "Clara"}
    p.decir("Qué susto esa turbulencia", "mal", "1B", clave="turbulencia")
    assert p.memoria_asientos["1B"]["malas"] == 1 and p.memoria_asientos["1B"]["ultimo_tono"] == "mal"
    assert p._peso_coherencia("1B", "mal") > p._peso_coherencia("1A", "mal")
    assert p._peso_coherencia("1B", "bien") < p._peso_coherencia("1A", "bien")
    # En crisis_panico prioriza al nervioso que ya venía acumulando malas reacciones (1B)
    c = p._activar_evento_raro("crisis_panico", 120.0)
    assert c and c["asiento"] == "1B"


def test_desembarque_simple_en_llegada_normal():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=21)
    p.asientos = {"1A": 0, "1B": 5, "2A": -4, "2B": 8, "3A": 2}
    p.perfiles = {a: "turista" for a in p.asientos}
    p.nombres = {a: "Pax " + a for a in p.asientos}
    p.paso(base(on_ground=True, gs=0), 0.0, "llegada", eventos=[{"evento": "fase", "fase": "llegada"}])
    d = p.resumen()["desembarque"]
    assert d and d["activo"] and not d["completado"] and d["inicial"] == 5 and d["bajados"] == 0
    # Avanza en tierra quieto de adelante hacia atrás hasta completar
    p.paso(base(on_ground=True, gs=0), 1.0, "puerta")
    assert p.desembarque["bajados"] == 2 and p.desembarque["asientos_fuera"] == ["1A", "1B"]
    p.paso(base(on_ground=True, gs=0), 3.0, "puerta")
    d_fin = p.resumen()["desembarque"]
    assert not d_fin["activo"] and d_fin["completado"] and d_fin["progreso"] == 100 and d_fin["restantes"] == 0
    assert len(p.asientos) == 5 and all(-18 <= v <= 18 for v in p.asientos.values())

    # Carga: sin desembarque
    q = pasajeros.Pasajeros()
    q.paso(base(on_ground=True, gs=0), 0.0, "llegada", eventos=[{"evento": "fase", "fase": "llegada"}],
           ctx={"estilo": "carga"})
    assert q.desembarque is None


def test_memoria_no_monopoliza_y_bordes_de_desembarque_y_stt(cliente, monkeypatch):
    # 1) Memoria no monopoliza 100% de las reacciones y se limpia al cambiar cabina en tierra
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=31)
    p.asientos = {"1A": -12, "1B": -12, "1C": -12}
    p.perfiles = {"1A": "nervioso", "1B": "nervioso", "1C": "nervioso"}
    p.nombres = {"1A": "Ana", "1B": "Beto", "1C": "Ciro"}
    p.decir("Qué miedo", "mal", "1A", clave="turbulencia")
    elegidos = []
    for _ in range(30):
        a = p._quien("mal", "turbulencia")
        elegidos.append(a)
        p._recordar(a, "mal", "turbulencia")
    assert len(set(elegidos)) >= 2                            # no monopoliza un solo asiento
    assert all(-18 <= v <= 18 for v in p.asientos.values())
    assert p.resumen()["memoria"] == p.memoria_asientos
    # Cambiar de avión en tierra antes de despegar limpia memoria y desembarque
    p.paso(base(on_ground=True, gs=0), 1.0, "puerta", ctx={"tipo": "AT76"})
    assert p.memoria_asientos == {} and p.desembarque is None

    # 2) Desembarque: None antes de llegar; NO inicia si hubo evento raro con desvío;
    #    pausa si el avión se mueve (gs >= 5) y avanza fila por fila cuando está quieto.
    d1 = pasajeros.Pasajeros()
    d1.reiniciar(semilla=40)
    assert d1.resumen()["desembarque"] is None
    d1._activar_evento_raro("desmayo", 10.0)
    d1.paso(base(on_ground=True, gs=0), 20.0, "llegada", eventos=[{"evento": "fase", "fase": "llegada"}])
    assert d1.resumen()["desembarque"] is None                # desvío: no desembarque normal

    d2 = pasajeros.Pasajeros()
    d2.reiniciar(semilla=41)
    d2.asientos = {"1A": 0, "1B": 0, "5A": 0, "5B": 0}
    d2.perfiles = {a: "turista" for a in d2.asientos}
    d2.nombres = {a: "Pax " + a for a in d2.asientos}
    d2.paso(base(on_ground=True, gs=0), 0.0, "llegada", eventos=[{"evento": "fase", "fase": "llegada"}])
    assert d2.desembarque["fila_actual"] == 1
    d2.paso(base(on_ground=True, gs=12), 2.0, "rodaje_llegada")   # en movimiento: pausa
    assert d2.desembarque["bajados"] == 0
    d2.paso(base(on_ground=False, gs=80), 3.0, "ascenso")         # en el aire: pausa
    assert d2.desembarque["bajados"] == 0
    d2.paso(base(on_ground=True, gs=0), 4.0, "puerta")            # quieto: salen fila 1
    assert d2.desembarque["bajados"] == 2 and d2.desembarque["fila_actual"] == 5

    # 3) POST /api/stt: transcripción vacía -> 422
    import io

    class RespVacia:
        def read(self):
            return b'{"text": "   "}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setenv("GROQ_API_KEY", "clave-test")
    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", lambda *a, **k: RespVacia())
    r422 = cliente.post("/api/stt", data={"lang": "es", "audio": (io.BytesIO(b"RIFF123"), "v.webm")},
                        content_type="multipart/form-data")
    assert r422.status_code == 422 and not r422.get_json()["ok"]


def test_cabina_viva_autonoma_disparadores_cooldown_snapshot_y_microcharla(monkeypatch):
    monkeypatch.setattr(pasajeros, "ESPONTANEO_ESCALA", 1.0)
    monkeypatch.setattr(pasajeros, "PROB_MICRO_CHARLA", 1.0)
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=55)
    p.asientos = {"1A": -12, "2B": 10, "3C": 4}
    p.perfiles = {"1A": "nervioso", "2B": "fanatico", "3C": "turista"}
    p.nombres = {"1A": "Nora", "2B": "Mateo", "3C": "Tito"}

    # Snapshot situacional completo para LLM
    snap = p.snapshot_situacional("holding_virajes", base(alt=18000, gs=280, vs=0, local_time=18 * 3600),
                                  "crucero", {"origen": "SKRG", "destino": "SKBO", "progreso_pct": 65, "minutos_restantes": 18},
                                  asientos_sel=("1A", "2B"))
    assert snap["evento_disparador"] == "holding_virajes"
    assert snap["telemetria"]["origen"] == "SKRG" and snap["telemetria"]["progreso_pct"] == 65
    assert snap["cabina"]["satisfaccion_actual"] == 75 and len(snap["pasajeros"]) == 2

    # Holding por viraje sostenido (bank=20° durante >= 35 s): dispara micro-charla de 2 turnos
    p.paso(base(bank=20), 0.0, "crucero")
    nuevos = []
    for sec in range(1, 40):
        nuevos += p.paso(base(bank=20), float(sec), "crucero")
    esp = [c for c in nuevos if c["clave"] == "esp_holding_virajes"]
    assert len(esp) == 2 and esp[0]["responde_a"] is None and esp[1]["responde_a"] == esp[0]["asiento"]

    # Cooldown activo en crucero: no dispara otro espontáneo inmediatamente
    esp2 = p.paso(base(local_time=18 * 3600), 50.0, "crucero")
    assert not any(c["clave"].startswith("esp_") for c in esp2)

    # Pasado el cooldown: primero nivelación en crucero y luego atardecer (18:00), sin repetir holding_virajes
    esp3 = p.paso(base(local_time=18 * 3600), 130.0, "crucero")
    assert any(c["clave"] == "esp_nivelacion_crucero" for c in esp3)
    esp4 = p.paso(base(local_time=18 * 3600), 210.0, "crucero")
    assert any(c["clave"] == "esp_hora_atardecer" for c in esp4)
    assert "holding_virajes" in p._esp_eventos_recientes and "hora_atardecer" in p._esp_eventos_recientes


def test_fase2_maquina_emergencias_y_consecuencias_impacto():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(11)
    m_aire = {"lat": 6.16, "lon": -75.42, "alt": 9000, "agl": 2000, "gs": 210, "ias": 195, "vs": -5000, "bank": 10, "on_ground": False}
    # 1. Descenso crítico sostenido (>= 3 s bajo 8000 ft AGL) -> EMERGENCIA_ACTIVA
    for sec in range(0, 5):
        p.paso(m_aire, float(sec), "descenso")
    assert p.estado_emergencia == "EMERGENCIA_ACTIVA"
    assert any(i["tipo"] == "descenso_critico" for i in p.incidentes)

    # 2. Impacto catastrófico al tocar (-1650 fpm) -> EVACUACION_IMPACTO + consecuencias exactas
    m_imp = {"lat": 6.16, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 110, "ias": 110, "vs": 0, "bank": 5,
             "on_ground": True, "aterrizaje": {"fpm": -1650, "t": 10.0}}
    evs = [{"evento": "toque", "fpm": -1650, "t": 10.0}]
    nuevos = p.paso(m_imp, 10.0, "aterrizaje", eventos=evs)
    assert p.estado_emergencia == "EVACUACION_IMPACTO"
    assert any(c["clave"] == "emerg_accidente_impacto" for c in nuevos)
    cons = p.consecuencias
    assert cons is not None and cons["causa"] == "accidente_impacto"
    assert cons["ilesos"] + cons["heridos_leves"] + cons["heridos_graves"] + cons["fallecidos"] == len(p.asientos)
    assert cons["heridos_leves"] + cons["heridos_graves"] + cons["fallecidos"] > 0

    # 3. Al llegar a fase "llegada", NO inicia desembarque normal y la reseña/bitácora guarda consecuencias
    p.paso(dict(m_imp, gs=0), 30.0, "llegada", eventos=[{"evento": "fase", "fase": "llegada", "t": 30.0}])
    res = p.resumen()
    assert res["desembarque"] is None
    assert res["estado_emergencia"] == "EVACUACION_IMPACTO"
    assert res["consecuencias"] == cons
    assert res["resena"]["estado_emergencia"] == "EVACUACION_IMPACTO"
    assert res["resena"]["consecuencias"] == cons


def test_fase2_salida_pista_y_toque_duro():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(19)
    # Toque duro (-820 fpm) -> PRECAUCION con heridos leves
    m_duro = {"lat": 6.16, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 90, "ias": 90, "vs": 0, "bank": 2,
              "on_ground": True, "aterrizaje": {"fpm": -820, "t": 5.0}}
    p.paso(m_duro, 5.0, "aterrizaje", eventos=[{"evento": "toque", "fpm": -820, "t": 5.0}])
    assert p.estado_emergencia == "PRECAUCION"
    assert p.consecuencias is not None and p.consecuencias["heridos_leves"] > 0 and p.consecuencias["fallecidos"] == 0

    # Salida de pista tras toque (fuera_pista=True con gs > 35) -> escala a EMERGENCIA_ACTIVA
    p.paso(dict(m_duro, gs=55, fuera_pista=True), 8.0, "rodaje_llegada")
    assert p.estado_emergencia == "EMERGENCIA_ACTIVA"
    assert any(i["tipo"] == "salida_pista" for i in p.incidentes)


def test_fase1_servicio_1_vuelo_corto_no_habilita():
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 24000, "agl": 18000, "gs": 420, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 30})
    assert p.servicio["estado"] == "NO_INICIADO"
    assert p.servicio["disponible"] is False
    assert "40 min" in p.servicio["motivo"]
    with pytest.raises(ValueError):
        p.iniciar_servicio()


def test_fase1_servicio_2_vuelo_largo_crucero_estable_sube_humor_y_memoria():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(3)
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 85})
    assert p.servicio["disponible"] is True
    humor_antes = p.humor
    res = p.iniciar_servicio(t=1.0, fase="crucero")
    assert res["idempotente"] is False
    assert p.servicio["estado"] == "OFRECIENDO_BEBIDA_SNACK"
    assert p.humor > humor_antes
    assert any(x["intencion"] == "servicio_bordo" for x in p.memoria_anuncios)
    # Opinan cuando ya les llegó, no al salir el carrito
    assert res["reacciones"] == []
    dichos = [(s, c["clave"]) for s in range(1, 170) for c in p.paso(m, float(s), "crucero", ctx={"duracion_min": 85})]
    assert any(k.startswith("serv") and s >= 85 for s, k in dichos) and not any(k.startswith("serv") for s, k in dichos if s < 85)


def test_fase1_servicio_3_turbulencia_suspende_y_bloquea():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(5)
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 90})
    p.iniciar_servicio(t=1.0, fase="crucero")
    nuevos = p.paso(m, 5.0, "crucero", vivos=["turbulencia"], ctx={"duracion_min": 90})
    assert p.servicio["estado"] == "SUSPENDIDO_TURBULENCIA"
    assert p.servicio["disponible"] is False
    assert p.servicio["suspensiones"] == 1
    assert any(c["clave"] == "serv_suspendido" and c["tono"] == "mal" for c in nuevos)
    with pytest.raises(ValueError):
        p.iniciar_servicio()


def test_fase1_servicio_4_inicio_descenso_cierra_limpio():
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 80})
    p.iniciar_servicio(t=1.0, fase="crucero")
    p.paso(dict(m, vs=-1800), 10.0, "descenso", ctx={"duracion_min": 80})
    assert p.servicio["estado"] == "NO_INICIADO"
    assert p.servicio["disponible"] is False
    assert p.servicio["progreso"] == 0


def test_fase1_servicio_5_doble_clic_idempotente(cliente):
    from server import cabina
    cabina.reiniciar()
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    cabina._pasajeros.paso(m, 0.0, "crucero", ctx={"duracion_min": 90})
    r1 = cliente.post("/api/cabina/servicio", json={}).get_json()
    humor_tras_1 = cabina._pasajeros.humor
    r2 = cliente.post("/api/cabina/servicio", json={}).get_json()
    assert r1["ok"] and r1["idempotente"] is False and r1["reacciones"] == []
    assert r2["ok"] and r2["idempotente"] is True and r2["reacciones"] == []
    assert cabina._pasajeros.humor == humor_tras_1


def test_fase1_servicio_6_recuperacion_tras_turbulencia_y_completado():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(7)
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 90})
    p.iniciar_servicio(t=1.0, fase="crucero")
    p.paso(m, 5.0, "crucero", vivos=["turbulencia"], ctx={"duracion_min": 90})
    assert p.servicio["estado"] == "SUSPENDIDO_TURBULENCIA" and p.servicio["disponible"] is False
    # Al estabilizarse en crucero (sin turbulencia ni emergencia), permite reanudar
    p.paso(m, 10.0, "crucero", vivos=[], ctx={"duracion_min": 90})
    assert p.servicio["disponible"] is True and "reanudar" in p.servicio["motivo"].lower()
    p.iniciar_servicio(t=11.0, fase="crucero")
    assert p.servicio["estado"] == "OFRECIENDO_BEBIDA_SNACK"
    # Avanza 185 s de sim en crucero estable -> SERVICIO_COMPLETADO
    for sec in range(15, 210, 5):
        p.paso(m, float(sec), "crucero", ctx={"duracion_min": 90})
    assert p.servicio["estado"] == "SERVICIO_COMPLETADO" and p.servicio["completado"] is True


def test_fase1_servicio_7_persistencia_en_resumen_y_bitacora():
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 80})
    p.iniciar_servicio(t=1.0, fase="crucero")
    for sec in range(5, 200, 5):
        p.paso(m, float(sec), "crucero", ctx={"duracion_min": 80})
    res = p.resumen()
    resena = p.calcular_resena()
    assert res["servicio"]["estado"] == "SERVICIO_COMPLETADO"
    assert resena["servicio"]["completado"] is True


def test_fase3_clima_1_parser_lluvia_neblina_viento_cruzado():
    c_tor = pasajeros.clasificar_clima({"heading": 360}, metar="SKRG 171800Z 27022G30KT 1200 +TSRA FG 18/17 Q1015")
    assert c_tor["etiqueta"] == "tormenta"
    assert "viento_cruzado_fuerte" in c_tor["etiquetas"]
    assert "neblina_baja_visibilidad" in c_tor["etiquetas"]
    c_lluv = pasajeros.clasificar_clima({"precip": "rain", "wind_kt": 6, "wind_dir": 180, "heading": 180})
    assert c_lluv["etiqueta"] == "lluvia_ligera"
    c_desp = pasajeros.clasificar_clima({"wind_kt": 5, "wind_dir": 90, "heading": 90, "visibility_m": 10000})
    assert c_desp["etiqueta"] == "despejado"


def test_fase3_clima_2_aproximacion_neblina_y_6_anti_repeticion():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(10)
    m = {"lat": 6.16, "lon": -75.42, "alt": 9500, "agl": 2500, "gs": 160, "vs": -700,
         "on_ground": False, "visibility_m": 900}
    n1 = p.paso(m, 1.0, "aproximacion")
    climas1 = [c for c in n1 if c["clave"] == "clima_neblina_baja_visibilidad"]
    assert len(climas1) == 1
    assert p.perfiles[climas1[0]["asiento"]] in ("nervioso", "fanatico", "turista")
    # Anti-repetición: segunda lectura en la misma fase NO repite el comentario climático
    n2 = p.paso(m, 5.0, "aproximacion")
    assert not any(c["clave"] == "clima_neblina_baja_visibilidad" for c in n2)


def test_fase3_clima_3_toque_con_viento_cruzado_fuerte():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(12)
    m = {"lat": 6.16, "lon": -75.42, "alt": 7030, "agl": 0, "gs": 115, "ias": 115, "vs": 0,
         "heading": 360, "wind_dir": 90, "wind_kt": 22, "on_ground": True,
         "aterrizaje": {"fpm": -180, "t": 10.0}}
    nuevos = p.paso(m, 10.0, "aterrizaje", eventos=[{"evento": "toque", "fpm": -180, "t": 10.0}])
    assert any(c["clave"] == "clima_viento_cruzado_fuerte" for c in nuevos)


def test_fase3_clima_4_anuncio_piloto_contradice_tormenta_real():
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(4)
    m = {"lat": 6.16, "lon": -75.42, "alt": 28000, "agl": 21000, "gs": 420, "vs": 0, "on_ground": False}
    p.paso(m, 1.0, "crucero", ctx={"metar": "SKRG 171800Z 25020KT 2000 +TSRA"})
    res = p.anuncio_voz("Señores pasajeros, tenemos cielo despejado y muy buen clima en ruta", modo="local")
    assert res["tono"] == "mal" and res["delta_humor"] <= -4


def test_fase3_clima_5_sin_metar_fallback_neutral():
    assert pasajeros.clasificar_clima({}, None) is None
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 9500, "agl": 2500, "gs": 160, "vs": -700, "on_ground": False}
    nuevos = p.paso(m, 1.0, "aproximacion")
    assert p.clima_actual is None
    assert not any(c["clave"].startswith("clima_") for c in nuevos)


def test_fase3_clima_7_coherencia_espontaneos_no_cielo_despejado_en_tormenta(monkeypatch):
    monkeypatch.setattr(pasajeros, "ESPONTANEO_ESCALA", 1.0)
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 32000, "agl": 25000, "gs": 430, "vs": 0,
         "local_time": 18 * 3600, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"metar": "SKRG 171800Z 25025KT 1500 +TSRA"})
    ev = p._detectar_evento_espontaneo(m, "crucero", {}, 1.0)
    assert ev not in ("hora_atardecer", "hora_amanecer", "aproximacion_ciudad")


def test_fase4_brief_1_salida_completo_puntaje_alto_y_bonus():
    p = pasajeros.Pasajeros()
    p.nervios_hasta = 500.0
    h0 = p.humor
    res = p.anuncio_voz(
        "Buenos días bienvenidos a bordo, volando hacia Cali a 32 mil pies en 45 minutos con clima despejado",
        modo="local", tipo_brief="salida", destino_real="Cali",
    )
    b = res["brief"]
    assert b["puntaje_brief"] == 100 and b["bonus_confianza"] == 8
    assert b["faltantes"] == [] and p.humor > h0 and p.nervios_hasta <= 30.0


def test_fase4_brief_2_salida_incompleto_senala_faltantes():
    p = pasajeros.Pasajeros()
    res = p.anuncio_voz("Buenos días a todos", modo="local", tipo_brief="salida", destino_real="Cali")
    b = res["brief"]
    assert b["puntaje_brief"] == 25 and b["bonus_confianza"] == 0
    assert "saludo" in b["cubiertos"] and "destino" in b["faltantes"]


def test_fase4_brief_3_aproximacion_completo_con_clima_real():
    p = pasajeros.Pasajeros()
    p.clima_actual = pasajeros.clasificar_clima({"precip": "rain", "temp_c": 18})
    res = p.anuncio_voz(
        "Iniciamos descenso para aterrizar en 15 minutos, clima con lluvia y 18 grados, abrochen cinturones",
        modo="local", tipo_brief="aproximacion", destino_real="Medellín",
    )
    assert res["brief"]["puntaje_brief"] == 100 and res["brief"]["bonus_confianza"] == 8


def test_fase4_brief_4_aproximacion_contradice_destino_real():
    p = pasajeros.Pasajeros()
    res = p.anuncio_voz(
        "Iniciamos descenso llegando a Cartagena en 15 minutos, abrochen cinturones",
        modo="local", tipo_brief="aproximacion", destino_real="Medellín",
    )
    b = res["brief"]
    assert b["destino_contradicho"] is True and b["bonus_confianza"] < 0
    assert res["tono"] == "mal"
    assert any("Medellín" in r["texto"] for r in res["reacciones"])


def test_fase4_brief_5_fallo_groq_usa_heuristica_local_y_6_vacio_rechazado(cliente, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    # Vacío -> 400 (cancelación/silencio VAD no evalúa brief)
    r_vacio = cliente.post("/api/anuncio_voz", json={"texto": "   ", "modo": "ia", "tipo_brief": "salida"})
    assert r_vacio.status_code == 400
    # Sin API key -> cae limpio a heurística local y devuelve checklist brief
    r_ok = cliente.post("/api/anuncio_voz", json={
        "texto": "Bienvenidos, rumbo a Cali en 40 minutos con clima despejado",
        "modo": "ia", "tipo_brief": "salida",
    })
    assert r_ok.status_code == 200
    d = r_ok.get_json()
    assert d["fuente"] == "local" and d["brief"]["puntaje_brief"] == 100


def test_fase5_recurrentes_1_a_6():
    # 1. Sin vuelos previos -> cero recurrentes
    assert pasajeros.extraer_recurrentes([], "avianca", prob=1.0) == []

    # 2. Historial en la misma aerolínea -> 1-2 recurrentes con nombres únicos
    hist = [{
        "to_icao": "SKCG",
        "despacho": {"aerolinea": "avianca", "vuelo": "AV9310", "retraso_min": 0},
        "cabina": {
            "humor_prom": 90, "estado_emergencia": "NORMAL",
            "manifiesto_muestra": [
                {"nombre": "Sofía Herrera", "perfil": "frecuente", "edad": 38, "genero": "F"},
                {"nombre": "Diego Pardo", "perfil": "turista", "edad": 29, "genero": "M"},
            ],
        },
    }]
    recs = pasajeros.extraer_recurrentes(hist, "avianca", rng=pasajeros.random.Random(1), max_n=2, prob=1.0)
    assert 1 <= len(recs) <= 2 and all(r["recurrente"] for r in recs)

    # 3. Vuelo previo con excelente satisfacción -> comentario positivo de confianza
    p = pasajeros.Pasajeros()
    p.paso({"lat": 6.16, "lon": -75.42, "alt": 7030, "gs": 0, "on_ground": True}, 0.0, "puerta")
    asig = p.inyectar_recurrentes(recs)
    assert len(asig) == len(recs)
    c_pos = p.comentario_recurrente(asig[0]["asiento"])
    assert c_pos["tono"] == "bien" and "SKCG" in c_pos["texto"]

    # 4. Vuelo previo con incidente/retraso -> comentario escéptico/nervioso
    p2 = pasajeros.Pasajeros()
    p2.paso({"lat": 6.16, "lon": -75.42, "alt": 7030, "gs": 0, "on_ground": True}, 0.0, "puerta")
    asig2 = p2.inyectar_recurrentes([{
        "nombre": "Carlos Vega", "perfil": "nervioso", "edad": 45, "genero": "M",
        "ultimo_destino": "SKCL", "ultima_satisfaccion": 40, "hubo_incidente": True,
    }])
    c_neg = p2.comentario_recurrente(asig2[0]["asiento"])
    assert c_neg["tono"] == "mal" and "SKCL" in c_neg["texto"]

    # 5. No duplicar el mismo nombre/asiento dentro del mismo vuelo
    dup = p2.inyectar_recurrentes([{"nombre": "Carlos Vega", "perfil": "nervioso"}])
    assert dup == []
    assert list(p2.nombres.values()).count("Carlos Vega") == 1

    # 6. Exclusión mutua: pasajeros fallecidos JAMÁS reaparecen en vuelos futuros
    hist_fatal = [{
        "to_icao": "SKBO",
        "despacho": {"aerolinea": "avianca", "vuelo": "AV999"},
        "cabina": {
            "humor_prom": 15, "estado_emergencia": "EVACUACION_IMPACTO",
            "consecuencias": {"fallecidos": 1, "heridos_graves": 2, "heridos_leves": 5, "ilesos": 50},
            "manifiesto_muestra": [
                {"nombre": "Pedro Fatal", "perfil": "turista", "edad": 50, "genero": "M"},
                {"nombre": "Lucía Viva", "perfil": "frecuente", "edad": 32, "genero": "F"},
            ],
            "fallecidos_nombres": ["Pedro Fatal"],
        },
    }]
    recs_post = pasajeros.extraer_recurrentes(hist_fatal, "avianca", rng=pasajeros.random.Random(2), max_n=2, prob=1.0)
    assert all(r["nombre"] != "Pedro Fatal" for r in recs_post)
    assert any(r["nombre"] == "Lucía Viva" for r in recs_post)


def test_fase6_modo_nocturno_silencio_automatico(monkeypatch):
    monkeypatch.setattr(pasajeros, "ESPONTANEO_ESCALA", 1.0)
    monkeypatch.setattr(pasajeros, "PROB_MICRO_CHARLA", 0.0)
    p = pasajeros.Pasajeros()
    p._rng = pasajeros.random.Random(8)
    m_noche = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 27000, "gs": 440, "vs": 0,
               "local_time": 23.5 * 3600, "on_ground": False}
    m_dia = dict(m_noche, local_time=14.0 * 3600)

    # 1. Crucero a las 23:30 en estado NORMAL -> activa modo_nocturno_silencio
    p.paso(m_noche, 0.0, "crucero")
    assert p.modo_nocturno_silencio is True
    assert p.resumen()["modo_nocturno_silencio"] is True
    assert p.snapshot_situacional("vuelo_nocturno", m_noche, "crucero")["cabina"]["modo_nocturno_silencio"] is True

    # 2. En modo nocturno, cooldown se duplica (130 s > 65 s): a los 80 s NO dispara
    p._esp_ult_t = 0.0
    assert p._evaluar_espontaneo(m_noche, 80.0, "crucero", {}, 1.0) == []
    # A los 140 s sí puede disparar y prioriza 'durmiente' si hay uno en cabina
    asiento_durm = next((a for a, perf in p.perfiles.items() if perf == "durmiente"), None)
    if asiento_durm:
        esp = p._evaluar_espontaneo(m_noche, 140.0, "crucero", {}, 1.0)
        assert esp and p.perfiles[esp[0]["asiento"]] == "durmiente"

    # 3. Crucero a las 14:00 -> permanece inactivo
    p.paso(m_dia, 145.0, "crucero")
    assert p.modo_nocturno_silencio is False

    # 4. Turbulencia o EMERGENCIA_ACTIVA durante la noche -> desactiva silencio de inmediato
    p.paso(m_noche, 150.0, "crucero")
    assert p.modo_nocturno_silencio is True
    p.paso(m_noche, 155.0, "crucero", vivos=["turbulencia"])
    assert p.modo_nocturno_silencio is False

    # 5. Inicio de descenso durante la noche -> levanta modo silencio para preparar cabina
    p.paso(m_noche, 160.0, "crucero")
    assert p.modo_nocturno_silencio is True
    p.paso(dict(m_noche, vs=-1500), 165.0, "descenso")
    assert p.modo_nocturno_silencio is False


def test_caos_vectores_2_3_4_5(monkeypatch):
    from server import cabina, despacho, servicio

    # Vector 2: from_icao == to_icao, ICAO malformado, gs_kt NaN/negativo, fronteras nocturnas e historial corrupto
    est_eq, acc_eq = despacho.sincronizar_msfs_auto({}, {"from_icao": "SKRG", "to_icao": "SKRG"}, {})
    assert acc_eq == "sin_cambio"
    est_bad, acc_bad = despacho.sincronizar_msfs_auto({}, {"from_icao": "!!", "to_icao": "1"}, {})
    assert acc_bad == "sin_cambio"
    assert pasajeros.es_horario_nocturno(21 * 3600 + 29 * 60) is False
    assert pasajeros.es_horario_nocturno(21 * 3600 + 30 * 60) is True
    assert pasajeros.es_horario_nocturno(5 * 3600 + 29 * 60) is True
    assert pasajeros.es_horario_nocturno(5 * 3600 + 30 * 60) is True
    assert pasajeros.es_horario_nocturno(5 * 3600 + 31 * 60) is False
    assert pasajeros.es_horario_nocturno(23 * 3600 + 59 * 60) is True
    assert pasajeros.es_horario_nocturno(60) is True
    corrupt = [
        None, "roto", {}, {"despacho": None},
        {"despacho": {"aerolinea": "avianca", "retraso_min": "bad"}, "landing_fpm": "bad",
         "cabina": {"humor_prom": "nan", "consecuencias": {"fallecidos": "bad"},
                    "manifiesto_muestra": [None, {"nombre": "Ana Ok", "perfil": "frecuente"}]}},
    ]
    h_corrupt = servicio.hoja(corrupt)
    assert 0 <= h_corrupt["reputacion"]["indice"] <= 100
    rec_corrupt = pasajeros.extraer_recurrentes(corrupt, "avianca", prob=1.0)
    assert len(rec_corrupt) == 1 and rec_corrupt[0]["nombre"] == "Ana Ok"

    # Vector 3: invariante matemático de consecuencias en múltiples ocupaciones y severidades
    p = pasajeros.Pasajeros()
    for occ in (0, 1, 2, 7, 150):
        p.asientos = {f"{i}A": 0 for i in range(1, occ + 1)}
        for sev_i in range(0, 105, 10):
            c = p._calcular_consecuencias("accidente_impacto", sev_i / 100.0)
            assert c["ilesos"] + c["heridos_leves"] + c["heridos_graves"] + c["fallecidos"] == occ
            assert min(c["ilesos"], c["heridos_leves"], c["heridos_graves"], c["fallecidos"]) >= 0

    # Vector 4: antimeridiano/polos, gs_kt NaN/negativo y desvío encadenado doble SKRG -> SKPE -> SKBO
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "NZAA", "city": "Auckland", "lat": -37.0, "lon": 174.79, "type": "large_airport"},
            {"icao": "NFFN", "city": "Nadi", "lat": -17.75, "lon": 177.44, "type": "medium_airport"},
            {"icao": "SKPE", "city": "Pereira", "lat": 4.81, "lon": -75.74, "type": "medium_airport"},
            {"icao": "SKBO", "city": "Bogotá", "lat": 4.70, "lon": -74.15, "type": "large_airport"},
        ]
    })
    assert len(cabina.alternos_cercanos(-17.8, 179.95, gs_kt=float("nan"))) == 3
    assert cabina.alternos_cercanos(float("nan"), 0.0, gs_kt=200) == []
    assert len(cabina.alternos_cercanos(89.9, -179.9, gs_kt=-50)) == 3
    est_d = {"aerolinea": "avianca", "posicion": "SKRG", "tramo": 0,
             "viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A320",
                       "tramos": [{"vuelo": "AV1", "origen": "SKRG", "destino": "SKCL", "estado": "pendiente"}]}}
    cabina._pasajeros.paso({"lat": 5.5, "lon": -75.5, "alt": 25000, "gs": 350, "on_ground": False}, 1.0, "crucero")
    r1 = cabina.desviar_a_alterno("SKPE", {"lat": 5.5, "lon": -75.5, "gs": 350}, est_d, guardar=False)
    r2 = cabina.desviar_a_alterno("SKBO", {"lat": 4.9, "lon": -75.0, "gs": 300}, r1["estado_despacho"], guardar=False)
    assert r2["destino_original"] == "SKCL" and r2["icao"] == "SKBO"
    assert len(cabina._pasajeros.memoria_anuncios) == 2

    # Vector 5: crucero -> descenso -> crucero a 4x con servicio activo + brief contradiciendo destino y METAR
    p5 = pasajeros.Pasajeros()
    m_c = {"lat": 6.16, "lon": -75.42, "alt": 32000, "agl": 25000, "gs": 420, "vs": 0,
           "sim_rate": 4.0, "on_ground": False}
    p5.paso(m_c, 0.0, "crucero", ctx={"duracion_min": 80, "metar": "SKCL 171800Z 25020KT 1200 +TSRA"})
    p5.iniciar_servicio(t=1.0, fase="crucero")
    p5.paso(dict(m_c, vs=-2000), 2.0, "descenso", ctx={"duracion_min": 80})
    assert p5.servicio["estado"] == "NO_INICIADO" and p5.servicio["disponible"] is False
    p5.paso(m_c, 3.0, "crucero", ctx={"duracion_min": 80, "metar": "SKCL 171800Z 25020KT 1200 +TSRA"})
    assert p5.servicio["disponible"] is True
    r_contra = p5.anuncio_voz("Llegando a Cartagena con cielo despejado y buen clima",
                              modo="local", tipo_brief="aproximacion", destino_real="Cali")
    assert r_contra["brief"]["destino_contradicho"] is True and r_contra["tono"] == "mal"


def test_caos_ronda2_persistencia_utf8_y_sanitizacion_secretos_groq(cliente, monkeypatch, tmp_path, capsys):
    import io, urllib.error
    from server import despacho, flight_store

    # 1. JSON truncado y escritura atómica UTF-8 (tildes + emojis) sin dejar .tmp
    p_desp = str(tmp_path / "despacho.json")
    with open(p_desp, "w", encoding="utf-8") as f:
        f.write('{"viaje": {"tramos": [')
    assert isinstance(despacho.cargar(p_desp), dict)
    despacho.guardar({"viaje": {"tramos": [{"nota": "Café ☕ Bogotá ñ"}]}}, p_desp)
    assert despacho.cargar(p_desp)["viaje"]["tramos"][0]["nota"] == "Café ☕ Bogotá ñ"
    assert not (tmp_path / "despacho.json.tmp").exists()

    with open(flight_store.HISTORY_FILE, "w", encoding="utf-8") as f:
        f.write('[{"id": 1')
    assert flight_store.read_history() == []
    flight_store.write_history([{"id": 1, "nota": "Piloto José ✈️"}])
    assert flight_store.read_history()[0]["nota"] == "Piloto José ✈️"

    # 2. Groq 429/503/timeout y JSON malformado: cae limpio a local SIN filtrar API key en logs
    secreto = "gsk_SECRETO_PRUEBA_123456789"
    monkeypatch.setenv("GROQ_API_KEY", secreto)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    err429 = urllib.error.HTTPError("https://api.groq.com", 429, "Too Many Requests", {},
                                    io.BytesIO(f"rate limit {secreto}".encode("utf-8")))
    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", lambda req, timeout=None: (_ for _ in ()).throw(err429))
    assert pasajeros.clasificar_anuncio_voz_ia("Hola cabina") is None
    out = capsys.readouterr().out
    assert secreto not in out and "[REDACTED]" in out

    # /api/stt ante fallo externo 503 -> 502 limpio sin bloquear
    r_stt = cliente.post("/api/stt?lang=es", data=b"AUDIO_CORRUPTO", content_type="audio/webm")
    assert r_stt.status_code == 502 and r_stt.get_json()["ok"] is False


def test_ancla_vuelo_en_voz_espontaneo_y_desvio(monkeypatch):
    ctx = {
        "aeronave": "A320",
        "origen": "Medellín",
        "destino": "Cartagena",
        "pais": "CO",
        "hora_local": "18:30",
        "eta": "19:25",
        "fase": "crucero",
    }
    ancla = pasajeros._ancla_vuelo(ctx)
    assert "A320" in ancla and "Medellín -> Cartagena" in ancla and "CO" in ancla and "18:30" in ancla and "19:25" in ancla
    assert "País" not in pasajeros._ancla_vuelo({"aeronave": "B738", "destino": "Cali"})

    # Inyección en snapshot espontáneo y actualización automática al desviar a alterno
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    snap1 = p.snapshot_situacional("crucero_estable", {"alt": 32000, "gs": 430, "vs": 0}, "crucero", ctx=ctx)
    assert "Cartagena" in snap1["ancla_vuelo"] and "A320" in snap1["ancla_vuelo"]

    ctx_desvio = dict(ctx, destino="Barranquilla", eta="19:10")
    snap2 = p.snapshot_situacional("desvio_alterno", {"alt": 18000, "gs": 320, "vs": -1200}, "descenso", ctx=ctx_desvio)
    assert "Barranquilla" in snap2["ancla_vuelo"] and "Cartagena" not in snap2["ancla_vuelo"]

    # Inyección en el prompt enviado al LLM en modo voz
    capturado = {}

    class _FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return json.dumps({"choices": [{"message": {"content": json.dumps({
                "intencion": "datos_vuelo", "delta_humor": 2, "micro_charla": False,
                "reacciones": [{"personalidad": "frecuente", "tono": "bien", "texto": "Buen desvío a Barranquilla."}]
            })}}]}).encode("utf-8")

    def _fake_urlopen(req, timeout=None):
        capturado["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp()

    monkeypatch.setattr(pasajeros.urllib.request, "urlopen", _fake_urlopen)
    res = pasajeros._llamar_ia_voz("Nos desviamos por clima", "groq", "gsk_test1234567890", fase="descenso", ctx=ctx_desvio)
    assert res["intencion"] == "datos_vuelo"
    user_txt = capturado["body"]["messages"][1]["content"]
    assert "Vuelo actual:" in user_txt and "A320" in user_txt and "Barranquilla" in user_txt and "18:30" in user_txt


def test_fase1_hechos_confirmados_diamond_y_promesa():
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    p.asientos = {"2A": 4, "8C": -2}
    p.nombres = {"2A": "Camila Soto", "8C": "Luis Pérez"}
    p.perfiles = {"2A": "ejecutivo", "8C": "turista"}

    # Pasajera declara estatus Diamond en turno 1
    p.decir("Por cierto, soy pasajera Diamond de la aerolínea.", "bien", "2A", clave="voz_saludo")
    assert any(h["tipo"] == "estatus" and h["valor"] == "Diamond" and h["asiento"] == "2A"
               for h in p.hechos_confirmados)

    # En el turno siguiente el piloto promete comida extra a los Diamond -> se preserva hecho y contesta 2A
    r = p.anuncio_voz("Les daremos comida extra a los pasajeros Diamond en cabina", modo="local", fase="crucero")
    assert any(h["tipo"] == "estatus" and h["valor"] == "Diamond" for h in r["hechos_confirmados"])
    assert any(h["tipo"] == "promesa" for h in r["hechos_confirmados"])
    assert r["reacciones"][0]["asiento"] == "2A"
    assert "Diamond" in r["reacciones"][0]["texto"]
    assert "no hay ningún diamond" not in r["reacciones"][0]["texto"].lower()
    # También expuesto en resumen() y snapshot_situacional()
    assert len(p.resumen()["hechos_confirmados"]) >= 2
    snap = p.snapshot_situacional("crucero_estable", {"alt": 30000, "gs": 420, "vs": 0}, "crucero")
    assert snap["cabina"]["hechos_confirmados"]


def test_fase1_target_pasajero_exacto_ambiguo_y_cobertura():
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    p.asientos = {"3A": -12, "10B": 6, "14C": 2}
    p.nombres = {"3A": "Óscar Gómez", "10B": "Mateo Ruiz", "14C": "Mateo Díaz"}
    p.perfiles = {"3A": "esceptico", "10B": "turista", "14C": "frecuente"}

    # 1. Coincidencia exacta + pique con nombre NO escala a emergencia
    p.decir("Este avión se mueve mucho hoy.", "mal", "3A", clave="turbulencia")
    r1 = p.anuncio_voz("Óscar, respétame pues", modo="local", fase="crucero")
    assert r1["target_pasajero"]["estado"] == "exacto"
    assert r1["target_pasajero"]["asiento"] == "3A"
    assert r1["target_pasajero"]["ultimo_comentario"] == "Este avión se mueve mucho hoy."
    assert r1["reacciones"][0]["asiento"] == "3A"
    assert r1["intencion"] != "emergencia_incidente"

    # 2. Ambigüedad (dos Mateos): prioriza al que habló más reciente (14C)
    p.decir("Qué buen vuelo llevamos.", "bien", "14C", clave="despegue")
    r2 = p.anuncio_voz("Mateo, ¿todo bien atrás?", modo="local", fase="crucero")
    assert r2["target_pasajero"]["estado"] == "ambiguo"
    assert r2["target_pasajero"]["asiento"] == "14C"
    assert r2["reacciones"][0]["asiento"] == "14C"

    # 3. Sin coincidencia: cobertura con humor, nadie finge ser "Rodrigo"
    r3 = p.anuncio_voz("Rodrigo, respétame pues", modo="local", fase="crucero")
    assert r3["target_pasajero"]["estado"] == "sin_coincidencia"
    assert r3["target_pasajero"]["nombre_buscado"] == "Rodrigo"
    assert "Rodrigo" in r3["reacciones"][0]["texto"]
    assert r3["intencion"] == "broma_casual_random"


def test_fase1_normalizador_stt_toponimos_y_puntuacion_tts(capsys):
    # Nuquí vs Quibdó cuando el destino activo es SKNQ (Nuquí)
    txt1, c1 = pasajeros.normalizar_toponimos_stt(
        "Bienvenidos al vuelo hacia Quibdó", ctx={"origen_icao": "SKMD", "destino_icao": "SKNQ"}
    )
    assert "Nuquí" in txt1 and "Quibdó" not in txt1 and len(c1) == 1
    assert "[STT Topónimos]" in capsys.readouterr().out

    # Quibdó vs Quito cuando el destino activo es SKUI (Quibdó)
    txt2, c2 = pasajeros.normalizar_toponimos_stt(
        "Estamos descendiendo hacia Quito en diez minutos", ctx={"origen_icao": "SKMD", "destino_icao": "SKUI"}
    )
    assert "Quibdó" in txt2 and "Quito" not in txt2 and len(c2) == 1

    # Cambio explícito del piloto NO se sobreescribe aunque colisione
    txt3, _ = pasajeros.normalizar_toponimos_stt(
        "Atención, nos desviamos a Quito por mal clima", ctx={"origen_icao": "SKMD", "destino_icao": "SKUI"}
    )
    assert "Quito" in txt3

    # Variantes fonéticas directas (nuki -> Nuquí, rionegro -> Rionegro)
    txt4, c4 = pasajeros.normalizar_toponimos_stt("Salimos de rionegro rumbo a nuki")
    assert "Rionegro" in txt4 and "Nuquí" in txt4 and len(c4) >= 2

    # Puntuación y ritmo TTS (cierra oración y agrega pausa en frases largas)
    larga = "Estamos volando sobre la cordillera pero el viento en cabina se siente tranquilo porque subimos de nivel"
    fmt = pasajeros._formatear_ritmo_tts(larga)
    assert fmt.endswith(".") and ", pero " in fmt


def test_fase2_tonos_humor_regionalismos_y_filtro_bromas(monkeypatch):
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    p.asientos = {"4A": 2, "9B": -5}
    p.nombres = {"4A": "Óscar Méndez", "9B": "Valeria Cruz"}
    p.perfiles = {"4A": "chistoso", "9B": "frecuente"}

    # 1. Tres niveles de tono/humor válidos y propagación en prompt IA y resumen
    assert pasajeros.TONOS_HUMOR == ("familiar", "broma_cabina", "crudo_controlado")
    for nivel in ("familiar", "broma_cabina", "crudo_controlado"):
        r = p.anuncio_voz("Óscar, respétame pues", modo="local", fase="crucero", tono_humor=nivel,
                          ctx={"pais": "CO", "destino_icao": "SKMD"})
        assert r["tono_humor"] == nivel
        assert r["region_modismo"] == "colombia"
        assert r["intencion"] != "emergencia_incidente"
        assert r["delta_humor"] >= 1
        assert p.estado_emergencia == "NORMAL"

    # 2. Regionalismo Colombia vs. Cono Sur / España / sin dato (no inventa)
    assert pasajeros.resolver_region_modismo({"pais": "CO"})["clave"] == "colombia"
    assert pasajeros.resolver_region_modismo({"destino_icao": "SAEZ"})["clave"] == "cono_sur_andinos"
    assert pasajeros.resolver_region_modismo({"pais": "ES"})["clave"] == "espana"
    assert pasajeros.resolver_region_modismo({"pais": "MX"})["clave"] == "mexico_centro"
    assert pasajeros.resolver_region_modismo({"pais": "US"})["clave"] == "brasil_eeuu"
    assert pasajeros.resolver_region_modismo({}) is None

    # 3. Broma sin nombre tampoco escala a emergencia, pero emergencia real sí se conserva
    r_broma = p.anuncio_voz("Si no aplauden al aterrizar los bajo en paracaídas jaja", modo="local", fase="crucero")
    assert r_broma["intencion"] != "emergencia_incidente"
    r_emerg = p.anuncio_voz("Atención cabina, emergencia por fuego en motor izquierdo", modo="local", fase="crucero")
    assert r_emerg["intencion"] == "emergencia_incidente"

    # 4. Limpieza de muletillas robóticas en _formatear_ritmo_tts
    assert pasajeros._formatear_ritmo_tts("Gracias por la actualización, capitán. Todo bien acá") == "Todo bien acá."

    # 5. Persistencia vía endpoint POST /api/cabina/tono
    import app as flask_app
    from server import cabina
    cliente = flask_app.app.test_client()
    monkeypatch.setattr(cabina, "_guardar_config", lambda: None)
    r_ok = cliente.post("/api/cabina/tono", json={"tono": "crudo_controlado"})
    assert r_ok.status_code == 200 and r_ok.get_json()["tono_humor"] == "crudo_controlado"
    r_bad = cliente.post("/api/cabina/tono", json={"tono": "invalido"})
    assert r_bad.status_code == 400
    cabina.poner_tono_humor("broma_cabina")


def test_fase3_ancla_guardia_climatica_y_desvio_protegido(monkeypatch):
    # 1. Ancla consolidada con pais_destino y hora_local_sim numérica (omite faltantes sin inventar)
    ancla = pasajeros._ancla_vuelo({
        "aeronave": "A320", "origen": "Medellín", "destino": "Cartagena",
        "pais_destino": "CO", "hora_local_sim": 18 * 3600 + 45 * 60, "eta": "19:30", "fase": "crucero",
    })
    assert "A320" in ancla and "Medellín -> Cartagena" in ancla and "País: CO" in ancla and "18:45" in ancla and "19:30" in ancla
    assert "ETA" not in pasajeros._ancla_vuelo({"aeronave": "A320", "destino": "Cali"})

    # 2. Guardia climática y visual: bloquea elogio de ciudad con niebla y bloquea lluvia cuando está despejado
    niebla = {"etiqueta": "neblina_baja_visibilidad", "etiquetas": ["neblina_baja_visibilidad"], "visibility_m": 800}
    txt_n, mot_n = pasajeros.validar_coherencia_climatica("¡Uy, qué bonita se ve la ciudad desde aquí!", niebla)
    assert mot_n == "sin_visibilidad" and "ciudad" not in txt_n.lower()

    despejado = {"etiqueta": "despejado", "etiquetas": ["despejado"], "visibility_m": 9999}
    txt_d, mot_d = pasajeros.validar_coherencia_climatica("Miren las gotas en la ventanilla, está lloviendo.", despejado)
    assert mot_d == "sin_precipitacion" and "lloviendo" not in txt_d.lower()

    # También aplicado en anuncio_voz con IA simulada
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    p.asientos = {"5A": 4}
    p.nombres = {"5A": "Laura Vélez"}
    p.perfiles = {"5A": "turista"}
    p.clima_actual = niebla
    ia_fake = {"intencion": "datos_vuelo", "tono": "bien", "delta_humor": 2, "micro_charla": False,
               "reacciones": [{"personalidad": "turista", "tono": "bien", "texto": "Qué bonita la ciudad allá abajo.", "responde_a": None}],
               "proveedor": "groq"}
    res_voz = p.anuncio_voz("Estamos en aproximación", modo="ia", ia_res=ia_fake, fase="aproximacion",
                            ctx={"aeronave": "A320", "destino": "Pereira", "pais_destino": "CO"})
    assert "ciudad" not in res_voz["reacciones"][0]["texto"].lower()
    assert "A320" in res_voz["ancla_vuelo"] and "Pereira" in res_voz["ancla_vuelo"]

    # 3. Desvío a alterno actualiza contexto, conserva destino_original, emite aviso_plan y bloquea reversión por .PLN viejo
    from server import cabina, despacho
    monkeypatch.setattr(cabina, "_aeropuerto_por_icao", lambda c: {
        "SKPE": {"icao": "SKPE", "city": "Pereira", "country": "CO", "lat": 4.81, "lon": -75.74},
        "SKCL": {"icao": "SKCL", "city": "Cali", "country": "CO", "lat": 3.54, "lon": -76.38},
        "SKMD": {"icao": "SKMD", "city": "Medellín", "country": "CO", "lat": 6.22, "lon": -75.59},
    }.get(str(c or "").upper()))
    est = {"viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A320",
                     "tramos": [{"origen": "SKMD", "origen_nombre": "Medellín",
                                 "destino": "SKCL", "destino_nombre": "Cali"}]}, "tramo": 0}
    cabina._pasajeros.reiniciar()
    cabina._pasajeros.modo = "comercial"
    cabina._pasajeros.tipo = "A320"
    cabina._pasajeros.asientos = {"1A": 0}
    cabina._pasajeros.nombres = {"1A": "Ana López"}
    cabina._pasajeros.perfiles = {"1A": "frecuente"}
    res_desv = cabina.desviar_a_alterno("SKPE", estado_sim={"on_ground": False}, est_despacho=est, guardar=False)
    assert res_desv["icao"] == "SKPE" and res_desv["destino_original"] == "SKCL"
    assert res_desv["contexto"]["destino"] == "Pereira" and res_desv["contexto"]["pais_destino"] == "CO"
    assert "MSFS 2020" in res_desv["aviso_plan"]

    # Un .PLN viejo en vuelo que aún apunta a SKCL NO revierte el alterno SKPE
    est_post, accion = cabina.sincronizar_plan_msfs(
        {"on_ground": False, "fplan": {"from_icao": "SKMD", "to_icao": "SKCL"}},
        est_despacho=res_desv["estado_despacho"], guardar=False, hits_min=1,
    )
    assert accion == "desvio_protegido"
    assert est_post["viaje"]["tramos"][0]["destino"] == "SKPE"
    assert est_post["viaje"]["tramos"][0]["destino_original"] == "SKCL"
    assert despacho.viaje_activo(est_post)


def test_fase4_parking_real_bloqueo_desembarque_y_turnaround_encadenado():
    from server import fases
    det = fases.DetectorFases()
    det.en_pista = lambda lat, lon: abs(lat - 6.16) < 0.001

    # 1. Frenar en pista o con parking_brake=False NO dispara llegada ni desembarque
    det.fase = "rodaje_llegada"
    det.t_real = 0.0
    det.t_sim = 0.0
    det.ultimo_pos = (6.16, -75.42)
    det.ultimo_t = 0.0
    for s in range(1, 25):
        evs = det.paso({"lat": 6.16, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 0.0, "vs": 0.0,
                        "on_ground": True, "parking_brake": True}, float(s))
        assert not any(e.get("fase") == "llegada" for e in evs)
    # Fuera de pista pero con parking_brake=False (ej. detenido en calle de rodaje) tampoco dispara llegada
    for s in range(25, 45):
        evs = det.paso({"lat": 6.17, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 0.0, "vs": 0.0,
                        "on_ground": True, "parking_brake": False}, float(s))
        assert not any(e.get("fase") == "llegada" for e in evs)
    assert det.fase == "rodaje_llegada"

    # 2. Re-acelerar y despegar sin parking real abre tramo_encadenado conservando manifiesto y heredando ánimo
    evs_re = det.paso({"lat": 6.17, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 50.0, "vs": 0.0,
                       "on_ground": True, "parking_brake": False}, 46.0)
    assert not evs_re and det.fase == "rodaje_llegada"      # rodar ligero a la puerta no es despegar
    evs_re = det.paso({"lat": 6.16, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 90.0, "vs": 0.0,
                       "on_ground": True, "parking_brake": False}, 47.0)
    assert any(e.get("fase") == "despegue" and e.get("tramo_encadenado") for e in evs_re)

    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    p.asientos = {"1A": 5, "2B": -4}
    p.nombres = {"1A": "Elena Ríos", "2B": "Carlos Paz"}
    p.perfiles = {"1A": "frecuente", "2B": "nervioso"}
    p.humor = 50.0
    p.toco = True
    noms_antes = dict(p.nombres)
    nuevos = p.paso({"lat": 6.17, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 50.0, "vs": 0.0, "on_ground": True},
                    46.0, "despegue", evs_re, [], {"tipo": "A320"})
    assert p.tramo_encadenado == 1
    assert p.nombres == noms_antes
    assert 50.0 < p.humor < 75.0
    assert p.desembarque is None and not p.parking_confirmado
    assert any(c.get("clave") == "tramo_encadenado" for c in nuevos)

    # 3. Parking real sostenido (fuera de pista + gs<3 + parking_brake=True) sí habilita llegada y desembarque
    det.fase = "rodaje_llegada"
    det.cond = det.cond_desde = None
    llegado = False
    for s in range(50, 75):
        evs = det.paso({"lat": 6.17, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 0.0, "vs": 0.0,
                        "on_ground": True, "parking_brake": True}, float(s))
        if any(e.get("fase") == "llegada" and e.get("parking_confirmado") for e in evs):
            llegado = True
            p.paso({"lat": 6.17, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 0.0, "vs": 0.0,
                    "on_ground": True, "parking_brake": True}, float(s), "llegada", evs, [], {"tipo": "A320"})
            break
    assert llegado and p.parking_confirmado is True
    assert p.desembarque is not None and p.desembarque["parking_confirmado"] is True

    # 4. Evacuación/impacto se distingue del desembarque normal
    p2 = pasajeros.Pasajeros()
    p2.modo = "comercial"
    p2.asientos = {"1A": 0}
    p2.estado_emergencia = "EVACUACION_IMPACTO"
    p2._iniciar_desembarque(parking_confirmado=True)
    assert p2.evacuacion_activa is True and p2.desembarque is None


def test_fase5_alertas_motivo_cooldown_y_perfiles_separados(monkeypatch):
    # 1. Alerta incluye código corto, causa legible, severidad_txt y acción, y cooldown bloquea repetición inmediata
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "A320"
    p.asientos = {"1A": 0}
    p.nombres = {"1A": "Sofía Mesa"}
    p.perfiles = {"1A": "nervioso"}
    p.t_sim = 100.0
    p._escalar_emergencia("EMERGENCIA_ACTIVA", "descenso_critico", 100.0, severidad=0.0, detalle="vs=-5200", emitir=False)
    assert len(p.incidentes) == 1
    al = p.ultima_alerta
    assert al["codigo"] == "GCR" and "Descenso" in al["causa"] and al["severidad_txt"] == "alta" and al["accion"] == "desviar"

    # Repetición inmediata dentro del cooldown (120s) es bloqueada
    p._escalar_emergencia("EMERGENCIA_ACTIVA", "descenso_critico", 140.0, severidad=0.0, emitir=False)
    assert len(p.incidentes) == 1
    # Pasado el cooldown vuelve a registrarse
    p._escalar_emergencia("EMERGENCIA_ACTIVA", "descenso_critico", 260.0, severidad=0.0, emitir=False)
    assert len(p.incidentes) == 2

    # 2. Perfil casual_hermano NO contamina reputación de carrera en servicio._calcular_reputacion
    from server import servicio, cabina
    vuelo_carrera = {
        "despacho": {"aerolinea": "avianca", "a_tiempo": True},
        "landing_fpm": -140,
        "cabina": {"humor_prom": 88, "estrellas": 5, "estado_emergencia": "NORMAL",
                   "perfil_vuelo": "carrera", "afecta_reputacion": True},
    }
    vuelo_casual_caotico = {
        "despacho": {"aerolinea": "avianca", "a_tiempo": False},
        "landing_fpm": -1200,
        "cabina": {"humor_prom": 15, "estrellas": 1, "estado_emergencia": "EVACUACION_IMPACTO",
                   "consecuencias": {"fallecidos": 3, "heridos_graves": 5},
                   "perfil_vuelo": "casual_hermano", "afecta_reputacion": False},
    }
    rep_solo = servicio._calcular_reputacion([vuelo_carrera])
    rep_mix = servicio._calcular_reputacion([vuelo_carrera, vuelo_casual_caotico])
    assert rep_mix["indice"] == rep_solo["indice"]
    assert rep_mix["accidentes"] == 0 and rep_mix["bajo_revision"] is False
    assert rep_mix["vuelos_totales"] == 1 and rep_mix["vuelos_casual_excluidos"] == 1

    # 3. Endpoint POST /api/cabina/perfil_vuelo
    import app as flask_app
    cliente = flask_app.app.test_client()
    monkeypatch.setattr(cabina, "_guardar_config", lambda: None)
    r_ok = cliente.post("/api/cabina/perfil_vuelo", json={"perfil": "casual_hermano"})
    assert r_ok.status_code == 200 and r_ok.get_json()["perfil_vuelo"] == "casual_hermano"
    r_bad = cliente.post("/api/cabina/perfil_vuelo", json={"perfil": "loco"})
    assert r_bad.status_code == 400
    cabina.poner_perfil_vuelo("carrera")


def test_fase6_e2e_crucero_largo_4x_hitos_relax_y_regresion(monkeypatch):
    monkeypatch.setattr(pasajeros, "ESPONTANEO_ESCALA", 1.0)
    p = pasajeros.Pasajeros()
    p.modo = "comercial"
    p.tipo = "B789"
    p.asientos = {"1A": 6, "5C": 2, "12F": 10}
    p.nombres = {"1A": "Diana Mora", "5C": "Mateo Silva", "12F": "Carlos Ríos"}
    p.perfiles = {"1A": "frecuente", "5C": "ejecutivo", "12F": "durmiente"}
    # Las edades sorteadas al crear la cabina quedaban puestas: si a 12F le tocaba ser niño, hablaba otro y fallaba al azar
    p.edades = {"1A": 40, "5C": 45, "12F": 50}

    # Hecho confirmado previo que debe sobrevivir todo el crucero largo
    p.decir("Soy pasajera Diamond en este vuelo largo.", "bien", "1A", clave="voz_saludo")
    assert any(h["valor"] == "Diamond" for h in p.hechos_confirmados)

    ctx_largo = {
        "tipo": "B789", "origen": "Bogotá", "destino": "Madrid",
        "pais_destino": "ES", "nm": 4320.0, "llegada": "06:15", "progreso_pct": 26,
    }
    # Tick 1 en crucero a 4x -> activa modo_relax_crucero y emite hito pct_25
    m_base = {"lat": 12.0, "lon": -68.0, "alt": 38000, "agl": 38000, "gs": 480, "vs": 0,
              "on_ground": False, "sim_rate": 4.0, "local_time": 15 * 3600}
    n0 = p.paso(m_base, 100.0, "crucero", [], [], ctx_largo)
    n1 = p.paso(m_base, 102.0, "crucero", [], [], ctx_largo)
    assert p.modo_relax_crucero is True
    assert "pct_25" in p._hitos_ruta_emitidos
    assert any(c.get("clave") == "hito_pct_25" and "Madrid" in c["texto"] for c in n0)
    assert not any(c.get("clave") == "hito_pct_25" for c in n1)

    # Dedupe + cooldown real: aunque avance rápido a 50% en los siguientes 20 s reales, NO spamea
    ctx_50 = dict(ctx_largo, progreso_pct=52)
    n_spam = []
    for s in range(105, 135, 3):
        n_spam.extend(p.paso(m_base, float(s), "crucero", [], [], ctx_50))
    assert not any(c.get("clave", "").startswith("hito_") for c in n_spam)
    assert "pct_50" not in p._hitos_ruta_emitidos

    # Tras pasar el cooldown real (>110 s) en horario nocturno (23:00), respeta silencio nocturno y emite pct_50 una sola vez
    m_noche = dict(m_base, local_time=23 * 3600)
    p.paso(m_noche, 220.0, "crucero", [], [], ctx_50)
    assert p.modo_nocturno_silencio is True
    # En modo nocturno el cooldown de hito se duplica (220 s), así que a t=220 aún no dispara, pero a t=340 sí
    assert "pct_50" not in p._hitos_ruta_emitidos
    n_noche = p.paso(m_noche, 340.0, "crucero", [], [], ctx_50)
    assert "pct_50" in p._hitos_ruta_emitidos
    hito_50 = [c for c in n_noche if c.get("clave") == "hito_pct_50"]
    assert len(hito_50) == 1 and hito_50[0]["asiento"] == "12F"  # prioriza durmiente

    # Regresión cruzada: hechos_confirmados y ancla_vuelo intactos; resumen expone modo_relax_crucero y hitos_ruta
    res = p.resumen()
    assert res["modo_relax_crucero"] is True
    assert "pct_25" in res["hitos_ruta"] and "pct_50" in res["hitos_ruta"]
    assert any(h["valor"] == "Diamond" for h in res["hechos_confirmados"])
    snap = p.snapshot_situacional("crucero_largo", m_noche, "crucero", ctx=ctx_50)
    assert "B789" in snap["ancla_vuelo"] and "Madrid" in snap["ancla_vuelo"] and "ES" in snap["ancla_vuelo"]


def test_auditoria_forense_generalizacion_modulos_rama():
    """Regresión sobre módulos auditados en 7f54506..HEAD: resolver_region_modismo sin hardcode
    por ICAO puntual y reputación en server/servicio.py."""
    from server import servicio

    # 1. resolver_region_modismo soporta pais_destino, metadatos reales de aeropuertos y glosario sin if SEQU
    assert pasajeros.resolver_region_modismo({"pais_destino": "PE"})["clave"] == "cono_sur_andinos"
    assert pasajeros.resolver_region_modismo({"destino_icao": "LEBL"})["clave"] == "espana"
    assert pasajeros.resolver_region_modismo({"destino_icao": "MMUN"})["clave"] == "mexico_centro"
    assert pasajeros.resolver_region_modismo({"destino": "Quito"})["clave"] == "cono_sur_andinos"
    assert pasajeros.resolver_region_modismo({"destino": "Nuquí"})["clave"] == "colombia"
    assert pasajeros.resolver_region_modismo({}) is None

    # 3. server/servicio.py: reputación opera de forma agnóstica al aeropuerto/región
    rep = servicio._calcular_reputacion([
        {"despacho": {"aerolinea": "lufthansa", "a_tiempo": True}, "landing_fpm": -150,
         "cabina": {"humor_prom": 85, "estrellas": 5, "estado_emergencia": "NORMAL", "perfil_vuelo": "carrera"}},
    ])
    assert rep["vuelos_totales"] == 1 and rep["indice"] >= 80 and rep["bajo_revision"] is False


def test_fase9_variantes_anuncios_antirepeticion_reloj_dual_y_sin_placeholders():
    from server import cabina

    fases_esperadas = (
        "embarque", "cierre_puertas", "rodaje_salida", "cinturones_despegue", "despegue",
        "ascenso", "crucero_normal", "crucero_relax", "hito_ruta", "turbulencia",
        "descenso", "aproximacion", "aterrizaje_suave", "aterrizaje_duro", "rodaje_llegada",
        "desembarque", "desvio_alterno", "tramo_encadenado", "escala_cumplida",
    )
    banco = cabina.TEXTOS["variantes_contextuales"]
    ctx_min = {"aerolinea": "Avianca", "numero_vuelo": "AV9312", "origen": "Medellín", "destino": "Cartagena"}

    # 1. Todas las 19 fases producen texto limpio, sin placeholders {...} y sin repetición consecutiva
    mem = {"por_fase": {}, "global": []}
    for fase in fases_esperadas:
        assert fase in banco
        t1 = cabina.seleccionar_variante_anuncio(fase, ctx_min, memoria=mem, t_mono=100.0)
        t2 = cabina.seleccionar_variante_anuncio(fase, ctx_min, memoria=mem, t_mono=200.0)
        assert t1 and t2
        assert "{" not in t1 and "}" not in t1 and "{" not in t2 and "}" not in t2
        assert t1[-1] in ".!?…" and t2[-1] in ".!?…"
        assert t1 != t2

    # 2. También sin campos opcionales (ni puerta ni aerolínea) -> cero placeholders huérfanos
    t_vacio = cabina.seleccionar_variante_anuncio("embarque", {}, memoria={"por_fase": {}, "global": []}, t_mono=300.0)
    assert t_vacio and "{" not in t_vacio and "}" not in t_vacio

    # 3. Selección contextual: casual_hermano, encadenado_fatiga y clima_adverso
    t_cas = cabina.seleccionar_variante_anuncio(
        "crucero_relax", ctx_min, estado_pax={"perfil_vuelo": "casual_hermano"},
        memoria={"por_fase": {}, "global": []}, t_mono=400.0,
    )
    assert any(w in t_cas.lower() for w in ("relax", "siesta", "ratico", "suave"))

    t_fat = cabina.seleccionar_variante_anuncio(
        "embarque", ctx_min, estado_pax={"numero_tramo": 3, "nivel_fatiga": 0.5, "proporcion_conexion": 0.35},
        memoria={"por_fase": {}, "global": []}, t_mono=450.0,
    )
    assert "tramo" in t_fat.lower() or "conexión" in t_fat.lower() or "recorrido" in t_fat.lower()

    t_cl = cabina.seleccionar_variante_anuncio(
        "descenso", ctx_min, estado_pax={"clima": {"etiqueta": "neblina_baja_visibilidad"}},
        memoria={"por_fase": {}, "global": []}, t_mono=500.0,
    )
    assert "nubosidad" in t_cl.lower() or "visibilidad" in t_cl.lower() or "clima" in t_cl.lower()

    # 4. Cooldown monotónico respeta t_mono (bloquea dentro de ventana y permite al pasar)
    cabina._anuncio_mono_t.clear()
    mem_cd = {"por_fase": {}, "global": []}
    a1 = cabina.seleccionar_variante_anuncio("hito_ruta", ctx_min, memoria=mem_cd, t_mono=1000.0, cooldown_s=60.0)
    a2 = cabina.seleccionar_variante_anuncio("hito_ruta", ctx_min, memoria=mem_cd, t_mono=1020.0, cooldown_s=60.0)
    a3 = cabina.seleccionar_variante_anuncio("hito_ruta", ctx_min, memoria=mem_cd, t_mono=1070.0, cooldown_s=60.0)
    assert a1 is not None and a2 is None and a3 is not None and a3 != a1


def test_la_comida_solo_esta_en_la_mesa_si_ya_paso_el_carrito():
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    c = {"duracion_min": 90}
    p.paso(m, 0.0, "crucero", ctx=c)
    assert p.reparto() is None
    p.iniciar_servicio(t=1.0, fase="crucero")
    for s in range(1, 91):
        p.paso(m, float(s), "crucero", ctx=c)
    r = p.reparto()
    assert .4 < r["pasa"] < .6 and r["servido"] == r["pasa"]
    p.paso(m, 91.0, "crucero", vivos=["turbulencia"], ctx=c)      # el carrito se guarda; lo servido se queda
    assert p.reparto()["pasa"] is None and .4 < p.reparto()["servido"] < .6
    p.paso(m, 95.0, "crucero", ctx=c)
    p.iniciar_servicio(t=96.0, fase="crucero")
    for s in range(96, 200):
        p.paso(m, float(s), "crucero", ctx=c)
    assert p.reparto() == {"pasa": None, "servido": 1.0}
    p.paso(dict(m, vs=-1800), 201.0, "descenso", ctx=c)           # para bajar, mesas cerradas
    assert p.reparto() is None


def test_el_servicio_que_sale_solo_tambien_reparte():
    p = pasajeros.Pasajeros()
    m = {"lat": 6.16, "lon": -75.42, "alt": 34000, "agl": 28000, "gs": 440, "vs": 0, "on_ground": False}
    p.paso(m, 0.0, "crucero", ctx={"duracion_min": 90})
    p.paso(m, 1.0, "crucero", vivos=["servicio"], ctx={"duracion_min": 90})
    for s in range(2, 200):
        p.paso(m, float(s), "crucero", ctx={"duracion_min": 90})
    assert .4 < p.reparto()["pasa"] < .7
    for s in range(200, 380):
        p.paso(m, float(s), "crucero", ctx={"duracion_min": 90})
    assert p.reparto() == {"pasa": None, "servido": 1.0}


def test_la_amenaza_siempre_es_falsa_y_no_senala_a_nadie():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=11)
    p.asientos = {"1A": 0, "1B": 0, "2C": 0}
    p._activar_evento_raro("amenaza", 10.0)
    ev = p.evento_raro
    assert ev["requiere_desvio"] and ev["asiento"] is None and ev["nombre"] is None
    assert p.estado_emergencia == "EMERGENCIA_ACTIVA" and p.consecuencias is None
    p._iniciar_desembarque()
    assert not (p.desembarque or {}).get("activo")
    assert p._cerrar_amenaza(True, 30.0) is None and p._cerrar_amenaza(False, 5.0) is None
    assert p._cerrar_amenaza(True, 44.0) is None
    assert p._cerrar_amenaza(True, 5.0)["tono"] == "bien"
    assert not ev["requiere_desvio"] and p.estado_emergencia == "NORMAL" and p._cerrar_amenaza(True, 99.0) is None
    p._iniciar_desembarque()
    assert p.desembarque["activo"]
