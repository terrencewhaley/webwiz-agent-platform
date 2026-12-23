import { expect, test } from '@playwright/test'

/**
 * The built dashboard, served by the REAL API under its REAL security headers, against the real database.
 * This is the only test that can catch a Content-Security-Policy problem (the dev server sends no CSP),
 * so it also listens for violations and fails on any.
 *
 *   npm run build:admin
 *   (backend running, DEBUG=false)  FULLSTACK=1 API=http://localhost:8000 ADMIN_KEY=... npm run e2e -- admin-served
 *
 * It creates a client called "e2e-admin-check" and leaves it behind; delete it from the database afterwards.
 */
test.skip(!process.env.FULLSTACK, 'set FULLSTACK=1 to run against a real backend')

const API = process.env.API ?? 'http://localhost:8000'
const KEY = process.env.ADMIN_KEY ?? 'change-me'

test('the dashboard works end to end under its own strict security policy', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('pageerror', (e) => consoleErrors.push(`pageerror: ${e.message}`))
  page.on('console', (m) => m.type() === 'error' && !m.text().includes('401') && consoleErrors.push(m.text()))
  await page.addInitScript(() => {
    ;(window as any).__csp = []
    document.addEventListener('securitypolicyviolation', (e) => (window as any).__csp.push(`${e.violatedDirective}: ${e.blockedURI}`))
  })

  const response = await page.goto(`${API}/admin/`)
  const headers = response!.headers()
  expect(headers['content-security-policy']).toContain("default-src 'none'")
  expect(headers['content-security-policy']).not.toContain('unsafe-inline')
  expect(headers['x-frame-options']).toBe('DENY')

  // Login screen: the 3D chunk is lazy-loaded from the same origin and must be allowed to run.
  if (await page.evaluate(() => !!document.createElement('canvas').getContext('webgl2'))) {
    await expect(page.locator('[data-testid="backdrop-3d"] canvas')).toHaveCount(1)
  }
  expect(await page.evaluate(() => document.fonts.check('16px "Instrument Serif"'))).toBe(true) // fonts load from our own server

  await page.getByLabel('Admin key').fill('definitely-wrong')
  await page.getByRole('button', { name: 'Unlock' }).click()
  await expect(page.getByRole('alert')).toContainText("That key isn't right.")

  await page.getByLabel('Admin key').fill(KEY)
  await page.getByRole('button', { name: 'Unlock' }).click()
  await expect(page.getByRole('heading', { name: /your clients/i })).toBeVisible()

  // Create a client, teach it something, change a setting.
  await page.getByRole('button', { name: 'New client' }).click()
  await page.getByLabel('Business name').fill('E2E Admin Check')
  await page.getByLabel("Owner's email").fill('e2e@example.com')
  await page.getByRole('button', { name: 'Create client' }).click()
  await expect(page.getByRole('heading', { name: 'E2E Admin Check', level: 1 })).toBeVisible()

  await page.getByLabel('Greeting').fill('Hello from the real server!')
  await page.getByLabel('Brand color', { exact: true }).fill('#0f766e')
  await page.getByLabel(/Websites allowed/).fill('https://e2e-check.example')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Settings saved.')).toBeVisible()

  await page.getByRole('link', { name: 'Knowledge' }).click()
  await page.getByLabel('Title').fill('Hours')
  await page.getByLabel('What the assistant should know').fill('Open Monday to Friday, 9am to 5pm.')
  await page.getByRole('button', { name: 'Save rule' }).click()
  await expect(page.getByRole('heading', { name: 'Hours' })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('listitem').filter({ hasText: 'Hours' })).toContainText('1 chunk')

  await page.getByRole('link', { name: 'Leads' }).click()
  await expect(page.getByText('No leads yet')).toBeVisible()
  await page.getByRole('link', { name: 'Usage' }).click()
  await expect(page.getByText('of 1,000 replies')).toBeVisible()
  await page.getByRole('link', { name: 'Install' }).click()
  await expect(page.locator('#embed-snippet')).toContainText('data-tenant="e2e-admin-check"')
  await page.screenshot({ path: 'e2e/screenshots/admin-served.png' })

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByLabel('Admin key')).toBeVisible()

  expect(await page.evaluate(() => (window as any).__csp), 'no Content-Security-Policy violations').toEqual([])
  expect(consoleErrors).toEqual([])
})
