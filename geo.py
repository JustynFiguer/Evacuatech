"""Ubicaciones GPS aproximadas de cada sector y cálculo de distancia.
Sirve para avisar cuando quien llama está lejos del lugar que reporta."""
from math import radians, sin, cos, asin, sqrt

FAR_KM = 2.5   # a más distancia que esta del sector reportado, se considera "lejos"

# (latitud, longitud) aproximadas, tomadas a mano de mapas públicos.
NODE_GPS = {
    "CV": (8.9525, -79.5360), "CL": (8.9690, -79.5320), "CU": (8.9760, -79.5420),
    "AL": (8.9740, -79.5550), "BV": (8.9790, -79.5260), "MA": (8.9855, -79.5190),
    "PA": (8.9870, -79.5100), "SF": (8.9990, -79.5010), "PP": (9.0030, -79.4700),
    "JD": (9.0300, -79.4400), "SM": (9.0400, -79.5000), "TO": (9.0714, -79.3835),
    "VB": (8.9930, -79.5230), "CE": (8.9890, -79.5200), "FB": (8.9890, -79.5100),
    "PV": (8.9970, -79.4860), "TR": (9.0060, -79.5150), "DD": (9.0450, -79.4150),
    "UR": (8.9810, -79.5280), "CA": (8.9955, -79.5340), "EC": (8.9900, -79.5250),
    "PO": (9.0035, -79.4975), "AT": (8.9945, -79.4990), "C5": (8.9620, -79.5370),
    "PM": (9.0100, -79.5420), "ER": (9.0650, -79.4100),
}


def km_between(lat1, lng1, lat2, lng2):
    """Distancia en km entre dos puntos GPS (fórmula de haversine)."""
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


def km_to_sector(lat, lng, node):
    """Km entre el GPS de quien llama y el sector reportado (None si no se puede calcular)."""
    if lat is None or lng is None or node not in NODE_GPS:
        return None
    return km_between(lat, lng, *NODE_GPS[node])
