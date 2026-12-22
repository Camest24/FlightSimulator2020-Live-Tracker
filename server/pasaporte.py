"""Pasaporte del piloto: un sello por aeropuerto donde aterrizó.

Se calcula del historial cada vez y no guarda nada aparte: si se borra un vuelo, se va su
sello, y los vuelos de antes de que existiera el pasaporte también cuentan.
"""
import re

DURO_FPM = 1500              # de aquí para arriba el sello queda marcado; suma igual
NUEVO_S = 30 * 60            # cuánto se anuncia un sello recién ganado
# El hermano del usuario vuela mucho esta ruta corta con el mismo piloto. Si el vuelo era del
# despacho sí es del piloto: a esos no se les aplica.
RUTA_HERMANO = {"SKMD", "SKRG"}

# Países con islas en otro continente: OurAirports pone San Andrés en Norteamérica y salía
# "1 país, 2 continentes". Cuenta el continente del país.
CONTINENTE_PAIS = {"CO": "SA", "EC": "SA", "CL": "SA", "VE": "SA", "BR": "SA", "US": "NA", "ES": "EU", "PT": "EU", "FR": "EU",
                   "GB": "EU", "NL": "EU", "IT": "EU", "GR": "EU", "NO": "EU", "DK": "EU", "ZA": "AF", "AU": "OC", "JP": "AS"}

# OurAirports trae las ciudades en inglés o sin tilde
CIUDADES = {
    "Bogota": "Bogotá", "Medellin": "Medellín", "Cucuta": "Cúcuta", "Monteria": "Montería", "Ibague": "Ibagué",
    "Popayan": "Popayán", "Quibdo": "Quibdó", "Apartado": "Apartadó", "Mitu": "Mitú", "Chachagüí": "Pasto",
    "San Andres": "San Andrés", "Mexico City": "Ciudad de México", "Cancun": "Cancún", "Panama City": "Ciudad de Panamá",
    "Tocumen": "Ciudad de Panamá", "Havana": "La Habana", "New York": "Nueva York", "London": "Londres",
    "Paris": "París", "Rome": "Roma", "Milan": "Milán", "Lisbon": "Lisboa", "Frankfurt am Main": "Fráncfort",
    "Munich": "Múnich", "Zurich": "Zúrich", "Zürich": "Zúrich", "Geneva": "Ginebra", "Brussels": "Bruselas",
    "Vienna": "Viena", "Athens": "Atenas", "Istanbul": "Estambul", "Copenhagen": "Copenhague", "Stockholm": "Estocolmo",
    "Moscow": "Moscú", "Warsaw": "Varsovia", "Prague": "Praga", "Tokyo": "Tokio", "Beijing": "Pekín", "Seoul": "Seúl",
    "Singapore": "Singapur", "Dubai": "Dubái", "Cairo": "El Cairo", "Rio De Janeiro": "Río de Janeiro",
    "Rio de Janeiro": "Río de Janeiro", "Sao Paulo": "São Paulo", "Philadelphia": "Filadelfia",
    "New Orleans": "Nueva Orleans", "Nice": "Niza", "Marseille": "Marsella", "Seville": "Sevilla", "Venice": "Venecia",
    "San Carlos de Bariloche": "Bariloche",
}


def ciudad(ap):
    """Ciudad del aeropuerto como se dice en español ("Paris (Roissy-en-France...)" -> "París")."""
    c = re.split(r"\s*[(/,]", (ap or {}).get("city") or "")[0].strip()
    return CIUDADES.get(c, c) or (ap or {}).get("name") or (ap or {}).get("icao") or ""


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def cuenta(v, perfil, primero):
    """¿Este vuelo del historial da sello a ese piloto?"""
    a, b = v.get("from_icao"), v.get("to_icao")
    if not b or a == b or v.get("duplicado") or _num(v.get("landing_fpm")) is None:
        return False
    if v.get("perfil_vuelo") == "casual_hermano":
        return False
    d = v.get("despacho") or {}
    if {a, b} == RUTA_HERMANO and not d:
        return False
    # Los vuelos de antes de los perfiles son del primer piloto (como en perfiles.es_del_perfil)
    return (d.get("perfil") or (v.get("copiloto") or {}).get("perfil") or primero) == perfil


def armar(historial, perfil, primero, buscar, ahora=None):
    """{"sellos": [más nuevo primero], "paises", "continentes", "nuevo"}. `buscar(icao)` da el
    aeropuerto o None: uno que no está en la base tiene sello, pero sin país ni punto."""
    sellos = {}
    vuelos = sorted((v for v in historial or () if cuenta(v, perfil, primero)), key=lambda v: v.get("end_time") or 0)
    nuevo = None
    for v in vuelos:
        icao, fpm = v["to_icao"], _num(v["landing_fpm"])
        s = sellos.get(icao)
        nuevo = None
        if not s:
            ap = buscar(icao) or {}
            pais = ap.get("pais") or None
            nuevo = {"icao": icao, "pais_nuevo": bool(pais) and all(x["pais"] != pais for x in sellos.values())}
            s = sellos[icao] = {"icao": icao, "ciudad": ciudad(ap) or v.get("to_name") or icao, "pais": pais,
                                "continente": CONTINENTE_PAIS.get(pais) or ap.get("continente") or None, "lat": ap.get("lat"), "lon": ap.get("lon"),
                                "primera": v.get("end_time"), "veces": 0, "mejor_fpm": fpm}
            nuevo.update(ciudad=s["ciudad"], pais=pais, duro=abs(fpm) >= DURO_FPM)
        s["veces"] += 1
        s["mejor_fpm"] = min(s["mejor_fpm"], fpm, key=abs)
        s["duro"] = abs(fpm) >= DURO_FPM       # manda el último: aterrizar bien ahí lo limpia
    # Solo si el sello lo dio el último vuelo y acaba de pasar
    if nuevo and not (ahora and 0 <= ahora - (vuelos[-1].get("end_time") or 0) <= NUEVO_S):
        nuevo = None
    lista = sorted(sellos.values(), key=lambda s: s["primera"] or 0, reverse=True)
    return {"sellos": lista, "paises": len({s["pais"] for s in lista if s["pais"]}),
            "continentes": len({s["continente"] for s in lista if s["continente"]}), "nuevo": nuevo}
