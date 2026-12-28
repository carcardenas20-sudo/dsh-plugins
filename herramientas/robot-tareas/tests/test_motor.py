import pytest
from robot_tareas.driver_falso import DriverFalso, VentanaFalsa
from robot_tareas.errores import Detenido, ErrorFlujo, ErrorTarea, NoSeToco, SaltarTarea
from robot_tareas.flujos import Flujos, avisos, validar
from robot_tareas.motor import Motor


class Secretos:
    def leer(self, n):
        return {"clave": "S3creta"}.get(n)


V = "Facturación"
E = lambda n: {"ventana": V, "nombre": n}
FLUJO = {
    "inicio": [{"accion": "abrir", "programa": "app.exe", "ventana": "Entrar"},
               {"accion": "escribir", "en": {"ventana": "Entrar", "nombre": "Clave"}, "texto": "{secreto:clave}"},
               {"accion": "clic", "en": {"ventana": "Entrar", "nombre": "Ingresar"}}],
    "listo": E("Nuevo"),
    "pasos": [{"accion": "clic", "en": E("Nuevo")}, {"accion": "escribir", "en": E("Cliente"), "texto": "{cliente}"},
              {"accion": "clic", "en": E("Guardar"), "confirma": True}, {"accion": "leer", "en": E("Número"), "guardar": "numero"}],
}


class Programa:
    """Un programa que factura; 'al_guardar' permite que salgan diálogos."""
    def __init__(self):
        self.d = DriverFalso(); self.guardadas = []; self.al_guardar = lambda d: None
        self.d.programas["app.exe"] = lambda d: d.pantalla.append(VentanaFalsa("Entrar", {"Clave": ""}, botones={"Ingresar": self.entrar}))

    def entrar(self, d):
        d.pantalla.clear()
        self.v = VentanaFalsa(V, {"Cliente": "", "Número": ""}, botones={"Nuevo": None, "Guardar": self.guardar})
        d.pantalla.append(self.v)

    def guardar(self, d):
        self.guardadas.append(self.v.elementos["Cliente"]); self.v.elementos["Número"] = f"F-{len(self.guardadas)}"
        self.al_guardar(d)

    def dialogo(self, titulo, texto, botones=("Aceptar",), al_cerrar=None, pid=1):
        def cerrar(d):
            d.pantalla.remove(v)
            if al_cerrar: al_cerrar(d)
        v = VentanaFalsa(titulo, textos=[texto], botones={b: cerrar for b in botones}, dialogo=True, pid=pid)
        self.d.pantalla.append(v); return v


def motor(prog, flujo=FLUJO, **k):
    m = Motor(prog.d, validar(flujo), Secretos(), tiempo=k.pop("tiempo", 0.15), intervalo=0.01, asentar=0.05, **k)
    m.preparar(); return m


def test_tarea_completa_y_secreto_tapado():
    p, reg = Programa(), []
    m = motor(p, registro=reg.append)
    assert m.ejecutar({"cliente": "Ana"}) == {"numero": "F-1"} and p.guardadas == ["Ana"]
    assert "S3creta" not in "\n".join(reg) and "••••" in "\n".join(reg)
    assert ("escribir", "Clave", "S3creta") in p.d.acciones
    assert m.preparar() is False                         # ya está listo: no abre otra vez


def test_vigilante_atiende_dialogo_a_veces():
    p = Programa(); f = {**FLUJO, "vigilantes": [{"ventana": "Actualización", "accion": "clic", "boton": "Más tarde"}]}
    m = motor(p, f)
    m.ejecutar({"cliente": "Ana"})
    p.dialogo("Actualización disponible", "Hay versión nueva", ("Más tarde", "Ya"))
    p.dialogo("Actualización disponible", "Otra", ("Más tarde",))
    m.ejecutar({"cliente": "Luis"})
    assert p.guardadas == ["Ana", "Luis"] and len(p.d.pantalla) == 1


def test_dialogo_desconocido_antes_de_guardar_pide_ayuda():
    p = Programa(); m = motor(p); p.dialogo(V, "¿Usar tarifa nueva?", ("Sí", "No"))
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"cliente": "Ana"})
    assert e.value.codigo == "dialogo_desconocido" and e.value.atencion and e.value.detalle["botones"] == ["Sí", "No"]
    assert not m.comprometida and p.guardadas == []


def test_dialogo_despues_del_ultimo_clic_no_se_da_por_hecha():
    p = Programa(); p.al_guardar = lambda d: p.dialogo(V, "No se pudo guardar")
    m = motor(p, {**FLUJO, "pasos": FLUJO["pasos"][:3]})
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"cliente": "Ana"})
    assert e.value.codigo == "dialogo_desconocido" and m.comprometida


