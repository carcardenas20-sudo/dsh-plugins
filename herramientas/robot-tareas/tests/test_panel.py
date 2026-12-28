import base64
import json
import threading
import urllib.error
import urllib.request

import pytest
from robot_tareas.motor import Motor
from robot_tareas.panel import Panel

from test_motor import FLUJO
from test_robot import Mundo


@pytest.fixture
def p(tmp_path):
    m = Mundo(tmp_path); pa = Panel(str(tmp_path), m.r, puerto=0); pa.m = m
    threading.Thread(target=pa.servir, daemon=True).start()
    yield pa
    pa.http.shutdown()


def pedir(p, ruta, cuerpo=None, base=None, **cab):
    if cuerpo is not None: cab.setdefault("Origin", f"http://127.0.0.1:{p.puerto}")
    r = urllib.request.Request((base or p.url) + ruta, None if cuerpo is None else json.dumps(cuerpo).encode(), cab)
    try:
        with urllib.request.urlopen(r) as x: return x.status, x.read(), x.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def val(p, ruta, cuerpo=None):
    c, b, _ = pedir(p, "api/" + ruta, cuerpo); j = json.loads(b)
    return j["valor"] if c == 200 else (c, j["error"])


def test_solo_entra_quien_debe(p):
    c, html, cab = pedir(p, ""); assert c == 200 and b"__NONCE__" not in html and "nonce-" in cab["Content-Security-Policy"]
    raiz = f"http://127.0.0.1:{p.puerto}/"
    assert pedir(p, "r/mala/api/estado", base=raiz)[0] == 404 and pedir(p, "", base=raiz)[0] == 404
    assert pedir(p, "api/estado", Host="malo.com")[0] == 404
    assert pedir(p, "api/robot", {"que": "iniciar"}, Origin="http://malo.com")[0] == 403 and not p.robot.activo
    for r in ("captura/../config.json", "captura/..%2fconfig.json", "api/__init__", "api/_cambio"):
        assert pedir(p, r)[0] == 404


def test_agregar_importar_y_ver(p):
    assert val(p, "agregar", {"flujo": "factura", "datos": {}}) == (400, "Falta: cliente")
    a = {"flujo": "factura", "datos": {"cliente": "Ana"}, "envio": "x1"}
    assert val(p, "agregar", a) == 1 and val(p, "agregar", a) == 0
    c = base64.b64encode("cliente\nLuis\nEva\n".encode()).decode(); d = {"archivo": "a.csv", "contenido": c, "flujo": "factura"}
    assert val(p, "importar", {**d, "mirar": True})["total"] == 2
    assert val(p, "importar", d) == {"nuevas": 2, "repetidas": 0} and val(p, "importar", d) == {"nuevas": 0, "repetidas": 2}
    val(p, "robot", {"que": "iniciar"}); p.m.vueltas(4)
    e = val(p, "estado"); assert e["conteo"]["hecha"] == 3 and e["activo"]
    assert val(p, "tareas?estado=hecha&buscar=Luis")[0]["resultado"]


def test_flujos_y_config(p):
    assert val(p, "flujo", {"nombre": "b", "flujo": {"pasos": [{"accion": "x"}]}})[0] == 400
    assert val(p, "flujo", {"nombre": "otro", "flujo": FLUJO, "antes": "factura"}) == [] and [f["nombre"] for f in val(p, "flujos")] == ["otro"]
    assert val(p, "config", {"cambios": {"fallos_seguidos": 0}})[0] == 400 and val(p, "config", {"cambios": {"rara": 1}})[0] == 400
    assert val(p, "secreto", {"nombre": "banco", "valor": "abc123"}) is None
    c = val(p, "config"); assert "banco" in c["secretos"] and "abc123" not in json.dumps(c)
    p.robot.diario.anotar("p", "por_avisar", "x", {})
    assert "sin avisar" in val(p, "config", {"cambios": {"cola": "sheets"}})[1]
