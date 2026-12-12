import { existsSync, readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { handlePluginCommand } from './handler.js'
import { parsePluginCommand } from './parser.js'
import { readRows } from './registry.js'
import { makeVault } from './testkit.js'

const PLUGINS = resolve(__dirname, '../../../../../plugins')

const CONNECTORS = ['connector-media', 'connector-internxt', 'connector-caldav', 'connector-google']

describe.each(CONNECTORS)('install shipped %s', plugin => {
  it('registers a row, adds no anatomy contribution, prints the skills hint', async () => {
    const vault = makeVault()
    const before = readdirSync(join(vault, 'anatomy')).sort()
    const out: string[] = []
    const noop = (): void => undefined
    await handlePluginCommand(parsePluginCommand({}, ['install', plugin]), {
      cwd: vault,
      env: { GILBERTO_PLUGINS_DIR: PLUGINS, HOME: join(vault, 'nohome') },
      write: t => out.push(t),
      logger: { debug: noop, info: noop, warn: noop, error: noop },
    })
    expect(readRows(vault).map(r => r.name)).toEqual([plugin])
    expect(
      readdirSync(join(vault, 'anatomy'))
        .filter(f => f !== '.plugins')
        .sort(),
    ).toEqual(before)
    expect(existsSync(join(vault, 'anatomy/playbooks'))).toBe(false)
    expect(out.join('')).toContain(`${plugin}: skills not copied, run: /plugin install ${plugin}`)
  })
})
