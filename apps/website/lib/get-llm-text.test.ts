import { describe, expect, it } from 'vitest'
import { getLLMText, llmsIndex } from './get-llm-text'

const page = {
  url: '/docs/guides/vault/add-a-topic',
  data: { title: 'Add a topic', description: 'Register a topic.' },
  file: { path: 'guides/vault/add-a-topic.mdx' },
}

describe('get-llm-text', () => {
  it('renders a page as markdown without frontmatter', async () => {
    const out = await getLLMText(page)
    expect(out.startsWith('# Add a topic (/docs/guides/vault/add-a-topic)')).toBe(true)
    expect(out).toContain('Register a topic.')
    expect(out).not.toMatch(/^title:/m)
  })

  it('indexes every page with title, url and description', () => {
    expect(llmsIndex([page])).toContain(
      '- [Add a topic](/docs/guides/vault/add-a-topic): Register a topic.',
    )
  })
})
