import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
const require = createRequire(import.meta.url)

type Plan = { ok: true; line: string; args: string[] } | { ok: false; reason: string }
type RunDeps = {
  version: string
  changesets: string[]
  tags: string[]
  atOriginMain: () => boolean
  clean: () => boolean
  authed: () => boolean
  gh: (args: string[]) => number
  log: (s: string) => void
  error: (s: string) => void
}
const { parseBumps, nextBase, buildPlan, run, USAGE } = require(
  join(root, 'scripts/release.js'),
) as {
  parseBumps: (texts: string[]) => string | null
  nextBase: (version: string, bump: string) => string
  buildPlan: (o: {
    channel: string
    version: string
    bump: string | null
    override?: string
    tags: string[]
  }) => Plan
  run: (argv: string[], deps: RunDeps) => number
  USAGE: string
}

const cs = (bump: string): string => `---\n'gilberto': ${bump}\n---\n\nnote\n`

function harness(
  over: Partial<{
    version: string
    changesets: string[]
    tags: string[]
    authed: boolean
    atOriginMain: boolean
    clean: boolean
    ghStatus: number
  }> = {},
) {
  const out: string[] = []
  const err: string[] = []
  const calls: string[][] = []
  const code = (argv: string[]): number =>
    run(argv, {
      version: over.version ?? '0.1.0',
      changesets: over.changesets ?? [cs('minor')],
      tags: over.tags ?? [],
      atOriginMain: () => over.atOriginMain ?? true,
      clean: () => over.clean ?? true,
      authed: () => over.authed ?? true,
      gh: args => {
        calls.push(args)
        return over.ghStatus ?? 0
      },
      log: s => out.push(s),
      error: s => err.push(s),
    })
  return { code, out, err, calls }
}

describe('parseBumps (AC1 base)', () => {
  it('returns the highest bump across changesets', () =>
    expect(parseBumps([cs('patch'), cs('major'), cs('minor')])).toBe('major'))
  it('ignores files without a bump', () => expect(parseBumps(['# README'])).toBeNull())
  it('returns null for no changesets', () => expect(parseBumps([])).toBeNull())
  it('handles double-quoted packages and several packages per file', () =>
    expect(parseBumps(['---\n"a": patch\n"b": minor\n---\n'])).toBe('minor'))
})

describe('nextBase', () => {
  it.each([
    ['0.1.2', 'patch', '0.1.3'],
    ['0.1.2', 'minor', '0.2.0'],
    ['0.1.2', 'major', '1.0.0'],
  ])('%s + %s = %s', (v, b, e) => expect(nextBase(v, b)).toBe(e))
})

describe('buildPlan', () => {
  it('AC1 pre: line, args', () => {
    const p = buildPlan({ channel: 'pre', version: '0.1.0', bump: 'minor', tags: ['v0.1.0'] })
    expect(p).toEqual({
      ok: true,
      line: 'Release v0.2.0-pre.0 (pre, base 0.2.0) → npm next',
      args: ['workflow', 'run', 'version.yml', '-f', 'channel=pre'],
    })
  })
  it('counts prior prereleases from tags', () => {
    const p = buildPlan({ channel: 'pre', version: '0.1.0', bump: 'minor', tags: ['v0.2.0-pre.0'] })
    expect(p).toMatchObject({ ok: true, line: expect.stringContaining('v0.2.0-pre.1') })
  })
  it('final goes to latest', () => {
    const p = buildPlan({ channel: 'final', version: '0.1.0', bump: 'patch', tags: [] })
    expect(p).toMatchObject({ ok: true, line: 'Release v0.1.1 (final, base 0.1.1) → npm latest' })
  })
  it('AC2 --version override adds -f version', () => {
    const p = buildPlan({
      channel: 'rc',
      version: '0.1.0',
      bump: null,
      override: '1.0.0',
      tags: [],
    })
    expect(p).toEqual({
      ok: true,
      line: 'Release v1.0.0-rc.0 (rc, base 1.0.0) → npm next',
      args: ['workflow', 'run', 'version.yml', '-f', 'channel=rc', '-f', 'version=1.0.0'],
    })
  })
  it('AC3 refuses no changesets and no --version', () =>
    expect(buildPlan({ channel: 'pre', version: '0.1.0', bump: null, tags: [] })).toEqual({
      ok: false,
      reason: 'no pending changesets and no --version',
    }))
  it('AC3 refuses --version not above last final', () =>
    expect(
      buildPlan({
        channel: 'pre',
        version: '0.1.0',
        bump: null,
        override: '0.1.0',
        tags: ['v0.1.0'],
      }),
    ).toMatchObject({ ok: false, reason: expect.stringContaining('not above the last final') }))
  it('AC3 refuses backward channel (pre after rc of same base)', () =>
    expect(
      buildPlan({ channel: 'pre', version: '0.1.0', bump: 'minor', tags: ['v0.2.0-rc.0'] }),
    ).toMatchObject({ ok: false, reason: expect.stringContaining('behind') }))
  it('malformed --version is refused', () =>
    expect(
      buildPlan({ channel: 'pre', version: '0.1.0', bump: null, override: 'abc', tags: [] }),
    ).toMatchObject({ ok: false, reason: expect.stringContaining('abc') }))
})

