"""Estimación automática de recursos según tipo de emergencia y personas en peligro.
Reglas académicas mejoradas (no sustituyen protocolos oficiales de SINAPROC / Bomberos)."""
from math import ceil


def estimate(tipo, personas, max_km=0.0, refugio=None):
    """Devuelve una lista de (recurso, cantidad, unidad)."""
    p = max(0, int(personas))                       # personas en peligro
    r = p if refugio is None else max(0, int(refugio))   # personas que necesitan refugio
    items = [
        ("Voluntarios / personal de apoyo", max(1, ceil(max(r, p) / 20)), "personas"),
    ]
    if r:
        items += [
            ("Agua potable (1 día)", r * 3, "litros"),
            ("Alimentos no perecederos (1 día)", r * 2, "raciones"),
            ("Colchonetas y kits de higiene", r, "kits"),
        ]
    if r and max_km > 1.5:
        items.append(("Transporte (buses o vehículos)", max(1, ceil(r / 40)), "unidades"))
    elif r:
        items.append(("Transporte", 0, "evacuación a pie / cercana"))

    if tipo == "Inundación":
        items.append(("Equipo de rescate acuático", max(1, ceil(p / 25)), "equipos"))
        items.append(("Bombas de achique / sacos de arena", max(1, ceil(p / 40)), "unidades"))
    if tipo in ("Incendio", "Persona atrapada o herida"):
        items.append(("Unidad de bomberos", max(1, 1 + p // 40), "unidades"))
        items.append(("Equipos de respiración / protección", max(1, ceil(p / 30)), "equipos"))
    if tipo in ("Incendio", "Persona atrapada o herida", "Sismo", "Deslizamiento") or p >= 40:
        items.append(("Ambulancias", max(1, ceil(p / 12)), "unidades"))
        items.append(("Puesto de triage / primeros auxilios", 1 if p >= 20 else 0, "unidades"))
    if tipo in ("Sismo", "Deslizamiento"):
        items.append(("Equipo de búsqueda y rescate", max(1, 1 + p // 35), "equipos"))
        items.append(("Maquinaria pesada (si aplica)", 1 if p >= 30 else 0, "unidades"))
    if tipo == "Persona atrapada o herida":
        items.append(("Equipo de extracción / rescate técnico", 1, "equipos"))
    if p >= 80:
        items.append(("Centro de mando móvil / coordinación", 1, "unidades"))

    return [i for i in items if i[1] > 0 or (i[0] == "Transporte" and i[1] == 0)]


def severity(tipo, personas):
    """Gravedad automática del incidente que se crea con la alerta."""
    if personas >= 50 or tipo in ("Incendio", "Persona atrapada o herida", "Sismo"):
        return "Alta"
    if personas >= 15 or tipo in ("Inundación", "Deslizamiento"):
        return "Media"
    return "Baja"


def priority_score(tipo, personas, refugio_personas=0):
    """Puntuación de prioridad (mayor = más urgente) para ordenar alertas.

    El tipo pesa más que el volumen: una persona atrapada va antes que una
    inundación grande; el número de personas solo desempata dentro del mismo tipo.
    """
    base = {
        "Persona atrapada o herida": 500,
        "Incendio": 400,
        "Sismo": 350,
        "Deslizamiento": 250,
        "Inundación": 200,
        "Otro": 100,
    }.get(tipo, 100)
    return base + min(personas, 500) * 0.15 + min(refugio_personas, 500) * 0.1
