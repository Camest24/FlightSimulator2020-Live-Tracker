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
    d.t_real, d.t_sim = 0, fases.T_VUELTA_PUERTA       # reloj de sim ya corrido
    evs = d.paso({"lat": 4.70, "lon": -74.14, "alt": 8360, "agl": 0, "gs": 0, "vs": 0,
                  "on_ground": 1}, 1)
    assert d.fase == "puerta" and evs[0]["silencioso"]


# ----------------------------------------------------------------------------
# Anuncios de un vuelo entero
# ----------------------------------------------------------------------------

def test_vuelo_normal_dice_todos_los_anuncios_una_vez_y_en_orden():
    assert claves(volar(sv.simular())) == SECUENCIA


def test_a_4x_tambien():
    # El crucero a Cartagena dura más de 4 min de sim: hay servicio a bordo
    assert claves(volar(sv.simular(**sv.EJEMPLOS[2][1]))) == SECUENCIA[:5] + ["servicio"] + SECUENCIA[5:]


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
             "destino": "Bogotá", "altitud": "mil pies", "hora_local": "10:00", "llegada": "11:00",
             "lugar": "justo sobre Cali", "restante": "40 minutos", "pais": "Panamá"}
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
            if clave == "frontera":
                ctx["pais"] = "Panamá"    # siempre llega con el país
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


def test_cada_anuncio_dice_en_que_fases_vale(cliente):
    """La página botaba todo lo de la fase anterior, aunque el servidor lo permitiera: así usan la misma regla."""
    cabina.cabina["fase"] = "despegue"
    a = cabina._agregar("despegue", {"idioma": "es", "voz": "es-MX", "estilo": "bajo_costo", "slug": None}, 0.0)
    assert a["fases"] == ["rodaje_salida", "despegue"]
    assert cliente.get("/api/cabina?desde=0").get_json()["anuncios"][-1]["fases"] == a["fases"]


def test_corchetes_anidados_y_sin_doble_punto():
    p = "En crucero[ a {altitud}].[ Llegaremos a {destino}[ hacia las {llegada}].]"
    assert cabina.rellenar(p, {"altitud": "mil pies"}) == "En crucero a mil pies."
    assert cabina.rellenar(p, {"destino": "Cali", "llegada": "9:00"}) == \
        "En crucero. Llegaremos a Cali hacia las 9:00."
    assert cabina.rellenar(p, {"llegada": "9:00"}) == "En crucero."


# ----------------------------------------------------------------------------
# Crucero vivo (Etapa C)
# ----------------------------------------------------------------------------

from server import crucero  # noqa: E402

CIUDADES = [
    {"city": "Montería", "lat": 8.8237, "lon": -75.8258, "pais": "CO"},
    {"city": "Panamá", "lat": 9.0714, "lon": -79.3835, "pais": "PA"},
]


def lugar_falso(lat, lon):
    return min(CIUDADES, key=lambda c: crucero.dist_nm(lat, lon, c["lat"], c["lon"]))


def crucero_recto(minutos, desde=(8.8, -75.5), hacia=(9.0, -80.5), rate=1.0, vs=None, gs=450.0):
    """Muestras de crucero cada segundo (de PC) entre dos puntos."""
    n = int(minutos * 60 / rate)
    for i in range(n):
        f = i / max(1, n - 1)
        yield i, {"lat": desde[0] + (hacia[0] - desde[0]) * f, "lon": desde[1] + (hacia[1] - desde[1]) * f,
                  "alt": 35000, "gs": gs, "vs": vs(i) if vs else 0, "sim_rate": rate,
                  "local_time": 36000 + i * rate}


def correr(cv, muestras, destino=(9.07, -79.38), idioma="es"):
    out = []
    for i, m in muestras:
        out += [(i, c, d) for c, d in cv.paso(m, float(i), "crucero", destino, lugar_falso, idioma)]
    return out


def test_servicio_y_avisos_del_capitan_a_su_hora():
    cv = crucero.CruceroVivo()
    destino_lejos = (25.79, -80.29)   # Miami: queda bastante
    salida = correr(cv, crucero_recto(80, hacia=(15.0, -78.0)), destino_lejos)
    c = [(round(i / 60), clave) for i, clave, _ in salida]
    assert c[0] == (4, "servicio")
    assert (12, "capitan_vuelo") in c and (47, "capitan_vuelo") in c
    datos = next(d for _, k, d in salida if k == "capitan_vuelo")
    assert datos["lugar"].startswith("a unas ") and "de Montería" in datos["lugar"]
    assert "hora" in datos["restante"] and re.match(r"\d{1,2}:\d\d$", datos["llegada"])


