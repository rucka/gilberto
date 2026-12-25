import { OwnedTempFixtures } from '../../../../scripts/test-utils/owned-temp.mjs'

export const fixtures = new OwnedTempFixtures()
export const ownedTempRoot = (prefix: string, base?: string): string =>
  fixtures.create(prefix, base)
