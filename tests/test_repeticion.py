"""Pruebas de Fase 5 / IDEA 1: grabación liviana y reproducción de vuelos (server/repeticion.py)."""
import json
import math
import os

import pytest

import app as appmod
from server import core, flight_store, repeticion
from volar import cerrar_y_abrir, guion, jornada, volar


def _muestra_base(**extra):
    d = {
        "connected": True, "sin_posicion": False,
        "lat": 6.16, "lon": -75.42, "alt": 35000.0, "alt_real": 35000.0, "agl": 28000.0,
        "heading": 359.0, "pitch": 2.0, "bank": 0.0, "gs": 450.0, "ias": 280.0, "vs": 0.0,
        "g_force": 1.0, "on_ground": False, "flaps": 0.0, "frenos_aire": 0.0, "gear_pct": 0.0,
        "motores": 1.0, "aleron": 0.0, "peso_rel": 0.7,
        "lights": {"landing": False, "taxi": False, "beacon": True, "strobe": True, "nav": True},
        "cinturones": False, "local_time": 43200.0, "zulu_time": 61200.0, "zulu_dia": 360,
        "zulu_anio": 2026, "wind_kt": 20.0, "wind_dir": 180.0, "visibility_m": 25000.0,
        "en_nube": False, "precip": 0.0, "temp_c": -45.0, "pausado": False, "sim_rate": 1.0,
        "aircraft": "Boeing 787-8 Avianca", "ac_icao": "B788",
    }
    d.update(extra)
    return d


def test_camino_corto_en_rumbo_359_a_1():
    assert abs(repeticion.interpolar_angulo(359.0, 1.0, 0.5) - 0.0) < 1e-6
    assert abs(repeticion.interpolar_angulo(1.0, 359.0, 0.5) - 0.0) < 1e-6
    assert abs(repeticion.interpolar_angulo(350.0, 10.0, 0.25) - 355.0) < 1e-6


def test_grabador_compara_contra_ultimo_valor_guardado_y_no_pierde_cambios_lentos(tmp_path):
    g = repeticion.Grabador(carpeta=str(tmp_path))
    # Cambio lento de 0,15° por paso en aproximación: debe grabar al acumular >= 0,5°
    g.muestrear(_muestra_base(agl=2000.0, heading=100.0), ahora=1000.0)
    assert len(g.cuadros) == 1
    assert not g.muestrear(_muestra_base(agl=2000.0, heading=100.15), ahora=1000.2)
    assert not g.muestrear(_muestra_base(agl=2000.0, heading=100.30), ahora=1000.4)
    assert g.muestrear(_muestra_base(agl=2000.0, heading=100.55), ahora=1000.6)
    assert len(g.cuadros) == 2


def test_vuelo_de_una_hora_comprimido_pesa_mucho_menos_de_5_mb(tmp_path):
    g = repeticion.Grabador(carpeta=str(tmp_path))
    # 1 hora simulada: 5 min despegue/subida + 45 min crucero + 10 min aproximación/aterrizaje
    t0 = 10000.0
    for s in range(0, 3600):
        en_tierra = s < 30 or s >= 3540
        if s < 300:
            agl = 0.0 if s < 30 else (s - 30) * 100.0
            vs = 0.0 if s < 30 else 2200.0
        elif s < 3000:
            agl = 27000.0 + math.sin(s * 0.01) * 2.0
            vs = 0.0
        else:
            agl = 0.0 if s >= 3540 else max(0.0, 27000.0 * (1.0 - (s - 3000) / 540.0))
            vs = 0.0 if s >= 3540 else -1500.0
        g.muestrear(_muestra_base(
            lat=4.70 + s * 0.0012, lon=-74.14 - s * 0.0004,
            alt=7000.0 + agl, alt_real=7000.0 + agl, agl=agl, vs=vs,
            on_ground=en_tierra, flaps=0.35 if agl < 3000 else 0.0,
            gear_pct=1.0 if (en_tierra or (s > 3300 and agl < 2500)) else 0.0,
            heading=(335.0 + math.sin(s * 0.005) * 4.0) % 360,
        ), ahora=t0 + s, contexto={"origen_icao": "SKBO", "destino_icao": "SKRG", "aircraft": "B788"})
    res = g.guardar(id_rep="vuelo_1h")
    assert res["ok"] is True
    # Meta del plan: < 5 MB por hora; con delta + crucero 3 s + gzip queda en decenas de KB
    assert res["tamano_bytes"] < 5 * 1024 * 1024
    assert res["tamano_kb"] < 500.0
    assert g.t_despegue == 30.0
    assert g.t_aterrizaje == 3540.0

    # Solo aterrizaje recorta alrededor del toque y conserva tamaño diminuto
    res_at = g.guardar(id_rep="vuelo_1h", solo_aterrizaje=True)
    assert res_at["ok"] is True
    assert res_at["duracion"] <= 215.0
    assert res_at["tamano_kb"] < res["tamano_kb"]


