import io
import os
import time
from datetime import datetime

import openpyxl
import pytest
from robot_tareas.colas.local import ColaLocal
from robot_tareas.config import Config
from robot_tareas.diario import Diario
from robot_tareas.errores import SinConexion
from robot_tareas.flujos import Flujos
from robot_tareas.importar import a_tareas
from robot_tareas.robot import Robot, regla_sugerida
from robot_tareas.secretos import AlmacenMemoria, Secretos, SoloFlujos

from test_motor import E, FLUJO, V, Programa

RAPIDO = {"tiempo": 0.1, "intervalo": 0.01, "asentar": 0.03}


class Mundo:
    def __init__(self, carpeta, flujo=FLUJO, **config):
        self.carpeta = str(carpeta); self.p = Programa(); self.avisos = []; self.red = True; self.hora = datetime(2026, 12, 28, 10, 0)
        self.flujos = Flujos(os.path.join(self.carpeta, "flujos")); self.flujos.guardar("factura", flujo)
        self.secretos = Secretos(self.carpeta, AlmacenMemoria()); self.secretos.guardar("clave", "S3creta")
        self.config = Config(self.carpeta); self.config.cambiar(config)
        self.local = ColaLocal(self.carpeta); self.nuevo()

    def nuevo(self):
        """Como si el programa del robot se hubiera vuelto a abrir."""
        yo = self
        class Cola:
            def __getattr__(self, n):
                def f(*a, **k):
                    if not yo.red: raise SinConexion("sin internet")
                    return getattr(yo.local, n)(*a, **k)
                return f
        self.r = Robot(self.carpeta, self.config, self.flujos, self.secretos, Diario(self.carpeta), self.p.d,
                       notificar=lambda *a: self.avisos.append(a), crear_cola=lambda *a: Cola(), opciones_motor=RAPIDO, ahora=lambda: self.hora)
        return self.r

    def tareas(self, *clientes):
        self.local.agregar([{"flujo": "factura", "datos": {"cliente": c}} for c in clientes])

    def vueltas(self, n=1):
        for _ in range(n): self.r.vuelta()

    def cuenta(self):
        return {k: v for k, v in self.local.contar().items() if v}


@pytest.fixture
def m(tmp_path):
    return Mundo(tmp_path)


def test_hace_la_cola_en_orden(m):
    m.tareas("Ana", "Luis", "Eva"); m.vueltas(); assert m.p.guardadas == []        # arranca en pausa
    m.r.iniciar(); m.vueltas(4)
    assert m.p.guardadas == ["Ana", "Luis", "Eva"] and m.cuenta() == {"hecha": 3} and m.r.situacion == "esperando"
    assert m.p.d.acciones.count(("abrir", "app.exe")) == 1
    assert {t["resultado"]["numero"] for t in m.local.listar()} == {"F-1", "F-2", "F-3"}


def test_se_cae_internet_al_avisar_no_se_repite(m):
    m.tareas("Ana", "Luis"); m.r.iniciar()
    m.p.al_guardar = lambda d: setattr(m, "red", False)
    m.vueltas(3)
    assert m.r.situacion == "sin_conexion" and m.p.guardadas == ["Ana"] and m.r.resumen()["por_avisar"] == 1
    m.nuevo(); m.p.al_guardar = lambda d: None; m.red = True                      # y además se reinicia el PC
    assert m.r.activo; m.vueltas(2)
    assert m.p.guardadas == ["Ana", "Luis"] and m.cuenta() == {"hecha": 2}


def test_se_cae_internet_antes_de_guardar_no_guarda(m):
    m.tareas("Ana"); m.r.iniciar(); original = m.p.d.escribir
    def escribir(e, t, **k):
        original(e, t, **k)
        if t == "Ana": m.red = False
    m.p.d.escribir = escribir; m.vueltas()
    assert m.p.guardadas == []
    m.red = True; m.p.d.escribir = original; m.vueltas(); assert m.cuenta() == {"pendiente": 1}


class CorteDeLuz(BaseException):
    pass


@pytest.mark.parametrize("en,estado", [("Nuevo", "pendiente"), ("Guardar", "atencion")])
def test_corte_de_luz(m, en, estado):
    m.tareas("Ana"); m.r.iniciar(); original = m.p.d.clic
    def clic(e, **k):
        if e[1] == en: raise CorteDeLuz()
        return original(e, **k)
    m.p.d.clic = clic
    with pytest.raises(CorteDeLuz):
        m.vueltas()
    m.p.d.clic = original; m.nuevo().vuelta()
    assert m.cuenta() == {estado: 1} and m.p.guardadas == []


