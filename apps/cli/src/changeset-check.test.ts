import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
const require = createRequire(import.meta.url)
const script = join(root, 'scripts/changeset-check.js')
const { checkChangeset } = require(script) as {
  checkChangeset: (files: string[], labels: string[]) => { ok: boolean; message?: string }
}

describe('checkChangeset (AC1, AC2)', () => {
  it('AC1: added/modified changeset passes', () =>
    expect(checkChangeset(['src/a.ts', '.changeset/241.md'], []).ok).toBe(true))
  it('AC2: no changeset fails with the guidance message', () => {
    const r = checkChangeset(['src/a.ts'], ['bug'])
    expect(r.ok).toBe(false)
    expect(r.message).toContain('.changeset/<story>.md')
    expect(r.message).toContain('no-changeset')
  })
  it('edge: README.md / config.json alone is not a changeset', () => {
    expect(checkChangeset(['.changeset/README.md'], []).ok).toBe(false)
    expect(checkChangeset(['.changeset/config.json'], []).ok).toBe(false)
  })
  it('edge: nested or non-md files under .changeset are not changesets', () => {
    expect(checkChangeset(['.changeset/sub/x.md'], []).ok).toBe(false)
    expect(checkChangeset(['docs/.changeset/x.md'], []).ok).toBe(false)
    expect(checkChangeset(['.changeset/x.txt'], []).ok).toBe(false)
  })
  it('no-changeset label passes without a changeset', () =>
    expect(checkChangeset(['src/a.ts'], ['no-changeset']).ok).toBe(true))
  it('empty diff without label fails', () => expect(checkChangeset([], []).ok).toBe(false))
})

const run = (stdin: string, labels: string) =>
  spawnSync('node', [script, labels], { input: stdin, encoding: 'utf8' })

describe('changeset-check CLI', () => {
  it('exit 0 on changeset', () => expect(run('a.ts\n.changeset/x.md\n', '').status).toBe(0))
  it('exit 1 with ::error:: on none', () => {
    const r = run('a.ts\n', 'bug,docs')
    expect(r.status).toBe(1)
    expect(r.stderr).toContain('::error::')
  })
  it('CSV label escape', () => expect(run('a.ts\n', 'bug,no-changeset').status).toBe(0))
  it('missing labels arg is treated as none', () =>
    expect(spawnSync('node', [script], { input: 'a.ts\n', encoding: 'utf8' }).status).toBe(1))
})

describe('changeset workflow (AC3, AC4)', () => {
  const wf = readFileSync(join(root, '.github/workflows/changeset.yml'), 'utf8')
  it('AC3: re-runs on label toggle', () =>
    expect(wf).toMatch(/types:\s*\[opened, synchronize, reopened, labeled, unlabeled\]/))
  it('only PRs to main, not ignoring .changeset paths (AC4)', () => {
    expect(wf).toMatch(/pull_request:/)
    expect(wf).toMatch(/branches:\s*\[main\]/)
    expect(wf).not.toContain('paths-ignore')
    expect(wf).not.toMatch(/^\s+push:/m)
  })
  it('full history, added/modified only, read-only token', () => {
    expect(wf).toContain('fetch-depth: 0')
    expect(wf).toContain('--diff-filter=AM')
    expect(wf).toMatch(/contents: read/)
    expect(wf).toContain('github.event.pull_request.labels.*.name')
  })
})

describe('no-changeset label documented (AC5)', () => {
  it('way-of-working Labels lists it', () =>
    expect(readFileSync(join(root, '.pair/adoption/tech/way-of-working.md'), 'utf8')).toContain(
      '`no-changeset`',
    ))
})
