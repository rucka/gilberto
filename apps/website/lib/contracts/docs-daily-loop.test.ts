import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, SKILL_NAME, mdxFiles, skillNames } from './docs-tree'

const DAILY = join(DOCS, 'guides', 'daily')
const OPS = join(DOCS, 'guides', 'operations')
const PAGES = [
  'morning-briefing',
  'pre-meeting',
  'weekly-and-on-demand',
  'reflect-day',
  'next-step',
]
const read = (f: string): string => readFileSync(f, 'utf8')
const daily = (s: string): string => read(join(DAILY, `${s}.mdx`))
const ops = (): string => read(join(OPS, 'cadences-and-hooks.mdx'))
const meta = (d: string): string[] =>
  (JSON.parse(read(join(d, 'meta.json'))) as { pages: string[] }).pages
const sectionOf = (t: string, h: string): string =>
  t.split(new RegExp(`^## ${h}$`, 'm'))[1]?.split(/^## /m)[0] ?? ''

const mine = (): string[] => [
  ...PAGES.map(p => join(DAILY, `${p}.mdx`)),
  join(OPS, 'cadences-and-hooks.mdx'),
]

describe('daily loop guides: pages (AC-1)', () => {
  it.each(PAGES)('guides/daily/%s exists', p => {
    expect(existsSync(join(DAILY, `${p}.mdx`))).toBe(true)
  })

  it('daily meta lists index then the five pages', () => {
    expect(meta(DAILY)).toEqual(['index', ...PAGES])
  })

  it('daily index links every page', () => {
    const t = read(join(DAILY, 'index.mdx'))
    for (const p of PAGES) expect(t, p).toContain(`/docs/guides/daily/${p}`)
  })

  it('operations lists cadences-and-hooks and the index links it', () => {
    expect(meta(OPS)).toEqual(['index', 'cadences-and-hooks', 'scopes', 'secrets-migration'])
    expect(read(join(OPS, 'index.mdx'))).toContain('/docs/guides/operations/cadences-and-hooks')
  })

  it('getting-started next-steps and the tutorial link the cadences page', () => {
    for (const f of [
      join(DOCS, 'getting-started', 'next-steps.mdx'),
      join(DOCS, 'tutorials', 'a-day-with-gilberto.mdx'),
    ])
      expect(read(f), f).toContain('/docs/guides/operations/cadences-and-hooks')
  })
})

describe('daily loop guides: content (AC-2, AC-3, AC-4)', () => {
  it('each guide says what it writes: the surface archetypes name file and section', () => {
    expect(sectionOf(daily('morning-briefing'), 'What it writes')).toMatch(/## Briefing/)
    for (const p of ['pre-meeting', 'weekly-and-on-demand'])
      expect(sectionOf(daily(p), 'What it writes'), p).toMatch(/nothing|does not write/i)
    expect(sectionOf(daily('reflect-day'), 'What it writes')).toMatch(/## Summary/)
    expect(sectionOf(daily('next-step'), 'What it writes')).toMatch(/nothing|does not write/i)
  })

  it('business rule: only morning-briefing writes the vault, stated on the surface pages', () => {
    for (const p of ['morning-briefing', 'pre-meeting', 'weekly-and-on-demand'])
      expect(daily(p), p).toMatch(/only `morning-briefing` writes/i)
  })

  it('reflect-day explains EVOLVE and accepting or declining a proposal', () => {
    const t = daily('reflect-day')
    expect(t).toContain('EVOLVE')
    expect(t).toContain('gilberto-capability-anatomy-evolution-check')
    expect(t).toContain('- [ ] accept')
    expect(t).toContain('- [ ] reject')
    expect(t).toMatch(/## Silence/)
  })

  it('cadences-and-hooks lists jobs, hooks, overrides and launchctl commands', () => {
    const t = ops()
    for (const s of [
      'com.foomakers.gilberto.morning-briefing',
      'com.foomakers.gilberto.reflect-day',
      'com.foomakers.gilberto.ingest',
      '07:00',
      '22:00',
      'SessionStart',
      'PreCompact',
      'SessionEnd',
      'gilberto-process-next',
      'gilberto-process-capture',
      'gilberto-process-reflect day',
      'anatomy/preferences.md',
      '## Cadences',
      'launchctl bootstrap',
      'launchctl bootout',
      'launchctl print',
    ])
      expect(t, s).toContain(s)
  })

  it('edge cases: sleeping Mac, once-a-day SessionEnd, Linux note', () => {
    const t = ops()
    expect(t).toMatch(/asleep/i)
    expect(t).toMatch(/once (a|per) day/i)
    expect(t).toMatch(/Linux/)
    expect(t).toMatch(/cron/)
    expect(t).toMatch(/systemd/)
  })
})

describe('daily loop guides: claims (AC-5, AC-6)', () => {
  it('every Planned mention carries its issue link', () => {
    for (const f of mine())
      for (const block of read(f).split(/\n\s*\n/))
        if (block.includes('**Planned**')) expect(block, f).toMatch(/\/issues\/\d+/)
  })

  it('weekly/monthly reflect jobs and calendar agenda are marked Planned', () => {
    expect(ops()).toMatch(/only the `day` cadence[^\n]*(weekly|monthly)/i)
    expect(daily('pre-meeting')).toMatch(/\*\*Planned\*\*[^\n]*calendar/i)
  })

  it.each(mine().map(f => [f.slice(DOCS.length + 1), f] as const))(
    '%s names only existing skills',
    (_, f) => {
      const known = skillNames()
      expect([...new Set(read(f).match(SKILL_NAME) ?? [])].filter(s => !known.has(s))).toEqual([])
    },
  )

  it('docs link contract covers the new pages', () => {
    expect(mdxFiles(DAILY).length).toBeGreaterThanOrEqual(PAGES.length + 1)
  })
})
