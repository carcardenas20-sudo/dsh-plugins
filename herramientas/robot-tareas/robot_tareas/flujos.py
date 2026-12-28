"""Un flujo es la receta de una tarea. Vive en un archivo .json dentro de la carpeta 'flujos'.

Partes:
  inicio      pasos para dejar el programa listo (abrir, iniciar sesión). Corre antes de la primera
              tarea y otra vez después de un error.
  listo       (opcional) elemento que, si existe, indica que ya no hace falta correr 'inicio'.
  pasos       lo que se repite por cada tarea.
  recuperar   (opcional) qué hacer cuando una tarea falla, para dejar el programa en la pantalla inicial.
  vigilantes  reglas para los diálogos que a veces salen y a veces no.

Para no hacer nada dos veces:
  "confirma": true   va en el paso que GUARDA de verdad (el clic en Guardar). Si algo falla antes, la tarea
                     se reintenta. Si falla después, no se repite: queda en 'atencion' para que la revises.
  "repetible": true  va en el flujo entero cuando repetirlo no hace daño (por ejemplo, solo consulta).
Sin ninguno de los dos, el robot se cuida: desde el primer clic ya no reintenta solo.
"""
import json
import os
import re

from .errores import ErrorFlujo
from .plantilla import campos_de

ACCIONES = {
    "abrir": ["programa"],
    "esperar_ventana": ["ventana"],
    "esperar": ["en"],
    "esperar_que_desaparezca": ["en"],
    "clic": ["en"],
    "escribir": ["en", "texto"],
    "seleccionar": ["en", "opcion"],
    "marcar": ["en"],
    "teclas": ["teclas"],
    "leer": ["en", "guardar"],
    "guardar": ["guardar", "valor"],
    "validar": ["valor"],
    "si": ["entonces"],
    "repetir_hasta": ["existe", "pasos"],
    "pausa": ["segundos"],
    "cerrar_ventana": ["ventana"],
    "cerrar_programa": ["proceso"],
    "captura": [],
    "saltar": ["motivo"],
    "fallar": ["mensaje"],
}

ACCIONES_VIGILANTE = {"clic": ["boton"], "teclas": ["teclas"], "cerrar": [], "saltar_tarea": [], "fallar": [], "reintentar_tarea": [], "ignorar": []}

_CLAVES_SELECTOR = {"ventana", "id", "nombre", "tipo", "clase", "indice"}


def _validar_regex(texto, donde):
    if isinstance(texto, str) and texto.startswith("re:"):
        try:
            re.compile(texto[3:])
        except re.error as e:
            raise ErrorFlujo(f"{donde}: la expresión «{texto}» está mal escrita ({e}).")


def _validar_selector(sel, donde):
    if not isinstance(sel, dict) or not sel:
        raise ErrorFlujo(f"{donde}: el elemento debe ser un objeto como {{\"ventana\": \"...\", \"nombre\": \"...\"}}.")
    raras = set(sel) - _CLAVES_SELECTOR
    if raras:
        raise ErrorFlujo(f"{donde}: no conozco {', '.join(sorted(raras))} en el elemento. Se usan: {', '.join(sorted(_CLAVES_SELECTOR))}.")
    for c in ("ventana", "nombre"):
        _validar_regex(sel.get(c), donde)
    if not any(sel.get(c) for c in ("id", "nombre", "tipo", "clase")):
        raise ErrorFlujo(f"{donde}: el elemento necesita al menos id, nombre, tipo o clase.")


def validar_pasos(pasos, donde="pasos"):
    if not isinstance(pasos, list):
        raise ErrorFlujo(f"{donde}: debe ser una lista de pasos.")
    for i, p in enumerate(pasos, 1):
        aqui = f"{donde}, paso {i}"
        if not isinstance(p, dict):
            raise ErrorFlujo(f"{aqui}: debe ser un objeto.")
        a = p.get("accion")
        if a not in ACCIONES:
            raise ErrorFlujo(f"{aqui}: no conozco la acción «{a}». Existen: {', '.join(ACCIONES)}.")
        for c in ACCIONES[a]:
            if c not in p:
                raise ErrorFlujo(f"{aqui} ({a}): falta «{c}».")
        if "en" in p:
            _validar_selector(p["en"], aqui)
        if isinstance(p.get("existe"), dict):
            _validar_selector(p["existe"], aqui)
        _validar_regex(p.get("ventana"), aqui)
        for c in ("tiempo", "segundos", "reintentos", "maximo"):
            if c in p and (isinstance(p[c], bool) or not isinstance(p[c], (int, float)) or p[c] < 0):
                raise ErrorFlujo(f"{aqui}: «{c}» debe ser un número.")
        if "patron" in p:
            _validar_regex("re:" + str(p["patron"]), aqui)
        if p.get("confirma") and a not in ("clic", "teclas"):
            raise ErrorFlujo(f"{aqui}: «confirma» solo va en un clic o en teclas.")
        if a == "cerrar_programa" and not re.fullmatch(r"[\w .\-]+\.exe", str(p["proceso"]), re.IGNORECASE):
            raise ErrorFlujo(f"{aqui}: «proceso» debe ser como programa.exe.")
        if a == "teclas" and "en" not in p and not p.get("ventana"):
            raise ErrorFlujo(f"{aqui} (teclas): di en qué «ventana» o elemento van, para no escribir en otro programa.")
        if a == "si" and "existe" not in p and "valor" not in p:
            raise ErrorFlujo(f"{aqui} (si): falta la condición, «existe» o «valor».")
        for c in ("entonces", "sino", "pasos"):
            if c in p:
                validar_pasos(p[c], f"{aqui} → {c}")


