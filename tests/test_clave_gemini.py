"""poner-clave-gemini.bat: guarda la clave sin tocar las otras, y solo si sirve."""
import urllib.error
import urllib.request

import pytest

from server import pasajeros
from tools import poner_clave_gemini as pcg

CLAVE = "AIza" + "x" * 35


@pytest.fixture
def archivo(tmp_path, monkeypatch):
    a = tmp_path / "claves.env"
    a.write_text("# mis claves\nGROQ_API_KEY=groq1\nGEMINI_API_KEY=vieja\n", encoding="utf-8")
    monkeypatch.setattr(pasajeros, "API_KEYS_FILE", str(a))
    monkeypatch.setattr(pcg.os, "system", lambda c: 0)
    return a


def _google(monkeypatch, codigo):
    def abrir(req, timeout=None):
        assert CLAVE not in req.full_url
        raise urllib.error.HTTPError(req.full_url, codigo, "x", {}, None)
    monkeypatch.setattr(urllib.request, "urlopen", abrir)


def test_guarda_y_respeta_las_otras(archivo, monkeypatch, capsys):
    _google(monkeypatch, 429)
    monkeypatch.setattr("builtins.input", lambda _: ' "GEMINI_API_KEY=%s" ' % CLAVE)
    assert pcg.main() == 0
    assert archivo.read_text(encoding="utf-8") == "# mis claves\nGROQ_API_KEY=groq1\nGEMINI_API_KEY=%s\n" % CLAVE
    assert CLAVE not in capsys.readouterr().out


@pytest.mark.parametrize("escrito,codigo", [(CLAVE, 400), (CLAVE, 404), ("mi contraseña", 429), ("", 429)])
def test_si_no_sirve_no_cambia_nada(archivo, monkeypatch, escrito, codigo):
    antes = archivo.read_text(encoding="utf-8")
    _google(monkeypatch, codigo)
    monkeypatch.setattr("builtins.input", lambda _: escrito)
    assert pcg.main() == 1 and archivo.read_text(encoding="utf-8") == antes


def test_si_google_tarda_no_dice_que_falta_internet(monkeypatch):
    def lento(req, timeout=None):
        raise TimeoutError
    monkeypatch.setattr(urllib.request, "urlopen", lento)
    assert pcg.probar(CLAVE) == (False, "Google tardo demasiado en contestar. Prueba otra vez.")


def test_con_las_dos_claves_la_charla_sigue_en_groq(archivo, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert pasajeros._config_ia_voz() == ("groq", "groq1")
