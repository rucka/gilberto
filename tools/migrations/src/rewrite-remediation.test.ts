import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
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

describe('rewrite remediation r1', () => {
  it('r0-1: second --apply run reports no update and no link lines', () => {
    const tmp = mkdtempSync(join(tmpdir(), 'rem-idem-'))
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
    writeFileSync(join(src, 'notes/a.md'), 'see [[b]]\n')
    writeFileSync(join(src, 'notes/b.md'), 'back\n')
    const cfg = join(tmp, 'cfg.json')
    writeFileSync(cfg, JSON.stringify({ source: src, vault, topics: { notes: 'topic' } }))
    expect(run([cfg, '--apply'], () => {})).toBe(0)
    const out: string[] = []
    expect(run([cfg, '--apply'], s => out.push(s))).toBe(0)
    const lines = out.join('\n').split('\n')
    expect(lines.filter(l => /^update /.test(l))).toEqual([])
    expect(lines.filter(l => /^link /.test(l))).toEqual([])
  })

  it('r0-2: ambiguous basename resolves by relative path with uppercase folders', () => {
    const p = plan(
      ent('Topics/A/dup.md', 'intelligence/t/Topics/A/dup.md'),
      ent('Topics/B/dup.md', 'intelligence/t/Topics/B/dup.md'),
    )
    const [tok] = tokenize('[[dup]]')
    expect(resolve(tok!, p, [], 'Topics/A/x.md')).toEqual({
      target: 'intelligence/t/Topics/A/dup',
      changed: true,
    })
  })

  it('r0-3: inline code span does not cross a blank line', () => {
    const toks = tokenize('Use the ` key.\n\nSee [[note]].\n\nAnd ` again.\n')
    expect(toks.map(t => t.raw)).toEqual(['[[note]]'])
  })

  it('r0-4: table-escaped alias is rewritten, escape preserved', () => {
    const p = plan(ent('n/note.md', 'intelligence/t/note.md'))
    const r = rewriteText('| [[note\\|Alias]] |\n', 'n/x.md', p, [])
    expect(r.text).toContain('[[intelligence/t/note\\|Alias]]')
    expect(r.unresolved).toEqual([])
  })

  it('r0-1d: dry-run after --apply reports no update and no link lines', () => {
    const tmp = mkdtempSync(join(tmpdir(), 'rem-dry-'))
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
    writeFileSync(join(src, 'notes/a.md'), 'see [[b]]\n')
    writeFileSync(join(src, 'notes/b.md'), 'back\n')
    const cfg = join(tmp, 'cfg.json')
    writeFileSync(cfg, JSON.stringify({ source: src, vault, topics: { notes: 'topic' } }))
    expect(run([cfg, '--apply'], () => {})).toBe(0)
    const out: string[] = []
    expect(run([cfg], s => out.push(s))).toBe(0)
    const lines = out.join('\n').split('\n')
    expect(lines.filter(l => /^update /.test(l))).toEqual([])
    expect(lines.filter(l => /^link /.test(l))).toEqual([])
  })

  it('r0-2b: mixed-case target from uppercase folder resolves by relative path', () => {
    const p = plan(
      ent('Topics/A/dup.md', 'intelligence/t/Topics/A/dup.md'),
      ent('Topics/B/dup.md', 'intelligence/t/Topics/B/dup.md'),
    )
    const [tok] = tokenize('[[Dup]]')
    expect(resolve(tok!, p, [], 'Topics/A/x.md')).toEqual({
      target: 'intelligence/t/Topics/A/dup',
      changed: true,
    })
  })

  it('r0-4c: table-escaped alias on embed is rewritten, escape preserved', () => {
    const p = plan(ent('n/note.md', 'intelligence/t/note.md'))
    const r = rewriteText('| ![[note\\|Alias]] |\n', 'n/x.md', p, [])
    expect(r.text).toContain('![[intelligence/t/note\\|Alias]]')
    expect(r.unresolved).toEqual([])
  })
})
