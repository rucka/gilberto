import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, REPO } from './docs-tree'

const GS = join(DOCS, 'getting-started')
const PAGES = [
  join(GS, 'install.mdx'),
  join(GS, 'quickstart.mdx'),
  join(GS, 'what-install-writes.mdx'),
  join(GS, 'next-steps.mdx'),
  join(DOCS, 'tutorials', 'a-day-with-gilberto.mdx'),
]
const read = (f: string): string => readFileSync(f, 'utf8')

const walk = (dir: string, keep: (p: string) => boolean): string[] =>
  readdirSync(dir).flatMap(n => {
    if (n === 'node_modules' || n === 'dist') return []
    const p = join(dir, n)
    return statSync(p).isDirectory() ? walk(p, keep) : keep(p) ? [p] : []
  })

const FLAG = /(?<![\w-])--[a-z][a-z0-9]*(?:-[a-z0-9]+)*/g
const flagsIn = (t: string): Set<string> => new Set(t.match(FLAG) ?? [])

const SKILL =
  /(?<![\w@-])(?:gilberto-(?:process|capability)|mechanic|utility|connector)-[a-z0-9]+(?:-[a-z0-9]+)*/g

const cliSource = join(REPO, 'apps', 'cli', 'src')
const knownFlags = (): Set<string> => {
  const src = walk(cliSource, p => p.endsWith('.ts') && !p.includes('.test.')).map(read)
  const skills = walk(join(REPO, 'plugins'), p => p.endsWith('SKILL.md')).map(read)
  const external = ['--version', '--help', '--now'] // commander-generated flags and systemctl --now
  return new Set([...external, ...[...src, ...skills].flatMap(t => [...flagsIn(t)])])
}

const knownSkills = (): Set<string> => {
  const plugins = join(REPO, 'plugins')
  const names = readdirSync(plugins).flatMap(p => {
    const sk = join(plugins, p, 'skills')
    return existsSync(sk) ? readdirSync(sk) : []
  })
  return new Set(names)
}

const rel = (f: string): string => f.slice(DOCS.length + 1)

