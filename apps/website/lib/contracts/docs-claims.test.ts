import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, mdxFiles } from './docs-tree'

/** issues known closed: shipped capabilities must not be marked Planned */
const CLOSED = [20, 59, 76]

const rel = (f: string) => f.slice(DOCS.length + 1)

describe('docs claims', () => {
  it('no Planned mention links a closed issue', () => {
    const bad = mdxFiles().flatMap(f =>
      readFileSync(f, 'utf8')
        .split('\n')
        .flatMap((line, i) =>
          /planned/i.test(line)
            ? CLOSED.filter(n => line.includes(`/issues/${n})`)).map(
                n => `${rel(f)}:${i + 1} #${n}`,
              )
            : [],
        ),
    )
    expect(bad).toEqual([])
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
