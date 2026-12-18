"""Fase 7 (corregida): Suite parametrizada determinista (540 casos + comparativa corto/largo)
de conexiones parciales, peso de ruta (SKBO hub vs SKRH/SKNQ terminal) y fatiga escalada."""
import math
import pytest

from server import pasajeros


# Escenarios operativos reales (hub largo/troncal vs terminal regional corto)
_ESCENARIOS_RUTA = (
    # Hub troncal largo (4-8 h, >= 1200 NM)
    {"clave": "skbo_largo", "origen": "Bogotá", "origen_icao": "SKBO", "destino": "Bogotá", "destino_icao": "SKBO",
     "nm": 1450.0, "dur": 260.0, "cat_esp": "hub_conexion", "diamond": True, "escala": 0.0},
    # Terminal regional corto: Riohacha (SKRH), 35 min, 110 NM, sin Diamond -> 0 conexiones
    {"clave": "skrh_corto", "origen": "Cartagena", "origen_icao": "SKCG", "destino": "Riohacha", "destino_icao": "SKRH",
     "nm": 110.0, "dur": 35.0, "cat_esp": "regional_terminal", "diamond": False, "escala": 0.0},
    # Terminal regional corto: Nuquí (SKNQ), 28 min, 95 NM, con Diamond -> solo excepción explícita
    {"clave": "sknq_corto", "origen": "Medellín", "origen_icao": "SKMD", "destino": "Nuquí", "destino_icao": "SKNQ",
     "nm": 95.0, "dur": 28.0, "cat_esp": "regional_terminal", "diamond": True, "escala": 35.0},
)


# 5 longitudes x 2 perfiles x 3 tonos x 3 fpm x 2 desvio x 3 escenarios(SKBO/SKRH/SKNQ) = 540 casos
def _generar_540_casos():
    casos = []
    idx = 0
    for n_tramos in (1, 2, 3, 4, 5):
        for perfil in ("carrera", "casual_hermano"):
            for tono in ("familiar", "broma_cabina", "crudo_controlado"):
                for fpm in (-90.0, -360.0, -920.0):
                    for hubo_desvio in (False, True):
                        for esc in _ESCENARIOS_RUTA:
                            idx += 1
                            casos.append(pytest.param(
                                idx, n_tramos, perfil, tono, fpm, hubo_desvio, esc,
                                id=f"c{idx:03d}_t{n_tramos}_{esc['clave']}_{perfil[:3]}_{tono[:3]}_{int(abs(fpm))}_{int(hubo_desvio)}",
                            ))
    return casos


CASOS_540 = _generar_540_casos()
assert len(CASOS_540) == 540


