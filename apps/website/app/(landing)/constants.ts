export const GITHUB_URL = 'https://github.com/rucka/gilberto'
export const COMMAND = 'npx gilberto install <vault>'

export const SECTIONS = [
  'hero',
  'what-why',
  'philosophy',
  'architecture',
  'how-it-works',
  'use-cases',
  'install',
  'open-source',
] as const

export const CTAS = { start: '/docs/getting-started', github: GITHUB_URL } as const

export const META = {
  title: 'Your second brain, on your filesystem',
  description:
    'gilberto is a personal AI-native second brain: a markdown vault on your filesystem, operated by portable skills that run in any AI assistant. No cloud backend, no lock-in.',
}

export const HERO = {
  claim: 'Your second brain, on your filesystem.',
  sub: 'A markdown and JSON vault operated by portable skills, in the AI assistant and model you already use.',
  start: 'Get started',
  github: 'GitHub',
}

export const WHAT_WHY = {
  title: 'What and why',
  what: 'gilberto is a personal vault of plain markdown and JSON files, plus a set of skills that capture, structure and surface what you know.',
  points: [
    {
      title: 'Yours',
      body: 'Everything lives on your filesystem. Data leaves it only when you ask.',
    },
    {
      title: 'Portable',
      body: 'Skills run in Claude Code, Codex and other assistants, on any model.',
    },
    {
      title: 'No lock-in',
      body: 'No cloud backend. Plain files you can read, edit and version yourself.',
    },
  ],
}

export const PHILOSOPHY = {
  title: 'Philosophy',
  items: [
    {
      title: 'Self-sufficient vault',
      body: 'At runtime the vault needs no CLI and no repository: its anatomy tells the assistant how it works.',
    },
    {
      title: 'Behavior is data',
      body: 'Playbooks and preferences are files. Change a file, change what gilberto does.',
    },
    {
      title: 'Safe by default',
      body: 'Skills are idempotent, upgrades fork on write and a snapshot precedes destructive operations.',
    },
  ],
}

export const ARCHITECTURE = {
  title: 'Architecture',
  intro: 'Two worlds: the source repository ships tools, the vault is your private instance.',
  repo: {
    title: 'Repository',
    lines: [
      'apps/cli: install and update',
      'vault-bootstrap: anatomy, pillars, hooks',
      'plugins: skills on the marketplace',
    ],
  },
  vault: {
    title: 'Your vault',
    lines: [
      'pillars: your content',
      'anatomy: the operating manual',
      'skills: what the assistant can do',
    ],
  },
  pillars: ['me', 'network', 'pulse', 'journey', 'projects', 'intelligence', 'journal'],
  anatomy:
    'The anatomy layer holds structure, playbooks and preferences, so behavior is data you can edit.',
  skills: [
    { name: 'process', role: 'orchestrates a cycle step' },
    { name: 'capability', role: 'pillar-level operation' },
    { name: 'utility', role: 'low-level helper or connector' },
    { name: 'mechanic', role: 'extends the vault and its anatomy' },
  ],
}

export const HOW_IT_WORKS = {
  title: 'How it works',
  intro: 'One operational cycle, run by skills over your vault.',
  steps: [
    { name: 'CAPTURE', body: 'Ingest sources into a drop zone.' },
    { name: 'STRUCTURE', body: 'File them as entities in the right pillar.' },
    { name: 'SURFACE', body: 'Bring up what matters for the day.' },
    { name: 'ACT', body: 'Act on it, with your confirmation.' },
    { name: 'REFLECT', body: 'Review the day, week and month.' },
    { name: 'NEXT', body: 'Decide what comes next.' },
  ],
}

export const USE_CASES_TITLE = 'Use cases'
export const USE_CASES = [
  {
    title: 'Bootstrap a vault',
    body: 'From zero to a working vault, from the chat or the terminal.',
    href: '/docs/guides/vault/bootstrap-a-vault',
  },
  {
    title: 'Capture a source',
    body: 'Register a feed, channel or device as an ingestion source.',
    href: '/docs/guides/capture/capture-a-source',
  },
  {
    title: 'Add a topic',
    body: 'Register a horizontal topic that spans your scopes.',
    href: '/docs/guides/vault/add-a-topic',
  },
  {
    title: 'Define a playbook',
    body: 'Declare what happens on an event and which skills to dispatch.',
    href: '/docs/guides/vault/define-a-playbook',
  },
  {
    title: 'Connect providers',
    body: 'Connect providers such as Google, media and Slack.',
    href: '/docs/guides/connectors',
  },
  {
    title: 'A day with gilberto',
    body: 'The target experience, step by step.',
    href: '/docs/tutorials/a-day-with-gilberto',
  },
]

export const INSTALL = {
  title: 'Install',
  body: 'Requires Node 22.12 or later. Install the vault with the CLI, or let the assistant do it.',
  alt: 'Or from Claude Code, via the plugin marketplace:',
  altCommand: '/plugin marketplace add rucka/gilberto',
  guide: 'Read the install guide',
  guideHref: '/docs/getting-started/install',
}

export const OPEN_SOURCE = {
  title: 'Open source',
  body: 'gilberto is developed in the open. Read the code, file an issue or contribute.',
  github: 'View on GitHub',
  contribute: 'Contributing guide',
  contributeHref: '/docs/contributing',
}
