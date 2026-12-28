/**
 * Cola del robot de tareas en Google Sheets.
 *
 * En la hoja «Tareas», las columnas de la izquierda las maneja el robot. TODAS las demás columnas que agregues
 * (cliente, valor, fecha…) son los datos de la tarea: el nombre de la columna es el {campo} del flujo.
 *
 * Para crear una tarea basta con escribir una fila: el flujo y sus datos. Si «estado» está vacío, cuenta como pendiente.
 */
var HOJA = 'Tareas';
var FIJAS = ['estado', 'flujo', 'error', 'resultado', 'id', 'clave', 'prioridad', 'intentos', 'max_intentos', 'comprometida',
             'pase', 'robot', 'vence', 'proxima', 'codigo', 'creada', 'actualizada'];
var ESPERAS = [30, 120, 600];

/** Corre esta función UNA vez. Crea la hoja y muestra la clave que se copia en el robot. */
function instalar() {
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var hoja = libro.getSheetByName(HOJA) || libro.insertSheet(HOJA);
  if (hoja.getLastRow() === 0) {
    hoja.getRange(1, 1, 1, FIJAS.length).setValues([FIJAS]).setFontWeight('bold');
    hoja.setFrozenRows(1);
  }
  hoja.getRange(1, 1, hoja.getMaxRows(), hoja.getMaxColumns()).setNumberFormat('@'); // todo como texto: 00123 no se vuelve 123
  var props = PropertiesService.getScriptProperties();
  if (!props.getProperty('TOKEN')) props.setProperty('TOKEN', Utilities.getUuid() + Utilities.getUuid());
  Logger.log('Clave para el robot: ' + props.getProperty('TOKEN'));
}

function doPost(e) {
  var salida;
  try {
    var p = JSON.parse(e.postData.contents);
    var token = PropertiesService.getScriptProperties().getProperty('TOKEN');
    if (!token || p.token !== token) throw new Error('la clave no coincide');
    if (!ACCIONES.hasOwnProperty(p.accion)) throw new Error('acción desconocida');
    var candado = LockService.getScriptLock();
    if (!candado.tryLock(25000)) throw new Error('la hoja está ocupada');
    try {
      salida = { ok: true, valor: ACCIONES[p.accion](new Tabla(), p) };
      SpreadsheetApp.flush();
    } finally {
      candado.releaseLock();
    }
  } catch (err) {
    salida = { ok: false, error: String(err.message || err) };
  }
  return ContentService.createTextOutput(JSON.stringify(salida)).setMimeType(ContentService.MimeType.JSON);
}

/** Lee la hoja entera una vez y escribe solo las celdas que cambian. */
function Tabla() {
  this.hoja = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(HOJA);
  if (!this.hoja) throw new Error('falta correr «instalar»');
  var todo = this.hoja.getDataRange().getDisplayValues();
  this.columnas = todo[0].map(function (c) { return String(c).trim(); });
  this.filas = todo.slice(1).map(function (celdas, i) { return { n: i + 2, celdas: celdas }; });
  var faltan = FIJAS.filter(function (c) { return this.columnas.indexOf(c) < 0; }, this);
  if (faltan.length) throw new Error('a la hoja le faltan las columnas: ' + faltan.join(', '));
}
Tabla.prototype.ver = function (f, col) { return String(f.celdas[this.columnas.indexOf(col)] || '').trim(); };
Tabla.prototype.poner = function (f, cambios) {
  for (var col in cambios) {
    var i = this.columnas.indexOf(col);
    var v = texto(cambios[col]);
    if (String(f.celdas[i] || '') === v) continue;
    f.celdas[i] = v;
    this.hoja.getRange(f.n, i + 1).setNumberFormat('@').setValue(v);
  }
};
Tabla.prototype.estado = function (f) { return this.ver(f, 'estado').toLowerCase() || 'pendiente'; };
Tabla.prototype.vacia = function (f) { return !this.ver(f, 'flujo'); };
Tabla.prototype.por = function (id, pase) {
  for (var i = 0; i < this.filas.length; i++) {
    var f = this.filas[i];
    if (this.ver(f, 'id') === id && (pase === undefined || (pase && this.ver(f, 'pase') === pase))) return f;
  }
  return null;
};
Tabla.prototype.tarea = function (f) {
  var datos = {}, self = this;
  this.columnas.forEach(function (c, i) {
    if (c && FIJAS.indexOf(c) < 0 && String(f.celdas[i] || '') !== '') datos[c] = String(f.celdas[i]);
  });
  var r = null;
  try { r = self.ver(f, 'resultado') ? JSON.parse(self.ver(f, 'resultado')) : null; } catch (e) { r = { texto: self.ver(f, 'resultado') }; }
  return {
    id: this.ver(f, 'id') || null, flujo: this.ver(f, 'flujo'), datos: datos, estado: this.estado(f), clave: this.ver(f, 'clave') || null,
    prioridad: Number(this.ver(f, 'prioridad')) || 0, intentos: Number(this.ver(f, 'intentos')) || 0, max_intentos: maximo(this, f),
    comprometida: this.ver(f, 'comprometida') === 'si', pase: this.ver(f, 'pase') || null, robot: this.ver(f, 'robot') || null,
    resultado: r, error: this.ver(f, 'error') || null, codigo: this.ver(f, 'codigo') || null, creada: this.ver(f, 'creada') || null,
    actualizada: this.ver(f, 'actualizada') || null
  };
};

