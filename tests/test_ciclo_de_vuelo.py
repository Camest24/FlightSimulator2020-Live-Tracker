"""El ciclo completo de una jornada con el detector y la cabina de verdad: volar, archivar,
hacer la escala, salir otra vez. Cada tramo se vuela una vez y se cuenta una vez."""
import pytest

import app as appmod
from server import cabina, core, despacho, flight_store, perfiles

POS = {"SKRG": (6.1645, -75.4231), "SKCL": (3.5432, -76.3816), "SKSP": (12.5836, -81.7112),
       "SKBO": (4.7016, -74.1469)}
LISTAS = {"puertas_ok": True, "combustible_ok": True, "manifiesto_ok": True, "meteorologia_ok": True}


def _jornada(*icaos):
    tramos = [{"vuelo": "AV%d" % i, "origen": a, "destino": b, "nm": 200, "dist_nm": 200, "estado": "pendiente"}
              for i, (a, b) in enumerate(zip(icaos, icaos[1:]))]
    est = dict(despacho.estado_vacio(), aerolinea="avianca", posicion=icaos[0], viaje={
        "aerolinea": "avianca", "aerolinea_nombre": "Avianca", "tipo": "A20N",
        "modo_jornada": "dia_normal", "tramos": tramos})
    despacho.guardar(est)
    return est


class Vuelo:
    """Avión de mentira: manda muestras a la cabina, una por segundo."""
    def __init__(self):
        self.t = 1000.0

    def en(self, icao, segundos=1, **k):
        lat, lon = POS[icao]
        m = dict(connected=True, lat=lat, lon=lon, alt=7000.0, agl=0.0, vs=0.0, gs=0.0, ias=0.0, bank=0.0,
                 on_ground=True, parking_brake=True, sim_rate=1.0, ac_icao="A20N", aircraft="Avianca A320")
        m.update(k)
        for _ in range(segundos):
            self.t += 1
            cabina.procesar(m, self.t, despacho.cargar())
        with core.lock:
            core.state.update(m)

    def volar(self, a, b):
        self.en(a, 2)
        self.en(a, 40, gs=15.0, parking_brake=False)
        self.en(a, 3, gs=80.0, ias=80.0, parking_brake=False)
        self.en(a, 5, gs=180.0, ias=160.0, alt=9000.0, agl=2000.0, vs=2000.0, on_ground=False)
        cabina._detector.ultimo_pos = None      # salta al destino sin volar toda la ruta
        self.en(b, 5, gs=140.0, ias=140.0, alt=7500.0, agl=500.0, vs=-700.0, on_ground=False)
        self.en(b, 60, gs=140.0, ias=140.0, alt=7500.0, agl=500.0, vs=-700.0, on_ground=False)
        self.en(b, 5, gs=100.0, parking_brake=False, aterrizaje={"fpm": -150, "t": self.t})
        self.en(b, 5, gs=20.0, parking_brake=False)
        self.en(b, 60)
        assert cabina._detector.fase == "llegada"

    def archivar(self, a, b):
        return despacho.registrar_vuelo({"from_icao": a, "to_icao": b, "flight_min": 50, "id": int(self.t)})


def _escala(cliente):
    assert cliente.post("/api/cabina/desembarcar", json={}).status_code == 200
    for etapa in ("desembarque", "carga_y_pesos", "embarque", "listo_despacho"):
        r = cliente.post("/api/cabina/turnaround/avanzar", json={"etapa": etapa, "listas_verificacion": LISTAS})
        assert r.status_code == 200, (etapa, r.get_json())
    return cliente.post("/api/cabina/turnaround/despachar", json={})


def _tr(cliente):
    return cliente.get("/api/cabina/turnaround").get_json()["turnaround"]


@pytest.fixture
def v():
    return Vuelo()