@pytest.mark.parametrize(
    "caso_id,n_tramos,perfil,tono,fpm,hubo_desvio,esc",
    CASOS_540,
)
def test_tramos_encadenados_540_casos(caso_id, n_tramos, perfil, tono, fpm, hubo_desvio, esc):
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=2000 + caso_id)
    p.modo = "comercial"
    p.perfil_vuelo = perfil
    p.tono_humor = tono
    p.tipo = "A320"
    p.asientos = {"1A": 6, "2B": 3, "4C": -5, "6D": 1, "9B": 10, "12F": -2}
    p.nombres = {
        "1A": "Camila Soto", "2B": "Andrés Mejía", "4C": "Óscar Gómez",
        "6D": "Valeria Cruz", "9B": "Mateo Ruiz", "12F": "Elena Ríos",
    }
    p.perfiles = {
        "1A": "ejecutivo", "2B": "turista", "4C": "nervioso",
        "6D": "chistoso", "9B": "frecuente", "12F": "durmiente",
    }

    if esc["diamond"]:
        p.decir("Soy pasajera Diamond en esta aerolínea.", "bien", "1A", clave="voz_saludo")
        p.decir("Recuerde que soy Diamond, capitán.", "bien", "1A", clave="voz_saludo")

    ctx_ruta = {
        "origen": esc["origen"], "origen_icao": esc["origen_icao"],
        "destino": esc["destino"], "destino_icao": esc["destino_icao"],
        "pais_destino": "CO", "nm": esc["nm"], "duracion_min": esc["dur"],
    }

    for i in range(1, n_tramos):
        if hubo_desvio:
            p.desvio = {
                "desvio": True,
                "destino_original": esc["destino_icao"],
                "destino_alterno": "SKRG",
                "nombre_alterno": "Rionegro",
            }
        comentario = p.iniciar_tramo_encadenado(
            t=float(i * 120),
            ctx=ctx_ruta,
            escala_min=esc["escala"],
            fpm_aterrizaje=fpm,
            turbulencia_max=1.2 if i % 2 == 0 else 0.0,
            demora_min=20 if hubo_desvio else 0,
            distancia_nm=esc["nm"],
            duracion_min=esc["dur"],
        )
        assert comentario is not None and comentario["texto"].strip()
        assert comentario["texto"][-1] in ".!?…"

        # Invariante de fatiga acotada y finita
        assert math.isfinite(p.nivel_fatiga)
        assert 0.0 <= p.nivel_fatiga <= 1.0

        # Invariante de conexión parcial realista (nunca 100% por defecto en cabina con >= 2 pax)
        assert 0.0 <= p.proporcion_conexion < 1.0
        if not hubo_desvio:
            assert p.categoria_ruta_previa == esc["cat_esp"]
            if esc["cat_esp"] == "regional_terminal" and not esc["diamond"]:
                assert p.proporcion_conexion == 0.0
                assert p.asientos_conexion == []
                assert "otra vez todos" not in comentario["texto"].lower()
            elif esc["cat_esp"] == "hub_conexion":
                assert 0.0 < p.proporcion_conexion < 1.0

        # Historial acotado y numero_tramo estrictamente creciente
        assert len(p.tramos_historial) <= pasajeros.TRAMOS_HISTORIAL_MAX
        nums = [tr["numero_tramo"] for tr in p.tramos_historial]
        assert nums == sorted(nums) and len(set(nums)) == len(nums)

    # Hechos confirmados preservados sin duplicados
    if esc["diamond"]:
        diamonds = [h for h in p.hechos_confirmados if h["tipo"] == "estatus" and h["valor"] == "Diamond"]
        assert len(diamonds) == 1

    # Resumen y snapshot exponen los campos de conexión parcial y fatiga
    res = p.resumen()
    assert res["numero_tramo"] == n_tramos
    assert res["tramo_encadenado"] == n_tramos - 1
    assert 0.0 <= res["nivel_fatiga"] <= 1.0
    assert 0.0 <= res["proporcion_conexion"] <= 1.0
    if n_tramos >= 2:
        assert res["resumen_tramo_anterior"] is not None
        assert res["categoria_ruta_previa"] in ("hub_conexion", "regional_terminal", "estandar")
    else:
        assert res["resumen_tramo_anterior"] is None

    # Respaldo local de voz sin Groq con puntuación limpia
    r_voz = p.anuncio_voz(
        "Buenas tardes cabina, seguimos avanzando",
        modo="local", fase="crucero", ctx=ctx_ruta, tono_humor=tono,
    )
    assert r_voz["reacciones"] and r_voz["reacciones"][0]["texto"][-1] in ".!?…"

    # Snapshot situacional incluye categoria_ruta_previa, proporcion_conexion y asientos_conexion
    snap = p.snapshot_situacional("crucero_largo", {"alt": 28000, "gs": 420, "vs": 0}, "crucero", ctx=ctx_ruta)
    assert snap["cabina"]["numero_tramo"] == n_tramos
    assert 0.0 <= snap["cabina"]["proporcion_conexion"] <= 1.0

    # Perfil casual_hermano mantiene afecta_reputacion=False
    assert p.calcular_resena()["afecta_reputacion"] is (perfil == "carrera")


def test_fatiga_vuelo_corto_vs_largo_y_clasificador_ruta():
    # Clasificación explícita SKBO vs SKRH vs SKNQ vs sin datos
    assert pasajeros.clasificar_ruta_escala("SKMD", "SKBO", distancia_nm=120, duracion_min=40)["categoria"] == "hub_conexion"
    assert pasajeros.clasificar_ruta_escala("SKCG", "SKRH", distancia_nm=110, duracion_min=35)["categoria"] == "regional_terminal"
    assert pasajeros.clasificar_ruta_escala("SKMD", "SKNQ", distancia_nm=95, duracion_min=30)["categoria"] == "regional_terminal"
    assert pasajeros.clasificar_ruta_escala("SKBO", "LEMD", distancia_nm=4300, duracion_min=480)["categoria"] == "hub_conexion"
    assert pasajeros.clasificar_ruta_escala(None, None)["categoria"] == "estandar"

    # Un salto corto de 35 min a SKRH acumula mucha menos fatiga que un vuelo largo de 6 h a SKBO
    p_corto = pasajeros.Pasajeros()
    p_corto.reiniciar(semilla=7)
    p_corto.modo = "comercial"
    p_corto.asientos = {"1A": 0, "2B": 0, "3C": 0, "4D": 0}
    p_corto.nombres = {"1A": "Ana A", "2B": "Luis B", "3C": "Eva C", "4D": "Leo D"}
    p_corto.perfiles = {"1A": "turista", "2B": "frecuente", "3C": "ejecutivo", "4D": "durmiente"}
    p_corto.iniciar_tramo_encadenado(
        t=100.0, ctx={"origen_icao": "SKCG", "destino_icao": "SKRH", "destino": "Riohacha"},
        distancia_nm=110.0, duracion_min=35.0,
    )

    p_largo = pasajeros.Pasajeros()
    p_largo.reiniciar(semilla=7)
    p_largo.modo = "comercial"
    p_largo.asientos = {"1A": 0, "2B": 0, "3C": 0, "4D": 0}
    p_largo.nombres = {"1A": "Ana A", "2B": "Luis B", "3C": "Eva C", "4D": "Leo D"}
    p_largo.perfiles = {"1A": "turista", "2B": "frecuente", "3C": "ejecutivo", "4D": "durmiente"}
    p_largo.iniciar_tramo_encadenado(
        t=100.0, ctx={"origen_icao": "LEMD", "destino_icao": "SKBO", "destino": "Bogotá"},
        distancia_nm=4300.0, duracion_min=360.0,
    )
    assert p_corto.nivel_fatiga < p_largo.nivel_fatiga
    assert p_corto.proporcion_conexion == 0.0
    assert 0.0 < p_largo.proporcion_conexion < 1.0


