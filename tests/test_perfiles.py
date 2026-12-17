# Perfiles de piloto (Etapa F, empezada) y el selector de la entrada.
import json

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