def test_a_4x_los_avisos_van_por_tiempo_de_sim():
    cv = crucero.CruceroVivo()
    salida = correr(cv, crucero_recto(60, hacia=(15.0, -78.0), rate=4.0), (25.79, -80.29))
    i_serv = next(i for i, k, _ in salida if k == "servicio")
    assert 55 <= i_serv <= 65         # 4 min de sim = 1 min de PC


def test_cerca_del_destino_no_interrumpe():
    cv = crucero.CruceroVivo()
    # Faltan ~20 min al empezar: ni capitán ni servicio largo
    salida = correr(cv, crucero_recto(15, desde=(9.0, -78.0), hacia=(9.05, -79.0)))
    assert "capitan_vuelo" not in [k for _, k, _ in salida]


def test_servicio_segun_lo_que_falta():
    cv = crucero.CruceroVivo()
    corto = correr(cv, crucero_recto(5, desde=(9.0, -77.4), hacia=(9.0, -77.6)))
    assert corto[0][1:] == ("servicio", {"duracion": "corto"})
    cv = crucero.CruceroVivo()
    largo = correr(cv, crucero_recto(5), (40.47, -3.56))   # Madrid desde Montería: > 2,5 h
    assert largo[0][2] == {"duracion": "largo"}


def test_turbulencia_avisa_y_despues_se_calma():
    cv = crucero.CruceroVivo()
    meneo = lambda i: (700 if i % 2 else -700) if 300 <= i < 420 else 0   # noqa: E731
    salida = [(round(i / 60, 1), k) for i, k, _ in correr(cv, crucero_recto(15, vs=meneo), (25.79, -80.29))
              if k.startswith("turb")]
    assert [k for _, k in salida] == ["turbulencia", "turbulencia_fin"]
    assert salida[0][0] < 5.5 and salida[1][0] >= 7 + crucero.TURB_CALMA_MIN - 0.5


def test_empezar_a_bajar_no_es_turbulencia():
    cv = crucero.CruceroVivo()
    rampa = lambda i: max(-1800, -(i - 300) * 90) if i >= 300 else 0   # noqa: E731
    assert not [k for _, k, _ in correr(cv, crucero_recto(8, vs=rampa)) if k.startswith("turb")]


def test_frontera_con_panama_una_sola_vez():
    cv = crucero.CruceroVivo()
    salida = correr(cv, crucero_recto(40, desde=(8.8, -75.9), hacia=(9.07, -79.3)))
    fr = [d for _, k, d in salida if k == "frontera"]
    assert fr == [{"pais": "Panamá"}]


@pytest.mark.parametrize("m,txt", [(35, "35 minutos"), (62, "una hora"), (95, "una hora y 35 minutos"),
                                   (178, "tres horas"), (0.5, None)])
def test_duracion_hablada(m, txt):
    assert crucero.duracion_hablada(m) == txt


def test_lugar_hablado():
    assert crucero.lugar_hablado(8.82, -75.45, "Montería", 8.8237, -75.8258) == "a unas 20 millas al este de Montería"
    assert crucero.lugar_hablado(8.82, -75.82, "Montería", 8.8237, -75.8258) == "justo sobre Montería"
    assert crucero.lugar_hablado(9.2, -75.8258, "Montería", 8.8237, -75.8258, "en") == "about 25 miles north of Montería"


def test_el_anuncio_de_crucero_dice_cuanto_falta():
    est = json.loads(json.dumps(VIAJE))
    est["viaje"]["aerolinea"] = "avianca"
    est["viaje"]["tramos"][0].update(destino_lat=4.70, destino_lon=-74.15)
    filas = sv.simular()
    d = {a["clave"]: a for a in volar(filas, est)}
    assert "Nos quedan unos" in d["crucero"]["texto"] and "minutos de vuelo" in d["crucero"]["texto"]


def test_a_16x_tambien_suenan_embarque_seguridad_y_despegue():
    # Los tiempos del detector y de la bienvenida son de sim: a 16x el rodaje dura
    # segundos reales y antes no alcanzaba a contarse.
    filas = sv.simular()
    dichos, ult = [], None
    t0 = float(filas[0]["t_pc"])
    for f in filas:
        t = float(f["t_pc"])
        if ult is not None and t - ult < 1.0:
            continue
        ult = t
        # Mismo vuelo comprimido 16 veces en tiempo real
        dichos += cabina.procesar(dict(f, sim_rate=16, local_time=36000 + (t - t0)), t0 + (t - t0) / 16, VIAJE)
    assert claves(dichos)[:3] == ["embarque", "seguridad", "despegue"]


