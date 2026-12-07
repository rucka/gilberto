import { existsSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

describe('r2-6 no dead sealed oracle', () => {
  it('sealed-format-oracle.mjs is absent from src', () => {
    expect(existsSync(new URL('./sealed-format-oracle.mjs', import.meta.url))).toBe(false)
  })
})
