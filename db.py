"""Base de datos SQLite de EvacuaTech (sqlite3 viene incluido con Python)."""
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

from seed_data import ESCENARIO

DB_FILE = Path(__file__).parent / "data" / "evacuatech.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS config (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usuarios (
    usuario TEXT PRIMARY KEY,
    nombre  TEXT NOT NULL,
    hash    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodos (
    id      TEXT PRIMARY KEY,
    nombre  TEXT NOT NULL,
    detalle TEXT,
    x       REAL NOT NULL,
    y       REAL NOT NULL,
    tipo    TEXT NOT NULL CHECK (tipo IN ('origin','junction','shelter'))
);
CREATE TABLE IF NOT EXISTS tramos (
    id          TEXT PRIMARY KEY,
    desde       TEXT NOT NULL REFERENCES nodos(id),
    hasta       TEXT NOT NULL REFERENCES nodos(id),
    via         TEXT NOT NULL,
    distancia_km REAL NOT NULL CHECK (distancia_km >= 0),
    inundable   INTEGER NOT NULL DEFAULT 0 CHECK (inundable IN (0,1))
);
CREATE TABLE IF NOT EXISTS refugios (
    id        TEXT PRIMARY KEY,
    nombre    TEXT NOT NULL,
    nodo      TEXT NOT NULL REFERENCES nodos(id),
    capacidad INTEGER NOT NULL CHECK (capacidad > 0),
    tipo      TEXT,
    nota      TEXT
);
CREATE TABLE IF NOT EXISTS incidentes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo    TEXT NOT NULL,
    tipo      TEXT NOT NULL,
    nodo      TEXT NOT NULL REFERENCES nodos(id),
    gravedad  TEXT NOT NULL CHECK (gravedad IN ('Alta','Media','Baja')),
    creado    TEXT NOT NULL,
    alerta    INTEGER
);
CREATE TABLE IF NOT EXISTS alertas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo          TEXT NOT NULL UNIQUE,
    creado          TEXT NOT NULL,
    nodo            TEXT NOT NULL REFERENCES nodos(id),
    personas        INTEGER NOT NULL CHECK (personas > 0),
    refugio_personas INTEGER NOT NULL DEFAULT 0 CHECK (refugio_personas >= 0),
    tipo            TEXT NOT NULL,
    descripcion     TEXT NOT NULL DEFAULT '',
    nombre          TEXT NOT NULL DEFAULT '',
    telefono        TEXT NOT NULL DEFAULT '',
    lat             REAL,
    lng             REAL,
    estado          TEXT NOT NULL DEFAULT 'Llamada recibida'
                    CHECK (estado IN ('Llamada recibida','En proceso','Llamada resuelta'))
);
CREATE TABLE IF NOT EXISTS alerta_eventos (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    alerta  INTEGER NOT NULL REFERENCES alertas(id) ON DELETE CASCADE,
    estado  TEXT NOT NULL,
    fecha   TEXT NOT NULL,
    detalle TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS alerta_plan (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    alerta   INTEGER NOT NULL REFERENCES alertas(id) ON DELETE CASCADE,
    refugio  TEXT NOT NULL REFERENCES refugios(id),
    personas INTEGER NOT NULL CHECK (personas >= 0),
    km       REAL NOT NULL,
    minutos  REAL NOT NULL,
    ruta     TEXT NOT NULL,
    rol      TEXT NOT NULL CHECK (rol IN ('Principal','Reserva')),
    liberado TEXT
);
CREATE TABLE IF NOT EXISTS llamadas_entrantes (
    codigo   TEXT PRIMARY KEY,
    creado   TEXT NOT NULL,
    visto    REAL NOT NULL,
    estado   TEXT NOT NULL CHECK (estado IN ('Sonando','Contestada','Colgada','Perdida','Completada')),
    ip       TEXT,
    contestada TEXT,
    alerta_codigo TEXT,
    lat      REAL,
    lng      REAL,
    precision_m REAL
);
CREATE TABLE IF NOT EXISTS senales (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    llamada TEXT NOT NULL,
    de      TEXT NOT NULL CHECK (de IN ('celular','operador')),
    tipo    TEXT NOT NULL,
    datos   TEXT NOT NULL,
    creado  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_senales ON senales (llamada, de, id);
CREATE TABLE IF NOT EXISTS reservas (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo   TEXT NOT NULL UNIQUE,
    creado   TEXT NOT NULL,
    refugio  TEXT NOT NULL REFERENCES refugios(id),
    nombre   TEXT NOT NULL,
    telefono TEXT NOT NULL DEFAULT '',
    personas INTEGER NOT NULL CHECK (personas > 0),
    estado   TEXT NOT NULL DEFAULT 'Activa' CHECK (estado IN ('Activa','Cancelada')),
    cancelado TEXT
);
"""


def connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db():
    """Crea las tablas y, si la base está vacía, carga el escenario inicial."""
    with connect() as c:
        old = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='alertas'").fetchone()
        migrate = bool(old) and "Llamada resuelta" not in old["sql"]
        if migrate:                                 # el esquema anterior usaba otros estados
            c.execute("PRAGMA foreign_keys=OFF")        # evita que se borren los planes al reemplazar la tabla
            c.execute("PRAGMA legacy_alter_table=ON")
            c.execute("ALTER TABLE alertas RENAME TO alertas_old")
        c.executescript(SCHEMA)
        if migrate:
            c.execute("""INSERT INTO alertas (id,codigo,creado,nodo,personas,refugio_personas,tipo,
                         descripcion,nombre,telefono,lat,lng,estado)
                         SELECT id, lower(hex(randomblob(5))), creado, nodo, personas, personas, tipo,
                         descripcion, nombre, telefono, lat, lng,
                         CASE estado WHEN 'Nueva' THEN 'Llamada recibida'
                                     WHEN 'En atención' THEN 'En proceso' ELSE 'Llamada resuelta' END
                         FROM alertas_old""")
            c.execute("""INSERT INTO alerta_eventos (alerta,estado,fecha,detalle)
                         SELECT id,'Llamada recibida',creado,'Llamada migrada' FROM alertas""")
            c.execute("DROP TABLE alertas_old")
            c.execute("PRAGMA legacy_alter_table=OFF")
            c.commit()
            c.execute("PRAGMA foreign_keys=ON")
        pcols = [r["name"] for r in c.execute("PRAGMA table_info(alerta_plan)")]
        if "liberado" not in pcols:                 # bases anteriores: las plazas se liberaban solas
            c.execute("ALTER TABLE alerta_plan ADD COLUMN liberado TEXT")
            c.execute("UPDATE alerta_plan SET liberado=? WHERE alerta IN "
                      "(SELECT id FROM alertas WHERE estado='Llamada resuelta')", (_now(),))
        lcols = [r["name"] for r in c.execute("PRAGMA table_info(llamadas_entrantes)")]
        for col, typ in (("alerta_codigo", "TEXT"), ("lat", "REAL"), ("lng", "REAL"), ("precision_m", "REAL")):
            if col not in lcols:                    # bases anteriores a la llamada por voz
                c.execute("ALTER TABLE llamadas_entrantes ADD COLUMN %s %s" % (col, typ))
        cols = [r["name"] for r in c.execute("PRAGMA table_info(incidentes)")]
        if "alerta" not in cols:                    # bases creadas con versiones anteriores
            c.execute("ALTER TABLE incidentes ADD COLUMN alerta INTEGER")
        if c.execute("SELECT COUNT(*) FROM nodos").fetchone()[0] == 0:
            e = ESCENARIO
            c.executemany("INSERT INTO nodos VALUES (?,?,?,?,?,?)",
                          [(k, n["name"], n.get("detail", ""), n["x"], n["y"], n["type"])
                           for k, n in e["nodes"].items()])
            c.executemany("INSERT INTO tramos VALUES (?,?,?,?,?,?)",
                          [(t["id"], t["from"], t["to"], t["via"], t["distance_km"],
                            1 if t.get("flood_prone") else 0) for t in e["edges"]])
            c.executemany("INSERT INTO refugios VALUES (?,?,?,?,?,?)",
                          [(s["id"], s["name"], s["node"], s["capacity"], s.get("kind", ""),
                            s.get("note", "")) for s in e["shelters"]])
            c.executemany("INSERT INTO incidentes (titulo,tipo,nodo,gravedad,creado) VALUES (?,?,?,?,?)",
                          [(i["title"], i["kind"], i["node"], i["severity"], _now())
                           for i in e["incidents"]])


def get_secret():
    """Clave de sesiones: se genera una vez y se guarda en la base."""
    with connect() as c:
        row = c.execute("SELECT valor FROM config WHERE clave='secret_key'").fetchone()
        if row:
            return row["valor"]
        key = secrets.token_hex(32)
        c.execute("INSERT INTO config VALUES ('secret_key', ?)", (key,))
        return key


def load_data():
    """Devuelve el escenario con la misma forma que usan algorithms.py y las plantillas."""
    with connect() as c:
        nodes = {r["id"]: {"name": r["nombre"], "detail": r["detalle"], "x": r["x"],
                           "y": r["y"], "type": r["tipo"]}
                 for r in c.execute("SELECT * FROM nodos ORDER BY rowid")}
        edges = [{"id": r["id"], "from": r["desde"], "to": r["hasta"], "via": r["via"],
                  "distance_km": r["distancia_km"], "flood_prone": bool(r["inundable"])}
                 for r in c.execute("SELECT * FROM tramos ORDER BY id")]
        shelters = [{"id": r["id"], "name": r["nombre"], "node": r["nodo"],
                     "capacity": r["capacidad"], "kind": r["tipo"], "note": r["nota"]}
                    for r in c.execute("SELECT * FROM refugios ORDER BY rowid")]
        incidents = [{"title": r["titulo"], "kind": r["tipo"], "node": r["nodo"],
                      "severity": r["gravedad"], "alerta": r["alerta"]}
                     for r in c.execute("SELECT * FROM incidentes ORDER BY id")]
    return {"nodes": nodes, "edges": edges, "shelters": shelters, "incidents": incidents}


def add_incident(title, kind, node, severity, alerta=None):
    with connect() as c:
        c.execute("INSERT INTO incidentes (titulo,tipo,nodo,gravedad,creado,alerta) VALUES (?,?,?,?,?,?)",
                  (title, kind, node, severity, _now(), alerta))


# Usuarios
def get_user(username):
    with connect() as c:
        return c.execute("SELECT * FROM usuarios WHERE usuario=?", (username,)).fetchone()


def upsert_user(username, nombre, pw_hash):
    with connect() as c:
        c.execute("INSERT INTO usuarios VALUES (?,?,?) ON CONFLICT(usuario) DO UPDATE "
                  "SET nombre=excluded.nombre, hash=excluded.hash", (username, nombre, pw_hash))


def count_users():
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]


# Llamadas de emergencia (reportadas desde el celular)
ESTADOS = ("Llamada recibida", "En proceso", "Llamada resuelta")


def _event(c, alert_id, estado, detalle=""):
    c.execute("INSERT INTO alerta_eventos (alerta,estado,fecha,detalle) VALUES (?,?,?,?)",
              (alert_id, estado, _now(), detalle))


def add_alert(nodo, personas, refugio_personas, tipo, descripcion="", nombre="", telefono="",
              lat=None, lng=None):
    """Registra la llamada y su primer evento: «Llamada recibida». Devuelve (id, código)."""
    with connect() as c:
        for _ in range(5):
            code = secrets.token_urlsafe(6)
            try:
                cur = c.execute(
                    "INSERT INTO alertas (codigo,creado,nodo,personas,refugio_personas,tipo,descripcion,"
                    "nombre,telefono,lat,lng) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (code, _now(), nodo, personas, refugio_personas, tipo, descripcion, nombre,
                     telefono, lat, lng))
                break
            except sqlite3.IntegrityError:
                continue
        _event(c, cur.lastrowid, "Llamada recibida", "El centro de control recibió su llamada.")
        return cur.lastrowid, code


def list_alerts(active_only=False, limit=40):
    sql = "SELECT * FROM alertas"
    if active_only:
        sql += " WHERE estado != 'Llamada resuelta'"
    sql += " ORDER BY id DESC LIMIT ?"
    with connect() as c:
        return [dict(r) for r in c.execute(sql, (limit,))]


def get_alert(alert_id):
    with connect() as c:
        r = c.execute("SELECT * FROM alertas WHERE id=?", (alert_id,)).fetchone()
        return dict(r) if r else None


def get_alert_by_code(code):
    with connect() as c:
        r = c.execute("SELECT * FROM alertas WHERE codigo=?", (code,)).fetchone()
        return dict(r) if r else None


def set_alert_state(alert_id, estado, detalle=""):
    """Cambia el estado y deja el evento en el seguimiento (lo ven el operador y quien llamó)."""
    if estado not in ESTADOS:
        raise ValueError("Estado no válido")
    with connect() as c:
        c.execute("UPDATE alertas SET estado=? WHERE id=?", (estado, alert_id))
        _event(c, alert_id, estado, detalle)
        if estado == "Llamada resuelta":   # la emergencia terminó: el incidente automático se retira
            c.execute("DELETE FROM incidentes WHERE alerta=?", (alert_id,))


def add_event(alert_id, estado, detalle):
    with connect() as c:
        _event(c, alert_id, estado, detalle)


def get_events(alert_id=None):
    with connect() as c:
        if alert_id is not None:
            return [dict(r) for r in c.execute(
                "SELECT * FROM alerta_eventos WHERE alerta=? ORDER BY id", (alert_id,))]
        out = {}
        for r in c.execute("SELECT * FROM alerta_eventos ORDER BY id"):
            out.setdefault(r["alerta"], []).append(dict(r))
        return out


def alert_summary():
    """Personas en peligro (alertas sin atender) frente a los cupos de los refugios."""
    with connect() as c:
        pend = c.execute("SELECT COALESCE(SUM(personas),0), COUNT(*) FROM alertas WHERE estado!='Llamada resuelta'").fetchone()
        nuevas = c.execute("SELECT COUNT(*) FROM alertas WHERE estado='Llamada recibida'").fetchone()[0]
        cap = c.execute("SELECT COALESCE(SUM(capacidad),0) FROM refugios").fetchone()[0]
    occ = sum(shelter_occupancy().values())
    return {"personas": pend[0], "activas": pend[1], "nuevas": nuevas,
            "capacidad": cap, "ocupados": occ, "cupos": cap - occ}


# Plan automático de cada alerta
def save_alert_plan(alert_id, assignments):
    with connect() as c:
        c.execute("DELETE FROM alerta_plan WHERE alerta=?", (alert_id,))
        c.executemany(
            "INSERT INTO alerta_plan (alerta,refugio,personas,km,minutos,ruta,rol) VALUES (?,?,?,?,?,?,?)",
            [(alert_id, a["shelter_id"], a["people"], a["distance_km"], a["minutes"],
              ",".join(a["route_ids"]), a["rol"]) for a in assignments])


def held_by_alert():
    """Plazas que cada llamada mantiene ocupadas {id_llamada: personas}."""
    with connect() as c:
        return {r["alerta"]: r["n"] for r in c.execute(
            "SELECT alerta, SUM(personas) AS n FROM alerta_plan WHERE liberado IS NULL "
            "GROUP BY alerta HAVING n > 0")}


def release_alert_places(alert_id):
    """«Pasó el peligro»: desocupa todas las plazas de una llamada. Devuelve las personas liberadas."""
    with connect() as c:
        n = c.execute("SELECT COALESCE(SUM(personas),0) FROM alerta_plan "
                      "WHERE alerta=? AND liberado IS NULL", (alert_id,)).fetchone()[0]
        c.execute("UPDATE alerta_plan SET liberado=? WHERE alerta=? AND liberado IS NULL",
                  (_now(), alert_id))
        if n:
            estado = c.execute("SELECT estado FROM alertas WHERE id=?", (alert_id,)).fetchone()["estado"]
            _event(c, alert_id, estado, "Pasó el peligro: %d plaza(s) desocupada(s) por el centro de control." % n)
        return n


def release_shelter_places(refugio_id):
    """Desocupa las plazas de evacuados de un refugio (las reservas se cancelan aparte)."""
    with connect() as c:
        rows = c.execute("SELECT alerta, SUM(personas) AS n FROM alerta_plan "
                         "WHERE refugio=? AND liberado IS NULL GROUP BY alerta", (refugio_id,)).fetchall()
        nombre = c.execute("SELECT nombre FROM refugios WHERE id=?", (refugio_id,)).fetchone()
        c.execute("UPDATE alerta_plan SET liberado=? WHERE refugio=? AND liberado IS NULL",
                  (_now(), refugio_id))
        for r in rows:
            if r["n"]:
                estado = c.execute("SELECT estado FROM alertas WHERE id=?", (r["alerta"],)).fetchone()["estado"]
                _event(c, r["alerta"], estado, "Pasó el peligro: %d plaza(s) desocupada(s) en %s."
                       % (r["n"], nombre["nombre"] if nombre else refugio_id))
        return sum(r["n"] for r in rows)


def get_plans():
    with connect() as c:
        out = {}
        for r in c.execute("SELECT * FROM alerta_plan ORDER BY rol, id"):
            out.setdefault(r["alerta"], []).append(dict(r))
        return out


def _alert_occupancy(exclude_alert=None):
    """Personas alojadas en cada refugio por llamadas ya contestadas. Las plazas siguen
    ocupadas, aunque la llamada se resuelva o se cierre el sistema, hasta que el operador
    pulse «desocupar plazas» (columna liberado)."""
    with connect() as c:
        rows = c.execute(
            "SELECT refugio, SUM(personas) AS n FROM alerta_plan "
            "WHERE liberado IS NULL AND alerta IS NOT ? GROUP BY refugio", (exclude_alert,))
        return {r["refugio"]: r["n"] for r in rows}


def reserved_counts():
    """Plazas reservadas (reservas activas) por refugio."""
    with connect() as c:
        rows = c.execute("SELECT refugio, SUM(personas) AS n FROM reservas "
                         "WHERE estado='Activa' GROUP BY refugio")
        return {r["refugio"]: r["n"] for r in rows}


def shelter_occupancy(exclude_alert=None):
    """Plazas no disponibles de cada refugio: llamadas activas + reservas activas.
    Así el plan automático de una llamada respeta las plazas ya reservadas."""
    occ = _alert_occupancy(exclude_alert)
    for ref, n in reserved_counts().items():
        occ[ref] = occ.get(ref, 0) + n
    return occ


def shelter_states():
    """Estado de cada refugio: Activo (recibe gente), Reservado (solo reservas),
    Reserva (preactivado) o En espera."""
    alert_occ, res = _alert_occupancy(), reserved_counts()
    with connect() as c:
        reserve = {r["refugio"] for r in c.execute(
            "SELECT DISTINCT p.refugio FROM alerta_plan p JOIN alertas a ON a.id=p.alerta "
            "WHERE a.estado!='Llamada resuelta' AND p.rol='Reserva' AND p.liberado IS NULL")}
        out = {}
        for r in c.execute("SELECT id, capacidad FROM refugios"):
            n = alert_occ.get(r["id"], 0) + res.get(r["id"], 0)
            if n >= r["capacidad"]:
                estado = "Lleno"
            elif alert_occ.get(r["id"], 0) > 0:
                estado = "Activo"
            elif res.get(r["id"], 0) > 0:
                estado = "Reservado"
            elif r["id"] in reserve:
                estado = "Reserva"
            else:
                estado = "En espera"
            out[r["id"]] = {"ocupados": n, "reservadas": res.get(r["id"], 0),
                            "evacuados": alert_occ.get(r["id"], 0),
                            "capacidad": r["capacidad"], "estado": estado}
        return out


# Reservas de plazas en refugios (se guardan en SQLite: sobreviven al cerrar el sistema)
class SinCupo(Exception):
    """No hay plazas libres suficientes en el refugio."""


def free_places():
    """Plazas libres de cada refugio {id: libres}."""
    occ = shelter_occupancy()
    with connect() as c:
        return {r["id"]: max(0, r["capacidad"] - occ.get(r["id"], 0))
                for r in c.execute("SELECT id, capacidad FROM refugios")}


def add_reservation(refugio, nombre, personas, telefono=""):
    """Crea una reserva si hay cupo. La comprobación y el guardado van en una sola
    transacción para que dos personas no reserven la misma última plaza. Devuelve (id, código)."""
    c = sqlite3.connect(DB_FILE, isolation_level=None)      # control manual de la transacción
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        c.execute("BEGIN IMMEDIATE")                        # bloquea escritores concurrentes
        ref = c.execute("SELECT capacidad FROM refugios WHERE id=?", (refugio,)).fetchone()
        if not ref:
            raise ValueError("Refugio no válido")
        alert_n = c.execute(
            "SELECT COALESCE(SUM(personas),0) FROM alerta_plan "
            "WHERE liberado IS NULL AND refugio=?", (refugio,)).fetchone()[0]
        res_n = c.execute("SELECT COALESCE(SUM(personas),0) FROM reservas "
                          "WHERE estado='Activa' AND refugio=?", (refugio,)).fetchone()[0]
        libres = ref["capacidad"] - alert_n - res_n
        if personas > libres:
            raise SinCupo(max(0, libres))
        for _ in range(5):
            code = secrets.token_urlsafe(6)
            try:
                cur = c.execute(
                    "INSERT INTO reservas (codigo,creado,refugio,nombre,telefono,personas) "
                    "VALUES (?,?,?,?,?,?)", (code, _now(), refugio, nombre, telefono, personas))
                break
            except sqlite3.IntegrityError:
                continue
        c.execute("COMMIT")
        return cur.lastrowid, code
    except BaseException:
        if c.in_transaction:
            c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def list_reservations(active_only=False, limit=100):
    sql = ("SELECT r.*, f.nombre AS refugio_nombre FROM reservas r "
           "JOIN refugios f ON f.id=r.refugio")
    if active_only:
        sql += " WHERE r.estado='Activa'"
    sql += " ORDER BY r.id DESC LIMIT ?"
    with connect() as c:
        return [dict(r) for r in c.execute(sql, (limit,))]


def get_reservation_by_code(code):
    with connect() as c:
        r = c.execute("SELECT r.*, f.nombre AS refugio_nombre FROM reservas r "
                      "JOIN refugios f ON f.id=r.refugio WHERE r.codigo=?", (code,)).fetchone()
        return dict(r) if r else None


def cancel_reservation(res_id=None, code=None):
    """Cancela una reserva activa y libera sus plazas. Devuelve True si cambió algo."""
    with connect() as c:
        if code is not None:
            cur = c.execute("UPDATE reservas SET estado='Cancelada', cancelado=? "
                            "WHERE codigo=? AND estado='Activa'", (_now(), code))
        else:
            cur = c.execute("UPDATE reservas SET estado='Cancelada', cancelado=? "
                            "WHERE id=? AND estado='Activa'", (_now(), res_id))
        return cur.rowcount > 0


def reservation_summary():
    with connect() as c:
        row = c.execute("SELECT COUNT(*), COALESCE(SUM(personas),0) FROM reservas "
                        "WHERE estado='Activa'").fetchone()
    return {"activas": row[0], "plazas": row[1]}


# Llamadas entrantes: el celular "suena" hasta que el operador contesta desde el panel;
# después ambos hablan por voz (WebRTC) y el operador llena el reporte.
RING_TIMEOUT = 20    # segundos sin señal del celular mientras suena: se considera que colgó
TALK_TIMEOUT = 45    # segundos sin señal del celular durante la llamada: se considera cortada


def ring_start(ip=""):
    import time
    code = secrets.token_urlsafe(8)
    with connect() as c:
        c.execute("UPDATE llamadas_entrantes SET estado='Perdida' WHERE estado='Sonando' AND visto<?",
                  (time.time() - RING_TIMEOUT,))
        c.execute("DELETE FROM senales WHERE creado<?", (time.time() - 86400,))   # limpieza diaria
        if c.execute("SELECT COUNT(*) FROM llamadas_entrantes WHERE estado='Sonando' AND ip=?", (ip,)).fetchone()[0] >= 10:
            return None
        c.execute("INSERT INTO llamadas_entrantes (codigo,creado,visto,estado,ip) VALUES (?,?,?,?,?)",
                  (code, _now(), time.time(), "Sonando", ip))
    return code


def ring_poll(code):
    """Lo consulta el celular: marca que sigue en línea y devuelve estado y, si ya hay, el código de seguimiento."""
    import time
    with connect() as c:
        row = c.execute("SELECT estado, alerta_codigo FROM llamadas_entrantes WHERE codigo=?", (code,)).fetchone()
        if not row:
            return None
        if row["estado"] in ("Sonando", "Contestada"):
            c.execute("UPDATE llamadas_entrantes SET visto=? WHERE codigo=?", (time.time(), code))
        pos, ocupado = None, 0
        if row["estado"] == "Sonando":
            # Cola de espera: lugar de esta llamada entre las que siguen sonando (por orden de llegada)
            pos = c.execute(
                "SELECT COUNT(*) FROM llamadas_entrantes WHERE estado='Sonando' "
                "AND rowid <= (SELECT rowid FROM llamadas_entrantes WHERE codigo=?)", (code,)).fetchone()[0]
            ocupado = c.execute("SELECT COUNT(*) FROM llamadas_entrantes WHERE estado='Contestada'").fetchone()[0]
        return {"estado": row["estado"], "alerta": row["alerta_codigo"], "posicion": pos, "ocupado": ocupado}


def ring_get(code):
    with connect() as c:
        r = c.execute("SELECT * FROM llamadas_entrantes WHERE codigo=?", (code,)).fetchone()
        return dict(r) if r else None


def ring_set(code, estado, only_from=None):
    with connect() as c:
        sql, args = "UPDATE llamadas_entrantes SET estado=?", [estado]
        if estado == "Contestada":
            sql += ", contestada=?"; args.append(_now())
        sql += " WHERE codigo=?"; args.append(code)
        if only_from:
            sql += " AND estado=?"; args.append(only_from)
        return c.execute(sql, args).rowcount


def ring_location(code, lat, lng, accuracy=None):
    """GPS del celular que llama (lo envía solo el navegador, sin que la persona escriba nada)."""
    with connect() as c:
        return c.execute("UPDATE llamadas_entrantes SET lat=?, lng=?, precision_m=? WHERE codigo=? "
                         "AND estado IN ('Sonando','Contestada')", (lat, lng, accuracy, code)).rowcount


def ring_finish(code, alert_code, keep_open=False):
    """El operador registró el reporte y la llamada queda enlazada a su seguimiento.
    Con keep_open=True la llamada sigue activa (la voz no se corta) hasta que el operador pulse «Finalizar llamada»."""
    with connect() as c:
        if keep_open:
            return c.execute("UPDATE llamadas_entrantes SET alerta_codigo=? "
                             "WHERE codigo=? AND alerta_codigo IS NULL AND contestada IS NOT NULL",
                             (alert_code, code)).rowcount
        return c.execute("UPDATE llamadas_entrantes SET estado='Completada', alerta_codigo=? "
                         "WHERE codigo=? AND alerta_codigo IS NULL AND contestada IS NOT NULL",
                         (alert_code, code)).rowcount


def ring_active():
    """Llamadas sonando ahora y llamadas contestadas con audio en curso."""
    import time
    now = time.time()
    with connect() as c:
        c.execute("UPDATE llamadas_entrantes SET estado='Perdida' WHERE estado='Sonando' AND visto<?", (now - RING_TIMEOUT,))
        c.execute("UPDATE llamadas_entrantes SET estado='Colgada' WHERE estado='Contestada' AND visto<?", (now - TALK_TIMEOUT,))
        ringing = [dict(r) for r in c.execute(
            "SELECT codigo, creado FROM llamadas_entrantes WHERE estado='Sonando' ORDER BY creado")]
        connected = [dict(r) for r in c.execute(
            "SELECT codigo, contestada, lat, lng, precision_m, ip FROM llamadas_entrantes "
            "WHERE estado='Contestada' ORDER BY contestada")]
    return ringing, connected


# Señalización WebRTC (el navegador del celular y el del operador se intercambian ofertas y candidatos aquí).
def signal_add(code, de, tipo, datos):
    import time
    with connect() as c:
        c.execute("INSERT INTO senales (llamada,de,tipo,datos,creado) VALUES (?,?,?,?,?)",
                  (code, de, tipo, datos, time.time()))


def signal_list(code, de, since=0):
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT id, tipo, datos FROM senales WHERE llamada=? AND de=? AND id>? ORDER BY id",
            (code, de, since))]