def test_fase2_geografia_dinamica_sin_fallback_fijo(monkeypatch):
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKRG", "city": "Medellín", "lat": 6.1645, "lon": -75.4231, "type": "large_airport", "pais": "CO"},
            {"icao": "SKCL", "city": "Cali", "lat": 3.5432, "lon": -76.3816, "type": "large_airport", "pais": "CO"},
        ]
    })
    # Con fplan activo y sin despacho: resuelve origen y destino reales (Medellín -> Cali)
    ctx = cabina.contexto({"alt": 12000, "local_time": 40000, "fplan": {"from_icao": "SKRG", "to_icao": "SKCL"}}, {})
    assert ctx["origen"] == "Medellín" and ctx["destino"] == "Cali"
    assert ctx["destino_pos"] == (3.5432, -76.3816)

    # Sin despacho ni fplan: fallback estrictamente neutral (None, nunca Bogotá ni Panamá)
    ctx_vacio = cabina.contexto({"alt": 12000, "local_time": 40000}, {})
    assert ctx_vacio["origen"] is None and ctx_vacio["destino"] is None

    # probar("frontera") sin posición cercana usa fallback neutral, no "Panamá"
    a = cabina.probar("frontera", {"alt": 30000, "local_time": 40000}, {})
    assert a and "Panamá" not in a["texto"] and "espacio aéreo vecino" in a["texto"]


def test_fase2_guardas_anuncios_y_inicio_pista_rodando():
    # Embarque y seguridad bloqueados fuera de tierra / en ascenso
    assert not cabina.anuncio_permitido("embarque", "ascenso", {"on_ground": False, "alt": 3500, "vs": 1800})
    assert not cabina.anuncio_permitido("seguridad", "ascenso", {"on_ground": False, "alt": 2500, "vs": 1500})
    assert cabina.anuncio_permitido("embarque", "puerta", {"on_ground": True, "alt": 7000, "vs": 0})
    assert cabina.anuncio_permitido("cinturones", "ascenso", {"on_ground": False, "alt": 10500, "vs": 1200})

    # Inicio directo en pista ya acelerando (gs >= 40): entra en despegue con en_pista=True
    from server.fases import DetectorFases
    det = DetectorFases()
    det.en_pista = lambda lat, lon: True
    evs = det.paso({"lat": 6.16, "lon": -75.42, "alt": 7000, "agl": 0, "gs": 55, "vs": 0, "on_ground": True}, 100.0)
    assert evs and evs[0]["fase"] == "despegue" and evs[0].get("en_pista") is True


def test_fase2_acoplamiento_pestana_anuncios(cliente):
    cabina.reiniciar()
    cabina._pasajeros.paso({"lat": 6.16, "lon": -75.42, "alt": 30000, "agl": 23000, "gs": 430, "vs": 0, "on_ground": False}, 10.0, "crucero")
    humor_antes = cabina._pasajeros.humor
    r = cliente.post("/api/cabina/probar", json={"clave": "turbulencia"})
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] and d["anuncio"]["clave"] == "turbulencia"
    assert d["reaccion"] is not None and d["reaccion"]["clave"] == "anuncio_turbulencia"
    assert d["pasajeros"]["humor"] < humor_antes
    assert d["pasajeros"]["nervios"] is True
    assert any(m["intencion"] == "anuncio_turbulencia" for m in cabina._pasajeros.memoria_anuncios)


