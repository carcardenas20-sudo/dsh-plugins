"""En un Windows de verdad: programas de verdad, mouse y teclado de verdad."""
import os
import subprocess
import sys
import threading
import time

import pytest

if sys.platform != "win32":
    pytest.skip("solo en Windows", allow_module_level=True)

import win32con
import win32gui
from robot_tareas.__main__ import armar
from robot_tareas.colas import crear
from robot_tareas.driver_windows import DriverWindows, Elemento
from robot_tareas.errores import NoSeToco
from robot_tareas.flujos import Flujos
from robot_tareas.grabadora import Grabadora
from robot_tareas.motor import Motor
from robot_tareas.robot import regla_sugerida
from robot_tareas.secretos import AlmacenMemoria

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(AQUI, "practica", "Practica.exe")
V = "Facturación de práctica"
REGISTRO = []


def E(id):
    return {"ventana": V, "id": id}


@pytest.fixture(autouse=True)
def limpio(tmp_path, monkeypatch):
    monkeypatch.setenv("PRACTICA_SALIDA", str(tmp_path / "facturas.csv")); REGISTRO.clear()
    yield
    print("\n".join(REGISTRO[-60:]))
    for p in ("Practica.exe", "notepad.exe"):
        subprocess.run(["taskkill", "/IM", p, "/F", "/T"], capture_output=True)


@pytest.fixture
def d():
    x = DriverWindows(); x.iniciar_hilo(); return x


def flujo():
    import json
    f = json.load(open(os.path.join(AQUI, "flujos", "practica.json"), encoding="utf-8")); f["inicio"][0]["programa"] = EXE; return f


def nuevo_robot(carpeta, d, f=None):
    almacen = AlmacenMemoria(); r = armar(str(carpeta), driver=d, almacen=almacen); r.secretos.guardar("practica", "1234")
    r.flujos.guardar("practica", f or flujo()); decir = r.decir
    r.decir = lambda t: (REGISTRO.append(f"{time.strftime('%X')} {t}"), decir(t)); return r


def facturas(tmp_path):
    a = tmp_path / "facturas.csv"
    return [l.split(";") for l in a.read_text(encoding="utf-8").splitlines()] if a.exists() else []


def motor(d, f, **k):
    class S:
        def leer(self, n): return "1234"
    return Motor(d, f, S(), registro=REGISTRO.append, **k)


def test_cola_completa_con_dialogos(tmp_path, d):
    r = nuevo_robot(tmp_path, d); c = r.cola()
    datos = [("Ana Ñáñez & Cía", "1500", "Contado"), ("Luis (Bogotá) 100%", "20000", "Crédito"), ("Ana Ñáñez & Cía", "7", "Contado"), ("Cupo + alto", "5000000", "Crédito"),
             ("Eva {x} ~^", "300", "Regalo"), ("Mal tipo", "1", "No existe")]
    c.agregar([{"flujo": "practica", "datos": dict(zip(("cliente", "valor", "tipo"), x))} for x in datos])
    r.iniciar()
    for _ in range(20):
        r.vuelta()
        if r.ayuda:
            a = r.ayuda; assert "supera el cupo" in a["error"] and a["comprometida"] and len(a["detalle"]["botones"]) == 2, a
            assert os.path.getsize(os.path.join(r.capturas, a["captura"])) > 5000
            assert len(facturas(tmp_path)) == 2
            regla = regla_sugerida(a["detalle"], a["detalle"]["botones"][0]); REGISTRO.append(str(regla))
            r.ordenar("ensenar", regla, False, "hecha")          # la regla nueva le da Sí al diálogo que quedó abierto
        if r.situacion == "esperando": break
    por = {t["datos"]["cliente"] + t["datos"]["valor"]: t for t in c.listar()}
    assert [f[1] for f in facturas(tmp_path)] == ["Ana Ñáñez & Cía", "Luis (Bogotá) 100%", "Cupo + alto", "Eva {x} ~^"], facturas(tmp_path)
    assert facturas(tmp_path)[1][2:4] == ["20000", "Crédito"]
    assert por["Ana Ñáñez & Cía1500"]["resultado"]["numero"] == "FP-1000" and por["Ana Ñáñez & Cía7"]["estado"] == "saltada"
    assert por["Mal tipo1"]["estado"] == "error" and "Contado" in por["Mal tipo1"]["error"]
    assert any("Más tarde" in l for l in REGISTRO), "el aviso debió salir alguna vez"