def test_dialogo_de_otro_programa_que_ya_estaba_no_molesta():
    p = Programa(); p.dialogo("Otro programa", "hola", pid=99)
    p.d.programas["app.exe"] = lambda d, a=p.d.programas["app.exe"]: a(d)
    p.entrar = lambda d: (d.pantalla.pop(), Programa.entrar(p, d))
    m = Motor(p.d, FLUJO, Secretos(), tiempo=0.1, intervalo=0.01, asentar=0.02)
    otra = p.d.pantalla[0]; m.preparar(); p.d.pantalla.insert(0, otra)
    assert m.ejecutar({"cliente": "Ana"})["numero"] == "F-1"


def test_saltar_y_reintentar_por_regla():
    regla = {"contiene": "ya existe", "accion": "saltar_tarea", "boton": "Aceptar", "motivo": "duplicado"}
    p = Programa(); p.al_guardar = lambda d: p.dialogo(V, "El registro YA EXISTE")
    m = motor(p, {**FLUJO, "vigilantes": [regla]})
    with pytest.raises(SaltarTarea, match="duplicado"):
        m.ejecutar({"cliente": "Ana"})
    assert len(p.d.pantalla) == 1                       # y dejó cerrado el diálogo
    for no_guardo in (False, True):
        m = motor(p, {**FLUJO, "vigilantes": [{"contiene": "ya existe", "accion": "reintentar_tarea", "boton": "Aceptar", "no_guardo": no_guardo}]})
        with pytest.raises(ErrorTarea) as e:
            m.ejecutar({"cliente": "Ana"})
        assert e.value.reintentable and m.comprometida is (not no_guardo)


def test_dialogo_que_sale_sin_parar():
    p = Programa(); abrir = lambda d=None: p.dialogo("Error", "x", al_cerrar=abrir)
    m = motor(p, {**FLUJO, "vigilantes": [{"ventana": "Error", "accion": "clic", "boton": "Aceptar", "maximo": 4}]}); abrir()
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"cliente": "Ana"})
    assert e.value.codigo == "dialogo_repetido"


def test_el_clic_que_guarda_no_se_repite_si_queda_la_duda():
    p = Programa(); m = motor(p); n = []
    original = p.d.clic
    def clic(e, **k):
        if e[1] == "Guardar":
            n.append(1); original(e); raise RuntimeError("COM murió después del clic")
        return original(e, **k)
    p.d.clic = clic
    with pytest.raises(ErrorTarea):
        m.ejecutar({"cliente": "Ana"})
    assert n == [1] and m.comprometida


def test_si_no_alcanzo_a_tocar_si_se_repite():
    p = Programa(); m = motor(p); n = []; original = p.d.clic
    def clic(e, **k):
        if e[1] == "Guardar" and not n:
            n.append(1); raise NoSeToco("tapado")
        return original(e, **k)
    p.d.clic = clic
    assert m.ejecutar({"cliente": "Ana"})["numero"] == "F-1" and p.guardadas == ["Ana"]

    def nunca(e, **k):
        if e[1] == "Guardar": raise NoSeToco("tapado")
        return original(e, **k)
    p.d.clic = nunca
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"cliente": "Ana"})
    assert e.value.reintentable and not m.comprometida


def test_sin_constancia_no_se_guarda():
    p = Programa()
    def falla(): raise ErrorTarea("sin_conexion", "sin internet")
    m = motor(p, al_confirmar=falla)
    with pytest.raises(ErrorTarea):
        m.ejecutar({"cliente": "Ana"})
    assert p.guardadas == [] and not m.comprometida


def test_sin_confirma_se_cuida_desde_el_primer_clic():
    f = {"pasos": [{"accion": "clic", "en": E("Nuevo")}, {"accion": "clic", "en": E("No existe")}], "inicio": FLUJO["inicio"], "listo": E("Nuevo")}
    for extra, esperado in (({}, True), ({"repetible": True}, False)):
        m = motor(Programa(), {**f, **extra})
        with pytest.raises(ErrorTarea):
            m.ejecutar({})
        assert m.comprometida is esperado


def test_falta_dato_no_toca_nada_mas():
    p = Programa(); m = motor(p)
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({})
    assert e.value.codigo == "falta_dato" and not e.value.reintentable and p.guardadas == []


def test_dos_iguales_no_adivina():
    p = Programa(); m = motor(p); p.d.pantalla.append(VentanaFalsa(V + " 2", botones={"Nuevo": None}))
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"cliente": "Ana"})
    assert e.value.codigo == "ambiguo"


