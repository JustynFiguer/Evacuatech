import os
import sys

# Si falta Flask, se explica el problema en lugar de cerrar la ventana sin avisar.
try:
    from flask import (Flask, render_template, request, redirect, url_for,
                       flash, jsonify, session, abort)
except ModuleNotFoundError:
    print("\n======================================================")
    print(" FALTA FLASK (el componente que hace funcionar la web)")
    print("======================================================")
    print(" Solucion: ejecute run_evacuatech.bat (lo instala solo),")
    print(" o escriba en una consola:  python -m pip install -r requirements.txt")
    if not os.environ.get("EVACUATECH_BAT"):
        input("\nPresione ENTER para cerrar esta ventana...")
    sys.exit(1)

from pathlib import Path
import db
import recursos
import geo
from algorithms import plan_for_alert
import auth
from auth import login_required, csrf_token, check_csrf
import secrets, time
import json as _json

app = Flask(__name__)
db.init_db()            # crea la base SQLite y carga el escenario la primera vez
auth.ensure_default_user()
app.secret_key = db.get_secret()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("EVACUATECH_HTTPS") == "1",
                  MAX_CONTENT_LENGTH=64 * 1024)
if os.environ.get("EVACUATECH_PROXY") == "1":      # detrás de un proxy HTTPS (Render, etc.)
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

PROJECT = {
    "universidad": "Universidad de Panamá",
    "facultad": "Facultad de Informática, Electrónica y Comunicaciones (FIEC)",
    "curso": "Programación III",
    "proyecto": "EvacuaTech · Evacuación de sectores ante desastres",
    "profesora": "Lisbeth Ramos",
    "periodo": "II Semestre 2026",
    "desarrolladores": ["Wilfredo Mosquera", "Justiniano Figueroa"],
}
AUTO_ANSWER = os.environ.get("EVACUATECH_AUTO") == "1"   # 1 = contestar y asignar plazas sin intervención
ALERT_TYPES = ("Inundación", "Incendio", "Sismo", "Deslizamiento",
               "Persona atrapada o herida", "Otro")
# Servidores para que el audio de la llamada atraviese el router (STUN público por defecto).
# Para redes móviles estrictas se puede añadir un servidor TURN:
#   EVACUATECH_ICE='[{"urls":"stun:stun.l.google.com:19302"},{"urls":"turn:host:3478","username":"u","credential":"p"}]'
try:
    ICE_SERVERS = _json.loads(os.environ.get("EVACUATECH_ICE", "")) or None
except ValueError:
    ICE_SERVERS = None
