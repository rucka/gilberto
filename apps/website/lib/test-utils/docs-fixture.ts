import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { ownedTempRoot } from './owned-temp'

export const put = (root: string, rel: string, text = ''): void => {
  mkdirSync(dirname(join(root, rel)), { recursive: true })
  writeFileSync(join(root, rel), text)
}

export const fixture = (): string => {
  const root = ownedTempRoot('docs-staleness-')
  const docs = 'apps/website/content/docs'
  put(root, 'plugins/core/skills/gilberto-process-act/SKILL.md')
  put(root, 'plugins/core/skills/_lib/x.py')
  put(root, 'plugins/MANIFEST.md')
  put(root, `${docs}/reference/skills.mdx`, '`gilberto-process-act`')
  put(root, `${docs}/guides/act/send.mdx`, 'uses `gilberto-process-act`')
  put(root, 'apps/cli/src/commands/install/metadata.ts')
  put(root, 'apps/cli/src/commands/_shared/x.ts')
  put(root, 'apps/cli/src/commands/index.ts')
  put(root, `${docs}/reference/cli.mdx`, '## gilberto install')
  return root
}
