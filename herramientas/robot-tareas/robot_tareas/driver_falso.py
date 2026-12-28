"""Un Windows de mentira para probar el motor sin tocar la pantalla."""
import re


def coincide(patron, texto):
    """'re:...' es expresión regular; lo demás es 'contiene', sin importar mayúsculas."""
    if patron is None:
        return True
    texto = texto or ""
    if patron.startswith("re:"):
        return re.search(patron[3:], texto, re.IGNORECASE) is not None
    return patron.lower() in texto.lower()


class VentanaFalsa:
    def __init__(self, titulo, elementos=None, textos=None, botones=None, dialogo=False, pid=1):
        self.titulo = titulo
        self.elementos = elementos or {}     # nombre -> valor
        self.textos = textos or []
        self.botones = botones or {}         # nombre -> función al pulsarlo
        self.dialogo = dialogo               # un diálogo bloquea lo que haya debajo, como en Windows
        self.pid = pid


class DriverFalso:
    def __init__(self):
        self.pantalla = []          # ventanas abiertas, la última es la de adelante
        self.programas = {}         # programa -> función que abre ventanas
        self.acciones = []
        self.motivo_bloqueo = None

    # --- lo que el motor usa ---------------------------------------------------
    def iniciar_hilo(self):
        pass

    def utilizable(self):
        return self.motivo_bloqueo

    def abrir(self, programa, argumentos=""):
        self.acciones.append(("abrir", programa))
        if programa not in self.programas:
            raise FileNotFoundError(programa)
        self.programas[programa](self)

    def ventanas(self):
        return [{"id": id(v), "titulo": v.titulo, "dialogo": v.dialogo, "pid": v.pid} for v in self.pantalla]

    def detalle(self, id_ventana):
        v = self._v(id_ventana)
        if not v:
            return None
        return {"titulo": v.titulo, "textos": list(v.textos), "botones": list(v.botones), "campos": len(v.elementos)}

    def _v(self, id_ventana):
        return next((v for v in self.pantalla if id(v) == id_ventana), None)

    def buscar_todos(self, sel):
        n = sel.get("nombre") or sel.get("id")
        return [(v, n) for v in self.pantalla
                if coincide(sel.get("ventana"), v.titulo) and (n in v.elementos or n in v.botones)]

    def disponible(self, elem):
        v, _ = elem
        if v not in self.pantalla:
            return False
        encima = self.pantalla[self.pantalla.index(v) + 1:]
        return not any(o.dialogo and o.pid == v.pid for o in encima)

    def clic(self, elem, doble=False, modo=None):
        v, n = elem
        self.acciones.append(("clic", n))
        if v.botones.get(n):
            v.botones[n](self)

    def escribir(self, elem, texto, limpiar=True, verificar=True, modo=None):
        v, n = elem
        self.acciones.append(("escribir", n, texto))
        v.elementos[n] = texto if limpiar else (v.elementos.get(n) or "") + texto

    def seleccionar(self, elem, opcion):
        self.escribir(elem, opcion)

    def marcar(self, elem, valor=True):
        elem[0].elementos[elem[1]] = valor

    def leer(self, elem):
        v, n = elem
        return v.elementos.get(n) or ""

    def teclas(self, teclas, elem=None, ventana=None):
        self.acciones.append(("teclas", teclas))

    def pulsar_boton(self, id_ventana, boton):
        v = self._v(id_ventana)
        if not v or boton not in v.botones:
            return False
        self.acciones.append(("boton", v.titulo, boton))
        if v.botones[boton]:
            v.botones[boton](self)
        return True

    def cerrar(self, id_ventana):
        v = self._v(id_ventana)
        if v:
            self.acciones.append(("cerrar", v.titulo))
            self.pantalla.remove(v)

    def matar(self, proceso):
        self.acciones.append(("matar", proceso))
        self.pantalla = []

    def captura(self, ruta):
        with open(ruta, "wb") as f:
            f.write(b"\x89PNG falsa")
        return ruta
