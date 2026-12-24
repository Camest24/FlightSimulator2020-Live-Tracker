"""¿El avión trae cabina en el simulador? Con aviones de mentira en una carpeta temporal (server/interiores.py)."""

import json
import time

from server import interiores


def _gltf(piezas):
    """piezas: [(nombre, z desde, z hasta)]"""
    return {"scenes": [{"nodes": list(range(len(piezas)))}],
            "nodes": [{"name": n, "mesh": i} for i, (n, _a, _b) in enumerate(piezas)],
            "meshes": [{"primitives": [{"attributes": {"POSITION": i}}]} for i in range(len(piezas))],
            "accessors": [{"min": [-1, 0, a], "max": [1, 1, b]} for _n, a, b in piezas]}


def _avion(raiz, nombre, modelos, titulo=None, base=None, interior=None):
    d = raiz / "Community" / nombre / "SimObjects" / "Airplanes" / nombre
    (d / "model").mkdir(parents=True)
    cfg = ('[VARIATION]\nbase_container = "..\\%s"\n' % base if base else "") + '[FLTSIM.0]\ntitle = "%s"\n' % (titulo or nombre)
    (d / "aircraft.cfg").write_text(cfg, encoding="utf-8")
    for f, piezas in modelos.items():
        (d / "model" / f).write_text(json.dumps(_gltf(piezas)), encoding="utf-8")
    if interior:
        (d / "model" / "model.cfg").write_text("[models]\ninterior=" + interior, encoding="utf-8")
    return d


FILAS = [("Econ_Seat%03d" % i, i * .8, i * .8 + .6) for i in range(20)]


def test_sillas_a_lo_largo_y_no_solo_un_nombre(tmp_path):
    pmdg = _avion(tmp_path, "pmdg", {"PMDG_LOD0.gltf": [("fuselaje", 0, 38)] + FILAS})
    # El A320 de Asobo: «INTERIOR» son las puertas, y sillas solo hay las de los pilotos
    asobo = _avion(tmp_path, "asobo", {"A320_LOD00.gltf": [("INTERIOR", 0, 27)],
                                       "A320_INTERIOR_LOD00.gltf": [("COCKPIT_SEAT", 0, 1), ("SeatBelt_Rear", 0, 14), ("Seats_back", 1, 2.5)]})
    assert interiores.tiene_cabina([str(pmdg)]) is True
    assert interiores.tiene_cabina([str(asobo)]) is False


def test_la_cabina_puede_ir_en_otro_archivo_o_en_el_avion_hermano(tmp_path):
    atr = _avion(tmp_path, "atr", {"ATR_interior_LOD00.gltf": [("Seats", 0, 2)], "ATR_cabin_LOD00.gltf": [("paredes", 3, 19)]}, interior="ATR_interior.xml")
    (atr / "model" / "ATR_interior.xml").write_text('<LOD ModelFile="ATR_interior_LOD00.gltf"/>', encoding="utf-8")
    hermano = _avion(tmp_path, "highline", {}, interior="..\\..\\..\\..\\..\\atr\\SimObjects\\Airplanes\\atr\\model\\ATR_interior.xml")
    assert interiores.tiene_cabina([str(atr)]) is True
    assert interiores.tiene_cabina([str(hermano)]) is True


def test_cifrado_o_sin_avion_base_no_se_sabe(tmp_path):
    ini = _avion(tmp_path, "ini", {"INT_LOD01.gltf": [("paredes", 0, 30)]})
    (ini / "abc.fsarchive").write_bytes(b"x")
    _avion(tmp_path, "librea", {}, titulo="A350 Avianca", base="a350-que-no-esta")
    _avion(tmp_path, "librea2", {}, titulo="Ini Avianca", base="ini")
    assert interiores.tiene_cabina([str(ini)]) is None
    indice = interiores._indice(str(tmp_path))
    assert "a350 avianca" not in indice and indice["ini avianca"][1] == str(ini)


def test_un_archivo_danado_no_tumba_nada(tmp_path):
    a = _avion(tmp_path, "roto", {})
    (a / "model" / "X_LOD0.gltf").write_text("{no es json", encoding="utf-8")
    assert interiores.tiene_cabina([str(a)]) is False


def test_primero_busca_y_despues_contesta(tmp_path, monkeypatch):
    _avion(tmp_path, "pmdg", {"PMDG_LOD0.gltf": FILAS}, titulo="PMDG 737")
    monkeypatch.setattr(interiores.libreas, "carpeta_paquetes", lambda: str(tmp_path))
    monkeypatch.setattr(interiores, "_titulos", None)
    monkeypatch.setattr(interiores, "_sabidos", {})
    assert interiores.del_avion("PMDG 737") == {"listo": False, "cabina": None}
    for _ in range(100):
        r = interiores.del_avion("PMDG 737")
        if r["listo"]:
            break
        time.sleep(.02)
    assert r == {"listo": True, "cabina": True}
    assert interiores.del_avion("") == {"listo": True, "cabina": None}


def test_en_un_avion_chico_el_no_se_calla(monkeypatch):
    """El CJ4 y la Caravan tienen sillas y el largo no alcanza para verlas: mejor no decir nada."""
    monkeypatch.setattr(interiores, "_sabidos", {"cj4": False, "a320": False, "king air": True})
    assert interiores.del_avion("CJ4", 17110)["cabina"] is None
    assert interiores.del_avion("A320", 174000)["cabina"] is False
    assert interiores.del_avion("King Air", 15000)["cabina"] is True
    assert interiores.del_avion("A320", None)["cabina"] is False
