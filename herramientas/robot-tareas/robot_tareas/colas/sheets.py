"""Cola en una hoja de Google Sheets, a través del programita google-sheets/Codigo.gs que se pega en la hoja."""
from ..errores import SinConexion
from . import ESTADOS
from .red import RespuestaMala, pedir


class ColaSheets:
    nombre = "Google Sheets"

    def __init__(self, url, token):
        self.url, self.token = url.strip(), token

    def _pedir(self, accion, **parametros):
        try:
            r = pedir(self.url, {"token": self.token, "accion": accion, **parametros}, espera=60)
        except RespuestaMala as e:
            raise SinConexion(f"Google Sheets respondió {e.codigo}. Revisa la URL y que el acceso sea «Cualquier usuario».")
        if not isinstance(r, dict) or not r.get("ok"):
            raise SinConexion(f"Google Sheets: {(r or {}).get('error', 'respuesta rara') if isinstance(r, dict) else 'respuesta rara'}")
        return r.get("valor")

    def tomar(self, robot, flujos, pase, minutos=5):
        return self._pedir("tomar", robot=robot, flujos=list(flujos), pase=pase, minutos=minutos) or None

    def latido(self, id, pase, minutos=5):
        return bool(self._pedir("latido", id=id, pase=pase, minutos=minutos))

    def comprometer(self, id, pase):
        return bool(self._pedir("comprometer", id=id, pase=pase))

    def terminar(self, id, pase, estado, resultado=None, error=None, codigo=None):
        return self._pedir("terminar", id=id, pase=pase, estado=estado, resultado=resultado, error=error, codigo=codigo)

    def agregar(self, tareas):
        return sum(self._pedir("agregar", tareas=tareas[i:i + 300]) for i in range(0, len(tareas), 300))

    def listar(self, estado=None, buscar=None, limite=200):
        return self._pedir("listar", estado=estado, buscar=buscar, limite=limite) or []

    def contar(self):
        return {**{e: 0 for e in ESTADOS}, **(self._pedir("contar") or {})}

    def cambiar(self, id, accion):
        return bool(self._pedir("cambiar", id=id, cambio=accion))
