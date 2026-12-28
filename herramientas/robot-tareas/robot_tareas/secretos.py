"""Contraseñas. Se guardan en el Administrador de credenciales de Windows, cifradas con tu usuario."""
import os

from .config import escribir_json, leer_json

SERVICIO = "RobotDeTareas"
INTERNOS = {"supabase_robot", "sheets_token"}      # las usa el propio robot; no se listan ni sirven en flujos


class Secretos:
    def __init__(self, carpeta, almacen=None):
        self.ruta = os.path.join(carpeta, "secretos.json")     # solo los NOMBRES
        if almacen is None:
            import keyring
            almacen = keyring
        self.almacen = almacen

    def nombres(self):
        return leer_json(self.ruta, [])

    def leer(self, nombre):
        return self.almacen.get_password(SERVICIO, nombre)

    def guardar(self, nombre, valor):
        self.almacen.set_password(SERVICIO, nombre, valor)
        if nombre not in INTERNOS:
            escribir_json(self.ruta, sorted(set(self.nombres()) | {nombre}))

    def borrar(self, nombre):
        try:
            self.almacen.delete_password(SERVICIO, nombre)
        except Exception:
            pass
        escribir_json(self.ruta, [n for n in self.nombres() if n != nombre])


class SoloFlujos:
    """Lo que ve un flujo: sus contraseñas, pero no las del propio robot."""

    def __init__(self, secretos):
        self._s = secretos

    def leer(self, nombre):
        return None if nombre in INTERNOS else self._s.leer(nombre)


class AlmacenMemoria:
    """Para pruebas."""

    def __init__(self):
        self.d = {}

    def get_password(self, s, n):
        return self.d.get((s, n))

    def set_password(self, s, n, v):
        self.d[(s, n)] = v

    def delete_password(self, s, n):
        del self.d[(s, n)]
