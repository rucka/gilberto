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

test('switches languages on the same docs page and explicitly labels English fallback', async ({
  page,
}) => {
  await page.goto('/docs/getting-started/install')
  await page.getByRole('link', { name: 'Italiano', exact: true }).click()
  await expect(page).toHaveURL('/it/docs/getting-started/install')
  await expect(page.locator('h1')).toHaveText('Installazione')
  await expect(page.locator('html')).toHaveAttribute('lang', 'it')
  await expect(page.locator('head link[rel=alternate][hreflang=fr]').last()).toHaveAttribute(
    'href',
    /\/fr\/docs\/getting-started\/install$/,
  )
  await page.getByRole('link', { name: 'Deutsch', exact: true }).click()
  await expect(page).toHaveURL('/de/docs/getting-started/install')
  await page.goto('/de/docs/concepts/vault')
  await expect(page.locator('h1')).toHaveText('Vault')
  await expect(page.getByText('Diese Seite ist derzeit auf Englisch verfügbar.')).toBeVisible()
  await expect(page.locator('head link[rel=canonical]').last()).toHaveAttribute(
    'href',
    /^https?:\/\/[^/]+\/docs\/concepts\/vault$/,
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
