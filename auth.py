"""Usuarios y contraseñas de EvacuaTech (en SQLite, con hash; nunca en texto)."""
import os
import secrets
from functools import wraps

from flask import session, redirect, url_for, request, abort
import db
from werkzeug.security import generate_password_hash, check_password_hash

HASH_METHOD = "pbkdf2:sha256"

# Cuenta inicial. Cámbiela con:  python crear_usuario.py
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = os.environ.get("EVACUATECH_ADMIN_PASSWORD", "Evacua2026")


def ensure_default_user():
    """Si la tabla de usuarios está vacía, crea la cuenta inicial."""
    if db.count_users() == 0:
        add_user(DEFAULT_USER, DEFAULT_PASSWORD, "Administrador")


def add_user(username, password, nombre=None):
    db.upsert_user(username.strip().lower(), nombre or username,
                   generate_password_hash(password, method=HASH_METHOD))


def verify(username, password):
    """Devuelve el nombre visible si las credenciales son correctas; si no, None."""
    user = db.get_user((username or "").strip().lower())
    # Se compara siempre contra un hash para no revelar si el usuario existe.
    stored = user["hash"] if user else generate_password_hash("x", method=HASH_METHOD)
    ok = check_password_hash(stored, password or "")
    return user["nombre"] if (user and ok) else None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def check_csrf():
    sent = request.form.get("csrf", "") or request.headers.get("X-CSRF", "")
    if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
        abort(400, "Formulario caducado. Vuelva a intentarlo.")
