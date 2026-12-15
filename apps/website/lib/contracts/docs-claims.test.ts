import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, mdxFiles } from './docs-tree'

describe('docs claims', () => {
  it('public docs omit links to project issues and pull requests', () => {
    const files = [...mdxFiles(), ...mdxFiles(join(DOCS, '..', 'translations'))]
    const bad = files.filter(f =>
      /github\.com\/rucka\/gilberto\/(?:issues|pull)\/\d+/.test(readFileSync(f, 'utf8')),
    )
    expect(bad).toEqual([])
  })

  it('philosophy states all seven principles (AC-1)', () => {
    const t = readFileSync(join(DOCS, 'concepts', 'index.mdx'), 'utf8')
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

  it('public docs and README omit internal ADR references (#255)', () => {
    const files = [...mdxFiles(), join(DOCS, '../../../..', 'README.md')]
    const internal = files.filter(f =>
      /\bADR[- ]\d+\b|\/adoption\/tech\/adr(?:\/|\))/i.test(readFileSync(f, 'utf8')),
    )
    expect(internal).toEqual([])
  })

  it('shows the install skeleton as a directory tree with topic history (#255)', () => {
    const t = readFileSync(join(DOCS, 'getting-started', 'what-install-writes.mdx'), 'utf8')
    const skeleton = t.split('## Step 4 — skeleton')[1]?.split('## Step 5')[0]
    expect(skeleton).toContain(
      [
        '├── pulse/',
        '│   ├── pulse.md',
        '│   └── <topic>/',
        '│       ├── <topic>.md',
        '│       └── history/',
      ].join('\n'),
    )
  })
})