describe('getting-started docs pages (AC-1..5)', () => {
  it.each(PAGES.map(f => [rel(f), f] as const))('%s exists', (_, f) => {
    expect(existsSync(f)).toBe(true)
  })

  it('getting-started lists its pages in reading order', () => {
    const meta = JSON.parse(read(join(GS, 'meta.json'))) as { pages: string[] }
    expect(meta.pages).toEqual(['install', 'quickstart', 'what-install-writes', 'next-steps'])
  })

  it('tutorials lists a-day-with-gilberto', () => {
    const meta = JSON.parse(read(join(DOCS, 'tutorials', 'meta.json'))) as { pages: string[] }
    expect(meta.pages).toContain('a-day-with-gilberto')
  })

  it('install covers prerequisites, both paths and exit codes (AC-1)', () => {
    const t = read(join(GS, 'install.mdx'))
    expect(t).toMatch(/Node(\.js)? ≥ 22\.12/)
    expect(t).toMatch(/AI assistant/)
    expect(t).toMatch(/^## Path A/m)
    expect(t).toMatch(/^## Path B/m)
    expect(t).toContain('/plugin marketplace add')
    expect(t).toContain('/gilberto\n')
    expect(t).not.toContain('gilberto-process-vault-bootstrap')
    expect(t).toContain('npx gilberto')
    expect(t).toMatch(/gilberto install <vault>|gilberto install ~\/vault/)
    expect(t).toContain('Both paths converge on `gilberto install`')
  })

  it('install flags and exit codes equal the CLI install metadata (AC-1, ADR-0002)', () => {
    const meta = read(join(cliSource, 'commands', 'install', 'metadata.ts'))
    const cliFlags = [...meta.matchAll(/flags: '([^']+)'/g)].flatMap(m => [...flagsIn(m[1] ?? '')])
    const t = read(join(GS, 'install.mdx'))
    const section = t.split(/^### Flags$/m)[1]?.split(/^## /m)[0] ?? ''
    expect(cliFlags.length).toBeGreaterThan(0)
    expect([...flagsIn(section)].sort()).toEqual([...new Set(cliFlags)].sort())

    const codes = /exit codes: ([^']+)'/.exec(meta)?.[1] ?? ''
    const cliCodes = [...codes.matchAll(/(?:^|, )(\d+) /g)].map(m => m[1])
    const exit = t.split(/^## Exit codes$/m)[1] ?? ''
    const docCodes = [...exit.matchAll(/^\| (\d+) \|/gm)].map(m => m[1])
    expect(cliCodes.length).toBeGreaterThan(0)
    expect(docCodes).toEqual(cliCodes)
  })

  it('install troubleshooting covers the four named failures', () => {
    const t = read(join(GS, 'install.mdx'))
    const ts = t.split(/^## Troubleshooting$/m)[1] ?? ''
    expect(ts).not.toBe('')
    for (const h of [/Node.*too old/i, /CLI missing/i, /existing vault/i, /launchd.*not loaded/i])
      expect(ts).toMatch(h)
  })

  it('quickstart walks vault, first capture via _ingest/ and first briefing, each with an expected result (AC-2)', () => {
    const t = read(join(GS, 'quickstart.mdx'))
    expect(t).toMatch(/gilberto install/)
    expect(t).toContain('_ingest/')
    expect(t).toContain('/gilberto-process-ingest')
    expect(t).toContain('/gilberto-process-surface morning-briefing')
    const steps = t.split(/^## Step \d+/m).slice(1)
    expect(steps.length).toBeGreaterThanOrEqual(3)
    for (const s of steps) {
      expect(s, 'command block').toMatch(/```(bash|text)/)
      expect(s, 'expected result').toMatch(/\*\*Expected\*\*/)
    }
    expect(t).toMatch(/macOS/)
    expect(t).toMatch(/Linux/)
  })

  it('what-install-writes matches install output: layout, hooks, plists (AC-3)', () => {
    const t = read(join(GS, 'what-install-writes.mdx'))
    for (const s of ['_ingest/', 'anatomy/', '.claude/hooks', '.claude/settings.json'])
      expect(t, s).toContain(s)
    for (const id of ['session-start', 'pre-compact', 'session-end'])
      expect(t, id).toContain('gilberto.' + id)
    for (const l of ['ingest', 'morning-briefing', 'reflect-day'])
      expect(t, l).toContain('com.foomakers.gilberto.' + l)
  })

  it('next-steps links daily, capture and ACT guides and concepts (AC-4)', () => {
    const t = read(join(GS, 'next-steps.mdx'))
    for (const u of [
      '/docs/guides/daily',
      '/docs/guides/capture',
      '/docs/guides/act',
      '/docs/concepts',
      '/docs/tutorials/a-day-with-gilberto',
    ])
      expect(t, u).toContain(u)
  })

  it('tutorial walks the day in order with shipped skills only (AC-5)', () => {
    const t = read(join(DOCS, 'tutorials', 'a-day-with-gilberto.mdx'))
    const at = (s: string): number => t.indexOf(s)
    const order = ['## 07:00', '— Capture', '— Act', '## 22:00']
    order.forEach(s => expect(at(s), s).toBeGreaterThan(-1))
    expect(order.map(at)).toEqual([...order.map(at)].sort((a, b) => a - b))
    for (const s of [
      'gilberto-process-surface',
      'gilberto-process-ingest',
      'gilberto-process-act',
      'gilberto-process-reflect',
    ])
      expect(t, s).toContain(s)
    expect(t).not.toMatch(/\*\*Planned\*\*/)
  })
})

describe('docs command and skill parity (AC-6)', () => {
  it('extractors find flags and skills', () => {
    expect([...flagsIn('use --no-hooks and --seed-topics <x>, not -v or a--b')].sort()).toEqual([
      '--no-hooks',
      '--seed-topics',
    ])
    expect([
      ...('/gilberto-process-surface x mechanic-vault-new @a/gilberto-vault-bootstrap'.match(
        SKILL,
      ) ?? []),
    ]).toEqual(['gilberto-process-surface', 'mechanic-vault-new'])
  })

  it('parity catches an unknown name', () => {
    expect(knownSkills().has('gilberto-process-nope')).toBe(false)
    expect(knownFlags().has('--nope-flag')).toBe(false)
  })

  it.each(PAGES.map(f => [rel(f), f] as const))('%s names only existing CLI flags', (_, f) => {
    if (!existsSync(f)) throw new Error('page missing')
    const known = knownFlags()
    const bad = [...flagsIn(read(f))].filter(x => !known.has(x))
    expect(bad).toEqual([])
  })

  it.each(PAGES.map(f => [rel(f), f] as const))('%s names only existing skills', (_, f) => {
    if (!existsSync(f)) throw new Error('page missing')
    const known = knownSkills()
    const bad = [...new Set(read(f).match(SKILL) ?? [])].filter(x => !known.has(x))
    expect(bad).toEqual([])
  })
})

describe('launchd job claims need the first-run caveat', () => {
  it.each([PAGES[1], PAGES[4]].map(f => [rel(f), f] as const))('%s', (_, f) => {
    const bad = read(f)
      .split('\n')
      .filter(l => /\bjob\b/.test(l) && !/first manual run|reflect-day/.test(l))
    expect(bad).toEqual([])
  })
})

describe('job activation claims match the skill source', () => {
  const skillsDir = join(REPO, 'plugins', 'gilberto-core', 'skills')
  // first-run: SKILL.md Run flow starts with a "First run: activation" step; hook: it does not (SessionEnd hook is the day-one path)
  const MECH = {
    ingest: { skill: 'gilberto-process-ingest', how: 'first-run' },
    'morning-briefing': { skill: 'gilberto-process-surface', how: 'first-run' },
    'reflect-day': { skill: 'gilberto-process-reflect', how: 'hook' },
  } as const
  const skillMd = (s: string): string => read(join(skillsDir, s, 'SKILL.md'))
  const tutorial = read(join(DOCS, 'tutorials', 'a-day-with-gilberto.mdx'))
  const skillsRef = read(join(DOCS, 'reference', 'skills.mdx'))

  it.each(Object.entries(MECH))('mechanism map is true for %s', (_, m) => {
    expect(/^## First run: activation/m.test(skillMd(m.skill))).toBe(m.how === 'first-run')
  })

  it.each(Object.entries(MECH))('tutorial claims for %s job match its mechanism', (job, m) => {
    const label =
      job === 'reflect-day' ? 'reflect-day' : job === 'ingest' ? 'ingest' : 'morning-briefing'
    const lines = tutorial.split('\n').filter(l => l.includes(label) && /\bjob\b/.test(l))
    expect(lines.length).toBeGreaterThan(0)
    for (const l of lines) {
      if (m.how === 'first-run') expect(l).toMatch(/first manual run/)
      else {
        expect(l).not.toMatch(/first (manual )?run/)
        expect(l).toMatch(/SessionEnd/)
      }
    }
  })

  it.each(walk(DOCS, p => /\.mdx?$/.test(p)).map(f => [rel(f), f] as const))(
    '%s makes no blanket or wrong activation claim',
    (_, f) => {
      const bad = read(f)
        .split('\n')
        .filter(
          l =>
            /(each|every|all) process skill/i.test(l) ||
            (/\b(activat|loads? (its|the|own))/i.test(l) &&
              /\b(structure|act|reflect)\b/.test(l) &&
              /first run/i.test(l) &&
              !/reflect[^.]*(activate\.py|SessionEnd)/.test(l)),
        )
      expect(bad).toEqual([])
    },
  )

  it('skills reference does not claim first-run loading for reflect', () => {
    const row = skillsRef.split('\n').find(l => l.includes('| `gilberto-process-reflect`')) ?? ''
    expect(row).not.toMatch(/first run loads/)
  })
})