def test_msfs_auto_1_crea_viaje_sin_despacho_con_debounce(monkeypatch):
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKRG", "city": "Medellín", "lat": 6.1645, "lon": -75.4231, "type": "large_airport", "pais": "CO"},
            {"icao": "SKCL", "city": "Cali", "lat": 3.5432, "lon": -76.3816, "type": "large_airport", "pais": "CO"},
        ]
    })
    muestra = {
        "on_ground": True, "alt": 7030, "local_time": 36000,
        "atc_airline": "Avianca", "atc_flight_number": "9312", "aircraft": "FBW A320 Avianca",
        "fplan": {"from_icao": "SKRG", "to_icao": "SKCL"},
    }
    est0 = {}
    # 1.ª lectura: espera debounce (no crea todavía)
    est1, acc1 = cabina.sincronizar_plan_msfs(muestra, est0, guardar=False)
    assert acc1 == "esperando_debounce" and not est1.get("viaje")
    # 2.ª lectura consecutiva estable: crea viaje msfs_auto
    est2, acc2 = cabina.sincronizar_plan_msfs(muestra, est0, guardar=False)
    assert acc2 == "creado"
    v = est2["viaje"]
    assert v["origen_fuente"] == "msfs_auto"
    assert v["aerolinea"] == "avianca" and v["callsign"] == "AV9312"
    assert v["tramos"][0]["origen"] == "SKRG" and v["tramos"][0]["destino"] == "SKCL"
    assert cabina.pasajeros.region_por_ruta("SKRG", "SKCL") == "es_latam"
    assert cabina.pasajeros.region_por_ruta("LEMD", "LEBL") == "es_es"
    assert cabina.pasajeros.region_por_ruta("RJTT", "RJBB") == "asia"


def test_msfs_auto_2_reemplaza_viaje_viejo_en_tierra_y_limpia_memoria(monkeypatch):
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKRG", "city": "Medellín", "lat": 6.1645, "lon": -75.4231, "type": "large_airport", "pais": "CO"},
            {"icao": "SKCG", "city": "Cartagena", "lat": 10.4424, "lon": -75.5130, "type": "large_airport", "pais": "CO"},
        ]
    })
    # Simula memoria previa de otro vuelo y un anuncio viejo en cola
    cabina._pasajeros.memoria_anuncios.append({"texto": "Anuncio viejo", "intencion": "saludo_despedida", "fase": "puerta", "t": 1.0})
    cabina._pasajeros._frases_usadas.add("Frase vieja")
    cabina.cabina["anuncios"].append({"id": 1, "clave": "embarque", "fase": "puerta", "obsoleto": False})

    viaje_viejo = {
        "aerolinea": "avianca", "posicion": "SKBO", "tramo": 0,
        "viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A320",
                  "tramos": [{"vuelo": "AV100", "origen": "SKBO", "origen_nombre": "Bogotá",
                              "destino": "SKBQ", "destino_nombre": "Barranquilla", "estado": "pendiente"}]},
    }
    muestra = {
        "on_ground": True, "alt": 7030, "local_time": 40000,
        "atc_airline": "Wingo", "atc_flight_number": "7204", "aircraft": "B738 Wingo",
        "fplan": {"from_icao": "SKRG", "to_icao": "SKCG"},
    }
    cabina.sincronizar_plan_msfs(muestra, viaje_viejo, guardar=False)
    _, acc = cabina.sincronizar_plan_msfs(muestra, viaje_viejo, guardar=False)
    assert acc == "sin_cambio"            # el viaje asignado no se borra solo...
    est_nuevo, acc = cabina.sincronizar_plan_msfs(muestra, viaje_viejo, guardar=False, forzar=True)
    assert acc == "reemplazado"           # ...pero sí con el botón
    assert est_nuevo["viaje"]["origen_fuente"] == "msfs_auto"
    assert est_nuevo["viaje"]["tramos"][0]["origen"] == "SKRG"
    assert est_nuevo["viaje"]["tramos"][0]["destino"] == "SKCG"
    assert cabina._pasajeros.memoria_anuncios == []
    assert len(cabina._pasajeros._frases_usadas) == 0
    assert cabina.cabina["anuncios"][0]["obsoleto"] is True


