import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import {
  cpSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const launcher = fileURLToPath(new URL('../pair-run.mjs', import.meta.url))

function fixture(t, version = '0.6.0') {
  const root = realpathSync(mkdtempSync(join(tmpdir(), 'pair-launcher-')))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const script = join(root, 'scripts', 'pair-run.mjs')
  const pkg = join(root, 'node_modules', '@foomakers', 'pair-cli')
  const bundle = join(pkg, 'bundle-cli', 'index.js')
  mkdirSync(dirname(script), { recursive: true })
  mkdirSync(dirname(bundle), { recursive: true })
  cpSync(launcher, script)
  writeFileSync(
    join(pkg, 'package.json'),
    JSON.stringify({ name: '@foomakers/pair-cli', version, main: 'bundle-cli/index.js' }),
  )
  const content = `const args = process.argv.slice(2); console.log(JSON.stringify(args)); if (args.includes('invalid-workflow')) { console.error('Invalid workflow'); process.exitCode = 2 } else if (args.includes('adapter-failure')) { console.error('Host adapter import failed'); process.exitCode = 3 }`
  writeFileSync(bundle, content)
  return {
    run(...args) {
      const result = spawnSync(process.execPath, [script, ...args], { cwd: root, encoding: 'utf8' })
      assert.equal(readFileSync(bundle, 'utf8'), content, 'native bundle must remain unchanged')
      return result
    },
  }
}

test('forwards explicit and default workflows to the native Pair CLI without rewriting its package', t => {
  const pair = fixture(t, '0.6.0-pre.3') // Unfamiliar layout exercises the retired patch path.
  for (const args of [
    ['--engine', 'codex', 'full', '--card', '335', '--config', 'astra-6-3', '--dry-run'],
    ['--engine', 'codex', '--card', '335', '--config', 'astra-6-3', '--dry-run'],
  ]) {
    const result = pair.run(...args)
    assert.equal(result.status, 0, result.stderr)
    assert.deepEqual(JSON.parse(result.stdout), ['run', ...args])
  }
})

test('propagates native diagnostics and nonzero exit codes', t => {
  const pair = fixture(t)
  for (const [arg, status, message] of [
    ['invalid-workflow', 2, 'Invalid workflow'],
    ['adapter-failure', 3, 'Host adapter import failed'],
  ]) {
    const result = pair.run(arg)
    assert.equal(result.status, status)
    assert.match(result.stderr, new RegExp(message))
    assert.deepEqual(JSON.parse(result.stdout), ['run', arg])
  }
})