def test_clasificador_generalizado_aeropuertos_no_listados():
    """Verifica que la clasificación depende de metadatos reales (tipo, pista, país, distancia/duración)
    y funciona con aeropuertos nunca listados previamente en el código."""
    # 1. No existen listas hardcodeadas de ICAOs de decisión en pasajeros.py
    assert not hasattr(pasajeros, "HUBS_CONEXION_ICAO")
    assert not hasattr(pasajeros, "TERMINALES_REGIONALES_ICAO")

    # 2. Aeropuertos internacionales grandes nunca listados (KJFK, EGLL, SBGR, RJTT) -> hub_conexion por datos reales
    for icao in ("KJFK", "EGLL", "SBGR", "RJTT"):
        r = pasajeros.clasificar_ruta_escala("SKBO", icao, distancia_nm=100, duracion_min=30)
        assert r["categoria"] == "hub_conexion"

    # 3. Aeropuerto nacional regional no listado con pista corta (ej. SKBG Bucaramanga o pista corta sintética)
    r_pista_corta = pasajeros.clasificar_ruta_escala(
        aeropuerto_orig={"icao": "XX01", "tipo": "medium_airport", "pista_max_m": 2200, "pais": "CO"},
        aeropuerto_dest={"icao": "XX02", "tipo": "small_airport", "pista_max_m": 1150, "pais": "CO"},
        distancia_nm=85, duracion_min=28,
    )
    assert r_pista_corta["categoria"] == "regional_terminal"
    assert r_pista_corta["pista_max_m"] == 1150.0 and r_pista_corta["es_internacional"] is False

    # 4. Aeropuerto con pista larga (>= 2400 m) no listado -> hub_conexion aunque el salto sea corto
    r_pista_larga = pasajeros.clasificar_ruta_escala(
        aeropuerto_orig={"icao": "ZZ01", "tipo": "medium_airport", "pista_max_m": 2000, "pais": "PE"},
        aeropuerto_dest={"icao": "ZZ02", "tipo": "medium_airport", "pista_max_m": 2850, "pais": "PE"},
        distancia_nm=110, duracion_min=35,
    )
    assert r_pista_larga["categoria"] == "hub_conexion"

    # 5. Vuelo internacional corto entre dos países distintos -> hub_conexion por cruce internacional
    r_intl_corto = pasajeros.clasificar_ruta_escala(
        aeropuerto_orig={"icao": "AA01", "tipo": "medium_airport", "pista_max_m": 1800, "pais": "CO"},
        aeropuerto_dest={"icao": "BB01", "tipo": "medium_airport", "pista_max_m": 1800, "pais": "EC"},
        distancia_nm=95, duracion_min=32,
    )
    assert r_intl_corto["categoria"] == "hub_conexion" and r_intl_corto["es_internacional"] is True

    # 6. Degradación segura cuando faltan metadatos de pista (usa distancia/duración o estandar sin fallar)
    r_sin_pista_largo = pasajeros.clasificar_ruta_escala(
        aeropuerto_dest={"icao": "YY99", "pais": "CL"}, distancia_nm=420, duracion_min=95,
    )
    assert r_sin_pista_largo["categoria"] == "hub_conexion"
    r_sin_datos = pasajeros.clasificar_ruta_escala(aeropuerto_dest={"icao": "YY98"})
    assert r_sin_datos["categoria"] == "estandar" and r_sin_datos["pista_max_m"] is None