def test_msfs_auto_3_desvio_en_vuelo_actualiza_destino_sin_borrar_pasajeros(monkeypatch):
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKRG", "city": "Medellín", "lat": 6.1645, "lon": -75.4231, "type": "large_airport", "pais": "CO"},
            {"icao": "SKCL", "city": "Cali", "lat": 3.5432, "lon": -76.3816, "type": "large_airport", "pais": "CO"},
            {"icao": "SKPE", "city": "Pereira", "lat": 4.8127, "lon": -75.7395, "type": "medium_airport", "pais": "CO"},
        ]
    })
    est_en_vuelo = {
        "aerolinea": "avianca", "posicion": "SKRG", "tramo": 0,
        "viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A320", "origen_fuente": "msfs_auto",
                  "tramos": [{"vuelo": "AV9312", "origen": "SKRG", "origen_nombre": "Medellín",
                              "destino": "SKCL", "destino_nombre": "Cali", "estado": "pendiente"}]},
    }
    cabina._pasajeros.memoria_anuncios.append({"texto": "Ya en crucero", "intencion": "datos_vuelo", "fase": "crucero", "t": 50.0})
    vuelo_n_antes = cabina._pasajeros.vuelo_n
    asientos_antes = dict(cabina._pasajeros.asientos)
    muestra_desvio = {
        "on_ground": False, "alt": 24000, "local_time": 42000,
        "fplan": {"from_icao": "SKRG", "to_icao": "SKPE"},
    }
    cabina.sincronizar_plan_msfs(muestra_desvio, est_en_vuelo, guardar=False)
    est_act, acc = cabina.sincronizar_plan_msfs(muestra_desvio, est_en_vuelo, guardar=False)
    assert acc == "actualizado_destino"
    assert est_act["viaje"]["tramos"][0]["destino"] == "SKPE"
    assert est_act["viaje"]["tramos"][0]["destino_nombre"] == "Pereira"
    # No reinició pasajeros ni borró memoria corta
    assert cabina._pasajeros.vuelo_n == vuelo_n_antes
    assert cabina._pasajeros.asientos == asientos_antes
    assert len(cabina._pasajeros.memoria_anuncios) == 1


def test_msfs_auto_4_cierre_persiste_en_bitacora_con_aerolinea_y_consecuencias():
    from server import despacho, servicio
    est = {
        "aerolinea": "avianca", "posicion": "SKRG", "tramo": 0, "completados": [],
        "viaje": {
            "aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A320",
            "aeronave": "FBW A320 Avianca", "callsign": "AV9312", "origen_fuente": "msfs_auto",
            "tramos": [{"vuelo": "AV9312", "origen": "SKRG", "origen_nombre": "Medellín",
                        "destino": "SKCL", "destino_nombre": "Cali", "sta": 40000, "estado": "pendiente"}],
        },
    }
    vuelo_fin = {
        "id": "v_auto_1", "from_icao": "SKRG", "to_icao": "SKCL", "avion": "FBW A320 Avianca",
        "flight_min": 42, "distance_nm": 180, "landing_fpm": -1400, "end_time": 1800000000,
        "takeoff_sim_local": 37200,
    }
    est_post, info = despacho.al_archivar(est, vuelo_fin)
    assert info is not None
    assert info["origen_fuente"] == "msfs_auto" and info["callsign"] == "AV9312" and info["aerolinea"] == "avianca"
    # Convive con vuelos manuales previos en servicio.hoja() junto con consecuencias en cabina
    cons = {"causa": "accidente_impacto", "severidad": 0.65, "ocupacion": 120,
            "ilesos": 70, "heridos_leves": 35, "heridos_graves": 12, "fallecidos": 3}
    vuelo_fin["despacho"] = info
    vuelo_fin["cabina"] = {"estrellas": 1, "puntaje": 35, "estado_emergencia": "EVACUACION_IMPACTO", "consecuencias": cons}
    vuelo_manual = {
        "id": "v_man_1", "from_icao": "SKBO", "to_icao": "SKRG", "avion": "A320",
        "flight_min": 35, "distance_nm": 116, "landing_fpm": -140, "end_time": 1799900000,
        "despacho": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "origen_fuente": "despacho", "vuelo": "AV9300"},
        "cabina": {"estrellas": 5, "puntaje": 100},
    }
    h = servicio.hoja([vuelo_manual, vuelo_fin])
    assert h["totales"]["vuelos"] == 2 and h["aerolineas"][0]["vuelos"] == 2
    assert vuelo_fin["cabina"]["consecuencias"]["fallecidos"] == 3


