# Perfiles de piloto (Etapa F, empezada) y el selector de la entrada.
import json
import time

import pytest

from server import despacho, perfiles


def test_sin_archivo_crea_un_perfil_con_lo_que_habia():
    est = despacho.estado_vacio()
    est["aerolinea"] = "avianca"
    d = perfiles.migrar(est, "2026-12-17")
    p = perfiles.activo(d)
    assert p["nombre"] == "Piloto" and p["aerolinea"] == "avianca"
    assert p["empleos"][0]["desde"] == "2026-12-17"


def test_crear_elegir_y_el_despacho_va_con_cada_perfil():
    d = perfiles.migrar(None, "h")
    d, pid = perfiles.crear(d, "Esteban", "h")
    viaje_de_camilo = dict(despacho.estado_vacio(), posicion="SKBO")
    d, est = perfiles.elegir(d, pid, viaje_de_camilo, despacho.estado_vacio)
    assert d["activo"] == pid and est["posicion"] is None          # Esteban arranca de cero
    d, est = perfiles.elegir(d, "p1", dict(est, posicion="SKRG"), despacho.estado_vacio)
    assert est["posicion"] == "SKBO"                                # vuelve lo de Camilo
    assert perfiles.buscar(d, pid)["despacho"]["posicion"] == "SKRG"


def test_reglas_de_nombres_y_borrado():
    d = perfiles.migrar(None, "h")
    with pytest.raises(perfiles.PerfilError):
        perfiles.crear(d, "   ", "h")
    with pytest.raises(perfiles.PerfilError):
        perfiles.crear(d, "piloto", "h")                            # repetido
    with pytest.raises(perfiles.PerfilError):
        perfiles.borrar(d, "p1")                                    # el activo no
    d, pid = perfiles.crear(d, "Otro", "h")
    assert len(perfiles.borrar(d, pid)["perfiles"]) == 1


def test_contratado_solo_vuela_para_su_aerolinea_hasta_renunciar():
    d = perfiles.contratar_si_libre(perfiles.migrar(None, "h"), "satena", "Satena", "h")
    with pytest.raises(perfiles.PerfilError):
        perfiles.contratar_si_libre(d, "avianca", "Avianca", "h")
    d = perfiles.renunciar(d, "h2")
    assert perfiles.activo(d)["empleos"][0]["hasta"] == "h2"
    assert perfiles.activo(perfiles.contratar_si_libre(d, "avianca", "Avianca", "h3"))["aerolinea"] == "avianca"


def test_vuelos_viejos_sin_perfil_son_del_primero():
    assert perfiles.es_del_perfil({"vuelo": "x"}, "p1", "p1")
    assert not perfiles.es_del_perfil({"vuelo": "x"}, "p2", "p1")
    assert perfiles.es_del_perfil({"perfil": "p2"}, "p2", "p1")


def test_la_foto_no_sale_de_su_carpeta(tmp_path, monkeypatch):
    monkeypatch.setattr(perfiles, "AVATARES_DIR", str(tmp_path))
    (tmp_path / "e.jpg").write_bytes(b"x")
    assert perfiles.ruta_avatar({"avatar": "e.jpg"})
    assert perfiles.ruta_avatar({"avatar": "../e.jpg"}) is None
    assert perfiles.ruta_avatar({"avatar": "no.jpg"}) is None


def test_rutas_del_selector(cliente):
    d = cliente.get("/api/perfiles").get_json()
    assert d["ok"] and [p["nombre"] for p in d["perfiles"]] == ["Piloto"]
    d = cliente.post("/api/perfiles/crear", json={"nombre": "Esteban"}).get_json()
    pid = d["perfiles"][-1]["id"]
    d = cliente.post("/api/perfiles/elegir", json={"id": pid}).get_json()
    assert d["ok"] and d["activo"] == pid
    assert cliente.get("/api/perfiles/avatar/" + pid).status_code == 404     # sin foto
    assert not cliente.post("/api/perfiles/elegir", json={"id": "nada"}).get_json()["ok"]
    assert json.load(open(perfiles.PERFILES_FILE, encoding="utf-8"))["activo"] == pid


def test_hoja_de_servicio_por_piloto():
    from server import servicio
    vuelos = [{"despacho": {"vuelo": "A1"}, "end_time": 1},                 # de antes: del primero
              {"despacho": {"vuelo": "A2", "perfil": "p2"}, "end_time": 2}]
    assert servicio.hoja(vuelos, perfil="p1", primero="p1")["totales"]["vuelos"] == 1
    assert servicio.hoja(vuelos, perfil="p2", primero="p1")["ultimos"][0]["vuelo"] == "A2"