ICE_SERVERS = ICE_SERVERS or [{"urls": ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"]}]
RES_HITS = {}  # reservas por IP: {ip: [marcas_de_tiempo]}
FAILS = {}  # intentos fallidos de login por IP: {ip: (cantidad, hasta_cuando)}

@app.context_processor
def inject_globals():
    return {"proj": PROJECT, "csrf_token": csrf_token, "user": session.get("user_name"),
            "ice_servers": ICE_SERVERS}

@app.route("/")
def home():
    return redirect(url_for("panel") if session.get("user") else url_for("splash"))

@app.route("/splash")
def splash():
    if session.get("user"):
        return redirect(url_for("panel"))
    return render_template("splash.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user"):
        return redirect(url_for("panel"))
    error = None
    if request.method == "POST":
        ip = request.remote_addr or "?"
        count, until = FAILS.get(ip, (0, 0))
        if count >= 5 and time.time() < until:
            error = "Demasiados intentos. Espere un minuto e intente de nuevo."
        else:
            name = auth.verify(request.form.get("usuario"), request.form.get("clave"))
            if name:
                FAILS.pop(ip, None)
                session.clear()
                session["user"] = request.form["usuario"].strip().lower()
                session["user_name"] = name
                return redirect(url_for("panel"))
            FAILS[ip] = (count + 1, time.time() + 60)
            error = "Usuario o contraseña incorrectos."
    return render_template("login.html", error=error)

@app.route("/salir", methods=["POST"])
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("login"))

def _describe(plan, alert):
    """Texto del seguimiento: qué logística organizó el sistema."""
    need = alert["refugio_personas"]
    if not need:
        return "Logística organizada: sin traslado a refugio; equipo de rescate y apoyo en camino."
    go = [a for a in plan["assignments"] if a.get("people", 0) > 0] if plan else []
    if not go:
        return "Buscando refugio con cupo para %d persona(s)." % need
    parts = []
    for a in go:
        mode = a.get("travel_mode", "")
        mode_txt = (" · " + mode) if mode else ""
        flood = (" · %d tramo(s) inundable(s)" % a["flood_segments"]) if a.get("flood_segments") else ""
        parts.append("%s (%d plazas, %s km, ~%s min%s%s)" % (
            a["shelter"], a["people"], a["distance_km"], a.get("minutes", "?"), mode_txt, flood))
    txt = "; ".join(parts)
    if plan.get("unassigned_people"):
        txt += ". Faltan %d plazas: se busca otro refugio" % plan["unassigned_people"]
    extra = ""
    if plan.get("auto_blocked"):
        extra = " Se evitaron %d tramo(s) de alto riesgo." % plan["auto_blocked"]
    return "Logística organizada. Refugio activado: " + txt + "." + extra

def auto_plan(alert_id):
    """Logística automática de una llamada: refugios cercanos, ruta y reparto según el cupo libre."""
    alert = db.get_alert(alert_id)
    if not alert:
        return None
    plan = None
    if alert["refugio_personas"] > 0:
        data = db.load_data()
        # Evitar riesgo en inundación/deslizamiento; también en incendio/sismo
        # para rodear zonas con incidentes de gravedad alta.
        avoid = alert["tipo"] in ("Inundación", "Deslizamiento", "Incendio", "Sismo")
        # Nodos con otras alertas activas → el algoritmo penaliza congestión
        active_nodes = [
            a["nodo"] for a in db.list_alerts()
            if a["estado"] != "Llamada resuelta" and a["id"] != alert_id
        ]
        plan = plan_for_alert(
            data, alert["nodo"], alert["refugio_personas"], avoid,
            db.shelter_occupancy(exclude_alert=alert_id),
            active_nodes=active_nodes,
        )
        db.save_alert_plan(alert_id, plan["assignments"])
    else:
        db.save_alert_plan(alert_id, [])
    return plan, _describe(plan, alert)

def process_call(alert_id):
    """Llamada recibida -> En proceso: el sistema organiza todo solo, sin pasos manuales."""
    plan, detail = auto_plan(alert_id)
    db.set_alert_state(alert_id, "En proceso", detail)
    return plan

def global_replan():
    """Reasigna TODAS las alertas activas que necesitan refugio, por prioridad.
    Libera mentalmente los cupos de las que están En proceso y vuelve a repartir
    empezando por las más urgentes (heridos, incendio, sismo, más personas).
    """
    data = db.load_data()
    alerts = [a for a in db.list_alerts()
              if a["estado"] in ("Llamada recibida", "En proceso") and a["refugio_personas"] > 0]
    if not alerts:
        return 0, "No hay llamadas activas que necesiten refugio."

    def prio(a):
        return (-recursos.priority_score(a["tipo"], a["personas"], a["refugio_personas"]), a["id"])
    alerts.sort(key=prio)

    # Ocupación base: solo reservas (no planes de alertas que vamos a recalcular)
    from collections import defaultdict
    occupied = defaultdict(int)
    for r in db.list_reservations(active_only=True):
            occupied[r["refugio"]] += int(r["personas"])

    # Nodos activos (todos los de este lote)
    active_nodes = [a["nodo"] for a in alerts]
    done = 0
    details = []
    for al in alerts:
        avoid = al["tipo"] in ("Inundación", "Deslizamiento", "Incendio", "Sismo")
        others = [n for n in active_nodes if n != al["nodo"]]
        plan = plan_for_alert(
            data, al["nodo"], al["refugio_personas"], avoid,
            dict(occupied), active_nodes=others,
        )
        db.save_alert_plan(al["id"], plan["assignments"])
        # Actualizar ocupación con lo que acabamos de asignar
        for a in plan["assignments"]:
            if a.get("people", 0) > 0:
                occupied[a["shelter_id"]] += a["people"]
        detail = _describe(plan, al)
        if al["estado"] == "Llamada recibida":
            db.set_alert_state(al["id"], "En proceso", "Replanificación global. " + detail)
        else:
            db.add_event(al["id"], al["estado"], "Replanificación global. " + detail)
        done += 1
        details.append("#%d → %d plazas" % (al["id"], plan.get("assigned_people", 0)))
    return done, "Replanificadas %d llamada(s): %s." % (done, "; ".join(details))


def panel_context(data):
    alerts = db.list_alerts()
    # Prioridad: alertas activas más urgentes primero (heridos/incendio/sismo + más personas)
    def _prio(a):
        if a["estado"] == "Llamada resuelta":
            return (1, 0, -a["id"])  # resueltas al final
        return (0, -recursos.priority_score(a["tipo"], a["personas"], a["refugio_personas"]), -a["id"])
    alerts = sorted(alerts, key=_prio)
    raw, events = db.get_plans(), db.get_events()
    names = {s["id"]: s["name"] for s in data["shelters"]}
    plans, res, unassigned, routes, by_node, disasters, lejos = {}, {}, {}, [], {}, {}, {}
    for al in alerts:
        rows = raw.get(al["id"], [])
        plans[al["id"]] = [{
            "refugio": names.get(r["refugio"], r["refugio"]), "personas": r["personas"],
            "km": r["km"], "minutos": r["minutos"], "rol": r["rol"],
            "ruta_names": [data["nodes"][n]["name"] for n in r["ruta"].split(",") if n in data["nodes"]],
            "liberado": r["liberado"],
        } for r in rows]
        km = geo.km_to_sector(al["lat"], al["lng"], al["nodo"])
        if km is not None and km > geo.FAR_KM:
            lejos[al["id"]] = round(km, 1)
        unassigned[al["id"]] = max(0, al["refugio_personas"] - sum(r["personas"] for r in rows))
        res[al["id"]] = recursos.estimate(al["tipo"], al["personas"],
                                          max([r["km"] for r in rows if r["personas"]] or [0]),
                                          al["refugio_personas"])
        if al["estado"] != "Llamada resuelta":
            by_node[al["nodo"]] = by_node.get(al["nodo"], 0) + al["personas"]
            d = disasters.setdefault(al["nodo"], {"nodo": al["nodo"], "tipos": [], "personas": 0, "llamadas": 0})
            if al["tipo"] not in d["tipos"]:
                d["tipos"].append(al["tipo"])
            d["personas"] += al["personas"]; d["llamadas"] += 1
            routes += [r["ruta"].split(",") for r in rows if r["personas"] and "," in r["ruta"]]
    states = db.shelter_states()
    by_shelter_node = {s["node"]: {**states[s["id"]], "name": s["name"]}
                       for s in data["shelters"] if s["id"] in states}
    return {"alerts": alerts, "events": events, "alert_by_node": by_node,
            "resumen": db.alert_summary(), "plans": plans, "recursos": res,
            "unassigned": unassigned, "alert_routes": routes, "lejos": lejos, "disasters": list(disasters.values()),
            "shelter_state": states, "shelter_by_node": by_shelter_node,
            "held": db.held_by_alert(), "reservas": db.list_reservations(), "res_resumen": db.reservation_summary(),
            "libres": db.free_places()}

@app.route("/panel")
@login_required
def panel():
    data = db.load_data()
    return render_template("index.html", data=data, types=ALERT_TYPES, sector_gps=geo.NODE_GPS,
                           far_km=geo.FAR_KM, **panel_context(data))

# ---------- Llamada de emergencia (página pública, pensada para el celular) ----------
def _clean(text, limit):
    return " ".join((text or "").split())[:limit]

# ---------- Llamada entrante: suena en el celular hasta que el operador conteste ----------
@app.route("/llamada/iniciar", methods=["POST"])
def llamada_iniciar():
    check_csrf()
    code = db.ring_start(request.remote_addr or "")
    if not code:
        return jsonify({"error": "Ya tiene llamadas en curso. Espere un momento."}), 429
    return jsonify({"codigo": code})

@app.route("/api/llamada/<codigo>")
def llamada_estado(codigo):
    info = db.ring_poll(codigo)
    if info is None:
        return jsonify({"estado": "Perdida"}), 404
    return jsonify(info)

@app.route("/llamada/<codigo>/colgar", methods=["POST"])
def llamada_colgar(codigo):
    """El llamante cuelga (también por sendBeacon al cerrar la página)."""
    if not db.ring_set(codigo, "Colgada", only_from="Sonando"):
        db.ring_set(codigo, "Colgada", only_from="Contestada")
    return ("", 204)

@app.route("/llamada/<codigo>/contestar", methods=["POST"])
@login_required
def llamada_contestar(codigo):
    check_csrf()
    ok = db.ring_set(codigo, "Contestada", only_from="Sonando")
    return jsonify({"ok": bool(ok)}), (200 if ok else 409)

@app.route("/llamada/<codigo>/terminar", methods=["POST"])
@login_required
def llamada_terminar(codigo):
    """El operador corta el audio. El formulario sigue disponible para terminar de registrar."""
    check_csrf()
    db.ring_set(codigo, "Colgada", only_from="Contestada")
    # Si ya se reportó la logística, al finalizar la llamada queda «Llamada resuelta»
    # (se ve en el panel y en el seguimiento de quien llamó). Las plazas siguen ocupadas hasta «Desocupar plazas».
    call = db.ring_get(codigo)
    if call and call.get("alerta_codigo"):
        al = db.get_alert_by_code(call["alerta_codigo"])
        if al and al["estado"] != "Llamada resuelta":
            db.set_alert_state(al["id"], "Llamada resuelta", "Llamada finalizada: emergencia atendida.")
    return ("", 204)

@app.route("/llamada/<codigo>/ubicacion", methods=["POST"])
def llamada_ubicacion(codigo):
    """El celular envía su GPS solo: la persona que llama no tiene que escribir nada."""
    d = request.get_json(silent=True) or {}
    try:
        lat, lng = float(d.get("lat")), float(d.get("lng"))
        acc = float(d["acc"]) if d.get("acc") is not None else None
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"ok": False}), 400
    return jsonify({"ok": bool(db.ring_location(codigo, lat, lng, acc))})

