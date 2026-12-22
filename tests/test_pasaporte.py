"""Pasaporte (server/pasaporte.py y /api/pasaporte): sellos sacados del historial."""
import time

import pytest

from server import carrera, flight_store, navdata, pasaporte

APS = {i: {"icao": i, "city": c, "pais": p, "continente": k, "lat": 1.0, "lon": 2.0} for i, c, p, k in (
    ("SKBO", "Bogota", "CO", "SA"), ("SKRG", "Rionegro", "CO", "SA"), ("SKMD", "Medellín", "CO", "SA"),
    ("LFPG", "Paris (Roissy-en-France, Val-d'Oise)", "FR", "EU"))}


def _v(a="SKRG", b="SKBO", fpm=-200, t=1000, **mas):
    return dict({"id": t, "from_icao": a, "to_icao": b, "landing_fpm": fpm, "end_time": t}, **mas)


def _armar(*vuelos, perfil="p1", ahora=None):
    return pasaporte.armar(list(vuelos), perfil, "p1", APS.get, ahora)


def test_un_sello_por_aeropuerto_con_la_primera_fecha_y_el_mejor_toque():
    d = _armar(_v(t=2000, fpm=-90), _v(t=1000, fpm=-300), _v(b="LFPG", t=3000))
    assert [s["icao"] for s in d["sellos"]] == ["LFPG", "SKBO"]
    s = d["sellos"][1]
    assert (s["veces"], s["primera"], s["mejor_fpm"], s["ciudad"]) == (2, 1000, -90, "Bogotá")
    assert d["sellos"][0]["ciudad"] == "París" and (d["paises"], d["continentes"]) == (2, 2)


@pytest.mark.parametrize("v", [
    _v(b=None), _v(a="SKBO"), _v(fpm=None), _v(duplicado=True), _v(perfil_vuelo="casual_hermano"),
    _v(a="SKMD", b="SKRG"), _v(a="SKRG", b="SKMD"), _v(despacho={"perfil": "p2"}), _v(copiloto={"perfil": "p2"})])
def test_lo_que_no_cuenta(v):
    assert _armar(v)["sellos"] == []


def test_la_ruta_del_hermano_cuenta_si_era_un_viaje_del_despacho():
    assert len(_armar(_v(a="SKMD", b="SKRG", despacho={"perfil": "p1"}))["sellos"]) == 1


def test_cada_piloto_el_suyo():
    v = _v(despacho={"perfil": "p2"})
    assert _armar(v, _v(b="LFPG"), perfil="p2")["sellos"][0]["icao"] == "SKBO"


def test_aterrizaje_duro_suma_pero_queda_marcado_hasta_aterrizar_bien():
    d = _armar(_v(fpm=-3000))
    assert d["sellos"][0]["duro"] and d["paises"] == 1
    assert not _armar(_v(fpm=-3000), _v(t=2000, fpm=-150))["sellos"][0]["duro"]


def test_el_golpe_se_paga_en_la_reputacion():
    n = [carrera.nota_vuelo({"landing_fpm": -f, "despacho": {}}) for f in (200, 700, 1200, 3000)]
    assert n == sorted(n, reverse=True) and len(set(n)) == 4


def test_aeropuerto_desconocido_e_historial_vacio():
    d = _armar(_v(b="ZZZZ", to_name="Pista rara"))
    assert d["sellos"][0]["ciudad"] == "Pista rara" and d["paises"] == 0
    assert pasaporte.armar(None, "p1", "p1", APS.get) == {"sellos": [], "paises": 0, "continentes": 0, "nuevo": None}


def test_sello_nuevo_solo_si_lo_dio_el_ultimo_vuelo_y_hace_poco():
    a, b = _v(t=1000), _v(b="LFPG", t=5000)
    assert _armar(a, b, ahora=5060)["nuevo"]["pais_nuevo"] is True
    assert _armar(a, b, ahora=9000)["nuevo"] is None
    assert _armar(a, b, _v(t=6000), ahora=6010)["nuevo"] is None     # volvió a Bogotá


def test_san_andres_no_suma_otro_continente():
    ap = {"SKSP": {"icao": "SKSP", "city": "San Andrés", "pais": "CO", "continente": "NA"}, "SKBO": APS["SKBO"]}
    d = pasaporte.armar([_v(), _v(b="SKSP", t=2000)], "p1", "p1", ap.get)
    assert (d["paises"], d["continentes"]) == (1, 1)


def test_ruta(cliente, monkeypatch):
    monkeypatch.setitem(navdata.NAV, "airports", list(APS.values()))
    flight_store.write_history([_v(t=int(time.time()) - 60)])
    d = cliente.get("/api/pasaporte").get_json()
    assert d["sellos"][0]["pais"] == "CO" and d["nuevo"]["icao"] == "SKBO" and d["piloto"]
