"""Las tres formas en que una tarea puede no terminar normal."""


class ErrorTarea(Exception):
    """La tarea falló. Si es reintentable vuelve a la cola; si no, queda en 'error' o 'atencion'."""

    def __init__(self, codigo, mensaje, reintentable=True, atencion=False, detalle=None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.reintentable = reintentable
        self.atencion = atencion      # necesita que una persona decida (diálogo nuevo)
        self.detalle = detalle or {}


class SaltarTarea(Exception):
    """Una regla decidió que esta tarea no se hace (ej.: 'el registro ya existe')."""

    def __init__(self, motivo):
        super().__init__(motivo)
        self.motivo = motivo


class Detenido(Exception):
    """Alguien le dio a Detener en el panel mientras trabajaba."""


class ErrorFlujo(ValueError):
    """El flujo está mal escrito. Se avisa al guardarlo, no a mitad de una tarea."""


class SinConexion(Exception):
    """No se pudo hablar con la cola (Supabase o Google Sheets)."""


class NoSeToco(Exception):
    """El driver revisó antes de tocar y decidió no hacerlo (tapado, sin foco…). Repetir es seguro."""
