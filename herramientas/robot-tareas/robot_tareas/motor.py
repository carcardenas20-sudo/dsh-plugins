"""Ejecuta un flujo paso a paso.

Cuatro ideas sostienen todo:
  1. Nunca se hace clic a ciegas: cada paso ESPERA a que el botón o campo exista y esté libre.
  2. Mientras espera, los vigilantes atienden los diálogos que salen a veces.
  3. Si sale un diálogo que nadie conoce, se detiene, lo describe y pide ayuda; no inventa.
  4. Justo antes del paso que GUARDA se deja constancia. Si algo falla después, la tarea no se
     repite sola, porque podría quedar hecha dos veces.
"""
import os
import re
import time
from datetime import datetime

from .driver_falso import coincide
from .errores import Detenido, ErrorTarea, NoSeToco, SaltarTarea
from .flujos import recorrer, tiene_confirma
from .plantilla import rellenar

_CAMBIAN_ALGO = {"clic", "escribir", "teclas", "seleccionar", "marcar"}


class Motor:
    def __init__(self, driver, flujo, secretos=None, vigilantes_globales=None, registro=None,
                 carpeta_capturas=".", tiempo=15, intervalo=0.3, seguir=None, latido=None,
                 al_confirmar=None, tiempo_maximo=600, asentar=1.0):
        self.driver = driver
        self.flujo = flujo
        self.secretos = secretos
        self.vigilantes = list(flujo.get("vigilantes", [])) + list(vigilantes_globales or [])
        self.registro = registro or (lambda texto: None)
        self.carpeta_capturas = carpeta_capturas
        self.tiempo = float(flujo.get("tiempo", tiempo))
        self.intervalo = intervalo
        self.seguir = seguir or (lambda: True)            # False = le dieron a Detener
        self.latido = latido or (lambda: None)            # avisa que sigue vivo
        self.al_confirmar = al_confirmar or (lambda: None)
        self.tiempo_maximo = float(flujo.get("tiempo_maximo", tiempo_maximo))
        self.asentar = float(flujo.get("asentar", asentar))
        self.comprometida = False
        self.datos = {}
        self.leidos = {}
        self._usos = {}
        self._conocidas = set()
        self._en_vigilante = False
        self._fin = None
        self._confirma_al_primero = not tiene_confirma(flujo) and not flujo.get("repetible")
        self._en_tarea = False
        # Ventanas que el flujo nombra: si son formularios, son parte del trabajo y no "diálogos nuevos".
        self._propias = [p.get("ventana") or (p.get("en") or {}).get("ventana")
                         for parte in ("inicio", "pasos", "recuperar") for p in recorrer(flujo.get(parte))]
        self._propias = [t for t in self._propias if t]

    # --- partes del flujo --------------------------------------------------------
    def preparar(self, datos=None):
        """Corre 'inicio' si el programa no está listo."""
        try:
            return self._preparar(datos)
        except ErrorTarea as e:
            raise self._verdadera_causa(e)

    def _verdadera_causa(self, e):
        """'No apareció el número' suele ser consecuencia: la causa es el diálogo que está en pantalla."""
        if e.atencion or e.codigo in ("regla", "flujo", "dialogo_repetido", "falta_dato", "falta_secreto", "sin_conexion", "perdida", "permisos", "no_abre"):
            return e
        return self._seguro(self._dialogo_nuevo) or e

    def _preparar(self, datos):
        self.datos = dict(datos or {})
        self.leidos = {}
        self._usos = {}
        self._fin = time.monotonic() + self.tiempo_maximo
        self._conocidas = {v["id"] for v in self.driver.ventanas() if v.get("dialogo")}
        listo = self.flujo.get("listo")
        if listo:
            e = self._esperar(lambda: self._libre(self._sel(listo)), 0)
            if e:
                return False
        if self.flujo.get("inicio"):
            self.registro("Preparando el programa…")
            self._pasos(self.flujo["inicio"])
        if listo and not self._esperar(lambda: self._libre(self._sel(listo)), self.tiempo):
            raise self._no_aparecio(f"El programa no quedó listo: no apareció {self._nombre(listo)}.", listo.get("ventana"))
        return True

    def ejecutar(self, datos):
        """Hace una tarea y devuelve lo que se leyó durante ella."""
        self.datos = dict(datos)
        self.leidos = {}
        self._usos = {}
        self.comprometida = False
        self._fin = time.monotonic() + self.tiempo_maximo
        self._en_tarea = True
        try:
            self._pasos(self.flujo["pasos"])
            self._revision_final()
        except ErrorTarea as e:
            raise self._verdadera_causa(e)
        finally:
            self._en_tarea = False
        return dict(self.leidos)

    def _revision_final(self):
        """El 'no se pudo guardar' suele salir un instante DESPUÉS del último clic. Se espera por él."""
        fin = time.monotonic() + self.asentar
        while True:
            self.revisar_vigilantes()
            nuevo = self._dialogo_nuevo()
            if nuevo:
                time.sleep(min(self.intervalo, 0.3))       # puede ser uno que se cierra solo
                self.revisar_vigilantes()
                nuevo = self._dialogo_nuevo()
                if nuevo:
                    raise nuevo
            if time.monotonic() >= fin:
                return
            time.sleep(self.intervalo)

    def recuperar(self):
        """Después de un error, deja el programa en la pantalla inicial. Nunca lanza."""
        self._fin = time.monotonic() + 120
        if self.comprometida:                    # puede estar guardando todavía: no se le cierra encima
            try:
                self._dormir(self.asentar * 3)
            except Detenido:
                return
        for p in self.flujo.get("recuperar", []):
            try:
                self._paso({"tiempo": 3, **p, "opcional": True, "confirma": False})
            except Detenido:
                return
            except Exception as e:
                self.registro(f"Al recuperar: {e}")

    def quedo_listo(self):
        """¿El programa volvió solo a su pantalla inicial? Entonces no hay nada que recuperar."""
        listo = self.flujo.get("listo")
        self._fin = None
        return bool(listo and self._esperar(lambda: self._libre(self._sel(listo)), self.asentar * 5))

    # --- pasos -------------------------------------------------------------------
    def _pasos(self, pasos):
        for p in pasos:
            self._paso(p)

    def _vivo(self):
        self.latido()
        if not self.seguir():
            raise Detenido("Detenido desde el panel.")
        if self._fin and time.monotonic() > self._fin:
            raise ErrorTarea("tiempo_maximo", f"La tarea pasó de {self.tiempo_maximo:.0f} segundos.")

    def _paso(self, p):
        self._vivo()
        intentos = 1 + int(p.get("reintentos", 0))
        for n in range(1, intentos + 1):
            antes = self.comprometida
            try:
                self.revisar_vigilantes()
                return getattr(self, "_a_" + p["accion"])(p)
            except ErrorTarea as e:
                recien_confirmo = p.get("confirma") and self.comprometida and not antes
                if e.atencion or n == intentos or recien_confirmo:
                    if p.get("opcional") and not e.atencion and not recien_confirmo and e.codigo in ("no_aparecio", "ambiguo", "validacion"):
                        self.registro(f"Paso opcional sin hacer: {e.mensaje}")
                        return None
                    raise
                self.registro(f"Reintento {n} de {intentos - 1}: {e.mensaje}")
                self._dormir(1)

    def _t(self, texto):
        return rellenar(texto, {**self.datos, **self.leidos}, self.secretos)

    def _titulo(self, texto):
        return texto if texto.startswith("re:") else self._t(texto)[0]       # en una expresión las llaves son otra cosa

    def _sel(self, sel):
        return {k: (self._t(v)[0] if isinstance(v, str) and k in ("nombre", "id", "ventana") and not v.startswith("re:") else v)
                for k, v in sel.items()}

    def _uno(self, sel):
        """El elemento, o None. Si hay varios iguales y no se dijo cuál, también None (y se recuerda)."""
        todos = self.driver.buscar_todos(sel)
        self._varios = 0
        if "indice" in sel:
            i = int(sel["indice"])
            return todos[i] if i < len(todos) else None
        if len(todos) > 1:
            libres = [e for e in todos if self.driver.disponible(e)]
            if len(libres) == 1:
                return libres[0]
            self._varios = len(todos)
            return None
        return todos[0] if todos else None

    def _libre(self, sel):
        e = self._uno(sel)
        return e if e and self.driver.disponible(e) else None

    def _hay(self, sel):
        return bool(self.driver.buscar_todos(sel))

    def _elemento(self, p, leer=False):
        sel = self._sel(p["en"])
        self._varios = 0
        e = self._esperar(lambda: self._uno(sel) if leer else self._libre(sel), float(p.get("tiempo", self.tiempo)))
        if not e:
            if self._varios:
                raise ErrorTarea("ambiguo", f"Hay {self._varios} elementos que coinciden con {self._nombre(sel)}. "
                                            "Precisa la ventana, el id o pon «indice».", reintentable=False)
            existe = self._seguro(lambda: self._hay(sel))
            raise self._no_aparecio(f"{self._nombre(sel)} está en pantalla pero bloqueado o desactivado." if existe
                                    else f"No apareció {self._nombre(sel)}.", sel.get("ventana"))
        return e, sel

    def _confirmar(self, p):
        """Deja constancia ANTES de tocar. Si no se puede dejar, no se toca."""
        if not self._en_tarea or self.comprometida:
            return
        if p.get("confirma") or (self._confirma_al_primero and p["accion"] in _CAMBIAN_ALGO):
            self.al_confirmar()
            self.comprometida = True

    def _a_abrir(self, p):
        ventana = p.get("ventana")
        if ventana and self._ventana(self._titulo(ventana)):
            self.registro("El programa ya estaba abierto.")
            return
        programa, _ = self._t(p["programa"])
        corto = re.split(r"[\\/]", programa)[-1]
        self.registro(f"Abriendo {corto}")
        try:
            self.driver.abrir(programa, self._t(p.get("argumentos", ""))[0])
        except (OSError, ValueError) as e:
            raise ErrorTarea("no_abre", f"No pude abrir {programa}: {e}", reintentable=False)
        if ventana:
            self._a_esperar_ventana({"ventana": ventana, "tiempo": p.get("tiempo", max(self.tiempo, 45))})

    def _a_esperar_ventana(self, p):
        titulo = self._titulo(p["ventana"])
        if not self._esperar(lambda: self._ventana(titulo), float(p.get("tiempo", self.tiempo))):
            raise self._no_aparecio(f"No apareció la ventana «{titulo}».")

    def _a_esperar(self, p):
        self._elemento(p, leer=True)

    def _a_esperar_que_desaparezca(self, p):
        sel = self._sel(p["en"])
        if not self._esperar(lambda: not self._hay(sel), float(p.get("tiempo", self.tiempo))):
            raise self._no_aparecio(f"{self._nombre(sel)} sigue en pantalla.", sel.get("ventana"))

    def _a_clic(self, p):
        e, sel = self._elemento(p)
        self.registro(f"Clic en {self._nombre(sel)}")
        self._hacer(p, sel, e, lambda x: self.driver.clic(x, doble=bool(p.get("doble")), modo=p.get("modo")), "dar clic en")

    def _a_escribir(self, p):
        texto, visible = self._t(p["texto"])
        e, sel = self._elemento(p)
        self.registro(f"Escribiendo «{visible}» en {self._nombre(sel)}")
        # Una contraseña no se puede volver a leer para comprobarla.
        verificar = p.get("verificar", "{secreto:" not in p["texto"])
        self._hacer(p, sel, e, lambda x: self.driver.escribir(x, texto, limpiar=p.get("limpiar", True), verificar=verificar,
                                                              modo=p.get("modo")), "escribir en")

    def _a_seleccionar(self, p):
        opcion, visible = self._t(p["opcion"])
        e, sel = self._elemento(p)
        self.registro(f"Eligiendo «{visible}» en {self._nombre(sel)}")
        self._hacer(p, sel, e, lambda x: self.driver.seleccionar(x, opcion), "elegir en")

    def _a_marcar(self, p):
        e, sel = self._elemento(p)
        valor = p.get("valor", True)
        if isinstance(valor, str):
            valor = self._t(valor)[0].strip().lower() in ("si", "sí", "true", "1", "x", "verdadero")
        self.registro(f"{'Marcando' if valor else 'Desmarcando'} {self._nombre(sel)}")
        self._hacer(p, sel, e, lambda x: self.driver.marcar(x, valor), "marcar")

    def _a_teclas(self, p):
        if p.get("en"):
            e, sel = self._elemento(p)
        else:
            e, sel = None, None
            if p.get("ventana"):
                self._a_esperar_ventana(p)
        ventana = self._ventana(self._titulo(p["ventana"]))["id"] if p.get("ventana") and not e else None
        self.registro(f"Teclas {p['teclas']}")
        self._hacer(p, sel, e, lambda x: self.driver.teclas(p["teclas"], x, ventana), "enviar teclas a")

    def _a_leer(self, p):
        e, sel = self._elemento(p, leer=True)
        valor = ""

        def leer():
            nonlocal valor
            valor = (self.driver.leer(e) or "").strip()
            return valor
        # Muchos programas pintan el número un momento después de guardar.
        self._esperar(leer, float(p.get("tiempo_valor", 5)))
        self.leidos[p["guardar"]] = valor
        self.registro(f"Leído {p['guardar']} = «{valor}»")

    def _a_guardar(self, p):
        self.leidos[p["guardar"]] = self._t(p["valor"])[0]

    def _cumple(self, p, exacto):
        valor = self._t(p["valor"])[0].strip()
        if "igual" in p:
            return valor == self._t(p["igual"])[0].strip()
        if "patron" in p:
            return (re.fullmatch if exacto else re.search)(p["patron"], valor) is not None
        return bool(valor)

    def _a_validar(self, p):
        if not self._cumple(p, exacto=True):
            raise ErrorTarea("validacion", self._t(p["mensaje"])[1] if p.get("mensaje")
                             else f"El valor «{self._t(p['valor'])[1]}» no pasó la revisión.",
                             reintentable=bool(p.get("reintentable", False)))

    def _a_si(self, p):
        if "existe" in p:
            sel = self._sel(p["existe"])
            si = bool(self._esperar(lambda: self._hay(sel), float(p.get("tiempo", 0))))
        else:
            si = self._cumple(p, exacto=False)
        self._pasos(p.get("entonces" if si else "sino", []))

    def _a_repetir_hasta(self, p):
        sel = self._sel(p["existe"])
        maximo = int(p.get("maximo", 20))
        for _ in range(maximo):
            if self._seguro(lambda: self._hay(sel)):
                return
            self._pasos(p["pasos"])
        if not self._esperar(lambda: self._hay(sel), 1):
            raise self._no_aparecio(f"Repetí {maximo} veces y no apareció {self._nombre(sel)}.", sel.get("ventana"))

    def _a_pausa(self, p):
        self._dormir(float(p["segundos"]))

    def _a_cerrar_ventana(self, p):
        v = self._ventana(self._titulo(p["ventana"]))
        if v:
            self.driver.cerrar(v["id"])
            self._dormir(0.3)

    def _a_cerrar_programa(self, p):
        self.registro(f"Cerrando {p['proceso']}")
        self.driver.matar(p["proceso"])
        self._dormir(1)

    def _a_captura(self, p):
        self.capturar(p.get("nombre", "paso"))

    def _a_saltar(self, p):
        raise SaltarTarea(self._t(p["motivo"])[1])

    def _a_fallar(self, p):
        raise ErrorTarea("flujo", self._t(p["mensaje"])[1], reintentable=bool(p.get("reintentable", False)))

    def _hacer(self, p, sel, e, accion, que):
        """Un clic puede fallar porque justo salió un diálogo encima: se atiende y se repite una vez.
        El paso que guarda NO se repite: no hay forma de saber si el primer clic alcanzó a entrar."""
        que = f"{que} {self._nombre(sel)}" if sel else que + " la ventana"
        antes = self.comprometida
        self._confirmar(p)
        try:
            return accion(e)
        except (ErrorTarea, SaltarTarea, Detenido):
            raise
        except NoSeToco as err:
            motivo = str(err)                  # seguro que no pasó nada: repetir no tiene riesgo
            self.comprometida = antes
        except Exception as err:
            suma = p["accion"] == "teclas" or (p["accion"] == "escribir" and not p.get("limpiar", True))
            if p.get("confirma") or suma:       # repetir teclas las pondría dos veces
                raise self._no_aparecio(f"Algo falló al {que}: {type(err).__name__}: {err}", (sel or {}).get("ventana"))
            motivo = f"{type(err).__name__}: {err}"
        self.registro(f"No pude {que} ({motivo[:160]}); reviso diálogos y repito.")
        self._dormir(0.7)
        self.revisar_vigilantes()
        try:
            if sel:
                e, _ = self._elemento(p)
            self._confirmar(p)
            return accion(e)
        except (ErrorTarea, SaltarTarea, Detenido):
            raise
        except NoSeToco as err:
            self.comprometida = antes
            raise self._no_aparecio(f"No pude {que}: {err}", (sel or {}).get("ventana"))
        except Exception as err:
            raise self._no_aparecio(f"No pude {que}: {err}", (sel or {}).get("ventana"))

    # --- vigilantes ----------------------------------------------------------------
    def revisar_vigilantes(self):
        """Atiende los diálogos conocidos que estén en pantalla. Uno puede abrir otro, por eso da varias vueltas."""
        if self._en_vigilante or not self.vigilantes:
            return
        self._en_vigilante = True
        try:
            for _ in range(5):
                if not self._una_ronda():
                    return
        finally:
            self._en_vigilante = False

    def _una_ronda(self):
        for v in self.driver.ventanas():
            detalle = None
            for i, regla in enumerate(self.vigilantes):
                if regla.get("existe") or regla["accion"] == "ignorar" or not coincide(regla.get("ventana"), v["titulo"]):
                    continue
                if regla.get("contiene"):
                    detalle = detalle or self._detalle(v)
                    if not coincide(regla["contiene"], "\n".join([detalle["titulo"]] + detalle["textos"])):
                        continue
                if self._aplicar(i, regla, v):
                    return True
        for i, regla in enumerate(self.vigilantes):          # avisos que salen DENTRO de la ventana
            if regla.get("existe") and self._seguro(lambda: self._hay(regla["existe"])):
                v = self._ventana(regla["existe"].get("ventana") or "") or {"id": None, "titulo": ""}
                if self._aplicar(i, regla, v):
                    return True
        return False

    def _aplicar(self, i, regla, v):
        accion = regla["accion"]
        nombre = regla.get("nombre") or v["titulo"] or regla.get("contiene") or "aviso"
        if self._usos.get(i, 0) >= int(regla.get("maximo", 10)):
            raise ErrorTarea("dialogo_repetido", f"El diálogo «{nombre}» sale una y otra vez.", detalle=self._detalle(v))
        if accion == "clic" and not self.driver.pulsar_boton(v["id"], regla["boton"]):
            return False                                     # se parece, pero no tiene ese botón: no es este
        self._usos[i] = self._usos.get(i, 0) + 1
        self.registro(f"Vigilante: «{nombre}» → {accion} {regla.get('boton') or regla.get('teclas') or ''}".rstrip())
        if accion == "teclas":
            self.driver.teclas(regla["teclas"], None, v["id"])
        elif accion == "cerrar":
            self.driver.cerrar(v["id"])
        elif accion in ("saltar_tarea", "fallar", "reintentar_tarea"):
            texto = regla.get("motivo") or f"Salió «{nombre}» {' '.join(self._detalle(v)['textos'])[:160]}".strip()
            # Antes de irse, cierra el diálogo para que no estorbe a la siguiente tarea.
            if not (regla.get("boton") and self.driver.pulsar_boton(v["id"], regla["boton"])) and v.get("dialogo"):
                self.driver.cerrar(v["id"])
            if accion == "saltar_tarea":
                raise SaltarTarea(texto)
            if accion == "reintentar_tarea" and regla.get("no_guardo"):
                self.comprometida = False                    # quien escribió la regla asegura que no quedó guardado
            raise ErrorTarea("regla", texto, reintentable=accion == "reintentar_tarea")
        time.sleep(min(self.intervalo, 0.3))
        return True

    def _dialogo_nuevo(self, ventana=None):
        """Si hay en pantalla un diálogo que nadie esperaba, devuelve el error que lo describe."""
        ventanas = self.driver.ventanas()
        # Los procesos con los que trabaja el flujo: sus diálogos importan aunque ya estuvieran abiertos.
        propias = self._propias + ([ventana] if ventana else [])
        pids = {v["pid"] for v in ventanas if any(coincide(t, v["titulo"]) for t in propias)}
        for v in ventanas:
            if not v.get("dialogo") or (v["id"] in self._conocidas and v["pid"] not in pids):
                continue
            if any(r["accion"] == "ignorar" and coincide(r.get("ventana"), v["titulo"]) for r in self.vigilantes):
                continue
            d = self._detalle(v)
            if d.get("campos") and any(coincide(t, v["titulo"]) for t in propias):
                continue                                     # es un formulario del propio flujo (Guardar como…)
            return ErrorTarea("dialogo_desconocido", f"Salió un diálogo que no conozco: «{v['titulo']}» {' '.join(d['textos'])[:200]}".strip(),
                              reintentable=False, atencion=True, detalle=d)
        return None

    def _no_aparecio(self, mensaje, ventana=None):
        """Arma el error de un paso que no se pudo hacer. Si hay un diálogo nuevo en pantalla, ese es el culpable."""
        return self._seguro(lambda: self._dialogo_nuevo(ventana)) or ErrorTarea("no_aparecio", mensaje)

    def _detalle(self, v):
        d = self._seguro(lambda: self.driver.detalle(v["id"])) if v.get("id") else None
        return d or {"titulo": v["titulo"], "textos": [], "botones": [], "campos": 0}

    # --- utilidades ------------------------------------------------------------------
    @staticmethod
    def _seguro(f):
        """Mirar la pantalla puede fallar si una ventana se cierra justo en ese momento."""
        try:
            return f()
        except (ErrorTarea, SaltarTarea, Detenido):
            raise
        except Exception:
            return None

    def _ventana(self, titulo):
        return next((v for v in self.driver.ventanas() if v["titulo"] and coincide(titulo, v["titulo"])), None)

    def _esperar(self, condicion, tiempo):
        fin = time.monotonic() + tiempo
        while True:
            self._vivo()
            self.revisar_vigilantes()
            r = self._seguro(condicion)
            if r:
                return r
            if time.monotonic() >= fin:
                return None
            time.sleep(self.intervalo)

    def _dormir(self, segundos):
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            self._vivo()
            time.sleep(min(0.2, max(0.0, fin - time.monotonic())))

    def capturar(self, nombre):
        os.makedirs(self.carpeta_capturas, exist_ok=True)
        limpio = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(nombre))[:60]
        archivo = f"{datetime.now():%Y%m%d-%H%M%S-%f}-{limpio}.png"
        try:
            self.driver.captura(os.path.join(self.carpeta_capturas, archivo))
            return archivo
        except Exception as e:
            self.registro(f"No pude tomar la captura: {e}")
            return None

    @staticmethod
    def _nombre(sel):
        n = sel.get("nombre") or sel.get("id") or sel.get("clase") or sel.get("tipo")
        return f"«{n}»" + (f" en «{sel['ventana']}»" if sel.get("ventana") else "")