def test_api_renombrar_borrar_y_renunciar(cliente):
    assert cliente.post("/api/perfiles/crear", json={"nombre": "Esteban"}).get_json()["ok"]
    r = cliente.post("/api/perfiles/renombrar", json={"id": "p2", "nombre": "Esteban M"}).get_json()
    assert [p["nombre"] for p in r["perfiles"]] == ["Piloto", "Esteban M"]
    r = cliente.post("/api/perfiles/renunciar").get_json()
    assert r["ok"] is False and "no trabaja" in r["motivo"]
    assert cliente.post("/api/perfiles/borrar", json={"id": "p1"}).get_json()["ok"] is False
    r = cliente.post("/api/perfiles/borrar", json={"id": "p2"}).get_json()
    assert r["ok"] and len(r["perfiles"]) == 1
    assert cliente.get("/api/servicio").get_json()["piloto"] == "Piloto"


# ---------------------------------------------------------------------------
# Carrera (Etapa G)
# ---------------------------------------------------------------------------
import random  # noqa: E402

from server import carrera  # noqa: E402

BUENO = {"horas": 30, "vuelos": 20, "puntualidad_pct": 90, "fpm": 200, "estrellas": 4.2, "en_empresa": 5}


class _Siempre(random.Random):
    def random(self):
        return 0.0


def _contratado(slug="satena"):
    return perfiles.contratar_si_libre(perfiles.migrar(None, "2026-12-01"), slug, slug.title(), "2026-12-01")


def test_oferta_de_mas_nivel_solo_de_la_flota_y_una_por_dia():
    d, o = carrera.al_dia(_contratado(), BUENO, ["satena", "latam", "jetsmart", "copa_no_existe"], "2026-12-17", _Siempre(1))
    assert o["aerolinea"] == "latam" and o["vence"] == "2026-12-20"      # completo antes que bajo costo
    d2, o2 = carrera.al_dia(d, BUENO, ["latam", "jetsmart"], "2026-12-17", _Siempre(1))
    assert o2 is None                                                    # ya se revisó hoy
    d3, _ = carrera.al_dia(d2, BUENO, [], "2026-12-21", _Siempre(1))
    assert perfiles.activo(d3)["ofertas"] == []                          # venció


def test_sin_requisitos_ni_antiguedad_no_hay_oferta():
    flojo = dict(BUENO, horas=2, vuelos=2, puntualidad_pct=50)
    assert carrera.al_dia(_contratado(), flojo, ["latam", "jetsmart"], "2026-12-17", _Siempre(1))[1] is None
    nuevo = dict(BUENO, en_empresa=1)
    assert carrera.al_dia(_contratado(), nuevo, ["latam"], "2026-12-17", _Siempre(1))[1] is None
    # Sin aerolínea tampoco: elige la que quiera al pedir un viaje
    assert carrera.al_dia(perfiles.migrar(None, "h"), BUENO, ["latam"], "2026-12-17", _Siempre(1))[1] is None


def test_aceptar_cambia_de_aerolinea_y_cierra_el_empleo():
    d, o = carrera.al_dia(_contratado(), BUENO, ["latam"], "2026-12-17", _Siempre(1))
    d, _ = carrera.aceptar(d, o["id"], "2026-12-18")
    p = perfiles.activo(d)
    assert p["aerolinea"] == "latam" and p["ofertas"] == []
    assert [(e["aerolinea"], e["hasta"]) for e in p["empleos"]] == [("satena", "2026-12-18"), ("latam", None)]
    with pytest.raises(perfiles.PerfilError):
        carrera.rechazar(d, o["id"])


def test_resumen_muestra_lo_que_pide_el_siguiente_nivel():
    r = carrera.resumen(_contratado(), dict(BUENO, horas=3))
    assert r["nivel"] == "Regional" and r["siguiente"] == "Bajo costo"
    horas = next(f for f in r["requisitos"] if f["clave"] == "horas")
    assert horas["ok"] is False and horas["tiene"] == 3


