"""
EvacuaTech — algoritmos de rutas y asignación de refugios.

Mejoras respecto a la versión original:
- Modelo de riesgo más fino (inundación + incidentes + congestión por alertas activas).
- Dijkstra con costos realistas y bloqueo automático de tramos peligrosos.
- Asignación multi-refugio que minimiza personas×km (greedy iterativo por eficiencia).
- Prioriza refugios con mejor relación capacidad/riesgo/distancia.
- Estimación de tiempo a pie y, si hay transporte, a velocidad vehicular.
- Distancia reportada siempre real (sin penalizaciones); el costo solo guía la ruta.
"""
import heapq
from math import ceil

# ── Parámetros de costo / riesgo ─────────────────────────────────────────────
FLOOD_FACTOR = 3.5          # calle inundable cuesta 3.5× (antes 3.0)
INCIDENT_HIGH_PENALTY = 3.0  # entrar a nodo con incidente Alta
INCIDENT_MED_PENALTY = 1.0   # entrar a nodo con incidente Media
ACTIVE_ALERT_PENALTY = 1.5   # nodo con alerta activa (congestión / peligro)
EDGE_BLOCK_ON_HIGH = True    # bloquear tramos que tocan nodos de gravedad Alta

WALK_SPEED_KMH = 4.0         # velocidad a pie (evacuación peatonal)
VEHICLE_SPEED_KMH = 25.0     # velocidad estimada de bus/vehículo en ciudad
VEHICLE_THRESHOLD_KM = 1.5   # a partir de esta distancia se considera transporte


# ── Utilidades de grafo ──────────────────────────────────────────────────────

def _incident_nodes_by_severity(data):
    """Devuelve {nodo: 'alta'|'media'|'baja'} tomando la gravedad más alta por nodo."""
    rank = {"alta": 3, "media": 2, "baja": 1}
    best = {}
    for i in data.get("incidents", []):
        node = i.get("node")
        sev = str(i.get("severity", "")).lower()
        if not node or sev not in rank:
            continue
        if rank[sev] > rank.get(best.get(node, ""), 0):
            best[node] = sev
    return best


def _active_alert_nodes(data):
    """Nodos con alertas activas (si el caller las inyecta en data['active_nodes'])."""
    return set(data.get("active_nodes") or [])


def _auto_blocked_edges(edges, high_nodes, start_node):
    """Tramos que tocan un nodo de gravedad Alta (excepto el origen de la alerta)."""
    if not EDGE_BLOCK_ON_HIGH or not high_nodes:
        return set()
    blocked = set()
    for e in edges:
        a, b = e["from"], e["to"]
        if (a in high_nodes and a != start_node) or (b in high_nodes and b != start_node):
            blocked.add(e.get("id", f"{a}-{b}"))
    return blocked


def _build_graph(nodes, edges, blocked_edges, avoid_risk, severity_map, active_nodes):
    """Grafo no dirigido: node -> [(neighbor, cost, real_km, edge_id)]."""
    blocked = set(blocked_edges or [])
    graph = {nid: [] for nid in nodes}

    for edge in edges:
        a, b = edge["from"], edge["to"]
        if a not in graph or b not in graph:
            continue
        eid = edge.get("id", f"{a}-{b}")
        if eid in blocked or edge.get("blocked", False):
            continue
        km = float(edge["distance_km"])
        if km < 0:
            continue

        cost = km
        if avoid_risk and edge.get("flood_prone"):
            cost = km * FLOOD_FACTOR

        graph[a].append((b, cost, km, eid))
        graph[b].append((a, cost, km, eid))

    return graph, severity_map, active_nodes


def _node_extra_cost(node, start, avoid_risk, severity_map, active_nodes):
    """Penalización al entrar a un nodo (incidentes / alertas activas)."""
    if not avoid_risk or node == start:
        return 0.0
    extra = 0.0
    sev = severity_map.get(node)
    if sev == "alta":
        extra += INCIDENT_HIGH_PENALTY
    elif sev == "media":
        extra += INCIDENT_MED_PENALTY
    if node in active_nodes:
        extra += ACTIVE_ALERT_PENALTY
    return extra