# ---- Señalización WebRTC: el audio va directo celular <-> operador; el servidor solo pasa los mensajes ----
SIGNAL_TYPES = ("offer", "answer", "candidate")

def _store_signal(codigo, de):
    d = request.get_json(silent=True) or {}
    call = db.ring_get(codigo)
    if not call or call["estado"] not in ("Sonando", "Contestada"):
        return jsonify({"ok": False}), 404
    tipo, datos = d.get("tipo"), d.get("datos")
    if tipo not in SIGNAL_TYPES or not isinstance(datos, (dict, str)):
        return jsonify({"ok": False}), 400
    db.signal_add(codigo, de, tipo, _json.dumps(datos))
    return jsonify({"ok": True})

def _read_signals(codigo, de):
    try:
        since = int(request.args.get("desde", "0"))
    except ValueError:
        since = 0
    rows = db.signal_list(codigo, de, since)
    return jsonify({"senales": [{"id": r["id"], "tipo": r["tipo"], "datos": _json.loads(r["datos"])} for r in rows]})

@app.route("/llamada/<codigo>/senal", methods=["POST"])
def senal_celular(codigo):                     # el celular envía (el código secreto de la llamada es la credencial)
    return _store_signal(codigo, "celular")

@app.route("/api/llamada/<codigo>/senales")
def senales_para_celular(codigo):              # el celular lee lo que envió el operador
    return _read_signals(codigo, "operador")