def test_api_carrera_aceptar_cancela_el_viaje_de_la_anterior(cliente):
    # Con la fecha de hoy: la API mira el calendario de verdad y una oferta fija vencía a los 3 días
    d, o = carrera.al_dia(_contratado(), BUENO, ["latam"], time.strftime("%Y-%m-%d"), _Siempre(1))
    perfiles.guardar(d)
    despacho.guardar(dict(despacho.estado_vacio(), viaje={"aerolinea": "satena", "tramos": []}))
    r = cliente.get("/api/carrera").get_json()
    assert r["ok"] and r["carrera"]["ofertas"][0]["id"] == o["id"]
    r = cliente.post("/api/carrera/aceptar", json={"id": o["id"]}).get_json()
    assert r["ok"] and r["perfiles"][0]["aerolinea"] == "latam"
    assert despacho.cargar()["viaje"] is None
    assert cliente.post("/api/carrera/rechazar", json={"id": "x"}).get_json()["ok"] is False


def test_reputacion_por_aerolinea():
    bueno = {"despacho": {"aerolinea": "satena", "aerolinea_nombre": "Satena", "a_tiempo": True, "perfil": "p1"},
             "cabina": {"estrellas": 5}, "landing_fpm": -150}
    malo = {"despacho": {"aerolinea": "latam", "aerolinea_nombre": "LATAM", "a_tiempo": False},
            "cabina": {"estrellas": 1}, "landing_fpm": -700}
    assert carrera.nota_vuelo(bueno) == 100 and carrera.nota_vuelo(malo) < 5
    hist = [dict(bueno, end_time=i) for i in range(4)] + [dict(malo, end_time=9)]
    rep = carrera.reputacion(hist, "p1", "p1")          # el malo no tiene perfil: es del primero
    assert rep["satena"]["valor"] > 75 and rep["satena"]["vuelos"] == 4
    assert rep["latam"]["valor"] < 50
    assert carrera.reputacion(hist, "p2", "p1") == {}
    # Con mala reputación en la actual no llegan ofertas
    nums = dict(BUENO, reputacion=30)
    assert carrera.al_dia(_contratado(), nums, ["latam"], "2026-12-17", _Siempre(1))[1] is None
    r = carrera.resumen(_contratado(), dict(BUENO, reputacion=80), rep)
    assert r["reputaciones"][0]["slug"] == "satena" and r["reputaciones"][0]["palabra"] in ("Muy buena", "Excelente")


# ---- Cancelar el viaje que contrató al piloto (2026-12-17) ----

def test_cancelar_sin_volar_deshace_el_contrato_del_viaje():
    datos = perfiles.contratar_si_libre(perfiles.migrar({}, "2026-12-01"), "avianca", "Avianca", "2026-12-17")
    libre = perfiles.soltar_si_no_volo(datos, 0)
    p = perfiles.activo(libre)
    assert p["aerolinea"] is None and not [e for e in p["empleos"] if e["hasta"] is None]
    # con un tramo volado, sigue contratado
    assert perfiles.activo(perfiles.soltar_si_no_volo(datos, 1))["aerolinea"] == "avianca"


def test_cancelar_no_deshace_una_oferta_aceptada():
    datos = perfiles.contratar_si_libre(perfiles.migrar({}, "2026-12-01"), "satena", "Satena", "2026-12-01")
    datos = perfiles.renunciar(datos, "2026-12-10")
    datos = perfiles._copia(datos)
    p = perfiles.activo(datos)
    perfiles._contratar(p, "avianca", "Avianca", "2026-12-17")
    p["empleos"][-1]["oferta"] = True
    assert perfiles.activo(perfiles.soltar_si_no_volo(datos, 0))["aerolinea"] == "avianca"



def test_borrar_empleo_anterior():
    d = {"activo": "a", "perfiles": [{"id": "a", "nombre": "Juan", "aerolinea": "latam",
         "empleos": [{"aerolinea": "avianca", "desde": "2026-12-01", "hasta": "2026-12-05"},
                     {"aerolinea": "latam", "desde": "2026-12-05", "hasta": None}]}]}
    with pytest.raises(perfiles.PerfilError):
        perfiles.borrar_empleo(d, 1)                 # el actual no: para eso está Renunciar
    with pytest.raises(perfiles.PerfilError):
        perfiles.borrar_empleo(d, 7)
    n = perfiles.borrar_empleo(d, 0)
    assert [e["aerolinea"] for e in n["perfiles"][0]["empleos"]] == ["latam"]
    assert len(d["perfiles"][0]["empleos"]) == 2     # no toca el original
