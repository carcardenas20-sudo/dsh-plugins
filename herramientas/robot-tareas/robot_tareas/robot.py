"""El que manda: pide tareas, las hace una por una, avisa cómo quedaron y sabe cuándo parar."""
import glob
import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime

from .colas import crear
from .config import escribir_json, leer_json, minutos
from .errores import Detenido, ErrorFlujo, ErrorTarea, SaltarTarea, SinConexion
from .motor import Motor
from .secretos import SoloFlujos

SIN_PULSO = 240          # segundos sin señales del motor antes de reiniciar todo
SALIDA_COLGADO = 75


class Robot:
    def __init__(self, carpeta, config, flujos, secretos, diario, driver, notificar=None, crear_cola=crear,
                 opciones_motor=None, reiniciar=None, ahora=datetime.now):
        self.carpeta, self.config, self.flujos, self.secretos, self.diario, self.driver = carpeta, config, flujos, secretos, diario, driver
        self.notificar = notificar or (lambda titulo, texto: None)
        self._crear_cola, self._cola, self._cola_de = crear_cola, None, None
        self.opciones_motor = opciones_motor or {}
        self._reiniciar = reiniciar or (lambda: os._exit(SALIDA_COLGADO))
        self._ahora = ahora
        self.capturas = os.path.join(carpeta, "capturas")
        self.fallas = os.path.join(carpeta, "fallas")
        os.makedirs(self.capturas, exist_ok=True)
        os.makedirs(self.fallas, exist_ok=True)
        self._ruta_estado = os.path.join(carpeta, "estado.json")
        guardado = leer_json(self._ruta_estado, {})
        self.activo = bool(guardado.get("activo"))
        self._programadas = guardado.get("programadas", {})
        self.situacion, self.motivo = "pausado", guardado.get("motivo", "")
        self.actual = None
        self.ayuda = None                 # diálogo desconocido esperando que alguien le enseñe
        self.racha = 0
        self.lineas = deque(maxlen=500)
        self._n_linea = 0
        self._de_tarea = None
        self._abortar = threading.Event()
        self._despertar = threading.Event()
        self._cerrar = threading.Event()
        self._ordenes = deque()
        self._pulso = None                # solo tiene hora mientras el motor trabaja
        self._limpieza = 0
        self.robot = os.environ.get("COMPUTERNAME") or "robot"
        self._recordar_interrumpidas()

    # --- lo que usa el panel (desde otro hilo) ------------------------------------------
    def iniciar(self):
        self._abortar.clear()
        self.racha = 0
        self.activo, self.motivo = True, ""
        self._guardar_estado()
        self._despertar.set()

    def pausar(self, motivo=""):
        """Termina la tarea en curso y no toma más."""
        self.activo, self.motivo = False, motivo
        self._guardar_estado()
        self._despertar.set()

    def detener_ya(self):
        self.pausar("Detenido a mano.")
        self._abortar.set()

    def ordenar(self, nombre, *args):
        """Lo que toca la pantalla se hace en el hilo del robot, nunca en el del panel."""
        orden = {"nombre": nombre, "args": args, "listo": threading.Event(), "error": None, "valor": None}
        self._ordenes.append(orden)
        self._despertar.set()
        return orden

    def cola(self):
        clave = (self.config["cola"], str(self.config["supabase"]), str(self.config["sheets"]))
        if self._cola is None or self._cola_de != clave:
            self._cola = self._crear_cola(self.config, self.secretos, self.carpeta)
            self._cola_de = clave
        return self._cola

    def olvidar_cola(self):
        self._cola = None

    def resumen(self):
        return {"activo": self.activo, "situacion": self.situacion, "motivo": self.motivo, "actual": self.actual, "ayuda": self.ayuda,
                "lineas": list(self.lineas)[-200:], "por_avisar": len(self.diario.en("por_avisar"))}

    # --- ciclo -----------------------------------------------------------------------------
    def correr(self):
        self.driver.iniciar_hilo()
        for f in (self._vigia, self._latidos):
            threading.Thread(target=f, daemon=True).start()
        while not self._cerrar.is_set():
            try:
                espera = self.vuelta()
            except Exception as e:
                logging.exception("vuelta")
                self.decir(f"Error interno: {type(e).__name__}: {e}")
                espera = 10
            self._despertar.wait(espera)
            self._despertar.clear()

    def cerrar(self):
        self._cerrar.set()
        self._abortar.set()
        self._despertar.set()

    def vuelta(self):
        """Una pasada. Devuelve cuántos segundos esperar antes de la próxima."""
        while self._ordenes:
            self._cumplir(self._ordenes.popleft())
        self._limpiar_viejos()
        try:
            self._avisar_pendientes()                      # siempre, aunque esté en pausa
            if self.ayuda:
                return self._quedar("esperando_ayuda", 2)
            if not self.activo:
                return self._quedar("pausado", 2)
            self._programar()
            if not self.en_horario():
                return self._quedar("fuera_de_horario", 15)
            bloqueo = self.driver.utilizable()
            if bloqueo:
                self.motivo = bloqueo
                return self._quedar("pantalla_bloqueada", 5)
            nombres = self.flujos.nombres()
            pidiendo = self.diario.en("pidiendo")
            pase = pidiendo[0]["pase"] if pidiendo else str(uuid.uuid4())
            self.diario.anotar(pase, "pidiendo")
            t = self.cola().tomar(self.robot, nombres, pase)
            if not t:
                self.diario.borrar(pase)
                return self._quedar("esperando", self.config["cada_segundos"])
            self.diario.anotar(pase, "tomada", t["id"])
            self.motivo = ""
            self._hacer(t, pase)
            return 0
        except SinConexion as e:
            if self.situacion != "sin_conexion":
                self.decir(str(e))
            self.motivo = str(e)
            return self._quedar("sin_conexion", 20)

    def _quedar(self, situacion, espera):
        self.situacion = situacion
        return espera

    def en_horario(self):
        h = self.config["horario"]
        if not h:
            return True
        a = self._ahora()
        m, desde, hasta, dia = a.hour * 60 + a.minute, minutos(h["desde"]), minutos(h["hasta"]), a.weekday()
        if desde <= hasta:
            return dia in h["dias"] and desde <= m < hasta
        # Turno de noche (22:00 a 06:00): la madrugada pertenece al día anterior.
        return (m >= desde and dia in h["dias"]) or (m < hasta and (dia - 1) % 7 in h["dias"])

    # --- una tarea ----------------------------------------------------------------------------
    def _hacer(self, t, pase):
        self.situacion = "trabajando"
        self.actual = {"id": t["id"], "flujo": t["flujo"], "datos": t["datos"], "pase": pase, "desde": time.time()}
        self._de_tarea = []
        self.decir(f"▶ {t['flujo']} — {_corto(t['datos'])}" + (f" (intento {t['intentos']})" if t["intentos"] > 1 else ""))
        estado, resultado, error, codigo, detalle, captura, motor, en_inicio = "hecha", None, None, None, None, None, None, False
        try:
            motor = self._motor(self.flujos.leer(t["flujo"]), lambda: self._confirmar(t, pase))
            en_inicio = True
            motor.preparar(t["datos"])
            en_inicio = False
            resultado = motor.ejecutar(t["datos"])
        except SaltarTarea as e:
            estado, error, codigo = "saltada", str(e), "regla"
        except ErrorFlujo as e:
            estado, error, codigo = "atencion", str(e), "flujo_malo"
        except Detenido as e:
            estado, error, codigo = ("atencion" if motor and motor.comprometida else "reintentar"), str(e), "detenida"
        except Exception as e:
            if not isinstance(e, ErrorTarea):
                logging.exception("tarea")
                e = ErrorTarea("interno", f"{type(e).__name__}: {e}")
            error, codigo, detalle = e.mensaje, e.codigo, e.detalle
            comprometida = bool(motor and motor.comprometida)
            if e.atencion or (comprometida and (e.reintentable or codigo not in ("regla", "flujo"))):
                estado = "atencion"
            else:
                estado = "reintentar" if e.reintentable else "error"
            if comprometida and codigo not in ("regla", "flujo"):
                error += " — Pasó después de guardar: revisa si quedó hecha."
            captura = motor.capturar(t["flujo"]) if motor else None
        finally:
            self._pulso = None
        if resultado is None and motor and motor.leidos:
            resultado = dict(motor.leidos)                 # lo que alcanzó a leer ayuda a revisar
        comprometida = bool(motor and motor.comprometida)

        # Primero al disco, después a la cola: si se cae la red, el resultado no se pierde.
        self.diario.anotar(pase, "por_avisar", t["id"], {"estado": estado, "resultado": resultado, "error": error, "codigo": codigo})
        self.decir({"hecha": "✔ Hecha", "saltada": "↷ Saltada", "atencion": "✋ Necesita atención", "error": "✖ Error",
                    "reintentar": "↻ Falló, se reintentará"}[estado] + (f": {error}" if error else ""))
        if estado in ("atencion", "error", "reintentar"):
            self._guardar_falla(t, estado, error, codigo, detalle, captura, comprometida)
        self.actual, self._de_tarea = None, None

        if estado == "hecha":
            self.racha = 0
        elif codigo == "dialogo_desconocido" and self.config["ante_desconocido"] == "parar":
            self.ayuda = {"tarea": t["id"], "flujo": t["flujo"], "datos": t["datos"], "error": error, "detalle": detalle, "captura": captura,
                          "comprometida": comprometida}
            self.notificar("El robot necesita ayuda", error)
        elif estado != "saltada" and codigo != "detenida":
            if motor:
                self._abortar.clear()
                self._pulso = time.monotonic()
                try:
                    motor.recuperar()
                finally:
                    self._pulso = None
            self.racha += 1
            # Si falla al entrar al programa se frena antes: repetir una clave mala puede bloquear el usuario.
            if self.racha >= (min(2, self.config["fallos_seguidos"]) if en_inicio else self.config["fallos_seguidos"]):
                self.pausar(f"Freno automático: {self.racha} fallas seguidas. Última: {error}")
                self.decir("■ " + self.motivo)
                self.notificar("El robot se detuvo", self.motivo)
        self._avisar_pendientes()

    def _motor(self, flujo, al_confirmar):
        self._pulso = time.monotonic()
        return Motor(self.driver, flujo, SoloFlujos(self.secretos), self.config["vigilantes"], registro=self.decir,
                     carpeta_capturas=self.capturas, seguir=lambda: not self._abortar.is_set(), latido=self._latir,
                     al_confirmar=al_confirmar, **{"tiempo_maximo": self.config["tiempo_maximo"], **self.opciones_motor})

    def _latir(self):
        self._pulso = time.monotonic()

    def _confirmar(self, t, pase):
        self.diario.anotar(pase, "comprometida", t["id"])
        try:
            mia = self.cola().comprometer(t["id"], pase)
        except SinConexion as e:
            self.diario.anotar(pase, "tomada", t["id"])
            raise ErrorTarea("sin_conexion", f"No guardé porque no pude dejar constancia. {e}")
        self._latir()
        if not mia:
            self.diario.anotar(pase, "tomada", t["id"])
            raise ErrorTarea("perdida", "La tarea ya no es de este robot; no guardé nada.")

    def _recordar_interrumpidas(self):
        """Al arrancar: lo que quedó a medias en el diario es porque el robot se cerró de golpe."""
        for d in self.diario.en("tomada", "comprometida"):
            hecho = d["etapa"] == "comprometida"
            self.diario.anotar(d["pase"], "por_avisar", d["id"], {
                "estado": "atencion" if hecho else "reintentar", "resultado": None, "codigo": "interrumpida",
                "error": "El robot se cerró justo al guardar. Revisa si quedó hecha." if hecho else "El robot se cerró a mitad."})

    def _avisar_pendientes(self):
        for d in self.diario.en("por_avisar"):
            a = d["aviso"]
            self.cola().terminar(d["id"], d["pase"], a["estado"], a["resultado"], a["error"], a["codigo"])
            self.diario.borrar(d["pase"])

    # --- programaciones ------------------------------------------------------------------------
    def _programar(self):
        a = self._ahora()
        for p in self.config["programaciones"]:
            if p.get("apagada") or (p.get("dias") and a.weekday() not in p["dias"]):
                continue
            if p.get("hora"):
                m = minutos(p["hora"])
                toca = a.replace(hour=m // 60, minute=m % 60, second=0, microsecond=0)
                if a < toca or toca.timestamp() < float(p.get("creada", 0)):
                    continue
                turno = f"{toca:%Y-%m-%d %H:%M}"
            else:
                turno = str(int(a.timestamp() // (p["cada_minutos"] * 60)))
            if self._programadas.get(p["id"]) == turno:
                continue
            # La clave hace que, aunque se repita, quede una sola tarea por turno.
            if self.cola().agregar([{"flujo": p["flujo"], "datos": p.get("datos") or {}, "clave": f"prog:{p['id']}:{turno}"}]):
                self.decir(f"⏰ Tarea programada: {p['flujo']}")
            self._programadas[p["id"]] = turno
            self._guardar_estado()

    # --- órdenes del panel que tocan la pantalla ---------------------------------------------------
    def _cumplir(self, o):
        try:
            o["valor"] = getattr(self, "_o_" + o["nombre"])(*o["args"])
        except (ErrorTarea, SaltarTarea, Detenido, ErrorFlujo, SinConexion, ValueError) as e:
            o["error"] = str(e)
        except Exception as e:
            logging.exception("orden")
            o["error"] = f"{type(e).__name__}: {e}"
        finally:
            self._pulso = None
            o["listo"].set()

    def _o_ensenar(self, regla, general, despues):
        """Aprende un diálogo, lo atiende ahora y sigue. 'despues' dice qué hacer con la tarea que se quedó ahí."""
        ayuda = self.ayuda
        if not ayuda:
            raise ValueError("Ya no hay ningún diálogo esperando.")
        if regla:
            from .flujos import validar_vigilantes
            validar_vigilantes([regla])
            if general:
                self.config.cambiar({"vigilantes": self.config["vigilantes"] + [regla]})
            else:
                self.flujos.agregar_vigilante(ayuda["flujo"], regla)
            self.decir(f"Aprendí: «{regla.get('ventana') or regla.get('contiene')}» → {regla['accion']} {regla.get('boton', '')}".rstrip())
        if despues in ("reintentar", "hecha", "descartar"):
            self.cola().cambiar(ayuda["tarea"], despues)
        self.ayuda = None
        self._abortar.clear()
        try:
            m = self._motor(self.flujos.leer(ayuda["flujo"]), lambda: None)
            m.comprometida = ayuda["comprometida"]
            try:
                m.revisar_vigilantes()
            except (ErrorTarea, SaltarTarea):
                pass                                      # la regla nueva decía saltar o fallar: aquí solo se cierra el diálogo
            if not m.quedo_listo():
                m.recuperar()
        finally:
            self._pulso = None

    def _o_probar(self, nombre, datos):
        """Corre un flujo una vez, sin cola. Es de verdad: si el flujo guarda, guarda."""
        self._abortar.clear()
        self.situacion = "trabajando"
        self.decir(f"▶ Prueba de {nombre}")
        m = self._motor(self.flujos.leer(nombre), lambda: None)
        try:
            m.preparar(datos)
            r = m.ejecutar(datos)
            self.decir("✔ La prueba terminó bien")
            return {"leidos": r}
        except (ErrorTarea, SaltarTarea) as e:
            self.decir(f"✖ La prueba falló: {e}")
            return {"error": str(e), "detalle": getattr(e, "detalle", None), "captura": m.capturar("prueba")}

    # --- hilos de cuidado -----------------------------------------------------------------------------
    def _vigia(self):
        """Un programa colgado puede dejar pegada una llamada a Windows para siempre. No se puede cancelar:
        se reinicia el robot, y el diario dice en qué iba."""
        while not self._cerrar.wait(5):
            p = self._pulso
            if p and time.monotonic() - p > SIN_PULSO:
                logging.error("El motor no responde hace %s s; reinicio.", SIN_PULSO)
                self._reiniciar()
                return

    def _latidos(self):
        while not self._cerrar.wait(60):
            a = self.actual
            if a:
                try:
                    self.cola().latido(a["id"], a["pase"])
                except Exception as e:
                    logging.warning("latido: %s", e)

    # --- registro ------------------------------------------------------------------------------------------
    def decir(self, texto):
        self._n_linea += 1
        linea = {"n": self._n_linea, "hora": f"{datetime.now():%H:%M:%S}", "texto": str(texto)[:600]}
        self.lineas.append(linea)
        if self._de_tarea is not None:
            self._de_tarea.append(f"{linea['hora']} {linea['texto']}")
        logging.info(linea["texto"])

    def _guardar_falla(self, t, estado, error, codigo, detalle, captura, comprometida):
        escribir_json(os.path.join(self.fallas, _limpio(t["id"]) + ".json"), {
            "tarea": t["id"], "flujo": t["flujo"], "datos": t["datos"], "estado": estado, "error": error, "codigo": codigo, "detalle": detalle,
            "captura": captura, "comprometida": comprometida, "registro": (self._de_tarea or [])[-80:], "cuando": f"{datetime.now():%Y-%m-%d %H:%M:%S}"})

    def falla(self, id):
        return leer_json(os.path.join(self.fallas, _limpio(id) + ".json"), None)

    def _guardar_estado(self):
        escribir_json(self._ruta_estado, {"activo": self.activo, "motivo": self.motivo, "programadas": self._programadas})

    def _limpiar_viejos(self):
        if time.time() - self._limpieza < 6 * 3600:
            return
        self._limpieza = time.time()
        limite = time.time() - self.config["capturas_dias"] * 86400
        for f in glob.glob(os.path.join(self.capturas, "*.png")) + glob.glob(os.path.join(self.fallas, "*.json")):
            try:
                if os.path.getmtime(f) < limite:
                    os.remove(f)
            except OSError:
                pass


def regla_sugerida(detalle, boton=None):
    """Arma la regla para un diálogo. Usa el pedazo de texto que no cambia (sin números) para reconocerlo la próxima vez."""
    titulo = (detalle.get("titulo") or "").strip()
    pedazos = [p.strip(" .:;,¿?¡!") for t in detalle.get("textos", []) for p in re.split(r"[\d\n\r\"«»']+", t)]
    pedazo = max(pedazos, key=len, default="")[:80]
    r = {"nombre": titulo or pedazo[:40]}
    if titulo:
        r["ventana"] = "re:^" + re.escape(titulo) + "$" if not re.search(r"\d", titulo) else re.split(r"\d", titulo)[0].strip() or titulo
    if len(pedazo) >= 4:
        r["contiene"] = pedazo
    return {**r, "accion": "clic", "boton": boton or (detalle.get("botones") or [""])[0]}


def _limpio(id):
    return re.sub(r"[^A-Za-z0-9\-]", "_", str(id))[:80]


def _corto(datos):
    t = ", ".join(f"{k}: {v}" for k, v in list(datos.items())[:4])
    return t[:160] or "sin datos"
