"""Punto de entrada para publicar en internet (PythonAnywhere, Render, gunicorn...)."""
from app import app as application  # noqa: F401
app = application