@app.route("/llamada/<codigo>/senal-op", methods=["POST"])
@login_required
def senal_operador(codigo):
    check_csrf()
    return _store_signal(codigo, "operador")

@app.route("/api/llamada/<codigo>/senales-op")
@login_required
def senales_para_operador(codigo):             # el operador lee lo que envió el celular
    return _read_signals(codigo, "celular")

@app.route("/api/llamadas-entrantes")
@login_required
def llamadas_entrantes():
    ringing, connected = db.ring_active()
    return jsonify({"sonando": ringing, "conectadas": connected})

@app.route("/alerta")
def alerta():
    """Página pública del celular: solo botón LLAMAR y conversación por voz (sin formulario)."""
    return render_template("alerta.html")

@app.route("/llamada/<codigo>/registrar", methods=["POST"])
@login_required
def llamada_registrar(codigo):
    """El OPERADOR llena el formulario mientras habla con el llamante; aquí se guarda el reporte."""
    check_csrf()
    call = db.ring_get(codigo)
    if not call or not call["contestada"] or call["alerta_codigo"]:
        return jsonify({"ok": False, "error": "Esta llamada ya fue registrada o ya no existe."}), 409
    data = db.load_data()
    form = request.form
    node, kind = form.get("sector", ""), form.get("tipo", "")
    try:
        people = int(form.get("personas", "0"))
        shelter = int(form.get("refugio", form.get("personas", "0")))
    except ValueError:
        people, shelter = 0, -1
    phone = "".join(ch for ch in form.get("telefono", "") if ch.isdigit() or ch in "+- ")[:20]
    error = None
    if node not in data["nodes"]:
        error = "Elija el sector donde ocurre la emergencia."
    elif kind not in ALERT_TYPES:
        error = "Elija el tipo de emergencia."
    elif not (1 <= people <= 500):
        error = "Indique cuántas personas están en peligro (de 1 a 500)."
    elif not (0 <= shelter <= people):
        error = "Las personas que necesitan refugio no pueden ser más que las que están en peligro."
    if error:
        return jsonify({"ok": False, "error": error}), 400
    alert_id, code = db.add_alert(node, people, shelter, kind, _clean(form.get("descripcion"), 300),
                                  _clean(form.get("nombre"), 60), phone, call["lat"], call["lng"])
    db.add_incident("Llamada #%d: %s" % (alert_id, kind), kind, node, recursos.severity(kind, people), alerta=alert_id)
    db.ring_finish(codigo, code, keep_open=True)   # la llamada NO se corta: solo con «Finalizar llamada»
    process_call(alert_id)          # la logística se organiza YA, sin esperar a que termine la llamada
    ctx = panel_context(data)
    html = render_template("_logistica.html", a=db.get_alert(alert_id), data=data, **ctx)
    return jsonify({"ok": True, "id": alert_id, "codigo": code, "html": html})

