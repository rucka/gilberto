import { execFileSync, spawnSync } from 'node:child_process'
import {
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { parse } from 'yaml'
import { PILLARS, getSeedRoot } from './index.js'

const seed = getSeedRoot()
const read = (p: string) => readFileSync(join(seed, p), 'utf8')

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap(e =>
    e.isDirectory() ? walk(join(dir, e.name)) : [relative(seed, join(dir, e.name))],
  )
}

const frontmatter = (p: string): Record<string, unknown> => {
  const m = /^---\n([\s\S]*?)\n---\n/.exec(read(p))
  expect(m, `${p} has frontmatter`).not.toBeNull()
  return parse(m![1]!) as Record<string, unknown>
}

const headings = (p: string) => [...read(p).matchAll(/^## (.+)$/gm)].map(m => m[1])

describe('seed file list', () => {
  it('matches the contract', () => {
    expect(walk(seed).sort()).toEqual(
      [
        'anatomy/anatomy.md',
        'anatomy/gilberto.md',
        'anatomy/playbooks/.gitkeep',
        'anatomy/playbooks/intelligence/sources/ingest.md',
        'anatomy/playbooks/reflect/day/core.md',
        'anatomy/playbooks/reflect/day/external-sources.md',
        'anatomy/playbooks/structure/intelligence-ingested/core.md',
        'anatomy/playbooks/surface/morning-briefing/core.md',
        'anatomy/playbooks/surface/on-demand/core.md',
        'anatomy/playbooks/surface/pre-meeting/core.md',
        'anatomy/playbooks/surface/weekly/core.md',
        'anatomy/plugins.md',
        'anatomy/preferences.md',
        'anatomy/scopes.md',
        'anatomy/templates/.gitkeep',
        'anatomy/templates/intelligence/note/note.md',
        'anatomy/templates/journey/day/day.md',
        'anatomy/topics.md',
        'hooks/dispatch.sh',
        'launchd/ingest-watch.plist',
        'launchd/morning-briefing.plist',
        'launchd/reflect-day.plist',
        'skeleton/CLAUDE.md',
        'skeleton/_ingest/.gitkeep',
        ...PILLARS.map(p => `skeleton/${p}/${p}.md`),
        'skeleton/network/companies/.gitkeep',
        'skeleton/network/people/.gitkeep',
      ].sort(),
    )
  })

  it('has no registries.md / types.md', () => {
    const files = walk(join(seed, 'anatomy'))
    expect(files).not.toContain('anatomy/registries.md')
    expect(files).not.toContain('anatomy/types.md')
  })
})

describe('anatomy', () => {
  it('has required headings', () => {
    expect(headings('anatomy/anatomy.md')).toEqual(['Types', 'Relationship levels'])
    expect(headings('anatomy/preferences.md')).toEqual([
      'Silence',
      'Thresholds',
      'Cadences',
      'Integrations',
    ])
  })

  it('preferences cadences seed morning-briefing 07:00 and reflect-day 22:00', () => {
    const t = read('anatomy/preferences.md')
    expect(t).toMatch(/^- `morning-briefing: 07:00` — /m)
    expect(t).toMatch(/^- `reflect-day: 22:00` — /m)
  })

  it('preferences thresholds seed topic-stale-days: 30', () => {
    expect(read('anatomy/preferences.md')).toMatch(/^- `topic-stale-days: 30` — /m)
  })

  it('preferences thresholds seed evolve-min-pattern-frequency: 3 and evolve-lookback-days: 7', () => {
    const prefs = read('anatomy/preferences.md')
    expect(prefs).toMatch(/^- `evolve-min-pattern-frequency: 3` — /m)
    expect(prefs).toMatch(/^- `evolve-lookback-days: 7` — /m)
  })

  it('scopes registry is an empty placeholder', () => {
    const rows = read('anatomy/scopes.md')
      .split('\n')
      .filter(l => l.startsWith('|'))
    expect(rows).toHaveLength(2)
  })

  it.each(
    walk(join(seed, 'anatomy')).filter(
      f =>
        f.endsWith('.md') &&
        !f.includes('/playbooks/structure/') &&
        !f.includes('/playbooks/reflect/') &&
        !f.includes('/playbooks/surface/'),
    ),
  )('%s frontmatter parses', f => {
    expect(frontmatter(f)).toHaveProperty('type')
  })
})

describe('surface seed', () => {
  it.each(['pre-meeting', 'weekly', 'on-demand'])('playbook surface/%s dispatches summarize', a => {
    const fm = frontmatter(`anatomy/playbooks/surface/${a}/core.md`)
    expect(fm['event']).toBe(a)
    expect(fm['dispatch_to']).toEqual(['gilberto-capability-intelligence-summarize'])
    expect(fm['triggers']).toEqual([{ event: a }])
    expect(fm['silence_learned']).toEqual([])
  })
})

describe('reflect seed', () => {
  it('playbook reflect/day dispatches link-day, summarize, distill, evolution-check', () => {
    const fm = frontmatter('anatomy/playbooks/reflect/day/core.md')
    expect(fm['event']).toBe('day')
    expect(fm['dispatch_to']).toEqual([
      'gilberto-capability-journey-daily-link-day',
      'gilberto-capability-intelligence-summarize',
      'gilberto-capability-intelligence-distill',
      'gilberto-capability-anatomy-evolution-check',
    ])
    expect(fm['triggers']).toEqual([{ event: 'day' }])
  })
})

describe('reflect external-sources seed', () => {
  it('contributor is an opt-in no-op: event day, no active source', () => {
    const p = 'anatomy/playbooks/reflect/day/external-sources.md'
    expect(frontmatter(p)['event']).toBe('day')
    const live = readFileSync(join(seed, p), 'utf8').replace(/<!--[\s\S]*?-->/g, '')
    expect(live).not.toMatch(/^- id:/m)
  })
})

describe('structure seed (ingest → structure)', () => {
  it('playbook structure/intelligence-ingested dispatches archive, archive-source, refresh-index', () => {
    const fm = frontmatter('anatomy/playbooks/structure/intelligence-ingested/core.md')
    expect(fm['event']).toBe('intelligence-ingested')
    expect(fm['dispatch_to']).toEqual([
      'gilberto-capability-intelligence-archive',
      'gilberto-capability-intelligence-archive-source',
      'gilberto-capability-intelligence-refresh-index',
    ])
    expect(fm['triggers']).toEqual([{ event: 'intelligence-ingested' }])
    expect(fm['silence_learned']).toEqual([])
  })

  it('template intelligence/note is a pillar template', () => {
    const fm = frontmatter('anatomy/templates/intelligence/note/note.md')
    expect(fm['type']).toBe('intelligence-note')
    expect(fm['topics']).toEqual([])
    expect(fm['scope']).toBe('intelligence')
  })

  it('template journey/day is a pillar template with the day sections', () => {
    const fm = frontmatter('anatomy/templates/journey/day/day.md')
    expect(fm['type']).toBe('journey-day')
    expect(fm['topics']).toEqual([])
    expect(fm['scope']).toBe('journey')
    expect(headings('anatomy/templates/journey/day/day.md')).toEqual([
      'Briefing',
      'Summary',
      'Links',
    ])
  })

  it('source ingest is registered', () => {
    expect(frontmatter('anatomy/playbooks/intelligence/sources/ingest.md')['type']).toBe(
      'anatomy-sources',
    )
  })
})

describe('skeleton', () => {
  it.each(PILLARS)('%s folder-note', pillar => {
    const fm = frontmatter(`skeleton/${pillar}/${pillar}.md`)
    expect(fm['type']).toBe(`${pillar}-index`)
    expect(fm['topics']).toEqual([])
    expect(fm).toHaveProperty('created')
    expect(fm).toHaveProperty('updated')
  })

  it('pillar dirs equal PILLARS', () => {
    const dirs = readdirSync(join(seed, 'skeleton'), { withFileTypes: true })
      .filter(e => e.isDirectory() && e.name !== '_ingest')
      .map(e => e.name)
    expect(dirs.sort()).toEqual([...PILLARS].sort())
  })
})

describe('hooks', () => {
  const hook = join(seed, 'hooks/dispatch.sh')

  it('is executable and POSIX-valid', () => {
    expect(statSync(hook).mode & 0o111).not.toBe(0)
    expect(spawnSync('sh', ['-n', hook]).status).toBe(0)
  })

  it('exits 0 printing "skill not installed" when skill missing', () => {
    const r = spawnSync(hook, ['no-such-skill'], {
      encoding: 'utf8',
      env: { ...process.env, GILBERTO_SKILLS_DIR: '/nonexistent' },
    })
    expect(r.status).toBe(0)
    expect(r.stdout.trim()).toBe('skill not installed')
  })

  describe('with an existing skills dir', () => {
    const run = (skillsLayout: string[], skill: string) => {
      const root = mkdtempSync(join(tmpdir(), 'dispatch-'))
      const bin = join(root, 'bin')
      mkdirSync(bin)
      writeFileSync(join(bin, 'claude'), '#!/bin/sh\necho claude-stub\n', { mode: 0o755 })
      for (const s of skillsLayout) mkdirSync(join(root, 'plugins', s), { recursive: true })
      mkdirSync(join(root, 'plugins'), { recursive: true })
      try {
        return spawnSync(hook, [skill], {
          encoding: 'utf8',
          env: {
            ...process.env,
            PATH: `${bin}:/usr/bin:/bin`,
            GILBERTO_SKILLS_DIR: join(root, 'plugins'),
          },
        })
      } finally {
        rmSync(root, { recursive: true, force: true })
      }
    }

    it('exits 0 printing "skill not installed" when dir exists but skill absent', () => {
      const r = run(['p/skills/other'], 'no-such-skill')
      expect(r.status).toBe(0)
      expect(r.stdout.trim()).toBe('skill not installed')
    })

    it('runs claude when the skill is installed', () => {
      const r = run(['p/skills/wanted'], 'wanted')
      expect(r.status).toBe(0)
      expect(r.stdout.trim()).toBe('claude-stub')
    })
  })
})

describe('launchd', () => {
  it.each(['morning-briefing', 'reflect-day', 'ingest-watch'])('%s has placeholders', name => {
    const s = read(`launchd/${name}.plist`)
    expect(s).toContain('{{VAULT_ROOT}}')
    expect(s).toContain('{{LABEL_PREFIX}}')
    expect(s).not.toContain('RunAtLoad')
  })

  it('ingest-watch dispatches gilberto-process-ingest', () => {
    expect(read('launchd/ingest-watch.plist')).toMatch(
      /dispatch\.sh<\/string>\s*<string>gilberto-process-ingest<\/string>/,
    )
  })

  it('ingest-watch watches _ingest', () => {
    expect(read('launchd/ingest-watch.plist')).toMatch(
      /<key>WatchPaths<\/key>\s*<array>\s*<string>\{\{VAULT_ROOT\}\}\/_ingest<\/string>/,
    )
  })
})

describe('npm pack', () => {
  it('ships dist + seed (dotfiles, hook mode), excludes tests', () => {
    const pkgDir = fileURLToPath(new URL('..', import.meta.url))
    const out = execFileSync('npm', ['pack', '--dry-run', '--json'], {
      cwd: pkgDir,
      encoding: 'utf8',
    })
    const files = (JSON.parse(out) as [{ files: { path: string; mode: number }[] }])[0].files
    const paths = files.map(f => f.path)
    expect(paths).toContain('dist/index.js')
    expect(paths).toContain('seed/anatomy/playbooks/.gitkeep')
    expect(paths).toContain('seed/skeleton/_ingest/.gitkeep')
    expect(paths.filter(p => /\.test\./.test(p))).toEqual([])
    for (const f of walk(seed)) expect(paths).toContain(`seed/${f}`)
    expect(files.find(f => f.path === 'seed/hooks/dispatch.sh')!.mode & 0o111).not.toBe(0)
  }, 30_000)
})
