"""Supabase de mentira: un Postgres de verdad con supabase.sql instalado, y un servidor que traduce /rpc/x a la función x."""
import glob
import json
import os
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = """
create role anon; create role authenticated; create schema auth;
create table auth.users(id uuid primary key);
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.uid', true), '')::uuid $$;
grant usage on schema auth, public to anon, authenticated; grant execute on function auth.uid() to anon, authenticated;
"""
MIEMBRO, EXTRANO = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


def binarios():
    r = sorted(glob.glob("/usr/lib/postgresql/*/bin"))
    return r[-1] if r else None


class SupabaseFalso:
    def __init__(self):
        import psycopg
        self.psycopg = psycopg
        bin_ = binarios()
        self.dir = tempfile.mkdtemp()
        como = []
        if os.geteuid() == 0:
            subprocess.run(["chown", "postgres", self.dir], check=True)
            como = ["runuser", "-u", "postgres", "--"]
        self.como, self.bin = como, bin_
        subprocess.run([*como, f"{bin_}/initdb", "-D", f"{self.dir}/d", "-A", "trust", "-U", "postgres"], check=True, capture_output=True, cwd="/")
        subprocess.run([*como, f"{bin_}/pg_ctl", "-D", f"{self.dir}/d", "-w", "-o", f"-k {self.dir} -h ''", "-l", f"{self.dir}/log", "start"],
                       check=True, capture_output=True, cwd="/")
        self.con = f"host={self.dir} user=postgres dbname=postgres"
        sql = open(os.path.join(os.path.dirname(__file__), "../supabase/supabase.sql"), encoding="utf-8").read()
        self.sql(BASE)
        self.sql(sql)
        self.sql(sql)                 # se puede correr dos veces
        self.sql(f"insert into auth.users values ('{MIEMBRO}'),('{EXTRANO}'); insert into public.robot_miembros values ('{MIEMBRO}')")
        yo = self

        class M(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                codigo, r = yo.atender(self.path, cuerpo, self.headers)
                b = json.dumps(r).encode()
                self.send_response(codigo); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), M)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        self.token = "t1"

    def atender(self, ruta, cuerpo, cab):
        if ruta.startswith("/auth/"):
            if cuerpo["password"] != "buena":
                return 400, {"error": "invalid"}
            self.uid = MIEMBRO if cuerpo["email"] == "robot@x.co" else EXTRANO
            return 200, {"access_token": self.token, "expires_in": 3600}
        if cab["Authorization"] != "Bearer " + self.token:
            return 401, {"message": "JWT expired"}
        f = ruta.rsplit("/", 1)[1]
        tipos = {"p_datos": "jsonb", "p_resultado": "jsonb", "p_tareas": "jsonb", "p_id": "uuid", "p_pase": "uuid", "p_flujos": "text[]",
                 "p_minutos": "numeric", "p_limite": "int"}
        args = ", ".join(f"{k} => %({k})s::{tipos.get(k, 'text')}" for k in cuerpo)
        vals = {k: (json.dumps(v) if tipos.get(k) == "jsonb" and v is not None else v) for k, v in cuerpo.items()}
        try:
            with self.psycopg.connect(self.con) as c:
                c.execute("select set_config('request.uid', %s, true)", (self.uid,))
                c.execute("set local role authenticated")
                return 200, c.execute(f"select to_jsonb(public.{f}({args}))", vals).fetchone()[0]
        except self.psycopg.Error as e:
            return 403 if e.sqlstate == "42501" else 400, {"message": str(e)}

    def sql(self, q):
        with self.psycopg.connect(self.con, autocommit=True) as c:
            r = c.execute(q)
            return r.fetchall() if r.description else None

    def cerrar(self):
        self.http.shutdown()
        subprocess.run([*self.como, f"{self.bin}/pg_ctl", "-D", f"{self.dir}/d", "-m", "immediate", "stop"], capture_output=True, cwd="/")
