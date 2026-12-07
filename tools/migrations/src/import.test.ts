import {
  mkdirSync,
  mkdtempSync,
  readFileSync,
  existsSync,
  symlinkSync,
  writeFileSync,
  readdirSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { beforeEach, describe, expect, it } from 'vitest'
import { run } from '../import-intelligence.js'
import { ConfigError, parseConfig } from './config.js'
import { isDenied } from './deny.js'
import { nodeFsImpl } from './fs.js'
import { normalizeFrontmatter, splitFrontmatter } from './frontmatter.js'
import { applyPlan, buildPlan, ImportError, renderReport } from './plan.js'
import { globToRegExp } from './glob.js'

let src: string
let vault: string
let tmp: string
const put = (base: string, rel: string, c: string): void => {
  mkdirSync(join(base, rel, '..'), { recursive: true })
  writeFileSync(join(base, rel), c)
}
const cfg = (over: Record<string, unknown> = {}) =>
  parseConfig({ source: src, vault, topics: { notes: 'alpha', 'deep/inner': 'beta' }, ...over })
const snapshot = (d: string): string[] =>
  existsSync(d)
    ? readdirSync(d, { recursive: true })
        .map(String)
        .filter(f => !f.startsWith('anatomy'))
        .sort()
    : []

beforeEach(() => {
  tmp = mkdtempSync(join(tmpdir(), 'imp-'))
  src = join(tmp, 'src')
  vault = join(tmp, 'vault')
  mkdirSync(src)
  mkdirSync(vault)
  mkdirSync(join(vault, 'anatomy'))
  writeFileSync(
    join(vault, 'anatomy/topics.md'),
    '| Topic | Description |\n| ----- | ----------- |\n',
  )
  writeFileSync(join(vault, 'anatomy/preferences.md'), '# Preferences\n')
  put(src, 'notes/a.md', '---\ntitle: A\nauthor: bob\n---\nbody a\n')
  put(src, 'notes/sub/b.md', 'no frontmatter\n')
  put(src, 'deep/inner/c.md', '---\nname: C\ndate: 2020-01-02\n---\nc\n')
})

describe('AC1 dry-run report', () => {
  it('lists source/target/action/reason and writes nothing', () => {
    const plan = buildPlan(cfg(), nodeFsImpl)
    expect(plan.entries.map(e => [e.source, e.target, e.action])).toEqual([
      ['deep/inner/c.md', 'intelligence/beta/c.md', 'create'],
      ['notes/a.md', 'intelligence/alpha/a.md', 'create'],
      ['notes/sub/b.md', 'intelligence/alpha/sub/b.md', 'create'],
    ])
    expect(renderReport(plan)).toContain(
      'create deep/inner/c.md -> intelligence/beta/c.md (new file)',
    )
    expect(snapshot(vault)).toEqual([])
  })
  it('CLI defaults to dry-run', () => {
    const p = join(tmp, 'c.json')
    writeFileSync(p, JSON.stringify({ source: src, vault, topics: { notes: 'alpha' } }))
    const out: string[] = []
    expect(run([p], s => out.push(s))).toBe(0)
    expect(out.join('\n')).toContain('dry-run: nothing written')
    expect(snapshot(vault)).toEqual([])
  })
  it('skips unmapped folders, honours include/exclude', () => {
    put(src, 'other/x.md', 'x')
    put(src, 'notes/skip.txt', 't')
    const plan = buildPlan(cfg({ include: ['**/*.md'], exclude: ['notes/sub/**'] }), nodeFsImpl)
    expect(plan.entries.find(e => e.source === 'other/x.md')?.action).toBe('skip')
    expect(plan.entries.some(e => e.source.endsWith('b.md') || e.source.endsWith('.txt'))).toBe(
      false,
    )
  })
  it('empty include match warns', () => {
    const plan = buildPlan(cfg({ include: ['*.nope'] }), nodeFsImpl)
    expect(plan.entries).toEqual([])
    expect(renderReport(plan)).toContain('warning: no files matched')
  })
})

describe('AC2 apply', () => {
  it('writes exactly the reported files', () => {
    const c = cfg()
    const plan = buildPlan(c, nodeFsImpl)
    const written = applyPlan(plan, c, nodeFsImpl)
    expect(written.sort()).toEqual(plan.entries.map(e => e.target).sort())
    expect(existsSync(join(vault, 'intelligence/alpha/sub/b.md'))).toBe(true)
  })
  it('CLI --apply writes; --apply with --dry-run is rejected', () => {
    const p = join(tmp, 'c.json')
    writeFileSync(p, JSON.stringify({ source: src, vault, topics: { notes: 'alpha' } }))
    const out: string[] = []
    expect(run([p, '--apply'], s => out.push(s))).toBe(0)
    expect(existsSync(join(vault, 'intelligence/alpha/a.md'))).toBe(true)
    expect(run([p, '--apply', '--dry-run'], () => {})).toBe(2)
    expect(run([], () => {})).toBe(2)
  })
})

describe('AC3 frontmatter', () => {
  it('normalizes and preserves unknown keys as $legacy_*', () => {
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const a = readFileSync(join(vault, 'intelligence/alpha/a.md'), 'utf8')
    const { data, body } = splitFrontmatter(a)
    expect(data).toMatchObject({ title: 'A', type: 'entity', $legacy_author: 'bob' })
    expect(body).toBe('body a\n')
    const cc = splitFrontmatter(readFileSync(join(vault, 'intelligence/beta/c.md'), 'utf8')).data
    expect(cc).toMatchObject({ title: 'C' })
    expect(String(cc['created'])).toContain('2020-01-02')
    const b = splitFrontmatter(readFileSync(join(vault, 'intelligence/alpha/sub/b.md'), 'utf8'))
    expect(b.data['title']).toBe('b')
  })
  it('keeps tags, ignores malformed frontmatter', () => {
    expect(
      normalizeFrontmatter({ tags: ['x'], modified: '2021-01-01' }, { title: 't', date: 'd' }),
    ).toMatchObject({
      tags: ['x'],
      updated: '2021-01-01',
      created: 'd',
    })
    expect(splitFrontmatter('---\n: : [\n---\nx').data).toEqual({})
    expect(splitFrontmatter('---\n- a\n---\nx').data).toEqual({})
  })
})

describe('AC4 deny-list', () => {
  const secrets = ['notes/credentials-prod.json', 'notes/k.pem', 'notes/id.key', 'notes/.env.local']
  it('never copies secrets, even when included explicitly', () => {
    for (const s of secrets) put(src, s, 'secret')
    const c = cfg({ include: ['**/*', 'notes/.env*', 'notes/*.pem'], deny: [] })
    const plan = buildPlan(c, nodeFsImpl)
    applyPlan(plan, c, nodeFsImpl)
    for (const s of secrets) expect(plan.entries.find(e => e.source === s)?.action).toBe('denied')
    expect(snapshot(vault).some(f => /credentials|\.pem|\.key|\.env/.test(f))).toBe(false)
  })
  it('config can only extend, never shrink', () => {
    put(src, 'notes/extra.secret', 's')
    put(src, 'notes/k.pem', 's')
    const plan = buildPlan(cfg({ deny: ['*.secret'] }), nodeFsImpl)
    expect(plan.entries.find(e => e.source === 'notes/extra.secret')?.action).toBe('denied')
    expect(plan.entries.find(e => e.source === 'notes/k.pem')?.action).toBe('denied')
    expect(isDenied('a/b/.env')).toBe(true)
    expect(isDenied('a/ok.md')).toBe(false)
  })
})

describe('AC5 existing targets', () => {
  it('reports update with textual diff; unchanged is skip', () => {
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    expect(buildPlan(c, nodeFsImpl).entries.every(e => e.action === 'skip')).toBe(true)
    put(vault, 'intelligence/alpha/a.md', 'old\nbody a\n')
    const e = buildPlan(c, nodeFsImpl).entries.find(x => x.source === 'notes/a.md')
    expect(e?.action).toBe('update')
    expect(e?.diff).toContain('- old')
    expect(e?.diff).toContain('+ title: A')
    expect(renderReport({ entries: [e!], warnings: [] })).toContain('    - old')
  })
  it('diff handles tails on both sides', () => {
    put(vault, 'intelligence/alpha/a.md', 'x\n')
    const e = buildPlan(cfg(), nodeFsImpl).entries.find(x => x.source === 'notes/a.md')
    expect(e?.diff).toContain('- x')
  })
})

describe('edge cases', () => {
  it('missing source fails fast', () => {
    expect(() => buildPlan(cfg({ source: join(tmp, 'nope') }), nodeFsImpl)).toThrow(ImportError)
    expect(run([join(tmp, 'nope.json')], () => {})).toBe(1)
  })
  it('unreadable source reports error', () => {
    const fs = {
      ...nodeFsImpl,
      realpath: () => {
        throw new Error('EACCES')
      },
    }
    expect(() => buildPlan(cfg(), fs)).toThrow(/unreadable/)
  })
  it('invalid config names the field', () => {
    expect(() => parseConfig(null)).toThrow(ConfigError)
    expect(() => parseConfig({ vault, topics: { a: 'b' } })).toThrow('config.source')
    expect(() => parseConfig({ source: src, topics: { a: 'b' } })).toThrow('config.vault')
    expect(() => parseConfig({ source: src, vault })).toThrow('config.topics')
    expect(() => parseConfig({ source: src, vault, topics: { a: '../x' } })).toThrow(
      'config.topics.a',
    )
    expect(() => parseConfig({ source: src, vault, topics: { a: 'b' }, include: 'x' })).toThrow(
      'config.include',
    )
  })
  it('collision errors before any write', () => {
    put(src, 'deep/inner/a.md', 'dup')
    const c = cfg({ topics: { notes: 'same', 'deep/inner': 'same' } })
    expect(() => buildPlan(c, nodeFsImpl)).toThrow(/collision/)
    expect(snapshot(vault)).toEqual([])
  })
  it('symlinks escaping root are skipped and reported; inner ones followed', () => {
    const outside = join(tmp, 'outside')
    mkdirSync(outside)
    put(outside, 'leak.md', 'leak')
    symlinkSync(join(outside, 'leak.md'), join(src, 'notes/leak.md'))
    symlinkSync(outside, join(src, 'notes/dirlink'))
    symlinkSync(join(src, 'notes/a.md'), join(src, 'notes/alias.md'))
    symlinkSync(join(src, 'notes/sub'), join(src, 'notes/subalias'))
    const plan = buildPlan(cfg(), nodeFsImpl)
    const leak = plan.entries.find(e => e.source === 'notes/leak.md')
    expect(leak).toMatchObject({ action: 'skip', reason: 'symlink escapes source root' })
    expect(plan.entries.some(e => e.source === 'notes/alias.md' && e.action === 'create')).toBe(
      true,
    )
    expect(plan.entries.some(e => e.source.includes('subalias'))).toBe(false)
  })
  it('non-md files copied verbatim; glob helpers', () => {
    put(src, 'notes/d.txt', 'raw')
    const e = buildPlan(cfg(), nodeFsImpl).entries.find(x => x.source === 'notes/d.txt')
    expect(e?.content).toBe('raw')
    expect(globToRegExp('a/**/b?.md').test('a/x/y/bc.md')).toBe(true)
    expect(globToRegExp('**').test('a/b')).toBe(true)
    expect(globToRegExp('a.b').test('axb')).toBe(false)
  })
})
