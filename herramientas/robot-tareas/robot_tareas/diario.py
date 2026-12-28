"""El diario del robot: en qué va cada tarea, escrito en disco ANTES de hacerla.

Si se va la luz, al volver se lee y se sabe qué pasó:
  pidiendo       se preguntó por una tarea; se vuelve a preguntar con el mismo pase
  tomada         se empezó pero no se había guardado nada → se puede repetir
  comprometida   ya se iba a dar (o se dio) clic en Guardar → la revisa una persona
  por_avisar     se terminó, falta avisarle a la cola (no había internet)
"""
import json
import os
import sqlite3
import time
from contextlib import contextmanager


class Diario:
    def __init__(self, carpeta):
        self.ruta = os.path.join(carpeta, "diario.db")
        with self._db() as db:
            db.execute("create table if not exists diario(pase text primary key, id text, etapa text not null, aviso text, cuando real not null)")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.ruta, timeout=30, isolation_level=None)
        try:
            db.execute("pragma synchronous=full")
            yield db
        finally:
            db.close()

    def anotar(self, pase, etapa, id=None, aviso=None):
        with self._db() as db:
            db.execute("""insert into diario values(?,?,?,?,?) on conflict(pase) do update set
                          id=coalesce(excluded.id, id), etapa=excluded.etapa, aviso=excluded.aviso, cuando=excluded.cuando""",
                       (pase, id, etapa, json.dumps(aviso, ensure_ascii=False) if aviso is not None else None, time.time()))

    def borrar(self, pase):
        with self._db() as db:
            db.execute("delete from diario where pase=?", (pase,))

    def en(self, *etapas):
        with self._db() as db:
            q = f"select pase, id, etapa, aviso from diario where etapa in ({','.join('?' * len(etapas))}) order by cuando"
            return [{"pase": f[0], "id": f[1], "etapa": f[2], "aviso": json.loads(f[3]) if f[3] else None} for f in db.execute(q, etapas)]
