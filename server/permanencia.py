"""Paso 5: Modo Permanencia (pausa vs. menú vs. desconexión), Save States de jornada (5 slots JSON
aislados por perfil) y Preparativo en menú con checklist automático.

Reglas clave:
- Aislamiento estricto por piloto (server/perfiles.py) y por perfil de vuelo (`carrera` vs.
  `casual_hermano`): nunca mezclar slots, `ultimo_slot_abierto`, fatiga ni reputación.
- Reloj dual: `time.monotonic()` para ventanas de tolerancia y anti-rebote de auto-save;
  reloj de jornada congelado sin penalización al guardar/dormir.
- Cero suposiciones: valores sin telemetría SimConnect en vivo se marcan `estimado=True`.
"""

import json
import os
import threading
import time
from datetime import datetime, timezone

from server import archivos, cabina, core, despacho, flota, pasajeros, perfiles

PERFILES_VALIDOS = ("carrera", "casual_hermano")
MAX_SLOTS = 5
SCHEMA_VERSION = 1
VENTANA_TOLERANCIA_SEG = 20.0
AUTOSAVE_COOLDOWN_SEG = 15.0

SAVES_DIR = os.path.join(core.DATA_DIR, "saves")
lock_saves = threading.Lock()

_permanencia = {
    "estado": "menu_sim",            # en_vuelo | pausa_sim | menu_sim | desconectado_tolerancia
    "ultimo_en_vuelo_mono": None,
    "desconectado_desde_mono": None,
    "ultimo_autosave_mono": None,
    "editado_en_menu": False,
    "campos_editados": [],
    "pausa_acumulada_neutras_seg": 0.0,
    "pausa_desde_mono": None,
}
_preparativos = {}                   # perfil -> último borrador de preparativo


def reiniciar_permanencia():
    """Limpia estado volátil en memoria (para pruebas deterministas)."""
    _permanencia.update(
        estado="menu_sim",
        ultimo_en_vuelo_mono=None,
        desconectado_desde_mono=None,
        ultimo_autosave_mono=None,
        editado_en_menu=False,
        campos_editados=[],
        pausa_acumulada_neutras_seg=0.0,
        pausa_desde_mono=None,
    )
    _preparativos.clear()


def _perfil_seguro(perfil=None):
    p = str(perfil or getattr(cabina._pasajeros, "perfil_vuelo", "carrera") or "carrera").strip().lower()
    return p if p in PERFILES_VALIDOS else "carrera"


def _dir_perfil(perfil, base_dir=None):
    """Carpeta del piloto activo. La del primer piloto es la de siempre (saves/<perfil>): igual
    que en el historial, lo que no dice de quién es, es del primero (perfiles.es_del_perfil).
    Así los guardados anteriores a esto siguen en su lugar sin mover ningún archivo."""
    raiz = base_dir or SAVES_DIR
    datos = perfiles.cargar()
    pid = perfiles.activo(datos)["id"]
    if pid != datos.get("primero"):
        raiz = os.path.join(raiz, "pilotos", pid)
    return os.path.join(raiz, _perfil_seguro(perfil))


def apartar_guardados(pid):
    """Al borrar un piloto: sus guardados no se borran, la carpeta cambia de nombre."""
    origen = os.path.join(SAVES_DIR, "pilotos", pid)
    if os.path.isdir(origen):
        os.replace(origen, "%s-borrado-%d" % (origen, time.time()))


def pilotos():
    """Los que tienen o tuvieron guardados."""
    carpeta = os.path.join(SAVES_DIR, "pilotos")
    return {n.split("-")[0] for n in os.listdir(carpeta)} if os.path.isdir(carpeta) else set()


def _ruta_slot(perfil, slot_id, base_dir=None):
    return os.path.join(_dir_perfil(perfil, base_dir), f"slot_{int(slot_id)}.json")


def _ruta_meta(perfil, base_dir=None):
    return os.path.join(_dir_perfil(perfil, base_dir), "meta.json")


