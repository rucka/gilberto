import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, REPO, SKILL_NAME, skillNames } from './docs-tree'

const GUIDES = join(DOCS, 'guides')
const ACT = [
  'confirmation-and-thresholds',
  'send-a-slack-message',
  'draft-a-gmail',
  'translate-and-humanize',
  'follow-ups',
]
const CONNECTORS = [
  'install-a-connector',
  'media',
  'browser',
  'dropbox',
  'internxt',
  'substack',
  'slack',
  'linear',
  'linkedin',
  'reddit',
  'stripe',
  'google-calendar',
]
const OPERATIONS = ['cadences-and-hooks', 'scopes', 'secrets-migration', 'vault-backup']
/** utilities documented as Planned: absent from plugins/ today; when one ships this contract flips */
const PLANNED: Record<string, number> = { 'utility-slack-send': 64, 'utility-gmail-write': 5 }
const SAFETY = [
  /confirmation is the default/i,
  /unattended runs (never write externally|write to a cloud destination only after explicit opt-in)/i,
  /secrets never live in the vault/i,
]
const NEW_PAGES = [
  ...ACT.map(p => ['act', p] as const),
  ...CONNECTORS.map(p => ['connectors', p] as const),
  ...OPERATIONS.filter(p => p !== 'cadences-and-hooks').map(p => ['operations', p] as const),
]

const read = (f: string): string => readFileSync(f, 'utf8')
const page = (g: string, p: string): string => read(join(GUIDES, g, `${p}.mdx`))
const index = (g: string): string => read(join(GUIDES, g, 'index.mdx'))
const meta = (g: string): string[] =>
  (JSON.parse(read(join(GUIDES, g, 'meta.json'))) as { pages: string[] }).pages
const plugins = (): string[] => readdirSync(join(REPO, 'plugins'))
const pluginOf = (skill: string): string | undefined =>
  plugins().find(p => existsSync(join(REPO, 'plugins', p, 'skills', skill)))
const skillDoc = (skill: string): string => {
  const p = pluginOf(skill)
  return p ? read(join(REPO, 'plugins', p, 'skills', skill, 'SKILL.md')) : ''
}
const named = (t: string): string[] => [...new Set(t.match(SKILL_NAME) ?? [])]
const FLAG = /(?<![\w-])--[a-z][a-z0-9-]*/g
const CODE = /`([A-Z][A-Z_]{3,})`/g
const flagsIn = (t: string): string[] => [...new Set(t.match(FLAG) ?? [])]
const codesIn = (t: string): string[] => [...new Set([...t.matchAll(CODE)].map(m => m[1] ?? ''))]
const INTEGRATIONS = join(REPO, 'plugins', 'gilberto-core', 'skills', '_lib', 'integrations.py')
const sourceOf = (t: string): string =>
  [...named(t).map(skillDoc), t.includes('anatomy/integrations/') ? read(INTEGRATIONS) : ''].join(
    '\n',
  )