def test_reproductor_interpola_suave_y_salta_a_despegue_y_aterrizaje(tmp_path):
    g = repeticion.Grabador(carpeta=str(tmp_path))
    g.muestrear(_muestra_base(on_ground=True, agl=0.0, heading=359.0, flaps=0.0, lat=6.0), ahora=0.0)
    g.muestrear(_muestra_base(on_ground=False, agl=100.0, heading=1.0, flaps=0.5, lat=6.1), ahora=10.0)
    g.muestrear(_muestra_base(on_ground=False, agl=2000.0, heading=10.0, flaps=0.0, lat=6.2), ahora=200.0)
    g.muestrear(_muestra_base(on_ground=True, agl=0.0, heading=10.0, flaps=1.0, lat=6.3), ahora=300.0)
    res = g.guardar(id_rep="test_interp")
    rep = repeticion.Reproductor()
    assert rep.cargar_archivo(res["archivo"], ahora=500.0)["ok"] is True

    # A mitad del primer tramo (t=5 s): rumbo en 0° (no 180°), lat=6.05, flaps sigue discreto de f0 (0.0)
    rep.controlar("ir", 5.0, ahora=500.0)
    e = rep.estado(ahora=500.0)
    assert abs(e["heading"] - 0.0) < 0.01
    assert abs(e["lat"] - 6.05) < 0.001
    assert e["flaps"] == 0.0

    # Ir al aterrizaje = 2 min antes del toque (300 - 120 = 180 s)
    rep.controlar("aterrizaje", ahora=500.0)
    assert abs(rep.info(ahora=500.0)["t"] - 180.0) < 0.5

    # Velocidad x4 avanza 4 s por cada 1 s real
    rep.controlar("vel", 4, ahora=500.0)
    e2 = rep.estado(ahora=501.0)
    assert abs(e2["repeticion_info"]["t"] - 184.0) < 0.2


def test_http_repeticion_aisla_simulador_y_alimenta_cabina_y_mapa(cliente):
    try:
        r = cliente.post("/api/repeticion/iniciar", json={"id": "muestra"})
        assert r.status_code == 200 and r.get_json()["ok"] is True

        # Mapa y cabina 3D reciben datos completos de la repetición
        st = cliente.get("/api/state").get_json()
        assert st["repeticion"] is True and st["connected"] is True
        assert st["repeticion_info"]["id"] == "muestra_skrg"

        vn = cliente.get("/api/ventanilla?cabina=1").get_json()
        assert vn["hay"] is True and vn["cabina"]["se_puede"] is True
        assert vn["repeticion"]["activo"] is True

        # En repetición NUNCA se mandan órdenes al simulador ni al piloto automático
        assert cliente.post("/api/cmd?ev=STROBES_TOGGLE").get_json()["ok"] is False
        assert cliente.post("/api/teleport?lat=6&lon=-75").get_json()["ok"] is False
        assert cliente.post("/api/gear").get_json()["ok"] is False
        assert cliente.post("/api/piloto", json={"prender": True, "puntos": []}).status_code == 409

        # Anuncios grabados llegan sin llamar a la IA al avanzar el tiempo
        cliente.post("/api/repeticion/control", json={"accion": "ir", "valor": 20})
        cab = cliente.get("/api/cabina").get_json()
        assert cab["repeticion"] is True and len(cab["anuncios"]) == 1
    finally:
        cliente.post("/api/repeticion/control", json={"accion": "salir"})
        assert repeticion.reproductor.activo is False