def test_dos_tramos_archivado_antes_de_la_escala(cliente, v):
    _jornada("SKRG", "SKCL", "SKSP")
    v.volar("SKRG", "SKCL")
    antes = _tr(cliente)
    v.archivar("SKRG", "SKCL")
    tr = _tr(cliente)
    assert tr["fin_jornada"] is False and tr["siguiente_tramo"]["destino"] == "SKSP"
    assert tr["indice_tramo_jornada"] == 1 and tr["clave"] == antes["clave"]
    assert _escala(cliente).status_code == 200
    est = despacho.cargar()
    assert est["tramo"] == 1 and [t["estado"] for t in est["viaje"]["tramos"]] == ["hecho", "pendiente"]


def test_tres_tramos_ninguno_se_salta_y_el_ultimo_cierra(cliente, v):
    _jornada("SKRG", "SKCL", "SKSP", "SKBO")
    for i, (a, b) in enumerate((("SKRG", "SKCL"), ("SKCL", "SKSP"), ("SKSP", "SKBO"))):
        assert despacho.cargar()["tramo"] == i
        v.volar(a, b)
        assert v.archivar(a, b)["tramo"] == "%d/3" % (i + 1)
        tr = _tr(cliente)
        assert tr["indice_tramo_jornada"] == i + 1 and tr["etapa"] == "llegada_cerrada"
        assert tr["fin_jornada"] is (i == 2)
        if i < 2:
            assert _escala(cliente).status_code == 200
    assert _escala(cliente).status_code == 409
    assert len(despacho.cargar()["completados"]) == 3


def test_despachar_antes_de_archivar_guarda_el_vuelo_primero(cliente, v, monkeypatch, nav_colombia):
    perfiles.guardar(perfiles.cargar(None, "2026-12-01"))
    _jornada("SKRG", "SKCL", "SKSP")
    v.volar("SKRG", "SKCL")
    a, b = POS["SKRG"], POS["SKCL"]
    core.route.extend([a[0] + (b[0] - a[0]) * i / 60, a[1] + (b[1] - a[1]) * i / 60, 9000] for i in range(61))
    with core.lock:
        core.state.update(flight_start=1.0, elapsed_min=50)
    monkeypatch.setattr(appmod, "fue_al_aire", True)
    assert _escala(cliente).status_code == 200
    est = despacho.cargar()
    assert est["tramo"] == 1 and len(est["completados"]) == 1
    assert [f["despacho"]["tramo"] for f in flight_store.read_history()] == ["1/2"]
    assert appmod.vuelo_archivado is True


def test_la_escala_larga_no_borra_el_desembarque_y_el_tramo_conserva_la_gente(cliente, v):
    _jornada("SKRG", "SKCL", "SKSP")
    v.volar("SKRG", "SKCL")
    v.archivar("SKRG", "SKCL")
    cliente.post("/api/cabina/desembarcar", json={})
    p = cabina._pasajeros
    v.en("SKCL", 200)                                     # pasan los 180 s: vuelve a "puerta"
    assert cabina._detector.fase == "puerta" and p.desembarque is not None
    assert _escala(cliente).status_code == 200
    gente, conexion = dict(p.asientos), list(p.asientos_conexion)
    v.en("SKCL", 40, gs=15.0, parking_brake=False)
    assert cabina._detector.fase == "rodaje_salida"
    assert p.asientos == gente and p.asientos_conexion == conexion
    assert p.numero_tramo == 2 and p.nivel_fatiga > 0 and len(p.tramos_historial) == 1
    assert p.resena is None and p.toco is False           # lo del vuelo anterior sí se limpia


def test_al_terminar_la_jornada_el_vuelo_siguiente_arranca_de_cero(cliente, v):
    _jornada("SKRG", "SKCL")
    v.volar("SKRG", "SKCL")
    v.archivar("SKRG", "SKCL")
    v.en("SKCL", 200)
    v.en("SKCL", 40, gs=15.0, parking_brake=False)
    p = cabina._pasajeros
    assert p.numero_tramo == 1 and p.nivel_fatiga == 0 and p.desembarque is None


