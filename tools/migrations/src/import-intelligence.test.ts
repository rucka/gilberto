import { mkdtempSync, mkdirSync, readFileSync, existsSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  FORGE_TYPES,
  V1_CONNECTORS,
  registerSources,
  validateSources,
} from './import-intelligence.js'

const FORGE_SKILL = resolve(
  import.meta.dirname,
  '../../../plugins/gilberto-core/skills/mechanic-forge-source/SKILL.md',
)
const CORE = 'anatomy/playbooks/intelligence/sources/core.md'
const topics = ['ai-news', 'health']
const rss = {
  type: 'rss',
  url: 'https://example.com/feed.xml',
  cadence: 'daily',
  target_topic: 'ai-news',
}

let vault: string
beforeEach(() => {
  vault = mkdtempSync(join(tmpdir(), 'mig-'))
  mkdirSync(join(vault, 'anatomy'))
  mkdirSync(join(vault, 'intelligence'))
})
afterEach(() => rmSync(vault, { recursive: true, force: true }))

const run = (sources: unknown, dryRun = false) =>
  registerSources({ topics, sources } as never, { vault, dryRun })
const read = (p = CORE) => readFileSync(join(vault, p), 'utf8')

describe('validateSources', () => {
  const codes = (e: object) =>
    validateSources({ topics, sources: [e] } as never).errors.map(x => x.code)
  it.each([
    [{ ...rss, type: 'nope' }, 'INVALID_TYPE'],
    [{ ...rss, url: 'ftp://x.com' }, 'INVALID_URL'],
    [{ ...rss, url: 'https://user:pw@example.com/f' }, 'INVALID_URL'],
    [{ ...rss, cadence: 'yearly' }, 'INVALID_CADENCE'],
    [{ ...rss, target_topic: 'Bad Slug' }, 'INVALID_SLUG'],
    [{ ...rss, contributor: 'Bad Slug' }, 'INVALID_SLUG'],
    [{ ...rss, target_topic: 'unknown' }, 'UNKNOWN_TOPIC'],
  ])('AC5/6 %j → %s', (entry, code) => expect(codes(entry)).toEqual([code]))

  it('AC5 r0-3 null entry → one per-entry error, others validated, no throw', () => {
    const res = validateSources({ topics, sources: [null, rss] } as never)
    expect(res.errors).toHaveLength(1)
    expect(res.errors[0]?.index).toBe(0)
    expect(res.errors.map(e => [e.index, e.code])).toEqual([[0, 'INVALID_ENTRY']])
    expect(res.valid).toEqual([rss])
  })

  it.each([['x'], [42], [[]]])('AC5 ctl-nonobject %j → one per-entry error', entry => {
    const res = validateSources({ topics, sources: [entry, rss] } as never)
    expect(res.errors.map(e => [e.index, e.code])).toEqual([[0, 'INVALID_ENTRY']])
    expect(res.valid).toEqual([rss])
  })

  it('absent/empty sources → no-op', () => {
    expect(validateSources({ topics } as never)).toEqual({ valid: [], errors: [] })
    expect(validateSources({ topics, sources: [] } as never)).toEqual({ valid: [], errors: [] })
  })
})

describe('V1_CONNECTORS', () => {
  it('⊆ forge-source types', () => {
    const doc = readFileSync(FORGE_SKILL, 'utf8')
    const line = doc.split('\n').find(l => l.startsWith('- `type`:'))!
    const types = line.split('`')[3]!.split(' ')
    expect([...FORGE_TYPES].sort()).toEqual([...types].sort())
    for (const c of V1_CONNECTORS) expect(types).toContain(c)
    expect(types).not.toContain('telegram')
  })
})

