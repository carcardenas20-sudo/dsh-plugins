// Núcleo de la bóveda: notas Markdown en una carpeta, compatibles con Obsidian.
//   - [[enlaces]] (con |alias y #encabezado), ![[incrustados]], #etiquetas, propiedades (frontmatter YAML)
//   - retroenlaces, enlaces sin nota, tareas "- [ ]", esquema de encabezados
//   - búsqueda con puntaje (título, alias, etiquetas, texto) y fragmentos
//   - renombrar/mover actualizando todos los enlaces, historial de versiones y papelera
// Todo es texto plano: se puede abrir la misma carpeta con Obsidian si algún día se quiere.

import { mkdir, readFile, writeFile, rename, readdir, stat, copyFile, unlink } from 'node:fs/promises'
import path from 'node:path'

export const OCULTA = '.boveda' // historial, papelera y estado; no son notas

// ---------- texto ----------

export const normalizar = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()
const palabras = (s) => normalizar(s).split(/[^\p{L}\p{N}]+/u).filter((p) => p.length > 1)
const STOP = new Set('de la el los las un una y o en que con por para del al se lo su sus es como mas pero sin sobre este esta esto eso hay ya muy the and of to in is it for on with'.split(' '))

/** Nombre de nota → ruta relativa con .md, sin caracteres que Windows no acepta. */
export function rutaDeNota(nombre) {
  let r = String(nombre ?? '').replace(/\\/g, '/').trim().replace(/^\/+/, '')
  if (!r) throw new Error('Falta el nombre de la nota')
  if (!/\.md$/i.test(r)) r += '.md'
  const partes = r.split('/').map((p) => p.replace(/[<>:"|?*\u0000-\u001f]/g, '').trim()).filter(Boolean)
  if (!partes.length || partes.some((p) => p === '.' || p === '..' || p.startsWith('.'))) throw new Error(`Nombre de nota no válido: ${nombre}`)
  return partes.join('/')
}
export const tituloDe = (ruta) => path.posix.basename(ruta).replace(/\.md$/i, '')

// ---------- frontmatter (YAML sencillo: clave: valor, listas [a, b] o con guiones) ----------

export function separarFrontmatter(texto) {
  const t = String(texto ?? '').replace(/^﻿/, '')
  const m = t.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/)
  if (!m) return { propiedades: {}, cuerpo: t, crudo: '' }
  const propiedades = {}
  let clave = null
  for (const linea of m[1].split(/\r?\n/)) {
    const item = linea.match(/^\s+-\s+(.*)$/) || linea.match(/^-\s+(.*)$/)
    if (item && clave) { (propiedades[clave] = Array.isArray(propiedades[clave]) ? propiedades[clave] : []).push(limpiarValor(item[1])); continue }
    const kv = linea.match(/^([\w\p{L}-]+)\s*:\s*(.*)$/u)
    if (!kv) continue
    clave = kv[1]
    const v = kv[2].trim()
    if (!v) propiedades[clave] = []
    else if (/^\[.*\]$/.test(v)) propiedades[clave] = v.slice(1, -1).split(',').map(limpiarValor).filter(Boolean)
    else propiedades[clave] = limpiarValor(v)
  }
  return { propiedades, cuerpo: t.slice(m[0].length), crudo: m[0] }
}
const limpiarValor = (v) => String(v).trim().replace(/^["']|["']$/g, '')

export function armarFrontmatter(propiedades) {
  const lineas = []
  for (const [k, v] of Object.entries(propiedades ?? {})) {
    if (v == null || (Array.isArray(v) && !v.length)) continue
    if (Array.isArray(v)) { lineas.push(`${k}:`); for (const x of v) lineas.push(`  - ${x}`) }
    else lineas.push(`${k}: ${/[:#\[\]{}]|^\s|\s$/.test(String(v)) ? JSON.stringify(String(v)) : v}`)
  }
  return lineas.length ? `---\n${lineas.join('\n')}\n---\n` : ''
}

// ---------- análisis de una nota ----------

const RE_ENLACE = /(!?)\[\[([^\]\n|#^]+)?(#[^\]\n|]*)?(?:\|([^\]\n]*))?\]\]/g
const RE_ETIQUETA = /(^|[\s(])#([\p{L}\p{N}_][\p{L}\p{N}_/-]*)/gu
const RE_TAREA = /^(\s*)[-*+] \[([ xX/-])\] (.+)$/

/** Quita bloques de código y código en línea (ahí no hay enlaces ni etiquetas). */
function sinCodigo(cuerpo) {
  return cuerpo.replace(/^(```|~~~)[\s\S]*?^\1.*$/gm, (b) => b.replace(/[^\n]/g, ' ')).replace(/`[^`\n]*`/g, (b) => ' '.repeat(b.length))
}

export function analizar(ruta, texto) {
  const { propiedades, cuerpo } = separarFrontmatter(texto)
  const limpio = sinCodigo(cuerpo)
  const enlaces = []
  for (const m of limpio.matchAll(RE_ENLACE)) {
    if (!m[2]) continue // [[#encabezado]] dentro de la misma nota
    enlaces.push({ destino: m[2].trim(), encabezado: m[3]?.slice(1) || null, alias: m[4] ?? null, incrustado: m[1] === '!' })
  }
  const etiquetas = new Set()
  const listaProp = (v) => (Array.isArray(v) ? v : v ? String(v).split(/[,\s]+/) : [])
  for (const t of listaProp(propiedades.tags ?? propiedades.etiquetas)) if (t) etiquetas.add(String(t).replace(/^#/, ''))
  for (const linea of limpio.split('\n')) {
    if (/^\s{0,3}#{1,6}\s/.test(linea)) continue // encabezado, no etiqueta
    for (const m of linea.matchAll(RE_ETIQUETA)) if (!/^\d+$/.test(m[2])) etiquetas.add(m[2])
  }
  const tareas = []
  const encabezados = []
  const lineas = cuerpo.split('\n')
  let enCodigo = false
  lineas.forEach((linea, i) => {
    if (/^(```|~~~)/.test(linea)) enCodigo = !enCodigo
    if (enCodigo) return
    const h = linea.match(/^(#{1,6})\s+(.+?)\s*#*\s*$/)
    if (h) encabezados.push({ nivel: h[1].length, texto: h[2], linea: i })
    const t = linea.match(RE_TAREA)
    if (t) tareas.push({ texto: t[3].trim(), hecha: t[2] !== ' ', linea: i })
  })
  const alias = listaProp(propiedades.aliases ?? propiedades.alias).map(String).filter(Boolean)
  return { ruta, titulo: tituloDe(ruta), propiedades, cuerpo, alias, enlaces, etiquetas: [...etiquetas], tareas, encabezados }
}

// ---------- la bóveda ----------

export class Boveda {
  constructor(raiz, { versiones = 20, ignorar = ['Plantillas'] } = {}) {
    this.raiz = path.resolve(raiz)
    this.versiones = versiones
    this.ignorar = ignorar.map((c) => normalizar(c).replace(/\/?$/, '/'))
    this.cache = new Map() // ruta → { firma, nota, texto }
    this.escaneo = null
  }

  /** Carpetas que no cuentan para búsquedas, tareas, etiquetas ni grafo (las plantillas). */
  ignorada(ruta) { const r = normalizar(ruta); return this.ignorar.some((c) => r.startsWith(c)) }

  abs(ruta) {
    const r = path.resolve(this.raiz, ruta)
    if (r !== this.raiz && !r.startsWith(this.raiz + path.sep)) throw new Error('Ruta fuera de la bóveda')
    return r
  }

  async asegurar(inicial = true) {
    await mkdir(path.join(this.raiz, OCULTA), { recursive: true })
    if (!inicial) return
    const hay = await this.listarArchivos()
    if (hay.length) return
    const hoy = fecha()
    await this.escribirArchivo('Inicio.md', `# Inicio\n\nBienvenido a tu bóveda. Cada nota es un archivo de texto. Escribe \`[[Nombre de nota]]\` para enlazar (si no existe, se crea al abrirla) y \`#etiqueta\` para agrupar.\n\n- Proyectos: una nota por proyecto en la carpeta Proyectos, que DeepSeek lee antes de trabajar.\n- Diario: lo que pasó cada día, en Diario/${hoy}.\n- Conocimiento: cómo se resolvió algo, decisiones y recetas que sirven en cualquier proyecto.\n\nAbre el grafo para ver cómo se conecta todo.\n`)
    await this.escribirArchivo('Plantillas/Proyecto.md', `---\ntags:\n  - proyecto\n---\n# {{titulo}}\n\n## Qué es\n\n## Decisiones\n\n## Reglas\n\n## Pendientes\n- [ ] \n\n## Errores resueltos\n\n## Enlaces\n- [[Inicio]]\n`)
    await this.escribirArchivo('Plantillas/Diario.md', `---\ntags:\n  - diario\n---\n# {{fecha}}\n\n## Hoy\n\n## Pendientes\n- [ ] \n`)
    await this.escribirArchivo('Plantillas/Error resuelto.md', `---\ntags:\n  - error\n---\n# {{titulo}}\n\n**Síntoma:** \n\n**Causa:** \n\n**Solución:** \n\n**Proyecto:** \n`)
  }

  async listarArchivos(dir = '', out = []) {
    let entradas = []
    try { entradas = await readdir(this.abs(dir || '.'), { withFileTypes: true }) } catch (e) { if (e.code === 'ENOENT') return out; throw e }
    for (const e of entradas) {
      if (e.name.startsWith('.') || e.name === 'node_modules') continue
      const rel = dir ? `${dir}/${e.name}` : e.name
      if (e.isDirectory()) await this.listarArchivos(rel, out)
      else if (e.isFile()) out.push(rel)
    }
    return out
  }

  /** Lee y analiza todas las notas (solo vuelve a leer las que cambiaron). */
  async todas() {
    const archivos = (await this.listarArchivos()).filter((f) => /\.md$/i.test(f))
    const vivas = new Set(archivos)
    for (const r of [...this.cache.keys()]) if (!vivas.has(r)) this.cache.delete(r)
    await Promise.all(archivos.map(async (r) => {
      let s
      try { s = await stat(this.abs(r)) } catch { return }
      const firma = `${s.size}:${s.mtimeMs}`
      if (this.cache.get(r)?.firma === firma) return
      const texto = await readFile(this.abs(r), 'utf8')
      this.cache.set(r, { firma, texto, mtime: s.mtimeMs, nota: analizar(r, texto) })
    }))
    return [...this.cache.values()].sort((a, b) => a.nota.ruta.localeCompare(b.nota.ruta))
  }

  async adjuntos() { return (await this.listarArchivos()).filter((f) => !/\.md$/i.test(f)) }

  /** Índice para resolver [[enlaces]]: por ruta, por nombre y por alias (sin tildes ni mayúsculas). */
  async indice() {
    const todas = await this.todas()
    const porClave = new Map()
    const poner = (k, r) => { const n = normalizar(k); if (n && !porClave.has(n)) porClave.set(n, r) }
    for (const { nota } of todas) poner(nota.ruta.replace(/\.md$/i, ''), nota.ruta)
    for (const { nota } of todas) poner(nota.titulo, nota.ruta)
    for (const { nota } of todas) for (const a of nota.alias) poner(a, nota.ruta)
    const adj = await this.adjuntos()
    for (const a of adj) { poner(a, a); poner(path.posix.basename(a), a) }
    return { todas, porClave, resolver: (destino) => porClave.get(normalizar(destino)) ?? porClave.get(normalizar(String(destino).replace(/\.md$/i, ''))) ?? null }
  }

  /** Busca una nota por nombre, ruta o alias; null si no existe. */
  async encontrar(nombre) {
    const { resolver } = await this.indice()
    const r = resolver(nombre) ?? resolver(rutaDeNota(nombre).replace(/\.md$/i, ''))
    return r && /\.md$/i.test(r) ? r : null
  }

  async sugerencias(nombre, n = 5) {
    const q = normalizar(nombre)
    const todas = await this.todas()
    return todas.map(({ nota }) => ({ r: nota.ruta, d: distancia(q, normalizar(nota.titulo)) - (normalizar(nota.titulo).includes(q) ? 10 : 0) }))
      .sort((a, b) => a.d - b.d).slice(0, n).map((x) => x.r)
  }

  async leer(ruta) {
    await this.todas()
    const c = this.cache.get(ruta)
    if (!c) throw new Error(`No existe la nota ${ruta}`)
    return { texto: c.texto, mtime: c.mtime, nota: c.nota }
  }

  /** Enlaces que llegan a una nota (con la línea donde aparecen) y menciones sin enlace. */
  async retroenlaces(ruta) {
    const { todas, resolver } = await this.indice()
    const destino = todas.find((x) => x.nota.ruta === ruta)?.nota
    const out = []
    for (const { nota, texto } of todas) {
      if (nota.ruta === ruta) continue
      const lineas = separarFrontmatter(texto).cuerpo.split('\n')
      const hits = []
      lineas.forEach((l, i) => {
        for (const m of l.matchAll(RE_ENLACE)) if (m[2] && resolver(m[2].trim()) === ruta) { hits.push({ linea: i, texto: l.trim().slice(0, 240) }); break }
      })
      if (hits.length) out.push({ ruta: nota.ruta, titulo: nota.titulo, lineas: hits.slice(0, 5) })
    }
    // menciones sin enlace: el título aparece como texto pero no está enlazado
    const menciones = []
    if (destino && destino.titulo.length >= 4) {
      const t = normalizar(destino.titulo)
      for (const { nota, texto } of todas) {
        if (nota.ruta === ruta || out.some((x) => x.ruta === nota.ruta)) continue
        const linea = separarFrontmatter(texto).cuerpo.split('\n').find((l) => normalizar(l.replace(RE_ENLACE, '')).includes(t))
        if (linea) menciones.push({ ruta: nota.ruta, titulo: nota.titulo, texto: linea.trim().slice(0, 200) })
      }
    }
    return { enlaces: out, menciones: menciones.slice(0, 20) }
  }

  async salientes(ruta) {
    const { resolver } = await this.indice()
    const { nota } = await this.leer(ruta)
    const vistos = new Set()
    const out = []
    for (const e of nota.enlaces) {
      const k = normalizar(e.destino)
      if (vistos.has(k)) continue
      vistos.add(k)
      out.push({ destino: e.destino, ruta: resolver(e.destino), incrustado: e.incrustado })
    }
    return out
  }

  /** Búsqueda: título y alias pesan más que etiquetas, que pesan más que el texto. */
  async buscar(consulta, { etiqueta = null, carpeta = null, limite = 10 } = {}) {
    const todas = await this.todas()
    const terminos = palabras(consulta).filter((p) => !STOP.has(p))
    const frase = normalizar(consulta).replace(/\s+/g, ' ').trim()
    const et = etiqueta ? normalizar(String(etiqueta).replace(/^#/, '')) : null
    const N = todas.length || 1
    const df = new Map()
    for (const t of terminos) df.set(t, todas.filter((x) => normalizar(x.texto).includes(t)).length)
    const res = []
    for (const { nota, texto, mtime } of todas) {
      if (!carpeta && this.ignorada(nota.ruta)) continue
      if (carpeta && !nota.ruta.toLowerCase().startsWith(String(carpeta).toLowerCase().replace(/\/?$/, '/'))) continue
      const etiquetas = nota.etiquetas.map(normalizar)
      if (et && !etiquetas.some((x) => x === et || x.startsWith(`${et}/`))) continue
      const titulo = normalizar(`${nota.titulo} ${nota.alias.join(' ')}`)
      const cuerpo = normalizar(texto)
      let puntos = 0
      if (!terminos.length) puntos = 1
      for (const t of terminos) {
        const idf = Math.log(1 + N / (1 + (df.get(t) ?? 0)))
        if (titulo.includes(t)) puntos += 6 * idf
        if (etiquetas.some((x) => x.includes(t))) puntos += 3 * idf
        const veces = cuerpo.split(t).length - 1
        if (veces) puntos += idf * (1 + Math.log(veces))
      }
      if (terminos.length && terminos.every((t) => cuerpo.includes(t) || titulo.includes(t))) puntos *= 1.5
      if (frase.length > 3 && cuerpo.includes(frase)) puntos += 4
      if (frase && titulo.trim() === frase) puntos += 20
      if (puntos <= 0) continue
      res.push({ ruta: nota.ruta, titulo: nota.titulo, etiquetas: nota.etiquetas, puntos: Math.round(puntos * 10) / 10, fragmento: fragmento(separarFrontmatter(texto).cuerpo, terminos), modificada: new Date(mtime).toISOString() })
    }
    return res.sort((a, b) => b.puntos - a.puntos || b.modificada.localeCompare(a.modificada)).slice(0, limite)
  }

  async etiquetas() {
    const cuenta = new Map()
    for (const { nota } of await this.todas()) if (!this.ignorada(nota.ruta)) for (const t of nota.etiquetas) cuenta.set(t, (cuenta.get(t) ?? 0) + 1)
    return [...cuenta].map(([etiqueta, notas]) => ({ etiqueta, notas })).sort((a, b) => b.notas - a.notas || a.etiqueta.localeCompare(b.etiqueta))
  }

  async tareas({ estado = 'pendientes', etiqueta = null, ruta = null } = {}) {
    const out = []
    for (const { nota } of await this.todas()) {
      if (ruta && nota.ruta !== ruta) continue
      if (!ruta && this.ignorada(nota.ruta)) continue
      if (etiqueta && !nota.etiquetas.map(normalizar).includes(normalizar(String(etiqueta).replace(/^#/, '')))) continue
      for (const t of nota.tareas) if (estado === 'todas' || (estado === 'hechas') === t.hecha) out.push({ ...t, ruta: nota.ruta, titulo: nota.titulo })
    }
    return out
  }

  /** Grafo: nodos (notas y enlaces sin nota) y aristas. */
  async grafo() {
    const { todas: todasCon, resolver } = await this.indice()
    const todas = todasCon.filter((x) => !this.ignorada(x.nota.ruta))
    const nodos = new Map()
    const aristas = []
    for (const { nota } of todas) nodos.set(nota.ruta, { id: nota.ruta, titulo: nota.titulo, carpeta: nota.ruta.includes('/') ? nota.ruta.split('/')[0] : '', etiquetas: nota.etiquetas, existe: true })
    for (const { nota } of todas) {
      const vistos = new Set()
      for (const e of nota.enlaces) {
        let destino = resolver(e.destino)
        if (destino && !/\.md$/i.test(destino)) continue // adjuntos no van al grafo
        if (!destino) { destino = `?${normalizar(e.destino)}`; if (!nodos.has(destino)) nodos.set(destino, { id: destino, titulo: e.destino, carpeta: '', etiquetas: [], existe: false }) }
        if (destino === nota.ruta || vistos.has(destino)) continue
        vistos.add(destino)
        aristas.push({ de: nota.ruta, a: destino })
      }
    }
    const grado = new Map()
    for (const a of aristas) { grado.set(a.de, (grado.get(a.de) ?? 0) + 1); grado.set(a.a, (grado.get(a.a) ?? 0) + 1) }
    return { nodos: [...nodos.values()].map((n) => ({ ...n, grado: grado.get(n.id) ?? 0 })), aristas }
  }

  // ---------- escribir ----------

  async escribirArchivo(ruta, texto) {
    const f = this.abs(ruta)
    await mkdir(path.dirname(f), { recursive: true })
    const tmp = `${f}.${process.pid}.${Date.now()}.tmp`
    await writeFile(tmp, texto, 'utf8')
    await rename(tmp, f)
    this.cache.delete(ruta)
  }

  /** Guarda una copia de la versión anterior en .boveda/historial (últimas N por nota). */
  async respaldar(ruta) {
    const f = this.abs(ruta)
    try { await stat(f) } catch { return }
    const dir = path.join(this.raiz, OCULTA, 'historial', ruta.replace(/\.md$/i, '').replace(/\//g, '__'))
    await mkdir(dir, { recursive: true })
    await copyFile(f, path.join(dir, `${new Date().toISOString().replace(/[:.]/g, '-')}.md`))
    const copias = (await readdir(dir)).sort()
    for (const v of copias.slice(0, Math.max(0, copias.length - this.versiones))) await unlink(path.join(dir, v)).catch(() => {})
  }

  async historial(ruta) {
    const dir = path.join(this.raiz, OCULTA, 'historial', ruta.replace(/\.md$/i, '').replace(/\//g, '__'))
    try { return (await readdir(dir)).sort().reverse() } catch { return [] }
  }

  async restaurar(ruta, version) {
    const f = path.join(this.raiz, OCULTA, 'historial', ruta.replace(/\.md$/i, '').replace(/\//g, '__'), path.basename(version))
    const texto = await readFile(f, 'utf8')
    await this.guardar(ruta, texto)
  }

  /** Guarda el texto completo de una nota (respalda la versión anterior si cambió). */
  async guardar(ruta, texto, { mtimeBase = null } = {}) {
    let previo = null
    try { const s = await stat(this.abs(ruta)); previo = s.mtimeMs; if (mtimeBase && Math.abs(s.mtimeMs - mtimeBase) > 1) { const e = new Error('La nota cambió mientras la editabas'); e.code = 'CONFLICTO'; e.texto = await readFile(this.abs(ruta), 'utf8'); throw e } } catch (e) { if (e.code === 'CONFLICTO') throw e }
    if (previo != null) {
      const actual = await readFile(this.abs(ruta), 'utf8')
      if (actual === texto) return { ruta, cambio: false, mtime: previo }
      await this.respaldar(ruta)
    }
    await this.escribirArchivo(ruta, texto)
    const s = await stat(this.abs(ruta))
    return { ruta, cambio: true, creada: previo == null, mtime: s.mtimeMs }
  }

  /** Nota nueva desde plantilla ({{titulo}}, {{fecha}}, {{hora}}). */
  async crear(ruta, { plantilla = null, contenido = null, etiquetas = [] } = {}) {
    try { await stat(this.abs(ruta)); throw Object.assign(new Error(`Ya existe ${ruta}`), { code: 'EXISTE' }) } catch (e) { if (e.code === 'EXISTE') throw e }
    let texto = contenido
    if (texto == null && plantilla) {
      const p = await this.encontrar(plantilla.includes('/') ? plantilla : `Plantillas/${plantilla}`)
      if (p) texto = (await this.leer(p)).texto
    }
    texto = rellenar(texto ?? `# ${tituloDe(ruta)}\n\n`, tituloDe(ruta))
    if (etiquetas?.length) texto = conEtiquetas(texto, etiquetas)
    return this.guardar(ruta, texto)
  }

  /** Renombra o mueve una nota y actualiza todos los [[enlaces]] que la apuntan. */
  async mover(de, a) {
    if (de === a) return { ruta: a, actualizadas: [] }
    try { await stat(this.abs(a)); throw new Error(`Ya existe ${a}`) } catch (e) { if (e.code !== 'ENOENT') throw e }
    const { todas, resolver } = await this.indice()
    const nuevoNombre = (await this.mismoNombreUnico(tituloDe(a), a)) ? tituloDe(a) : a.replace(/\.md$/i, '')
    const actualizadas = []
    for (const { nota, texto } of todas) {
      if (nota.ruta === de) continue
      const nuevo = texto.replace(RE_ENLACE, (todo, bang, destino, enc, alias) => {
        if (!destino || resolver(destino.trim()) !== de) return todo
        const visible = alias ?? null
        return `${bang}[[${nuevoNombre}${enc ?? ''}${visible != null ? `|${visible}` : ''}]]`
      })
      if (nuevo !== texto) { await this.respaldar(nota.ruta); await this.escribirArchivo(nota.ruta, nuevo); actualizadas.push(nota.ruta) }
    }
    await mkdir(path.dirname(this.abs(a)), { recursive: true })
    await rename(this.abs(de), this.abs(a))
    this.cache.delete(de)
    return { ruta: a, actualizadas }
  }

  async mismoNombreUnico(titulo, ruta) {
    const todas = await this.todas()
    return !todas.some((x) => x.nota.ruta !== ruta && normalizar(x.nota.titulo) === normalizar(titulo))
  }

  /** Borrar = mover a .boveda/papelera (se puede recuperar). */
  async borrar(ruta) {
    const destino = path.join(this.raiz, OCULTA, 'papelera', `${new Date().toISOString().replace(/[:.]/g, '-')}__${ruta.replace(/\//g, '__')}`)
    await mkdir(path.dirname(destino), { recursive: true })
    await rename(this.abs(ruta), destino)
    this.cache.delete(ruta)
    return destino
  }

  /** Agrega texto al final de una nota (la crea si no existe). */
  async agregar(ruta, texto, { plantilla = null } = {}) {
    let actual = null
    try { actual = (await this.leer(ruta)).texto } catch {}
    if (actual == null) { await this.crear(ruta, { plantilla }); actual = (await this.leer(ruta)).texto }
    const sep = actual.endsWith('\n') ? '' : '\n'
    return this.guardar(ruta, `${actual}${sep}${texto.replace(/\s+$/, '')}\n`)
  }

  /** Reemplaza (o crea) el contenido bajo un encabezado "## Sección", sin tocar el resto. */
  async seccion(ruta, titulo, contenido, { agregar = false } = {}) {
    let actual = null
    try { actual = (await this.leer(ruta)).texto } catch {}
    if (actual == null) { await this.crear(ruta); actual = (await this.leer(ruta)).texto }
    return this.guardar(ruta, cambiarSeccion(actual, titulo, contenido, { agregar }))
  }

  /** Marca o desmarca una tarea por su texto (o número de línea). */
  async marcarTarea(ruta, { texto = null, linea = null, hecha = true }) {
    const { texto: actual } = await this.leer(ruta)
    const { crudo, cuerpo } = separarFrontmatter(actual)
    const lineas = cuerpo.split('\n')
    let i = linea != null ? linea : lineas.findIndex((l) => RE_TAREA.test(l) && normalizar(l).includes(normalizar(texto)))
    if (i < 0 || !RE_TAREA.test(lineas[i] ?? '')) throw new Error(`No encontré la tarea "${texto ?? linea}" en ${ruta}`)
    lineas[i] = lineas[i].replace(/\[([ xX/-])\]/, hecha ? '[x]' : '[ ]')
    await this.guardar(ruta, crudo + lineas.join('\n'))
    return lineas[i].trim()
  }
}

// ---------- utilidades ----------

export function fecha(d = new Date()) {
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}
export function hora(d = new Date()) {
  const p = (n) => String(n).padStart(2, '0')
  return `${p(d.getHours())}:${p(d.getMinutes())}`
}
export const rellenar = (texto, titulo) => String(texto).replaceAll('{{titulo}}', titulo).replaceAll('{{fecha}}', fecha()).replaceAll('{{hora}}', hora())

export function conEtiquetas(texto, etiquetas) {
  const { propiedades, cuerpo } = separarFrontmatter(texto)
  const ya = new Set((Array.isArray(propiedades.tags) ? propiedades.tags : propiedades.tags ? [propiedades.tags] : []).map(String))
  for (const e of etiquetas) ya.add(String(e).replace(/^#/, ''))
  return armarFrontmatter({ ...propiedades, tags: [...ya] }) + cuerpo
}

export function cambiarSeccion(texto, titulo, contenido, { agregar = false } = {}) {
  const lineas = texto.split('\n')
  const t = normalizar(titulo.replace(/^#+\s*/, ''))
  let ini = -1
  let nivel = 2
  let enCodigo = false
  for (let i = 0; i < lineas.length; i++) {
    if (/^(```|~~~)/.test(lineas[i])) enCodigo = !enCodigo
    const h = !enCodigo && lineas[i].match(/^(#{1,6})\s+(.+?)\s*$/)
    if (h && normalizar(h[2]) === t) { ini = i; nivel = h[1].length; break }
  }
  const cuerpo = String(contenido).replace(/\s+$/, '')
  if (ini < 0) return `${texto.replace(/\s+$/, '')}\n\n## ${titulo.replace(/^#+\s*/, '')}\n${cuerpo}\n`
  let fin = lineas.length
  enCodigo = false
  for (let i = ini + 1; i < lineas.length; i++) {
    if (/^(```|~~~)/.test(lineas[i])) enCodigo = !enCodigo
    const h = !enCodigo && lineas[i].match(/^(#{1,6})\s/)
    if (h && h[1].length <= nivel) { fin = i; break }
  }
  const previo = lineas.slice(ini + 1, fin).join('\n').replace(/\s+$/, '')
  const nuevo = agregar && previo.trim() ? `${previo}\n${cuerpo}` : cuerpo
  return [...lineas.slice(0, ini + 1), nuevo, ...(fin < lineas.length ? ['', ...lineas.slice(fin)] : [''])].join('\n').replace(/\n{3,}/g, '\n\n')
}

function fragmento(texto, terminos, largo = 220) {
  const plano = texto.replace(/^#{1,6}\s+/gm, '').replace(/\s+/g, ' ')
  const n = normalizar(plano)
  let i = -1
  for (const t of terminos) { i = n.indexOf(t); if (i >= 0) break }
  if (i < 0) return plano.slice(0, largo)
  const ini = Math.max(0, i - 70)
  return `${ini ? '…' : ''}${plano.slice(ini, ini + largo).trim()}${ini + largo < plano.length ? '…' : ''}`
}

function distancia(a, b) {
  if (!a) return b.length
  if (!b) return a.length
  const d = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) {
    let prev = d[0]; d[0] = i
    for (let j = 1; j <= b.length; j++) { const t = d[j]; d[j] = Math.min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1)); prev = t }
  }
  return d[b.length]
}
