"""Los pasajeros te preguntan cosas y se acuerdan de lo que les contestas (server/charla.py)."""
import pickle
import threading

import pytest

from server import charla, pasajeros


def cabina(perfiles, semilla=1, perfil_vuelo="carrera"):
    p = pasajeros.Pasajeros()
    p.reiniciar(semilla=semilla)
    p.perfil_vuelo = perfil_vuelo
    p.asientos = {a: 5 for a in perfiles}
    p.perfiles = dict(perfiles)
    p.nombres = {a: n for a, n in zip(perfiles, ("Rosa Díaz", "Iván Mora", "Luz Peña", "Hugo Paz"))}
    p.edades = {a: 40 for a in perfiles}
    p.generos = {a: "F" for a in perfiles}
    p.ult_t = 1000.0
    p.t_sim = 1000.0
    return p


TRES = {"4A": "nervioso", "7C": "ejecutivo", "9F": "turista"}


def test_contesta_quien_pregunto_y_se_acuerda_al_llegar():
    p = cabina(TRES)
    c = charla.preguntar(p, "crucero", 1000.0, clave="miedo")
    assert c["asiento"] == "4A" and c["clave"] == "pide_miedo" and p.resumen()["peticion"]["asiento"] == "4A"
    antes = p.humor
    # «Tranquila» no es el nombre de nadie: es la respuesta
    r = p.anuncio_voz("Tranquila, todo va muy bien por aquí adelante", fase="crucero")
    assert [x["asiento"] for x in r["reacciones"]] == ["4A"]
    assert r["reacciones"][0]["texto"] in charla.MOTIVOS["miedo"]["contento"] and p.humor > antes
    assert p.resumen()["peticion"] is None
    p.fase_desde = 0.0
    rec = charla.paso(p, "rodaje_llegada", 1.0, 2000.0, {}, 1.0)
    assert rec["asiento"] == "4A" and rec["texto"] in charla.MOTIVOS["miedo"]["recuerdo"]
    assert charla.paso(p, "rodaje_llegada", 1.0, 2001.0, {}, 1.0) is None      # una vez


def test_no_contestar_no_castiga():
    p = cabina(TRES)
    charla.preguntar(p, "crucero", 1000.0, clave="cuanto_falta", destino="Cali")
    humor, puntos = p.humor, list(p.puntos)
    p.ult_t = 1000.0 + charla.VIGENCIA_S + 1
    assert charla.vigente(p) is None and p.humor == humor and p.puntos == puntos
    p.fase_desde = 0.0
    assert charla.paso(p, "rodaje_llegada", 1.0, 2000.0, {}, 1.0) is None


def test_un_anuncio_para_todos_no_es_la_respuesta():
    p = cabina(TRES)
    charla.preguntar(p, "crucero", 1000.0, clave="miedo")
    assert p.resolver_target_pasajero("Señores pasajeros, iniciamos el descenso") is None
    assert charla.vigente(p)
    # y si nombra a otro, contesta el otro
    assert p.resolver_target_pasajero("Iván, ¿cómo va el correo?")["asiento"] == "7C"


@pytest.mark.parametrize("perfil,tope", [("carrera", 2), ("casual_hermano", 4)])
def test_pocas_veces_por_vuelo_y_separadas(perfil, tope):
    p = cabina(dict(TRES, **{"11B": "chistoso", "12A": "familia", "13D": "frecuente"}), perfil_vuelo=perfil)
    veces = []
    for s in range(4 * 3600):
        p.t_sim = p.ult_t = 1000.0 + s
        if charla.paso(p, "crucero", 1.0, p.ult_t, {"destino": "Cali"}, 1.0):
            veces.append(s)
    assert len(veces) == tope
    assert all(b - a >= charla.LIMITES[perfil][1] for a, b in zip(veces, veces[1:]))


def test_callados_de_noche_en_emergencia_y_en_la_aproximacion():
    for cambio, fase in (({"modo_nocturno_silencio": True}, "crucero"), ({"estado_emergencia": "PRECAUCION"}, "crucero"), ({}, "aproximacion")):
        p = cabina(TRES)
        vars(p).update(cambio)
        for s in range(3000):
            p.t_sim = p.ult_t = 1000.0 + s
            assert charla.paso(p, fase, 1.0, p.ult_t, {"destino": "Cali"}, 1.0) is None


def test_los_retos_son_solo_del_hermano():
    assert charla.preguntar(cabina({"1A": "chistoso"}), "crucero", 0.0, clave="reto") is None
    assert charla.preguntar(cabina({"1A": "chistoso"}, perfil_vuelo="casual_hermano"), "crucero", 0.0, clave="reto")


