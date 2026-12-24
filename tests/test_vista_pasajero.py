"""Vista de pasajero en 3D (static/vista): quién la abre y la medida de fps."""
import json
import os

CELULAR = "Mozilla/5.0 (Linux; Android 14; 23117RA68G) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"
IPAD = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15"
IPAD_VIEJO = "Mozilla/5.0 (iPad; CPU OS 12_5 like Mac OS X) AppleWebKit/605.1.15 Version/12.1 Mobile/15E148 Safari/604.1"


def test_el_celular_abre_la_vista_y_el_ipad_la_app(cliente):
    r = cliente.get("/", headers={"User-Agent": CELULAR})
    assert r.status_code == 302 and r.headers["Location"].endswith("/static/vista/index.html")
    assert cliente.get("/?app", headers={"User-Agent": CELULAR}).status_code == 200
    for ua in (IPAD, IPAD_VIEJO):
        assert b'id="dock' in cliente.get("/", headers={"User-Agent": ua}).data
    assert cliente.get("/vista", follow_redirects=True).status_code == 200


def test_la_medida_se_guarda_y_no_acepta_cualquier_cosa(cliente, datos_temporales):
    for i in range(33):
        assert cliente.post("/api/vista/medida", json={"filas": [{"vista": "x", "fps": i}]}).get_json()["ok"]
    with open(os.path.join(str(datos_temporales), "vista-fps.json"), encoding="utf-8") as f:
        d = json.load(f)
    assert len(d) == 30 and d[-1]["filas"][0]["fps"] == 32 and d[-1]["cuando"]
    assert cliente.post("/api/vista/medida", json={"filas": "x"}).status_code == 400
    assert cliente.post("/api/vista/medida", json={"filas": [], "x": "a" * 5000}).status_code == 400