def test_condiciones_opcional_repetir_validar():
    p = Programa(); cuenta = {"n": 0}
    f = {"repetible": True, "inicio": FLUJO["inicio"], "listo": E("Nuevo"), "pasos": [
        {"accion": "clic", "en": E("Nada"), "opcional": True, "tiempo": 0},
        {"accion": "si", "valor": "{tipo}", "igual": "A", "entonces": [{"accion": "guardar", "guardar": "r", "valor": "es A"}],
         "sino": [{"accion": "guardar", "guardar": "r", "valor": "no es A"}]},
        {"accion": "repetir_hasta", "existe": E("Fin"), "maximo": 5, "pasos": [{"accion": "clic", "en": E("Más")}]},
        {"accion": "validar", "valor": "{r}", "patron": "es A"}]}
    m = motor(p, f)
    def mas(d):
        cuenta["n"] += 1
        if cuenta["n"] == 3: p.v.elementos["Fin"] = "1"
    p.v.botones["Más"] = mas
    assert m.ejecutar({"tipo": "A"}) == {"r": "es A"} and cuenta["n"] == 3
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"tipo": "B"})
    assert e.value.codigo == "validacion"


def test_detener_y_tiempo_maximo():
    p = Programa(); vivo = {"si": True}; m = motor(p, seguir=lambda: vivo["si"]); vivo["si"] = False
    with pytest.raises(Detenido):
        m.ejecutar({"cliente": "Ana"})
    m = motor(Programa(), {**FLUJO, "tiempo_maximo": 0.05, "pasos": [{"accion": "pausa", "segundos": 5}]})
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({})
    assert e.value.codigo == "tiempo_maximo"


@pytest.mark.parametrize("malo,dice", [
    ({}, "pasos"), ({"pasos": [{"accion": "clik"}]}, "clik"), ({"pasos": [{"accion": "clic"}]}, "«en»"),
    ({"pasos": [{"accion": "clic", "en": {"ventana": "x"}}]}, "al menos"),
    ({"pasos": [{"accion": "clic", "en": {"nombre": "re:("}}]}, "mal escrita"),
    ({"pasos": [{"accion": "escribir", "en": {"id": "a"}, "texto": "x", "confirma": True}]}, "confirma"),
    ({"pasos": [{"accion": "cerrar_programa", "proceso": "a & del *"}]}, "programa.exe"),
    ({"pasos": [], "vigilantes": [{"accion": "clic", "boton": "x"}]}, "ventana"),
])
def test_flujos_mal_escritos(malo, dice):
    with pytest.raises(ErrorFlujo, match=dice):
        validar(malo)


def test_archivos_de_flujos(tmp_path):
    f = Flujos(str(tmp_path)); f.guardar("Crear factura", FLUJO)
    assert f.nombres() == ["Crear factura"] and f.campos("Crear factura") == ["cliente"] and avisos(FLUJO) == []
    f.agregar_vigilante("Crear factura", {"ventana": "x", "accion": "cerrar"})
    assert len(f.leer("Crear factura")["vigilantes"]) == 1
    for malo in ("../x", "a/b", "", "c:\\x"):
        with pytest.raises(ErrorFlujo):
            f.guardar(malo, FLUJO)


def test_llaves_que_no_son_datos(tmp_path):
    f = Flujos(str(tmp_path)); f.guardar("x", {"repetible": True, "pasos": [
        {"accion": "teclas", "teclas": "{ENTER}", "ventana": "re:^Fact.{2,}$"}, {"accion": "validar", "valor": "{doc}", "patron": r"\d{4}"}]})
    assert f.campos("x") == ["doc"]
    p = Programa(); p.d.pantalla.append(VentanaFalsa(V))
    m = Motor(p.d, f.leer("x"), tiempo=0.1, intervalo=0.01, asentar=0); m.preparar(); assert m.ejecutar({"doc": "1234"}) == {}


def test_la_causa_es_el_dialogo_y_no_el_numero_vacio():
    p = Programa(); p.guardar = lambda d: p.dialogo(V, "Supera el cupo", ("Sí", "No"))
    m = motor(p, {**FLUJO, "pasos": FLUJO["pasos"][:3] + [{**FLUJO["pasos"][3], "tiempo_valor": 0.05}, {"accion": "validar", "valor": "{numero}"}]})
    with pytest.raises(ErrorTarea) as e:
        m.ejecutar({"cliente": "Ana"})
    assert e.value.codigo == "dialogo_desconocido" and "cupo" in e.value.mensaje and m.comprometida
