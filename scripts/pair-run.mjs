import { spawnSync } from 'node:child_process'
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'

const require = createRequire(import.meta.url)
const entry = 'bundle-cli/index.js'
const affectedVersion = '0.6.0-pre.3'

export function restoreBoardAdapterImport(bundle) {
  // This prerelease compiles the project-local ESM import to an empty webpack context.
  const bundledLoader = 'await n(95782)((0,i.pathToFileURL)((0,r.join)(t,"host","index.mjs")).href)'
  const nativeLoader =
    'await Function("url","return import(url)")((0,i.pathToFileURL)((0,r.join)(t,"host","index.mjs")).href)'
  if (bundle.split(bundledLoader).length !== 2) {
    throw new Error('Unrecognized Pair prerelease board adapter loader')
  }
  return bundle.replace(bundledLoader, nativeLoader)
}

function runPair(args) {
  const manifest = require.resolve('@foomakers/pair-cli/package.json')
  const { version } = JSON.parse(readFileSync(manifest, 'utf8'))
  const packageDir = dirname(manifest)
  let runtime
  try {
    let executable = join(packageDir, entry)
    if (version === affectedVersion) {
      const repaired = restoreBoardAdapterImport(readFileSync(executable, 'utf8'))
      runtime = mkdtempSync(join(tmpdir(), 'gilberto-pair-'))
      cpSync(packageDir, runtime, { recursive: true })
      executable = join(runtime, entry)
      writeFileSync(executable, repaired)
    }
    const result = spawnSync(process.execPath, [executable, 'run', ...args], { stdio: 'inherit' })
    if (result.error) throw result.error
    return result.status ?? 1
  } finally {
    if (runtime) rmSync(runtime, { recursive: true })
  }
}

if (process.argv[1] && resolve(process.argv[1]) === import.meta.filename) {
  process.exitCode = runPair(process.argv.slice(2))
}