def dijkstra(nodes, edges, start, blocked_edges=None, avoid_risk=False,
             risky_nodes=None, severity_map=None, active_nodes=None):
    """Dijkstra sobre el grafo de calles. Devuelve (costos, previos).

    - blocked_edges: ids de tramos cerrados.
    - avoid_risk: penaliza inundables, incidentes y nodos con alertas activas.
    - severity_map / active_nodes: opcionales; si no se pasan se derivan de data.
    """
    if start not in nodes:
        raise ValueError("El punto de partida no existe.")

    severity_map = severity_map or {}
    active_nodes = set(active_nodes or [])
    # Compatibilidad: risky_nodes = nodos de gravedad alta
    if risky_nodes and not severity_map:
        severity_map = {n: "alta" for n in risky_nodes}

    graph, severity_map, active_nodes = _build_graph(
        nodes, edges, blocked_edges, avoid_risk, severity_map, active_nodes
    )

    cost_to = {n: float("inf") for n in nodes}
    previous = {n: None for n in nodes}
    cost_to[start] = 0.0
    queue = [(0.0, start)]

    while queue:
        current_cost, current = heapq.heappop(queue)
        if current_cost > cost_to[current]:
            continue
        for neighbor, edge_cost, _km, _eid in graph[current]:
            extra = _node_extra_cost(neighbor, start, avoid_risk, severity_map, active_nodes)
            candidate = current_cost + edge_cost + extra
            if candidate < cost_to[neighbor]:
                cost_to[neighbor] = candidate
                previous[neighbor] = current
                heapq.heappush(queue, (candidate, neighbor))

    return cost_to, previous


def reconstruct_path(previous, destination):
    path, current = [], destination
    while current is not None:
        path.append(current)
        current = previous[current]
    return list(reversed(path))


def _edge_lookup(edges, blocked_edges):
    """Mapa frozenset({a,b}) -> distancia real mínima (tramos no bloqueados)."""
    blocked = set(blocked_edges or [])
    best = {}
    flood = {}
    for e in edges:
        if e.get("id") in blocked or e.get("blocked", False):
            continue
        key = frozenset((e["from"], e["to"]))
        km = float(e["distance_km"])
        if key not in best or km < best[key]:
            best[key] = km
            flood[key] = bool(e.get("flood_prone"))
        elif km == best[key] and e.get("flood_prone"):
            flood[key] = True
    return best, flood


def _real_distance(path, edges, blocked_edges):
    best, _ = _edge_lookup(edges, blocked_edges)
    total = 0.0
    for a, b in zip(path, path[1:]):
        key = frozenset((a, b))
        if key not in best:
            return float("inf")  # ruta inválida
        total += best[key]
    return total


def _flood_segments(path, edges, blocked_edges):
    _, flood = _edge_lookup(edges, blocked_edges)
    return sum(
        1 for a, b in zip(path, path[1:])
        if flood.get(frozenset((a, b)), False)
    )


def _travel_minutes(km, people, has_transport=None):
    """Minutos estimados: a pie si el tramo es corto o hay pocas personas; si no, vehículo."""
    if has_transport is None:
        has_transport = km >= VEHICLE_THRESHOLD_KM and people >= 15
    speed = VEHICLE_SPEED_KMH if has_transport else WALK_SPEED_KMH
    return round(km / speed * 60, 1), ("vehículo" if has_transport else "a pie")


# ── Asignación de refugios ───────────────────────────────────────────────────

def _shelter_score(cost, capacity, remaining, flood_segs, real_km):
    """
    Puntuación menor = mejor.
    Combina: distancia efectiva, riesgo de inundación y aprovechamiento de capacidad.
    """
    if capacity <= 0:
        return float("inf")
    # Preferir refugios que puedan absorber un buen bloque de personas
    fill = min(remaining, capacity)
    # Costo base por persona
    per_person = cost / max(fill, 1)
    # Penalizar rutas con muchos tramos inundables
    flood_pen = 1.0 + 0.25 * flood_segs
    # Ligera preferencia por no dejar capacidad residual minúscula
    waste_pen = 1.0 + 0.05 * max(0, capacity - fill) / max(capacity, 1)
    return per_person * flood_pen * waste_pen * (1.0 + 0.01 * real_km)