def test_sin_destino_no_quedan_llaves():
    for k, m in charla.MOTIVOS.items():
        assert charla._con_destino(m["pide"], None) and not any("{" in f for f in charla._con_destino(m["pide"], "Cali"))
        assert set(m["perfiles"]) <= set(pasajeros.PERSONALIDADES)
        assert m["contento"] and m["despistado"] and m["recuerdo"]
    assert set(charla.DATOS["contestan"]) == set(pasajeros.PERSONALIDADES)


def test_la_ia_sabe_quien_va_y_que_se_dijo():
    p = cabina(TRES)
    charla.preguntar(p, "crucero", 1000.0, clave="miedo")
    d = charla.para_ia(p, "Tranquila, Rosa")
    assert any(x.startswith("4A Rosa Díaz: mujer, 40 años, Nervioso") for x in d["a_bordo"])
    assert "4A Rosa Díaz" in d["pregunta_pendiente"]
    p.anuncio_voz("Rosa, si quiere le mando un tinto", fase="crucero")
    p.ult_t += 60
    txt = charla.lineas_ia(charla.para_ia(p, "¿Ya se tomó el tinto?"))
    assert "Capitán a 4A: Rosa, si quiere le mando un tinto" in txt and "pregunta de" not in txt


def test_la_ia_elige_asiento_y_uno_inventado_no_vale():
    p = cabina(TRES)
    ia = pasajeros._parsear_respuesta_ia({"intencion": "broma_casual_random", "delta_humor": 3, "reacciones": [
        {"asiento": "9f", "personalidad": "turista", "tono": "bien", "texto": "¡Qué risa, capitán!"},
        {"asiento": "88Z", "personalidad": "ejecutivo", "tono": "bien", "texto": "Yo sigo en mi correo."}]})
    r = p.anuncio_voz("Les cuento un chiste", modo="ia", ia_res=ia, fase="crucero")
    assert [x["asiento"] for x in r["reacciones"]] == ["9F", "7C"]


def test_frases_propias_sin_cifras_ni_gente_que_no_va():
    p = cabina(TRES)
    p.charla["propias"] = charla.leer_propias(p, {"frases": [
        {"momento": "crucero_largo", "asiento": "9F", "texto": "Mi abuela me espera con sancocho."},
        {"momento": "crucero_largo", "asiento": "9F", "texto": "Vamos a 35000 pies de altura."},
        {"momento": "crucero_largo", "asiento": "9F", "texto": "Otra vez turbulencia, qué cosa."},
        {"momento": "crucero_largo", "asiento": "50Z", "texto": "Yo no voy en este avión."},
        {"momento": "otra_cosa", "asiento": "9F", "texto": "Esto no tiene momento."}, "basura"]})
    c = p._emitir_espontaneo("crucero_largo", 1000.0)
    assert c[0]["texto"].startswith("Mi abuela") and c[0]["clave"] == "esp_crucero_largo" and c[0]["asiento"] == "9F"
    assert charla.frase_propia(p, "crucero_largo") is None
    assert charla.leer_propias(p, ["nada"]) == {}


def test_pide_las_frases_una_sola_vez_por_vuelo(monkeypatch):
    p, pedidos = cabina(TRES), []
    monkeypatch.setattr(pasajeros, "_config_ia_voz", lambda: ("groq", "x"))
    monkeypatch.setattr(pasajeros, "pedir_json_ia", lambda s, m, **k: pedidos.append(m) or {"frases": [
        {"momento": "silencio_piloto", "asiento": "7C", "texto": "Voy a una boda y ni conozco a los novios."}]})
    candado, ctx = threading.Lock(), {"origen": "Medellín", "destino": "Cali"}
    assert charla.preparar(p, "puerta", ctx, candado) is None
    charla.preparar(p, "rodaje_salida", ctx, candado).join(5)
    assert charla.preparar(p, "crucero", ctx, candado) is None
    assert len(pedidos) == 1 and "Medellín a Cali" in pedidos[0] and p.charla["propias"]["silencio_piloto"]


def test_sobrevive_a_reiniciar_la_app_y_no_pasa_a_otro_vuelo():
    p = cabina(TRES)
    charla.preguntar(p, "crucero", 1000.0, clave="miedo")
    assert pickle.loads(pickle.dumps(p.charla)) == p.charla
    p.reiniciar_para_ruta_nueva()
    assert p.charla == charla.nueva()
