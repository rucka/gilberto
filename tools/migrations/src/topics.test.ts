import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { run } from '../import-intelligence.js'
import { parseConfig } from './config.js'
import { appendPreference, registerTopics, renderTopicReport } from './topics.js'

const SEED_TOPICS = '# Topics\n\n| Topic | Description |\n| ----- | ----------- |\n'
const SEED_PREFS = '# Preferences\n\n## Thresholds\n\n- `a: 1` — x\n\n## Cadences\n\n- `b: 2`\n'
let vault: string
const f = (rel: string) => join(vault, rel)
const read = (rel: string) => readFileSync(f(rel), 'utf8')
const put = (rel: string, c: string) => writeFileSync(f(rel), c)
const cfg = (topics: Record<string, string>, descriptions?: unknown) =>
  parseConfig({ source: '/s', vault, topics, descriptions })
const reg = (topics: Record<string, string>, dryRun = false, descriptions?: unknown) =>
  registerTopics(cfg(topics, descriptions), { vault, dryRun })

beforeEach(() => {
  vault = mkdtempSync(join(tmpdir(), 'top-'))
  mkdirSync(f('anatomy'))
  put('anatomy/topics.md', SEED_TOPICS)
  put('anatomy/preferences.md', SEED_PREFS)
})
afterEach(() => rmSync(vault, { recursive: true, force: true }))

describe('AC1 register via forge-topic', () => {
  it('registers each distinct topic, with description, no seed', () => {
    const r = reg({ n: 'alpha', m: 'alpha', k: 'beta' }, false, { alpha: 'Alpha desc' })
    expect(r.registry.register).toEqual(['alpha', 'beta'])
    expect(r.exitCode).toBe(0)
    expect(read('anatomy/topics.md')).toBe(`${SEED_TOPICS}| alpha | Alpha desc |\n| beta |  |\n`)
    expect(() => readFileSync(f('intelligence/alpha/alpha.md'))).toThrow()
  })
  it('empty mapping is a no-op success', () => {
    const r = registerTopics({ ...cfg({ a: 'x' }), topics: {} }, { vault })
    expect(r.exitCode).toBe(0)
    expect(read('anatomy/topics.md')).toBe(SEED_TOPICS)
    expect(read('anatomy/preferences.md')).toBe(SEED_PREFS)
  })
})

describe('AC2 idempotent', () => {
  it('re-run skips, writes nothing', () => {
    reg({ n: 'alpha' })
    const t = read('anatomy/topics.md')
    const p = read('anatomy/preferences.md')
    const r = reg({ n: 'alpha' })
    expect(r.registry.skip).toEqual(['alpha'])
    expect(r.preferences.skip).toEqual(['alpha'])
    expect(read('anatomy/topics.md')).toBe(t)
    expect(read('anatomy/preferences.md')).toBe(p)
  })
})

describe('AC3 preferences ## Topics', () => {
  it('creates section at end, other sections byte-stable', () => {
    reg({ n: 'alpha', m: 'beta' })
    expect(read('anatomy/preferences.md')).toBe(`${SEED_PREFS}\n## Topics\n\n- alpha\n- beta\n`)
  })
  it('appends to existing section, before following section', () => {
    const base = '# P\n\n## Topics\n\n- old\n\n## Other\n\ntext\n'
    expect(appendPreference(base, 'new')).toBe(
      '# P\n\n## Topics\n\n- old\n- new\n\n## Other\n\ntext\n',
    )
    expect(appendPreference('# P\n\n## Topics\n', 'new')).toBe('# P\n\n## Topics\n\n- new\n')
    expect(appendPreference('', 'new')).toBe('## Topics\n\n- new\n')
    expect(appendPreference('# P', 'new')).toBe('# P\n\n## Topics\n\n- new\n')
    expect(appendPreference('# P\n\n', 'new')).toBe('# P\n\n## Topics\n\n- new\n')
  })
  it('listed once even if registry already has it', () => {
    put('anatomy/topics.md', `${SEED_TOPICS}| alpha | d |\n`)
    const r = reg({ n: 'alpha' })
    expect(r.registry.skip).toEqual(['alpha'])
    expect(r.preferences.register).toEqual(['alpha'])
    expect(read('anatomy/preferences.md')).toContain('- alpha\n')
  })
  it('entry in another section is not "listed"', () => {
    put('anatomy/preferences.md', '## Topics\n\n- x\n\n## Other\n\n- alpha\n')
    expect(reg({ n: 'alpha' }).preferences.register).toEqual(['alpha'])
  })
})

describe('AC4 dry-run', () => {
  it('reports both files, writes nothing', () => {
    reg({ n: 'alpha' })
    const t = read('anatomy/topics.md')
    const p = read('anatomy/preferences.md')
    const r = reg({ n: 'alpha', m: 'beta' }, true)
    expect(renderTopicReport(r)).toBe(
      [
        'register anatomy/topics.md beta',
        'skip     anatomy/topics.md alpha',
        'register anatomy/preferences.md beta',
        'skip     anatomy/preferences.md alpha',
      ].join('\n'),
    )
    expect(read('anatomy/topics.md')).toBe(t)
    expect(read('anatomy/preferences.md')).toBe(p)
  })
})

describe('AC5 invalid topics isolated', () => {
  it('INVALID_SLUG, RESERVED_NAME per topic; others continue; exit 1', () => {
    const r = reg({ a: 'Bad Slug', b: 'pulse', c: 'good' })
    expect(r.errors).toEqual([
      { topic: 'Bad Slug', code: 'INVALID_SLUG' },
      { topic: 'pulse', code: 'RESERVED_NAME' },
    ])
    expect(r.registry.register).toEqual(['good'])
    expect(r.exitCode).toBe(1)
    expect(renderTopicReport(r)).toContain('error    pulse RESERVED_NAME')
  })
  it('CLI exits non-zero', () => {
    const src = join(vault, 'src')
    mkdirSync(src)
    const p = join(vault, 'c.json')
    put('c.json', JSON.stringify({ source: src, vault, topics: { n: 'pulse' } }))
    const out: string[] = []
    expect(run([p, '--apply'], s => out.push(s))).toBe(1)
    expect(out.join('\n')).toContain('RESERVED_NAME')
  })
})

describe('AC6 registry first', () => {
  it('forge failure → no preferences write', () => {
    const r = registerTopics(cfg({ n: 'alpha' }), { vault, forgeScript: '/nonexistent.py' })
    expect(r.errors).toEqual([{ topic: 'alpha', code: 'FORGE_FAILED' }])
    expect(r.preferences.register).toEqual([])
    expect(read('anatomy/preferences.md')).toBe(SEED_PREFS)
  })
  it('missing topics.md → REGISTRY_NOT_FOUND, no preferences write', () => {
    rmSync(f('anatomy/topics.md'))
    const r = reg({ n: 'alpha' })
    expect(r.errors).toEqual([{ topic: 'alpha', code: 'REGISTRY_NOT_FOUND' }])
    expect(read('anatomy/preferences.md')).toBe(SEED_PREFS)
  })
  it('missing preferences.md → error, registry untouched', () => {
    rmSync(f('anatomy/preferences.md'))
    expect(reg({ n: 'alpha' }).errors[0]?.code).toBe('PREFERENCES_NOT_FOUND')
    expect(read('anatomy/topics.md')).toBe(SEED_TOPICS)
  })
})

describe('config descriptions', () => {
  it('rejects non-string map', () => {
    expect(() => cfg({ a: 'x' }, { x: 1 })).toThrow('config.descriptions')
    expect(() => cfg({ a: 'x' }, [])).toThrow('config.descriptions')
  })
})
