import { expect, test } from '../../playwright/e2e-fixture'

test('a docs page loads', async ({ page }) => {
  const res = await page.goto('/docs/getting-started/install')
  expect(res?.status()).toBe(200)
  await expect(page.locator('h1')).toHaveText('Install')
})

test('sidebar navigates between pages', async ({ page }) => {
  await page.goto('/docs')
  const sidebar = page.getByRole('complementary')
  await sidebar.getByRole('link', { name: 'Getting started', exact: true }).click()
  await expect(page).toHaveURL('/docs/getting-started')
  await sidebar.getByRole('link', { name: 'Quickstart', exact: true }).click()
  await expect(page).toHaveURL('/docs/getting-started/quickstart')
  await expect(page.locator('h1')).toHaveText('Quickstart')
})

test('search returns a result', async ({ page }) => {
  await page.goto('/docs')
  const dialog = page.getByRole('dialog')
  // the trigger works only once hydrated: retry the shortcut until the dialog opens
  await expect(async () => {
    await page.keyboard.press('ControlOrMeta+k')
    await expect(dialog).toBeVisible({ timeout: 1_000 })
  }).toPass()
  await dialog.getByRole('textbox').fill('morning briefing')
  await dialog.getByRole('button', { name: 'Morning briefing', exact: true }).first().click()
  await expect(page).toHaveURL(/\/docs\/guides\/daily\/morning-briefing(#.*)?$/)
})

test('/llms.txt is served', async ({ request }) => {
  const res = await request.get('/llms.txt')
  expect(res.status()).toBe(200)
  expect(await res.text()).toContain('/docs/')
})

test('an old URL redirects to its new page', async ({ page }) => {
  const res = await page.goto('/docs/use-cases/bootstrap-a-vault')
  expect(res?.request().redirectedFrom()?.url()).toContain('/docs/use-cases/bootstrap-a-vault')
  await expect(page).toHaveURL('/docs/guides/vault/bootstrap-a-vault')
})
