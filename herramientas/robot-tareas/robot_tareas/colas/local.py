"""Cola en este mismo PC (SQLite). No necesita internet."""
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager

from . import ESPERAS, ESTADOS

_TABLA = """
create table if not exists tareas(
  id text primary key, orden integer, flujo text not null, datos text not null, estado text not null default 'pendiente',
  prioridad integer not null default 0, clave text unique, intentos integer not null default 0,
  max_intentos integer not null default 3, comprometida integer not null default 0, pase text, robot text,
  vence real, proxima real not null default 0, resultado text, error text, codigo text,
  creada real not null, actualizada real not null);
create index if not exists tareas_estado on tareas(estado, prioridad desc, orden);
"""


class ColaLocal:
    nombre = "Este PC"

    def __init__(self, carpeta):
        self.ruta = os.path.join(carpeta, "tareas.db")
        with self._db() as db:
            db.executescript(_TABLA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.ruta, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("pragma journal_mode=wal")
            db.execute("pragma synchronous=full")        # aguanta un corte de luz
            yield db
        finally:
            db.close()

    @contextmanager
    def _cambio(self):
        with self._db() as db:
            db.execute("begin immediate")
            try:
                yield db
                db.execute("commit")
            except BaseException:
                db.execute("rollback")
                raise

    @staticmethod
    def _tarea(f):
        if not f:
            return None
        d = dict(f)
        d["datos"] = json.loads(d["datos"])
        d["resultado"] = json.loads(d["resultado"]) if d["resultado"] else None
        d["comprometida"] = bool(d["comprometida"])
        d.pop("orden", None)
        return d

    def tomar(self, robot, flujos, pase, minutos=5):
        ahora = time.time()
        if not flujos:
            return None
        with self._cambio() as db:
            f = db.execute("select * from tareas where pase=? and estado='en_proceso'", (pase,)).fetchone()
            if f:
                return self._tarea(f)
            db.execute("""update tareas set estado='atencion', codigo='interrumpida', actualizada=?,
                          error='El robot se interrumpió después de guardar. Revisa si quedó hecha.'
                          where estado='en_proceso' and vence<? and comprometida=1""", (ahora, ahora))
            db.execute("""update tareas set estado=case when intentos>=max_intentos then 'error' else 'pendiente' end,
                          codigo='interrumpida', error='El robot se interrumpió a mitad.', actualizada=?
                          where estado='en_proceso' and vence<?""", (ahora, ahora))
            f = db.execute(f"""select id from tareas where estado='pendiente' and proxima<=? and flujo in ({','.join('?' * len(flujos))})
                               order by prioridad desc, orden limit 1""", (ahora, *flujos)).fetchone()
            if not f:
                return None
            db.execute("""update tareas set estado='en_proceso', robot=?, pase=?, vence=?, intentos=intentos+1, comprometida=0,
                          actualizada=? where id=?""", (robot, pase, ahora + minutos * 60, ahora, f["id"]))
            return self._tarea(db.execute("select * from tareas where id=?", (f["id"],)).fetchone())

    def latido(self, id, pase, minutos=5):
        with self._cambio() as db:
            return db.execute("update tareas set vence=? where id=? and pase=? and estado='en_proceso'",
                              (time.time() + minutos * 60, id, pase)).rowcount == 1

    def comprometer(self, id, pase):
        with self._cambio() as db:
            return db.execute("update tareas set comprometida=1, actualizada=? where id=? and pase=? and estado='en_proceso'",
                              (time.time(), id, pase)).rowcount == 1

    def terminar(self, id, pase, estado, resultado=None, error=None, codigo=None):
        ahora = time.time()
        with self._cambio() as db:
            f = db.execute("select * from tareas where id=? and pase=?", (id, pase)).fetchone()
            if not f:
                return None                          # otro la tomó después: su resultado manda
            if f["estado"] not in ("en_proceso", "atencion", "pendiente") or (f["estado"] != "en_proceso" and f["codigo"] != "interrumpida"):
                return f["estado"]                   # ya se había avisado
            proxima = f["proxima"]
            if estado == "reintentar":
                n = f["intentos"]
                estado = "error" if n >= f["max_intentos"] else "pendiente"
                proxima = ahora + ESPERAS[min(n, len(ESPERAS)) - 1]
            db.execute("""update tareas set estado=?, resultado=?, error=?, codigo=?, proxima=?, vence=null, actualizada=?,
                          comprometida=case when ?='pendiente' then 0 else comprometida end where id=?""",
                       (estado, json.dumps(resultado, ensure_ascii=False) if resultado is not None else None, error, codigo, proxima,
                        ahora, estado, id))
            return estado

    def agregar(self, tareas):
        ahora, nuevas = time.time(), 0
        with self._cambio() as db:
            orden = db.execute("select coalesce(max(orden),0) from tareas").fetchone()[0]
            for t in tareas:
                orden += 1
                nuevas += db.execute("""insert into tareas(id, orden, flujo, datos, prioridad, clave, max_intentos, creada, actualizada)
                                        values(?,?,?,?,?,?,?,?,?) on conflict(clave) do nothing""",
                                     (str(uuid.uuid4()), orden, t["flujo"], json.dumps(t.get("datos") or {}, ensure_ascii=False),
                                      int(t.get("prioridad") or 0), t.get("clave") or None, int(t.get("max_intentos") or 3), ahora, ahora)).rowcount
        return nuevas

    def listar(self, estado=None, buscar=None, limite=200):
        with self._db() as db:
            q, a = "select * from tareas where 1=1", []
            if estado:
                q += " and estado=?"; a.append(estado)
            if buscar:
                limpio = buscar.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                q += " and (datos like ? escape '\\' or flujo like ? escape '\\' or coalesce(error,'') like ? escape '\\')"
                a += [f"%{limpio}%"] * 3
            q += " order by actualizada desc, orden limit ?"
            return [self._tarea(f) for f in db.execute(q, (*a, limite))]

    def contar(self):
        with self._db() as db:
            r = {e: 0 for e in ESTADOS}
            r.update({f[0]: f[1] for f in db.execute("select estado, count(*) from tareas group by estado")})
            return r

    def cambiar(self, id, accion):
        nuevo = {"reintentar": "pendiente", "hecha": "hecha", "descartar": "saltada"}[accion]
        with self._cambio() as db:
            return db.execute("""update tareas set estado=?, intentos=case when ?='pendiente' then 0 else intentos end, comprometida=0,
                                 proxima=0, pase=null, codigo='a_mano', error=case when ?='pendiente' then null else error end, actualizada=?
                                 where id=? and estado not in ('en_proceso', ?)""",
                              (nuevo, nuevo, nuevo, time.time(), id, nuevo)).rowcount == 1
