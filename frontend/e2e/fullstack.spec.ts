import { expect, test } from '@playwright/test'

/**
 * The whole chain with nothing faked: Chrome -> widget -> API -> OpenAI -> Claude and back.
 * Costs about a cent, so it only runs when you ask for it:
 *
 *   (backend running)  FULLSTACK=1 API=http://localhost:8000 ADMIN_KEY=... npm run e2e -- fullstack
 *
 * Run the backend with DEBUG=false to test the real production origin rules: the page's
 * origin (http://localhost:5199) is then allowed ONLY because the test registers it for the client.
 */
test.skip(!process.env.FULLSTACK, 'set FULLSTACK=1 to run against a real backend')

const API = process.env.API ?? 'http://localhost:8000'
const ADMIN = { 'X-Admin-Key': process.env.ADMIN_KEY ?? 'change-me' }
const SLUG = 'e2e-bakery'

test('a visitor gets a grounded answer through the real widget', async ({ page, request }) => {
  const tenant = await request.post(`${API}/v1/admin/tenants`, {
    headers: ADMIN,
    data: {
      slug: SLUG,
      business_name: 'Sunny Side Bakery',
      alert_email: 'owner@example.com',
      allowed_origins: ['http://localhost:5199'],
      welcome_message: 'Hi from the bakery! Ask me anything.',
      theme_color: '#b45309',
    },
  })
  expect(tenant.ok()).toBeTruthy()
  const { id } = await tenant.json()
  const rule = await request.post(`${API}/v1/admin/tenants/${id}/sources/rule`, {
    headers: ADMIN,
    data: { title: 'Hours', content: 'The bakery opens at 6am and closes at 2pm, Tuesday to Sunday. We are closed on Mondays.' },
  })
  expect(rule.ok()).toBeTruthy()

  await page.goto(`/?tenant=${SLUG}&api=${encodeURIComponent(API)}`) // hostile host CSS stays ON
  const launcher = page.locator('[data-ww="launcher"]')
  await expect(launcher).toBeVisible()
  await launcher.click()
  await expect(page.locator('[data-ww="messages"]')).toContainText('Hi from the bakery! Ask me anything.')

  await page.locator('[data-ww="input"]').fill('Are you open on Mondays?')
  await page.locator('[data-ww="send"]').click()
  const messages = page.locator('[data-ww="messages"]')
  await expect(messages).toContainText(/closed/i, { timeout: 45_000 })
  expect(await messages.innerText()).not.toContain('**') // plain text, as the prompt asks
  await page.screenshot({ path: 'e2e/screenshots/fullstack.png' })
})
