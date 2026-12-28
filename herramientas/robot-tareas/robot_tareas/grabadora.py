"""Mira lo que haces una vez y lo convierte en pasos.

Guarda QUÉ botón tocaste, no en qué parte de la pantalla. De un campo de texto guarda lo que quedó escrito,
no las teclas. De una contraseña no guarda nada: pone {secreto:clave}.
"""
import queue
import threading
import time

PANEL = "Robot de tareas"
_ESPECIALES = {"enter": "{ENTER}", "tab": "{TAB}", "esc": "{ESC}", "delete": "{DELETE}", "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}",
               "right": "{RIGHT}", "home": "{HOME}", "end": "{END}", "page_up": "{PGUP}", "page_down": "{PGDN}",
               **{f"f{i}": f"{{F{i}}}" for i in range(1, 13)}}
_MODIFICADORES = {"ctrl": "^", "ctrl_l": "^", "ctrl_r": "^", "alt": "%", "alt_l": "%", "shift": "+", "shift_l": "+", "shift_r": "+"}
_ESCRIBIBLES = ("Edit", "Document", "ComboBox")


class Grabadora:
    def __init__(self, driver):
        self.driver = driver
        self.pasos = []
        self.activa = False
        self.error = None
        self._cola = queue.Queue()
        self._visto = None            # lo que hay bajo el mouse, visto ANTES del clic (un botón que cierra su ventana desaparece)
        self._campo = None            # campo donde se está escribiendo
        self._modos = set()

    def iniciar(self):
        from pynput import keyboard, mouse
        self.pasos, self.activa, self.error = [], True, None
        self._hilos = [threading.Thread(target=self._trabajar, daemon=True)]
        self._mouse = mouse.Listener(on_click=lambda x, y, b, bajo: self._cola.put(("clic", int(x), int(y), str(b), time.monotonic())) if bajo else None)
        self._teclado = keyboard.Listener(on_press=lambda k: self._cola.put(("tecla", k)), on_release=lambda k: self._cola.put(("suelta", k)))
        self._hilos[0].start()
        self._mouse.start()
        self._teclado.start()

    def detener(self):
        if not self.activa:
            return self.pasos
        self._mouse.stop()
        self._teclado.stop()
        self._cola.put(("fin",))
        self._hilos[0].join(10)
        self.activa = False
        return self.pasos

    # --- hilo de trabajo ------------------------------------------------------------------
    def _trabajar(self):
        self.driver.iniciar_hilo()
        while True:
            try:
                ev = self._cola.get(timeout=0.06)
            except queue.Empty:
                self._mirar()
                continue
            try:
                if ev[0] == "fin":
                    self._cerrar_campo()
                    return
                getattr(self, "_" + ev[0])(*ev[1:])
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"

    def _mirar(self):
        try:
            import win32api
            x, y = win32api.GetCursorPos()
            if not self._visto or (x, y) != self._visto["en"] or time.monotonic() - self._visto["hora"] > 0.4:
                com = self.driver.en_punto(x, y)
                r = com.CurrentBoundingRectangle
                self._visto = {"en": (x, y), "hora": time.monotonic(), "sel": self.driver.describir(com), "caja": (r.left, r.top, r.right, r.bottom)}
            if self._campo:
                self._campo["valor"] = self.driver._valor(self._campo["com"])
        except Exception:
            pass

    def _clic(self, x, y, boton, hora):
        v = self._visto
        if v and v["caja"][0] <= x < v["caja"][2] and v["caja"][1] <= y < v["caja"][3] and abs(v["hora"] - hora) < 1.5:
            sel = v["sel"]
        else:
            sel = self.driver.describir(self.driver.en_punto(x, y))
        self._cerrar_campo()
        if PANEL in sel.get("ventana", "") or "left" not in boton:
            return
        ultimo = self.pasos[-1] if self.pasos else None
        if ultimo and ultimo["accion"] == "clic" and ultimo["en"] == sel and hora - ultimo.get("_hora", 0) < 0.45:
            ultimo["doble"] = True
            return
        self.pasos.append({"accion": "clic", "en": sel, "_hora": hora})
        self._visto = None

    def _tecla(self, k):
        nombre = getattr(k, "name", None)
        if nombre in _MODIFICADORES:
            self._modos.add(_MODIFICADORES[nombre])
            return
        letra = getattr(k, "char", None)
        combinada = self._modos & {"^", "%"}
        if combinada:
            if letra and ord(letra[0]) < 32:            # Ctrl+S llega como el carácter 19
                letra = chr(ord(letra[0]) + 96)
            t = _ESPECIALES.get(nombre) or letra
            if not t and getattr(k, "vk", None):
                t = chr(k.vk).lower()
            if t:
                self._mandar("".join(sorted(self._modos)) + t)
            return
        if nombre in _ESPECIALES and not (nombre in ("delete", "left", "right", "home", "end") and self._campo):
            if nombre == "enter" and self._campo and self._campo["tipo"] == "Document":
                return                                     # un Enter dentro de un texto largo es parte del texto
            self._mandar(("+" if "+" in self._modos else "") + _ESPECIALES[nombre])
        elif letra or nombre in ("space", "backspace") or getattr(k, "vk", None):
            self._en_campo()

    def _suelta(self, k):
        self._modos.discard(_MODIFICADORES.get(getattr(k, "name", None)))

    def _en_campo(self):
        com = self.driver.con_foco()
        huella = tuple(com.GetRuntimeId())
        if self._campo and self._campo["huella"] == huella:
            return
        self._cerrar_campo()
        sel = self.driver.describir(com)
        if PANEL in sel.get("ventana", ""):
            return
        self._campo = {"com": com, "huella": huella, "sel": sel, "tipo": sel.get("tipo"), "clave": bool(com.CurrentIsPassword), "valor": None}

    def _cerrar_campo(self):
        c, self._campo = self._campo, None
        if not c:
            return
        if c["clave"]:
            self.pasos.append({"accion": "escribir", "en": c["sel"], "texto": "{secreto:clave}"})
            return
        try:
            valor = self.driver._valor(c["com"])
        except Exception:
            valor = None
        valor = valor if valor is not None else c["valor"]
        if valor is None or c["tipo"] not in _ESCRIBIBLES:
            return
        # El clic previo en ese mismo campo sobra: 'escribir' ya lo enfoca.
        if self.pasos and self.pasos[-1]["accion"] == "clic" and self.pasos[-1]["en"] == c["sel"]:
            self.pasos.pop()
        self.pasos.append({"accion": "escribir", "en": c["sel"], "texto": valor.replace("{", "{{").replace("}", "}}").replace("\r\n", "\n").replace("\r", "\n")})

    def _mandar(self, teclas):
        self._cerrar_campo()
        import win32gui
        titulo = win32gui.GetWindowText(win32gui.GetForegroundWindow())
        if self._visto and not titulo:
            titulo = self._visto["sel"].get("ventana", "")
        if titulo and PANEL not in titulo:
            self.pasos.append({"accion": "teclas", "teclas": teclas, "ventana": titulo})

    def limpios(self):
        """Los pasos listos para el flujo. Un Tab entre campos sobra, porque cada campo se busca por su nombre."""
        salida = []
        for i, p in enumerate(self.pasos):
            sig = self.pasos[i + 1] if i + 1 < len(self.pasos) else None
            if p["accion"] == "teclas" and p["teclas"] in ("{TAB}", "+{TAB}") and sig and sig.get("en"):
                continue
            salida.append({k: v for k, v in p.items() if not k.startswith("_")})
        return salida