describe('registerSources', () => {
  it('AC1 registers via forge-source, default contributor core', () => {
    const r = run([rss])
    expect(r.exitCode).toBe(0)
    expect(r.registered).toHaveLength(1)
    expect(read()).toContain('"https://example.com/feed.xml":\n  type: rss')
  })

  it('AC1 contributor file', () => {
    run([{ ...rss, contributor: 'acme' }])
    expect(existsSync(join(vault, 'anatomy/playbooks/intelligence/sources/acme.md'))).toBe(true)
    expect(existsSync(join(vault, CORE))).toBe(false)
  })

  it('AC2 idempotent re-run (normalized url), no write', () => {
    run([rss])
    const before = read()
    const r = run([{ ...rss, url: 'HTTPS://Example.com/feed.xml' }])
    expect(r.skipped).toHaveLength(1)
    expect(r.registered).toHaveLength(0)
    expect(read()).toBe(before)
  })

  it('AC3 dry-run lists register/skip, writes nothing', () => {
    const other = { ...rss, url: 'https://other.org/atom', type: 'atom' }
    run([rss])
    const before = read()
    const r = run([rss, other], true)
    expect(r.skipped.map(e => e.url)).toEqual([rss.url])
    expect(r.registered.map(e => e.url)).toEqual([other.url])
    expect(read()).toBe(before)
  })

  it('AC3 dry-run on empty vault creates nothing', () => {
    run([rss], true)
    expect(existsSync(join(vault, 'anatomy/playbooks'))).toBe(false)
    expect(readdirSync(vault).sort()).toEqual(['anatomy', 'intelligence'])
  })

  it('AC4 unsupported type → manual _ingest/ only, rest continue, exit 0', () => {
    const r = run([
      { ...rss, type: 'oura' },
      { ...rss, url: 'https://b.com/f' },
    ])
    expect(r.manualOnly.map(e => e.type)).toEqual(['oura'])
    expect(r.registered).toHaveLength(1)
    expect(r.exitCode).toBe(0)
    expect(read()).not.toContain('example.com')
  })

  it('AC4 r0-1 telegram (unknown to forge-source) → manualOnly, no error, exit 0', () => {
    const r = run([{ ...rss, type: 'telegram', url: 'https://t.me/x' }, rss])
    expect(r.errors).toEqual([])
    expect(r.manualOnly.map(e => e.type)).toEqual(['telegram'])
    expect(r.registered).toHaveLength(1)
    expect(r.exitCode).toBe(0)
    expect(read()).not.toContain('t.me')
  })

  it('AC4 r0-1 dry-run telegram → manualOnly', () => {
    const r = run([{ ...rss, type: 'telegram', url: 'https://t.me/x' }], true)
    expect(r.errors).toEqual([])
    expect(r.manualOnly.map(e => e.type)).toEqual(['telegram'])
    expect(r.exitCode).toBe(0)
  })

  it.each([['telegram'], ['oura']])(
    'AC4 r0-1 %s with invalid field → per-entry INVALID_URL, not manualOnly',
    type => {
      const r = run([{ ...rss, type, url: 'ftp://x.com' }, rss])
      expect(r.errors.map(e => [e.index, e.code])).toEqual([[0, 'INVALID_URL']])
      expect(r.manualOnly).toEqual([])
      expect(r.registered).toHaveLength(1)
      expect(r.exitCode).toBe(1)
    },
  )

  it('AC5 r0-3 null entry in registerSources → per-entry error, others continue', () => {
    const r = run([null, rss])
    expect(r.errors.map(e => [e.index, e.code])).toEqual([[0, 'INVALID_ENTRY']])
    expect(r.registered).toHaveLength(1)
    expect(r.exitCode).toBe(1)
  })

  it('AC5 invalid entries reported per entry, others continue, exit 1', () => {
    const r = run([
      { ...rss, cadence: 'x' },
      { ...rss, url: 'https://ok.com/f' },
      { ...rss, target_topic: 'zzz' },
    ])
    expect(r.errors.map(e => e.code)).toEqual(['INVALID_CADENCE', 'UNKNOWN_TOPIC'])
    expect(r.registered).toHaveLength(1)
    expect(r.exitCode).toBe(1)
  })

  it('forge-source error is surfaced per entry (exit 1)', () => {
    rmSync(join(vault, 'intelligence'), { recursive: true })
    const r = run([rss])
    expect(r.errors[0]?.code).toBe('PILLAR_NOT_FOUND')
    expect(r.exitCode).toBe(1)
  })

  it('empty/absent sources → success no-op', () => {
    expect(run([]).exitCode).toBe(0)
    expect(registerSources({ topics } as never, { vault }).exitCode).toBe(0)
  })
})
