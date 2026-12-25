import { OwnedTempFixtures } from '../../../../scripts/test-utils/owned-temp.mjs'

export const fixtures = new OwnedTempFixtures()
export const ownedTempRoot = (prefix: string, base?: string): string =>
  fixtures.create(prefix, base)

/** Release API-owned fixtures without losing an earlier assertion failure. */
export function runAndCleanup(run: () => void, cleanup: () => void): void {
  try {
    run()
  } catch (failure) {
    try {
      cleanup()
    } catch (cleanupFailure) {
      throw new AggregateError(
        [failure, cleanupFailure],
        `Fixture assertion failed: ${String(failure)}; cleanup failed: ${String(cleanupFailure)}`,
      )
    }
    throw failure
  }
  cleanup()
}
