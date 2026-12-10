// Prints the `## <version>` section of a changelog (default apps/cli/CHANGELOG.md); exit 1 if absent.
const { readFileSync } = require('node:fs')

function extractNotes(changelog, version) {
  const lines = changelog.split('\n')
  const start = lines.findIndex(l => l.trimEnd() === `## ${version}`)
  if (start < 0) return null
  const end = lines.findIndex((l, i) => i > start && /^## /.test(l))
  const body = lines
    .slice(start + 1, end < 0 ? undefined : end)
    .join('\n')
    .trim()
  return body || null
}

if (require.main === module) {
  const [version, file = 'apps/cli/CHANGELOG.md'] = process.argv.slice(2)
  let notes = null
  try {
    notes = version && extractNotes(readFileSync(file, 'utf8'), version)
  } catch {}
  if (!notes) process.exit(1)
  console.log(notes)
}

module.exports = { extractNotes }
