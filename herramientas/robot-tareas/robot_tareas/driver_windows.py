"""Las manos y los ojos del robot en Windows.

Los elementos se ubican por su identidad (UI Automation: id, nombre, tipo), no por coordenadas.
Antes de tocar algo se revisa que su ventana esté al frente, activa y que nada la tape. Si no, se lanza NoSeToco.
"""
import ctypes
import os
import subprocess
import sys
import time

sys.coinit_flags = 0                 # varios hilos pueden usar UI Automation

try:                                 # sin esto, con la pantalla al 125 % los clics caen corridos
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass

import comtypes  # noqa: E402
import win32api  # noqa: E402
import win32con  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402
from pywinauto import keyboard, mouse  # noqa: E402
from pywinauto.controls.hwndwrapper import HwndWrapper  # noqa: E402
from pywinauto.uia_defines import IUIA  # noqa: E402

from .driver_falso import coincide  # noqa: E402
from .errores import ErrorTarea, NoSeToco  # noqa: E402

user32 = ctypes.windll.user32
TIPOS = {n: 50000 + i for i, n in enumerate(
    "Button Calendar CheckBox ComboBox Edit Hyperlink Image ListItem List Menu MenuBar MenuItem ProgressBar RadioButton ScrollBar Slider Spinner "
    "StatusBar Tab TabItem Text ToolBar ToolTip Tree TreeItem Custom Group Thumb DataGrid DataItem Document SplitButton Window Pane Header "
    "HeaderItem Table TitleBar Separator SemanticZoom AppBar".split())}
NOMBRE_TIPO = {v: k for k, v in TIPOS.items()}
P_TIPO, P_NOMBRE, P_ID, P_CLASE = 30003, 30005, 30011, 30012
INVOCAR, VALOR, EXPANDIR, ELEGIR, ALTERNAR, TEXTO, A_LA_VISTA = 10000, 10002, 10005, 10010, 10015, 10014, 10017
_FONDO = {"tooltips_class32", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "MSCTFIME UI", "IME", "SysShadow"}
_EMERGENTES = {"#32768", "ComboLBox"}


class Elemento:
    def __init__(self, com, huella):
        self.com = com
        self.huella = huella


def _alnum(t):
    return "".join(c for c in str(t).casefold() if c.isalnum())


def _boton(t):
    return (t or "").replace("&", "").strip().casefold()


