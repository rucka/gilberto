import { lstatSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

/** Measure an invocation's own tree without following links or counting the base directory. */
export function tempFootprint(base: string, retained: string[] = []) {
  const footprint = { directories: 0, entries: 0, allocatedBytes: 0 }
  const visit = (dir: string): void => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name)
      if (retained.includes(path)) continue
      const stat = lstatSync(path)
      footprint.entries++
      footprint.allocatedBytes += stat.blocks * 512
      if (stat.isDirectory()) {
        footprint.directories++
        visit(path)
      }
    }
  }
  visit(base)
  return footprint
}
