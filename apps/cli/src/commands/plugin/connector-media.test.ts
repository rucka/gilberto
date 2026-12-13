import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { handlePluginCommand } from './handler.js'
import { parsePluginCommand } from './parser.js'
import { readRows } from './registry.js'
import { makeVault } from './testkit.js'

const PLUGINS = resolve(__dirname, '../../../../../plugins')
const CONNECTORS = [
  'connector-media',
  'connector-internxt',
  'connector-dropbox',
  'connector-caldav',
  'connector-google',
  'connector-search-console',
  'connector-substack',
  'connector-slack',
  'connector-messaging',
  'connector-linear',
  'connector-social',
  'connector-email-marketing',
  'connector-analytics',
  'connector-stripe',
  'connector-notion',
  'connector-social',
]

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
    expect(readRows(vault)).toMatchObject([
      { name: plugin, version: '0.0.0', enabled: true, routes: {} },
    ])
    expect(
      readdirSync(join(vault, 'anatomy'))
        .filter(f => f !== '.plugins')
        .sort(),
    ).toEqual(before)
    expect(existsSync(join(vault, 'anatomy/playbooks'))).toBe(false)
    expect(out.join('')).toContain(`${plugin}: skills not copied, run: /plugin install ${plugin}`)
  })
})

it.each(['substack', 'stripe', 'search-console'])(
  'discovers the %s reader via the marketplace',
  provider => {
    const name = `connector-${provider}`
    const marketplace = JSON.parse(
      readFileSync(join(PLUGINS, '../.claude-plugin/marketplace.json'), 'utf8'),
    ) as { plugins: { name: string; source: string }[] }
    const entries = marketplace.plugins.filter(entry => entry.name === name)
    expect(entries).toMatchObject([{ source: `./plugins/${name}` }])

    const pluginDir = resolve(PLUGINS, '..', entries[0]!.source)
    const manifest: unknown = JSON.parse(
      readFileSync(join(pluginDir, '.claude-plugin/plugin.json'), 'utf8'),
    )
    const skill = `./skills/utility-${provider}-read`
    expect(manifest).toMatchObject({
      name,
      skills: [skill],
      gilberto: { kind: 'connector' },
    })
    expect(manifest).not.toHaveProperty('version')
    expect(existsSync(join(pluginDir, skill, 'SKILL.md'))).toBe(true)
  },
)

it('ships the Substack reader script', () => {
  const script = join(PLUGINS, 'connector-substack/skills/utility-substack-read/script.py')
  expect(existsSync(script)).toBe(true)
})
