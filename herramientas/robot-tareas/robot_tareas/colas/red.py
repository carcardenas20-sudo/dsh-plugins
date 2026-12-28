"""Peticiones a internet, con reintentos cortos. Solo usa lo que trae Python."""
import json
import time
import urllib.error
import urllib.request

from ..errores import SinConexion


class RespuestaMala(Exception):
    def __init__(self, codigo, texto):
        super().__init__(f"HTTP {codigo}: {texto[:300]}")
        self.codigo = codigo
        self.texto = texto


def pedir(url, cuerpo, cabeceras=None, intentos=3, espera=30):
    """POST con JSON. Todas las operaciones de la cola se pueden repetir sin daño, por eso se reintenta."""
    datos = json.dumps(cuerpo, ensure_ascii=False).encode()
    ultimo = None
    for n in range(intentos):
        if n:
            time.sleep(1.5 * n)
        try:
            pet = urllib.request.Request(url, data=datos, method="POST",
                                         headers={"Content-Type": "application/json", **(cabeceras or {})})
            with urllib.request.urlopen(pet, timeout=espera) as r:
                texto = r.read().decode("utf-8", "replace")
            return json.loads(texto) if texto.strip() else None
        except urllib.error.HTTPError as e:
            texto = e.read().decode("utf-8", "replace")
            if e.code < 500 and e.code != 429:
                raise RespuestaMala(e.code, texto)
            ultimo = f"el servidor respondió {e.code}"
        except json.JSONDecodeError:
            ultimo = "la respuesta no es la esperada (revisa la URL)"
        except (OSError, TimeoutError) as e:
            ultimo = str(getattr(e, "reason", e))
    raise SinConexion(f"Sin conexión con la cola: {ultimo}")
