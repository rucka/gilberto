import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

export const PLUGINS_FILE = join('anatomy', 'plugins.md')

export type PluginRow = { name: string; version: string; installed: string; enabled: boolean }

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
    if (c.length !== 3) return l
    const cell = c[0] === 'Plugin' ? 'Enabled' : /^-+$/.test(c[0]!) ? '-------' : 'yes'
    return `${l.trimEnd()} ${cell} |`
  })

const read = (vault: string): string => {
  assertVault(vault)
  return readFileSync(registryPath(vault), 'utf8')
}

export function readRows(vault: string): PluginRow[] {
  return read(vault)
    .split('\n')
    .filter(isData)
    .map(l => {
      const [name = '', version = '', installed = '', enabled = ''] = cells(l)
      return { name, version, installed, enabled: enabled !== 'no' }
    })
}

export const hasPlugin = (vault: string, name: string): boolean =>
  readRows(vault).some(r => r.name === name)

const write = (vault: string, lines: string[]): void =>
  writeFileSync(registryPath(vault), lines.join('\n'))

export function addRow(vault: string, row: Omit<PluginRow, 'enabled'>): void {
  const lines = upgrade(read(vault).split('\n'))
  const line = `| ${row.name} | ${row.version} | ${row.installed} | yes |`
  const last = lines.map(isRow).lastIndexOf(true)
  if (last >= 0) lines.splice(last + 1, 0, line)
  else lines.push(line)
  write(vault, lines)
}

export function setEnabled(vault: string, name: string, enabled: boolean): void {
  const lines = upgrade(read(vault).split('\n'))
  const i = lines.findIndex(l => isData(l) && cells(l)[0] === name)
  if (i < 0) throw new Error(`plugin "${name}" not installed`)
  const [n, v, d] = cells(lines[i]!)
  lines[i] = `| ${n} | ${v} | ${d} | ${enabled ? 'yes' : 'no'} |`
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