def test_dialogo_nuevo_para_aprende_y_sigue(m):
    m.flujos.guardar("factura", {**FLUJO, "recuperar": [{"accion": "cerrar_programa", "proceso": "app.exe"}]})
    m.tareas("Ana", "Luis"); m.r.iniciar(); veces = []
    def nuevo(d):
        if len(veces) < 2: veces.append(1); m.p.dialogo(V, f"Tarifa 20{len(veces)} vencida, ¿desea continuar?", ("Sí", "No"))
    entrar = m.p.entrar
    m.p.d.programas["app.exe"] = lambda d, a=m.p.d.programas["app.exe"]: (a(d), d.pantalla[-1].botones.update(Ingresar=lambda d: (entrar(d), m.p.v.botones.update(Nuevo=nuevo))))
    m.vueltas(3)
    a = m.r.ayuda
    assert a and m.r.situacion == "esperando_ayuda" and m.cuenta() == {"atencion": 1, "pendiente": 1} and len(m.p.d.pantalla) == 2 and m.avisos
    assert m.r.falla(a["tarea"])["captura"] and not a["comprometida"]
    regla = regla_sugerida(a["detalle"], "Sí"); assert "20" not in regla["contiene"]
    o = m.r.ordenar("ensenar", regla, False, "reintentar"); m.vueltas(4)
    assert o["error"] is None and m.cuenta() == {"hecha": 2} and sorted(m.p.guardadas) == ["Ana", "Luis"] and len(veces) == 2
    assert ("matar", "app.exe") not in m.p.d.acciones          # el programa volvió solo a su pantalla: no se le cierra encima


def test_falla_despues_de_guardar_queda_para_revisar(m):
    f = {**FLUJO, "pasos": FLUJO["pasos"] + [{"accion": "validar", "valor": "{numero}", "patron": "X-.*"}]}
    m.flujos.guardar("factura", f); m.tareas("Ana"); m.r.iniciar(); m.vueltas(3)
    t = m.local.listar()[0]
    assert t["estado"] == "atencion" and "revisa" in t["error"] and t["resultado"] == {"numero": "F-1"} and m.p.guardadas == ["Ana"]


def test_freno_por_fallas_seguidas(m):
    m.flujos.guardar("factura", {**FLUJO, "pasos": [{"accion": "clic", "en": E("Roto"), "confirma": True}]})
    m.tareas(*"abcdef"); m.r.iniciar(); m.vueltas(6)
    assert not m.r.activo and "Freno" in m.r.motivo and m.cuenta() == {"pendiente": 6}
    assert sum(t["intentos"] for t in m.local.listar()) == 3


def test_clave_mala_no_insiste(m):
    m.p.d.programas["app.exe"] = lambda d: None
    m.flujos.guardar("factura", {**FLUJO, "inicio": [{**FLUJO["inicio"][0], "tiempo": 0.1}, *FLUJO["inicio"][1:]]})
    m.tareas(*"abcd"); m.r.iniciar(); m.vueltas(5)
    assert not m.r.activo and m.p.d.acciones.count(("abrir", "app.exe")) == 2


def test_pantalla_bloqueada_espera_sin_gastar_tareas(m):
    m.tareas("Ana"); m.r.iniciar(); m.p.d.motivo_bloqueo = "La pantalla está bloqueada."; m.vueltas(3)
    assert m.r.situacion == "pantalla_bloqueada" and m.cuenta() == {"pendiente": 1}
    m.p.d.motivo_bloqueo = None; m.vueltas(); assert m.cuenta() == {"hecha": 1}


def test_detener_ya(m):
    m.tareas("Ana"); m.r.iniciar(); original = m.p.d.escribir
    m.p.d.escribir = lambda e, t, **k: (original(e, t, **k), t == "Ana" and m.r.detener_ya())
    m.vueltas(2)
    assert m.p.guardadas == [] and m.cuenta() == {"pendiente": 1} and m.r.situacion == "pausado"


def test_flujo_malo_y_flujo_desconocido(m):
    m.local.agregar([{"flujo": "no existe", "datos": {}}]); m.r.iniciar(); m.vueltas(2); assert m.cuenta() == {"pendiente": 1}
    open(m.flujos._ruta("factura"), "w").write("{mal"); m.tareas("Ana"); m.vueltas(2)
    assert m.cuenta() == {"pendiente": 1, "atencion": 1}


