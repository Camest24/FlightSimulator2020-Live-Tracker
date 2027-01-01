# ----------------------------------------------------------------------------
# Crucero vivo (Etapa C del plan de cabina)
# ----------------------------------------------------------------------------
# Contra la monotonía del crucero: qué anuncios tocan mientras el avión va nivelado, con
# datos de verdad del vuelo. Lógica pura, como server/fases.py: recibe muestras de `state`
# y devuelve claves de anuncio con sus datos; server/cabina.py arma el texto.
#
#   servicio        tripulación, a los SERVICIO_MIN de crucero (si falta tiempo para eso)
#   capitan_vuelo   capitán: dónde vamos, altitud, cuánto falta y a qué hora llegamos.
#                   A los PRIMER_AVISO_MIN y después cada CADA_AVISO_MIN.
#   turbulencia     capitán, cuando la velocidad vertical se pone a saltar
#   turbulencia_fin tripulación, tras TURB_CALMA_MIN tranquilos
#   frontera        capitán, al entrar al espacio aéreo de otro país
#
# Los tiempos son de SIM (segundos de la PC × sim rate): a 4x el crucero dura 4 veces
# menos en la vida real, y si fueran de la PC los avisos se amontonarían al final.

import math
from collections import deque

SERVICIO_MIN = 4.0
PRIMER_AVISO_MIN = 12.0
CADA_AVISO_MIN = 35.0
MIN_RESTANTE_AVISO = 25.0    # min: con menos, ya viene el descenso; no se interrumpe
MIN_RESTANTE_SERVICIO = 15.0
# Turbulencia = la vs SALTA de una muestra a la otra. Se mide el salto medio entre
# muestras seguidas, no la desviación: la desviación también es alta al empezar el
# descenso (rampa pareja de 0 a -1800 fpm) y eso daba "turbulencia" en cada vuelo. En los
# vuelos simulados tranquilos el salto medio no pasa de ~135 fpm; ajustar con uno real.
TURB_VS_SALTO = 300.0        # fpm entre muestras (1 por segundo)
TURB_VENTANA = 20            # muestras (1 por segundo)
# Acelerado, entre dos muestras pasa más vuelo y el piloto automático se mece: con el umbral de
# siempre todo era turbulencia, y subiéndolo igual que la velocidad del tiempo la de verdad se
# callaba (rachas de ~3 s no saltan 4 veces más por mirarlas cada 4 s). La diferencia la hace la
# fuerza G: el aire movido sacude; el vaivén del automático casi no (2026-12-24).
TURB_RACHA_S = 3.0           # s que dura una racha
TURB_G = 0.15                # g de más o de menos, en promedio: lo que sacude ese mismo aire a x1
TURB_ENFRIAR_MIN = 15.0
TURB_CALMA_MIN = 4.0
FRONTERA_CADA_MIN = 1.0      # cada cuánto se mira el país
FRONTERA_CONFIRMA = 3        # veces seguidas el mismo país nuevo (en la frontera titila)
FRONTERA_MAX_NM = 80.0       # el aeropuerto más cercano tiene que estar a menos de esto

PAISES = {
    "CO": "Colombia", "PA": "Panamá", "EC": "Ecuador", "PE": "Perú", "VE": "Venezuela",
    "BR": "Brasil", "BO": "Bolivia", "CL": "Chile", "AR": "Argentina", "UY": "Uruguay",
    "PY": "Paraguay", "CR": "Costa Rica", "NI": "Nicaragua", "HN": "Honduras",
    "SV": "El Salvador", "GT": "Guatemala", "BZ": "Belice", "MX": "México", "CU": "Cuba",
    "DO": "República Dominicana", "HT": "Haití", "JM": "Jamaica", "PR": "Puerto Rico",
    "AW": "Aruba", "CW": "Curazao", "TT": "Trinidad y Tobago", "GY": "Guyana",
    "SR": "Surinam", "GF": "Guayana Francesa", "US": "Estados Unidos", "CA": "Canadá",
    "BS": "Bahamas", "ES": "España", "PT": "Portugal", "FR": "Francia", "GB": "Reino Unido",
    "DE": "Alemania", "IT": "Italia", "NL": "Países Bajos",
}
PAISES_EN = {
    "CO": "Colombia", "PA": "Panama", "EC": "Ecuador", "PE": "Peru", "BR": "Brazil",
    "MX": "Mexico", "US": "the United States", "ES": "Spain", "GB": "the United Kingdom",
    "DO": "the Dominican Republic", "BS": "the Bahamas", "NL": "the Netherlands",
}


def _num(v, defecto=None):
    try:
        f = float(v)
        return f if math.isfinite(f) else defecto
    except (TypeError, ValueError):
        return defecto


