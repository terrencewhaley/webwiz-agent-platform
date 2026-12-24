import { expect, test } from '@playwright/test'

/** The chat's opening questions in real Chrome: a client's own, or ours when they set none. */
test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })

const CORS = {
  'access-control-allow-origin': 'http://localhost:5199',
  'access-control-allow-headers': 'content-type',
  'access-control-allow-methods': 'GET, POST, OPTIONS',
}

async function open(page: import('@playwright/test').Page, starters: unknown) {
  const sent: string[] = []
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request()
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS })
    if (new URL(request.url()).pathname !== '/v1/chat') {
      return route.fulfill({
        headers: CORS,
        json: { business_name: 'Sunny Side Bakery', welcome_message: 'Hi!', theme_color: '#b45309', voice_enabled: false, starter_prompts: starters },
      })
    }
    sent.push(request.postDataJSON().messages.at(-1).content)
    return route.fulfill({ headers: CORS, json: { reply: 'Yes, walk-ins are welcome.', lead_captured: false } })
  })
  await page.goto('/')
  await page.locator('[data-ww="launcher"]').click()
  return sent
}

test("a client's own starter questions replace ours, and tapping one asks it", async ({ page }) => {
  const sent = await open(page, ['Do you take walk-ins?', 'Where do I park?'])
  const panel = page.locator('[data-ww="panel"]')
  await expect(panel.getByRole('button', { name: 'Do you take walk-ins?' })).toBeVisible()
  await expect(panel.getByRole('button', { name: 'What are your hours?' })).toHaveCount(0)
  await page.waitForTimeout(600) // let the opening movement finish before the picture
  await page.screenshot({ path: 'e2e/screenshots/starters-custom.png' })
  await panel.getByRole('button', { name: 'Do you take walk-ins?' }).click()
  await expect(page.locator('[data-ww="messages"]')).toContainText('walk-ins are welcome')
  expect(sent).toEqual(['Do you take walk-ins?'])
})

test('with none set, the built-in questions appear', async ({ page }) => {
  await open(page, [])
  await expect(page.locator('[data-ww="panel"]').getByRole('button', { name: 'What are your hours?' })).toBeVisible()
})

test('a hijacked config cannot inject markup through a starter question', async ({ page }) => {
  await open(page, ['<img src=x onerror="window.__pwned=1">'])
  await expect(page.locator('[data-ww="panel"]')).toContainText('<img src=x')
  expect(await page.evaluate(() => (window as any).__pwned)).toBeUndefined()
})
