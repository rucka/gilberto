import { describe, expect, it } from 'vitest'
import { join } from 'node:path'
import { findReferences, templateTypes } from './references.js'
import { makeVault, write } from './testkit.js'

const note = (t: string): string => `---\ntype: ${t}\n---\nbody`

describe('references', () => {
  it('templateTypes derives <pillar>-<template>', () => {
    const t = templateTypes([
      join('anatomy', 'templates', 'pulse', 'habit', 'a.md'),
      join('anatomy', 'templates', 'pulse', 'habit', 'sub', 'b.md'),
      join('anatomy', 'playbooks', 'surface', 'daily', 'p.md'),
    ])
    expect([...t]).toEqual(['pulse-habit'])
  })

  it('finds matching notes only; ignores anatomy, dot-dirs, no frontmatter', () => {
    const v = makeVault()
    write(v, 'pulse/h1.md', note('pulse-habit'))
    write(v, 'x/h2.md', note('"pulse-habit"'))
    write(v, 'x/other.md', note('pulse-other'))
    write(v, 'x/none.md', 'no frontmatter')
    write(v, 'anatomy/h3.md', note('pulse-habit'))
    write(v, '.obsidian/h4.md', note('pulse-habit'))
    expect(findReferences(v, new Set(['pulse-habit']))).toEqual([
      join('pulse', 'h1.md'),
      join('x', 'h2.md'),
    ])
    expect(findReferences(v, new Set())).toEqual([])
  })
})
