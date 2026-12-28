"""El panel: una página que solo se abre en este PC (127.0.0.1) y con su clave en la dirección."""
import base64
import json
import logging
import mimetypes
import os
import re
import secrets
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .config import escribir_json, leer_json, recurso
from .errores import ErrorFlujo, SinConexion
from .flujos import avisos
from .importar import a_tareas, leer_filas
from .robot import regla_sugerida
from .secretos import INTERNOS

PUERTO = 47900
MAXIMO = 25 * 1024 * 1024


class Panel:
    def __init__(self, carpeta, robot, grabadora=None, inicio_windows=None, puerto=PUERTO):
        self.robot, self.grabadora, self.inicio_windows, self.carpeta = robot, grabadora, inicio_windows, carpeta
        ruta = os.path.join(carpeta, "panel.json")
        self.token = leer_json(ruta, {}).get("token") or secrets.token_urlsafe(24)
        self.prueba = None
        self._conteo = (0, None)
        panel = self

        class M(_Manejador):
            pass
        M.panel = panel
        for p in [puerto, *range(puerto + 1, puerto + 10), 0]:
            try:
                self.http = _Servidor(("127.0.0.1", p), M)
                break
            except OSError:
                continue
        self.puerto = self.http.server_port
        self.url = f"http://127.0.0.1:{self.puerto}/r/{self.token}/"
        escribir_json(ruta, {"token": self.token, "url": self.url})

    def servir(self):
        self.http.serve_forever()

    # --- lecturas ----------------------------------------------------------------------------
    def g_estado(self, q):
        r = self.robot
        d = r.resumen()
        if d["ayuda"]:
            d["ayuda"] = {**d["ayuda"], "sugerida": regla_sugerida(d["ayuda"]["detalle"] or {})}
        # Con Supabase o Sheets no se pregunta el conteo a cada segundo.
        if time.time() - self._conteo[0] > (1 if r.config["cola"] == "local" else 10):
            try:
                self._conteo = (time.time(), r.cola().contar())
            except SinConexion as e:
                self._conteo = (time.time(), {"sin_conexion": str(e)})
        p = self.prueba
        d.update(conteo=self._conteo[1], cola=r.config["cola"], version=__version__, grabando=bool(self.grabadora and self.grabadora.activa),
                 prueba=None if not p else {"lista": p["listo"].is_set(), "error": p["error"], "valor": p["valor"]})
        return d

    def g_tareas(self, q):
        return self.robot.cola().listar(q.get("estado") or None, q.get("buscar") or None, min(int(q.get("limite", 200)), 1000))

    def g_falla(self, q):
        return self.robot.falla(q["id"])

    def g_flujos(self, q):
        lista = []
        for n in self.robot.flujos.nombres():
            try:
                f = self.robot.flujos.leer(n)
                lista.append({"nombre": n, "campos": self.robot.flujos.campos(n), "pasos": len(f["pasos"]), "avisos": avisos(f)})
            except ErrorFlujo as e:
                lista.append({"nombre": n, "campos": [], "error": str(e)})
        return lista

    def g_flujo(self, q):
        t = self.robot.flujos.leer_texto(q["nombre"])
        try:
            return {"flujo": json.loads(t), "texto": t}
        except json.JSONDecodeError:
            return {"flujo": None, "texto": t}

    def g_config(self, q):
        s = self.robot.secretos
        return {**self.robot.config.valores, "secretos": s.nombres(), "guardados": [n for n in INTERNOS if s.leer(n)],
                "inicio_windows": self.inicio_windows.activo() if self.inicio_windows else None, "carpeta": self.carpeta}

    # --- cambios --------------------------------------------------------------------------------
    def p_robot(self, d):
        {"iniciar": self.robot.iniciar, "pausar": self.robot.pausar, "detener": self.robot.detener_ya}[d["que"]]()

    def p_agregar(self, d):
        flujo = d["flujo"]
        datos = {str(k): str(v) for k, v in (d.get("datos") or {}).items() if str(v) != ""}
        faltan = [c for c in self.robot.flujos.campos(flujo) if c not in datos]
        if faltan:
            raise ValueError("Falta: " + ", ".join(faltan))
        # 'envio' viene del navegador: un doble clic en Agregar no crea dos.
        n = self.robot.cola().agregar([{"flujo": flujo, "datos": datos, "prioridad": int(d.get("prioridad") or 0),
                                        "clave": f"{flujo}:{d['clave']}" if d.get("clave") else f"panel:{d.get('envio') or uuid.uuid4()}"}])
        self._cambio()
        return n

    def p_importar(self, d):
        contenido = base64.b64decode(d["contenido"])
        if d.get("mirar"):
            titulos, filas = leer_filas(d["archivo"], contenido)
            return {"titulos": titulos, "filas": filas[:5], "total": len(filas)}
        tareas = a_tareas(d["archivo"], contenido, d.get("flujo"), self._campos, d.get("columna_clave") or None, d.get("envio") if d.get("otra_vez") else None)
        n = self.robot.cola().agregar(tareas)
        self._cambio()
        return {"nuevas": n, "repetidas": len(tareas) - n}

    def _campos(self, flujo):
        return self.robot.flujos.campos(flujo)

    def p_tarea(self, d):
        ok = self.robot.cola().cambiar(d["id"], d["que"])
        self._cambio()
        if not ok:
            raise ValueError("No se pudo: el robot la está haciendo o ya cambió. Actualiza la lista.")

    def p_flujo(self, d):
        self.robot.flujos.guardar(d["nombre"], d["flujo"])
        if d.get("antes") and d["antes"] != d["nombre"] and d["antes"] in self.robot.flujos.nombres():
            self.robot.flujos.borrar(d["antes"])
        return avisos(self.robot.flujos.leer(d["nombre"]))

    def p_borrar_flujo(self, d):
        self.robot.flujos.borrar(d["nombre"])

    def p_probar(self, d):
        if self.robot.activo or self.robot.actual:
            raise ValueError("Pausa el robot antes de probar.")
        if self.prueba and not self.prueba["listo"].is_set():
            raise ValueError("Ya hay una prueba corriendo.")
        self.robot.flujos.leer(d["nombre"])
        self.prueba = self.robot.ordenar("probar", d["nombre"], {k: str(v) for k, v in (d.get("datos") or {}).items()})

    def p_ensenar(self, d):
        o = self.robot.ordenar("ensenar", d.get("regla"), bool(d.get("general")), d.get("despues"))
        if not o["listo"].wait(60):
            raise ValueError("El robot está ocupado; mira el registro.")
        if o["error"]:
            raise ValueError(o["error"])
        self._cambio()

    def p_grabar(self, d):
        if not self.grabadora:
            raise ValueError("Grabar solo funciona en Windows.")
        if d["que"] == "iniciar":
            if self.robot.activo or self.robot.actual:
                raise ValueError("Pausa el robot antes de grabar.")
            self.grabadora.iniciar()
            return None
        self.grabadora.detener()
        return {"pasos": self.grabadora.limpios(), "error": self.grabadora.error}

    def p_config(self, d):
        nuevo = d["cambios"]
        toca_cola = {"cola", "supabase", "sheets"} & set(nuevo)
        if toca_cola and (self.robot.actual or self.robot.diario.en("tomada", "comprometida", "por_avisar")):
            raise ValueError("Hay una tarea en curso o sin avisar. Pausa y espera a que termine antes de cambiar la base.")
        self.robot.config.cambiar(nuevo)
        if toca_cola:
            self.robot.olvidar_cola()
            self._cambio()

    def p_probar_cola(self, d):
        self.robot.olvidar_cola()
        self._cambio()
        return self.robot.cola().contar()

    def p_secreto(self, d):
        n = d["nombre"].strip()
        if not re.fullmatch(r"[\w\-]{1,40}", n):
            raise ValueError("El nombre solo puede llevar letras, números, guion y _.")
        if d.get("borrar"):
            self.robot.secretos.borrar(n)
        else:
            if not d.get("valor"):
                raise ValueError("Escribe la contraseña.")
            self.robot.secretos.guardar(n, d["valor"])
        if n in INTERNOS:
            self.robot.olvidar_cola()

    def p_inicio_windows(self, d):
        if not self.inicio_windows:
            raise ValueError("Solo funciona en Windows.")
        self.inicio_windows.poner(bool(d["si"]))

    def _cambio(self):
        self._conteo = (0, None)