# ---------------------------------------------------------------------------
# Revisión del 2026-12-30: los vuelos se pegaban, se perdían, y la repetición tocaba el avión
# ---------------------------------------------------------------------------
def _guardados():
    if repeticion.grabador.hilo:
        repeticion.grabador.hilo.join(20)
    return sorted((r["titulo"], round(r["duracion"])) for r in repeticion.listar(repeticion.grabador.carpeta))


def _curso():
    return os.path.join(repeticion.grabador.carpeta, "_en_curso.jsonl")


@pytest.mark.usefixtures("nav_colombia")
def test_dos_vuelos_seguidos_quedan_en_dos_repeticiones_con_su_nombre(monkeypatch, reloj):
    jornada("SKRG", "SKBO", "SKCL")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    assert [t for t, _ in _guardados()] == ["SKRG → SKBO"], "se guarda solo al terminar"
    assert not os.path.exists(_curso()), "el respaldo no sigue creciendo"
    primero = _guardados()[0]
    volar(monkeypatch, reloj, guion("SKBO", "SKCL"))
    assert [t for t, _ in _guardados()] == ["SKBO → SKCL", "SKRG → SKBO"] and primero in _guardados()
    g = repeticion.grabador
    assert abs(g.cuadros[0]["lat"] - 4.7016) < 0.05, "el segundo empieza donde salió el segundo"
    assert g.cuadros[0]["t"] == 0 and g.eventos == [], "los anuncios del primero no pasan al segundo"


@pytest.mark.usefixtures("nav_colombia")
def test_guardar_a_mano_el_que_se_guardo_solo_no_lo_deja_dos_veces(monkeypatch, reloj):
    jornada("SKRG", "SKBO")
    volar(monkeypatch, reloj, guion("SKRG", "SKBO"))
    assert repeticion.grabador.guardar()["ok"] and len(_guardados()) == 1
    assert not repeticion.listar(repeticion.grabador.carpeta)[0]["auto"], "el que guarda el piloto no se borra solo"


@pytest.mark.usefixtures("nav_colombia")
def test_si_la_app_se_cierra_en_el_aire_sigue_grabando_el_mismo_vuelo(monkeypatch, reloj):
    jornada("SKRG", "SKBO")
    pasos = guion("SKRG", "SKBO")
    volar(monkeypatch, reloj, pasos[:50])
    antes = len(repeticion.grabador.cuadros)
    assert antes > 5 and os.path.exists(_curso())
    cerrar_y_abrir()
    core.state["elapsed_min"] = 0
    flight_store.ciclo["n"] = 0
    monkeypatch.setattr(repeticion, "grabador", repeticion.Grabador())
    assert repeticion.grabador.retomar() == [] and repeticion.grabador.t_despegue is not None
    volar(monkeypatch, reloj, pasos[50:])
    assert [t for t, _ in _guardados()] == ["SKRG → SKBO"], "un solo vuelo, entero"
    g = repeticion.grabador
    assert abs(g.cuadros[0]["lat"] - 6.1645) < 0.05 and abs(g.ultimo_val["lat"] - 4.7016) < 0.05
    ts = [q["t"] for q in g.cuadros]
    assert ts == sorted(ts)


def test_un_respaldo_de_antes_se_separa_y_solo_se_rescata_el_vuelo_completo(tmp_path):
    carpeta = tmp_path / "viejas"
    carpeta.mkdir()

    def vuelo(lat, completo):
        l = [{"lat": lat, "lon": -75.0, "alt": 7000.0, "on_ground": True, "t": 0.0, "kf": 1}, {"on_ground": False, "t": 10.0}]
        l += [{"lat": round(lat + i * .01, 4), "alt": 9000.0, "t": 10.0 + i} for i in range(1, 100)]
        return l + ([{"on_ground": True, "t": 120.0}] if completo else [])
    curso = carpeta / "_en_curso.jsonl"
    texto = "\n".join(json.dumps(q) for q in vuelo(1.0, False) + vuelo(6.0, True) + vuelo(3.0, False)) + '\n{"lat": 3.1, "t'
    curso.write_text(texto, encoding="utf-8")
    g = repeticion.Grabador(carpeta=str(carpeta))
    ids = g.retomar()
    assert len(ids) == 1 and not g.cuadros
    assert not curso.exists() and (carpeta / "_en_curso.viejo.jsonl").read_text(encoding="utf-8") == texto, "no se borra nada"
    assert repeticion.nombrar(ids[0], lambda la, lo: {"icao": "SK%d" % round(la), "name": "X", "lat": la, "lon": lo}, str(carpeta))
    assert repeticion.listar(str(carpeta))[0]["titulo"] == "SK6 → SK7"
    assert g.retomar() == [], "una sola vez"


