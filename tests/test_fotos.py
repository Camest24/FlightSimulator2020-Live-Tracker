"""Las fotos del piloto (server/fotos.py) y la hora de la luz en la vista de pasajero."""
import io
import time

import pytest
from PIL import Image

import app as appmod
from server import cielo, core, fotos, ventanilla


def _jpg(color=(40, 90, 160)):
    s = io.BytesIO()
    Image.new("RGB", (900, 600), color).save(s, "JPEG")
    return s.getvalue()


@pytest.fixture
def cli():
    return appmod.app.test_client()


def _vuelo():
    core.state.update(connected=True, lat=6.2, lon=-75.5, alt=36000.0, local_time=17.9 * 3600, zulu_time=22.9 * 3600, zulu_dia=355, on_ground=False)


def test_la_foto_de_pasajero_queda_con_su_lugar_y_se_puede_borrar(cli):
    _vuelo()
    r = cli.post("/api/fotos?asiento=14A", data=_jpg(), content_type="image/jpeg")
    f = r.get_json()["foto"]
    assert r.status_code == 200 and f["asiento"] == "14A" and f["momento"] == "Atardeciendo" and f["alt"] == 36000
    assert [x["id"] for x in cli.get("/api/fotos").get_json()["fotos"]] == [f["id"]]
    grande, chica = cli.get("/api/fotos/%s.jpg" % f["id"]), cli.get("/api/fotos/%s.jpg?mini=1" % f["id"])
    assert grande.status_code == chica.status_code == 200 and len(chica.data) < len(grande.data)
    assert cli.post("/api/fotos/borrar", json={"id": f["id"]}).status_code == 200
    assert cli.get("/api/fotos").get_json()["fotos"] == []


def test_lo_que_no_es_foto_no_se_guarda(cli):
    assert cli.post("/api/fotos", data=b"hola", content_type="image/jpeg").status_code == 400
    assert cli.post("/api/fotos", data=_jpg(), content_type="text/plain").status_code == 400
    assert cli.get("/api/fotos/..%2Ffotos.jpg").status_code == 404
    assert cli.get("/api/fotos").get_json()["fotos"] == []


def test_la_del_piloto_solo_con_el_boton_y_dice_por_que_no_salio(cli, monkeypatch):
    assert cli.post("/api/fotos/piloto").status_code == 400          # sin JSON no: otra página no puede dispararla
    monkeypatch.setattr(appmod.vista, "foto", lambda *a: _jpg())
    assert cli.post("/api/fotos/piloto", json={}).get_json()["foto"]["tipo"] == "piloto"

    def no(*a):
        raise appmod.vista.NoVeo("No veo el simulador abierto en este PC.")
    monkeypatch.setattr(appmod.vista, "foto", no)
    r = cli.post("/api/fotos/piloto", json={})
    assert r.status_code == 409 and "simulador" in r.get_json()["motivo"]


def test_cada_piloto_ve_y_borra_solo_las_suyas():
    f = fotos.guardar(_jpg(), "pasajero", "p1", {})
    assert fotos.listar("p2") == [] and not fotos.borrar(f["id"], "p2") and fotos.ruta(f["id"])


@pytest.mark.parametrize("lat,lon,dia,sale,entra", [
    (6.17, -75.43, 355, "11:08", "22:54"),          # Rionegro: 6:08 y 17:54 en hora de Colombia
    (40.42, -3.7, 172, "04:45", "19:49"),           # Madrid en junio
    (-33.87, 151.21, 355, "18:42", "09:07")])       # Sídney en verano
def test_el_sol_sale_y_se_esconde_a_la_hora_de_verdad(lat, lon, dia, sale, entra):
    s = lambda h: int(h[:2]) * 3600 + int(h[3:]) * 60  # noqa: E731
    for h in (sale, entra):
        assert abs(ventanilla.sol(lat, lon, s(h), dia)["el"] + 0.83) < 0.6


def test_sin_la_fecha_o_la_zulu_la_ventana_no_se_queda_de_dia():
    est = {"connected": True, "lat": 6.2, "lon": -75.5, "alt": 30000.0, "local_time": 21 * 3600.0}
    v = ventanilla.vuelo(est, {})
    assert v["sol"]["el"] < -20 and v["dia"] == time.gmtime().tm_yday
    assert abs(ventanilla.fecha(dict(est, zulu_time=100.0, zulu_dia=20))[0] - 100) < 1


def test_relampagos_solo_si_el_juego_tiene_esa_tormenta():
    est = {"lat": 6.0, "lon": -75.0, "alt": 30000.0, "qnh_mb": 1013.0, "agl": 23000.0}
    m = cielo.leer_metar("SKRG 010000Z 00000KT 9999 VCTS SCT020CB 18/14 Q1013", 7000, (6.0, -74.0))
    r = cielo.Cielo().paso(est, m)
    assert r["tormenta"] and abs(r["tormenta_az"] - 90) < 3
    assert not (cielo.Cielo().paso(dict(est, qnh_mb=1002.0), m) or {}).get("tormenta")
    assert not cielo.leer_metar("SKRG 010000Z 00000KT 9999 SCT020 18/14 Q1013", 7000)["tormenta"]
