import { expect, test } from '../playwright/e2e-fixture'

const languages = [
  ['it', 'Installazione', 'Avvio rapido'],
  ['es', 'Instalación', 'Inicio rápido'],
  ['de', 'Installation', 'Schnellstart'],
  ['fr', 'Installation', 'Démarrage rapide'],
] as const

test('all localized routes are exported with translated page titles', async ({ request }) => {
  for (const [locale, install, quickstart] of languages) {
    for (const [path, title] of [
      ['', 'gilberto'],
      ['/docs/getting-started/install', install],
      ['/docs/getting-started/quickstart', quickstart],
    ]) {
      const response = await request.get(`/${locale}${path}`)
      expect(response.status(), `/${locale}${path}`).toBe(200)
      const html = await response.text()
      expect(html).toContain(title)
      expect(html).toContain(`<html lang="${locale}"`)
    }
  }
})

test('mobile landing controls support keyboard focus and language switching', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 })
  await page.goto('/fr')
  const header = page.locator('header')
  const github = header.getByRole('link', { name: 'GitHub' })
  await expect(github).toHaveAttribute('href', 'https://github.com/rucka/gilberto')
  await expect(github.locator('svg')).toBeInViewport({ ratio: 1 })
  const trigger = header.getByRole('button', { name: 'Langue: Français' })
  await expect(trigger).toBeInViewport({ ratio: 1 })
  await page.keyboard.press('Tab')
  await expect(trigger).toBeFocused()
  await trigger.click()
  await expect(header.getByRole('button', { name: 'Français', exact: true })).toHaveAttribute(
    'aria-current',
    'true',
  )
  await header.getByRole('button', { name: 'English' }).click()
  await expect(page).toHaveURL('/')
  await expect(github).toBeVisible()
  await expect(header.getByRole('button', { name: 'Language: English' })).toBeVisible()
})

test('the mobile docs header switches languages', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto('/docs')
  const trigger = page.getByRole('button', { name: 'Language: English' })
  await expect(trigger).toBeInViewport({ ratio: 1 })
  await trigger.click()
  await page.getByRole('button', { name: 'Español' }).click()
  await expect(page).toHaveURL('/es/docs')
})

test('keeps the docs route and canonical when switching languages', async ({ page }) => {
  const path = '/docs/getting-started/install?from=home#install'
  await page.goto(path)
  await page.getByRole('button', { name: 'Language: English' }).click()
  await page.getByRole('button', { name: 'Italiano' }).click()
  await expect(page).toHaveURL('/it' + path)
  await expect(page.locator('h1')).toHaveText('Installazione')
  await expect(page.locator('html')).toHaveAttribute('lang', 'it')
  await expect(page.locator('head link[rel=alternate][hreflang=fr]').last()).toHaveAttribute(
    'href',
    /\/fr\/docs\/getting-started\/install$/,
  )
  await page.getByRole('button', { name: 'Lingua: Italiano' }).click()
  await page.getByRole('button', { name: 'Deutsch' }).click()
  await expect(page).toHaveURL('/de' + path)
  await page.goto('/de/docs/concepts/vault')
  await expect(page.locator('h1')).toHaveText('Vault')
  await expect(page.getByText('Diese Seite ist derzeit auf Englisch verfügbar.')).toHaveCount(0)
  await expect(page.locator('head link[rel=canonical]').last()).toHaveAttribute(
    'href',
    /^https?:\/\/[^/]+\/de\/docs\/concepts\/vault$/,
  )
})

test('localized search stays in the selected language', async ({ page }) => {
  await page.goto('/it/docs')
  const dialog = page.getByRole('dialog')
  await expect(async () => {
    await page.keyboard.press('ControlOrMeta+k')
    await expect(dialog).toBeVisible({ timeout: 1_000 })
  }).toPass()
  await dialog.getByRole('textbox').fill('opzioni della cli')
  await dialog.getByRole('button', { name: 'Installazione', exact: true }).click()
  await expect(page).toHaveURL(/\/it\/docs\/getting-started\/install(#.*)?$/)
})

test('desktop docs controls stay together beneath the logo', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto('/docs')
  const logo = page.getByRole('link', { name: /gilberto/i }).first()
  const language = page.getByRole('button', { name: 'Language: English' })
  const github = page.getByRole('link', { name: 'GitHub', exact: true })
  const theme = page.getByRole('button', { name: 'Toggle theme' })
  const [logoBox, languageBox, githubBox, themeBox] = await Promise.all([
    logo.boundingBox(),
    language.boundingBox(),
    github.boundingBox(),
    theme.boundingBox(),
  ])
  expect(logoBox && languageBox && githubBox && themeBox).toBeTruthy()
  expect(githubBox!.y).toBeGreaterThan(logoBox!.y + logoBox!.height)
  expect(Math.abs(languageBox!.y - githubBox!.y)).toBeLessThan(12)
  expect(Math.abs(themeBox!.y - githubBox!.y)).toBeLessThan(12)
})