def dist_nm(a_lat, a_lon, b_lat, b_lon):
    la1, lo1, la2, lo2 = map(math.radians, (a_lat, a_lon, b_lat, b_lon))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 3440.065 * math.asin(min(1.0, math.sqrt(h)))


def rumbo(a_lat, a_lon, b_lat, b_lon):
    la1, la2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lon - a_lon)
    x = math.sin(dl) * math.cos(la2)
    y = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


_PUNTOS_ES = ["norte", "noreste", "este", "sureste", "sur", "suroeste", "oeste", "noroeste"]
_PUNTOS_EN = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]


def lugar_hablado(avion_lat, avion_lon, ciudad, c_lat, c_lon, idioma="es"):
    """"a unas 20 millas al este de Montería" (el avión respecto de la ciudad)."""
    d = dist_nm(c_lat, c_lon, avion_lat, avion_lon)
    i = int((rumbo(c_lat, c_lon, avion_lat, avion_lon) + 22.5) // 45) % 8
    if idioma == "en":
        if d < 6:
            return "right over " + ciudad
        return "about {} miles {} of {}".format(int(round(d / 5.0)) * 5, _PUNTOS_EN[i], ciudad)
    if d < 6:
        return "justo sobre " + ciudad
    return "a unas {} millas al {} de {}".format(int(round(d / 5.0)) * 5, _PUNTOS_ES[i], ciudad)


_HORAS_ES = ["", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
             "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis"]


def duracion_hablada(minutos, idioma="es"):
    """95 -> "una hora y 35 minutos". Redondea a 5 (a 10 por encima de dos horas)."""
    if minutos is None or minutos < 1:
        return None
    paso = 10 if minutos > 120 else 5
    m = max(paso, int(round(minutos / paso)) * paso)
    h, r = divmod(m, 60)
    if idioma == "en":
        partes = []
        if h:
            partes.append("{} hour{}".format(h, "s" if h > 1 else ""))
        if r:
            partes.append("{} minutes".format(r))
        return " and ".join(partes)
    partes = []
    if h:
        partes.append(("una hora" if h == 1 else (_HORAS_ES[h] if h < len(_HORAS_ES) else str(h)) + " horas"))
    if r:
        partes.append("{} minutos".format(r))
    return " y ".join(partes)


class CruceroVivo:
    """`paso(muestra, t, fase, destino, buscar_lugar)` una vez por segundo. Devuelve
    [(clave, datos)]: datos son los campos extra para el texto (lugar, restante, ...).
    destino = (lat, lon) o None; buscar_lugar(lat, lon) -> {"city","lat","lon","pais"} o None."""

    def __init__(self):
        self.reiniciar()

    def reiniciar(self):
        self.t_sim = 0.0             # segundos de sim en crucero (acumulados)
        self.ult_t = None
        self.servicio = False
        self.prox_aviso = PRIMER_AVISO_MIN * 60
        self.vs = deque(maxlen=TURB_VENTANA)
        self.g = deque(maxlen=TURB_VENTANA)      # la fuerza G de esas mismas muestras
        self.turb_desde = None       # t_sim del último aviso de turbulencia
        self.calma_desde = None
        self.en_turb = False
        self.pais = None
        self.pais_nuevo, self.pais_veces = None, 0
        self.prox_pais = 0.0

    def restante_min(self, muestra, destino):
        if not destino:
            return None
        gs = _num(muestra.get("gs"), 0.0)
        lat, lon = _num(muestra.get("lat")), _num(muestra.get("lon"))
        if gs < 100 or lat is None or lon is None:
            return None
        # + 12 min de descenso y aproximación más lentos que el crucero
        return dist_nm(lat, lon, destino[0], destino[1]) / gs * 60.0 + 12.0

    def datos(self, muestra, destino, buscar_lugar, idioma="es", huso_s=None):
        """Campos para los textos de este momento: lugar, restante, llegada. `huso_s`: lo que la hora del destino le lleva
        a la Zulu. Sin él (no se sabe a dónde va) la llegada sale con el reloj de donde va el avión."""
        out = {}
        lat, lon = _num(muestra.get("lat")), _num(muestra.get("lon"))
        if lat is not None and buscar_lugar:
            c = buscar_lugar(lat, lon)
            if c and c.get("city"):
                out["lugar"] = lugar_hablado(lat, lon, c["city"], c["lat"], c["lon"], idioma)
        rest = self.restante_min(muestra, destino)
        if rest is not None:
            out["restante"] = duracion_hablada(rest, idioma)
            loc, zulu = _num(muestra.get("local_time")), _num(muestra.get("zulu_time"))
            if huso_s is not None and zulu is not None:
                loc = zulu + huso_s
            if loc is not None:
                m = int(round((loc + rest * 60) / 60.0 / 5.0)) * 5 % 1440
                out["llegada"] = "{:d}:{:02d}".format(m // 60, m % 60)
        return out

    def paso(self, muestra, t, fase, destino=None, buscar_lugar=None, idioma="es", huso_s=None):
        if fase != "crucero":
            self.ult_t = None
            self.vs.clear()
            self.g.clear()
            return []
        rate = max(1.0, _num(muestra.get("sim_rate"), 1.0))
        if self.ult_t is not None:
            self.t_sim += min(5.0, max(0.0, t - self.ult_t)) * rate
        self.ult_t = t
        # Acelerado, entre una muestra y otra pasa más vuelo y la vs salta más aunque el aire esté quieto: el
        # umbral crece igual que la velocidad del tiempo, y al cambiarla se empieza a medir de nuevo
        if rate != getattr(self, "ritmo", rate):
            self.vs.clear()
            self.g.clear()
        self.ritmo = rate
        salida = []
        rest = self.restante_min(muestra, destino)

        if not self.servicio and self.t_sim >= SERVICIO_MIN * 60:
            self.servicio = True
            if rest is None or rest >= MIN_RESTANTE_SERVICIO:
                largo = rest is not None and rest >= 150
                corto = rest is not None and rest < 50
                salida.append(("servicio", {"duracion": "largo" if largo else ("corto" if corto else "medio")}))

        if self.t_sim >= self.prox_aviso:
            self.prox_aviso = self.t_sim + CADA_AVISO_MIN * 60
            if rest is None or rest >= MIN_RESTANTE_AVISO:
                salida.append(("capitan_vuelo", self.datos(muestra, destino, buscar_lugar, idioma, huso_s)))

        # Turbulencia: la vs salta para arriba y para abajo (no un cambio de nivel parejo)
        vs, g = _num(muestra.get("vs")), _num(muestra.get("g_force"))
        if vs is not None:
            self.vs.append(vs)
            # Sin la que pide la curva: a 30 grados son 1,15 y nadie tiembla
            curva = 1 / max(0.5, math.cos(math.radians(_num(muestra.get("bank"), 0.0))))
            self.g.append(None if g is None else abs(g / curva - 1))
        if len(self.vs) == self.vs.maxlen:
            v = list(self.vs)
            salto = sum(abs(v[i] - v[i - 1]) for i in range(1, len(v))) / (len(v) - 1)
            sacude = len(self.g) == len(v) and None not in self.g and sum(self.g) / len(v) > TURB_G
            rachas = math.sqrt((1 - math.exp(-rate / TURB_RACHA_S)) / (1 - math.exp(-1 / TURB_RACHA_S)))
            if salto > TURB_VS_SALTO * (rachas if sacude else rate):
                self.calma_desde = None
                if not self.en_turb and (self.turb_desde is None
                                         or self.t_sim - self.turb_desde >= TURB_ENFRIAR_MIN * 60):
                    self.en_turb, self.turb_desde = True, self.t_sim
                    salida.append(("turbulencia", {}))
            elif self.en_turb:
                if self.calma_desde is None:
                    self.calma_desde = self.t_sim
                elif self.t_sim - self.calma_desde >= TURB_CALMA_MIN * 60:
                    self.en_turb, self.calma_desde = False, None
                    salida.append(("turbulencia_fin", {}))

        # Frontera
        lat, lon = _num(muestra.get("lat")), _num(muestra.get("lon"))
        if buscar_lugar and lat is not None and self.t_sim >= self.prox_pais:
            self.prox_pais = self.t_sim + FRONTERA_CADA_MIN * 60
            c = buscar_lugar(lat, lon)
            pais = c.get("pais") if c and dist_nm(lat, lon, c["lat"], c["lon"]) <= FRONTERA_MAX_NM else None
            if pais and self.pais is None:
                self.pais = pais
            elif pais and pais != self.pais:
                if pais == self.pais_nuevo:
                    self.pais_veces += 1
                else:
                    self.pais_nuevo, self.pais_veces = pais, 1
                if self.pais_veces >= FRONTERA_CONFIRMA:
                    self.pais, self.pais_nuevo, self.pais_veces = pais, None, 0
                    nombre = (PAISES_EN.get(pais) if idioma == "en" else None) or PAISES.get(pais)
                    if nombre:
                        salida.append(("frontera", {"pais": nombre}))
            elif pais == self.pais:
                self.pais_nuevo, self.pais_veces = None, 0
        return salida
