import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, mdxFiles } from './docs-tree'

/** guide groups already on the five-heading skeleton; add a group when its guides adopt it */
export const SKELETON_GROUPS = [
  'daily',
  'operations',
  'capture',
  'intelligence',
  'vault',
  'act',
  'connectors',
]
export const SKELETON = ['When to use', 'Run', 'What it writes', 'Example', 'Troubleshooting']

export const headings = (text: string): string[] =>
  [...text.matchAll(/^## (.+)$/gm)].map(m => m[1] ?? '')

export const skeletonMissing = (text: string): string[] => {
  const h = headings(text)
  const missing = SKELETON.filter(s => !h.includes(s))
  const pos = SKELETON.map(s => h.indexOf(s)).filter(p => p >= 0)
  return missing.length || pos.every((p, i) => i === 0 || p > (pos[i - 1] ?? 0))
    ? missing
    : ['order']
}

const pages = SKELETON_GROUPS.flatMap(g =>
  mdxFiles(join(DOCS, 'guides', g)).filter(f => !f.endsWith('index.mdx')),
)

describe('guide skeleton', () => {
  it('checker flags a missing heading and a wrong order', () => {
    expect(skeletonMissing('## When to use\n## Run\n## Example')).toEqual([
      'What it writes',
      'Troubleshooting',
    ])
    expect(
      skeletonMissing('## Run\n## When to use\n## What it writes\n## Example\n## Troubleshooting'),
    ).toEqual(['order'])
    expect(skeletonMissing(SKELETON.map(s => `## ${s}`).join('\n'))).toEqual([])
  })

  it.each(pages.map(f => [f.slice(DOCS.length + 1), f] as const))(
    '%s has the five headings in order',
    (_, f) => {
      expect(skeletonMissing(readFileSync(f, 'utf8'))).toEqual([])
    },
  )
})
