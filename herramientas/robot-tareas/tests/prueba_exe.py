"""Prueba el .exe ya armado, como lo va a usar la persona."""
import json
import os
import subprocess
import sys
import time
import urllib.request

exe, carpeta = sys.argv[1], sys.argv[2]
os.makedirs(carpeta, exist_ok=True); os.environ["ROBOT_CARPETA"] = carpeta


def registro():
    for f in ("robot.log", "cuidador.log"):
        r = os.path.join(carpeta, "registro", f)
        if os.path.exists(r): print("---", f); print(open(r, encoding="utf-8").read()[-4000:])


def esperar(f, segundos=40):
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            r = f()
            if r: return r
        except Exception as e: error = e
        time.sleep(0.5)
    registro(); raise SystemExit(f"no llegó: {locals().get('error')}")


def pids():
    s = subprocess.run(["wmic", "process", "where", "name='RobotDeTareas.exe'", "get", "ProcessId,CommandLine", "/format:csv"], capture_output=True, text=True)
    if s.returncode or "RobotDeTareas" not in s.stdout:
        s = subprocess.run(["powershell", "-c", "Get-CimInstance Win32_Process -Filter \"name='RobotDeTareas.exe'\" | % { $_.CommandLine + ',' + $_.ProcessId }"], capture_output=True, text=True)
    return [(l.rsplit(",", 1)[1].strip(), l) for l in s.stdout.splitlines() if "RobotDeTareas.exe" in l]


r = subprocess.run([exe, "--revisar"], timeout=120)
if r.returncode: registro(); raise SystemExit("--revisar falló")
print("revisar: bien")
p = subprocess.Popen([exe, "--fondo"])
panel = os.path.join(carpeta, "panel.json")


def api(ruta, cuerpo=None):
    url = json.load(open(panel))["url"]; cab = {"Origin": url.split("/r/")[0]}
    return json.load(urllib.request.urlopen(urllib.request.Request(url + "api/" + ruta, None if cuerpo is None else json.dumps(cuerpo).encode(), cab), timeout=10))["valor"]


print("estado:", esperar(lambda: api("estado"))["situacion"])
api("robot", {"que": "iniciar"}); esperar(lambda: api("estado")["situacion"] == "esperando")
assert subprocess.run([exe, "--fondo"], timeout=60).returncode == 0, "el segundo debe salir solo"
trabaja = [i for i, l in pids() if "--trabajar" in l]; assert len(trabaja) == 1, pids()
subprocess.run(["taskkill", "/PID", trabaja[0], "/F"], check=True, capture_output=True)
esperar(lambda: [i for i, l in pids() if "--trabajar" in l and i != trabaja[0]])
esperar(lambda: api("estado")["situacion"] == "esperando"); print("se cayó, se levantó solo y siguió trabajando")
api("inicio_windows", {"si": True}); assert api("config")["inicio_windows"]; api("inicio_windows", {"si": False}); assert not api("config")["inicio_windows"]
subprocess.run(["taskkill", "/IM", "RobotDeTareas.exe", "/F"], capture_output=True); registro(); print("todo bien")