def calculate_evacuation_plan(data, start_node, people, blocked_edges=None,
                              avoid_risk=False):
    """
    Asigna personas a refugios minimizando personas×km con conciencia de riesgo.

    Estrategia (greedy iterativo):
    1. Calcula rutas desde el origen a todos los refugios (Dijkstra con costos de riesgo).
    2. En cada paso elige el refugio con mejor score (distancia + riesgo + capacidad útil).
    3. Asigna el máximo posible a ese refugio y repite hasta cubrir a todos o agotar cupos.
    """
    if people <= 0:
        raise ValueError("La cantidad de personas debe ser mayor que cero.")
    if start_node not in data["nodes"]:
        raise ValueError("El punto de partida no existe.")

    blocked = list(blocked_edges or [])
    severity_map = _incident_nodes_by_severity(data)
    high_nodes = {n for n, s in severity_map.items() if s == "alta"}
    active = _active_alert_nodes(data)

    # Bloqueo automático de tramos que tocan nodos de gravedad Alta
    auto_block = _auto_blocked_edges(data["edges"], high_nodes, start_node)
    all_blocked = list(set(blocked) | auto_block)

    costs, previous = dijkstra(
        data["nodes"], data["edges"], start_node,
        all_blocked, avoid_risk,
        severity_map=severity_map, active_nodes=active,
    )

    # Precalcular ruta y distancia real a cada refugio con cupo
    reachable = []
    unreachable = []
    for shelter in data["shelters"]:
        cap = max(0, int(shelter["capacity"]))
        node = shelter["node"]
        c = costs.get(node, float("inf"))
        if c >= float("inf") or cap <= 0:
            unreachable.append(shelter["name"])
            continue
        route = reconstruct_path(previous, node)
        km = _real_distance(route, data["edges"], all_blocked)
        if km >= float("inf"):
            unreachable.append(shelter["name"])
            continue
        flooded = _flood_segments(route, data["edges"], all_blocked)
        reachable.append({
            "shelter": shelter,
            "cost": c,
            "route": route,
            "km": km,
            "flooded": flooded,
            "capacity": cap,
        })

    remaining = people
    assignments = []
    used = set()

    while remaining > 0:
        best = None
        best_score = float("inf")
        for cand in reachable:
            sid = cand["shelter"]["id"]
            if sid in used or cand["capacity"] <= 0:
                continue
            score = _shelter_score(
                cand["cost"], cand["capacity"], remaining,
                cand["flooded"], cand["km"],
            )
            if score < best_score:
                best_score = score
                best = cand
        if best is None:
            break

        assigned = min(remaining, best["capacity"])
        minutes, mode = _travel_minutes(best["km"], assigned)
        sh = best["shelter"]
        assignments.append({
            "shelter": sh["name"],
            "shelter_id": sh["id"],
            "people": assigned,
            "capacity": int(sh.get("capacity", best["capacity"])),  # capacidad original si existe
            "distance_km": round(best["km"], 2),
            "minutes": minutes,
            "travel_mode": mode,
            "route_ids": best["route"],
            "route_names": [data["nodes"][n]["name"] for n in best["route"]],
            "flood_segments": best["flooded"],
            "risk_cost": round(best["cost"], 2),
        })
        remaining -= assigned
        used.add(sh["id"])
        # Marcar capacidad agotada para no reelegir
        best["capacity"] = 0

    return {
        "start": data["nodes"][start_node]["name"],
        "start_id": start_node,
        "total_people": people,
        "assigned_people": people - remaining,
        "unassigned_people": remaining,
        "assignments": assignments,
        "unreachable": unreachable,
        "blocked_edges": all_blocked,
        "avoid_risk": bool(avoid_risk),
        "auto_blocked": len(auto_block),
        "note": (
            "Estimaciones académicas. No sustituyen instrucciones de autoridades "
            "ni planes certificados de SINAPROC / Bomberos."
        ),
    }


