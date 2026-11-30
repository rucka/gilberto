import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

export const PLUGINS_FILE = join('anatomy', 'plugins.md')

export type Routes = Record<string, string>
export type PluginRow = {
  name: string
  version: string
  installed: string
  enabled: boolean
  routes: Routes
}

export const registryPath = (vault: string): string => join(vault, PLUGINS_FILE)

export function assertVault(vault: string): void {
  if (!existsSync(registryPath(vault)))
    throw new Error(`not a vault: ${PLUGINS_FILE} not found in ${vault}`)
}

const cells = (line: string): string[] =>
  line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map(c => c.trim())

const isRow = (line: string): boolean => line.trimStart().startsWith('|')
const isData = (line: string): boolean => {
  if (!isRow(line)) return false
  const [first = '', , third = ''] = cells(line)
  return !/^-+$/.test(first) && !(first === 'Plugin' && third === 'Installed')
}

const upgrade = (lines: string[]): string[] =>
  lines.map(l => {
    if (!isRow(l)) return l
    const c = cells(l)
    if (c.length !== 3 && c.length !== 4) return l
    const head = c[0] === 'Plugin'
    const sep = /^-+$/.test(c[0]!)
    const add = [
      ...(c.length === 3 ? [head ? 'Enabled' : sep ? '-------' : 'yes'] : []),
      head ? 'Routes' : sep ? '------' : '',
    ]
    return `${l.trimEnd()} ${add.join(' | ')} |`
  })

// Cell grammar `<process>=<skill>(, …)*`; semantic validation is the resolver's (_lib/plugins.py).
const parseRoutes = (cell: string): Routes =>
  Object.fromEntries(
    cell
      .split(',')
      .map(p => p.trim())
      .filter(Boolean)
      .map(p => p.split('=').map(x => x.trim()) as [string, string]),
  )

const formatRoutes = (routes: Routes): string =>
  Object.keys(routes)
    .sort()
    .map(k => `${k}=${routes[k]}`)
    .join(', ')

const rowLine = (r: PluginRow): string =>
  `| ${r.name} | ${r.version} | ${r.installed} | ${r.enabled ? 'yes' : 'no'} | ${formatRoutes(r.routes)} |`

const read = (vault: string): string => {
  assertVault(vault)
  return readFileSync(registryPath(vault), 'utf8')
}

export function readRows(vault: string): PluginRow[] {
  return read(vault)
    .split('\n')
    .filter(isData)
    .map(l => {
      const [name = '', version = '', installed = '', enabled = '', routes = ''] = cells(l)
      return { name, version, installed, enabled: enabled !== 'no', routes: parseRoutes(routes) }
    })
}

export const hasPlugin = (vault: string, name: string): boolean =>
  readRows(vault).some(r => r.name === name)

const write = (vault: string, lines: string[]): void =>
  writeFileSync(registryPath(vault), lines.join('\n'))

export function addRow(vault: string, row: Omit<PluginRow, 'enabled'>): void {
  const lines = upgrade(read(vault).split('\n'))
  const line = rowLine({ ...row, enabled: true })
  const last = lines.map(isRow).lastIndexOf(true)
  if (last >= 0) lines.splice(last + 1, 0, line)
  else lines.push(line)
  write(vault, lines)
}

export function setEnabled(vault: string, name: string, enabled: boolean): void {
  const lines = upgrade(read(vault).split('\n'))
  const i = lines.findIndex(l => isData(l) && cells(l)[0] === name)
  if (i < 0) throw new Error(`plugin "${name}" not installed`)
  const [n = '', v = '', d = '', , r = ''] = cells(lines[i]!)
  lines[i] = rowLine({ name: n, version: v, installed: d, enabled, routes: parseRoutes(r) })
  write(vault, lines)
}

export function removeRow(vault: string, name: string): boolean {
  const lines = upgrade(read(vault).split('\n'))
  const i = lines.findIndex(l => isData(l) && cells(l)[0] === name)
  if (i < 0) return false
  lines.splice(i, 1)
  write(vault, lines)
  return true
}