def test_fase7_desvio_alternos_reales_1_a_7(cliente, monkeypatch):
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKPE", "city": "Pereira", "lat": 4.8127, "lon": -75.7395, "type": "medium_airport"},
            {"icao": "SKCL", "city": "Cali", "lat": 3.5432, "lon": -76.3816, "type": "large_airport"},
            {"icao": "SKBO", "city": "Bogotá", "lat": 4.7016, "lon": -74.1469, "type": "large_airport"},
            {"icao": "SKCG", "city": "Cartagena", "lat": 10.4424, "lon": -75.5130, "type": "large_airport"},
        ]
    })
    # 1. Alternos cercanos ordenados por distancia con rumbo_deg y eta_min
    alts = cabina.alternos_cercanos(5.5, -75.5, gs_kt=360)
    assert len(alts) == 3
    assert alts[0]["icao"] == "SKPE"
    assert all(0 <= a["rumbo_deg"] < 360 and a["eta_min"] >= 1 for a in alts)
    assert alts[0]["distancia_nm"] <= alts[1]["distancia_nm"] <= alts[2]["distancia_nm"]

    # 2. gs_kt == 0 o None -> sin división por cero
    alts0 = cabina.alternos_cercanos(5.5, -75.5, gs_kt=0)
    assert len(alts0) == 3 and all(a["eta_min"] >= 1 for a in alts0)

    # 3 y 4. Selección de alterno actualiza destino sin borrar pasajeros/memoria y purga anuncios previos
    cabina._pasajeros.paso({"lat": 5.5, "lon": -75.5, "alt": 25000, "gs": 360, "on_ground": False}, 10.0, "crucero")
    cabina._pasajeros.memoria_anuncios.append({"texto": "En ruta", "intencion": "datos_vuelo", "fase": "crucero", "t": 10.0})
    cabina.cabina["anuncios"].append({"id": 1, "clave": "crucero", "fase": "crucero", "obsoleto": False})
    vuelo_n_antes = cabina._pasajeros.vuelo_n
    asientos_antes = dict(cabina._pasajeros.asientos)
    est_desp = {
        "aerolinea": "avianca", "posicion": "SKRG", "tramo": 0,
        "viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A320",
                  "tramos": [{"vuelo": "AV9312", "origen": "SKRG", "origen_nombre": "Medellín",
                              "destino": "SKCL", "destino_nombre": "Cali", "estado": "pendiente"}]},
    }
    res = cabina.desviar_a_alterno("SKPE", estado_sim={"lat": 5.5, "lon": -75.5, "gs": 360}, est_despacho=est_desp, guardar=False)
    assert res["icao"] == "SKPE" and res["destino_original"] == "SKCL"
    assert cabina.cabina["contexto"]["destino"] == "Pereira"
    assert cabina.cabina["anuncios"][0]["obsoleto"] is True
    assert cabina._pasajeros.vuelo_n == vuelo_n_antes and cabina._pasajeros.asientos == asientos_antes
    assert len(cabina._pasajeros.memoria_anuncios) == 2

    # 5. Persistencia en reseña/bitácora con desvio=True, destino original y alterno
    resena = cabina._pasajeros.calcular_resena()
    assert resena["desvio"]["desvio"] is True
    assert resena["desvio"]["destino_original"] == "SKCL" and resena["desvio"]["destino_alterno"] == "SKPE"

    # 6. Sin aeropuertos en navdata -> lista vacía sin error 500
    monkeypatch.setattr(cabina.navdata, "NAV", {"airports": []})
    assert cabina.alternos_cercanos(5.5, -75.5, gs_kt=300) == []
    assert cliente.get("/api/cabina/alternos").status_code == 200

    # 7. Aterrizaje normal sin desvío -> desvio es None
    cabina.reiniciar()
    assert cabina._pasajeros.calcular_resena()["desvio"] is None


