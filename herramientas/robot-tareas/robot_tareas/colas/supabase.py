"""Cola en Supabase. El robot entra con su propio usuario; nunca usa la llave secreta (service_role)."""
import threading
import time

from ..errores import SinConexion
from . import ESTADOS
from .red import RespuestaMala, pedir


class ColaSupabase:
    nombre = "Supabase"

    def __init__(self, url, llave_publica, correo, clave):
        if llave_publica.startswith("sb_secret_") or _es_service_role(llave_publica):
            raise SinConexion("Esa es la llave SECRETA de Supabase. Usa la pública (publishable o anon).")
        self.url = url.strip().rstrip("/")
        self.llave = llave_publica.strip()
        self.correo, self.clave = correo, clave
        self._sesion = None
        self._candado = threading.Lock()

    def _token(self, nuevo=False):
        with self._candado:
            if nuevo or not self._sesion or time.time() > self._sesion["vence"] - 60:
                try:
                    r = pedir(f"{self.url}/auth/v1/token?grant_type=password", {"email": self.correo, "password": self.clave},
                              {"apikey": self.llave})
                except RespuestaMala as e:
                    raise SinConexion(f"Supabase no dejó entrar al usuario del robot ({e.codigo}). Revisa correo, contraseña y llave.")
                self._sesion = {"token": r["access_token"], "vence": time.time() + float(r.get("expires_in", 3600))}
            return self._sesion["token"]

    def _rpc(self, funcion, **parametros):
        for vuelta in (1, 2):
            try:
                return pedir(f"{self.url}/rest/v1/rpc/{funcion}", parametros,
                             {"apikey": self.llave, "Authorization": f"Bearer {self._token(nuevo=vuelta == 2)}"})
            except RespuestaMala as e:
                if e.codigo == 401 and vuelta == 1:
                    continue
                if e.codigo == 404:
                    raise SinConexion("En Supabase falta instalar la cola: corre supabase.sql en el SQL Editor.")
                if "robot_sin_permiso" in e.texto:
                    raise SinConexion("Ese usuario no está en robot_miembros. Mira el paso 3 de la guía.")
                raise SinConexion(f"Supabase rechazó la petición: {e}")

    def tomar(self, robot, flujos, pase, minutos=5):
        return self._rpc("robot_tomar", p_robot=robot, p_flujos=list(flujos), p_pase=pase, p_minutos=minutos) or None

    def latido(self, id, pase, minutos=5):
        return bool(self._rpc("robot_latido", p_id=id, p_pase=pase, p_minutos=minutos))

    def comprometer(self, id, pase):
        return bool(self._rpc("robot_comprometer", p_id=id, p_pase=pase))

    def terminar(self, id, pase, estado, resultado=None, error=None, codigo=None):
        return self._rpc("robot_terminar", p_id=id, p_pase=pase, p_estado=estado, p_resultado=resultado, p_error=error, p_codigo=codigo)

    def agregar(self, tareas):
        return sum(self._rpc("robot_agregar", p_tareas=tareas[i:i + 500]) for i in range(0, len(tareas), 500))

    def listar(self, estado=None, buscar=None, limite=200):
        return self._rpc("robot_listar", p_estado=estado, p_buscar=buscar or None, p_limite=limite) or []

    def contar(self):
        return {**{e: 0 for e in ESTADOS}, **(self._rpc("robot_contar") or {})}

    def cambiar(self, id, accion):
        return bool(self._rpc("robot_cambiar", p_id=id, p_accion=accion))


def _es_service_role(llave):
    import base64
    import json
    try:
        cuerpo = llave.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4))).get("role") == "service_role"
    except Exception:
        return False
