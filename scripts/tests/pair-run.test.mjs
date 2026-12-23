import assert from 'node:assert/strict'
import { test } from 'node:test'
import { restoreBoardAdapterImport } from '../pair-run.mjs'

test('Pair 0.6.0-pre.3 board adapter loader becomes a native import', () => {
  const bundle =
    'await n(95782)((0,i.pathToFileURL)((0,r.join)(t,"host","index.mjs")).href)'
  const repaired = restoreBoardAdapterImport(bundle)

  assert.match(repaired, /^await Function\("url","return import\(url\)"\)/)
})

test('unknown Pair bundle layouts fail before starting a run', () => {
  assert.throws(() => restoreBoardAdapterImport('unrecognized'), /board adapter loader/)
})
