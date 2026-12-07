import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { run } from '../import-intelligence.js'
import type { Plan, PlanEntry } from './plan.js'
import { resolve, rewriteText, tokenize } from './links.js'

const ent = (source: string, target: string): PlanEntry => ({
  source,
  target,
  action: 'create',
  reason: '',
})
const plan = (...entries: PlanEntry[]): Plan => ({ entries, warnings: [] })

const fixture = (a: string): { cfg: string; srcA: string; vault: string } => {
  const tmp = mkdtempSync(join(tmpdir(), 'rem-ctl-'))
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
  writeFileSync(join(src, 'notes/a.md'), a)
  writeFileSync(join(src, 'notes/b.md'), 'back\n')
  const cfg = join(tmp, 'cfg.json')
  writeFileSync(cfg, JSON.stringify({ source: src, vault, topics: { notes: 'topic' } }))
  return { cfg, srcA: join(src, 'notes/a.md'), vault }
}
const exec = (argv: string[]): { code: number; lines: string[] } => {
  const out: string[] = []
  const code = run(argv, s => out.push(s))
  return { code, lines: out.join('\n').split('\n') }
}

describe('rewrite remediation r1 controls', () => {
  it('c-r0-1a: first --apply emits link row and writes rewritten link', () => {
    const f = fixture('see [[b]]\n')
    const r = exec([f.cfg, '--apply'])
    expect(r.code).toBe(0)
    const re = /^link intelligence\/topic\/a\.md:\d+ \[\[b\]\] -> \[\[intelligence\/topic\/b\]\]$/
    expect(r.lines.filter(l => re.test(l))).toHaveLength(1)
    expect(readFileSync(join(f.vault, 'intelligence/topic/a.md'), 'utf8')).toContain(
      'see [[intelligence/topic/b]]\n',
    )
  })

  it('c-r0-1b: second --apply still reports unresolved links', () => {
    const f = fixture('see [[b]] and [[ghost]]\n')
    exec([f.cfg, '--apply'])
    const r = exec([f.cfg, '--apply'])
    expect(
      r.lines.filter(l => /^unresolved .*\[\[ghost\]\] \(missing-target\)$/.test(l)),
    ).toHaveLength(1)
  })

  it('c-r0-1c: changed source after --apply is reported as update', () => {
    const f = fixture('see [[b]]\n')
    exec([f.cfg, '--apply'])
    writeFileSync(f.srcA, 'see [[b]] again\n')
    const r = exec([f.cfg, '--apply'])
    expect(r.lines.filter(l => /^update /.test(l))).toHaveLength(1)
  })

  it('c-r0-2a: real ambiguity with uppercase folders stays ambiguous', () => {
    const p = plan(
      ent('Topics/A/dup.md', 'intelligence/t/Topics/A/dup.md'),
      ent('Topics/B/dup.md', 'intelligence/t/Topics/B/dup.md'),
    )
    const [tok] = tokenize('[[dup]]')
    expect(resolve(tok!, p, [], 'Topics/C/x.md')).toEqual({ unresolved: 'ambiguous' })
  })

  it('c-r0-3a: single-backtick span masks link', () => {
    expect(tokenize('Use `[[note]]` here.\n')).toEqual([])
  })

  it('c-r0-3b: double-backtick span masks link', () => {
    expect(tokenize('Use ``[[note]]`` here.\n')).toEqual([])
  })

  it('c-r0-3c: multi-line span without blank line masks link', () => {
    expect(tokenize('Use `a\n[[note]]` b.\n')).toEqual([])
  })

  it('c-r0-4a: plain pipe alias is rewritten without escape', () => {
    const p = plan(ent('n/note.md', 'intelligence/t/note.md'))
    const r = rewriteText('[[note|Alias]]\n', 'n/x.md', p, [])
    expect(r.text).toBe('[[intelligence/t/note|Alias]]\n')
    expect(r.unresolved).toEqual([])
  })

  it('c-r0-4b: table-escaped alias with heading keeps escape in heading', () => {
    const p = plan(ent('n/note.md', 'intelligence/t/note.md'))
    const r = rewriteText('| [[note#Sec\\|Alias]] |\n', 'n/x.md', p, [])
    expect(r.text).toContain('[[intelligence/t/note#Sec\\|Alias]]')
    expect(r.unresolved).toEqual([])
  })
})
