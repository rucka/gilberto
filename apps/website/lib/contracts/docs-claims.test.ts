import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, mdxFiles } from './docs-tree'

/** issues verified OPEN (gh issue view N): the only ones a Planned line may link */
const OPEN_PLANNED = [5, 16, 25, 26, 27, 64, 65, 66, 67, 69]

const rel = (f: string) => f.slice(DOCS.length + 1)

describe('docs claims', () => {
  it('every Planned mention links only issues in OPEN_PLANNED', () => {
    const bad = mdxFiles().flatMap(f =>
      readFileSync(f, 'utf8')
        .split('\n')
        .flatMap((line, i) =>
          /planned/i.test(line)
            ? [...line.matchAll(/\/issues\/(\d+)\)/g)]
                .map(m => Number(m[1]))
                .filter(n => !OPEN_PLANNED.includes(n))
                .map(n => `${rel(f)}:${i + 1} #${n}`)
            : [],
        ),
    )
    expect(
      bad,
      'Planned mention links an issue not in OPEN_PLANNED: register the open issue number in OPEN_PLANNED (docs-claims.test.ts), or remove the Planned claim if the issue is closed',
    ).toEqual([])
  })

  it('philosophy states all seven principles (AC-1)', () => {
    const t = readFileSync(join(DOCS, 'concepts', 'philosophy.mdx'), 'utf8')
    for (const p of [
      'Own your data',
      'No lock-in',
      'Self-sufficient vault',
      'Conversational over procedural',
      'Confirm before acting',
      'Behavior as data',
      'Portable skills',
    ])
      expect(t, p).toContain(`**${p}**`)
  })

  it('architecture has every AC-2 section (AC-2)', () => {
    const t = readFileSync(join(DOCS, 'concepts', 'architecture.mdx'), 'utf8')
    for (const h of [
      'Repo versus vault',
      'Pillars and network',
      'Anatomy',
      'Skill taxonomy',
      'Cycles A and B',
      'Scheduling and hooks',
      'Plugins and connectors',
    ])
      expect(t, h).toMatch(new RegExp(`^## ${h}$`, 'm'))
  })

  it('architecture links ADR-0001..0004 and they resolve', () => {
    const t = readFileSync(join(DOCS, 'concepts', 'architecture.mdx'), 'utf8')
    const adr = join(DOCS, '..', '..', '..', '..', '.pair', 'adoption', 'tech', 'adr')
    for (const n of ['0001', '0002', '0003', '0004']) {
      const m = new RegExp(`adr/(${n}-[\\w-]+\\.md)`).exec(t)
      expect(m, `ADR-${n} link`).not.toBeNull()
      expect(existsSync(join(adr, m?.[1] ?? 'missing')), `ADR-${n} file`).toBe(true)
    }
  })
})