class DriverWindows:
    def __init__(self):
        self._elevados = {}

    def iniciar_hilo(self):
        comtypes.CoInitializeEx(0)

    @property
    def uia(self):
        return IUIA().iuia

    def _patron(self, com, numero, interfaz):
        try:
            p = com.GetCurrentPattern(numero)
            return p.QueryInterface(getattr(IUIA().ui_automation_client, interfaz)) if p else None
        except (comtypes.COMError, ValueError, AttributeError):
            return None

    # --- ¿se puede trabajar? ----------------------------------------------------------
    def utilizable(self):
        """None si todo bien; si no, el motivo. Con la sesión bloqueada Windows no deja hacer clics."""
        h = user32.OpenInputDesktop(0, False, 0x0001)
        if not h:
            return "La pantalla está bloqueada. Sigo cuando la desbloquees."
        try:
            nombre, largo = ctypes.create_unicode_buffer(256), ctypes.c_ulong()
            user32.GetUserObjectInformationW(h, 2, nombre, ctypes.sizeof(nombre), ctypes.byref(largo))
            return None if nombre.value == "Default" else "La pantalla está bloqueada. Sigo cuando la desbloquees."
        finally:
            user32.CloseDesktop(h)

    # --- ventanas -----------------------------------------------------------------------
    def _crudas(self):
        lista = []

        def ver(h, _):
            try:
                if not win32gui.IsWindowVisible(h) or win32gui.GetClassName(h) in _FONDO:
                    return True
                oculta = ctypes.c_int(0)              # apps de la Tienda "visibles" pero suspendidas
                ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(oculta), 4)
                if oculta.value:
                    return True
                clase, dueno = win32gui.GetClassName(h), win32gui.GetWindow(h, win32con.GW_OWNER)
                modal = bool(dueno) and win32gui.IsWindowVisible(dueno) and not win32gui.IsWindowEnabled(dueno)
                lista.append({"id": h, "titulo": win32gui.GetWindowText(h), "clase": clase, "dueno": dueno, "dialogo": clase == "#32770" or modal,
                              "pid": win32process.GetWindowThreadProcessId(h)[1], "colgada": bool(user32.IsHungAppWindow(h))})
            except win32gui.error:
                pass                                  # se cerró mientras se miraba
            return True
        win32gui.EnumWindows(ver, None)
        yo = os.getpid()
        return [v for v in lista if v["pid"] != yo]

    def ventanas(self):
        return [v for v in self._crudas() if v["titulo"] or v["dialogo"]]

    def _hijos(self, com, tipos):
        condicion = None
        for t in tipos:
            c = self.uia.CreatePropertyCondition(P_TIPO, TIPOS[t])
            condicion = self.uia.CreateOrCondition(condicion, c) if condicion else c
        arr = com.FindAll(4, condicion)
        return [arr.GetElement(i) for i in range(min(arr.Length, 200))]

    def detalle(self, h):
        try:
            if user32.IsHungAppWindow(h):
                return {"titulo": win32gui.GetWindowText(h), "textos": ["(la ventana no responde)"], "botones": [], "campos": 0}
            raiz = self.uia.ElementFromHandle(h)
            titulo, textos, botones = win32gui.GetWindowText(h), [], []
            for t in self._hijos(raiz, ["Text", "Edit", "Document"]):
                s = t.CurrentName if t.CurrentControlType == TIPOS["Text"] else self._valor(t)
                s = (s or "").strip()
                if s and s != titulo and s not in textos and not t.CurrentIsPassword:
                    textos.append(s[:400])
            for b in self._botones(raiz):
                n = (b.CurrentName or "").replace("&", "").strip()
                if n and n not in botones:
                    botones.append(n)
            return {"titulo": titulo, "textos": textos[:20], "botones": botones[:20],
                    "campos": len(self._hijos(raiz, ["Edit", "ComboBox", "List", "DataGrid", "Tree", "Document"]))}
        except (comtypes.COMError, win32gui.error):
            return None

    def _botones(self, raiz):
        """Los botones, sin la X ni minimizar de la barra de título."""
        andar = self.uia.ControlViewWalker
        lista = []
        for b in self._hijos(raiz, ["Button", "SplitButton", "Hyperlink"]):
            try:
                padre = andar.GetParentElement(b)
                if not padre or padre.CurrentControlType != TIPOS["TitleBar"]:
                    lista.append(b)
            except comtypes.COMError:
                pass
        return lista

    def _raiz(self, com):
        """La ventana de arriba a la que pertenece un elemento."""
        andar, actual = self.uia.ControlViewWalker, com
        for _ in range(60):
            h = actual.CurrentNativeWindowHandle
            if h:
                return win32gui.GetAncestor(h, 2)
            actual = andar.GetParentElement(actual)
            if not actual:
                break
        raise NoSeToco("el elemento ya no está en ninguna ventana")

    def _adelante(self, h):
        if win32gui.GetClassName(h) in _EMERGENTES:
            return
        self._revisar_permisos(h)
        if win32gui.IsIconic(h):
            win32gui.ShowWindow(h, win32con.SW_RESTORE)
            time.sleep(0.3)
        if not win32gui.IsWindowEnabled(h):
            raise NoSeToco(f"«{win32gui.GetWindowText(h)}» está bloqueada por un diálogo")
        for _ in range(3):
            if win32gui.GetForegroundWindow() == h:
                return
            try:
                HwndWrapper(h).set_focus()
            except Exception:
                pass
            fin = time.monotonic() + 0.7
            while time.monotonic() < fin:
                if win32gui.GetForegroundWindow() == h:
                    return
                time.sleep(0.05)
        frente = win32gui.GetForegroundWindow()
        raise NoSeToco(f"no pude traer al frente «{win32gui.GetWindowText(h)}»; está adelante «{win32gui.GetWindowText(frente) if frente else 'nada'}»")

    def _revisar_permisos(self, h):
        """Windows ignora en silencio los clics hacia un programa abierto como administrador. Mejor decirlo."""
        pid = win32process.GetWindowThreadProcessId(h)[1]
        if ctypes.windll.shell32.IsUserAnAdmin():
            return
        if pid not in self._elevados:
            import pywintypes
            import win32security
            try:
                p = win32api.OpenProcess(0x1000, False, pid)
                ficha = win32security.OpenProcessToken(p, win32con.TOKEN_QUERY)
                self._elevados[pid] = bool(win32security.GetTokenInformation(ficha, win32security.TokenElevation))
            except pywintypes.error as e:
                self._elevados[pid] = e.winerror == 5
        if self._elevados[pid]:
            raise ErrorTarea("permisos", f"«{win32gui.GetWindowText(h)}» está abierto como administrador. Abre también el robot como administrador.",
                             reintentable=False)

    # --- buscar -------------------------------------------------------------------------------
    def buscar_todos(self, sel):
        ventanas = [v for v in self._crudas() if not v["colgada"]]
        if sel.get("ventana"):
            mias = [v for v in ventanas if v["titulo"] and coincide(sel["ventana"], v["titulo"])]
            pids = {v["pid"] for v in mias}
            mias += [v for v in ventanas if v not in mias and v["pid"] in pids and (v["clase"] in _EMERGENTES or (v["dueno"] and not v["titulo"]))]
        else:
            mias = ventanas
        condicion, patron = self._condicion(sel)
        hallados, vistos = [], set()
        for v in mias:
            try:
                arr = self.uia.ElementFromHandle(v["id"]).FindAll(7, condicion)
                for i in range(min(arr.Length, 2000)):
                    com = arr.GetElement(i)
                    if patron and not coincide(patron, com.CurrentName):
                        continue
                    huella = tuple(com.GetRuntimeId())
                    if huella not in vistos:
                        vistos.add(huella)
                        hallados.append(Elemento(com, huella))
            except (comtypes.COMError, ValueError):
                continue                               # se cerró esa ventana
        visibles = []
        for e in hallados:
            try:
                if not e.com.CurrentIsOffscreen:
                    visibles.append(e)
            except comtypes.COMError:
                pass
        return visibles or hallados

    def _condicion(self, sel):
        partes, patron = [], None
        if sel.get("id"):
            partes.append((P_ID, str(sel["id"])))
        if sel.get("tipo"):
            if sel["tipo"] not in TIPOS:
                raise ErrorTarea("flujo", f"No conozco el tipo «{sel['tipo']}».", reintentable=False)
            partes.append((P_TIPO, TIPOS[sel["tipo"]]))
        if sel.get("clase"):
            partes.append((P_CLASE, sel["clase"]))
        if sel.get("nombre"):
            if sel["nombre"].startswith("re:"):
                patron = sel["nombre"]
            else:
                partes.append((P_NOMBRE, sel["nombre"]))
        c = self.uia.CreateTrueCondition()
        for propiedad, valor in partes:
            c = self.uia.CreateAndCondition(c, self.uia.CreatePropertyCondition(propiedad, valor))
        return c, patron

    def disponible(self, e):
        try:
            if not e.com.CurrentIsEnabled:
                return False
            h = self._raiz(e.com)
            return bool(win32gui.IsWindowEnabled(h)) and not user32.IsHungAppWindow(h)
        except (comtypes.COMError, win32gui.error, NoSeToco):
            return False

    # --- tocar -----------------------------------------------------------------------------------
    def _punto(self, e, raiz):
        """El punto exacto del clic, ya comprobado que ahí está el elemento y no otra cosa."""
        try:
            fuera = e.com.CurrentIsOffscreen
        except comtypes.COMError:
            raise NoSeToco("el elemento desapareció")
        if fuera:
            p = self._patron(e.com, A_LA_VISTA, "IUIAutomationScrollItemPattern")
            if p:
                try:
                    p.ScrollIntoView()
                    time.sleep(0.2)
                except comtypes.COMError:
                    pass
        r = e.com.CurrentBoundingRectangle
        if r.right <= r.left or r.bottom <= r.top:
            raise NoSeToco("el elemento no está a la vista")
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        ahi = win32gui.WindowFromPoint((x, y))
        ahi = win32gui.GetAncestor(ahi, 2) if ahi else 0
        if ahi != raiz:
            raise NoSeToco(f"lo tapa «{win32gui.GetWindowText(ahi) or win32gui.GetClassName(ahi)}»" if ahi else "queda fuera de la pantalla")
        return x, y

    def clic(self, e, doble=False, modo=None):
        if modo == "invocar":
            if not self._invocar(e.com):
                raise NoSeToco("ese elemento no se puede invocar; quita «modo»")
            return
        try:
            raiz = self._raiz(e.com)
            self._adelante(raiz)
            # Si la ventana se está acomodando, el punto cambia: se mide dos veces.
            a = self._punto(e, raiz)
            time.sleep(0.06)
            b = self._punto(e, raiz)
            if a != b:
                time.sleep(0.3)
                b = self._punto(e, raiz)
        except (comtypes.COMError, win32gui.error) as err:
            raise NoSeToco(f"la ventana cambió ({err})")
        (mouse.double_click if doble else mouse.click)(coords=b)
        time.sleep(0.05)

    def _invocar(self, com):
        p = self._patron(com, INVOCAR, "IUIAutomationInvokePattern")
        if not p:
            return False
        p.Invoke()
        return True

    def _enfocar(self, e, con_clic=True):
        try:
            raiz = self._raiz(e.com)
            self._adelante(raiz)
            try:
                e.com.SetFocus()
            except comtypes.COMError:
                pass
            for _ in range(8):
                if e.com.CurrentHasKeyboardFocus:
                    return raiz
                time.sleep(0.04)
        except (comtypes.COMError, win32gui.error) as err:
            raise NoSeToco(f"la ventana cambió ({err})")
        if not con_clic:
            return raiz
        self.clic(e)                                   # hay controles que solo toman el foco con un clic
        time.sleep(0.1)
        return raiz

    def _enviar(self, teclas, raiz, empezo, letras=False):
        if win32gui.GetForegroundWindow() != raiz:
            frente = win32gui.GetForegroundWindow()
            aviso = f"mientras escribía se puso adelante «{win32gui.GetWindowText(frente) if frente else 'otra ventana'}»"
            raise RuntimeError(aviso) if empezo else NoSeToco(aviso)
        keyboard.send_keys(teclas, pause=0.01, with_spaces=True, with_tabs=True, with_newlines=True, vk_packet=letras)

    def escribir(self, e, texto, limpiar=True, verificar=True, modo=None):
        clave = bool(e.com.CurrentIsPassword)
        if modo == "valor":
            if not self._poner_valor(e.com, texto):
                raise NoSeToco("ese campo no deja poner el valor directo; quita «modo»")
        else:
            raiz = self._enfocar(e)
            empezo = False
            if limpiar and (clave or self._valor(e.com) != ""):
                self._enviar("^{HOME}^+{END}{DELETE}", raiz, empezo)
                empezo = True
            for i in range(0, len(texto), 25):
                self._enviar(_escapar(texto[i:i + 25]), raiz, empezo, letras=True)
                empezo = True
        if not verificar or clave or not _alnum(texto):
            return
        if self._quedo(e.com, texto):
            return
        if modo != "valor" and limpiar and self._poner_valor(e.com, texto) and self._quedo(e.com, texto):
            return
        leido = self._valor(e.com)
        raise RuntimeError(f"escribí «{texto[:60]}» pero el campo quedó con «{(leido or '')[:60]}»")

    def _quedo(self, com, texto):
        """Compara sin puntos ni espacios: muchos campos le dan formato a lo que uno escribe (1500 → $ 1.500)."""
        fin = time.monotonic() + 1.2
        while True:
            leido = self._valor(com)
            if leido is None or _alnum(texto) in _alnum(leido):
                return True
            if time.monotonic() > fin:
                return False
            time.sleep(0.1)

    def _poner_valor(self, com, texto):
        p = self._patron(com, VALOR, "IUIAutomationValuePattern")
        try:
            if not p or p.CurrentIsReadOnly:
                return False
            p.SetValue(texto)
            return True
        except comtypes.COMError:
            return False

    def _valor(self, com):
        """El contenido de un campo, o None si el programa no deja leerlo."""
        try:
            p = self._patron(com, VALOR, "IUIAutomationValuePattern")
            if p:
                return p.CurrentValue or ""
            p = self._patron(com, TEXTO, "IUIAutomationTextPattern")
            if p:
                return p.DocumentRange.GetText(100000) or ""
        except comtypes.COMError:
            pass
        return None

    def leer(self, e):
        v = self._valor(e.com)
        if v is not None:
            return v
        p = self._patron(e.com, ALTERNAR, "IUIAutomationTogglePattern")
        if p:
            return "si" if p.CurrentToggleState == 1 else "no"
        return e.com.CurrentName or ""

    def seleccionar(self, e, opcion):
        com = e.com
        h = com.CurrentNativeWindowHandle
        if h and "combobox" in win32gui.GetClassName(h).lower():
            from pywinauto.controls.win32_controls import ComboBoxWrapper
            caja = ComboBoxWrapper(h)
            opciones = caja.item_texts()
            if opcion not in opciones:
                raise self._sin_opcion(opcion, opciones)
            self._enfocar(e, con_clic=False)           # muchos programas validan un campo cuando el foco pasa al siguiente
            if caja.selected_index() != opciones.index(opcion):
                caja.select(opciones.index(opcion))
            if caja.selected_index() != opciones.index(opcion):
                raise RuntimeError(f"no quedó elegida «{opcion}»")
            return
        self._enfocar(e, con_clic=False)
        abrir = self._patron(com, EXPANDIR, "IUIAutomationExpandCollapsePattern")
        if abrir and abrir.CurrentExpandCollapseState == 0:
            abrir.Expand()
            time.sleep(0.3)
        try:
            items = self._hijos(com, ["ListItem", "RadioButton", "TabItem", "TreeItem", "DataItem"])
            item = next((i for i in items if (i.CurrentName or "").strip() == opcion.strip()), None)
            if not item:
                raise self._sin_opcion(opcion, [i.CurrentName for i in items])
            p = self._patron(item, ELEGIR, "IUIAutomationSelectionItemPattern")
            if p:
                p.Select()
            else:
                self.clic(Elemento(item, None))
            time.sleep(0.15)
            if p and not p.CurrentIsSelected:
                raise RuntimeError(f"no quedó elegida «{opcion}»")
        finally:
            try:
                if abrir and abrir.CurrentExpandCollapseState == 1:
                    abrir.Collapse()
            except comtypes.COMError:
                pass

    @staticmethod
    def _sin_opcion(opcion, opciones):
        return ErrorTarea("sin_opcion", f"No existe la opción «{opcion}». Hay: {', '.join(o or '' for o in opciones[:12])}", reintentable=False)

    def marcar(self, e, valor=True):
        self._enfocar(e, con_clic=False)
        p = self._patron(e.com, ALTERNAR, "IUIAutomationTogglePattern")
        if p:
            for _ in range(3):                         # algunas casillas tienen un tercer estado
                if (p.CurrentToggleState == 1) == valor and p.CurrentToggleState != 2:
                    return
                p.Toggle()
                time.sleep(0.15)
            if (p.CurrentToggleState == 1) == valor:
                return
            raise RuntimeError("la casilla no cambió")
        p = self._patron(e.com, ELEGIR, "IUIAutomationSelectionItemPattern")
        if not p:
            raise ErrorTarea("flujo", "Ese elemento no es una casilla ni una opción.", reintentable=False)
        if valor and not p.CurrentIsSelected:
            p.Select()

    def teclas(self, teclas, e=None, ventana=None):
        if e:
            raiz = self._enfocar(e)
        elif ventana:
            raiz = ventana
            self._adelante(raiz)
        else:
            raise NoSeToco("no sé a qué ventana enviar las teclas")
        self._enviar(teclas, raiz, False)

    def pulsar_boton(self, h, boton):
        try:
            for b in self._botones(self.uia.ElementFromHandle(h)):
                if _boton(b.CurrentName) != _boton(boton) or not b.CurrentIsEnabled:
                    continue
                hb = b.CurrentNativeWindowHandle
                if hb and win32gui.GetClassName(hb) == "Button":
                    win32gui.PostMessage(hb, 0x00F5, 0, 0)     # BM_CLICK: no depende de dónde está el mouse
                else:
                    try:
                        self.clic(Elemento(b, None))
                    except NoSeToco:
                        if not self._invocar(b):
                            return False
                fin = time.monotonic() + 1.5               # espera a que se vaya, para no pulsarlo dos veces
                while win32gui.IsWindow(h) and win32gui.IsWindowVisible(h) and time.monotonic() < fin:
                    time.sleep(0.05)
                return True
        except (comtypes.COMError, win32gui.error):
            pass
        return False

    def cerrar(self, h):
        try:
            win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
            fin = time.monotonic() + 1.5
            while win32gui.IsWindow(h) and win32gui.IsWindowVisible(h) and time.monotonic() < fin:
                time.sleep(0.05)
        except win32gui.error:
            pass

    # --- programas -------------------------------------------------------------------------------------
    def abrir(self, programa, argumentos=""):
        programa = os.path.expandvars(programa.strip().strip('"'))
        if os.path.sep in programa and not os.path.exists(programa):
            raise FileNotFoundError("no existe ese archivo")
        if programa.lower().endswith(".exe"):
            subprocess.Popen(f'"{programa}" {argumentos}'.strip(), cwd=os.path.dirname(programa) or None, close_fds=True)
        else:
            os.startfile(programa)                         # accesos directos y documentos

    def matar(self, proceso):
        subprocess.run(["taskkill", "/IM", proceso, "/F", "/T"], capture_output=True, creationflags=0x08000000, timeout=20)

    def captura(self, ruta):
        from PIL import ImageGrab
        ImageGrab.grab(all_screens=True).save(ruta)
        return ruta

    # --- para la grabadora ---------------------------------------------------------------------------------
    def en_punto(self, x, y):
        from ctypes.wintypes import POINT
        com = self.uia.ElementFromPoint(POINT(x, y))
        # Se hizo clic en la letra del botón: lo que importa es el botón.
        padre = self.uia.ControlViewWalker.GetParentElement(com) if com.CurrentControlType in (TIPOS["Text"], TIPOS["Image"]) else None
        if padre and NOMBRE_TIPO.get(padre.CurrentControlType) in ("Button", "SplitButton", "ListItem", "MenuItem", "TabItem", "TreeItem", "Hyperlink",
                                                                    "CheckBox", "RadioButton"):
            com = padre
        return com

    def con_foco(self):
        return self.uia.GetFocusedElement()

    def describir(self, com):
        """El selector más firme que se puede sacar de un elemento."""
        h = com.CurrentNativeWindowHandle
        tipo, nombre, id_ = NOMBRE_TIPO.get(com.CurrentControlType), com.CurrentName or "", com.CurrentAutomationId or ""
        raiz = self._raiz(com)
        sel = {"ventana": win32gui.GetWindowText(raiz)}
        if not sel["ventana"] and win32gui.GetWindow(raiz, win32con.GW_OWNER):      # un menú: vale el título de su dueño
            sel["ventana"] = win32gui.GetWindowText(win32gui.GetWindow(raiz, win32con.GW_OWNER))
        if not sel["ventana"]:
            sel["ventana"] = win32gui.GetWindowText(win32gui.GetForegroundWindow())
        # En programas viejos (Delphi, VB) el "id" es un número que cambia cada vez que se abren.
        if id_ and not (id_.isdigit() and (int(id_) == h or int(id_) > 65535)):
            sel["id"] = id_
        escribible = tipo in ("Edit", "Document", "ComboBox")
        if nombre and len(nombre) <= 120 and not (escribible and (sel.get("id") or nombre == (self._valor(com) or ""))):
            sel["nombre"] = nombre
        if tipo:
            sel["tipo"] = tipo
        huella = tuple(com.GetRuntimeId())
        todos = self.buscar_todos(sel)
        if len(todos) > 1:
            i = next((i for i, x in enumerate(todos) if x.huella == huella), None)
            if i is not None:
                sel["indice"] = i
        return sel


def _escapar(texto):
    partes = []
    for c in texto:
        if c in "+^%~(){}[]":
            partes.append("{" + c + "}")
        elif c == "\n":
            partes.append("{ENTER}")
        elif c == "\t":
            partes.append("{TAB}")
        elif c != "\r":
            partes.append(c)
    return "".join(partes)
