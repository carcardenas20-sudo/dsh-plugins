// Google Sheets de mentira: corre el Codigo.gs de verdad contra una hoja en memoria. node hoja_falsa.cjs → imprime el puerto
const http = require('http'), fs = require('fs'), path = require('path'), vm = require('vm'), crypto = require('crypto')
const celdas = []
const ver = v => (String(v).startsWith("'") ? String(v).slice(1) : String(v ?? ''))
const rango = (f, c, nf = 1, nc = 1) => ({
  setValues (vs) { if (vs.length !== nf || vs.some(x => x.length !== nc)) throw new Error('tamaño del rango'); vs.forEach((fila, i) => fila.forEach((v, j) => { (celdas[f - 1 + i] ??= [])[c - 1 + j] = ver(v) })); return this },
  setValue (v) { (celdas[f - 1] ??= [])[c - 1] = ver(v); return this },
  setNumberFormat () { return this }, setFontWeight () { return this }
})
const hoja = {
  getLastRow: () => celdas.length, getMaxRows: () => 1000, getMaxColumns: () => 26, setFrozenRows () {}, getRange: rango,
  getDataRange: () => ({ getDisplayValues: () => { const n = Math.max(...celdas.map(f => f.length)); return celdas.map(f => Array.from({ length: n }, (_, i) => f[i] ?? '')) } })
}
let existe = false; const props = {}
const ctx = vm.createContext({
  SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: () => existe ? hoja : null, insertSheet: () => { existe = true; return hoja } }), flush () {} },
  PropertiesService: { getScriptProperties: () => ({ getProperty: k => props[k] ?? null, setProperty: (k, v) => { props[k] = v } }) },
  Utilities: { getUuid: () => crypto.randomUUID() }, Logger: { log () {} },
  LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock () {} }) },
  ContentService: { MimeType: { JSON: 'application/json' }, createTextOutput: t => ({ t, setMimeType () { return this } }) }
})
vm.runInContext(fs.readFileSync(path.join(__dirname, '../google-sheets/Codigo.gs'), 'utf8'), ctx)
ctx.instalar()
http.createServer((q, r) => {
  let b = ''; q.on('data', d => { b += d }).on('end', () => {
    if (q.url === '/celdas') return r.end(JSON.stringify(celdas))
    if (q.url === '/fila') { const o = JSON.parse(b); for (const k in o) if (!celdas[0].includes(k)) celdas[0].push(k); celdas.push(celdas[0].map(k => o[k] ?? '')); return r.end('{}') }
    if (q.url === '/atrasar') { const i = celdas[0].indexOf(JSON.parse(b).col); celdas.slice(1).forEach(f => { if (f[i]) f[i] = '2020-01-01T00:00:00Z' }); return r.end('{}') }
    r.end(ctx.doPost({ postData: { contents: b } }).t)
  })
}).listen(0, '127.0.0.1', function () { console.log(this.address().port + ' ' + props.TOKEN) })
