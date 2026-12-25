import { execFile, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { promisify } from 'node:util'
import { expect, it } from 'vitest'
import { fixtures, ownedTempRoot } from './owned-temp.js'
import { tempFootprint } from '../../../../scripts/test-utils/temp-footprint.mjs'

const cwd = resolve(import.meta.dirname, '../..')
const runner = join(cwd, 'node_modules/vitest/vitest.mjs')
const args = [runner, 'run', '--config', 'src/test-utils/fixture-probe.config.ts']
const environment = (root: string, mode: string, extra: Record<string, string> = {}) => ({
  ...process.env,
  TMPDIR: root,
  TEMP: root,
  TMP: root,
  NODE_DISABLE_COMPILE_CACHE: '1',
  JITI_FS_CACHE: '0',
  TSX_DISABLE_CACHE: '1',
  GILBERTO_FIXTURE_PROBE_MODE: mode,
  ...extra,
})

it.each(['success', 'assertion-failure', 'setup-failure'])(
  'fixture roots are removed after %s',
  mode => {
    const root = ownedTempRoot('lifecycle-probe-')
    const decoy = join(root, 'vault-foreign')
    mkdirSync(decoy)
    const borrowed = join(root, 'borrowed')
    mkdirSync(borrowed)
    const before = tempFootprint(root, [borrowed])
    const r = spawnSync(process.execPath, args, {
      cwd,
      env: environment(root, mode, { GILBERTO_FIXTURE_PROBE_BORROWED: borrowed }),
      encoding: 'utf8',
      timeout: 30000,
    })
    if (r.error || r.signal) fixtures.retain(root)
    expect(r.error).toBeUndefined()
    expect(r.status).toBe(mode === 'success' ? 0 : 1)
    if (mode === 'assertion-failure')
      expect(r.stdout + r.stderr).toContain('original assertion failure')
    if (mode === 'setup-failure')
      expect(r.stdout + r.stderr).toContain('intentional fixture setup failure')
    expect(tempFootprint(root, [borrowed])).toEqual(before)
    expect(existsSync(decoy)).toBe(true)
    expect(existsSync(borrowed)).toBe(true)
    if (mode !== 'setup-failure')
      expect(existsSync(join(borrowed, 'plugin/.claude-plugin/plugin.json'))).toBe(true)
  },
  40000,
)

it('overlapping invocations preserve peer fixtures until the peer finishes', async () => {
  const root = ownedTempRoot('lifecycle-overlap-')
  const control = ownedTempRoot('lifecycle-control-')
  const before = tempFootprint(root)
  const launch = (label: string) =>
    promisify(execFile)(process.execPath, args, {
      cwd,
      env: environment(root, 'overlap', {
        GILBERTO_FIXTURE_PROBE_CONTROL: control,
        GILBERTO_FIXTURE_PROBE_LABEL: label,
      }),
      timeout: 30000,
    })
  const results = await Promise.allSettled([
    launch('A').finally(() => writeFileSync(join(control, 'A-exited'), '')),
    launch('B'),
  ])
  const failures = results.filter(r => r.status === 'rejected')
  if (failures.length > 0) {
    // A terminated runner may leave workers; do not remove its temporary base.
    fixtures.retain(root)
    fixtures.retain(control)
    throw new AggregateError(
      failures.map(r => r.reason),
      'Overlapping fixture probes failed',
    )
  }
  expect(tempFootprint(root)).toEqual(before)
}, 40000)