def _escribir_json_atomico(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    archivos.escribir_json(ruta, datos, indent=2)


def _leer_json_seguro(ruta):
    """None = no existe o está dañado. Un fallo pasajero de lectura sube: tomarlo como "libre"
    haría que otro guardado lo pisara."""
    try:
        return archivos.leer_json(ruta)
    except (FileNotFoundError, ValueError):
        return None


def _leer_meta(perfil, base_dir=None):
    m = _leer_json_seguro(_ruta_meta(perfil, base_dir))
    return m if isinstance(m, dict) else {"ultimo_slot_abierto": None}


def _guardar_meta(perfil, meta, base_dir=None):
    _escribir_json_atomico(_ruta_meta(perfil, base_dir), meta)


def _norm_avion(avion_icao):
    raw = str(avion_icao or "").strip().upper()
    if not raw:
        return ""
    cod, _ = despacho._tipo_avion_info(raw)
    return (cod or flota.normalizar_tipo(raw, "") or raw).upper()


def _badge_estado(estado):
    return {
        "en_vuelo": "En vuelo",
        "pausa_sim": "Pausa en simulador",
        "menu_sim": "En menú / Permanencia",
        "desconectado_tolerancia": "Sin enlace SimConnect",
    }.get(estado, "Sin enlace SimConnect")


# ---------------------------------------------------------------------------
# 1. Modo Permanencia (pausa vs. menú vs. desconexión)
# ---------------------------------------------------------------------------

def actualizar_permanencia(estado_sim=None, ahora_mono=None, tolerancia_seg=VENTANA_TOLERANCIA_SEG,
                           editado_en_menu=None, campos_editados=None, est_despacho=None,
                           perfil=None, base_dir=None):
    """Clasifica el estado del simulador sin perder la jornada:
      - en_vuelo: conectado con posición real y sin pausa.
      - pausa_sim: simulador pausado dentro de la partida (NO es menú, NO resetea, NO auto-guarda).
      - desconectado_tolerancia: caída breve (< tolerancia_seg en time.monotonic()).
      - menu_sim: en menú principal / permanencia; dispara auto-save anti-rebote si venía de jornada activa.
    """
    est = estado_sim or {}
    ahora = time.monotonic() if ahora_mono is None else float(ahora_mono)
    prev = _permanencia["estado"]
    conectado = bool(est.get("connected"))
    lat, lon = est.get("lat"), est.get("lon")
    # Mismo margen que la página (handleState): en el menú MSFS da una posición cercana a 0,0
    null_island = (lat is None or lon is None or (abs(float(lat or 0)) < 0.5 and abs(float(lon or 0)) < 0.5))
    # `pausado` es la clave real de `state`; las otras son de quien llame con datos propios
    en_pausa = bool(est.get("pausado") or est.get("paused") or est.get("active_pause") or est.get("en_pausa"))
    en_menu_exp = bool(est.get("in_menu") or est.get("en_menu"))

    autosave_info = None
    if conectado and not null_island and not en_menu_exp:
        _permanencia["desconectado_desde_mono"] = None
        if en_pausa:
            if _permanencia["pausa_desde_mono"] is None:
                _permanencia["pausa_desde_mono"] = ahora
            _permanencia["estado"] = "pausa_sim"
        else:
            if _permanencia["pausa_desde_mono"] is not None:
                _permanencia["pausa_acumulada_neutras_seg"] += max(0.0, ahora - _permanencia["pausa_desde_mono"])
                _permanencia["pausa_desde_mono"] = None
            _permanencia["estado"] = "en_vuelo"
            _permanencia["ultimo_en_vuelo_mono"] = ahora
    else:
        if _permanencia["pausa_desde_mono"] is not None:
            _permanencia["pausa_acumulada_neutras_seg"] += max(0.0, ahora - _permanencia["pausa_desde_mono"])
            _permanencia["pausa_desde_mono"] = None
        if en_menu_exp:
            _permanencia["estado"] = "menu_sim"
        else:
            if _permanencia["desconectado_desde_mono"] is None:
                _permanencia["desconectado_desde_mono"] = ahora
            transcurrido = ahora - _permanencia["desconectado_desde_mono"]
            if prev == "en_vuelo" and transcurrido < float(tolerancia_seg):
                _permanencia["estado"] = "desconectado_tolerancia"
            else:
                _permanencia["estado"] = "menu_sim"

    if editado_en_menu is not None:
        _permanencia["editado_en_menu"] = bool(editado_en_menu)
    if campos_editados:
        actuales = list(_permanencia["campos_editados"])
        for c in campos_editados:
            if c and c not in actuales:
                actuales.append(str(c))
        _permanencia["campos_editados"] = actuales
        _permanencia["editado_en_menu"] = True

    # Auto-guardado SOLO al entrar a menu_sim desde una jornada activa (NUNCA desde pausa_sim)
    if _permanencia["estado"] == "menu_sim" and prev in ("en_vuelo", "desconectado_tolerancia"):
        dsp = est_despacho if est_despacho is not None else despacho.cargar()
        ult_as = _permanencia["ultimo_autosave_mono"]
        if despacho.viaje_activo(dsp) and (ult_as is None or (ahora - ult_as) >= AUTOSAVE_COOLDOWN_SEG):
            autosave_info = guardar_slot(
                perfil=perfil, etiqueta="Auto-guardado en menú",
                es_autosave=True, estado_sim=est, est_despacho=dsp,
                base_dir=base_dir, ahora_mono=ahora,
            )

    return {
        "estado": _permanencia["estado"],
        "badge": _badge_estado(_permanencia["estado"]),
        "editado_en_menu": bool(_permanencia["editado_en_menu"]),
        "campos_editados": list(_permanencia["campos_editados"]),
        "pausa_acumulada_neutras_seg": round(_permanencia["pausa_acumulada_neutras_seg"], 1),
        "autosave": autosave_info,
    }


def registrar_edicion(editado_en_menu=None, campos_editados=None):
    """Lo único que la página sabe y el servidor no: qué se tocó en el Hub."""
    if editado_en_menu is not None:
        _permanencia["editado_en_menu"] = bool(editado_en_menu)
    for c in campos_editados or []:
        if c and str(c) not in _permanencia["campos_editados"]:
            _permanencia["campos_editados"] = _permanencia["campos_editados"] + [str(c)]
            _permanencia["editado_en_menu"] = True


def guardar_al_cerrar(estado_sim=None):
    """MSFS se cerró y la app también se va a cerrar: guarda la jornada si queda algo por volar."""
    est = despacho.cargar()
    if not despacho.viaje_activo(est):
        return None
    return guardar_slot(etiqueta="Auto-guardado al cerrar MSFS", es_autosave=True,
                        estado_sim=estado_sim, est_despacho=est)


def estado_permanencia():
    return {
        "estado": _permanencia["estado"],
        "badge": _badge_estado(_permanencia["estado"]),
        "editado_en_menu": bool(_permanencia["editado_en_menu"]),
        "campos_editados": list(_permanencia["campos_editados"]),
        "pausa_acumulada_neutras_seg": round(_permanencia["pausa_acumulada_neutras_seg"], 1),
    }


# ---------------------------------------------------------------------------
# 2. Save State de jornada en JSON (hasta 5 slots por perfil)
# ---------------------------------------------------------------------------

def _construir_save_dict(perfil, slot_id, etiqueta, es_autosave, estado_sim, est_despacho):
    est_dsp = est_despacho if est_despacho is not None else despacho.cargar()
    ctx = cabina.contexto(estado_sim or {}, est_dsp)
    tr = cabina.obtener_turnaround(estado_sim=estado_sim or {}, est_despacho=est_dsp)
    v = (est_dsp or {}).get("viaje") or {}
    tramos = list(v.get("tramos") or [])
    idx = int((est_dsp or {}).get("tramo", 0) or 0)
    t_act = tramos[idx] if (0 <= idx < len(tramos)) else (tramos[-1] if tramos else {})
    rj = tr.get("resumen_jornada") or v.get("resumen_jornada") or {}

    avion_cod = _norm_avion(v.get("tipo") or ctx.get("tipo") or (estado_sim or {}).get("ac_icao"))
    aero_slug = v.get("aerolinea") or ctx.get("slug")
    aero_icao = v.get("aerolinea_icao") or despacho.SLUG_A_AEROLINEA_ICAO.get(aero_slug) or (aero_slug or "").upper()
    orig = t_act.get("origen") or ctx.get("origen_icao") or ""
    dest = t_act.get("destino") or ctx.get("destino_icao") or ""
    horas_srv = rj.get("horas_servicio_estimadas")
    if horas_srv is None:
        horas_srv = ctx.get("horas_servicio_estimadas") or 0.0

    with cabina.lock_cabina:
        p = cabina._pasajeros
        animo_prom = round(p.humor, 1)
        motivo_des = p.motivo_desembarque
        ult_cmd = dict(p.ultimo_comando_voz) if isinstance(p.ultimo_comando_voz, dict) else None
        mem_res = {
            "total_anuncios": len(p.memoria_anuncios),
            "hechos_confirmados": list(p.hechos_confirmados[-6:]),
            "numero_tramo": p.numero_tramo,
            "nivel_fatiga": round(float(p.nivel_fatiga or 0.0), 2),
        }

    pax_tr = tr["pasajeros"]
    comb_tr = tr["combustible"]
    return {
        "schema_version": SCHEMA_VERSION,
        "perfil": perfil,
        "slot_id": int(slot_id),
        "etiqueta": (etiqueta or f"Jornada {orig}-{dest}".strip("-")).strip(),
        "guardado_en_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "es_autosave": bool(es_autosave),
        "estado_sim_al_guardar": _permanencia["estado"],
        "jornada": {
            "modo_jornada": tr.get("modo_jornada") or "dia_normal",
            "indice_tramo_jornada": tr.get("indice_tramo_jornada") or (idx + 1 if tramos else 0),
            "total_tramos_jornada": tr.get("total_tramos_jornada") or len(tramos),
            "fin_jornada": bool(tr.get("fin_jornada")),
            "motivo_fin_jornada": tr.get("motivo_fin_jornada"),
            "horas_servicio_estimadas": float(horas_srv or 0.0),
            "hora_inicio_sim": rj.get("hora_inicio"),
            "hora_fin_estimada": rj.get("hora_fin_estimada"),
            "nivel_fatiga_final": float(rj.get("nivel_fatiga_final") if rj.get("nivel_fatiga_final") is not None else mem_res["nivel_fatiga"]),
            "resumen_jornada": rj,
        },
        "aeronave_y_ruta": {
            "avion_icao": avion_cod,
            "aerolinea_icao": aero_icao,
            "aerolinea_slug": aero_slug,
            "origen_icao": orig,
            "destino_icao": dest,
            "origen_plan": ctx.get("origen_plan") or v.get("origen_plan") or v.get("origen_fuente", "despacho"),
            "motivo_asignacion": ctx.get("motivo_asignacion") or t_act.get("motivo_asignacion") or "fallback_general",
            "aviso_compatibilidad": ctx.get("aviso_compatibilidad"),
        },
        "cabina_y_pasajeros": {
            "fase_vuelo": cabina.cabina.get("fase") or "tierra",
            "cinturones": bool(cabina._vuelo.get("cinturones")),
            "pasajeros_a_bordo": pax_tr["pasajeros_a_bordo"],
            "pasajeros_desembarcan": pax_tr["pasajeros_desembarcan"],
            "pasajeros_conexion": pax_tr["pasajeros_conexion"],
            "pasajeros_embarcan_nuevos": pax_tr["pasajeros_embarcan_nuevos"],
            "total_manifiesto_siguiente": pax_tr["total_manifiesto_siguiente"],
            "animo_promedio": animo_prom,
            "motivo_desembarque": motivo_des,
            "ultimo_comando_voz": ult_cmd,
            "memoria_anuncios_resumen": mem_res,
        },
        "turnaround_y_pesos": {
            "etapa_turnaround": tr["etapa"],
            "combustible_actual_kg": comb_tr["combustible_actual_kg"],
            "combustible_objetivo_kg": comb_tr["combustible_objetivo_kg"],
            "delta_combustible_kg": comb_tr["delta_combustible_kg"],
            "combustible_estimado": bool(comb_tr["estimado"]),
            # Lo que fijó el usuario (None = calculado): solo eso vuelve como fijado al cargar
            "combustible_fijado_kg": cabina._turnaround.get("combustible_objetivo_override"),
            "peso_estimado_kg": comb_tr["peso_estimado_kg"],
            "listas_verificacion": dict(tr["listas_verificacion"]),
            "editado_en_menu": bool(_permanencia["editado_en_menu"]),
        },
        "reloj_congelado": {
            "servicio_acumulado_seg": round(float(horas_srv or 0.0) * 3600.0, 1),
            "pausa_acumulada_neutras_seg": round(float(_permanencia["pausa_acumulada_neutras_seg"]), 1),
            "nota_reloj": "congelado_sin_penalizacion",
            "hora_sim": (estado_sim or {}).get("local_time"),
        },
        "_despacho_snapshot": json.loads(json.dumps(est_dsp or {})),
    }


def _resumen_slot(data, ultimo_slot):
    j = data.get("jornada") or {}
    ar = data.get("aeronave_y_ruta") or {}
    tp = data.get("turnaround_y_pesos") or {}
    idx = int(j.get("indice_tramo_jornada") or 0)
    tot = int(j.get("total_tramos_jornada") or 0)
    tramo_pend = min(idx + 1, tot) if (tp.get("etapa_turnaround") != "llegada_cerrada" and idx < tot) else idx
    return {
        "slot_id": data.get("slot_id"),
        "perfil": data.get("perfil"),
        "etiqueta": data.get("etiqueta"),
        "guardado_en_utc": data.get("guardado_en_utc"),
        "es_autosave": bool(data.get("es_autosave")),
        "modo_jornada": j.get("modo_jornada"),
        "indice_tramo_jornada": idx,
        "total_tramos_jornada": tot,
        "tramo_pendiente": tramo_pend,
        "avion_icao": ar.get("avion_icao"),
        "aerolinea_icao": ar.get("aerolinea_icao"),
        "origen_icao": ar.get("origen_icao"),
        "destino_icao": ar.get("destino_icao"),
        "horas_servicio_estimadas": j.get("horas_servicio_estimadas"),
        "nivel_fatiga_final": j.get("nivel_fatiga_final"),
        "delta_combustible_kg": tp.get("delta_combustible_kg"),
        "etapa_turnaround": tp.get("etapa_turnaround"),
        "es_ultimo_abierto": (data.get("slot_id") == ultimo_slot),
    }


def listar_slots(perfil=None, base_dir=None):
    """Lista hasta 5 slots del perfil indicado con metadata QOF y ultimo_slot_abierto."""
    p = _perfil_seguro(perfil)
    with lock_saves:
        meta = _leer_meta(p, base_dir)
        ultimo = meta.get("ultimo_slot_abierto")
        slots = []
        for sid in range(1, MAX_SLOTS + 1):
            d = _leer_json_seguro(_ruta_slot(p, sid, base_dir))
            if isinstance(d, dict) and d.get("perfil") == p:
                slots.append(_resumen_slot(d, ultimo))
    return {
        "ok": True,
        "perfil": p,
        "capacidad_maxima": MAX_SLOTS,
        "ultimo_slot_abierto": ultimo,
        "slots": slots,
    }


def guardar_slot(perfil=None, slot_id=None, etiqueta=None, es_autosave=False,
                 estado_sim=None, est_despacho=None, base_dir=None, ahora_mono=None):
    """Guarda el estado actual en slot 1..5 (o rota el auto-save/slot más antiguo si están los 5 llenos)."""
    p = _perfil_seguro(perfil)
    ahora = time.monotonic() if ahora_mono is None else float(ahora_mono)
    if es_autosave:
        ult_as = _permanencia.get("ultimo_autosave_mono")
        if ult_as is not None and (ahora - ult_as) < AUTOSAVE_COOLDOWN_SEG:
            return {
                "ok": True,
                "perfil": p,
                "omitido_anti_rebote": True,
                "slot_id": None,
                "slot_rotado": None,
            }
        _permanencia["ultimo_autosave_mono"] = ahora
    slot_rotado = None
    with lock_saves:
        if slot_id is not None:
            sid = int(slot_id)
            if sid < 1 or sid > MAX_SLOTS:
                raise ValueError(f"slot_id inválido: debe estar entre 1 y {MAX_SLOTS}.")
        else:
            existentes = {}
            for i in range(1, MAX_SLOTS + 1):
                d = _leer_json_seguro(_ruta_slot(p, i, base_dir))
                if isinstance(d, dict):
                    existentes[i] = d
            libres = [i for i in range(1, MAX_SLOTS + 1) if i not in existentes]
            autos = [i for i, d in existentes.items() if d.get("es_autosave")]
            if autos and (es_autosave or not libres):
                # El auto-guardado reusa su lugar: si no, uno solo llenaba los cinco
                sid = slot_rotado = min(autos, key=lambda i: (existentes[i].get("guardado_en_utc") or "", i))
            elif libres:
                sid = libres[0]
            else:
                # Cinco guardados a mano: ninguno se pisa sin que lo elija el usuario
                return {
                    "ok": False, "status": 409, "codigo": "slots_llenos", "perfil": p, "slot_id": None,
                    "slot_rotado": None,
                    "motivo": "Los %d guardados están ocupados: elige cuál reemplazar o borra uno." % MAX_SLOTS,
                }

        datos = _construir_save_dict(p, sid, etiqueta, es_autosave, estado_sim, est_despacho)
        _escribir_json_atomico(_ruta_slot(p, sid, base_dir), datos)
        meta = _leer_meta(p, base_dir)
        if not es_autosave or meta.get("ultimo_slot_abierto") is None:
            meta["ultimo_slot_abierto"] = sid
            _guardar_meta(p, meta, base_dir)

    return {
        "ok": True,
        "perfil": p,
        "slot_id": sid,
        "slot_rotado": slot_rotado,
        "slot": datos,
    }


def _correr_horarios(est, hora_guardada, hora_actual):
    """Reloj congelado: la hora del sim que pasó entre guardar y cargar no es atraso. Corre los
    horarios de los tramos que faltan volar."""
    if hora_guardada is None or hora_actual is None:
        return
    dif = float(hora_actual) - float(hora_guardada)
    for t in ((est.get("viaje") or {}).get("tramos") or [])[int(est.get("tramo", 0) or 0):]:
        for k in ("std", "sta"):
            if t.get(k) is not None:
                t[k] = int((float(t[k]) + dif) % 86400)


def cargar_slot(slot_id, perfil=None, avion_icao_actual=None, solo_lectura=False,
                guardar_despacho=True, base_dir=None, hora_sim=None):
    """Restaura un save state del perfil validando estrictamente que coincida el `avion_icao`.
    Si el avión difiere, devuelve conflicto_avion=True sin mutar ningún estado."""
    p = _perfil_seguro(perfil)
    try:
        sid = int(slot_id)
    except (TypeError, ValueError):
        return {"ok": False, "status": 400, "motivo": "slot_id inválido."}
    if sid < 1 or sid > MAX_SLOTS:
        return {"ok": False, "status": 400, "motivo": f"slot_id debe estar entre 1 y {MAX_SLOTS}."}

    with lock_saves:
        datos = _leer_json_seguro(_ruta_slot(p, sid, base_dir))
    if not isinstance(datos, dict) or datos.get("perfil") != p:
        return {"ok": False, "status": 404, "motivo": f"No existe el slot {sid} para el perfil {p}."}

    if solo_lectura:
        return {"ok": True, "solo_lectura": True, "slot": datos}

    av_guardado = _norm_avion((datos.get("aeronave_y_ruta") or {}).get("avion_icao"))
    av_actual = _norm_avion(avion_icao_actual)
    if av_guardado and av_actual and av_guardado != av_actual:
        return {
            "ok": False,
            "status": 409,
            "conflicto_avion": True,
            "avion_esperado": av_guardado,
            "avion_actual": av_actual,
            "motivo": f"Conflicto de avión: el guardado requiere {av_guardado}, pero tienes {av_actual}. Cambia de avión en el simulador para continuar.",
        }

    # Restauración completa (cero penalización de reputación por dormir)
    rc = datos.get("reloj_congelado") or {}
    est_dsp = datos.get("_despacho_snapshot")
    if isinstance(est_dsp, dict) and est_dsp:
        est_dsp = json.loads(json.dumps(est_dsp))
        _correr_horarios(est_dsp, rc.get("hora_sim"), hora_sim)
        if guardar_despacho:
            suya = perfiles.activo(perfiles.cargar()).get("aerolinea")
            del_viaje = (est_dsp.get("viaje") or {}).get("aerolinea")
            if p == "carrera" and suya and del_viaje and suya != del_viaje:
                return {"ok": False, "status": 409, "codigo": "otra_aerolinea",
                        "motivo": "Ese guardado es de %s y ya no trabajas ahí." % (
                            flota.nombre_aerolinea(del_viaje) or del_viaje)}

            def restaurar(actual):
                # Solo el viaje: lo ya volado y los cambios del día son de hoy, no del guardado
                nuevo = dict(est_dsp, **{k: actual[k] for k in ("completados", "dia", "cambios_usados",
                                                                "limite_cambios", "piloto") if k in actual})
                nuevo.pop("vuelo_libre", None)
                despacho.conservar_pausados(nuevo, actual)
                return nuevo, None
            try:
                despacho.mutar(restaurar)
            except OSError:
                return {"ok": False, "status": 503,
                        "motivo": "No se pudo escribir el despacho; no se cambió nada. Intenta de nuevo."}

    j = datos.get("jornada") or {}
    cp = datos.get("cabina_y_pasajeros") or {}
    tp = datos.get("turnaround_y_pesos") or {}
    mem = cp.get("memoria_anuncios_resumen") or {}

    with cabina.lock_cabina:
        pax = cabina._pasajeros
        pax.perfil_vuelo = p
        pax.humor = float(cp.get("animo_promedio") if cp.get("animo_promedio") is not None else pasajeros.HUMOR_BASE)
        pax.nivel_fatiga = float(mem.get("nivel_fatiga") if mem.get("nivel_fatiga") is not None else j.get("nivel_fatiga_final", 0.0))
        pax.numero_tramo = int(mem.get("numero_tramo") or j.get("indice_tramo_jornada") or 1)
        pax.motivo_desembarque = cp.get("motivo_desembarque")
        pax.ultimo_comando_voz = cp.get("ultimo_comando_voz")
        if isinstance(mem.get("hechos_confirmados"), list):
            pax.hechos_confirmados = list(mem["hechos_confirmados"])
        cabina.cabina["fase"] = cp.get("fase_vuelo") or "tierra"

    if guardar_despacho:
        cabina._guardar_config()       # el modo del guardado, también al reiniciar la app
    # El detector se ubica de nuevo con el avión de ahora, pero sin borrar lo que se cargó
    cabina._vuelo.update(cinturones=bool(cp.get("cinturones")), restaurada=True, recargar=True,
                         reinicio_pendiente=False, renovada=tp.get("etapa_turnaround") == "listo_despacho")
    cabina._tramo_volado.update(viaje=None, indice=None)
    # Limpia cooldowns monotónicos volátiles para evitar bloqueos fantasma tras dormir
    cabina._ultimos_comandos_mono.clear()
    # Los guardados viejos no distinguen: solo cuenta como fijado si no era estimado
    fijado = tp.get("combustible_fijado_kg") if "combustible_fijado_kg" in tp else (
        None if tp.get("combustible_estimado") else tp.get("combustible_objetivo_kg"))
    cabina._turnaround.update(
        etapa=tp.get("etapa_turnaround") or "llegada_cerrada",
        duenio=cabina._duenio_escala(est_dsp) if isinstance(est_dsp, dict) else None,
        combustible_objetivo_override=fijado,
        listas_verificacion=dict(tp.get("listas_verificacion") or cabina._turnaround_vacio()["listas_verificacion"]),
        despachado=False,
    )
    _permanencia["pausa_acumulada_neutras_seg"] = float(rc.get("pausa_acumulada_neutras_seg") or 0.0)
    _permanencia["editado_en_menu"] = bool(tp.get("editado_en_menu"))

    with lock_saves:
        meta = _leer_meta(p, base_dir)
        meta["ultimo_slot_abierto"] = sid
        _guardar_meta(p, meta, base_dir)

    return {
        "ok": True,
        "perfil": p,
        "slot_id": sid,
        "ultimo_slot_abierto": sid,
        "slot": datos,
        "reloj_congelado": rc,
    }


def eliminar_slot(slot_id, perfil=None, base_dir=None):
    """Elimina atómicamente `slot_N.json` del perfil indicado sin afectar al otro perfil.
    Si el slot eliminado era `ultimo_slot_abierto`, reasigna al más reciente o None en `meta.json`."""
    if perfil is not None and str(perfil).strip().lower() not in PERFILES_VALIDOS:
        return {"ok": False, "status": 400, "motivo": "Perfil inválido."}
    p = _perfil_seguro(perfil)
    try:
        sid = int(slot_id)
    except (TypeError, ValueError):
        return {"ok": False, "status": 400, "motivo": "slot_id inválido."}
    if sid < 1 or sid > MAX_SLOTS:
        return {"ok": False, "status": 400, "motivo": f"slot_id debe estar entre 1 y {MAX_SLOTS}."}

    with lock_saves:
        ruta = _ruta_slot(p, sid, base_dir)
        if not os.path.isfile(ruta):
            return {"ok": False, "status": 404, "motivo": f"No existe el slot {sid} para el perfil {p}."}
        os.remove(ruta)
        restantes = []
        for i in range(1, MAX_SLOTS + 1):
            d = _leer_json_seguro(_ruta_slot(p, i, base_dir))
            if isinstance(d, dict) and d.get("perfil") == p:
                restantes.append((d.get("guardado_en_utc") or "", i))
        meta = _leer_meta(p, base_dir)
        nuevo_ultimo = meta.get("ultimo_slot_abierto")
        if nuevo_ultimo == sid:
            nuevo_ultimo = max(restantes)[1] if restantes else None
            meta["ultimo_slot_abierto"] = nuevo_ultimo
            _guardar_meta(p, meta, base_dir)

    return {
        "ok": True,
        "perfil": p,
        "slot_eliminado": sid,
        "ultimo_slot_abierto": nuevo_ultimo,
        "slots_restantes": len(restantes),
    }


# ---------------------------------------------------------------------------
# 3. Preparativo en menú (sin telemetría en vivo, con checklist automático)
# ---------------------------------------------------------------------------

def crear_preparativo_menu(origen_icao, destino_icao, aerolinea_icao=None, avion_icao=None,
                           modo_jornada="dia_normal", combustible_objetivo_kg=None,
                           peso_carga_borrador_kg=None, perfil=None, buscar_ap=None):
    """Genera un borrador de preparativo en menú con validación real contra rutas_colombia_2026.txt,
    combustible/peso marcados explícitamente `estimado=True` y checklist automático de 4 ítems."""
    p = _perfil_seguro(perfil)
    buscar_ap = buscar_ap or despacho.aeropuerto
    orig = (origen_icao or "").strip().upper()
    dest = (destino_icao or "").strip().upper()
    if not orig or not dest or orig == dest:
        raise ValueError("Indica origen_icao y destino_icao válidos y distintos.")
    modo = (modo_jornada or "dia_normal").strip().lower()
    if modo not in despacho.MODOS_JORNADA:
        raise ValueError(f"modo_jornada inválido: {modo_jornada}.")

    aero = despacho._normalizar_aerolinea_icao(aerolinea_icao) or (aerolinea_icao or "").strip().upper() or "AVA"
    avion = _norm_avion(avion_icao) or "A320"
    ap_o = buscar_ap(orig)
    ap_d = buscar_ap(dest)
    dist_nm = round(despacho.distancia_nm(ap_o, ap_d), 1) if (ap_o and ap_d) else None

    ev = despacho.evaluar_asignacion_ruta(aero, avion, orig, dest, buscar_ap=buscar_ap, manual=True)
    comb = despacho.calcular_combustible_y_pesos(
        avion, dist_nm, 120, estado_sim={}, combustible_objetivo_override=combustible_objetivo_kg,
    )
    comb["estimado"] = True
    carga_kg = round(float(peso_carga_borrador_kg)) if peso_carga_borrador_kg is not None else 12000
    peso_total_est = round(comb["peso_estimado_kg"] + max(0, carga_kg - 12000))

    nota_pista = ev["detalle"] if not ev["compatible"] else "Ruta y pista compatibles."
    checklist = [
        {"id": "ruta_y_pista", "titulo": f"Origen {orig} y destino {dest} verificados ({nota_pista})", "ok": bool(ev["compatible"]), "nota": nota_pista},
        {"id": "aerolinea_livery", "titulo": f"Aerolínea {aero} y livery alineados ({avion})", "ok": bool(aero and avion), "nota": ev["motivo_asignacion"]},
        {"id": "combustible_borrador", "titulo": f"Combustible borrador {comb['combustible_objetivo_kg']} kg y reservas revisados (estimado)", "ok": True, "estimado": True},
        {"id": "plan_cargado_sim", "titulo": "Plan cargado en MSFS / SimBrief antes de pasar a cabina", "ok": False},
    ]

    borrador = {
        "perfil": p,
        "origen_icao": orig,
        "destino_icao": dest,
        "distancia_nm": dist_nm,
        "aerolinea_icao": aero,
        "avion_icao": avion,
        "modo_jornada": modo,
        "motivo_asignacion": ev["motivo_asignacion"],
        "compatible_pista": bool(ev["compatible"]),
        "aviso_compatibilidad": None if ev["compatible"] else {"codigo": ev["motivo_asignacion"], "detalle": ev["detalle"], "hub_sugerido": ev["hub_sugerido"], "bloqueante": False},
        "combustible_objetivo_kg": comb["combustible_objetivo_kg"],
        "combustible_estimado": True,
        "peso_carga_borrador_kg": carga_kg,
        "peso_estimado_kg": peso_total_est,
        "estimado": True,
        "editado_en_menu": (_permanencia["estado"] == "menu_sim"),
        "checklist": checklist,
    }
    _preparativos[p] = borrador
    if _permanencia["estado"] == "menu_sim":
        _permanencia["editado_en_menu"] = True
    return borrador