class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"          # en Windows permitiría que otro programa se meta en el mismo puerto


class _Manejador(BaseHTTPRequestHandler):
    panel = None
    server_version, sys_version = "Robot", ""

    def log_message(self, *a):
        pass

    def _permitido(self):
        bases = (f"127.0.0.1:{self.panel.puerto}", f"localhost:{self.panel.puerto}")
        partes = urlparse(self.path).path.split("/", 3)
        if self.headers.get("Host") not in bases or len(partes) < 4 or partes[1] != "r" or not secrets.compare_digest(partes[2], self.panel.token):
            self._enviar(404, b"No existe", "text/plain")
            return None
        if self.command == "POST" and self.headers.get("Origin") not in ("http://" + bases[0], "http://" + bases[1]):
            self._enviar(403, b"No permitido", "text/plain")
            return None
        return unquote(partes[3])

    def do_GET(self):
        ruta = self._permitido()
        if ruta is None:
            return
        if ruta == "":
            nonce = secrets.token_urlsafe(16)
            with open(recurso("panel.html"), encoding="utf-8") as f:
                html = f.read().replace("__NONCE__", nonce)
            return self._enviar(200, html.encode(), "text/html; charset=utf-8", {"Content-Security-Policy":
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})
        if ruta.startswith("captura/"):
            n = ruta[8:]
            c = os.path.join(self.panel.robot.capturas, n)
            if not re.fullmatch(r"[\w\-]+\.png", n) or not os.path.isfile(c):
                return self._enviar(404, b"No existe", "text/plain")
            with open(c, "rb") as f:
                return self._enviar(200, f.read(), mimetypes.guess_type(n)[0])
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        self._llamar("g_", ruta, q)

    def do_POST(self):
        largo = int(self.headers.get("Content-Length") or 0)
        ruta = self._permitido()
        if ruta is None:
            return
        if largo > MAXIMO:
            return self._json(413, {"error": "El archivo pasa de 18 MB."})
        try:
            d = json.loads(self.rfile.read(largo) or b"{}")
        except ValueError:
            return self._json(400, {"error": "Petición mal hecha."})
        self._llamar("p_", ruta, d)

    def _llamar(self, prefijo, ruta, d):
        f = getattr(self.panel, prefijo + ruta[4:], None) if re.fullmatch(r"api/[a-z_]+", ruta) else None
        if not f:
            return self._json(404, {"error": "No existe."})
        try:
            self._json(200, {"valor": f(d)})
        except (ValueError, ErrorFlujo, SinConexion) as e:
            self._json(400, {"error": str(e)})
        except FileNotFoundError:
            self._json(404, {"error": "Ese archivo ya no existe."})
        except KeyError as e:
            self._json(400, {"error": f"Falta {e}."})
        except Exception as e:
            logging.exception("panel")
            self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def _json(self, codigo, o):
        self._enviar(codigo, json.dumps(o, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _enviar(self, codigo, cuerpo, tipo, mas=None):
        try:
            self.send_response(codigo)
            for k, v in {"Content-Type": tipo, "Content-Length": str(len(cuerpo)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                         "Referrer-Policy": "no-referrer", **(mas or {})}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(cuerpo)
        except (ConnectionError, TimeoutError):
            pass
