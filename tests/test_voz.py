"""Voz y micrófono del PC (server/voz.py), y el reloj del juego cambiado a mano."""
import struct
import wave

import pytest

from server import pasajeros, voz


@pytest.fixture(autouse=True)
def limpio():
    voz._cache.clear()
    yield
    voz._cache.clear()


def test_voz_devuelve_wav_y_no_repite_el_trabajo(cliente, monkeypatch):
    pedidos = []
    monkeypatch.setattr(voz.sys, "platform", "win32")
    monkeypatch.setattr(voz, "_pedir", lambda p: pedidos.append(p) or b"RIFFx")
    for _ in range(2):
        r = cliente.post("/api/voz", json={"texto": "Hola  capi", "genero": "Male", "ritmo": 9})
        assert r.status_code == 200 and r.data == b"RIFFx" and r.mimetype == "audio/wav"
    assert len(pedidos) == 1 and pedidos[0]["texto"] == "Hola capi" and pedidos[0]["ritmo"] == 1.6


def test_voz_sin_voces_o_sin_texto(cliente, monkeypatch):
    def nada(p):
        raise voz.SinVoz("sin voz en ese idioma")
    monkeypatch.setattr(voz, "_pedir", nada)
    assert cliente.post("/api/voz", json={"texto": "Hello", "lang": "en-US"}).status_code == 404
    assert cliente.post("/api/voz", json={"texto": " "}).status_code == 400
    assert cliente.post("/api/voz", json=[]).status_code == 400


def test_el_microfono_del_pc_solo_para_una_pagina_de_este_pc(cliente, monkeypatch):
    monkeypatch.setattr(voz, "oir", lambda: pytest.fail("abrió el micrófono"))
    assert cliente.post("/api/oir", json={}, environ_base={"REMOTE_ADDR": "192.168.1.9"}).status_code == 403
    assert cliente.post("/api/oir", data="{}").status_code == 403                      # otra web, sin JSON
    assert cliente.post("/api/oir", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_oir_transcribe_y_avisa_lo_que_falla(cliente, monkeypatch):
    monkeypatch.setattr(voz, "oir", lambda: b"RIFF")
    monkeypatch.setattr(pasajeros, "transcribir_audio", lambda a, **k: {"texto": "hola", "lang": "es", "proveedor": "x"})
    assert cliente.post("/api/oir", json={}).get_json()["texto"] == "hola"
    monkeypatch.setattr(voz, "oir", lambda: None)
    assert "No te oí" in cliente.post("/api/oir", json={}).get_json()["motivo"]

    def roto():
        raise OSError("sin micrófono")
    monkeypatch.setattr(voz, "oir", roto)
    assert cliente.post("/api/oir", json={}).status_code == 503


@pytest.mark.parametrize("fondo", [0.0, 0.06])
def test_silencio_se_nota_aunque_suenen_los_motores(fondo):
    s, t = voz.Silencio(), 0.0
    for nivel, veces in ((fondo, 10), (0.3, 10), (fondo, 10)):
        for _ in range(veces):
            assert not s.paso(nivel, t)
            t += 0.1
    assert any(s.paso(fondo, t + i * 0.1) for i in range(8))


def test_oir_borra_la_grabacion(monkeypatch):
    rutas = []

    def graba(volumen):
        def f(ruta):
            rutas.append(ruta)
            with wave.open(ruta, "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                w.writeframes(struct.pack("<h", volumen) * 8000)
        return f
    monkeypatch.setattr(voz, "_grabar", graba(9000))
    assert voz.oir()[:4] == b"RIFF"
    monkeypatch.setattr(voz, "_grabar", graba(3))
    assert voz.oir() is None
    assert not any(voz.os.path.exists(r) for r in rutas)


def test_reloj_un_salto_suelto_se_ignora_pero_la_hora_nueva_se_acepta():
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=1)
    p.procesar_reloj_sim(56700, t_mono=0.0)
    p.procesar_reloj_sim(54000, t_mono=1.0)
    p.procesar_reloj_sim(56702, t_mono=2.0)                # era un dato malo
    assert p.sim_time_s == 56702 and p.alerta_reloj_sim is None
    for i in range(7):
        p.procesar_reloj_sim(54000 + i, t_mono=3.0 + i)
    assert p.sim_time_s == 54006 and p.alerta_reloj_sim is None


def test_con_dos_pantallas_habla_una_sola(monkeypatch):
    from server import cabina
    monkeypatch.setattr(cabina, "_turno_voz", {"pagina": None, "marca": 0.0, "visto": 0.0})
    turno = cabina.turno_de_voz
    assert turno("vscode", False, 1e9, 100) is False      # sin sonido no toma el turno
    assert turno("ipad", True, 50, 101) is True
    assert turno("vscode", True, 60, 102) is False
    assert turno("ipad", True, 52, 103) is True
    assert turno("vscode", True, 0.5, 104) is True        # la tocaron: ahora habla ella
    assert turno("ipad", True, 54, 105) is False
    assert turno("ipad", True, 64, 115) is True           # la otra se cerró
    assert turno("vscode", True, 12.5, 116) is False      # despierta con un toque viejo
    assert turno("ipad", False, 65, 117) is False         # silenciada: suelta el turno
    assert turno("vscode", True, 14, 118) is True


def test_api_cabina_reparte_el_turno(cliente, monkeypatch):
    from server import cabina
    monkeypatch.setattr(cabina, "_turno_voz", {"pagina": None, "marca": 0.0, "visto": 0.0})
    pide = lambda q: cliente.get("/api/cabina?" + q).get_json()
    assert pide("pagina=a&voz=1&toque=1")["habla"] is True
    assert pide("pagina=b&voz=1&toque=9")["habla"] is False
    assert pide("pagina=b&voz=1&toque=x")["habla"] is False
    assert "habla" not in pide("desde=0")