@app.route("/seguimiento/<codigo>")
def seguimiento(codigo):
    """Un solo seguimiento, el mismo que ve el operador (se actualiza solo)."""
    alert = db.get_alert_by_code(codigo)
    if not alert:
        abort(404)
    data = db.load_data()
    names = {s["id"]: s["name"] for s in data["shelters"]}
    refugios = [{"refugio": names.get(r["refugio"], r["refugio"]), "personas": r["personas"],
                 "km": r["km"], "minutos": r["minutos"],
                 "ruta_names": [data["nodes"][n]["name"] for n in r["ruta"].split(",") if n in data["nodes"]]}
                for r in db.get_plans().get(alert["id"], []) if r["personas"] > 0 and not r["liberado"]]
    return render_template("seguimiento.html", a=alert, events=db.get_events(alert["id"]),
                           refugios=refugios, sector=data["nodes"][alert["nodo"]]["name"],
                           pendientes=max(0, alert["refugio_personas"] - sum(r["personas"] for r in db.get_plans().get(alert["id"], []))) if alert["estado"] == "En proceso" else 0)

@app.route("/api/seguimiento/<codigo>")
def seguimiento_api(codigo):
    alert = db.get_alert_by_code(codigo)
    if not alert:
        abort(404)
    return jsonify({"estado": alert["estado"], "eventos": len(db.get_events(alert["id"]))})