def test_el_programa_se_cae_a_mitad(tmp_path, d):
    r = nuevo_robot(tmp_path, d); c = r.cola(); original = d.escribir; veces = []
    def escribir(e, t, **k):
        original(e, t, **k)
        if t == "777" and not veces: veces.append(1); d.matar("Practica.exe")
    d.escribir = escribir
    c.agregar([{"flujo": "practica", "datos": {"cliente": "Ana", "valor": "777", "tipo": "Contado"}}]); r.iniciar(); r.vuelta()
    assert c.contar()["pendiente"] == 1, c.listar()
    import sqlite3
    db = sqlite3.connect(c.ruta); db.execute("update tareas set proxima=0"); db.commit(); db.close()
    r.vuelta(); assert c.contar()["hecha"] == 1 and len(facturas(tmp_path)) == 1


def test_casilla_texto_largo_y_formato(tmp_path, d):
    m = motor(d, flujo()); m.preparar(); m.flujo = {**flujo(), "pasos": [
        {"accion": "clic", "en": E("btnNuevo")}, {"accion": "marcar", "en": E("chkIva")}, {"accion": "marcar", "en": E("chkIva")},
        {"accion": "escribir", "en": E("txtCliente"), "texto": "borrar esto"}, {"accion": "escribir", "en": E("txtCliente"), "texto": "Señor Pingüino"},
        {"accion": "escribir", "en": E("txtNota"), "texto": "línea 1\nlínea 2: " + "abc " * 40}, {"accion": "escribir", "en": E("txtValor"), "texto": "1500"},
        {"accion": "seleccionar", "en": E("cboTipo"), "opcion": "Crédito"}, {"accion": "leer", "en": E("txtValor"), "guardar": "v"}, {"accion": "leer", "en": E("chkIva"), "guardar": "iva"},
        {"accion": "clic", "en": E("btnGuardar"), "confirma": True}, {"accion": "leer", "en": E("lblNumero"), "guardar": "n"}]}
    r = m.ejecutar({}); assert r == {"v": "$ 1.500", "iva": "si", "n": "FP-1000"}, r
    f = facturas(tmp_path)[0]; assert f[1] == "Señor Pingüino" and f[4] == "si" and f[5].startswith("línea 1|línea 2: abc") and f[5].count("abc") == 40, f


def test_no_hace_clic_en_lo_que_esta_encima(tmp_path, d):
    m = motor(d, flujo()); m.preparar(); e = d.buscar_todos(E("btnNuevo"))[0]; caja = e.com.CurrentBoundingRectangle
    p = subprocess.Popen([sys.executable, "-c", f"import tkinter as t; r=t.Tk(); r.title('Encima'); r.attributes('-topmost',1); r.geometry('300x200+{caja.left-50}+{caja.top-60}'); r.mainloop()"])
    try:
        fin = time.time() + 15
        while not any(v["titulo"] == "Encima" for v in d.ventanas()) and time.time() < fin: time.sleep(0.2)
        time.sleep(0.5)
        with pytest.raises(NoSeToco, match="Encima"): d.clic(e)
    finally:
        p.kill()
    time.sleep(0.5); d.clic(e); assert d.disponible(d.buscar_todos(E("txtCliente"))[0])


def test_minimizada_la_restaura(tmp_path, d):
    m = motor(d, flujo()); m.preparar(); h = win32gui.FindWindow(None, V); win32gui.ShowWindow(h, win32con.SW_MINIMIZE); time.sleep(0.6)
    m.flujo = {**flujo(), "repetible": True, "pasos": [{"accion": "clic", "en": E("btnNuevo")}, {"accion": "escribir", "en": E("txtCliente"), "texto": "x1"}, {"accion": "leer", "en": E("txtCliente"), "guardar": "c"}]}
    assert m.ejecutar({}) == {"c": "x1"}


