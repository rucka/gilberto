import { mkdirSync, mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { run } from '../import-intelligence.js'
import type { Fs } from './fs.js'
import { nodeFsImpl } from './fs.js'
import type { Plan, PlanEntry } from './plan.js'
import {
  applyRewrite,
  linkExitCode,
  renderLinkReport,
  resolve,
  rewritePlan,
  rewriteText,
  tokenize,
} from './links.js'

const ent = (
  source: string,
  target: string,
  action: PlanEntry['action'] = 'create',
): PlanEntry => ({
  source,
  target,
  action,
  reason: '',
})
const plan = (...entries: PlanEntry[]): Plan => ({ entries, warnings: [] })

const P = plan(
  ent('notes/alpha.md', 'intelligence/t/alpha.md'),
  ent('notes/deep/beta.md', 'intelligence/t/deep/beta.md'),
  ent('notes/img.png', 'intelligence/t/img.png'),
  ent('notes/k.pem', '', 'denied'),
  ent('notes/x/dup.md', 'intelligence/t/x/dup.md'),
  ent('notes/y/dup.md', 'intelligence/t/y/dup.md'),
)

describe('tokenize (AC-1, AC-5)', () => {
  it.each([
    ['[[n]]', { target: 'n', embed: false }],
    ['[[a/b/n]]', { target: 'a/b/n', embed: false }],
    ['[[n|alias]]', { target: 'n', alias: 'alias', embed: false }],
    ['[[n#h]]', { target: 'n', heading: 'h', embed: false }],
    ['[[n#h|al]]', { target: 'n', heading: 'h', alias: 'al', embed: false }],
    ['![[e]]', { target: 'e', embed: true }],
    ['![[e.png|100]]', { target: 'e.png', alias: '100', embed: true }],
  ])('%s', (raw, want) => {
    const [t, ...rest] = tokenize(`pre ${raw} post`)
    expect(rest).toEqual([])
    expect(t).toMatchObject({ ...want, raw, line: 1 })
  })

  it('line numbers and ranges', () => {
    const text = 'a\n\nx [[n]]'
    const [t] = tokenize(text)
    expect(t?.line).toBe(3)
    expect(text.slice(t?.start, t?.end)).toBe('[[n]]')
  })

  it.each([
    ['fenced', '```\n[[n]]\n```'],
    ['tilde fenced', '~~~js\n[[n]]\n~~~'],
    ['unclosed fence', '```\n[[n]]'],
    ['inline', 'a `[[n]]` b'],
    ['double backtick inline', 'a ``[[n]] ` x`` b'],
  ])('skips code: %s', (_, text) => expect(tokenize(text)).toEqual([]))

  it('link after code is found', () => {
    expect(tokenize('`c` [[n]]\n```\n[[x]]\n```\n[[m]]').map(t => t.target)).toEqual(['n', 'm'])
  })

  it.each([
    '[t](a.md)',
    'see https://x.io/a',
    '[[#only-heading]]',
    '[[]]',
    '[[http://x.io]]',
    '[ [n] ]',
  ])('ignores %s', text => expect(tokenize(text)).toEqual([]))
})

describe('resolve (AC-2, AC-3)', () => {
  const tok = (raw: string) => tokenize(raw)[0]!
  const r = (raw: string, from = 'notes/alpha.md', deny: string[] = []) =>
    resolve(tok(raw), P, deny, from)

  it.each([
    ['[[alpha]]', 'intelligence/t/alpha'],
    ['[[notes/alpha]]', 'intelligence/t/alpha'],
    ['[[beta]]', 'intelligence/t/deep/beta'],
    ['[[deep/beta]]', 'intelligence/t/deep/beta'],
    ['[[alpha.md]]', 'intelligence/t/alpha'],
    ['[[img.png]]', 'intelligence/t/img.png'],
    ['![[img.png]]', 'intelligence/t/img.png'],
    ['[[ALPHA]]', 'intelligence/t/alpha'],
  ])('%s -> %s', (raw, target) => expect(r(raw)).toEqual({ target, changed: true }))

  it('already rewritten link is unchanged', () =>
    expect(r('[[intelligence/t/alpha]]')).toEqual({
      target: 'intelligence/t/alpha',
      changed: false,
    }))

  it('missing', () => expect(r('[[nope]]')).toEqual({ unresolved: 'missing-target' }))
  it('asset needs full filename', () =>
    expect(r('[[img]]')).toEqual({ unresolved: 'missing-target' }))
  it('ambiguous basename', () => expect(r('[[dup]]')).toEqual({ unresolved: 'ambiguous' }))
  it('ambiguous resolved by relative path', () => {
    expect(r('[[dup]]', 'notes/x/other.md')).toEqual({
      target: 'intelligence/t/x/dup',
      changed: true,
    })
    expect(r('[[dup]]', 'notes/y/other.md')).toEqual({
      target: 'intelligence/t/y/dup',
      changed: true,
    })
    expect(r('[[../x/dup]]', 'notes/y/other.md')).toEqual({
      target: 'intelligence/t/x/dup',
      changed: true,
    })
  })
  it('path-qualified disambiguates', () =>
    expect(r('[[x/dup]]')).toEqual({ target: 'intelligence/t/x/dup', changed: true }))
  it('denied via plan', () => expect(r('[[k.pem]]')).toEqual({ unresolved: 'denied-target' }))
  it('denied via deny-list when not in plan', () => {
    expect(r('[[.env]]')).toEqual({ unresolved: 'denied-target' })
    expect(r('[[x.secret]]', 'notes/alpha.md', ['*.secret'])).toEqual({
      unresolved: 'denied-target',
    })
  })
  it('unmapped (skipped) entries are missing', () => {
    const p = plan(ent('o/u.md', '', 'skip'))
    expect(resolve(tok('[[u]]'), p, [], 'o/a.md')).toEqual({ unresolved: 'missing-target' })
  })
})

describe('rewriteText (AC-1)', () => {
  it('preserves alias, heading, embed', () => {
    const text = 'a [[alpha|A]] b [[beta#H]] ![[img.png|50]] ![[alpha]] [[deep/beta#h|x]]\n'
    const out = rewriteText(text, 'notes/z.md', P, [])
    expect(out.text).toBe(
      'a [[intelligence/t/alpha|A]] b [[intelligence/t/deep/beta#H]] ![[intelligence/t/img.png|50]] ![[intelligence/t/alpha]] [[intelligence/t/deep/beta#h|x]]\n',
    )
    expect(out.changes).toHaveLength(5)
    expect(out.changes[0]).toEqual({
      line: 1,
      before: '[[alpha|A]]',
      after: '[[intelligence/t/alpha|A]]',
    })
  })

  it('leaves code, md links, urls, unresolved untouched', () => {
    const text =
      '`[[alpha]]`\n```\n[[alpha]]\n```\n[t](alpha.md) https://x.io/alpha [[nope]] [[dup]] [[k.pem]]\n'
    const out = rewriteText(text, 'notes/z.md', P, [])
    expect(out.text).toBe(text)
    expect(out.changes).toEqual([])
    expect(out.unresolved.map(u => [u.line, u.raw, u.reason])).toEqual([
      [5, '[[nope]]', 'missing-target'],
      [5, '[[dup]]', 'ambiguous'],
      [5, '[[k.pem]]', 'denied-target'],
    ])
  })

  it('no links: unchanged, no rows', () => {
    const out = rewriteText('plain\n', 'notes/z.md', P, [])
    expect(out).toEqual({ text: 'plain\n', changes: [], unresolved: [] })
  })

  it('idempotent', () => {
    const once = rewriteText('[[alpha|A]] ![[img.png]] [[beta#h]]', 'notes/z.md', P, []).text
    const twice = rewriteText(once, 'notes/z.md', P, [])
    expect(twice.text).toBe(once)
    expect(twice.changes).toEqual([])
    expect(twice.unresolved).toEqual([])
  })
})

const cfgFor = (vault: string, deny: string[] = []) => ({
  source: '',
  vault,
  include: [],
  exclude: [],
  topics: {},
  deny,
})
const snap = (dir: string): Record<string, string> => {
  const out: Record<string, string> = {}
  const walk = (d: string): void => {
    for (const n of readdirSync(d)) {
      const p = join(d, n)
      if (statSync(p).isDirectory()) walk(p)
      else out[p.slice(dir.length)] = readFileSync(p, 'utf8')
    }
  }
  walk(dir)
  return out
}

describe('rewritePlan / applyRewrite (AC-3, AC-4)', () => {
  const setup = () => {
    const vault = mkdtempSync(join(tmpdir(), 'links-'))
    mkdirSync(join(vault, 'intelligence/t'), { recursive: true })
    const entries = [
      { ...ent('notes/a.md', 'intelligence/t/a.md'), content: 'see [[b]] and [[ghost]]\n' },
      { ...ent('notes/b.md', 'intelligence/t/b.md'), content: 'back [[a|A]]\n' },
      { ...ent('notes/none.md', 'intelligence/t/none.md'), content: 'no links\n' },
      { ...ent('notes/bin.png', 'intelligence/t/bin.png'), content: Buffer.from([0, 1, 2]) },
      ent('notes/k.pem', '', 'denied'),
    ]
    return { vault, p: plan(...entries) }
  }

  it('dry-run reports changes and writes nothing', () => {
    const { vault, p } = setup()
    const rep = rewritePlan(p, cfgFor(vault), nodeFsImpl)
    expect(rep.files.map(f => f.file)).toEqual(['intelligence/t/a.md', 'intelligence/t/b.md'])
    expect(snap(vault)).toEqual({})
    const txt = renderLinkReport(rep)
    expect(txt).toContain('intelligence/t/a.md:1 [[b]] -> [[intelligence/t/b]]')
    expect(txt).toContain('unresolved intelligence/t/a.md:1 [[ghost]] (missing-target)')
    expect(txt).not.toContain('none.md')
  })

  it('apply writes exactly the planned rewrites; rerun has no changes', () => {
    const { vault, p } = setup()
    const rep = rewritePlan(p, cfgFor(vault), nodeFsImpl)
    expect(applyRewrite(rep, cfgFor(vault), nodeFsImpl)).toEqual([
      'intelligence/t/a.md',
      'intelligence/t/b.md',
    ])
    expect(snap(vault)).toEqual({
      '/intelligence/t/a.md': 'see [[intelligence/t/b]] and [[ghost]]\n',
      '/intelligence/t/b.md': 'back [[intelligence/t/a|A]]\n',
    })
    const rerun = plan(
      ...p.entries.map(e => ({
        ...ent(e.source, e.target, e.action === 'denied' ? 'denied' : 'skip'),
      })),
    )
    const again = rewritePlan(rerun, cfgFor(vault), nodeFsImpl)
    expect(again.files).toEqual([])
    expect(again.unresolved).toHaveLength(1)
  })

  it('reads unchanged-skip entries from the vault', () => {
    const { vault } = setup()
    writeFileSync(join(vault, 'intelligence/t/s.md'), 'x [[s2]]\n')
    const p = plan(
      ent('n/s.md', 'intelligence/t/s.md', 'skip'),
      ent('n/s2.md', 'intelligence/t/s2.md', 'skip'),
    )
    const rep = rewritePlan(p, cfgFor(vault), nodeFsImpl)
    expect(rep.files[0]?.changes[0]?.after).toBe('[[intelligence/t/s2]]')
  })

  it('unreadable file reported, others continue', () => {
    const { vault, p } = setup()
    const bad: Fs = {
      ...nodeFsImpl,
      read: path => {
        if (path.endsWith('b.md')) throw new Error('EACCES')
        return nodeFsImpl.read(path)
      },
    }
    p.entries[1] = ent('notes/b.md', 'intelligence/t/b.md', 'skip')
    writeFileSync(join(vault, 'intelligence/t/b.md'), 'x')
    const rep = rewritePlan(p, cfgFor(vault), bad)
    expect(rep.errors).toEqual([{ file: 'intelligence/t/b.md', message: 'EACCES' }])
    expect(rep.files.map(f => f.file)).toEqual(['intelligence/t/a.md'])
    expect(renderLinkReport(rep)).toContain('error intelligence/t/b.md: EACCES')
  })

  it('--strict exit semantics', () => {
    const { vault, p } = setup()
    const rep = rewritePlan(p, cfgFor(vault), nodeFsImpl)
    expect(linkExitCode(rep, false)).toBe(0)
    expect(linkExitCode(rep, true)).toBe(1)
    expect(linkExitCode({ files: [], unresolved: [], errors: [] }, true)).toBe(0)
  })

  it('empty report renders nothing', () =>
    expect(renderLinkReport({ files: [], unresolved: [], errors: [] })).toBe(''))
})

describe('pipeline end to end (AC-1..4)', () => {
  const fixture = () => {
    const tmp = mkdtempSync(join(tmpdir(), 'links-e2e-'))
    const src = join(tmp, 'src')
    const vault = join(tmp, 'vault')
    mkdirSync(join(src, 'notes'), { recursive: true })
    mkdirSync(vault)
    mkdirSync(join(vault, 'anatomy'))
    writeFileSync(
      join(vault, 'anatomy/topics.md'),
      '| Topic | Description |\n| ----- | ----------- |\n',
    )
    writeFileSync(join(vault, 'anatomy/preferences.md'), '# Preferences\n')
    writeFileSync(join(src, 'notes/a.md'), 'see [[b#h|B]] ![[pic.png]] [[ghost]] `[[b]]`\n')
    writeFileSync(join(src, 'notes/b.md'), 'back [[a]]\n')
    writeFileSync(join(src, 'notes/pic.png'), 'png')
    writeFileSync(join(src, 'notes/s.pem'), 'secret')
    writeFileSync(join(src, 'notes/c.md'), '[[s.pem]]\n')
    const cfg = join(tmp, 'cfg.json')
    writeFileSync(cfg, JSON.stringify({ source: src, vault, topics: { notes: 'topic' } }))
    return { cfg, vault }
  }

  it('dry-run default: report only, nothing written', () => {
    const { cfg, vault } = fixture()
    const out: string[] = []
    expect(run([cfg], s => out.push(s))).toBe(0)
    const txt = out.join('\n')
    expect(txt).toContain('[[b#h|B]] -> [[intelligence/topic/b#h|B]]')
    expect(txt).toContain('![[pic.png]] -> ![[intelligence/topic/pic.png]]')
    expect(txt).toContain('[[ghost]] (missing-target)')
    expect(txt).toContain('[[s.pem]] (denied-target)')
    expect(readdirSync(vault)).toEqual(['anatomy'])
    expect(readFileSync(join(vault, 'anatomy/preferences.md'), 'utf8')).toBe('# Preferences\n')
  })

  it('--apply rewrites; rerun idempotent; --strict fails on unresolved', () => {
    const { cfg, vault } = fixture()
    expect(run([cfg, '--apply'], () => {})).toBe(0)
    const a = readFileSync(join(vault, 'intelligence/topic/a.md'), 'utf8')
    expect(a).toContain(
      '[[intelligence/topic/b#h|B]] ![[intelligence/topic/pic.png]] [[ghost]] `[[b]]`',
    )
    const before = snap(vault)
    const out: string[] = []
    expect(run([cfg, '--apply'], s => out.push(s))).toBe(0)
    expect(snap(vault)).toEqual(before)
    expect(out.join('\n')).toContain('unresolved')
    expect(run([cfg, '--strict'], () => {})).toBe(1)
  })
})
