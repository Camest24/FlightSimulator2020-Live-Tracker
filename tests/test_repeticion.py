"""Pruebas de Fase 5 / IDEA 1: grabación liviana y reproducción de vuelos (server/repeticion.py)."""
import math

import app as appmod
from server import repeticion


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
        assert cab["repeticion"] is True
    finally:
        cliente.post("/api/repeticion/control", json={"accion": "salir"})
        assert repeticion.reproductor.activo is False
