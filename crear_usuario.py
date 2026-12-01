"""Crea o cambia un usuario:  python crear_usuario.py"""
import getpass
import auth
import db

db.init_db()

usuario = input("Usuario: ").strip()
nombre = input("Nombre para mostrar: ").strip() or usuario
clave = getpass.getpass("Contraseña (mínimo 6 caracteres): ")
if not usuario or len(clave) < 6:
    raise SystemExit("Usuario vacío o contraseña demasiado corta.")
auth.add_user(usuario, clave, nombre)
print("Listo. Usuario guardado en data/evacuatech.db")
