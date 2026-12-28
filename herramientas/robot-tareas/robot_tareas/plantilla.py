"""Rellena los {campos} de un flujo con los datos de la tarea.

  {cliente}            dato de la tarea (columna de la base, del Excel, etc.)
  {secreto:clave}      contraseña guardada en Windows, nunca en el flujo ni en la base
  {hoy} {ahora}        fecha 2026-12-28 y hora 17:40:05
  {{ y }}              llaves normales, sin reemplazo
"""
import re
from datetime import datetime

from .errores import ErrorTarea

_CAMPO = re.compile(r"\{\{|\}\}|\{([^{}]+)\}")


def rellenar(texto, datos, secretos=None):
    """Devuelve (texto relleno, texto para el registro con los secretos tapados)."""
    if not isinstance(texto, str):
        return texto, texto
    ahora = datetime.now()

    def valor(nombre):
        nombre = nombre.strip()
        if nombre.startswith("secreto:"):
            clave = nombre.split(":", 1)[1].strip()
            v = secretos.leer(clave) if secretos else None
            if v is None:
                raise ErrorTarea("falta_secreto", f"No está guardada la contraseña «{clave}». Guárdala en el panel.", reintentable=False)
            return v, "••••"
        if nombre == "hoy":
            v = ahora.strftime("%Y-%m-%d")
        elif nombre == "ahora":
            v = ahora.strftime("%H:%M:%S")
        elif nombre in datos and datos[nombre] is not None:
            v = str(datos[nombre])
        else:
            raise ErrorTarea("falta_dato", f"La tarea no trae el dato «{nombre}».", reintentable=False)
        return v, v

    real, visible, pos = [], [], 0
    for m in _CAMPO.finditer(texto):
        antes = texto[pos:m.start()]
        real.append(antes)
        visible.append(antes)
        if m.group(0) == "{{":
            real.append("{"); visible.append("{")
        elif m.group(0) == "}}":
            real.append("}"); visible.append("}")
        else:
            r, v = valor(m.group(1))
            real.append(r); visible.append(v)
        pos = m.end()
    real.append(texto[pos:]); visible.append(texto[pos:])
    return "".join(real), "".join(visible)


def campos_de(objeto):
    """Lista los {campos} que un flujo necesita (sin secretos ni fechas), para armar el formulario del panel."""
    encontrados = []

    def recorrer(o):
        if isinstance(o, str) and not o.startswith("re:"):
            for m in _CAMPO.finditer(o):
                n = (m.group(1) or "").strip()
                if n and not n.startswith("secreto:") and n not in ("hoy", "ahora") and n not in encontrados:
                    encontrados.append(n)
        elif isinstance(o, dict):
            for k, v in o.items():
                if k not in ("teclas", "patron"):       # ahí las llaves son {ENTER} o \d{4}, no datos
                    recorrer(v)
        elif isinstance(o, list):
            for v in o:
                recorrer(v)

    recorrer(objeto)
    return encontrados
