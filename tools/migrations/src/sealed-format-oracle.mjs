import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import * as prettier from '../../prettier-config/node_modules/prettier/index.mjs'

const SEALED = '8bef6c1'
const FILE = 'tools/migrations/src/rewrite-remediation-controls.test.ts'
const root = resolve(fileURLToPath(import.meta.url), '../../../..')

const blob = execFileSync('git', ['show', `${SEALED}:${FILE}`], { cwd: root, encoding: 'utf8' })
const config = await prettier.resolveConfig(resolve(root, FILE))
const ok = await prettier.check(blob, { ...config, filepath: resolve(root, FILE) })
console.log(ok ? `sealed ${SEALED} ${FILE}: formatted` : `sealed ${SEALED} ${FILE}: not formatted`)
process.exit(ok ? 0 : 1)