@app.route("/api/alertas")
@login_required
def alerts_api():
    return jsonify({"resumen": db.alert_summary(),
                    "ultima": max([a["id"] for a in db.list_alerts()] or [0])})

@app.route("/alerta/<int:alert_id>/resolver", methods=["POST"])
@login_required
def alert_resolve(alert_id):
    check_csrf()
    al = db.get_alert(alert_id)
    if al and al["estado"] != "Llamada resuelta":
        db.set_alert_state(alert_id, "Llamada resuelta", "Emergencia atendida.")
        held = db.held_by_alert().get(alert_id, 0)
        flash("Llamada #%d resuelta.%s" % (alert_id, (" Sus %d plaza(s) siguen ocupadas hasta que pulse «Desocupar plazas»." % held) if held else ""), "success")
    return redirect(url_for("panel") + "#llamadas")

@app.route("/alerta/<int:alert_id>/contestar", methods=["POST"])
@login_required
def alert_answer(alert_id):
    """El centro de control contesta la llamada: recién ahora el sistema asigna refugio
    y descuenta las plazas (quedan guardadas en la base de datos)."""
    check_csrf()
    al = db.get_alert(alert_id)
    if al and al["estado"] == "Llamada recibida":
        process_call(alert_id)
        held = db.held_by_alert().get(alert_id, 0)
        flash("Llamada #%d contestada. %s" % (alert_id, ("Se asignaron %d plaza(s) y quedaron descontadas." % held) if held else "No requiere refugio."), "success")
    return redirect(url_for("panel") + "#llamadas")

@app.route("/alerta/<int:alert_id>/desocupar", methods=["POST"])
@login_required
def alert_release(alert_id):
    """«Pasó el peligro»: el operador desocupa a mano las plazas de esta llamada."""
    check_csrf()
    if db.get_alert(alert_id):
        n = db.release_alert_places(alert_id)
        flash("Pasó el peligro en la llamada #%d: %d plaza(s) desocupada(s)." % (alert_id, n) if n
              else "Esa llamada no tenía plazas ocupadas.", "success")
    return redirect(url_for("panel") + "#llamadas")

@app.route("/refugio/<rid>/desocupar", methods=["POST"])
@login_required
def shelter_release(rid):
    """Desocupa manualmente las plazas de evacuados de un refugio."""
    check_csrf()
    data = db.load_data()
    sh = next((x for x in data["shelters"] if x["id"] == rid), None)
    if not sh:
        abort(404)
    n = db.release_shelter_places(rid)
    flash("%s: %d plaza(s) desocupada(s)." % (sh["name"], n) if n
          else "%s no tenía plazas de evacuados ocupadas." % sh["name"], "success")
    return redirect(url_for("panel") + "#refugios")

@app.route("/alerta/<int:alert_id>/plan", methods=["POST"])
@login_required
def alert_replan(alert_id):
    check_csrf()
    al = db.get_alert(alert_id)
    if al and al["estado"] == "En proceso":
        _plan, detail = auto_plan(alert_id)
        db.add_event(alert_id, al["estado"], "Plan recalculado con los cupos actuales. " + detail)
        flash("Logística de la llamada #%d recalculada." % alert_id, "success")
    return redirect(url_for("panel") + "#llamadas")