def test_fase8_simulacion_end_to_end_7_sistemas(monkeypatch):
    """Simulación encadenada completa: Brief salida -> Servicio a bordo -> Turbulencia ->
    Noche silenciosa -> Emergencia con clima adverso -> Desvío a alterno real ->
    Aterrizaje -> Bitácora + Reputación + Pasajero recurrente en vuelo siguiente."""
    from server import despacho, servicio
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKRG", "city": "Medellín", "lat": 6.1645, "lon": -75.4231, "type": "large_airport", "pais": "CO"},
            {"icao": "SKPE", "city": "Pereira", "lat": 4.8127, "lon": -75.7395, "type": "medium_airport", "pais": "CO"},
            {"icao": "SKCL", "city": "Cali", "lat": 3.5432, "lon": -76.3816, "type": "large_airport", "pais": "CO"},
        ]
    })
    p = cabina._pasajeros
    p._rng = cabina.pasajeros.random.Random(42)

    # 1. Ruta automática MSFS (SKRG -> SKCL) + Brief de salida completo (Fase 4)
    m0 = {"lat": 6.1645, "lon": -75.4231, "alt": 7030, "agl": 0, "gs": 0, "vs": 0, "on_ground": True,
          "local_time": 22.0 * 3600, "atc_airline": "Avianca", "atc_flight_number": "9312",
          "aircraft": "FBW A320 Avianca", "fplan": {"from_icao": "SKRG", "to_icao": "SKCL"}}
    est, _ = cabina.sincronizar_plan_msfs(m0, {}, guardar=False)
    est, acc = cabina.sincronizar_plan_msfs(m0, {}, guardar=False)
    assert acc == "creado" and est["viaje"]["origen_fuente"] == "msfs_auto"
    p.paso(m0, 0.0, "puerta", ctx={"slug": "avianca", "aerolinea": "Avianca", "duracion_min": 75})
    r_brief = p.anuncio_voz("Bienvenidos a bordo, volando hacia Cali a 32 mil pies en 65 minutos con clima despejado",
                            modo="local", tipo_brief="salida", destino_real="Cali")
    assert r_brief["brief"]["puntaje_brief"] == 100

    # 2. Crucero nocturno estable (22:30): activa modo silencio (Fase 6) y Servicio a bordo (Fase 1)
    m_cru = {"lat": 5.5, "lon": -75.5, "alt": 32000, "agl": 25000, "gs": 420, "vs": 0,
             "on_ground": False, "local_time": 22.5 * 3600}
    p.paso(m_cru, 10.0, "crucero", ctx={"duracion_min": 75})
    assert p.modo_nocturno_silencio is True and p.servicio["disponible"] is True
    p.iniciar_servicio(t=11.0, fase="crucero")
    assert p.servicio["estado"] == "OFRECIENDO_BEBIDA_SNACK"

    # 3. Turbulencia + tormenta real (Fase 3): suspende servicio y levanta silencio nocturno
    p.paso(m_cru, 15.0, "crucero", vivos=["turbulencia"],
           ctx={"duracion_min": 75, "metar": "SKPE 172230Z 26024G32KT 1500 +TSRA"})
    assert p.servicio["estado"] == "SUSPENDIDO_TURBULENCIA"
    assert p.modo_nocturno_silencio is False
    assert p.clima_actual["etiqueta"] == "tormenta"

    # 4. Emergencia + desvío a alterno real SKPE (Fase 7)
    p._escalar_emergencia("EMERGENCIA_ACTIVA", "emergencia_cabina_desmayo", 20.0, severidad=0.0, emitir=False)
    res_desv = cabina.desviar_a_alterno("SKPE", estado_sim=m_cru, est_despacho=est, guardar=False)
    assert res_desv["icao"] == "SKPE" and p.desvio["destino_alterno"] == "SKPE"

    # 5. Aterrizaje firme en SKPE + bitácora + reputación (Fase 2) + pasajero recurrente en vuelo 2 (Fase 5)
    m_at = dict(m_cru, alt=4416, agl=0, gs=90, on_ground=True, aterrizaje={"fpm": -260, "t": 40.0})
    p.paso(m_at, 40.0, "aterrizaje", eventos=[{"evento": "toque", "fpm": -260, "t": 40.0}])
    resena = p.calcular_resena()
    vuelo_cerrado = {
        "id": "v_e2e_1", "from_icao": "SKRG", "to_icao": "SKPE", "avion": "FBW A320 Avianca",
        "flight_min": 48, "distance_nm": 95, "landing_fpm": -260, "end_time": 1800000000,
        "takeoff_sim_local": 22.0 * 3600,
    }
    _, info_desp = despacho.al_archivar(res_desv["estado_despacho"], vuelo_cerrado)
    vuelo_cerrado["despacho"] = info_desp
    vuelo_cerrado["cabina"] = resena
    hoja = servicio.hoja([vuelo_cerrado])
    assert hoja["totales"]["vuelos"] == 1 and hoja["reputacion"]["incidentes_graves"] == 1
    assert hoja["reputacion"]["accidentes"] == 0

    # Vuelo siguiente en Avianca: aparece 1-2 pasajeros recurrentes del vuelo 1
    recs = cabina.pasajeros.extraer_recurrentes([vuelo_cerrado], "avianca",
                                                rng=cabina.pasajeros.random.Random(3), max_n=2, prob=1.0)
    assert len(recs) >= 1 and recs[0]["ultimo_destino"] == "SKPE"


