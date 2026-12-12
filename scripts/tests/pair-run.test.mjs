import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { restoreBoardAdapterImport } from '../pair-run.mjs'

const require = createRequire(import.meta.url)

test('Pair prerelease loads the project host adapter using a native import', () => {
  const manifest = require.resolve('@foomakers/pair-cli/package.json')
  const bundle = readFileSync(join(dirname(manifest), 'bundle-cli/index.js'), 'utf8')
  const repaired = restoreBoardAdapterImport(bundle)

  assert.notEqual(repaired, bundle)
  assert.match(repaired, /const\{bindHosts:a\}=await Function\("url","return import\(url\)"\)/)
})

test('unknown Pair bundle layouts fail before starting a run', () => {
  assert.throws(() => restoreBoardAdapterImport('unrecognized'), /board adapter loader/)
})