def nearest_shelters(data, start_node, k=2, avoid_risk=False, blocked_edges=None):
    """Los k refugios más cercanos por calles (ignora capacidad libre)."""
    severity_map = _incident_nodes_by_severity(data)
    high_nodes = {n for n, s in severity_map.items() if s == "alta"}
    active = _active_alert_nodes(data)
    blocked = list(blocked_edges or [])
    auto_block = _auto_blocked_edges(data["edges"], high_nodes, start_node)
    all_blocked = list(set(blocked) | auto_block)

    costs, previous = dijkstra(
        data["nodes"], data["edges"], start_node,
        all_blocked, avoid_risk,
        severity_map=severity_map, active_nodes=active,
    )
    ranked = sorted(
        (costs[s["node"]], s) for s in data["shelters"]
        if costs.get(s["node"], float("inf")) < float("inf")
    )
    out = []
    for _c, sh in ranked[:k]:
        route = reconstruct_path(previous, sh["node"])
        km = _real_distance(route, data["edges"], all_blocked)
        minutes, mode = _travel_minutes(km, 0, has_transport=False)
        out.append({
            "shelter": sh["name"],
            "shelter_id": sh["id"],
            "people": 0,
            "capacity": int(sh["capacity"]),
            "distance_km": round(km, 2),
            "minutes": minutes,
            "travel_mode": mode,
            "route_ids": route,
            "route_names": [data["nodes"][n]["name"] for n in route],
            "flood_segments": _flood_segments(route, data["edges"], all_blocked),
        })
    return out


def plan_for_alert(data, start_node, people, avoid_risk, occupied, active_nodes=None):
    """
    Plan automático para una alerta ciudadana.

    - Reparte personas entre refugios cercanos con cupo libre
      (capacidad − plazas ya ocupadas por otras alertas).
    - Preactiva los 2 refugios más cercanos como «Reserva» aunque no reciban gente.
    - Si se pasan active_nodes, el Dijkstra evita congestión en esos sectores.
    """
    if active_nodes is not None:
        data = {**data, "active_nodes": list(active_nodes)}

    free = []
    for sh in data["shelters"]:
        left = max(0, int(sh["capacity"]) - int(occupied.get(sh["id"], 0)))
        free.append({**sh, "capacity": left, "_orig_capacity": int(sh["capacity"])})

    plan = calculate_evacuation_plan(
        {**data, "shelters": free}, start_node, people, [], avoid_risk
    )

    for a in plan["assignments"]:
        a["rol"] = "Principal"
        # Restaurar capacidad nominal para mostrar en UI
        orig = next((s["_orig_capacity"] for s in free if s["id"] == a["shelter_id"]), a["capacity"])
        a["capacity"] = orig

    taken = {a["shelter_id"] for a in plan["assignments"]}
    for near in nearest_shelters(data, start_node, 2, avoid_risk):
        if near["shelter_id"] not in taken:
            near["rol"] = "Reserva"
            plan["assignments"].append(near)

    return plan


def suggest_blocked_by_type(data, alert_type, start_node):
    """
    Sugiere tramos a bloquear según el tipo de emergencia.
    Útil para que el operador vea recomendaciones; no cierra nada solo.
    """
    suggestions = []
    if alert_type in ("Inundación", "Deslizamiento"):
        for e in data["edges"]:
            if e.get("flood_prone") and (e["from"] == start_node or e["to"] == start_node):
                suggestions.append({
                    "id": e["id"],
                    "via": e["via"],
                    "reason": "Tramo inundable adyacente al sector de la alerta",
                })
    if alert_type in ("Incendio", "Sismo"):
        sev = _incident_nodes_by_severity(data)
        for e in data["edges"]:
            if sev.get(e["from"]) == "alta" or sev.get(e["to"]) == "alta":
                suggestions.append({
                    "id": e["id"],
                    "via": e["via"],
                    "reason": "Tramo conectado a zona de gravedad Alta",
                })
    # Deduplicar
    seen = set()
    unique = []
    for s in suggestions:
        if s["id"] not in seen:
            seen.add(s["id"])
            unique.append(s)
    return unique