def test_no_se_hace_la_escala_en_vuelo(cliente):
    _jornada("SKRG", "SKCL", "SKSP")
    cabina.poner_perfil_vuelo("casual_hermano")
    with core.lock:
        core.state.update(on_ground=False, gs=250)
    r = cliente.post("/api/cabina/turnaround/avanzar", json={"etapa": "listo_despacho"})
    assert r.status_code == 400
    assert cliente.post("/api/cabina/turnaround/despachar", json={}).status_code == 400


def test_otro_viaje_no_hereda_la_escala_a_medias(cliente):
    _jornada("SKRG", "SKCL", "SKSP")
    cliente.post("/api/cabina/turnaround/avanzar", json={"etapa": "desembarque"})
    assert _tr(cliente)["etapa"] == "desembarque"
    _jornada("SKBO", "SKCL", "SKSP")
    assert _tr(cliente)["etapa"] == "llegada_cerrada"


def test_cambiar_de_piloto_limpia_la_cabina_y_renunciar_cancela_el_viaje(cliente):
    _jornada("SKRG", "SKCL", "SKSP")
    cliente.get("/api/despacho")
    perfiles.guardar(perfiles.crear(perfiles.cargar(despacho.cargar(), "2026-12-01"), "Otro", "2026-12-01")[0])
    cabina._pasajeros.nivel_fatiga = 0.5
    cliente.post("/api/perfiles/elegir", json={"id": "p1"})
    assert cabina._pasajeros.nivel_fatiga == 0.5          # el mismo piloto: no cambia nada
    cliente.post("/api/perfiles/elegir", json={"id": "p2"})
    assert cabina._pasajeros.nivel_fatiga == 0 and despacho.cargar()["viaje"] is None
    cliente.post("/api/perfiles/elegir", json={"id": "p1"})
    assert despacho.cargar()["viaje"]["aerolinea"] == "avianca"
    assert cliente.post("/api/perfiles/renunciar", json={}).get_json()["ok"]
    assert despacho.cargar()["viaje"] is None


def test_el_destino_del_vuelo_anterior_no_vuelve(monkeypatch):
    """Después de un viaje terminado, al aterrizar en otra parte sonaba "¡Bienvenidos a Mexico City!" (2027-01-01)."""
    tramos = [{"vuelo": "VB1", "origen": "MMGL", "destino": "MMMX", "destino_nombre": "Mexico City", "estado": "pendiente"}]
    est = {"dia": "x", "tramo": 0, "viaje": {"aerolinea": None, "tramos": tramos}}
    hecho, eventos = dict(est, tramo=1), []
    monkeypatch.setattr(cabina._detector, "paso", lambda m, t: eventos)
    m = {"on_ground": True, "aircraft": "", "connected": True}

    def pasa(fase, est_, *ev):
        cabina._detector.fase, eventos[:] = fase, ev
        cabina.procesar(dict(m), 1000.0, est_)
    try:
        pasa("aterrizaje", est, {"evento": "toque"})
        assert cabina._est_a_bordo(hecho)["tramo"] == 0          # recién llegado, todavía se despiden de ese vuelo
        pasa("despegue", hecho, {"evento": "fase", "fase": "despegue"})
        pasa("aterrizaje", hecho, {"evento": "toque"})
        assert cabina._est_a_bordo(hecho)["tramo"] == 1
    finally:
        cabina._tramo_volado.update(viaje=None, indice=None)


def test_el_destino_sale_solo_del_ultimo_punto_del_plan(monkeypatch):
    monkeypatch.setattr(cabina, "buscar_lugar", lambda la, lo, max_nm: {"city": "Medellín", "lat": la, "lon": lo})
    fp = {"next": [6.22, -75.59], "index": 0, "count": 3}
    assert "destino" not in cabina._geo_desde_telemetria({"fplan": fp})
    assert cabina._geo_desde_telemetria({"fplan": dict(fp, index=2)})["destino"] == "Medellín"
