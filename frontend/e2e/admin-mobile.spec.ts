import { expect, test } from '@playwright/test'
import { ACME_ID, ADMIN_URL, makeServer, mockApi, signIn } from './support/admin-mock'

/** On a phone (390px wide) nothing may force the page to scroll sideways. */
test.use({ viewport: { width: 390, height: 844 } })

const noSidewaysScroll = (page: import('@playwright/test').Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)

test.beforeEach(async ({ page }) => {
  await mockApi(page, makeServer())
})

test('login fits a phone', async ({ page }) => {
  await page.goto(ADMIN_URL)
  await expect(page.getByLabel('Admin key')).toBeVisible()
  expect(await noSidewaysScroll(page)).toBe(true)
})

for (const tab of ['knowledge', 'leads', 'usage', 'settings', 'install']) {
  test(`the ${tab} tab fits a phone`, async ({ page }) => {
    await signIn(page)
    await page.goto(`${ADMIN_URL}#/clients/${ACME_ID}/${tab}`)
    await expect(page.getByRole('heading', { name: 'Acme Dental', level: 1 })).toBeVisible()
    await page.waitForTimeout(300)
    expect(await noSidewaysScroll(page), `${tab} tab scrolls sideways`).toBe(true)
    if (tab === 'settings') await page.screenshot({ path: 'e2e/screenshots/admin-mobile-settings.png' })
    if (tab === 'knowledge') await page.screenshot({ path: 'e2e/screenshots/admin-mobile-knowledge.png' })
  })
}

test('the client list fits a phone', async ({ page }) => {
  await signIn(page)
  expect(await noSidewaysScroll(page)).toBe(true)
  await page.screenshot({ path: 'e2e/screenshots/admin-mobile-clients.png' })
})
