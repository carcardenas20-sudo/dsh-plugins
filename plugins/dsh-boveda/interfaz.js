// Interfaz de la bóveda (una sola página, sin dependencias): árbol, editor con [[autocompletar,
// vista leída, retroenlaces, esquema, grafo, buscador, diario y tareas.
import { readFileSync } from 'node:fs'

const PLANTILLA = readFileSync(new URL('./interfaz.html', import.meta.url), 'utf8')
const seguro = (v) => JSON.stringify(v).replaceAll('<', '\\u003c').replaceAll('\u2028', '\\u2028').replaceAll('\u2029', '\\u2029')

export function paginaBoveda({ api, nombre }) {
  return PLANTILLA.replace('__API__', () => seguro(api)).replace('__NOMBRE__', () => seguro(nombre))
}
