const assert = require('node:assert/strict')
const { spawnSync } = require('node:child_process')
const { mkdtempSync, readFileSync, rmSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { delimiter, join, resolve } = require('node:path')
const { test } = require('node:test')

const root = resolve(__dirname, '../..')
const cli = join(root, 'scripts/skill-evals.js')

test('validates canonical pilot suites without launching a model', () => {
  const result = spawnSync(process.execPath, [cli, '--validate-only'], { encoding: 'utf8' })
  assert.equal(result.status, 0, result.stderr)
  assert.match(result.stdout, /[1-9]\d* cases in 2 suites/)
})

test('rejects invalid graders and scope without invoking Claude', () => {
  const { parseSuite } = require(cli)
  const fixture = join(
    root,
    'plugins/gilberto-core/skills/gilberto-process-ingest/gilberto-process-ingest.eval.yaml',
  )
  const source = readFileSync(fixture, 'utf8')
  assert.throws(() => parseSuite(source.replace('type: regex', 'type: unknown'), fixture), /grader/)
  const result = spawnSync(process.execPath, [cli, '--validate-only', '--skill', 'unknown'], {
    encoding: 'utf8',
  })
  assert.equal(result.status, 1)
  assert.match(result.stderr, /unknown/)
})

test('surfaces a behavioral failure and keeps its JSON report', t => {
  const work = mkdtempSync(join(tmpdir(), 'gilberto-eval-test-'))
  t.after(() => rmSync(work, { recursive: true, force: true }))
  writeFileSync(
    join(work, 'claude'),
    '#!/usr/bin/env node\n' +
      'const args = process.argv.slice(2)\n' +
      'const fs = require("node:fs")\n' +
      'const path = require("node:path")\n' +
      'const cases = fs.readdirSync(path.join(args[2], "evals"))\n' +
      'if (!cases.includes("gilberto-process-ingest--unclear-drop") || args[args.indexOf("--max-cost-usd")+1] !== "0.5") process.exit(3)\n' +
      'fs.writeFileSync(args[args.indexOf("--json")+1], JSON.stringify({ cases: [{ name: "gilberto-process-ingest--unclear-drop", aggregates: { score: 0.33 } }] }))\n' +
      'process.exit(1)\n',
    { mode: 0o755 },
  )
  const result = spawnSync(
    process.execPath,
    [cli, '--skill', 'gilberto-process-ingest', '--max-cost-usd', '0.5', '--out', work],
    { encoding: 'utf8', env: { ...process.env, PATH: work + delimiter + process.env.PATH } },
  )
  assert.equal(result.status, 1, result.stderr)
  assert.match(result.stdout, /FAIL gilberto-process-ingest--unclear-drop/)
  const report = JSON.parse(readFileSync(join(work, 'result.json'), 'utf8'))
  assert.deepEqual(report.cases, [
    { name: 'gilberto-process-ingest--unclear-drop', aggregates: { score: 0.33 } },
  ])
})
