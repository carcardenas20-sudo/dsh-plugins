"""Convierte un Excel o CSV en tareas. Una fila = una tarea; el nombre de la columna = el {campo} del flujo."""
import csv
import hashlib
import io
from datetime import date, datetime, time

ESPECIALES = {"flujo", "prioridad", "clave"}


def _texto(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "si" if v else "no"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d") if v.time() == time(0) else v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, (date, time)):
        return v.isoformat()
    return str(v).strip()


def leer_filas(nombre, contenido):
    if nombre.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        try:
            libro = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        except Exception as e:
            raise ValueError(f"No pude abrir ese Excel: {e}")
        filas = [[_texto(c) for c in f] for f in libro.worksheets[0].iter_rows(values_only=True)]
        libro.close()
    elif nombre.lower().endswith(".xls"):
        raise ValueError("Ese es el formato viejo de Excel (.xls). Ábrelo y guárdalo como .xlsx.")
    else:
        for cod in ("utf-8-sig", "cp1252"):
            try:
                texto = contenido.decode(cod)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("No entiendo las letras de ese archivo. Guárdalo como CSV UTF-8.")
        primera = texto.split("\n", 1)[0]
        sep = max(";,\t|", key=primera.count)
        filas = [[c.strip() for c in f] for f in csv.reader(io.StringIO(texto, newline=""), delimiter=sep)]
    filas = [f for f in filas if any(f)]
    if len(filas) < 2:
        raise ValueError("El archivo necesita una fila de títulos y al menos una fila de datos.")
    return filas[0], filas[1:]


def a_tareas(nombre, contenido, flujo=None, campos=None, columna_clave=None, otra_vez=None):
    """Devuelve la lista de tareas. El mismo archivo importado dos veces no duplica (salvo que se pida con otra_vez)."""
    titulos, filas = leer_filas(nombre, contenido)
    while titulos and not titulos[-1] and all(len(f) < len(titulos) or not f[len(titulos) - 1] for f in filas):
        titulos = titulos[:-1]
    if any(not t for t in titulos):
        raise ValueError(f"La columna {titulos.index('') + 1} no tiene título.")
    repetidos = {t for t in titulos if titulos.count(t) > 1}
    if repetidos:
        raise ValueError("Hay columnas repetidas: " + ", ".join(sorted(repetidos)))
    minus = {t.lower(): i for i, t in enumerate(titulos) if t.lower() in ESPECIALES}
    if not flujo and "flujo" not in minus:
        raise ValueError("Elige el flujo, o pon una columna «flujo» en el archivo.")
    if columna_clave and columna_clave not in titulos:
        raise ValueError(f"No está la columna «{columna_clave}».")
    huella = hashlib.sha256(contenido + (otra_vez or "").encode()).hexdigest()[:16]
    tareas, errores = [], []
    for n, fila in enumerate(filas, 2):
        fila = fila + [""] * (len(titulos) - len(fila))
        datos = {t: fila[i] for i, t in enumerate(titulos) if t.lower() not in ESPECIALES}
        f = (fila[minus["flujo"]] if "flujo" in minus else "") or flujo
        if not f:
            errores.append(f"fila {n}: sin flujo")
            continue
        faltan = [c for c in (campos(f) if campos else []) if not datos.get(c)]
        if faltan:
            errores.append(f"fila {n}: falta {', '.join(faltan)}")
        propia = fila[minus["clave"]] if "clave" in minus else (datos.get(columna_clave) if columna_clave else "")
        prioridad = fila[minus["prioridad"]] if "prioridad" in minus else ""
        try:
            prioridad = int(prioridad or 0)
        except ValueError:
            errores.append(f"fila {n}: la prioridad «{prioridad}» no es un número")
            continue
        tareas.append({"flujo": f, "datos": datos, "prioridad": prioridad, "clave": f"{f}:{propia}" if propia else f"arch:{huella}:{n}:{f}"})
    if errores:
        raise ValueError(f"No importé nada. Corrige {len(errores)} fila(s): " + "; ".join(errores[:8]) + ("…" if len(errores) > 8 else ""))
    return tareas