describe('run', () => {
  it.each([[['pre']], [['pre', '--dry-run']]])('refuses when tree is dirty %j', argv => {
    const h = harness({ clean: false })
    expect(h.code(argv)).toBe(1)
    expect(h.err.join()).toMatch(/Refused: working tree is not clean/)
    expect(h.calls).toEqual([])
  })
  it.each([[['pre']], [['pre', '--dry-run']]])('refuses when HEAD is not origin/main %j', argv => {
    const h = harness({ atOriginMain: false })
    expect(h.code(argv)).toBe(1)
    expect(h.err.join()).toMatch(/Refused: HEAD is not origin\/main/)
    expect(h.calls).toEqual([])
  })
  it('AC1 dry-run prints plan, dispatches nothing', () => {
    const h = harness()
    expect(h.code(['pre', '--dry-run'])).toBe(0)
    expect(h.out.join('\n')).toContain('Release v0.2.0-pre.0 (pre, base 0.2.0) → npm next')
    expect(h.calls).toEqual([])
  })
  it('AC2 dispatches version.yml', () => {
    const h = harness()
    expect(h.code(['rc'])).toBe(0)
    expect(h.calls).toEqual([['workflow', 'run', 'version.yml', '-f', 'channel=rc']])
    expect(h.out.join('\n')).toContain('Dispatched version.yml')
  })
  it('AC2 --version forwarded', () => {
    const h = harness()
    expect(h.code(['final', '--version', '1.0.0'])).toBe(0)
    expect(h.calls[0]).toEqual([
      'workflow',
      'run',
      'version.yml',
      '-f',
      'channel=final',
      '-f',
      'version=1.0.0',
    ])
  })
  it('AC3 refusal exits 1 with Refused:, no dispatch', () => {
    const h = harness({ changesets: [] })
    expect(h.code(['pre'])).toBe(1)
    expect(h.err.join('\n')).toContain('Refused: no pending changesets and no --version')
    expect(h.calls).toEqual([])
  })
  it('AC3 refusal also in dry-run', () => {
    const h = harness({ changesets: [] })
    expect(h.code(['pre', '--dry-run'])).toBe(1)
  })
  it.each([[[]], [['bogus']], [['--dry-run']], [['pre', '--nope']], [['pre', '--version']]])(
    'AC4 usage on %j',
    argv => {
      const h = harness()
      expect(h.code(argv as string[])).toBe(1)
      expect(h.err.join('\n')).toContain(USAGE)
      expect(h.calls).toEqual([])
    },
  )
  it('gh unauthenticated: clear error, exit 1, no dispatch', () => {
    const h = harness({ authed: false })
    expect(h.code(['pre'])).toBe(1)
    expect(h.err.join('\n')).toContain('gh')
    expect(h.calls).toEqual([])
  })
  it('dry-run needs no gh', () => {
    const h = harness({ authed: false })
    expect(h.code(['pre', '--dry-run'])).toBe(0)
  })
  it('gh dispatch failure exits 1', () => {
    const h = harness({ ghStatus: 1 })
    expect(h.code(['pre'])).toBe(1)
    expect(h.out.join('\n')).not.toContain('Dispatched')
  })
})

