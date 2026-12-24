"""Fase 0, en reemplazo provisional de 0.3a/0.6: vuelos SIMULADOS con el mismo formato
del grabador, para armar y probar el detector de fases (Fase 1.2) sin abrir MSFS.

OJO: son datos inventados con una física muy simple (no son mediciones). Sirven para que
el código funcione de punta a punta; los umbrales finos se ajustan después con
grabaciones reales (`grabador.py`). Los archivos salen con el prefijo SIMULADO-.

Cada fila trae además `fase_verdad`: la fase en la que de verdad está el vuelo simulado,
para comparar contra lo que diga el detector.

    python tools/fase0/simular_vuelo.py --todos            # los 5 ejemplos
    python tools/fase0/simular_vuelo.py --escenario motor_y_al_aire --rate-crucero 4
Escenarios: normal, motor_y_al_aire (go-around y segunda aproximación), rebote.
"""

import argparse
import csv
import math
import os
import random
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import grabador  # noqa: E402  (mismas columnas que una grabación real)

SALIDAS = os.path.join(AQUI, "salidas", "simulados")
COLUMNAS = grabador.COLUMNAS + ["fase_verdad"]

# Medellín (SKRG) -> Bogotá (SKBO): ~115 NM, los dos aeropuertos altos. Un tramo
# típico de los que vuela el usuario.
SKRG = (6.1645, -75.4231, 7025.0)
SKBO = (4.7016, -74.1469, 8360.0)
# Medellín -> Cartagena (SKCG, a nivel del mar): ~260 NM, con crucero largo para ver el 4x.
SKCG = (10.4424, -75.5130, 4.0)

FASES = ["parqueado", "taxi_salida", "despegue", "ascenso", "crucero", "descenso",
         "aproximacion", "motor_y_al_aire", "toque", "frenado", "taxi_llegada", "parqueado_llegada"]


# ----------------------------------------------------------------------------
# Geometría
# ----------------------------------------------------------------------------

