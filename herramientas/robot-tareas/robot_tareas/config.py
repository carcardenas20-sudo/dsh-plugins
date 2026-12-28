"""Configuración y carpeta de datos. Aquí nunca se guardan contraseñas: esas van en secretos.py."""
import json
import os
import sys

DEFECTO = {
    "cola": "local",                         # local | supabase | sheets
    "supabase": {"url": "", "llave_publica": "", "correo": ""},
    "sheets": {"url": ""},
    "horario": None,                         # {"dias": [0,1,2,3,4], "desde": "07:00", "hasta": "18:00"}  (0 = lunes)
    "cada_segundos": 10,                     # cada cuánto pregunta si hay tareas nuevas
    "programaciones": [],
    "vigilantes": [],                        # reglas que valen para todos los flujos
    "fallos_seguidos": 3,                    # freno: se pausa si fallan tantas tareas seguidas
    "ante_desconocido": "parar",             # parar | seguir, cuando sale un diálogo nuevo
    "tiempo_maximo": 600,
    "capturas_dias": 30,
}


def carpeta_datos():
    c = os.environ.get("ROBOT_CARPETA")
    if not c:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
        c = os.path.join(base, "RobotDeTareas")
    os.makedirs(c, exist_ok=True)
    return c


def recurso(nombre):
    """Archivos que viajan dentro del .exe."""
    base = getattr(sys, "_MEIPASS", None)
    return os.path.join(base, "robot_tareas", nombre) if base else os.path.join(os.path.dirname(os.path.abspath(__file__)), nombre)


def escribir_json(ruta, valor):
    """Escribe completo o no escribe: un corte de luz no deja el archivo a medias."""
    tmp = f"{ruta}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(valor, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ruta)


def leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return defecto
    except (json.JSONDecodeError, UnicodeDecodeError):
        os.replace(ruta, ruta + ".danado")
        return defecto


class Config:
    def __init__(self, carpeta):
        self.ruta = os.path.join(carpeta, "config.json")
        self.valores = {**DEFECTO, **leer_json(self.ruta, {})}

    def __getitem__(self, k):
        return self.valores[k]

    def get(self, k, d=None):
        return self.valores.get(k, d)

    def cambiar(self, cambios):
        raras = set(cambios) - set(DEFECTO)
        if raras:
            raise ValueError("No conozco: " + ", ".join(sorted(raras)))
        nuevo = {**self.valores, **cambios}
        _revisar(nuevo)
        escribir_json(self.ruta, nuevo)
        self.valores = nuevo


def minutos(hora):
    h, m = str(hora).split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"«{hora}» no es una hora.")
    return h * 60 + m


def _revisar(c):
    from .flujos import validar_vigilantes
    if c["cola"] not in ("local", "supabase", "sheets"):
        raise ValueError("La cola debe ser local, supabase o sheets.")
    for k in ("cola", "supabase", "sheets"):
        url = c[k].get("url") if isinstance(c[k], dict) else ""
        if url and not (url.startswith("https://") or url.startswith("http://127.0.0.1")):
            raise ValueError("La URL debe empezar por https://")
    if c["horario"]:
        minutos(c["horario"]["desde"]); minutos(c["horario"]["hasta"])
        if not c["horario"].get("dias"):
            raise ValueError("Marca al menos un día en el horario.")
    for k, bajo, alto in (("cada_segundos", 2, 3600), ("fallos_seguidos", 1, 100), ("tiempo_maximo", 10, 86400), ("capturas_dias", 1, 3650)):
        if isinstance(c[k], bool) or not isinstance(c[k], (int, float)) or not bajo <= c[k] <= alto:
            raise ValueError(f"{k} debe estar entre {bajo} y {alto}.")
    if c["ante_desconocido"] not in ("parar", "seguir"):
        raise ValueError("ante_desconocido debe ser parar o seguir.")
    validar_vigilantes(c["vigilantes"], "vigilantes generales")
    for p in c["programaciones"]:
        if not p.get("id") or not p.get("flujo"):
            raise ValueError("A una programación le falta el flujo.")
        if p.get("hora"):
            minutos(p["hora"])
        elif not (isinstance(p.get("cada_minutos"), int) and p["cada_minutos"] >= 1):
            raise ValueError("La programación necesita una hora o «cada X minutos».")