/** Un dato que empieza por = se volvería fórmula. El apóstrofo le dice a Google que es texto. */
function texto(v) {
  if (v === null || v === undefined) return '';
  var s = typeof v === 'object' ? JSON.stringify(v) : String(v);
  return /^=/.test(s) ? "'" + s : s;
}
function maximo(t, f) { return Number(t.ver(f, 'max_intentos')) || 3; }
function iso(segundos) { return new Date(Date.now() + (segundos || 0) * 1000).toISOString(); }
function paso(t, f, col) { var v = Date.parse(t.ver(f, col)); return isNaN(v) || v <= Date.now(); }

var ACCIONES = {
  tomar: function (t, p) {
    var i, f, mejor = null;
    for (i = 0; i < t.filas.length; i++) {
      f = t.filas[i];
      if (t.estado(f) === 'en_proceso' && t.ver(f, 'pase') === p.pase) return t.tarea(f);
    }
    for (i = 0; i < t.filas.length; i++) {
      f = t.filas[i];
      if (t.vacia(f)) continue;
      if (t.estado(f) === 'en_proceso' && paso(t, f, 'vence')) {
        var com = t.ver(f, 'comprometida') === 'si';
        t.poner(f, { estado: com ? 'atencion' : (Number(t.ver(f, 'intentos')) >= maximo(t, f) ? 'error' : 'pendiente'), codigo: 'interrumpida',
          error: com ? 'El robot se interrumpió después de guardar. Revisa si quedó hecha.' : 'El robot se interrumpió a mitad.', actualizada: iso() });
      }
      if (t.estado(f) !== 'pendiente' || p.flujos.indexOf(t.ver(f, 'flujo')) < 0 || !paso(t, f, 'proxima')) continue;
      if (!mejor || (Number(t.ver(f, 'prioridad')) || 0) > (Number(t.ver(mejor, 'prioridad')) || 0)) mejor = f;
    }
    if (!mejor) return null;
    // Una fila copiada y pegada trae el id de la otra: se le da uno propio.
    var id = t.ver(mejor, 'id');
    var repetido = t.filas.some(function (o) { return o !== mejor && id && t.ver(o, 'id') === id; });
    t.poner(mejor, { id: id && !repetido ? id : Utilities.getUuid(), estado: 'en_proceso', robot: p.robot, pase: p.pase, comprometida: '',
      vence: iso(p.minutos * 60), intentos: (Number(t.ver(mejor, 'intentos')) || 0) + 1, creada: t.ver(mejor, 'creada') || iso(), actualizada: iso() });
    return t.tarea(mejor);
  },
  latido: function (t, p) {
    var f = t.por(p.id, p.pase);
    if (!f || t.estado(f) !== 'en_proceso') return false;
    t.poner(f, { vence: iso(p.minutos * 60) });
    return true;
  },
  comprometer: function (t, p) {
    var f = t.por(p.id, p.pase);
    if (!f || t.estado(f) !== 'en_proceso') return false;
    t.poner(f, { comprometida: 'si', actualizada: iso() });
    return true;
  },
  terminar: function (t, p) {
    var f = t.por(p.id, p.pase);
    if (!f) return null;
    var actual = t.estado(f), estado = p.estado, n = Number(t.ver(f, 'intentos')) || 1, cambios = {};
    if (['hecha', 'saltada', 'error', 'atencion', 'reintentar'].indexOf(estado) < 0) throw new Error('estado no válido');
    if (actual !== 'en_proceso' && !(['atencion', 'pendiente'].indexOf(actual) >= 0 && t.ver(f, 'codigo') === 'interrumpida')) return actual;
    if (estado === 'reintentar') {
      estado = n >= maximo(t, f) ? 'error' : 'pendiente';
      cambios.proxima = iso(ESPERAS[Math.min(n, 3) - 1]);
    }
    if (estado === 'pendiente') cambios.comprometida = '';
    cambios.estado = estado; cambios.resultado = p.resultado; cambios.error = p.error; cambios.codigo = p.codigo;
    cambios.vence = ''; cambios.actualizada = iso();
    t.poner(f, cambios);
    return estado;
  },
  agregar: function (t, p) {
    var claves = {}, nuevas = [];
    t.filas.forEach(function (f) { var c = t.ver(f, 'clave'); if (c) claves[c] = true; });
    p.tareas.forEach(function (x) {
      for (var c in x.datos || {}) {
        if (FIJAS.indexOf(c) >= 0) throw new Error('un dato no se puede llamar «' + c + '»: ese nombre lo usa el robot');
        if (t.columnas.indexOf(c) < 0) {
          t.columnas.push(c);
          t.hoja.getRange(1, t.columnas.length).setNumberFormat('@').setValue(texto(c)).setFontWeight('bold');
        }
      }
    });
    p.tareas.forEach(function (x) {
      if (x.clave && claves[x.clave]) return;
      if (x.clave) claves[x.clave] = true;
      var fijos = { id: Utilities.getUuid(), estado: 'pendiente', flujo: x.flujo, clave: x.clave, prioridad: x.prioridad || 0,
        max_intentos: x.max_intentos || 3, intentos: 0, creada: iso(), actualizada: iso() };
      nuevas.push(t.columnas.map(function (c) { return texto(FIJAS.indexOf(c) >= 0 ? fijos[c] : (x.datos || {})[c]); }));
    });
    if (nuevas.length) t.hoja.getRange(t.hoja.getLastRow() + 1, 1, nuevas.length, t.columnas.length).setNumberFormat('@').setValues(nuevas);
    return nuevas.length;
  },
  listar: function (t, p) {
    var b = String(p.buscar || '').toLowerCase();
    return t.filas.filter(function (f) {
      return !t.vacia(f) && (!p.estado || t.estado(f) === p.estado) && (!b || f.celdas.join(' ').toLowerCase().indexOf(b) >= 0);
    }).map(function (f) { return t.tarea(f); }).sort(function (a, c) {
      return String(c.actualizada || '').localeCompare(String(a.actualizada || ''));
    }).slice(0, p.limite || 200);
  },
  contar: function (t) {
    var r = {};
    t.filas.forEach(function (f) { if (!t.vacia(f)) r[t.estado(f)] = (r[t.estado(f)] || 0) + 1; });
    return r;
  },
  cambiar: function (t, p) {
    var nuevo = { reintentar: 'pendiente', hecha: 'hecha', descartar: 'saltada' }[p.cambio], f = t.por(p.id);
    if (!nuevo) throw new Error('acción no válida');
    if (!f || t.estado(f) === 'en_proceso' || t.estado(f) === nuevo) return false;
    var c = { estado: nuevo, comprometida: '', proxima: '', pase: '', codigo: 'a_mano', actualizada: iso() };
    if (nuevo === 'pendiente') { c.intentos = 0; c.error = ''; }
    t.poner(f, c);
    return true;
  }
};