def test_solo_quedan_los_ultimos_guardados_solos(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("autos")
    for i in range(8):
        (tmp_path / ("auto_%d_A.rep.json.gz" % (1000 + i))).write_bytes(b"x")
    (tmp_path / "rep_1_A.rep.json.gz").write_bytes(b"x")
    repeticion._podar_autos(str(tmp_path))
    quedan = sorted(os.listdir(tmp_path))
    assert len(quedan) == repeticion.AUTOS + 1 and "rep_1_A.rep.json.gz" in quedan and "auto_1007_A.rep.json.gz" in quedan


def test_la_muestra_no_escribe_en_el_respaldo_del_vuelo():
    repeticion.crear_aterrizaje_muestra()
    assert not os.path.exists(_curso())


def test_los_anuncios_no_se_gastan_al_pedirlos():
    rep = repeticion.Reproductor()
    rep.cargar(repeticion.crear_aterrizaje_muestra(), ahora=0.0)
    rep.controlar("ir", 16, ahora=0.0)
    ult, an = rep.anuncios_desde(999999999, ahora=0.0)      # la pantalla de pasajeros, que no los quiere
    assert an == [] and ult == repeticion.PRIMER_ANUNCIO
    ult, an = rep.anuncios_desde(0, ahora=0.0)
    assert len(an) == 1 and an[0]["id"] == ult
    assert rep.anuncios_desde(ult, ahora=0.0)[1] == [], "a quien ya lo tiene no se le repite"
    assert len(rep.anuncios_desde(0, ahora=0.0)[1]) == 1, "otra pantalla lo recibe igual"
    rep.controlar("ir", 170, ahora=0.0)
    assert [a["texto"][:10] for a in rep.anuncios_desde(0, ahora=0.0)[1]] == ["Bienvenido"], "al saltar no se dice todo lo de en medio"


def test_la_repeticion_trae_el_combustible_la_distancia_y_el_tiempo_del_vuelo_grabado():
    rep = repeticion.Reproductor()
    rep.cargar(repeticion.crear_aterrizaje_muestra(), ahora=0.0)
    rep.controlar("ir", 60, ahora=0.0)
    e = rep.estado(ahora=0.0)
    assert 1500 < e["fuel_gal"] < 1540 and abs(e["elapsed_min"] - 39) < 0.3 and e["distance_nm"] > 121
    # Una de antes no los trae: tiempo y distancia salen de ella, y el combustible no se inventa
    viejo = repeticion.crear_aterrizaje_muestra()
    for q in viejo["cuadros"]:
        for k in ("fuel_gal", "fuel_capacity", "endurance_min", "elapsed_min", "distance_nm"):
            q.pop(k, None)
    rep.cargar(viejo, ahora=0.0)
    rep.controlar("ir", 145, ahora=0.0)
    e = rep.estado(ahora=0.0)
    assert e["fuel_gal"] is None and abs(e["elapsed_min"] - 145 / 60) < 0.01 and 8 < e["distance_nm"] < 9.5


def test_el_rastro_del_mapa_llega_solo_hasta_donde_va():
    rep = repeticion.Reproductor()
    rep.cargar(repeticion.crear_aterrizaje_muestra(), ahora=0.0)
    rep.controlar("pausa", ahora=0.0)
    rep.controlar("ir", 60, ahora=0.0)
    ruta = rep.datos_vista()[3]
    assert ruta and ruta[-1][0] <= rep.estado(ahora=0.0)["lat"] + 1e-6


@pytest.fixture
def mirando(cliente):
    assert cliente.post("/api/repeticion/iniciar", json={"id": "muestra"}).get_json()["ok"]
    yield cliente
    repeticion.reproductor.detener()


def test_mirando_una_repeticion_no_se_toca_ni_el_avion_ni_el_viaje(mirando, monkeypatch):
    monkeypatch.setattr(appmod, "_orden_al_avion", lambda *a: pytest.fail("le dio una orden al avión de verdad"))
    monkeypatch.setattr(appmod.copiloto, "preguntar_ia", lambda *a: pytest.fail("llamó a la IA"))
    r = mirando.post("/api/copiloto", json={"texto": "baja a 5000 pies"}).get_json()
    assert "repetición" in r["texto"]
    for ruta in ("/api/despacho/cargar", "/api/despacho/cancelar", "/api/cabina/embarcar", "/api/carrera/aceptar",
                 "/api/jornada/cargar", "/api/set_time?h=1&m=1"):
        r = mirando.post(ruta, json={})
        assert r.status_code == 409 and r.get_json()["motivo"] == appmod.REP_AVISO, ruta


class _Seguidor:
    def soltar(self):
        pytest.fail("le soltó el piloto automático al avión de verdad")


def test_volando_no_se_abre_una_repeticion_ni_se_suelta_el_piloto(cliente, monkeypatch):
    monkeypatch.setitem(appmod._piloto, "s", _Seguidor())
    core.state.update(connected=True, sin_posicion=False, on_ground=False)
    r = cliente.post("/api/repeticion/iniciar", json={"id": "muestra"})
    assert r.status_code == 409 and not repeticion.reproductor.activo
    core.state["on_ground"] = True                          # en tierra sí, y el piloto armado sigue armado
    assert cliente.post("/api/repeticion/iniciar", json={"id": "no-existe"}).get_json()["ok"] is False
    assert cliente.post("/api/repeticion/iniciar", json={"id": "muestra"}).get_json()["ok"] is True
    core.state["on_ground"] = False
    appmod._grabar_repeticion()
    assert not repeticion.reproductor.activo, "despegó: el mapa vuelve al avión de verdad"


# ---------------------------------------------------------------------------
# El botón de rebobinar (2027-01-02)
# ---------------------------------------------------------------------------
def test_rebobinar_abre_el_vuelo_de_ahora_y_si_no_el_ultimo_guardado(cliente, monkeypatch, tmp_path):
    g = repeticion.Grabador(carpeta=str(tmp_path))
    monkeypatch.setattr(repeticion, "grabador", g)
    monkeypatch.setattr(repeticion, "CARPETA", str(tmp_path))
    r = cliente.post("/api/repeticion/iniciar", json={"id": "ultimo"}).get_json()
    assert not r["ok"] and "ningún vuelo" in r["error"]
    try:
        g.muestrear(_muestra_base(on_ground=True, agl=0.0, lat=6.0), ahora=0.0)
        assert g.actual() is None, "en tierra todavía no hay vuelo que ver"
        g.muestrear(_muestra_base(on_ground=False, agl=500.0, lat=6.1), ahora=10.0)
        g.muestrear(_muestra_base(on_ground=False, agl=500.0, lat=6.2), ahora=200.0)
        g.muestrear(_muestra_base(on_ground=True, agl=0.0, lat=6.3, heading=10.0), ahora=300.0)
        i = cliente.post("/api/repeticion/iniciar", json={"id": "ultimo"}).get_json()["info"]
        assert i["id"] == "actual" and i["sitio_aterrizaje"] == [6.3, pytest.approx(i["sitio_aterrizaje"][1]), 10.0]
        assert i["sitio_despegue"] is not None
        g.guardar(id_rep="el_guardado")
        monkeypatch.setattr(repeticion, "grabador", repeticion.Grabador(carpeta=str(tmp_path)))
        assert cliente.post("/api/repeticion/iniciar", json={"id": "ultimo"}).get_json()["info"]["id"] == "el_guardado"
    finally:
        repeticion.reproductor.detener()


def test_la_camara_lenta_va_a_un_cuarto():
    rep = repeticion.Reproductor()
    rep.cargar(repeticion.crear_aterrizaje_muestra(), ahora=0.0)
    rep.controlar("vel", 0.25, ahora=0.0)
    for s in range(1, 9):
        rep.estado(ahora=float(s))
    e = rep.estado(ahora=8.0)
    assert e["sim_rate"] == 0.25 and abs(e["repeticion_info"]["t"] - 2.0) < 0.01