const section = (t: string, h: string): string =>
  t.split(new RegExp(`^## ${h}$`, 'm'))[1]?.split(/^## /m)[0] ?? ''

describe('act, connectors and operations guides: pages (AC-1, AC-2, AC-3, AC-4)', () => {
  it.each(NEW_PAGES)('guides/%s/%s exists', (g, p) => {
    expect(existsSync(join(GUIDES, g, `${p}.mdx`))).toBe(true)
  })

  it.each([
    ['act', ACT],
    ['connectors', CONNECTORS],
    ['operations', OPERATIONS],
  ] as const)('%s meta lists index then its pages, and the index links each', (g, pages) => {
    expect(meta(g)).toEqual([...pages])
    for (const p of pages) expect(index(g), p).toContain(`/docs/guides/${g}/${p}`)
  })

  it('connectors index lists the GitHub reader as shipped', () => {
    expect(pluginOf('utility-github-read')).toBe('connector-github')
    expect(index('connectors')).toMatch(/^\| `connector-github` \| Shipped.*`utility-github-read`/m)
  })

  it('lists the Notion reader as shipped', () => {
    expect(pluginOf('utility-notion-read')).toBe('connector-notion')
    expect(index('connectors')).toMatch(/^\| `connector-notion` \| Shipped.*`utility-notion-read`/m)
  })

  it('connectors index has a planned-connector table', () => {
    const t = index('connectors')
    expect(t).toMatch(/^\| Gmail .*\*\*Planned\*\*/m)
    expect(t).toMatch(/^\| Connector \| Status \|/m)
    expect(t).toMatch(/\*\*Planned\*\*/)
  })
})

describe('act, connectors and operations guides: content (AC-3, AC-4, AC-5, AC-6)', () => {
  it.each(NEW_PAGES)('guides/%s/%s states the safety rules', (g, p) => {
    for (const re of SAFETY) expect(page(g, p), String(re)).toMatch(re)
  })

  it.each(['act', 'connectors', 'operations'])('guides/%s index states the safety rules', g => {
    for (const re of SAFETY) expect(index(g), String(re)).toMatch(re)
  })

  it('confirmation page: plan, explicit yes, auto-confirm rules, trace, declined and failed', () => {
    const t = page('act', 'confirmation-and-thresholds')
    for (const s of [
      'plan',
      'explicit',
      '`yes`',
      'anatomy/preferences.md',
      '## Thresholds',
      'act-auto-confirm',
      '## Actions',
      'declined',
      'failed',
      'CONFIRMATION_REQUIRED',
      'UTILITY_FAILED',
    ])
      expect(t, s).toContain(s)
  })

  it.each(['send-a-slack-message', 'draft-a-gmail'])(
    '%s documents ACT shipped, utility Planned',
    p => {
      const t = page('act', p)
      const u = p === 'send-a-slack-message' ? 'utility-slack-send' : 'utility-gmail-write'
      expect(t).toContain('gilberto-process-act')
      expect(t).toContain(u)
      const block = t.split(/\n\s*\n/).find(b => b.includes(u) && b.includes('**Planned**'))
      expect(block, 'Planned block').toBeDefined()
    },
  )

  it('ships Calendar reads separately from planned Gmail and Drive support', () => {
    expect(pluginOf('utility-google-read')).toBe('connector-google')
    expect(page('connectors', 'google-calendar')).toContain('utility-google-read')
    expect(index('connectors')).toMatch(/connector-google.*Shipped/)
    for (const service of ['Gmail', 'Google Drive'])
      expect(index('connectors')).toContain(`| ${service} | **Planned**`)
  })

  it('planned utilities are really absent from plugins/ (flip this contract when they ship)', () => {
    for (const u of Object.keys(PLANNED)) expect(pluginOf(u), u).toBeUndefined()
  })

  it('the marketplace exposes the Telegram reader through connector-messaging', () => {
    const name = 'connector-messaging'
    const source = `./plugins/${name}`
    const marketplace = JSON.parse(read(join(REPO, '.claude-plugin/marketplace.json')))
    expect(marketplace.plugins).toContainEqual(expect.objectContaining({ name, source }))
    const manifest = JSON.parse(read(join(REPO, source, '.claude-plugin/plugin.json')))
    expect(manifest.skills).toContain('./skills/utility-telegram-read')
    expect(pluginOf('utility-telegram-read')).toBe(name)
  })

  it('the connectors index ships Telegram and keeps WhatsApp Business planned', () => {
    const t = index('connectors')
    expect(t).toMatch(/^\| .*Telegram.*\| Shipped/m)
    expect(t).toMatch(/^\| .*WhatsApp Business.*\| \*\*Planned\*\*/m)
  })

  it('both connector guides link to Telegram setup and show how to configure capture', () => {
    const setup = '/plugins/connector-messaging/skills/utility-telegram-read/SKILL.md)'
    const install = page('connectors', 'install-a-connector')
    for (const guide of [index('connectors'), install]) expect(guide).toContain(setup)
    for (const t of [install, skillDoc('utility-telegram-read')]) {
      expect(t).toContain('gilberto plugin install connector-messaging')
      expect(t).toContain('keychain:gilberto/telegram/')
      expect(t).toContain('channels:')
      expect(t).toMatch(/["']telegram:\/\/chat\/-?\d+["']/)
    }
  })

  it('documents the registered Linear reader and its profile bindings', () => {
    expect(pluginOf('utility-linear-read')).toBe('connector-linear')
    for (const text of [page('connectors', 'linear'), skillDoc('utility-linear-read')]) {
      expect(text).toContain('/plugin install connector-linear@gilberto')
      expect(text).toContain('gilberto plugin install connector-linear')
      expect(text).toContain('keychain:gilberto/linear/work')
      expect(text).toContain('accounts: ["workspace:')
      expect(text).toContain('channels: ["project:')
      expect(text).toContain('gilberto-capability-fetch --pillar=projects --source=linear')
    }
  })

  it('documents the registered LinkedIn reader and its Page profile', () => {
    expect(pluginOf('utility-linkedin-read')).toBe('connector-social')
    for (const text of [page('connectors', 'linkedin'), skillDoc('utility-linkedin-read')]) {
      expect(text).toContain('/plugin install connector-social@gilberto')
      expect(text).toContain('gilberto plugin install connector-social')
      expect(text).toContain('keychain:gilberto/linkedin/work')
      expect(text).toContain('scopes: ["r_organization_social"]')
      expect(text).toContain('gilberto-capability-fetch --pillar=projects --source=linkedin')
    }
  })

  it('documents the registered Reddit reader and its app profile', () => {
    expect(pluginOf('utility-reddit-read')).toBe('connector-social')
    for (const text of [page('connectors', 'reddit'), skillDoc('utility-reddit-read')]) {
      expect(text).toContain('/plugin install connector-social@gilberto')
      expect(text).toContain('gilberto plugin install connector-social')
      expect(text).toContain('keychain:gilberto/reddit/research')
      expect(text).toContain('scopes: [read]')
      expect(text).toContain('gilberto-capability-fetch --pillar=work --source=reddit')
    }
  })

  it('documents how to configure, verify and remove the weekly Stripe reader', () => {
    expect(pluginOf('utility-stripe-read')).toBe('connector-stripe')
    for (const text of [page('connectors', 'stripe'), skillDoc('utility-stripe-read')]) {
      expect(text).toContain('/plugin install connector-stripe@gilberto')
      expect(text).toContain('gilberto plugin install connector-stripe')
      expect(text).toContain('keychain:gilberto/stripe/work')
      expect(text).toContain('https://api.stripe.com/v1/balance_transactions')
      expect(text).toContain('gilberto-capability-fetch --pillar=projects --source=stripe')
      expect(text).toContain('Net payment proceeds')
      expect(text).toContain('already-fetched')
      expect(text).toContain('utility_code')
      expect(text).toContain('gilberto plugin remove connector-stripe')
    }
  })

  it('ships Slack thread capture through the registered reader', () => {
    expect(pluginOf('utility-slack-read')).toBe('connector-slack')
    const slack = page('connectors', 'slack')
    expect(slack).toMatch(/^Requires: .*`connector-slack`/m)
    expect(slack).toContain('utility-slack-read')
    expect(slack).toContain('gilberto-capability-fetch')
    expect(index('connectors')).toMatch(/^\| `connector-slack`.*\| Shipped/m)
  })

  it('every mention of a planned utility sits in a paragraph with its Planned flag, anywhere in these guides', () => {
    for (const [g, p] of NEW_PAGES)
      for (const block of page(g, p).split(/\n\s*\n/))
        for (const u of Object.keys(PLANNED))
          if (block.includes(u) && !block.includes('```'))
            expect(block, `${g}/${p} ${u}`).toMatch(/\*\*Planned\*\*|Planned/)
  })

  it('draft-a-gmail says drafts are never sent; slack page says unattended becomes a pending task', () => {
    expect(page('act', 'draft-a-gmail')).toMatch(/never sent/i)
    const s = page('act', 'send-a-slack-message')
    expect(s).toContain('GILBERTO_UNATTENDED')
    expect(s).toContain('journey/tasks.md')
  })

  it('translate-and-humanize covers both utilities and protected spans', () => {
    const t = page('act', 'translate-and-humanize')
    for (const s of [
      'utility-translate',
      'utility-humanize',
      'PROTECTED_SPAN_LOST',
      'wikilink',
      '## Tone',
    ])
      expect(t, s).toContain(s)
    expect(t).not.toMatch(/URLs, emails/)
    expect(t).toMatch(/translate[^.\n]*emails/i)
  })

  it('follow-ups covers the interactive offer and its unattended exclusion', () => {
    const t = page('act', 'follow-ups')
    for (const s of [
      'gilberto-process-surface',
      'gilberto-process-reflect',
      'GILBERTO_HOOK',
      'GILBERTO_UNATTENDED',
    ])
      expect(t, s).toContain(s)
  })

  it('connectors: install page, media and browser setup pages', () => {
    const i = page('connectors', 'install-a-connector')
    for (const s of ['/plugin install', 'anatomy/integrations/', 'secret', 'keychain', 'MANIFEST'])
      expect(i, s).toContain(s)
    expect(page('connectors', 'media')).toMatch(/^Requires: .*`connector-media`/m)
    expect(page('connectors', 'media')).toContain('utility-youtube-read')
    expect(page('connectors', 'browser')).toMatch(/^Requires: .*`connector-browser`/m)
    expect(page('connectors', 'browser')).toContain('--setup')
    for (const [d, n] of [
      ['connectors', 'install-a-connector'],
      ['connectors', 'media'],
      ['connectors', 'browser'],
      ['connectors', 'internxt'],
      ['connectors', 'substack'],
      ['connectors', 'slack'],
      ['connectors', 'google-calendar'],
      ['capture', 'browse-a-site'],
      ['capture', 'youtube-and-video'],
    ])
      expect(page(d, n), n).toContain('gilberto plugin install')
  })

  it('scopes: create, layout folder vs tag, private, binding and reference vs copy', () => {
    const t = page('operations', 'scopes')
    for (const s of [
      'mechanic-forge-scope',
      'mechanic-scope-move',
      'layout: folder',
      'layout: tag',
      '`private`',
      'anatomy/scopes.md',
      'anatomy/integrations/',
      '`reference`',
      '`copy`',
      'exclusion from other scopes',
    ])
      expect(t, s).toContain(s)
  })

  it('integration keys match the parser and distinguish scope from permissions', () => {
    const src = /KEYS = \(([^)]*)\)/.exec(read(INTEGRATIONS))?.[1] ?? ''
    const keys = [...src.matchAll(/"(\w+)"/g)].map(m => m[1])
    expect(keys).toContain('scopes')
    const install = page('connectors', 'install-a-connector')
    const pages = [install, page('operations', 'scopes')]
    const bound = pages.flatMap(t => t.split('\n').filter(l => /^(4\. |- )Bind/.test(l)))
    const listed = /Frontmatter keys only: ([^\n]*)/.exec(install)?.[1] ?? ''
    expect(bound).toHaveLength(2)
    for (const [, k] of [...bound, listed].join('\n').matchAll(/`(\w+)(?::\s|`,)/g))
      expect(keys, k).toContain(k)
    expect(
      [...listed.matchAll(/`(\w+)`/g)]
        .map(m => m[1])
        .filter(k => keys.includes(k))
        .sort(),
    ).toEqual([...keys].sort())
    for (const line of bound) {
      expect(line).toContain('`scope: acme`')
      expect(line).toContain('notion:work')
      expect(line).toContain('`reference`')
      expect(line).toContain('_ingest/')
    }
  })

  it('secrets-migration: export/import, passphrase, vault refusal, conflicts, force, profile, keychain fallback', () => {
    const t = page('operations', 'secrets-migration')
    for (const s of [
      'utility-secrets-export',
      'utility-secrets-import',
      'GILBERTO_BUNDLE_PASSPHRASE',
      'VAULT_PATH_REFUSED',
      'CONFLICT',
      '--force',
      '--profile',
      '~/.config/gilberto/secrets/',
      'age',
    ])
      expect(t, s).toContain(s)
  })

  it('business rule: placeholders only, no personal paths or real addresses', () => {
    for (const [g, p] of NEW_PAGES) {
      const t = page(g, p)
      expect(t, `${g}/${p}`).not.toMatch(/\/(Users|home)\//)
      for (const m of t.matchAll(/[\w.+-]+@([\w-]+\.[\w.-]+)/g))
        expect(m[1], `${g}/${p} ${m[0]}`).toBe('example.com')
    }
  })
})

describe('act, connectors and operations guides: parity', () => {
  it.each(NEW_PAGES)(
    'guides/%s/%s names only existing skills, plugins or planned utilities',
    (g, p) => {
      const known = new Set([...skillNames(), ...plugins(), ...Object.keys(PLANNED)])
      expect(named(page(g, p)).filter(s => !known.has(s))).toEqual([])
    },
  )

  it.each(NEW_PAGES)('guides/%s/%s cites only flags of the skills it names', (g, p) => {
    const t = page(g, p)
    const src = sourceOf(t)
    expect(flagsIn(t).filter(f => !src.includes(f))).toEqual([])
  })

  it.each(NEW_PAGES)('guides/%s/%s cites only error codes of the skills it names', (g, p) => {
    const t = page(g, p)
    const src = sourceOf(t)
    expect(codesIn(t).filter(c => !src.includes(c))).toEqual([])
  })

  it.each(NEW_PAGES)('guides/%s/%s says which paths it writes', (g, p) => {
    expect(section(page(g, p), 'What it writes'), `${g}/${p}`).toMatch(/`[^`]*\/[^`]*`|nothing/i)
  })
})

it('documents safe recovery of non-empty staging in every language', () => {
  const phrases: Record<string, string> = {
    en: 'move the entire directory named in the error outside the vault',
    it: 'sposta l’intera cartella indicata nell’errore fuori dal vault',
    es: 'mueve toda la carpeta indicada en el error fuera del vault',
    fr: 'déplacez tout le dossier indiqué dans l’erreur hors du vault',
    de: 'verschiebe den gesamten in der Fehlermeldung genannten Ordner sicher außerhalb des Vaults',
  }
  const root = join(REPO, 'apps/website/content')
  for (const [locale, phrase] of Object.entries(phrases)) {
    const path =
      locale === 'en'
        ? join(root, 'docs/guides/operations/vault-backup.mdx')
        : join(root, `translations/guides/operations/vault-backup.${locale}.mdx`)
    expect(readFileSync(path, 'utf8')).toContain(phrase)
  }
})
