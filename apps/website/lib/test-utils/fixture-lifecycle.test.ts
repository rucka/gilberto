import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { expect, it } from 'vitest'
import { fixtures, ownedTempRoot } from './owned-temp'

const cwd = resolve(import.meta.dirname, '../..')
const runner = join(cwd, 'node_modules/vitest/vitest.mjs')
it.each(['success', 'assertion-failure', 'setup-failure'])(
  'docs fixture removed after %s',
  mode => {
    const root = ownedTempRoot('docs-lifecycle-probe-')
    const decoy = join(root, 'docs-staleness-foreign')
    mkdirSync(decoy)
    const r = spawnSync(
      process.execPath,
      [runner, 'run', '--config', 'lib/test-utils/fixture-probe.config.ts'],
      {
        cwd,
        env: {
          ...process.env,
          TMPDIR: root,
          TEMP: root,
          TMP: root,
          GILBERTO_FIXTURE_PROBE_MODE: mode,
        },
        encoding: 'utf8',
        timeout: 30000,
      },
    )
    if (r.error || r.signal) fixtures.retain(root)
    expect(r.error).toBeUndefined()
    expect(r.status).toBe(mode === 'success' ? 0 : 1)
    if (mode === 'assertion-failure')
      expect(r.stdout + r.stderr).toContain('original docs assertion failure')
    if (mode === 'setup-failure')
      expect(r.stdout + r.stderr).toContain('intentional docs setup failure')
    expect(readdirSync(root).filter(name => name.startsWith('docs-staleness-'))).toEqual([
      'docs-staleness-foreign',
    ])
    expect(existsSync(decoy)).toBe(true)
  },
  40000,
)
