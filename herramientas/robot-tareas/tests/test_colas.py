"""Las tres colas pasan EXACTAMENTE las mismas pruebas."""
import json
import os
import shutil
import sqlite3
import subprocess
import threading
import urllib.request
import uuid

import pytest
from robot_tareas.colas.local import ColaLocal
from robot_tareas.colas.sheets import ColaSheets
from robot_tareas.colas.supabase import ColaSupabase
from robot_tareas.errores import SinConexion

import supabase_falso


def pase():
    return str(uuid.uuid4())


@pytest.fixture(scope="module")
def supa():
    if not supabase_falso.binarios():
        pytest.skip("sin Postgres")
    s = supabase_falso.SupabaseFalso()
    yield s
    s.cerrar()


@pytest.fixture(params=["local", "supabase", "sheets"])
def cola(request, tmp_path):
    if request.param == "local":
        c = ColaLocal(str(tmp_path))

        def atrasar(col):
            db = sqlite3.connect(c.ruta); db.execute(f"update tareas set {col}=1 where {col} is not null"); db.commit(); db.close()
        c.atrasar = atrasar
        yield c
    elif request.param == "supabase":
        s = request.getfixturevalue("supa")
        s.sql("truncate public.robot_tareas")
        c = ColaSupabase(s.url, "sb_publishable_x", "robot@x.co", "buena")
        c.atrasar = lambda col: s.sql(f"update public.robot_tareas set {col}='2020-01-01' where {col} is not null")
        yield c
    else:
        if not shutil.which("node"):
            pytest.skip("sin node")
        p = subprocess.Popen(["node", os.path.join(os.path.dirname(__file__), "hoja_falsa.cjs")], stdout=subprocess.PIPE, text=True)
        puerto, token = p.stdout.readline().split()
        c = ColaSheets(f"http://127.0.0.1:{puerto}/", token)

        def post(ruta, o):
            return json.loads(urllib.request.urlopen(urllib.request.Request(c.url + ruta, json.dumps(o).encode())).read())
        c.post = post
        c.atrasar = lambda col: post("atrasar", {"col": col})
        yield c
        p.kill()


def test_orden_prioridad_y_datos(cola):
    assert cola.agregar([{"flujo": "f", "datos": {"cliente": "Ñandú & \"Cía\"", "doc": "00123"}}, {"flujo": "f", "datos": {"n": "2"}},
                         {"flujo": "otro", "datos": {}}, {"flujo": "f", "datos": {"n": "urgente"}, "prioridad": 5}]) == 4
    assert cola.tomar("r", ["f"], pase())["datos"] == {"n": "urgente"}
    t = cola.tomar("r", ["f"], pase())
    assert t["datos"] == {"cliente": "Ñandú & \"Cía\"", "doc": "00123"} and t["intentos"] == 1 and t["estado"] == "en_proceso"
    assert cola.tomar("r", ["f"], pase())["datos"] == {"n": "2"}
    assert cola.tomar("r", ["f"], pase()) is None           # la de 'otro' no es de este robot
    assert cola.contar()["pendiente"] == 1 and cola.contar()["en_proceso"] == 3


def test_clave_evita_repetidas(cola):
    t = {"flujo": "f", "datos": {"a": "1"}, "clave": "factura-1"}
    assert cola.agregar([t, t]) == 1
    assert cola.agregar([t, {**t, "clave": "factura-2"}]) == 1


def test_mismo_pase_misma_tarea(cola):
    cola.agregar([{"flujo": "f", "datos": {}}, {"flujo": "f", "datos": {}}])
    p = pase()
    a, b = cola.tomar("r", ["f"], p), cola.tomar("r", ["f"], p)
    assert a["id"] == b["id"] and b["intentos"] == 1


def test_terminar_y_repetir_el_aviso(cola):
    cola.agregar([{"flujo": "f", "datos": {}}])
    p = pase(); t = cola.tomar("r", ["f"], p)
    assert cola.comprometer(t["id"], p) and cola.latido(t["id"], p)
    assert not cola.comprometer(t["id"], pase())
    assert cola.terminar(t["id"], p, "hecha", {"numero": "A-9"}) == "hecha"
    assert cola.terminar(t["id"], p, "error", None, "tarde") == "hecha"       # un aviso repetido no la cambia
    assert not cola.latido(t["id"], p)
    r = cola.listar("hecha")
    assert r[0]["resultado"] == {"numero": "A-9"} and not r[0]["error"]


def test_reintentos_con_espera_y_limite(cola):
    cola.agregar([{"flujo": "f", "datos": {}, "max_intentos": 2}])
    p = pase(); t = cola.tomar("r", ["f"], p)
    assert cola.terminar(t["id"], p, "reintentar", None, "falló", "x") == "pendiente"
    assert cola.tomar("r", ["f"], pase()) is None                     # espera un rato antes de repetir
    cola.atrasar("proxima")
    p = pase(); t = cola.tomar("r", ["f"], p)
    assert t["intentos"] == 2 and not t["comprometida"]
    assert cola.terminar(t["id"], p, "reintentar", None, "falló", "x") == "error"