def test_bloc_de_notas_guardar_como(tmp_path, d):
    a, b = tmp_path / "uno.txt", tmp_path / "dos.txt"; b.write_text("viejo")
    W = "re:Notepad$|Bloc de notas$"; G = "re:^(Save As|Guardar como)$"
    f = {"pasos": [{"accion": "abrir", "programa": "notepad.exe", "ventana": W}, {"accion": "escribir", "en": {"ventana": W, "clase": "Edit"}, "texto": "{texto}"},
                   {"accion": "teclas", "teclas": "^s", "ventana": W}, {"accion": "esperar_ventana", "ventana": G}, {"accion": "escribir", "en": {"ventana": G, "id": "1001", "tipo": "Edit"}, "texto": "{ruta}"},
                   {"accion": "teclas", "teclas": "{ENTER}", "ventana": G, "confirma": True}, {"accion": "esperar_que_desaparezca", "en": {"ventana": G, "id": "1001", "tipo": "Edit"}}],
         "vigilantes": [{"ventana": "re:^(Confirm Save As|Confirmar Guardar como)$", "accion": "clic", "boton": "Yes"}, {"ventana": "re:^(Confirm Save As|Confirmar Guardar como)$", "accion": "clic", "boton": "Sí"}]}
    for ruta in (a, b):                 # en la segunda sale «ya existe, ¿reemplazar?»
        m = motor(d, f, asentar=1.5); m.preparar(); m.ejecutar({"texto": "Hola señor {llaves}", "ruta": str(ruta)}); assert "Hola señor {llaves}" in ruta.read_text(encoding="utf-8", errors="replace"), ruta.read_bytes()
        d.matar("notepad.exe"); time.sleep(0.5)


def test_grabar_y_repetir(tmp_path, d):
    from pywinauto import keyboard
    m = motor(d, flujo()); m.preparar(); g = Grabadora(DriverWindows()); g.iniciar(); time.sleep(1)
    def clic(id):
        e = d.buscar_todos(E(id))[0]; r = e.com.CurrentBoundingRectangle; import win32api
        win32api.SetCursorPos(((r.left + r.right) // 2, (r.top + r.bottom) // 2)); time.sleep(0.6); d.clic(e); time.sleep(0.6)
    clic("btnNuevo"); clic("txtCliente"); keyboard.send_keys("Grabado Uno", with_spaces=True); time.sleep(0.4); keyboard.send_keys("{TAB}"); time.sleep(0.3)
    keyboard.send_keys("4500"); time.sleep(0.4); keyboard.send_keys("{TAB}"); time.sleep(0.4)
    d.seleccionar(d.buscar_todos(E("cboTipo"))[0], "Contado"); clic("btnGuardar"); time.sleep(1)
    g.detener(); pasos = g.limpios(); REGISTRO.append(f"GRABADO {pasos} {g.error}")
    assert [(p["accion"], (p.get("en") or {}).get("id")) for p in pasos] == [("clic", "btnNuevo"), ("escribir", "txtCliente"), ("escribir", "txtValor"), ("clic", "btnGuardar")], pasos
    assert pasos[1]["texto"] == "Grabado Uno" and "4" in pasos[2]["texto"] and all("indice" not in p["en"] for p in pasos)
    pasos[1]["texto"], pasos[2]["texto"] = "{c}", "88"; pasos.insert(3, {"accion": "seleccionar", "en": E("cboTipo"), "opcion": "Contado"}); pasos[-1]["confirma"] = True
    m.flujo = {**flujo(), "pasos": pasos}; m.ejecutar({"c": "Repetido"}); assert [f[1] for f in facturas(tmp_path)] == ["Grabado Uno", "Repetido"]


def test_no_graba_contrasenas(tmp_path, d):
    from pywinauto import keyboard
    subprocess.Popen([EXE]); fin = time.time() + 15
    while not d.buscar_todos({"ventana": "Entrar a Práctica", "id": "txtClave"}) and time.time() < fin: time.sleep(0.3)
    g = Grabadora(DriverWindows()); g.iniciar(); time.sleep(0.8); d.clic(d.buscar_todos({"ventana": "Entrar a Práctica", "id": "txtClave"})[0]); time.sleep(0.5)
    keyboard.send_keys("SuperClave9"); time.sleep(0.5); g.detener(); REGISTRO.append(str(g.limpios()))
    assert g.limpios() == [{"accion": "escribir", "en": {"ventana": "Entrar a Práctica", "id": "txtClave", "tipo": "Edit"}, "texto": "{secreto:clave}"}]