def distancia_nm(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 3440.065 * math.asin(math.sqrt(h))


def rumbo(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def avanzar(lat, lon, rumbo_g, nm):
    d = nm / 3440.065
    la1, lo1, r = math.radians(lat), math.radians(lon), math.radians(rumbo_g)
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(r))
    lo2 = lo1 + math.atan2(math.sin(r) * math.sin(d) * math.cos(la1),
                           math.cos(d) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), math.degrees(lo2)


# ----------------------------------------------------------------------------
# Simulación
# ----------------------------------------------------------------------------

def simular(escenario="normal", rate_crucero=1.0, toque_fpm=-160.0, crucero_ft=24000.0,
            semilla=1, origen=SKRG, destino=SKBO, hz=4.0):
    """Devuelve la lista de filas (dicts con COLUMNAS) de un vuelo completo."""
    rnd = random.Random(semilla)
    dt_real = 1.0 / hz
    lat, lon, elev_o = origen
    elev_d = destino[2]
    d_total = distancia_nm(origen, destino)
    alt = elev_o
    gs = ias = vs = 0.0
    hdg = rumbo(origen, destino)
    fase = "parqueado"
    t_fase = 0.0            # segundos de sim en la fase actual
    t_sim = 0.0
    t_pc = 1_800_000_000.0  # época fija: el archivo sale igual con la misma semilla
    t0 = t_pc
    fuel = 5000.0
    recorrido = 0.0
    motores = False
    tren = 1.0
    aterrizaje = None
    ya_hizo_go_around = False
    rebote_hecho = False
    alejarse_hasta = None   # t_sim hasta el que vuela alejándose (go-around)
    vs_flare = None         # vs al empezar el flare (a 30 ft)
    filas = []

    def terreno():
        # Terreno lineal entre los dos aeropuertos: sin montañas (alcanza para fases).
        f = min(1.0, max(0.0, recorrido / d_total))
        return elev_o + (elev_d - elev_o) * f

    def cambiar(nueva):
        nonlocal fase, t_fase
        fase, t_fase = nueva, 0.0

    while True:
        fase_paso = fase  # la fase con la que se calcula este paso (y su sim rate)
        rate = rate_crucero if fase == "crucero" else 1.0
        dt = dt_real * rate
        restante = distancia_nm((lat, lon), destino)
        agl = max(0.0, alt - terreno())

        # --- lógica por fase -------------------------------------------------
        if fase == "parqueado":
            motores = t_fase > 45
            if t_fase > 90:
                cambiar("taxi_salida")
        elif fase == "taxi_salida":
            gs = min(15.0, gs + 1.5 * dt) if t_fase < 230 else max(0.0, gs - 3 * dt)
            ias = gs
            if t_fase > 240:
                cambiar("despegue")
        elif fase == "despegue":
            ias = min(150.0, ias + 3.2 * dt)
            gs = ias
            if ias >= 150.0:
                vs = 1800.0
                cambiar("ascenso")
        elif fase == "ascenso":
            if agl > 100:
                tren = 0.0
            objetivo_vs = 2500.0 if alt < 18000 else 1500.0
            vs += (objetivo_vs - vs) * min(1.0, dt / 5)
            ias = min(250.0 if alt < 10000 + elev_o else 290.0, ias + 2 * dt)
            gs = ias * (1 + alt / 1000 * 0.018)
            if alt >= crucero_ft:
                alt, vs = crucero_ft, 0.0
                cambiar("crucero")
        elif fase == "crucero":
            vs = rnd.gauss(0, 20)
            ias = 290.0
            gs = ias * (1 + alt / 1000 * 0.018)
            dist_desc = (alt - elev_d) / 1000 * 3 + 10  # regla del 3:1 hasta 10 NM
            if restante <= dist_desc:
                cambiar("descenso")
        elif fase == "descenso":
            ias = max(220.0, ias - 1 * dt)
            gs = ias * (1 + alt / 1000 * 0.018)
            # Llegar a 3000 ft sobre el destino justo a 10 NM (si no, la "aproximación"
            # dura 20 minutos a 140 kt).
            minutos = max(restante - 10, 0.5) / gs * 60
            objetivo_vs = max(-2500.0, min(-500.0, -(alt - (elev_d + 3000)) / minutos))
            vs += (objetivo_vs - vs) * min(1.0, dt / 5)
            if restante < 11 or (alt <= elev_d + 3000 and restante < 15):
                cambiar("aproximacion")
        elif fase == "aproximacion":
            ias = max(140.0, ias - 1.5 * dt)
            gs = ias * (1 + alt / 1000 * 0.018)
            if restante < 10:
                tren = 1.0
            # Senda de 3°: lo que falta de altura repartido en lo que falta de distancia.
            if alejarse_hasta is None:
                senda = -gs * 101.27 * math.tan(math.radians(3.0))
                objetivo = (elev_d - alt) / max(restante, 0.3) * gs / 60.0
                vs = max(min(objetivo, -200.0), senda * 1.6)
            if agl < 30:
                # Flare: la vs va de la de la senda a la del toque pedida según baja.
                if vs_flare is None:
                    vs_flare = vs
                vs = toque_fpm + (vs_flare - toque_fpm) * (agl / 30.0)
            else:
                vs_flare = None
            if (escenario == "motor_y_al_aire" and not ya_hizo_go_around and agl < 200
                    and restante < 2):
                ya_hizo_go_around = True
                vs_flare = None
                cambiar("motor_y_al_aire")
            elif agl <= 0.5 and restante < 2:
                aterrizaje = {"fpm": int(round(vs)), "ias": int(round(ias)), "t": t_pc}
                alt, vs = terreno(), 0.0
                cambiar("toque")
        elif fase == "motor_y_al_aire":
            vs += (1500.0 - vs) * min(1.0, dt / 3)
            ias = min(170.0, ias + 2 * dt)
            gs = ias * (1 + alt / 1000 * 0.018)
            if agl > 200:
                tren = 0.0
            if alt >= elev_d + 3000:
                vs = 0.0
                alejarse_hasta = t_sim + 150  # se aleja y vuelve: segunda aproximación
                cambiar("aproximacion")
        elif fase == "toque":
            gs = ias = max(0.0, ias - 4 * dt)
            if escenario == "rebote" and not rebote_hecho and 0.5 < t_fase < 1.0:
                rebote_hecho = True
                vs = 400.0   # se despega un poco de la pista...
            if t_fase > 1.0 and vs > 0:
                vs -= 900 * dt  # ...y vuelve a caer
            if alt <= terreno() and vs < 0:
                alt, vs = terreno(), 0.0
            if t_fase > 4:
                cambiar("frenado")
        elif fase == "frenado":
            gs = ias = max(18.0, gs - 4 * dt)
            if gs <= 18.0:
                cambiar("taxi_llegada")
        elif fase == "taxi_llegada":
            gs = ias = 15.0 if t_fase < 170 else max(0.0, gs - 3 * dt)
            if t_fase > 180:
                gs = ias = 0.0
                cambiar("parqueado_llegada")
        elif fase == "parqueado_llegada":
            motores = t_fase < 30
            if t_fase > 120:      # a x8 son 15 s de verdad: lo que tarda en saberse que es la puerta
                break

        # --- integrar --------------------------------------------------------
        if alejarse_hasta is not None and t_sim < alejarse_hasta:
            hdg = (rumbo((lat, lon), destino) + 180) % 360
            vs = 0.0
        else:
            if alejarse_hasta is not None:
                alejarse_hasta = None
            if fase not in ("parqueado", "parqueado_llegada"):
                hdg = rumbo((lat, lon), destino) if restante > 0.2 else hdg
        en_tierra = fase in ("parqueado", "taxi_salida", "despegue", "frenado",
                             "taxi_llegada", "parqueado_llegada") or (
                                 fase == "toque" and alt <= terreno() and vs <= 0)
        if not en_tierra:
            alt += vs / 60.0 * dt
        avance = gs * dt / 3600.0
        lat, lon = avanzar(lat, lon, hdg, avance)
        recorrido += avance
        flujo = 0.0 if not motores else (300.0 if en_tierra else 850.0)
        fuel -= flujo * dt / 3600.0
        t_sim += dt
        t_fase += dt
        t_pc += dt_real

        en_vuelo = fase in ("despegue", "ascenso", "crucero", "descenso", "aproximacion",
                            "motor_y_al_aire", "toque")
        estado = {
            "connected": True, "pausado": False, "sim_rate": rate, "reloj_sim": 36000 + t_sim,
            "lat": round(lat, 6), "lon": round(lon, 6),
            "alt": round(alt + rnd.gauss(0, 2), 1), "agl": round(max(0.0, alt - terreno()), 1),
            "heading": round(hdg, 1), "bank": 0.0,
            "gs": round(max(0.0, gs + rnd.gauss(0, 0.5 if gs > 1 else 0)), 1),
            "ias": round(max(0.0, ias), 1), "vs": round(vs + rnd.gauss(0, 15 if not en_tierra else 0), 0),
            "mach": round(ias * (1 + alt / 1000 * 0.018) / 661.0, 3),
            "on_ground": en_tierra, "gear_pct": tren,
            "local_time": 36000 + t_sim, "zulu_time": 36000 + t_sim + 5 * 3600, "zulu_dia": 200,
            "fuel_gal": round(fuel, 1), "fuel_flow_gph": flujo, "motores": 2 if motores else 0,
            "aircraft": "SIMULADO A320 (Fase 0)", "ac_icao": "A20N", "ac_mtow_lb": 174165,
            "eng_type": 1, "eng_count": 2,
            "distance_nm": round(recorrido, 2), "max_alt": crucero_ft, "elapsed_min": 0,
            "lights": {"beacon": motores, "nav": True, "strobe": en_vuelo,
                       "landing": en_vuelo and alt < 10000 + elev_o,
                       "taxi": fase in ("taxi_salida", "taxi_llegada")},
            "aterrizaje": aterrizaje,
        }
        fila = grabador.fila_desde_estado(estado, t_pc, t0)
        fila["fase_verdad"] = fase_paso
        filas.append(fila)
        if t_sim > 6 * 3600:  # por si una combinación rara no termina nunca
            raise RuntimeError("la simulación no terminó (escenario %s)" % escenario)
    return filas


def guardar(filas, ruta):
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        w.writeheader()
        w.writerows(filas)


EJEMPLOS = [
    ("SIMULADO-normal-1x.csv", dict(escenario="normal", rate_crucero=1)),
    ("SIMULADO-cartagena-1x.csv", dict(escenario="normal", rate_crucero=1, semilla=2,
                                       destino=SKCG, crucero_ft=33000)),
    ("SIMULADO-cartagena-4x.csv", dict(escenario="normal", rate_crucero=4, semilla=2,
                                       destino=SKCG, crucero_ft=33000)),
    ("SIMULADO-motor_y_al_aire.csv", dict(escenario="motor_y_al_aire", semilla=3)),
    ("SIMULADO-rebote-duro.csv", dict(escenario="rebote", toque_fpm=-480, semilla=4)),
]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--todos", action="store_true", help="generar los 5 ejemplos")
    p.add_argument("--escenario", default="normal", choices=["normal", "motor_y_al_aire", "rebote"])
    p.add_argument("--rate-crucero", type=float, default=1.0)
    p.add_argument("--toque-fpm", type=float, default=-160.0)
    p.add_argument("--semilla", type=int, default=1)
    p.add_argument("--salida", default=None)
    args = p.parse_args()
    trabajos = EJEMPLOS if args.todos else [(
        args.salida or "SIMULADO-%s-%gx.csv" % (args.escenario, args.rate_crucero),
        dict(escenario=args.escenario, rate_crucero=args.rate_crucero,
             toque_fpm=args.toque_fpm, semilla=args.semilla))]
    for nombre, kw in trabajos:
        filas = simular(**kw)
        ruta = nombre if os.path.isabs(nombre) else os.path.join(SALIDAS, nombre)
        guardar(filas, ruta)
        fases = []
        for f in filas:
            if not fases or fases[-1] != f["fase_verdad"]:
                fases.append(f["fase_verdad"])
        ultimo = filas[-1]
        print("%s: %d filas (%.0f min reales), toque %s fpm\n   %s"
              % (ruta, len(filas), ultimo["t_rel"] / 60, ultimo["aterrizaje_fpm"], " -> ".join(fases)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
