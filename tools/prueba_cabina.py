"""Probar el modo aerolínea SIN abrir MSFS: un avión de mentira que se maneja con botones.

    python tools/prueba_cabina.py          (o iniciar-prueba.bat)

Abre la app normal en el puerto 5001, pero en vez de MSFS le pone un SimConnect falso
(el de tests/simfalso.py) alimentado por un "avión de prueba". Todo lo demás es el código
real: telemetry_loop, el toque de pista, el archivado del vuelo, el despacho, los
anuncios, el crucero vivo y los pasajeros.

En la página del mapa aparece un panel "🧪 Prueba" con botones: volar el tramo del
despacho completo solo (eligiendo cómo aterrizar), ir paso a paso (rodar, despegar,
descender, aterrizar...), cambiar el sim rate y meter eventos (turbulencia, curva
fuerte, rodaje rápido, 300 kt bajo 10.000 ft, pausa).

Los vuelos, el despacho y el modo de los pasajeros van a data/prueba/ (no se mezclan con
el historial de verdad). La flota (data/flota.txt) se copia ahí si existe.
"""
import math
import os
import random
import shutil
import sys
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "tests"))
os.chdir(RAIZ)

import app as appmod  # noqa: E402
import simfalso  # noqa: E402
from flask import jsonify, request, Response  # noqa: E402
from server import cabina, core, despacho, flight_store, flota, navdata  # noqa: E402

PRUEBA_DIR = os.path.join(RAIZ, "data", "prueba")
TICK = 0.1                     # s reales entre pasos del avión


# ----------------------------------------------------------------------------
# Datos aparte: nada de esto toca el historial de verdad
# ----------------------------------------------------------------------------

def aislar_datos():
    os.makedirs(PRUEBA_DIR, exist_ok=True)
    actual = os.path.join(PRUEBA_DIR, "current_flight.json")
    historial = os.path.join(PRUEBA_DIR, "flights_history.json")
    for mod in (core, flight_store, appmod):
        if hasattr(mod, "CURRENT_FILE"):
            setattr(mod, "CURRENT_FILE", actual)
        if hasattr(mod, "HISTORY_FILE"):
            setattr(mod, "HISTORY_FILE", historial)
    flight_store.TRAZAS_DIR = os.path.join(PRUEBA_DIR, "vuelos")
    despacho.ESTADO_FILE = os.path.join(PRUEBA_DIR, "despacho.json")
    flota_real = despacho.FLOTA_FILE
    despacho.FLOTA_FILE = os.path.join(PRUEBA_DIR, "flota.txt")
    if os.path.exists(flota_real) and not os.path.exists(despacho.FLOTA_FILE):
        shutil.copy(flota_real, despacho.FLOTA_FILE)
    cabina.CONFIG_FILE = os.path.join(PRUEBA_DIR, "cabina.json")


# ----------------------------------------------------------------------------
# Geometría
# ----------------------------------------------------------------------------

def dist_nm(a_lat, a_lon, b_lat, b_lon):
    return appmod._haversine_nm(a_lat, a_lon, b_lat, b_lon)


def rumbo(a_lat, a_lon, b_lat, b_lon):
    la1, la2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lon - a_lon)
    x = math.sin(dl) * math.cos(la2)
    y = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def avanzar(lat, lon, hdg, nm):
    r = math.radians(hdg)
    lat2 = lat + (nm / 60.0) * math.cos(r)
    lon2 = lon + (nm / 60.0) * math.sin(r) / max(0.2, math.cos(math.radians(lat)))
    return lat2, lon2


def buscar_aeropuerto(icao):
    a = despacho.aeropuerto(icao, despacho.indice_nav(navdata.NAV.get("airports")))
    if not a:
        return None
    elev = a.get("elev_ft")
    if elev in (None, "") and navdata.NAV.get("ready"):
        x = despacho.indice_nav(navdata.NAV["airports"]).get(icao.upper())
        elev = x and x.get("elev_ft")
    try:
        elev = float(elev)
    except (TypeError, ValueError):
        elev = 0.0
    return {"icao": icao.upper(), "lat": a["lat"], "lon": a["lon"], "elev": elev}


