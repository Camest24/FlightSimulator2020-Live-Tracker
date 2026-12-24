"""Los videos guardados para la pantalla del asiento (server/youtube.py)."""
import io
import json
import urllib.error
import urllib.request

import pytest

import app as appmod
from server import youtube


@pytest.fixture
def api():
    return appmod.app.test_client()


@pytest.fixture(autouse=True)
def sin_los_de_fabrica(monkeypatch):
    monkeypatch.setattr(youtube, "DE_FABRICA", [])


def _youtube(monkeypatch, titulo="Un video", codigo=None):
    pedidos = []

    def abrir(req, timeout=0):
        pedidos.append(getattr(req, "full_url", req))
        if codigo:
            raise urllib.error.HTTPError(pedidos[-1], codigo, "", {}, None)
        return io.BytesIO(json.dumps({"title": titulo, "author_name": "Alguien", "thumbnail_url": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg"}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    return pedidos


@pytest.mark.parametrize("enlace,que", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3s", {"video": "dQw4w9WgXcQ"}),
    ("https://youtu.be/dQw4w9WgXcQ?si=Ab_9", {"video": "dQw4w9WgXcQ"}),
    ("m.youtube.com/shorts/dQw4w9WgXcQ", {"video": "dQw4w9WgXcQ"}),
    ("mira esto https://www.youtube.com/live/dQw4w9WgXcQ jaja", {"video": "dQw4w9WgXcQ"}),
    ("https://www.youtube.com/playlist?list=PLabcdefgh12345", {"lista": "PLabcdefgh12345"}),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefgh12345", {"video": "dQw4w9WgXcQ", "lista": "PLabcdefgh12345"}),
    ("https://www.youtube.com/playlist?list=WL", None), ("https://www.youtube.com/", None), ("hola", None), (None, None),
    ("https://malo.com/youtube.com.html?v=dQw4w9WgXcQ", None), ("https://youtube.com.malo.com/watch?v=dQw4w9WgXcQ", None),
    ("https://otro.youtube.com/watch?v=dQw4w9WgXcQ", None),
])
def test_entiende_lo_que_se_pega(enlace, que):
    assert youtube.entender(enlace) == que


def test_agregar_repetir_y_quitar(api, monkeypatch):
    pedidos = _youtube(monkeypatch)
    api.post("/api/youtube", json={"enlace": "https://youtu.be/dQw4w9WgXcQ"})
    api.post("/api/youtube", json={"enlace": "https://www.youtube.com/playlist?list=PLabcdefgh12345"})
    r = api.post("/api/youtube", json={"enlace": "https://youtu.be/dQw4w9WgXcQ"}).get_json()
    assert [x["id"] for x in r["lista"]] == ["dQw4w9WgXcQ", "PLabcdefgh12345"]
    assert r["lista"][1]["mini"] == "abcdefghijk" and r["lista"][0]["titulo"] == "Un video"
    assert all(p.startswith("https://www.youtube.com/oembed?") for p in pedidos)
    assert [x["id"] for x in api.post("/api/youtube", json={"quitar": "dQw4w9WgXcQ"}).get_json()["lista"]] == ["PLabcdefgh12345"]
    assert len(api.get("/api/youtube").get_json()["lista"]) == 1


@pytest.mark.parametrize("codigo,dice", [(401, "fuera de YouTube"), (404, "no existe")])
def test_un_video_que_no_se_puede_no_queda_guardado(api, monkeypatch, codigo, dice):
    _youtube(monkeypatch, codigo=codigo)
    r = api.post("/api/youtube", json={"enlace": "https://youtu.be/dQw4w9WgXcQ"})
    assert r.status_code == 400 and dice in r.get_json()["motivo"] and youtube.lista() == []


def test_sin_internet_lo_dice_y_un_archivo_danado_no_tumba_nada(api, tmp_path):
    with open(youtube.ARCHIVO, "w") as f:
        f.write("{no")
    assert api.get("/api/youtube").get_json()["lista"] == []


def test_la_miniatura_solo_pide_identificadores_de_video(api, monkeypatch):
    pedidos = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda u, timeout=0: (pedidos.append(u), io.BytesIO(b"jpg"))[1])
    assert api.get("/api/youtube/dQw4w9WgXcQ.jpg").data == b"jpg"
    assert api.get("/api/youtube/no-vale.jpg").status_code == 404 and len(pedidos) == 1


def test_trae_canales_puestos_y_se_pueden_quitar(api, monkeypatch):
    monkeypatch.setattr(youtube, "DE_FABRICA", [("Uno", "a" * 22), ("Dos", "b" * 22)])
    l = api.get("/api/youtube").get_json()["lista"]
    assert [x["titulo"] for x in l] == ["Uno", "Dos"] and l[0]["lista"] == "UULF" + "a" * 22
    assert [x["titulo"] for x in api.post("/api/youtube", json={"quitar": l[0]["id"]}).get_json()["lista"]] == ["Dos"]
    api.post("/api/youtube", json={"quitar": l[1]["id"]})
    assert api.get("/api/youtube").get_json()["lista"] == []


@pytest.mark.parametrize("escrito", ["@SamChui", "Sam Chui", "https://www.youtube.com/@SamChui/videos"])
def test_un_canal_se_agrega_por_su_nombre(api, monkeypatch, escrito):
    pedidos, uc = [], "UC" + "x" * 22

    def abrir(req, timeout=0):
        pedidos.append(req.full_url)
        return io.BytesIO(b'<link href="/feeds/videos.xml?channel_id=' + uc.encode() + b'">' if "/@" in req.full_url else json.dumps({"title": "Uploads from Sam Chui", "author_name": "Sam Chui"}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    x = api.post("/api/youtube", json={"enlace": escrito}).get_json()["lista"][0]
    assert x["titulo"] == "Sam Chui" and x["lista"] == x["mini"] == "UULF" + "x" * 22
    assert pedidos[0] == "https://www.youtube.com/@SamChui" and "UULFxxx" in pedidos[1]


def test_un_canal_que_no_existe_lo_dice(api, monkeypatch):
    _youtube(monkeypatch, codigo=404)
    r = api.post("/api/youtube", json={"enlace": "no existe este"})
    assert r.status_code == 400 and "@noexisteeste" in r.get_json()["motivo"]
    assert api.post("/api/youtube", json={"enlace": "https://malo.com/x"}).status_code == 400 and youtube.lista() == []
