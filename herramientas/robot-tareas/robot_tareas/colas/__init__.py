"""La cola: la lista de tareas pendientes, en la base que elijas.

Las tres (local, Supabase, Google Sheets) hablan igual:

  tomar(robot, flujos, pase, minutos)   la siguiente pendiente, o None. 'pase' es un número único de este intento:
                                        si se cae la red y se repite la pregunta, devuelve la misma tarea.
  latido(id, pase, minutos)             "sigo en esto". False si ya no es de este robot.
  comprometer(id, pase)                 "voy a dar clic en Guardar". False si ya no es de este robot.
  terminar(id, pase, estado, ...)       estado: hecha, saltada, error, atencion o reintentar.
  agregar(tareas)                       lista de {flujo, datos, clave, prioridad}. La clave evita repetidas.
  listar / contar / cambiar             para el panel.

Estados: pendiente → en_proceso → hecha | saltada | error | atencion
"""
from ..errores import SinConexion

ESTADOS = ["pendiente", "en_proceso", "hecha", "saltada", "error", "atencion"]
ESPERAS = [30, 120, 600]        # segundos antes de cada reintento


def crear(config, secretos, carpeta):
    tipo = config.get("cola", "local")
    if tipo == "local":
        from .local import ColaLocal
        return ColaLocal(carpeta)
    if tipo == "supabase":
        from .supabase import ColaSupabase
        c = config.get("supabase", {})
        clave = secretos.leer("supabase_robot")
        if not (c.get("url") and c.get("llave_publica") and c.get("correo") and clave):
            raise SinConexion("Faltan datos de Supabase en Configuración.")
        return ColaSupabase(c["url"], c["llave_publica"], c["correo"], clave)
    if tipo == "sheets":
        from .sheets import ColaSheets
        token = secretos.leer("sheets_token")
        url = config.get("sheets", {}).get("url")
        if not (url and token):
            raise SinConexion("Faltan la URL o la clave de Google Sheets en Configuración.")
        return ColaSheets(url, token)
    raise ValueError(f"No conozco la cola «{tipo}».")
