import '../global.css'
import { expect, test, type Mode } from '../../playwright/a11y-fixture'
import { COMMAND, GITHUB_URL, SECTIONS, USE_CASES } from './constants'
import { LandingApp as App } from './landing-app.story'

test('renders the eight sections in order', async ({ mount, page }) => {
  await mount(<App />)
  const ids = await page
    .locator('[data-section]')
    .evaluateAll(els => els.map(e => e.getAttribute('data-section')))
  expect(ids).toEqual(SECTIONS)
  expect(SECTIONS).toEqual([
    'hero',
    'what-why',
    'philosophy',
    'architecture',
    'how-it-works',
    'use-cases',
    'install',
    'open-source',
  ])
})

test('hero: logo, claim, install command with copy, CTAs', async ({ mount, page }) => {
  await mount(<App />)
  const hero = page.locator('[data-section="hero"]')
  await expect(hero.getByRole('img', { name: 'gilberto' })).toBeVisible()
  await expect(hero.getByRole('heading', { level: 1 })).toHaveText(
    'Your second brain, on your filesystem.',
  )
  await expect(hero.getByTestId('install-command')).toHaveText(COMMAND)
  await expect(hero.getByRole('button', { name: 'Copy install command' })).toBeVisible()
  await expect(hero.getByRole('link', { name: 'Get started' })).toHaveAttribute(
    'href',
    '/docs/getting-started',
  )
  await expect(hero.getByRole('link', { name: 'GitHub' })).toHaveAttribute('href', GITHUB_URL)
})

test('copy button copies the command (keyboard)', async ({ mount, page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await mount(<App />)
  const button = page
    .locator('[data-section="hero"]')
    .getByRole('button', { name: 'Copy install command' })
  await button.focus()
  await page.keyboard.press('Enter')
  await expect(button).toHaveText('Copied')
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(COMMAND)
})

test('copy without clipboard permission leaves the command selectable', async ({ mount, page }) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  await mount(<App />)
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: () => Promise.reject(new Error('denied')) },
      configurable: true,
    })
  })
  const hero = page.locator('[data-section="hero"]')
  const button = hero.getByRole('button', { name: 'Copy install command' })
  await button.click()
  await page.waitForTimeout(200)
  expect(errors).toEqual([])
  await expect(button).toHaveText('Copy')
  const command = hero.getByTestId('install-command')
  await expect(command).toBeVisible()
  await expect(command).not.toHaveCSS('user-select', 'none')
})

test('how it works shows the cycle', async ({ mount, page }) => {
  await mount(<App />)
  const steps = page.locator('[data-section="how-it-works"] ol > li')
  await expect(steps).toHaveCount(6)
  const titles = await steps.locator('h3').allTextContents()
  expect(titles).toEqual(['CAPTURE', 'STRUCTURE', 'SURFACE', 'ACT', 'REFLECT', 'NEXT'])
})

test('architecture shows repo vs vault, pillars, anatomy, skills', async ({ mount, page }) => {
  await mount(<App />)
  const s = page.locator('[data-section="architecture"]')
  await expect(s.getByTestId('world-repo')).toBeVisible()
  await expect(s.getByTestId('world-vault')).toBeVisible()
  await expect(s.getByTestId('pillars')).toContainText('journey')
  await expect(s.getByTestId('anatomy')).toBeVisible()
  await expect(s.getByTestId('skills')).toContainText('mechanic')
})

test('use cases: at least six cards, each a link', async ({ mount, page }) => {
  await mount(<App />)
  const cards = page.locator('[data-section="use-cases"] a')
  expect(await cards.count()).toBeGreaterThanOrEqual(6)
  await expect(cards).toHaveCount(USE_CASES.length)
  await expect(cards.first()).toHaveAttribute('href', USE_CASES[0]!.href)
})

test('theme toggle is available', async ({ mount, page }) => {
  await mount(<App />)
  const toggle = page.getByRole('button', { name: /Switch to (dark|light) mode/ })
  await toggle.click()
  await expect(page.locator('html')).toHaveClass(/dark/)
})

const viewports = [
  { width: 375, height: 800 },
  { width: 1280, height: 800 },
]
for (const mode of ['light', 'dark'] as Mode[])
  for (const viewport of viewports)
    test(`${mode} ${viewport.width}px: no horizontal scroll, axe clean`, async ({
      mount,
      page,
      setMode,
      checkA11y,
    }) => {
      await page.setViewportSize(viewport)
      await mount(<App />)
      await setMode(mode)
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )
      expect(overflow).toBeLessThanOrEqual(0)
      await checkA11y()
    })
