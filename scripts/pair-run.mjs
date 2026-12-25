import { spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const executable = require.resolve('@foomakers/pair-cli')
const result = spawnSync(process.execPath, [executable, 'run', ...process.argv.slice(2)], {
  stdio: 'inherit',
})
if (result.error) throw result.error
process.exitCode = result.status ?? 1