def validar_vigilantes(lista, donde="vigilantes"):
    if not isinstance(lista, list):
        raise ErrorFlujo(f"{donde}: debe ser una lista.")
    for i, v in enumerate(lista, 1):
        aqui = f"{donde}, regla {i}"
        if not isinstance(v, dict) or not (v.get("ventana") or v.get("contiene") or v.get("existe")):
            raise ErrorFlujo(f"{aqui}: debe decir «ventana» (título), «contiene» (texto de adentro) o «existe» (elemento).")
        if "existe" in v:
            _validar_selector(v["existe"], aqui)
        a = v.get("accion")
        if a not in ACCIONES_VIGILANTE:
            raise ErrorFlujo(f"{aqui}: no conozco la acción «{a}». Existen: {', '.join(ACCIONES_VIGILANTE)}.")
        for c in ACCIONES_VIGILANTE[a]:
            if not v.get(c):
                raise ErrorFlujo(f"{aqui} ({a}): falta «{c}».")
        _validar_regex(v.get("ventana"), aqui)
        _validar_regex(v.get("contiene"), aqui)


def validar(flujo):
    if not isinstance(flujo, dict):
        raise ErrorFlujo("El flujo debe ser un objeto JSON.")
    if "pasos" not in flujo:
        raise ErrorFlujo("Al flujo le falta «pasos».")
    for parte in ("inicio", "pasos", "recuperar"):
        if parte in flujo:
            validar_pasos(flujo[parte], parte)
    if "listo" in flujo:
        _validar_selector(flujo["listo"], "listo")
    validar_vigilantes(flujo.get("vigilantes", []))
    return flujo


def recorrer(pasos):
    """Todos los pasos, también los que están dentro de un 'si' o un 'repetir_hasta'."""
    for p in pasos or []:
        yield p
        for c in ("entonces", "sino", "pasos"):
            yield from recorrer(p.get(c))


def tiene_confirma(flujo):
    return any(p.get("confirma") for p in recorrer(flujo.get("pasos")))


def avisos(flujo):
    """Cosas que no impiden usar el flujo pero conviene saber."""
    lista = []
    if not tiene_confirma(flujo) and not flujo.get("repetible"):
        lista.append("No has marcado qué paso guarda. Mientras tanto, si una tarea falla no se reintenta sola.")
    if any("indice" in (p.get("en") or {}) for p in recorrer(flujo["pasos"])):
        lista.append("Hay pasos que ubican el elemento por su posición; si la pantalla cambia, pueden tocar otro.")
    if any(p.get("en") and not p["en"].get("ventana") for p in recorrer(flujo["pasos"])):
        lista.append("Hay pasos sin «ventana»; ponla para que no se confunda con otro programa.")
    acciones = {p["accion"] for p in recorrer(flujo["pasos"])}
    if not acciones & {"validar", "leer", "esperar", "esperar_ventana", "esperar_que_desaparezca"}:
        lista.append("Nada comprueba que la tarea quedó bien. Agrega al final un «esperar» o un «leer» con «validar».")
    return lista


def nombre_valido(nombre):
    if not re.fullmatch(r"[A-Za-z0-9ÁÉÍÓÚÑáéíóúñ _\-]{1,80}", nombre or ""):
        raise ErrorFlujo("El nombre del flujo solo puede llevar letras, números, espacios, guiones y _.")
    return nombre.strip()


class Flujos:
    """Los archivos .json de la carpeta de flujos."""

    def __init__(self, carpeta):
        self.carpeta = carpeta
        os.makedirs(carpeta, exist_ok=True)

    def _ruta(self, nombre):
        return os.path.join(self.carpeta, nombre_valido(nombre) + ".json")

    def nombres(self):
        return sorted(f[:-5] for f in os.listdir(self.carpeta) if f.endswith(".json"))

    def leer_texto(self, nombre):
        with open(self._ruta(nombre), encoding="utf-8-sig") as f:
            return f.read()

    def leer(self, nombre):
        try:
            flujo = json.loads(self.leer_texto(nombre))
        except FileNotFoundError:
            raise ErrorFlujo(f"No existe el flujo «{nombre}».")
        except json.JSONDecodeError as e:
            raise ErrorFlujo(f"El flujo «{nombre}» no es JSON válido: línea {e.lineno}, columna {e.colno}.")
        return validar(flujo)

    def guardar(self, nombre, flujo):
        if isinstance(flujo, str):
            try:
                flujo = json.loads(flujo)
            except json.JSONDecodeError as e:
                raise ErrorFlujo(f"No es JSON válido: línea {e.lineno}, columna {e.colno}.")
        validar(flujo)
        ruta = self._ruta(nombre)
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(flujo, f, ensure_ascii=False, indent=2)
        if os.path.exists(ruta):                    # deja la versión anterior por si te arrepientes
            os.replace(ruta, ruta + ".anterior")
        os.replace(tmp, ruta)

    def borrar(self, nombre):
        os.remove(self._ruta(nombre))

    def campos(self, nombre):
        """Datos que pide el flujo, sin los que él mismo lee durante la tarea."""
        flujo = self.leer(nombre)
        propios = {p["guardar"] for parte in ("inicio", "pasos") for p in recorrer(flujo.get(parte)) if p.get("guardar")}
        return [c for c in campos_de([flujo.get("inicio"), flujo["pasos"]]) if c not in propios]

    def agregar_vigilante(self, nombre, regla):
        flujo = self.leer(nombre)
        flujo.setdefault("vigilantes", []).append(regla)
        self.guardar(nombre, flujo)
