"""Un archivo dañado (un corte de luz, el disco) no puede borrar los pilotos, el viaje ni el historial.

Antes, dañado era lo mismo que vacío: la app creaba un piloto nuevo encima y los demás se perdían sin aviso
(auditoría del 2026-12-24)."""
import json
import os

import pytest

from server import archivos, despacho, flight_store, perfiles
from volar import jornada

ROTOS = {"vacío": "", "ceros": "\x00" * 400, "a medias": '{"version": 1, "perfiles": [{"id"', "otra cosa": "null"}
roto = pytest.mark.parametrize("contenido", ROTOS.values(), ids=ROTOS.keys())


def _danar(ruta, contenido):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(contenido)


def _apartados(ruta):
    d = os.path.dirname(ruta)
    return [os.path.join(d, n) for n in os.listdir(d) if n.startswith(os.path.basename(ruta) + ".danado-")]


@pytest.fixture
def dos_pilotos():
    perfiles.guardar(perfiles.crear(perfiles.cargar(None, "2026-12-01"), "Ana", "2026-12-01")[0])


@roto
def test_los_pilotos_vuelven_de_la_copia(cliente, dos_pilotos, contenido):
    _danar(perfiles.PERFILES_FILE, contenido)
    assert [p["nombre"] for p in cliente.get("/api/perfiles").get_json()["perfiles"]] == ["Piloto", "Ana"]
    cliente.get("/api/carrera")                                    # la que escribía encima
    with open(perfiles.PERFILES_FILE, encoding="utf-8") as f:
        assert len(json.load(f)["perfiles"]) == 2


@roto
def test_el_viaje_vuelve_de_la_copia(contenido):
    jornada("SKRG", "SKBO", "SKCL")
    _danar(despacho.ESTADO_FILE, contenido)
    assert [t["destino"] for t in despacho.cargar()["viaje"]["tramos"]] == ["SKBO", "SKCL"]


@roto
def test_el_historial_vuelve_de_la_copia(contenido):
    flight_store.write_history([{"id": 1}, {"id": 2}])
    _danar(flight_store.HISTORY_FILE, contenido)
    assert [v["id"] for v in flight_store.read_history()] == [1, 2]
    assert [v["id"] for v in flight_store.read_history(estricto=True)] == [1, 2]


def test_lo_danado_se_aparta_una_sola_vez(dos_pilotos):
    _danar(perfiles.PERFILES_FILE, '{"perfiles": [{"id": "p1", "nombre": "Cami')
    for _ in range(5):
        perfiles.cargar(None, "2026-12-01")
    aparte, = _apartados(perfiles.PERFILES_FILE)
    with open(aparte, encoding="utf-8") as f:
        assert f.read().endswith('"Cami')                          # lo que había, para rescatarlo a mano


def test_sin_copia_lo_danado_tampoco_se_pisa(dos_pilotos):
    os.remove(perfiles.PERFILES_FILE + archivos.COPIA)
    _danar(perfiles.PERFILES_FILE, '{"perfiles": [{"id": "p1", "nombre": "Cami')
    for _ in range(3):
        d = perfiles.cargar(None, "2026-12-01")
    assert [p["nombre"] for p in d["perfiles"]] == ["Piloto"]      # no hay de dónde sacarlos
    perfiles.guardar(d)
    assert len(_apartados(perfiles.PERFILES_FILE)) == 1


def test_un_archivo_que_no_existe_no_se_inventa_de_la_copia(dos_pilotos):
    # Borrarlo a mano es la manera de empezar de cero
    os.remove(perfiles.PERFILES_FILE)
    assert len(perfiles.cargar(None, "2026-12-01")["perfiles"]) == 1


def test_la_copia_danada_no_reemplaza_nada(dos_pilotos):
    _danar(perfiles.PERFILES_FILE + archivos.COPIA, '{"perf')
    assert len(perfiles.cargar(None, "2026-12-01")["perfiles"]) == 2


def test_lo_nuevo_llega_al_disco_antes_de_reemplazar(monkeypatch, tmp_path):
    """Sin esto Windows cambia el nombre primero y escribe el contenido después: si se va la luz en el medio
    queda el archivo nuevo lleno de ceros."""
    pasos = []
    reemplazar = os.replace
    monkeypatch.setattr(archivos.os, "fsync", lambda fd: pasos.append("disco"))
    monkeypatch.setattr(archivos.os, "replace", lambda a, b: (pasos.append(os.path.basename(b)), reemplazar(a, b)))
    archivos.escribir_json(str(tmp_path / "a.json"), {"a": 1}, copia=True)
    assert pasos == ["disco", "a.json", "disco", "a.json.bak"]