def test_ronda3_desvio_no_se_revierte_se_registra_en_bitacora_y_no_recrea_en_puerta(monkeypatch):
    from server import despacho
    cabina.reiniciar()
    monkeypatch.setattr(cabina.navdata, "NAV", {
        "airports": [
            {"icao": "SKRG", "city": "Medellín", "lat": 6.1645, "lon": -75.4231, "type": "large_airport"},
            {"icao": "SKPE", "city": "Pereira", "lat": 4.8127, "lon": -75.7395, "type": "medium_airport"},
            {"icao": "SKCL", "city": "Cali", "lat": 3.5432, "lon": -76.3816, "type": "large_airport"},
        ]
    })
    buscar = lambda c: cabina._aeropuerto_por_icao(c)

    # A) Un .PLN viejo (SKRG->SKCL) NO revierte un desvío de emergencia activo hacia SKPE
    est = {"tramo": 0, "viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "origen_fuente": "msfs_auto",
           "tramos": [{"vuelo": "AV1", "origen": "SKRG", "destino": "SKPE", "destino_original": "SKCL",
                       "desvio_emergencia": True, "estado": "pendiente"}]}}
    est2, acc = despacho.sincronizar_msfs_auto(est, {"from_icao": "SKRG", "to_icao": "SKCL"},
                                               {"on_ground": False, "lat": 5.0, "lon": -75.6}, buscar_ap=buscar)
    assert acc == "sin_cambio" and est2["viaje"]["tramos"][0]["destino"] == "SKPE"

    # B) Al archivar el aterrizaje en el alterno SKPE, la bitácora marca desviado=True y destino_original=SKCL
    est_fin, info = despacho.al_archivar(est, {"from_icao": "SKRG", "to_icao": "SKPE", "flight_min": 40})
    assert info["desviado"] is True and info["destino_original"] == "SKCL"

    # C) Ya terminado en puerta con el .PLN viejo en disco, NO recrea viaje fantasma
    _, acc_puerta = despacho.sincronizar_msfs_auto(est_fin, {"from_icao": "SKRG", "to_icao": "SKCL"},
                                                   {"on_ground": True, "lat": 4.8127, "lon": -75.7395}, buscar_ap=buscar)
    assert acc_puerta == "sin_cambio"

    # D) En vuelo libre sin despacho tras desvío, contexto() conserva el alterno Pereira/SKPE
    cabina._pasajeros.desvio = {"desvio": True, "destino_original": "Cali", "destino_alterno": "SKPE", "nombre_alterno": "Pereira"}
    ctx = cabina.contexto({"fplan": {"from_icao": "SKRG", "to_icao": "SKCL"}}, {})
    assert ctx["destino"] == "Pereira" and ctx["destino_icao"] == "SKPE"


# ----------------------------------------------------------------------------
# La bienvenida solo cuando de verdad se embarca (2026-12-22: sonaba en el menú)
# ----------------------------------------------------------------------------
PARADO = {"lat": 21.04, "lon": -86.87, "alt": 20, "agl": 0, "gs": 0, "vs": 0, "on_ground": True, "sim_rate": 1}
DOS_TRAMOS = {"viaje": {"aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tramos": [
    {"vuelo": "AV 1", "origen": "SKRG", "destino": "MMUN", "estado": "hecho"},
    {"vuelo": "AV 2", "origen": "MMUN", "destino": "SKBO", "estado": "pendiente"}]}, "tramo": 1}


def _parado(desde, hasta, est=None, **mas):
    return claves([a for t in range(desde, hasta) for a in cabina.procesar(dict(PARADO, **mas), float(t), est or {})])


def test_en_el_menu_no_suena_la_bienvenida():
    assert _parado(0, 10) == []
    assert _parado(10, 300, sin_posicion=True) == []
    assert _parado(300, 325) == []                      # al volver cuenta de nuevo
    assert _parado(325, 345) == ["embarque"]


def test_del_menu_a_otro_aeropuerto_cercano_es_otro_vuelo():
    _parado(0, 40)
    _parado(40, 640, sin_posicion=True)                 # diez minutos eligiendo el vuelo
    assert _parado(640, 680, lat=20.0) == ["embarque"]


def _recien_llegado():
    cabina._detector.fase, cabina._detector.desde = "rodaje_llegada", 0.0
    cabina._vuelo.update(embarque=True, fase_desde=0.0)


def test_parado_tras_aterrizar_sin_otro_tramo_no_hay_bienvenida():
    _recien_llegado()
    assert "embarque" not in _parado(0, 900)
    assert cabina._detector.fase == "puerta"
    _parado(900, 910, sin_posicion=True)                # salió al menú y cargó otro vuelo ahí mismo
    assert _parado(910, 950) == ["embarque"]


def test_en_la_escala_si_hay_bienvenida_al_tramo_siguiente():
    _recien_llegado()
    assert "embarque" in _parado(0, 1800, DOS_TRAMOS)