@app.route("/replanificar-todo", methods=["POST"])
@login_required
def replanificar_todo():
    """Reasigna todas las llamadas activas por prioridad (las más urgentes primero)."""
    check_csrf()
    n, msg = global_replan()
    flash(msg if n else "No había llamadas activas que necesitaran refugio.", "success" if n else "error")
    return redirect(url_for("panel") + "#llamadas")

@app.route("/alerta/<int:alert_id>/informe")
@login_required
def alert_informe(alert_id):
    """Informe imprimible de una llamada (use Imprimir → Guardar como PDF del navegador)."""
    al = db.get_alert(alert_id)
    if not al:
        abort(404)
    data = db.load_data()
    names = {s["id"]: s["name"] for s in data["shelters"]}
    raw = db.get_plans().get(alert_id, [])
    plans = [{
        "refugio": names.get(r["refugio"], r["refugio"]),
        "personas": r["personas"], "km": r["km"], "minutos": r["minutos"],
        "rol": r["rol"], "liberado": r["liberado"],
        "ruta_names": [data["nodes"][n]["name"] for n in r["ruta"].split(",") if n in data["nodes"]],
    } for r in raw]
    events = db.get_events(alert_id)
    res = recursos.estimate(al["tipo"], al["personas"],
                            max([r["km"] for r in raw if r["personas"]] or [0]),
                            al["refugio_personas"])
    prio = recursos.priority_score(al["tipo"], al["personas"], al["refugio_personas"])
    return render_template("informe.html", a=al, sector=data["nodes"][al["nodo"]]["name"],
                           plans=plans, events=events, recursos=res, priority=prio,
                           data=data)

# ---------- Reservas de plazas en refugios (se guardan en la base de datos) ----------
def _read_reservation(form, data):
    """Valida el formulario de reserva. Devuelve (error, refugio, nombre, personas, telefono)."""
    shelter = form.get("refugio", "")
    name = _clean(form.get("nombre"), 60)
    phone = "".join(ch for ch in form.get("telefono", "") if ch.isdigit() or ch in "+- ")[:20]
    try:
        people = int(form.get("personas", "0"))
    except ValueError:
        people = 0
    error = None
    if shelter not in {s["id"] for s in data["shelters"]}:
        error = "Elija el refugio donde quiere reservar."
    elif not name:
        error = "Escriba el nombre de quien reserva."
    elif not (1 <= people <= 200):
        error = "Indique cuántas personas (de 1 a 200)."
    return error, shelter, name, people, phone

def _try_reserve(form, data):
    """Intenta guardar la reserva. Devuelve (error, código)."""
    error, shelter, name, people, phone = _read_reservation(form, data)
    if error:
        return error, None
    try:
        _rid, code = db.add_reservation(shelter, name, people, phone)
    except db.SinCupo as e:
        libres = e.args[0]
        return ("Ese refugio solo tiene %d plaza(s) libre(s). Pruebe con menos personas u otro refugio." % libres
                if libres else "Ese refugio ya no tiene plazas libres. Elija otro."), None
    return None, code

@app.route("/reservar", methods=["GET", "POST"])
def reservar():
    data = db.load_data()
    error, form = None, {}
    if request.method == "POST":
        check_csrf()
        form = request.form
        ip = request.remote_addr or "?"
        now = time.time()
        hits = [t for t in RES_HITS.get(ip, []) if now - t < 600]
        if form.get("web"):                          # campo trampa para robots
            return redirect(url_for("reservar"))
        if len(hits) >= 8:
            error = "Hizo muchas reservas seguidas. Espere unos minutos e intente de nuevo."
        else:
            error, code = _try_reserve(form, data)
            if not error:
                hits.append(now); RES_HITS[ip] = hits
                return redirect(url_for("reserva", codigo=code))
    return render_template("reservar.html", shelters=data["shelters"], libres=db.free_places(),
                           error=error, form=form)

@app.route("/reserva/<codigo>")
def reserva(codigo):
    r = db.get_reservation_by_code(codigo)
    if not r:
        abort(404)
    return render_template("reserva.html", r=r)