def test_si_la_copia_no_se_puede_escribir_lo_principal_queda_guardado(monkeypatch, tmp_path):
    ruta, reemplazar = str(tmp_path / "a.json"), os.replace

    def falla(a, b):
        if b.endswith(archivos.COPIA):
            raise PermissionError("en uso")
        reemplazar(a, b)
    monkeypatch.setattr(archivos.os, "replace", falla)
    monkeypatch.setattr(archivos, "ESPERA_S", 0)
    archivos.escribir_json(ruta, {"a": 1}, copia=True)
    assert archivos.leer_json(ruta) == {"a": 1}


def test_una_traza_a_medias_no_reemplaza_a_la_buena(monkeypatch):
    pts = [[4 + i / 100, -75, 9000] for i in range(20)]
    assert flight_store.guardar_traza(7, pts) is True

    def corte(datos, f, **k):
        f.write('{"id": 7')
        raise OSError("se cortó la luz")
    with monkeypatch.context() as m:
        m.setattr(json, "dump", corte)
        assert flight_store.guardar_traza(7, pts) is False
    assert flight_store.leer_traza(7)["tramos"]


# ---- El álbum de fotos (server/fotos.py) ----
def _foto():
    import io
    from PIL import Image
    s = io.BytesIO()
    Image.new("RGB", (60, 40), (40, 90, 160)).save(s, "JPEG")
    return s.getvalue()


def test_el_album_vuelve_de_la_copia():
    from server import fotos
    for _ in range(2):
        fotos.guardar(_foto(), "pasajero", "p1", {})
    _danar(os.path.join(fotos.CARPETA, "fotos.json"), "[{")
    assert len(fotos.listar("p1")) == 2


def test_con_el_album_ocupado_una_foto_nueva_no_borra_las_demas(cliente, monkeypatch):
    import builtins
    from server import fotos
    for _ in range(2):
        fotos.guardar(_foto(), "pasajero", "p1", {})
    abrir = builtins.open

    def ocupado(ruta, modo="r", *a, **k):
        if str(ruta).endswith("fotos.json") and "r" in modo:
            raise PermissionError("en uso")
        return abrir(ruta, modo, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(archivos, "ESPERA_S", 0)
        m.setattr(builtins, "open", ocupado)
        r = cliente.post("/api/fotos", data=_foto(), content_type="image/jpeg")
    assert r.status_code == 503 and r.get_json()["ok"] is False
    assert len(fotos.listar("p1")) == 2


# ---- Lo que el usuario fue armando de a poco: canales, listas de música y por dónde va en cada clase ----
def _ocupado(monkeypatch, nombre):
    import builtins
    abrir = builtins.open

    def ocupado(ruta, modo="r", *a, **k):
        if str(ruta).endswith(nombre) and "r" in modo:
            raise PermissionError("en uso")
        return abrir(ruta, modo, *a, **k)
    monkeypatch.setattr(archivos, "ESPERA_S", 0)
    monkeypatch.setattr(builtins, "open", ocupado)


@pytest.mark.parametrize("cual", ["youtube", "spotify"])
def test_las_listas_del_asiento_no_se_borran_solas(cliente, monkeypatch, cual):
    import app as appmod
    m = getattr(appmod, cual)
    mias = [y["id"] for y in m.quitar(m.lista()[0]["id"])]
    with monkeypatch.context() as c:                    # ocupado: ni agrega ni quita, y las demás siguen
        _ocupado(c, cual + ".json")
        r = cliente.post("/api/" + cual, json={"quitar": mias[0]})
        assert r.status_code == 503 and r.get_json()["ok"] is False
    assert [y["id"] for y in m.lista()] == mias
    _danar(m.ARCHIVO, '[{"id": "PL')                    # dañado: vuelven de la copia
    assert [y["id"] for y in m.lista()] == mias


def test_el_avance_de_las_clases_no_se_borra_solo(monkeypatch):
    from server import lecciones
    vuelo = {"perfil": "p1"}
    monkeypatch.setitem(lecciones.actual, "clave", "mcdu")
    lecciones._anotar(vuelo, 7)
    with monkeypatch.context() as c:
        _ocupado(c, "lecciones.json")
        lecciones._anotar({"perfil": "p2"}, 3)          # no se pudo leer: mejor no anotar que borrar lo de p1
    assert lecciones._avance() == {"p1": {"mcdu": 7}}
    _danar(lecciones.AVANCE, '{"p1": {"mc')
    assert lecciones._avance() == {"p1": {"mcdu": 7}}
