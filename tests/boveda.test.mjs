// dsh-boveda: núcleo (enlaces, etiquetas, retroenlaces, búsqueda, renombrar), herramientas del agente,
// recuerdo automático y servidor de la interfaz (seguridad y API).
import assert from 'node:assert/strict'
import { mkdtemp, readFile, writeFile, readdir } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { Boveda, analizar, cambiarSeccion, separarFrontmatter } from '../plugins/dsh-boveda/nucleo.js'
import { apply, sinSecretos } from '../plugins/dsh-boveda/index.js'

const tmp = await mkdtemp(path.join(os.tmpdir(), 'boveda-'))

// ---------- núcleo ----------
const n = analizar('x.md', '---\ntags: [a, b]\naliases:\n  - Equis\n---\n# X\n[[Uno]] [[Dos|alias]] [[Tres#Parte]] ![[foto.png]] #c #d/e #123\n```\n[[NoCuenta]] #noetiqueta\n```\n`[[tampoco]]`\n## Pendientes\n- [ ] uno\n- [x] dos\n')
assert.deepEqual(n.enlaces.map((e) => e.destino), ['Uno', 'Dos', 'Tres', 'foto.png'])
assert.deepEqual(n.enlaces[2].encabezado, 'Parte'); assert.equal(n.enlaces[3].incrustado, true)
assert.deepEqual(n.etiquetas.sort(), ['a', 'b', 'c', 'd/e']); assert.deepEqual(n.alias, ['Equis'])
assert.deepEqual(n.tareas.map((t) => [t.texto, t.hecha]), [['uno', false], ['dos', true]])
assert.equal(cambiarSeccion('# A\n## Decisiones\n- a\n## Otra\nz\n', 'Decisiones', '- b'), '# A\n## Decisiones\n- b\n\n## Otra\nz\n')
assert.match(cambiarSeccion('# A\n', 'Nueva', 'x'), /## Nueva\nx\n$/)

const b = new Boveda(path.join(tmp, 'b1'))
await b.asegurar()
assert.ok((await b.listarArchivos()).includes('Inicio.md'), 'la bóveda nueva trae Inicio y plantillas')
await b.guardar('Proyectos/academia.md', '---\ntags: [proyecto]\naliases: [Suzuka]\n---\n# Academia\nUsa [[Supabase]] y [[Errores/RLS bloquea insert|el error]].\n')
await b.guardar('Errores/RLS bloquea insert.md', '# RLS bloquea insert\nSíntoma: 403 al insertar en Supabase. Visto en [[Suzuka]]. #error #supabase\n')
await b.guardar('Supabase.md', '# Supabase\nBase en la nube. La academia la usa.\n')
const retro = await b.retroenlaces('Proyectos/academia.md')
assert.deepEqual(retro.enlaces.map((x) => x.ruta), ['Errores/RLS bloquea insert.md'], 'retroenlace por alias')
assert.deepEqual(retro.menciones.map((x) => x.ruta), ['Supabase.md'], 'mención sin enlace')
const bus = await b.buscar('error 403 insertar')
assert.equal(bus[0].ruta, 'Errores/RLS bloquea insert.md')
assert.ok(!(await b.buscar('proyecto decisiones')).some((x) => x.ruta.startsWith('Plantillas/')), 'las plantillas no salen en búsquedas')
assert.deepEqual((await b.buscar('', { etiqueta: 'supabase' })).map((x) => x.ruta), ['Errores/RLS bloquea insert.md'])
const m = await b.mover('Errores/RLS bloquea insert.md', 'Conocimiento/RLS 403.md')
assert.deepEqual(m.actualizadas, ['Proyectos/academia.md'])
assert.match((await b.leer('Proyectos/academia.md')).texto, /\[\[RLS 403\|el error\]\]/, 'el enlace se actualiza y conserva el alias')
assert.equal((await b.historial('Proyectos/academia.md')).length, 1, 'versión anterior en el historial')
await assert.rejects(b.guardar('Supabase.md', 'x', { mtimeBase: 1 }), (e) => e.code === 'CONFLICTO')
assert.throws(() => b.abs('../fuera.md'), /fuera de la bóveda/)
await b.borrar('Supabase.md')
assert.ok((await readdir(path.join(b.raiz, '.boveda', 'papelera'))).length === 1, 'borrar = papelera')

// ---------- herramientas, recuerdo y servidor (con un Harness simulado) ----------
const tools = {}
const hooks = {}
const secciones = []
const proyecto = path.join(tmp, 'proyectos', 'textiles')
const ctx = {
  tools: { register: (t) => (tools[t.name] = t) },
  systemPrompt: { section: (s) => secciones.push(s) },
  workingDirectory: { ensure: async () => proyecto },
  on: (n, fn) => (hooks[n] = fn),
}
apply(ctx, { carpeta: path.join(tmp, 'b2'), puerto: 0 })
assert.equal(secciones[0].name, 'boveda'); assert.match(secciones[0].text, /boveda_buscar/)
const agente = {}
const correr = (n, a) => tools[n].execute(a, { agent: agente })

assert.match(await correr('boveda_escribir', { nota: 'Proyectos/textiles', contenido: '- Se usa Supabase en us-east-1', modo: 'seccion', seccion: 'Decisiones' }), /Creé \[\[Proyectos\/textiles\]\]/)
const proy = await readFile(path.join(tmp, 'b2', 'Proyectos', 'textiles.md'), 'utf8')
assert.match(proy, /## Qué es[\s\S]*## Decisiones\n- Se usa Supabase en us-east-1/, 'la nota del proyecto nace con la plantilla de proyecto')
await correr('boveda_escribir', { nota: 'Conocimiento/Corte de tela', contenido: 'El rendimiento del corte se calcula por [[Ficha técnica]]. Clave api_key=sk-live-abcdefghijklmnopqrstu', modo: 'crear', etiquetas: ['confeccion'] })
const corte = await readFile(path.join(tmp, 'b2', 'Conocimiento', 'Corte de tela.md'), 'utf8')
assert.match(corte, /tags:\n  - confeccion/); assert.doesNotMatch(corte, /sk-live/, 'nunca guarda claves')
await assert.rejects(correr('boveda_escribir', { nota: 'Conocimiento/Corte de tela', contenido: 'x', modo: 'crear' }), /Ya existe/)
assert.match(await correr('boveda_buscar', { consulta: 'rendimiento corte' }), /Conocimiento\/Corte de tela/)
const leida = await correr('boveda_leer', { nota: 'corte de tela' })
assert.match(leida, /Enlaza a: \[\[Ficha técnica\]\] \(no existe aún\)/)
await assert.rejects(correr('boveda_leer', { nota: 'Corte de tel' }), /Parecidas: Corte de tela/)
assert.match(await correr('boveda_diario', { texto: 'Terminé el plugin de bóveda en [[Proyectos/textiles]]' }), /Anotado en \[\[Diario\/\d{4}-\d{2}-\d{2}\]\]/)
await correr('boveda_diario', { texto: 'Segunda línea' })
const diario = await correr('boveda_diario', {})
assert.match(diario, /## Hoy\n- \d\d:\d\d Terminé[^\n]*\n- \d\d:\d\d Segunda línea/)
await correr('boveda_escribir', { nota: 'Proyectos/textiles', contenido: '- [ ] Probar en Windows\n- [ ] Hacer instalador', modo: 'seccion', seccion: 'Pendientes' })
assert.match(await correr('boveda_tareas', {}), /Probar en Windows[\s\S]*Hacer instalador/)
assert.match(await correr('boveda_tareas', { marcar: { nota: 'textiles', texto: 'probar en windows' } }), /\[x\] Probar en Windows/)
assert.doesNotMatch(await correr('boveda_tareas', {}), /Probar en Windows/)
assert.match(await correr('boveda_mapa', {}), /notas[\s\S]*Enlaces a notas que no existen: .*Ficha técnica/)
assert.match(await correr('boveda_mapa', { nota: 'textiles' }), /conecta con/)
assert.match(await correr('boveda_mover', { nota: 'Corte de tela', a: 'Confección/Corte de tela' }), /Movida a \[\[Confección\/Corte de tela\]\]/)

// recuerdo automático: nota del proyecto la primera vez + notas relacionadas, sin repetir
const msg = (t) => ({ role: 'user', source: { kind: 'user' }, content: [{ type: 'text', text: t }] })
const paso = (t) => hooks['agent/pre-step']({ agent: agente }, async () => ({ kind: 'enter', messages: [msg(t)] }))
let d = await paso('cómo calculo el rendimiento del corte de tela?')
assert.equal(d.messages.length, 2); assert.equal(d.messages[0].source.kind, 'dsh-boveda')
const rec = d.messages[0].content[0].text
assert.match(rec, /Proyectos\/textiles\]\] \(nota de este proyecto\)/); assert.match(rec, /Corte de tela/)
d = await paso('y el rendimiento del corte otra vez')
assert.equal(d.messages.length, 1, 'no repite lo que ya pasó en esta conversación')

// servidor: solo con clave y desde 127.0.0.1
const url = (await correr('boveda_abrir', {})).match(/http:\/\/\S+/)[0]
const base = url.replace(/#.*$/, '')
const html = await (await fetch(base)).text()
assert.match(html, /<title>Bóveda<\/title>/); assert.doesNotMatch(html, /__API__/)
assert.equal((await fetch(new URL('/b/otra-clave/', base))).status, 404)
const arbol = await (await fetch(base + 'api/arbol')).json()
assert.ok(arbol.notas.some((x) => x.ruta === 'Confección/Corte de tela.md'))
const nota = await (await fetch(base + 'api/nota?ruta=' + encodeURIComponent('Proyectos/textiles.md'))).json()
assert.ok(nota.texto.includes('Pendientes'))
const put = await fetch(base + 'api/nota', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ruta: 'Proyectos/textiles.md', texto: nota.texto + '\nEditado desde la interfaz.\n', mtimeBase: nota.mtime }) })
assert.equal(put.status, 200)
const viejo = await fetch(base + 'api/nota', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ruta: 'Proyectos/textiles.md', texto: 'pisar', mtimeBase: nota.mtime }) })
assert.equal(viejo.status, 409, 'si cambió mientras se editaba, no se pisa')
const ajeno = await fetch(base + 'api/nota', { method: 'PUT', headers: { 'content-type': 'application/json', origin: 'https://sitio-malo.com' }, body: JSON.stringify({ ruta: 'x.md', texto: 'x' }) })
assert.equal(ajeno.status, 403, 'otros sitios no pueden escribir')
const fuera = await fetch(base + 'api/nota', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ruta: '../../fuera', texto: 'x' }) })
assert.equal(fuera.status, 400)
const g = await (await fetch(base + 'api/grafo')).json()
assert.ok(g.aristas.length >= 2 && g.nodos.some((x) => !x.existe))
assert.equal((await (await fetch(base + 'api/buscar?q=instalador')).json())[0].ruta, 'Proyectos/textiles.md')
assert.equal(sinSecretos('password: hola1234'), 'password: [oculto]')
console.log('boveda: ok (núcleo, herramientas, recuerdo, servidor)')
process.exit(0)