describe('AC5 root docs', () => {
  const read = (p: string): string => readFileSync(join(root, p), 'utf8')
  it('RELEASE.md and DEVELOPMENT.md exist', () => {
    expect(existsSync(join(root, 'RELEASE.md'))).toBe(true)
    expect(existsSync(join(root, 'DEVELOPMENT.md'))).toBe(true)
  })
  it('RELEASE.md documents the dispatch helper and key topics', () => {
    const t = read('RELEASE.md')
    for (const s of [
      'pnpm release',
      'no-changeset',
      'NPM_TOKEN',
      'next',
      'latest',
      'Rollback',
      'version.yml',
      'release.yml',
      '--dry-run',
    ])
      expect(t).toContain(s)
  })
  it('DEVELOPMENT.md documents setup, workspace map, quality gate, testing', () => {
    const t = read('DEVELOPMENT.md')
    for (const s of ['pnpm install', 'quality-gate', 'apps/cli', 'Testing', 'Workspace'])
      expect(t).toContain(s)
  })
  it('docs link each other, CONTRIBUTING and the website page', () => {
    for (const [f, others] of [
      ['RELEASE.md', ['DEVELOPMENT.md']],
      ['DEVELOPMENT.md', ['RELEASE.md']],
    ] as const)
      for (const o of [...others, 'CONTRIBUTING.md', 'contributing/development.mdx'])
        expect(read(f)).toContain(o)
  })
  it('root package.json exposes pnpm release', () =>
    expect(
      (JSON.parse(read('package.json')) as { scripts: Record<string, string> }).scripts['release'],
    ).toBe('node scripts/release.js'))
})

describe('real git deps', () => {
  const git = (cwd: string, ...a: string[]) => execFileSync('git', a, { cwd, encoding: 'utf8' })
  const { realDeps } = require(join(root, 'scripts/release.js')) as {
    realDeps: (r: string) => RunDeps
  }
  function repo() {
    const base = mkdtempSync(join(tmpdir(), 'rel-'))
    const bare = join(base, 'o.git')
    const wc = join(base, 'wc')
    git(base, 'init', '--bare', '-b', 'main', bare)
    git(base, 'init', '-b', 'main', wc)
    git(wc, 'config', 'user.email', 't@t')
    git(wc, 'config', 'user.name', 't')
    mkdirSync(join(wc, 'apps/cli'), { recursive: true })
    mkdirSync(join(wc, '.changeset'))
    writeFileSync(join(wc, 'apps/cli/package.json'), '{"version":"0.1.0"}')
    writeFileSync(join(wc, '.changeset/a.md'), "---\n'g': minor\n---\n")
    git(wc, 'add', '.')
    git(wc, 'commit', '-m', 'init')
    git(wc, 'remote', 'add', 'origin', bare)
    git(wc, 'push', '-u', 'origin', 'main')
    return wc
  }
  const go = (wc: string, argv: string[]) => {
    const err: string[] = []
    const out: string[] = []
    const code = run(argv, {
      ...realDeps(wc),
      log: (s: string) => out.push(s),
      error: (s: string) => err.push(s),
    })
    return { code, out: out.join('\n'), err: err.join('\n') }
  }
  it('atOriginMain true at origin/main, false when ahead', () => {
    const wc = repo()
    expect(realDeps(wc).atOriginMain()).toBe(true)
    writeFileSync(join(wc, 'x'), '1')
    git(wc, 'add', '.')
    git(wc, 'commit', '-m', 'x')
    expect(realDeps(wc).atOriginMain()).toBe(false)
  })
  it.each([[['pre']], [['pre', '--dry-run']]])('refuses untracked major changeset %j', argv => {
    const wc = repo()
    writeFileSync(join(wc, '.changeset/zz.md'), "---\n'g': major\n---\n")
    const r = go(wc, argv)
    expect(r.code).toBe(1)
    expect(r.err).toMatch(/Refused: working tree is not clean/)
    expect(r.out).not.toMatch(/v1\.0\.0/)
  })
  it('clean tree plans', () => {
    const r = go(repo(), ['pre', '--dry-run'])
    expect(r.code).toBe(0)
    expect(r.out).toMatch(/v0\.2\.0-pre\.0/)
  })
})