def test_horario(m):
    m.config.cambiar({"horario": {"dias": [0], "desde": "07:00", "hasta": "18:00"}})       # 28/12/2026 es lunes
    assert m.r.en_horario()
    m.hora = datetime(2026, 12, 28, 18, 0); assert not m.r.en_horario()
    m.hora = datetime(2026, 12, 29, 10, 0); assert not m.r.en_horario()
    m.config.cambiar({"horario": {"dias": [0], "desde": "22:00", "hasta": "06:00"}})
    for h, si in ((datetime(2026, 12, 28, 23, 0), True), (datetime(2026, 12, 29, 5, 0), True), (datetime(2026, 12, 28, 5, 0), False), (datetime(2026, 12, 29, 23, 0), False)):
        m.hora = h; assert m.r.en_horario() is si


def test_programaciones(m):
    base = {"flujo": "factura", "datos": {"cliente": "Diario"}}
    m.config.cambiar({"programaciones": [{**base, "id": "a", "hora": "09:00", "creada": datetime(2026, 12, 27).timestamp()},
                                         {**base, "id": "b", "hora": "09:00", "creada": m.hora.timestamp()},      # creada hoy después de la hora: mañana
                                         {**base, "id": "c", "hora": "11:00", "creada": 0}, {**base, "id": "d", "hora": "08:00", "dias": [2], "creada": 0}]})
    m.r.iniciar(); m.vueltas(3); assert m.cuenta() == {"hecha": 1}
    m.nuevo().vuelta(); assert m.cuenta() == {"hecha": 1}
    m.hora = datetime(2026, 12, 29, 9, 1); m.vueltas(4); assert m.cuenta() == {"hecha": 3}
    m.config.cambiar({"programaciones": [{**base, "id": "e", "cada_minutos": 5}]}); m.vueltas(3); assert m.cuenta() == {"hecha": 4}
    m.hora = datetime(2026, 12, 29, 9, 6); m.vueltas(2); assert m.cuenta() == {"hecha": 5}


def test_vigia_reinicia_si_el_motor_se_cuelga(m, monkeypatch):
    import robot_tareas.robot as mod
    monkeypatch.setattr(mod, "SIN_PULSO", 0.05); llamado = []
    m.r._reiniciar = lambda: llamado.append(1); m.r._pulso = time.monotonic() - 1
    m.r._cerrar.wait = lambda s: time.sleep(0.01)
    m.r._vigia(); assert llamado


def test_un_flujo_no_lee_las_claves_del_robot(m):
    m.secretos.guardar("supabase_robot", "x"); assert m.secretos.nombres() == ["clave"]
    assert SoloFlujos(m.secretos).leer("supabase_robot") is None and "S3creta" not in open(m.secretos.ruta).read()


def test_importar():
    csv = "cliente;valor;prioridad\r\nMuñoz;1.500;\r\n\r\n\"Paz; Cía\";200;3\r\n".encode("cp1252")
    t = a_tareas("a.csv", csv, "f", lambda f: ["cliente", "valor"])
    assert [x["datos"] for x in t] == [{"cliente": "Muñoz", "valor": "1.500"}, {"cliente": "Paz; Cía", "valor": "200"}] and t[1]["prioridad"] == 3
    assert t[0]["clave"] == a_tareas("a.csv", csv, "f")[0]["clave"] != a_tareas("a.csv", csv, "f", otra_vez="1")[0]["clave"]
    assert a_tareas("a.csv", csv, "f", columna_clave="valor")[1]["clave"] == "f:200"
    b = io.BytesIO(); w = openpyxl.Workbook(); w.active.append(["cliente", "doc", "fecha", "valor"]); w.active.append(["Ana", 1020304050, datetime(2026, 1, 5), 12.5]); w.save(b)
    assert a_tareas("a.xlsx", b.getvalue(), "f")[0]["datos"] == {"cliente": "Ana", "doc": "1020304050", "fecha": "2026-01-05", "valor": "12.5"}
    for contenido, dice in ((b"a,b\n1,\n", "falta b"), (b"a,a\n1,2\n", "repetidas"), (b"a,b\n", "al menos")):
        with pytest.raises(ValueError, match=dice): a_tareas("x.csv", contenido, "f", lambda f: ["a", "b"])
    with pytest.raises(ValueError, match="viejo"): a_tareas("x.xls", b"", "f")
    with pytest.raises(ValueError, match="flujo"): a_tareas("x.csv", b"a\n1\n")