def test_robot_muerto_antes_y_despues_de_guardar(cola):
    cola.agregar([{"flujo": "f", "datos": {"n": "1"}}, {"flujo": "f", "datos": {"n": "2"}}])
    p1, p2 = pase(), pase()
    a, b = cola.tomar("r1", ["f"], p1), cola.tomar("r1", ["f"], p2)
    cola.comprometer(b["id"], p2)
    cola.atrasar("vence")
    c = cola.tomar("r2", ["f"], pase())
    assert c["id"] == a["id"] and c["intentos"] == 2                  # la que no había guardado, se repite
    assert cola.tomar("r2", ["f"], pase()) is None                    # la que sí, no
    assert cola.listar("atencion")[0]["id"] == b["id"]
    assert cola.terminar(a["id"], p1, "hecha") is None                # el robot viejo ya no manda sobre ella
    assert cola.terminar(b["id"], p2, "hecha", {"x": "1"}) == "hecha" # pero si avisa tarde que sí quedó, se le cree


def test_cambios_a_mano(cola):
    cola.agregar([{"flujo": "f", "datos": {}}])
    p = pase(); t = cola.tomar("r", ["f"], p)
    assert not cola.cambiar(t["id"], "reintentar")                    # en proceso no se toca
    cola.terminar(t["id"], p, "atencion", None, "raro", "dialogo_desconocido")
    assert cola.cambiar(t["id"], "reintentar")
    t = cola.tomar("r", ["f"], pase())
    assert t["intentos"] == 1 and not t["error"]


def test_buscar_no_interpreta_comodines(cola):
    cola.agregar([{"flujo": "f", "datos": {"c": "100% lana"}}, {"flujo": "f", "datos": {"c": "algodón"}}])
    assert len(cola.listar(buscar="100%")) == 1 and len(cola.listar(buscar="LANA")) == 1 and len(cola.listar()) == 2


def test_dos_robots_no_toman_la_misma(cola):
    if isinstance(cola, ColaSheets):
        pytest.skip("en Sheets lo garantiza LockService de Google")
    cola.agregar([{"flujo": "f", "datos": {"n": str(i)}} for i in range(60)])
    tomadas, candado = [], threading.Lock()

    def robot(n):
        while True:
            p = pase(); t = cola.tomar(f"r{n}", ["f"], p)
            if not t:
                return
            with candado:
                tomadas.append(t["id"])
            cola.terminar(t["id"], p, "hecha")
    hilos = [threading.Thread(target=robot, args=(i,)) for i in range(6)]
    [h.start() for h in hilos]; [h.join() for h in hilos]
    assert len(tomadas) == 60 == len(set(tomadas))


def test_supabase_permisos(supa):
    with pytest.raises(SinConexion, match="robot_miembros"):
        ColaSupabase(supa.url, "sb_publishable_x", "otro@x.co", "buena").contar()
    with pytest.raises(SinConexion, match="no dejó entrar"):
        ColaSupabase(supa.url, "sb_publishable_x", "robot@x.co", "mala").contar()
    with pytest.raises(SinConexion, match="SECRETA"):
        ColaSupabase(supa.url, "sb_secret_abc", "robot@x.co", "buena")
    import psycopg
    for rol in ("anon", "authenticated"):
        with psycopg.connect(supa.con) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"set local role {rol}"); c.execute("select * from public.robot_tareas")
    with psycopg.connect(supa.con) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("set local role anon"); c.execute("select public.robot_contar()")


def test_supabase_renueva_la_sesion(supa):
    c = ColaSupabase(supa.url, "sb_publishable_x", "robot@x.co", "buena")
    c.contar(); supa.token = "t2"
    assert "pendiente" in c.contar()


@pytest.mark.parametrize("cola", ["sheets"], indirect=True)
def test_sheets_fila_escrita_a_mano(cola):
    cola.post("fila", {"flujo": "f", "cliente": "Ana", "valor": "1500"})
    t = cola.tomar("r", ["f"], pase())
    assert t["id"] and t["datos"] == {"cliente": "Ana", "valor": "1500"}
    cola.agregar([{"flujo": "f", "datos": {"nota": "=1+1"}}])
    assert cola.listar("pendiente")[0]["datos"] == {"nota": "=1+1"}
    with pytest.raises(SinConexion, match="clave"):
        ColaSheets(cola.url, "otra").contar()
    with pytest.raises(SinConexion, match="lo usa el robot"):
        cola.agregar([{"flujo": "f", "datos": {"estado": "x"}}])


def test_sin_internet():
    import robot_tareas.colas.red as red
    with pytest.raises(SinConexion):
        red.pedir("http://127.0.0.1:9/", {}, intentos=1)