@app.route("/reserva/<codigo>/cancelar", methods=["POST"])
def reserva_cancelar(codigo):
    check_csrf()
    if not db.get_reservation_by_code(codigo):
        abort(404)
    db.cancel_reservation(code=codigo)
    return redirect(url_for("reserva", codigo=codigo))

@app.route("/reservas/crear", methods=["POST"])
@login_required
def reserva_crear():
    """El operador registra una reserva desde el panel (por teléfono o en persona)."""
    check_csrf()
    error, code = _try_reserve(request.form, db.load_data())
    if error:
        flash(error, "error")
    else:
        flash("Reserva guardada. Código para el ciudadano: %s" % code, "success")
    return redirect(url_for("panel") + "#reservas")

@app.route("/reservas/<int:res_id>/cancelar", methods=["POST"])
@login_required
def reserva_cancelar_panel(res_id):
    check_csrf()
    if db.cancel_reservation(res_id=res_id):
        flash("Reserva #%d cancelada. Las plazas quedaron libres." % res_id, "success")
    return redirect(url_for("panel") + "#reservas")

@app.route("/api/reservas")
@login_required
def reservas_api():
    return jsonify({"resumen": db.reservation_summary(), "reservas": db.list_reservations()})

@app.route("/api/escenario")
@login_required
def scenario_api():
    return jsonify(db.load_data())

def lan_ip():
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None

def find_free_port(first=5000, last=5010, host="127.0.0.1"):
    """Devuelve el primer puerto libre entre 5000 y 5010 (por si otro programa usa el 5000)."""
    import socket
    for port in range(first, last + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, port))
                return port
            except OSError:
                continue
    raise OSError(f"No hay puertos libres entre {first} y {last}.")

def pause_if_needed():
    # El archivo .bat ya hace su propia pausa; al abrir app.py directamente se espera aqui.
    if not os.environ.get("EVACUATECH_BAT"):
        input("\nPresione ENTER para cerrar esta ventana...")

if __name__ == "__main__":
    try:
        import threading
        import webbrowser
        lan = os.environ.get("EVACUATECH_LAN") == "1"   # 1 = visible para celulares en el mismo Wi-Fi
        host = "0.0.0.0" if lan else "127.0.0.1"
        port = find_free_port(host=host)
        # El micrófono del celular SOLO funciona con https. EVACUATECH_SSL=1 crea un certificado local de prueba.
        ssl_ctx = None
        if os.environ.get("EVACUATECH_SSL") == "1":
            try:
                import cryptography  # noqa: F401
                ssl_ctx = "adhoc"
            except ModuleNotFoundError:
                print("\n Para https local instale:  python -m pip install cryptography\n")
                pause_if_needed(); sys.exit(1)
        scheme = "https" if ssl_ctx else "http"
        url = f"{scheme}://127.0.0.1:{port}"
        print("\n======================================================")
        print(" EVACUATECH ESTA EN EJECUCION")
        print(f" Se abrira el navegador en {url}")
        print(" (si no se abre solo, copie esa direccion en Chrome o Edge)")
        print(" Mantenga esta ventana abierta mientras utiliza el sistema")
        if lan and lan_ip():
            print(f" Desde un celular (mismo Wi-Fi): {scheme}://{lan_ip()}:{port}/alerta")
            if not ssl_ctx:
                print(" AVISO: sin https el celular NO puede usar el micrófono. Use EVACUATECH_SSL=1")
        print(" Para detenerlo, presione CTRL+C")
        print("======================================================\n", flush=True)
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
        app.run(host=host, port=port, debug=False, use_reloader=False, ssl_context=ssl_ctx)
    except Exception as error:
        import traceback
        print("\nNo se pudo iniciar EvacuaTech.")
        traceback.print_exc()
        print(f"\nDetalle: {error}")
        pause_if_needed()
        sys.exit(1)
