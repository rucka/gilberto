import { lstatSync, mkdtempSync, realpathSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, isAbsolute, join, relative, sep } from 'node:path'

type Release = () => void | Promise<void>
type Identity = { dev: bigint; ino: bigint }
type Fixture = { path: string; identity: Identity; retained: boolean; release: Release[] }

function missing(error: unknown): boolean {
  return (error as NodeJS.ErrnoException).code === 'ENOENT'
}

function childOf(parent: string, child: string): boolean {
  const rel = relative(parent, child)
  return rel !== '' && rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel)
}

function removeOwned(fixture: Fixture, remove: typeof rmSync): void {
  const path = fixture.path
  try {
    const current = lstatSync(path, { bigint: true })
    if (
      !current.isDirectory() ||
      current.dev !== fixture.identity.dev ||
      current.ino !== fixture.identity.ino ||
      realpathSync(dirname(path)) !== dirname(path)
    )
      throw new Error(`Fixture identity changed; retained ${path}`)
    remove(path, { recursive: true, force: true, maxRetries: 2 })
  } catch (error) {
    if (!missing(error)) throw error
  }
}

/** One owner per test-file invocation. Never accepts pre-existing paths as owned. */
export class OwnedTempFixtures {
  private readonly roots = new Map<string, Fixture>()
  private readonly scopeRelease: Release[] = []

  constructor(private readonly remove: typeof rmSync = rmSync) {}

  create(prefix: string, base = tmpdir()): string {
    if (!/^[a-zA-Z0-9_-]+$/.test(prefix)) throw new Error('Fixture prefix must be a basename')
    const path = mkdtempSync(join(realpathSync(base), prefix))
    const { dev, ino } = lstatSync(path, { bigint: true })
    this.roots.set(path, { path, identity: { dev, ino }, retained: false, release: [] })
    return path
  }

  private owned(path: string): Fixture {
    const fixture = this.roots.get(path)
    if (!fixture) throw new Error(`Not an owned fixture: ${path}`)
    return fixture
  }

  retain(path: string): void {
    this.owned(path).retained = true
  }
  releaseBeforeRemoval(path: string, release: Release): void {
    this.owned(path).release.push(release)
  }

  /** For resources shared across the file where no smaller ownership can be established. */
  releaseBeforeAllRemoval(release: Release): void {
    this.scopeRelease.push(release)
  }

  async dispose(): Promise<string[]> {
    const fixtures = [...this.roots.values()].reverse()
    this.roots.clear()
    const release = this.scopeRelease.splice(0)
    const errors: unknown[] = []
    const retained: string[] = []
    for (const close of release) {
      try {
        await close()
      } catch (error) {
        errors.push(error)
      }
    }
    if (errors.length > 0) {
      throw new AggregateError(
        errors,
        `Could not release shared fixture resources; retained: ${fixtures.map(f => f.path).join(', ')}`,
      )
    }
    for (const fixture of fixtures) {
      let failed = false
      for (const close of fixture.release) {
        try {
          await close()
        } catch (error) {
          errors.push(error)
          failed = true
        }
      }
      if (failed || fixture.retained || retained.some(path => childOf(fixture.path, path))) {
        retained.push(fixture.path)
        continue
      }
      try {
        removeOwned(fixture, this.remove)
      } catch (error) {
        errors.push(error)
        retained.push(fixture.path)
      }
    }
    if (errors.length > 0)
      throw new AggregateError(errors, `Fixture cleanup failed; retained: ${retained.join(', ')}`)
    return retained
  }
}