# ----------------------------------------------------------------------------
# El avión de prueba
# ----------------------------------------------------------------------------

TOQUES = {"suave": -130, "firme": -320, "duro": -520, "muy_duro": -720, "rebote": -460,
          "motor_y_al_aire": -150}
T_PUERTA_AUTO = 120.0          # s de sim en la puerta antes de rodar (da para la bienvenida)
NOMBRES = {"puerta": "En la puerta", "puerta_auto": "En la puerta, embarcando", "rodar": "Rodando a la pista", "despegar": "Carrera de despegue",
           "subir": "Subiendo", "crucero": "Crucero", "descender": "Descendiendo",
           "aproximar": "Aproximación final", "flare": "Tocando pista", "al_aire": "Motor y al aire",
           "rebote": "Rebotando", "frenar": "Frenando", "rodar_llegada": "Rodando a la puerta"}


class AvionPrueba:
    def __init__(self, sim):
        self.sim = sim
        self.lock = threading.Lock()
        self.rate = 1.0
        self.local = 9 * 3600.0       # 9:00 hora del sim
        self.abs = 63_000_000_000.0
        self.pausado = False
        self.auto = False
        self.toque = "suave"
        self.ya_al_aire = False
        self.turb_hasta = self.curva_hasta = 0.0
        self.rodaje_rapido = self.v300 = False
        self.titulo, self.icao_tipo, self.mtow = "Airbus A320 Neo", "A20N", 174000.0
        self.cat_kt, self.crucero_ft = 450.0, 30000.0
        self.origen = self.destino = None
        self.fuel = 6000.0
        self.colocar(buscar_aeropuerto("SKRG") or {"icao": "SKRG", "lat": 6.1645, "lon": -75.4231, "elev": 7025.0})

    # -- datos del tramo del despacho --
    def leer_despacho(self):
        est = despacho.cargar()
        if not despacho.viaje_activo(est):
            return None
        v = est["viaje"]
        t = v["tramos"][est.get("tramo", 0)]
        tipo = flota.TIPOS.get(v.get("tipo") or "", {})
        self.titulo = v.get("librea") or (v.get("aerolinea_nombre", "") + " " + v.get("tipo_nombre", ""))
        self.icao_tipo = v.get("tipo") or "A20N"
        self.cat_kt = float(tipo.get("crucero_kt", 450))
        cat = tipo.get("categoria")
        self.mtow = {"widebody": 500000, "narrowbody": 170000, "regional": 80000,
                     "turbohelice": 50000, "privado": 30000}.get(cat, 170000)
        techo = {"turbohelice": 22000, "privado": 41000, "regional": 35000}.get(cat, 37000)
        self.crucero_ft = min(techo, max(9000.0, round((3000 + t["dist_nm"] * 90) / 1000.0) * 1000))
        return t

    def tramo(self):
        t = self.leer_despacho()
        if not t:
            return None
        self.origen = buscar_aeropuerto(t["origen"])
        self.destino = buscar_aeropuerto(t["destino"])
        return t

    def colocar(self, ap):
        self.lat, self.lon, self.elev_suelo = ap["lat"], ap["lon"], ap["elev"]
        self.alt, self.gs, self.vs, self.bank = ap["elev"], 0.0, 0.0, 0.0
        self.en_tierra, self.modo, self.t_modo = True, "puerta", 0.0
        self.hdg = rumbo(ap["lat"], ap["lon"], *(self.destino and (self.destino["lat"], self.destino["lon"]) or (0, 0)))
        self.auto = False
        self.ya_al_aire = False

    # -- suelo debajo del avión: entre la elevación del origen y la del destino --
    def suelo(self):
        if not (self.origen and self.destino):
            return self.elev_suelo
        do = dist_nm(self.lat, self.lon, self.origen["lat"], self.origen["lon"])
        dd = dist_nm(self.lat, self.lon, self.destino["lat"], self.destino["lon"])
        f = do / max(0.1, do + dd)
        return self.origen["elev"] + (self.destino["elev"] - self.origen["elev"]) * f

    def dist_destino(self):
        if not self.destino:
            return None
        return dist_nm(self.lat, self.lon, self.destino["lat"], self.destino["lon"])

    def poner_modo(self, modo):
        self.modo, self.t_modo = modo, 0.0

    # -- un paso de dt segundos de sim --
    def paso(self, dt):
        self.t_modo += dt
        suelo = self.suelo()
        agl = self.alt - suelo
        dd = self.dist_destino()
        m = self.modo
        acercar = lambda v, obj, tasa: obj if abs(obj - v) <= tasa * dt else v + math.copysign(tasa * dt, obj - v)  # noqa: E731

        # Rumbo hacia el destino en el aire (no durante el motor y al aire ni encima de la pista)
        if not self.en_tierra and self.destino and m != "al_aire" and dd is not None and dd > 0.6:
            obj = rumbo(self.lat, self.lon, self.destino["lat"], self.destino["lon"])
            dif = (obj - self.hdg + 540) % 360 - 180
            self.hdg = (self.hdg + max(-3 * dt, min(3 * dt, dif))) % 360
            self.bank = max(-25, min(25, dif)) if abs(dif) > 2 else 0.0
        elif not self.en_tierra:
            self.bank = 0.0

        if m == "puerta":
            self.gs = 0.0
        elif m == "puerta_auto":
            self.gs = 0.0
            if self.t_modo >= T_PUERTA_AUTO:
                self.poner_modo("rodar")
        elif m == "rodar":
            self.gs = acercar(self.gs, 40.0 if self.rodaje_rapido else 15.0, 3)
            if self.t_modo > 90 and self.auto:
                self.poner_modo("despegar")
        elif m == "despegar":
            self.gs += 3.0 * dt
            if self.gs >= 140:
                self.en_tierra, self.vs = False, 1800.0
                self.poner_modo("subir")
        elif m == "subir":
            vs_obj = 2200.0 if self.alt < 25000 else 1400.0
            self.vs = acercar(self.vs, vs_obj, 300)
            ias = 300.0 if (self.v300 and self.alt < 10000) else (250.0 if self.alt < 10000 else 290.0)
            self.gs = acercar(self.gs, min(self.cat_kt, ias * (1 + self.alt / 1000 * 0.017)), 4)
            if self.alt >= self.crucero_ft - 30:
                self.alt, self.vs = self.crucero_ft, 0.0
                self.poner_modo("crucero")
        elif m == "crucero":
            self.vs = acercar(self.vs, 0.0, 300)
            self.gs = acercar(self.gs, self.cat_kt, 3)
            if self.auto and dd is not None and self.destino:
                tod = (self.alt - self.destino["elev"] - 3000) / 1000.0 * 3.2 + 12
                if dd <= tod:
                    self.poner_modo("descender")
        elif m == "descender":
            # Ritmo para llegar a 3000 ft sobre el destino a 12 NM (no antes: si no, quedaba
            # bajo y lejos y después tenía que subir a buscar la senda)
            obj = -2200.0
            if self.destino and dd is not None:
                minutos = max(1.0, (dd - 12) / max(150.0, self.gs) * 60)
                obj = -max(800.0, min(3000.0, (self.alt - self.destino["elev"] - 3000) / minutos))
            self.vs = acercar(self.vs, obj, 300)
            self.gs = acercar(self.gs, 300.0 if self.alt > 10000 else 230.0, 3)
            if self.destino and (self.alt <= self.destino["elev"] + 3000 or (dd is not None and dd < 12)):
                self.poner_modo("aproximar")
        elif m == "aproximar":
            self.gs = acercar(self.gs, 140.0, 3)
            if self.destino and dd is not None:
                # Senda de 3° a la pista (318 ft por NM), como un ILS: bajar a ritmo fijo
                # dejaba el avión en el suelo a 10 NM de la pista.
                senda = self.destino["elev"] + dd * 318.0
                # Por debajo de la senda: nivelado hasta cortarla (como un ILS de verdad)
                self.vs = max(-1800.0, min(0.0, -self.gs * 5.3 + (senda - self.alt) * 0.5))
                # Los últimos 300 ft al ritmo del toque elegido: la app toma la peor vs del
                # último 1,2 s REAL antes de tocar, y a 64x eso es más de un minuto de sim
                # (con -700 de la senda, un "suave" salía "muy duro").
                if agl < 300:
                    self.vs = max(self.vs, float(TOQUES.get(self.toque, -150)))
            if self.toque == "motor_y_al_aire" and not self.ya_al_aire and agl < 200:
                self.ya_al_aire = True
                self.poner_modo("al_aire")
            elif agl < 30 or (dd is not None and dd < 0.15):
                self.poner_modo("flare")
        elif m == "al_aire":
            self.vs = acercar(self.vs, 1800.0, 600)
            self.gs = acercar(self.gs, 170.0, 3)
            if agl >= 2500:
                self.vs = 0.0
                if self.t_modo > 150:
                    self.poner_modo("aproximar")   # vuelve: el rumbo apunta otra vez a la pista
        elif m in ("flare", "rebote"):
            self.vs = float(TOQUES.get(self.toque, -150) if m == "flare" else -200)
            self.gs = acercar(self.gs, 130.0, 2)
            if self.alt + self.vs / 60.0 * dt <= suelo + 0.5:   # toca en este paso
                self.alt, self.en_tierra = suelo, True
                if m == "flare" and self.toque == "rebote":
                    self.en_tierra, self.vs, self.alt = False, 400.0, suelo + 1
                    self.poner_modo("rebote_sube")
                else:
                    self.vs = 0.0
                    self.poner_modo("frenar")
        elif m == "rebote_sube":
            if self.t_modo > 2.5:
                self.poner_modo("rebote")
        elif m == "frenar":
            self.gs = acercar(self.gs, 15.0, 4)
            if self.gs <= 15.5:
                self.poner_modo("rodar_llegada")
        elif m == "rodar_llegada":
            self.gs = acercar(self.gs, 40.0 if self.rodaje_rapido else 15.0, 3)
            if self.t_modo > 60:
                self.gs = 0.0
                self.poner_modo("puerta")
                self.auto = False

        # Eventos encima
        t_abs = self.abs
        if t_abs < self.turb_hasta and not self.en_tierra:
            self.vs += random.choice((-1, 1)) * random.uniform(500, 1100)
        if t_abs < self.curva_hasta and not self.en_tierra:
            self.bank = 50.0
            self.hdg = (self.hdg + 2.5 * dt) % 360

        # Mover
        if not self.en_tierra:
            self.alt = max(suelo, self.alt + self.vs / 60.0 * dt)
        else:
            self.alt = suelo
        if self.gs > 0:
            self.lat, self.lon = avanzar(self.lat, self.lon, self.hdg, self.gs * dt / 3600.0)
        self.fuel = max(0.0, self.fuel - (0.0 if self.modo == "puerta" else 0.25 * dt))

    def escribir(self):
        """Vuelca el avión en las SimVars del SimConnect falso (mismas unidades que MSFS)."""
        v = self.sim.v
        suelo = self.suelo()
        ias = self.gs / (1 + max(0.0, self.alt) / 1000 * 0.017) if not self.en_tierra else self.gs
        v.update({
            "PLANE_LATITUDE": self.lat, "PLANE_LONGITUDE": self.lon,
            "INDICATED_ALTITUDE": self.alt, "PLANE_ALT_ABOVE_GROUND": max(0.0, self.alt - suelo),
            "PLANE_HEADING_DEGREES_TRUE": math.radians(self.hdg),
            "PLANE_BANK_DEGREES": math.radians(self.bank),
            "GROUND_VELOCITY": self.gs, "AIRSPEED_INDICATED": ias, "VERTICAL_SPEED": self.vs,
            "SIM_ON_GROUND": 1 if self.en_tierra else 0,
            "GEAR_CENTER_POSITION": 1.0 if (self.en_tierra or self.alt - suelo < 2000) else 0.0,
            "TITLE": self.titulo.encode("utf-8"), "ATC_MODEL": self.icao_tipo.encode("utf-8"),
            "MAX_GROSS_WEIGHT": float(self.mtow), "AIRSPEED_MACH": round(self.gs / 660.0, 3),
            "SIMULATION_RATE": self.rate,
            "LOCAL_TIME": self.local % 86400, "ZULU_TIME": (self.local + 5 * 3600) % 86400,
            "ABSOLUTE_TIME": self.abs,
            "LIGHT_LANDING": 1 if (self.alt - suelo < 10000 and self.modo not in ("puerta", "rodar", "rodar_llegada")) else 0,
            "LIGHT_TAXI": 1 if self.modo in ("rodar", "rodar_llegada") else 0,
            "LIGHT_STROBE": 0 if self.en_tierra and self.gs < 30 else 1,
            "FUEL_TOTAL_QUANTITY": self.fuel,
        })
        self.sim.paused = self.pausado

    def bucle(self):
        ult = time.time()
        while True:
            time.sleep(TICK)
            ahora = time.time()
            dt_real, ult = min(0.5, ahora - ult), ahora
            with self.lock:
                if not self.pausado:
                    dt = dt_real * self.rate
                    self.local += dt
                    self.abs += dt
                    # Pasos chicos: a 16x el avión hace 1,6 s de sim por vuelta
                    n = max(1, int(math.ceil(dt / 0.25)))
                    for _ in range(n):
                        self.paso(dt / n)
                self.escribir()

    # -- lo que pide el panel --
    def accion(self, accion, valor=None):
        with self.lock:
            if accion == "rate":
                self.rate = float(valor)
            elif accion == "toque":
                self.toque = valor if valor in TOQUES else "suave"
            elif accion == "hora":
                self.local = (self.local + float(valor) * 3600) % 86400
            elif accion == "pausa":
                self.pausado = not self.pausado
            elif accion in ("colocar", "auto"):
                t = self.tramo()
                if not t:
                    return "Primero pide un viaje en el despacho (maletín)."
                self.colocar(self.origen)
                if accion == "auto":
                    self.auto = True
                    self.poner_modo("puerta_auto")
            elif accion == "paso":
                if not self.destino:
                    self.tramo()
                if valor == "descender" and self.en_tierra:
                    return "Primero hay que estar en el aire."
                if valor in ("aterrizar",):
                    if self.en_tierra:
                        return "Ya estás en tierra."
                    self.poner_modo("aproximar" if self.alt - self.suelo() < 3500 else "descender")
                    self.auto = True
                else:
                    self.poner_modo(valor)
                    self.auto = valor not in ("puerta",)
                    if valor == "puerta":
                        self.gs = 0.0
            elif accion == "turbulencia":
                self.turb_hasta = self.abs + 60 * max(1.0, self.rate)
            elif accion == "curva":
                self.curva_hasta = self.abs + 12 * max(1.0, self.rate)
            elif accion == "rodaje_rapido":
                self.rodaje_rapido = not self.rodaje_rapido
            elif accion == "v300":
                self.v300 = not self.v300
            else:
                return "Acción desconocida: %s" % accion
        return None

    def estado(self):
        with self.lock:
            dd = self.dist_destino()
            return {"modo": NOMBRES.get(self.modo, self.modo),
                    "alt": round(self.alt), "agl": round(self.alt - self.suelo()), "gs": round(self.gs),
                    "vs": round(self.vs), "rate": self.rate, "pausado": self.pausado, "auto": self.auto,
                    "toque": self.toque, "hora": "%d:%02d" % (int(self.local // 3600) % 24, int(self.local % 3600 // 60)),
                    "destino": self.destino and self.destino["icao"], "dist": round(dd) if dd is not None else None,
                    "rodaje_rapido": self.rodaje_rapido, "v300": self.v300,
                    "fase_cabina": cabina.cabina.get("fase")}



# ----------------------------------------------------------------------------
# Panel en la página del mapa
# ----------------------------------------------------------------------------

PANEL_JS = r"""
(function(){
  const css = `
  #prb{position:absolute;left:12px;top:150px;z-index:1800;width:292px;max-height:calc(100vh - 330px);overflow-y:auto;
    border-radius:16px;padding:10px 12px;color:var(--text);font-size:12.5px;background:rgba(10,14,22,.72);
    -webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px);border:1px solid rgba(255,255,255,.16)}
  #prb.min{width:auto;max-height:none}
  #prb.min .prb-cuerpo{display:none}
  #prb h4{margin:0;display:flex;justify-content:space-between;align-items:center;font:600 14px 'Archivo',sans-serif;cursor:pointer}
  #prb .prb-est{font:500 12px var(--mono);color:#7dd3fc;margin:8px 0 6px;line-height:1.45}
  #prb .prb-t{font-size:11px;color:var(--text-dim);margin:9px 0 4px}
  #prb .prb-g{display:flex;flex-wrap:wrap;gap:5px}
  #prb button{border:none;cursor:pointer;font:600 12.5px inherit;font-family:inherit;color:var(--text);
    background:rgba(255,255,255,.1);border-radius:10px;padding:0 10px;height:34px}
  #prb button.on{background:rgba(56,189,248,.25);color:#7dd3fc}
  #prb button.prb-go{background:var(--amber);color:#1a1204;width:100%;height:40px;font-size:13.5px}
  #prb .prb-msg{color:#fca5a5;margin-top:6px;min-height:0}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const d = document.createElement('div'); d.id = 'prb'; d.className = 'glass';
  const B = (acc, txt, val) => '<button data-a="'+acc+'"'+(val!=null?' data-v="'+val+'"':'')+'>'+txt+'</button>';
  d.innerHTML = '<h4><span>🧪 Prueba</span><span id="prb-x">—</span></h4><div class="prb-cuerpo">'
    + '<div class="prb-est" id="prb-est">…</div>'
    + '<div class="prb-t">Cómo aterrizar</div><div class="prb-g" id="prb-toques">'
    + B('toque','Suave','suave')+B('toque','Firme','firme')+B('toque','Duro','duro')+B('toque','Rebote','rebote')+B('toque','Al aire','motor_y_al_aire')+'</div>'
    + '<div style="margin-top:8px">'+B('auto','▶ Volar el tramo del despacho')+'</div>'
    + '<div class="prb-t">Sim rate</div><div class="prb-g" id="prb-rates">'
    + B('rate','1x',1)+B('rate','4x',4)+B('rate','16x',16)+B('rate','32x',32)+B('rate','64x',64)+B('pausa','⏸')+'</div>'
    + '<div class="prb-t">Paso a paso</div><div class="prb-g">'
    + B('colocar','Puerta en origen')+B('paso','Rodar','rodar')+B('paso','Despegar','despegar')
    + B('paso','Descender','descender')+B('paso','Aterrizar','aterrizar')+B('paso','Parar','puerta')+'</div>'
    + '<div class="prb-t">Eventos</div><div class="prb-g">'
    + B('turbulencia','Turbulencia 1 min')+B('curva','Curva 50°')+B('rodaje_rapido','Rodaje rápido')+B('v300','300 kt <10k')+'</div>'
    + '<div class="prb-t">Hora del sim</div><div class="prb-g">'+B('hora','−1 h',-1)+B('hora','+1 h',1)+'</div>'
    + '<div class="prb-msg" id="prb-msg"></div></div>';
  document.body.appendChild(d);
  d.querySelector('.prb-go, [data-a=auto]').classList.add('prb-go');
  d.querySelector('h4').onclick = () => { d.classList.toggle('min'); document.getElementById('prb-x').textContent = d.classList.contains('min') ? '+' : '—'; };
  const msg = t => { document.getElementById('prb-msg').textContent = t || ''; };
  d.addEventListener('click', e => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    fetch('/prueba/accion', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({accion: b.dataset.a, valor: b.dataset.v})}).then(r => r.json()).then(r => { msg(r.motivo); pedir(); });
  });
  function pedir(){
    fetch('/prueba/estado').then(r => r.json()).then(s => {
      document.getElementById('prb-est').innerHTML = s.modo + (s.auto ? ' · auto' : '') + (s.pausado ? ' · PAUSA' : '')
        + '<br>' + s.alt.toLocaleString('es') + ' ft (' + s.agl.toLocaleString('es') + ' AGL) · ' + s.gs + ' kt · ' + s.vs + ' fpm'
        + '<br>' + (s.destino ? s.destino + ' a ' + s.dist + ' NM · ' : 'sin despacho · ') + s.hora + ' · cabina: ' + (s.fase_cabina || '—');
      document.querySelectorAll('#prb-toques button').forEach(b => b.classList.toggle('on', b.dataset.v === s.toque));
      document.querySelectorAll('#prb-rates button[data-a=rate]').forEach(b => b.classList.toggle('on', +b.dataset.v === s.rate));
      document.querySelector('#prb [data-a=pausa]').classList.toggle('on', s.pausado);
      document.querySelector('#prb [data-a=rodaje_rapido]').classList.toggle('on', s.rodaje_rapido);
      document.querySelector('#prb [data-a=v300]').classList.toggle('on', s.v300);
    }).catch(() => {});
  }
  pedir(); setInterval(pedir, 1000);
})();
"""


def instalar_rutas(avion):
    flask_app = appmod.app

    @flask_app.route("/prueba/estado")
    def prueba_estado():
        return jsonify(avion.estado())

    @flask_app.route("/prueba/accion", methods=["POST"])
    def prueba_accion():
        d = request.get_json(silent=True) or {}
        motivo = avion.accion(d.get("accion"), d.get("valor"))
        return jsonify({"ok": motivo is None, "motivo": motivo})

    @flask_app.route("/prueba/panel.js")
    def prueba_panel():
        return Response(PANEL_JS, mimetype="application/javascript")

    @flask_app.after_request
    def meter_panel(resp):
        # Solo en la página del mapa: el panel va al final del body
        if request.path == "/" and resp.mimetype == "text/html":
            html = resp.get_data(as_text=True)
            resp.set_data(html.replace("</body>", '<script src="/prueba/panel.js"></script>\n</body>'))
        return resp


def main():
    aislar_datos()
    sim = simfalso.SimFalso()

    def _crear_sm():
        sim.conexiones += 1
        return simfalso._SMFalso(sim)
    appmod.SIMCONNECT_AVAILABLE = True
    appmod.SimConnect = _crear_sm
    appmod.AircraftRequests = simfalso._AQFalso
    appmod.AircraftEvents = simfalso._EventosFalsos

    avion = AvionPrueba(sim)
    est = despacho.cargar()
    if despacho.viaje_activo(est):
        avion.tramo()
        if avion.origen:
            avion.colocar(avion.origen)
    avion.escribir()
    instalar_rutas(avion)

    flight_store.load_current_flight()
    threading.Thread(target=navdata.load_navdata, daemon=True).start()
    threading.Thread(target=avion.bucle, daemon=True).start()
    threading.Thread(target=appmod.telemetry_loop, daemon=True).start()
    threading.Thread(target=cabina.bucle, args=(appmod.state, appmod.lock), daemon=True).start()
    print("Prueba del modo aerolínea en http://localhost:5001 (datos en data/prueba/).", flush=True)
    appmod.app.run(host="0.0.0.0", port=5001, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
