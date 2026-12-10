// PR gate: a changeset (.changeset/<name>.md, not README) is required unless labelled no-changeset.
// stdin: changed files (added/modified), one per line; argv[2]: labels CSV.
const { readFileSync } = require('node:fs')

const SKIP_LABEL = 'no-changeset'
const isChangeset = f => /^\.changeset\/[^/]+\.md$/.test(f) && f !== '.changeset/README.md'

function checkChangeset(files, labels) {
  if (labels.includes(SKIP_LABEL) || files.some(isChangeset)) return { ok: true }
  return {
    ok: false,
    message: `no changeset: add .changeset/<story>.md or label the PR '${SKIP_LABEL}'`,
  }
}

module.exports = { checkChangeset }

if (require.main === module) {
  const files = readFileSync(0, 'utf8').split('\n').filter(Boolean)
  const labels = (process.argv[2] ?? '').split(',').filter(Boolean)
  const r = checkChangeset(files, labels)
  if (!r.ok) {
    console.error(`::error::${r.message}`)
    process.exit(1)
  }
}
