"""Arranque.

  RobotDeTareas.exe             abre el panel y deja el robot trabajando junto al reloj
  RobotDeTareas.exe --fondo     igual, sin abrir el panel (así arranca con Windows)
  RobotDeTareas.exe --revisar   revisa la instalación y sale

Son dos procesos: uno pequeño que cuida y otro que trabaja. Si el que trabaja se cae o se cuelga, el otro lo levanta.
"""
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import time
import webbrowser

from .config import Config, carpeta_datos, leer_json, recurso

NOMBRE = "RobotDeTareas"


def _yo(*args):
    return [sys.executable, *args] if getattr(sys, "frozen", False) else [sys.executable, "-m", "robot_tareas", *args]


def _unico(carpeta, nombre="robot.lock"):
    """Solo un robot a la vez. El candado lo suelta Windows aunque el programa muera."""
    f = open(os.path.join(carpeta, nombre), "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def cuidar(carpeta, fondo):
    candado = _unico(carpeta)
    if not candado:
        url = leer_json(os.path.join(carpeta, "panel.json"), {}).get("url")
        if url and not fondo:
            webbrowser.open(url)
        return 0
    caidas, extra = [], [] if fondo else ["--abrir"]
    while True:
        p = subprocess.Popen(_yo("--trabajar", *extra))
        codigo = p.wait()
        if codigo == 0:
            return 0
        extra = []
        caidas = [t for t in caidas if time.time() - t < 600] + [time.time()]
        logging.error("El robot se cayó (código %s). Lo levanto.", codigo)
        if len(caidas) >= 5:                    # algo anda mal de verdad: vuelve, pero en pausa
            extra = ["--en-pausa"]
            caidas = []
        time.sleep(min(2 ** len(caidas), 30))


class InicioWindows:
    CLAVE = r"Software\Microsoft\Windows\CurrentVersion\Run"

    def activo(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.CLAVE) as k:
                winreg.QueryValueEx(k, NOMBRE)
            return True
        except OSError:
            return False

    def poner(self, si):
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.CLAVE) as k:
            if si:
                winreg.SetValueEx(k, NOMBRE, 0, winreg.REG_SZ, subprocess.list2cmdline(_yo("--fondo")))
            elif self.activo():
                winreg.DeleteValue(k, NOMBRE)


def armar(carpeta, driver=None, almacen=None, notificar=None, **opciones):
    from .diario import Diario
    from .flujos import Flujos
    from .robot import Robot
    from .secretos import Secretos
    if driver is None:
        from .driver_windows import DriverWindows
        driver = DriverWindows()
    return Robot(carpeta, Config(carpeta), Flujos(os.path.join(carpeta, "flujos")), Secretos(carpeta, almacen), Diario(carpeta), driver,
                 notificar=notificar, **opciones)


def instalar_practica(robot):
    """La primera vez deja listo el flujo del programa de práctica, para probar sin configurar nada."""
    marca = os.path.join(robot.carpeta, "practica.listo")
    base = os.path.join(os.path.dirname(sys.executable), "practica")
    receta, programa = os.path.join(base, "practica.json"), os.path.join(base, "Practica.exe")
    if os.path.exists(marca) or not (os.path.exists(receta) and os.path.exists(programa)):
        return
    try:
        flujo = leer_json(receta, None)
        flujo["inicio"][0]["programa"] = programa
        if "practica" not in robot.flujos.nombres():
            robot.flujos.guardar("practica", flujo)
            robot.secretos.guardar("practica", "1234")
        open(marca, "w").close()
    except Exception:
        logging.exception("práctica")


def trabajar(carpeta, abrir, en_pausa):
    from .grabadora import Grabadora
    from .panel import Panel
    icono = [None]
    candado = _unico(carpeta, "trabajador.lock")
    if not candado:                             # quedó uno vivo de antes: dos a la vez se estorbarían
        logging.error("Ya hay un robot trabajando.")
        return 0

    def notificar(titulo, texto):
        try:
            icono[0].notify(str(texto)[:240], titulo[:60])
        except Exception:
            logging.info("aviso: %s — %s", titulo, texto)
    robot = armar(carpeta, notificar=notificar)
    instalar_practica(robot)
    if en_pausa:
        robot.pausar("El robot se cayó varias veces seguidas. Revisa el registro antes de iniciarlo.")
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)     # que el PC no se duerma ni apague la pantalla
    panel = Panel(carpeta, robot, Grabadora(robot.driver), InicioWindows())
    threading.Thread(target=panel.servir, daemon=True).start()
    hilo = threading.Thread(target=robot.correr, daemon=True)
    hilo.start()
    if abrir:
        webbrowser.open(panel.url)

    import pystray
    from PIL import Image

    def salir(i, _):
        robot.cerrar()
        hilo.join(15)
        i.stop()
    menu = pystray.Menu(pystray.MenuItem("Abrir panel", lambda i, _: webbrowser.open(panel.url), default=True),
                        pystray.MenuItem("Iniciar", lambda i, _: robot.iniciar(), enabled=lambda _: not robot.activo),
                        pystray.MenuItem("Pausar", lambda i, _: robot.pausar(), enabled=lambda _: robot.activo),
                        pystray.MenuItem("Detener ya", lambda i, _: robot.detener_ya()), pystray.Menu.SEPARATOR, pystray.MenuItem("Salir", salir))
    icono[0] = pystray.Icon(NOMBRE, Image.open(recurso("icono.png")), "Robot de tareas", menu)
    icono[0].run()
    return 0


def revisar(carpeta):
    robot = armar(carpeta)
    robot.driver.iniciar_hilo()
    print("Carpeta:", carpeta)
    print("Pantalla:", robot.driver.utilizable() or "lista")
    print("Ventanas:", len(robot.driver.ventanas()))
    robot.secretos.almacen.set_password(NOMBRE, "_prueba", "ñ1")
    assert robot.secretos.leer("_prueba") == "ñ1"
    robot.secretos.almacen.delete_password(NOMBRE, "_prueba")
    print("Contraseñas: listas")
    print("Cola:", robot.cola().contar())
    for m in ("openpyxl", "pynput.mouse", "pynput.keyboard", "pystray", "PIL.ImageGrab"):
        __import__(m)
    assert os.path.exists(recurso("panel.html")) and os.path.exists(recurso("icono.png"))
    print("Todo bien")
    return 0


def main():
    args = sys.argv[1:]
    carpeta = carpeta_datos()
    logs = os.path.join(carpeta, "registro")
    os.makedirs(logs, exist_ok=True)
    # Un archivo por proceso: en Windows dos procesos no pueden rotar el mismo.
    archivo = "robot.log" if "--trabajar" in args else "cuidador.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[
        logging.handlers.RotatingFileHandler(os.path.join(logs, archivo), maxBytes=2_000_000, backupCount=5, encoding="utf-8")])
    try:
        if "--revisar" in args:
            return revisar(carpeta)
        if "--trabajar" in args:
            return trabajar(carpeta, "--abrir" in args, "--en-pausa" in args)
        return cuidar(carpeta, "--fondo" in args)
    except Exception:
        logging.exception("arranque")
        if "--revisar" in args:
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
