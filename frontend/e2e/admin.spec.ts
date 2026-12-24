import { expect, test } from '@playwright/test'
import { ACME_ID, ADMIN_URL, KEY, makeServer, mockApi, signIn, type Server } from './support/admin-mock'

/**
 * The admin dashboard in real Chrome, with the API faked (page.route) so no backend is needed.
 * A small in-memory "server" below behaves like the real one: it checks the admin key,
 * remembers what was saved, and records every call so tests can check exactly what was sent.
 */

const consoleErrors: string[] = []
let server: Server

test.beforeEach(async ({ page }) => {
  consoleErrors.length = 0
  page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`))
  page.on('console', (message) => {
    // The deliberate wrong-key test makes the browser log one 401; that's expected there.
    if (message.type() === 'error' && !message.text().includes('401')) consoleErrors.push(message.text())
  })
  server = makeServer()
  await mockApi(page, server)
})

test.afterEach(() => {
  expect(consoleErrors, 'the browser console should stay clean').toEqual([])
})

test.describe('signing in', () => {
  test('a wrong key is refused, the right one opens the dashboard, and signing out forgets it', async ({ page }) => {
    await page.goto(ADMIN_URL)
    await page.getByLabel('Admin key').fill('nope')
    await page.getByRole('button', { name: 'Unlock' }).click()
    await expect(page.getByRole('alert')).toContainText("That key isn't right.")
    await expect(page.getByRole('heading', { name: /admin console/i })).toBeVisible()

    await page.getByLabel('Admin key').fill(KEY)
    await page.getByRole('button', { name: 'Unlock' }).click()
    await expect(page.getByRole('heading', { name: /your clients/i })).toBeVisible()

    await page.reload() // the key survives a refresh (it's in this tab's session)
    await expect(page.getByRole('heading', { name: /your clients/i })).toBeVisible()

    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByLabel('Admin key')).toBeVisible()
    expect(await page.evaluate(() => sessionStorage.length)).toBe(0)
    await page.reload()
    await expect(page.getByLabel('Admin key')).toBeVisible() // and stays signed out
  })

  test('the 3D backdrop appears when WebGL works, and the form works either way', async ({ page }) => {
    await page.goto(ADMIN_URL)
    const hasWebGL = await page.evaluate(() => !!document.createElement('canvas').getContext('webgl2'))
    if (hasWebGL) await expect(page.locator('[data-testid="backdrop-3d"] canvas')).toHaveCount(1)
    await expect(page.getByLabel('Admin key')).toBeVisible()
    await page.waitForTimeout(600) // let a few frames draw
    await page.screenshot({ path: 'e2e/screenshots/admin-login.png' })
  })

  test('the 3D scene is cleaned up when you sign in', async ({ page }) => {
    await page.goto(ADMIN_URL)
    await page.getByLabel('Admin key').fill(KEY)
    await page.getByRole('button', { name: 'Unlock' }).click()
    await expect(page.getByRole('heading', { name: /your clients/i })).toBeVisible()
    await expect(page.locator('canvas')).toHaveCount(0)
  })
})

test.describe('clients', () => {
  test.beforeEach(async ({ page }) => signIn(page))

  test('the list shows each client with its usage this month', async ({ page }) => {
    const card = page.getByRole('link', { name: /Acme Dental/ })
    await expect(card).toContainText('120 of 1,000')
    await expect(card).toContainText('Active')
    await expect(card).toContainText('Growth plan')
    await page.screenshot({ path: 'e2e/screenshots/admin-clients.png' })
  })

  test('a new client is created with the chosen plan and opens on its settings', async ({ page }) => {
    await page.getByRole('button', { name: 'New client' }).click()
    await page.getByLabel('Business name').fill('Sunny Side Bakery')
    await expect(page.getByLabel(/Short name/)).toHaveValue('sunny-side-bakery') // made from the name
    await page.getByLabel("Owner's email").fill('baker@example.com')
    await page.getByRole('button', { name: 'Pro' }).click()
    await page.getByRole('button', { name: 'Create client' }).click()

    await expect(page.getByRole('heading', { name: 'Sunny Side Bakery' })).toBeVisible()
    await expect(page).toHaveURL(/#\/clients\/.+\/settings$/)
    const post = server.calls.find((c) => c.method === 'POST' && c.path === '/tenants')!
    expect(post.body).toMatchObject({ slug: 'sunny-side-bakery', business_name: 'Sunny Side Bakery', monthly_reply_limit: 3000, is_active: true, allowed_origins: [] })
  })

  test('the new-client form catches mistakes before asking the server', async ({ page }) => {
    await page.getByRole('button', { name: 'New client' }).click()
    await page.getByRole('button', { name: 'Create client' }).click()
    await expect(page.getByText('Enter the business name.')).toBeVisible()
    await expect(page.getByText(/owner's email/i).last()).toBeVisible()

    await page.getByLabel('Business name').fill('Acme Dental') // already exists
    await page.getByLabel("Owner's email").fill('x@y.co')
    await page.getByRole('button', { name: 'Create client' }).click()
    await expect(page.getByText('A client with this name already exists.')).toBeVisible()
    expect(server.calls.some((c) => c.method === 'POST')).toBe(false) // nothing was sent
  })
})

test.describe('one client', () => {
  test.beforeEach(async ({ page }) => {
    await signIn(page)
    await page.getByRole('link', { name: /Acme Dental/ }).click()
    await expect(page.getByRole('heading', { name: 'Acme Dental', level: 1 })).toBeVisible()
  })

  test('knowledge: add a rule, edit it, and delete it with a second click', async ({ page }) => {
    await expect(page.getByText('Homepage FAQ')).toBeVisible()

    await page.getByLabel('Title').fill('Parking')
    await page.getByLabel('What the assistant should know').fill('Free parking behind the building.')
    await page.getByRole('button', { name: 'Save rule' }).click()
    await expect(page.getByText('Saved “Parking”')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Parking' })).toBeVisible()

    // Edit "Hours": the stored text is fetched and pre-filled.
    // Match the heading exactly: "synced 10 hours ago" on another row would also match the word "Hours".
    await page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'Hours', exact: true }) }).getByRole('button', { name: 'Edit' }).click()
    const editor = page.getByRole('form', { name: 'Edit rule' })
    await expect(editor.getByLabel('What the assistant should know')).toHaveValue('Open Monday to Friday, 9 to 5.')
    await editor.getByLabel('What the assistant should know').fill('Open Monday to Saturday, 8 to 6.')
    await editor.getByRole('button', { name: 'Save changes' }).click()
    const edit = server.calls.find((c) => c.path === '/tenants/' + ACME_ID + '/sources/rule' && c.body?.source_id === 's-hours')!
    expect(edit.body).toMatchObject({ title: 'Hours', content: 'Open Monday to Saturday, 8 to 6.' }) // same source, replaced

    // Delete needs two clicks.
    const row = page.getByRole('listitem').filter({ hasText: 'Parking' })
    await row.getByRole('button', { name: 'Delete' }).click()
    expect(server.calls.some((c) => c.method === 'DELETE')).toBe(false)
    await row.getByRole('button', { name: 'Click again to confirm' }).click()
    await expect(page.getByRole('heading', { name: 'Parking' })).toHaveCount(0)
    await page.screenshot({ path: 'e2e/screenshots/admin-knowledge.png' })
  })

  test('knowledge: a web page can be re-synced in place', async ({ page }) => {
    await page.getByRole('listitem').filter({ hasText: 'Homepage FAQ' }).getByRole('button', { name: 'Re-sync' }).click()
    await expect(page.getByText('Re-synced “Homepage FAQ” (2 chunks).')).toBeVisible()
    const call = server.calls.find((c) => c.path.endsWith('/sources/url'))!
    expect(call.body).toEqual({ url: 'https://acme.example/faq', title: 'Homepage FAQ', source_id: 's-faq' })
  })

  test('leads: shown newest first, and the CSV export neutralises spreadsheet formulas', async ({ page }) => {
    await page.getByRole('link', { name: 'Leads' }).click()
    const rows = page.getByRole('row')
    await expect(rows.nth(1)).toContainText('Sam Rivera')
    await expect(rows.nth(1)).toContainText('Emailed')
    await expect(rows.nth(1)).toContainText('Urgent') // triage: how soon, and what they want
    await expect(rows.nth(1)).toContainText('Booking')
    await expect(rows.nth(2)).toContainText('Normal')
    await expect(rows.nth(2)).toContainText('Not emailed')

    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Download CSV' }).click()
    const file = await download
    expect(file.suggestedFilename()).toBe('acme-dental-leads.csv')
    const csv = (await (await import('node:fs/promises')).readFile((await file.path())!, 'utf8')).replace(/\r/g, '')
    expect(csv).toContain('Date,Name,Contact,What they want,Intent,Urgency')
    expect(csv).toContain("'=HYPERLINK") // a stranger's "name" can't run as a formula
    expect(csv).not.toMatch(/(^|,)"?=HYPERLINK/m)
  })

  test('usage: this month against the limit, and earlier months', async ({ page }) => {
    await page.getByRole('link', { name: 'Usage' }).click()
    await expect(page.getByText('December 2026 (so far)')).toBeVisible()
    await expect(page.getByText('of 1,000 replies')).toBeVisible()
    await expect(page.getByRole('row', { name: /November 2026/ })).toContainText('640')
    await expect(page.getByText(/estimates from list prices/i)).toBeVisible()
  })

  test('settings: edit and save sends the whole record; the preview follows the color', async ({ page }) => {
    await page.getByRole('link', { name: 'Settings' }).click()
    const save = page.getByRole('button', { name: 'Save changes' })
    await expect(save).toBeDisabled() // nothing changed yet

    await page.getByLabel('Greeting').fill('Welcome to Acme!')
    const preview = page.getByRole('img', { name: 'Preview of the chat window' })
    const before = await preview.evaluate((el) => getComputedStyle(el).backgroundColor)
    await page.getByLabel('Brand color', { exact: true }).fill('#0F766E')
    await expect.poll(() => preview.evaluate((el) => getComputedStyle(el).backgroundColor)).not.toBe(before) // follows the brand color
    await page.getByLabel(/Websites allowed/).fill('https://acme-dental.example/\nhttps://www.acme-dental.example\n\nhttps://acme-dental.example')
    await page.getByLabel(/Starter questions/).fill('  Do you take walk-ins?  \n\nWhere do I park?')
    await expect(preview).toContainText('Do you take walk-ins?') // the preview shows them
    await page.getByLabel('Let visitors talk instead of type').check()
    await page.getByRole('button', { name: /Pro/ }).click()
    await expect(page.getByRole('img', { name: 'Preview of the chat window' })).toContainText('Welcome to Acme!')
    await save.click()

    await expect(page.getByText('Settings saved.')).toBeVisible()
    const post = server.calls.filter((c) => c.method === 'POST' && c.path === '/tenants').at(-1)!
    expect(post.body).toMatchObject({
      slug: 'acme-dental',
      welcome_message: 'Welcome to Acme!',
      theme_color: '#0f766e',
      voice_enabled: true,
      starter_prompts: ['Do you take walk-ins?', 'Where do I park?'], // tidied: trimmed, blank line dropped
      monthly_reply_limit: 3000,
      allowed_origins: ['https://acme-dental.example', 'https://www.acme-dental.example'], // tidied and de-duplicated
      alert_email: 'owner@acme.example', // untouched fields are sent too (the server replaces the whole record)
      system_prompt: 'Friendly and brief.',
    })
    await expect(save).toBeDisabled()
    await page.screenshot({ path: 'e2e/screenshots/admin-settings.png', fullPage: true })
  })

  test('settings: more than three starter questions is explained and nothing is sent', async ({ page }) => {
    await page.getByRole('link', { name: 'Settings' }).click()
    await page.getByLabel(/Starter questions/).fill('a\nb\nc\nd')
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.getByText('Use at most 3 questions')).toBeVisible()
    expect(server.calls.filter((c) => c.method === 'POST' && c.path === '/tenants')).toHaveLength(0)
  })

  test('settings: bad values are explained and nothing is sent', async ({ page }) => {
    await page.getByRole('link', { name: 'Settings' }).click()
    await page.getByLabel('Brand color', { exact: true }).fill('orange')
    await page.getByLabel(/Websites allowed/).fill('https://acme.example/some/page')
    await page.getByLabel("Owner's email (lead alerts)").fill('not-an-email')
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.getByText('Use a color like #2563eb.')).toBeVisible()
    await expect(page.getByText(/should look like https:\/\/example.com/)).toBeVisible()
    await expect(page.getByText('Enter a valid email address.')).toBeVisible()
    expect(server.calls.filter((c) => c.method === 'POST')).toHaveLength(0)
  })

  test('install: the website code uses this client and warns when no site is allowed', async ({ page }) => {
    await page.getByRole('link', { name: 'Install' }).click()
    await expect(page.getByRole('link', { name: 'Install' })).toHaveAttribute('aria-current', 'page') // the right tab is marked
    await expect(page.getByRole('link', { name: 'Knowledge' })).not.toHaveAttribute('aria-current', 'page')
    await expect(page.locator('#embed-snippet')).toContainText('data-tenant="acme-dental"')
    await expect(page.locator('#embed-snippet')).toContainText('/widget.js')
    await expect(page.getByText('https://acme-dental.example')).toBeVisible()

    server.tenants[0].allowed_origins = []
    await page.reload()
    await page.getByRole('link', { name: 'Install' }).click()
    await expect(page.getByText('None yet')).toBeVisible()
  })

  test('switching a client off asks first, then saves it as inactive', async ({ page }) => {
    const toggle = page.getByRole('switch', { name: /Assistant for Acme Dental is on/ })
    await toggle.click()
    await expect(page.getByRole('alertdialog')).toContainText('Visitors will stop getting answers')
    expect(server.calls.some((c) => c.method === 'POST')).toBe(false)

    await page.getByRole('button', { name: 'Switch off' }).click()
    await expect(page.getByText('Acme Dental is switched off.')).toBeVisible()
    await expect(page.getByRole('switch', { name: /is off/ })).toBeVisible()
    const post = server.calls.find((c) => c.method === 'POST' && c.path === '/tenants')!
    expect(post.body.is_active).toBe(false)
    expect(post.body.slug).toBe('acme-dental') // the rest of the record is preserved
  })

  test('a rejected key in the middle of a session signs you out cleanly', async ({ page }) => {
    // Let the Knowledge tab finish loading first; otherwise its in-flight request meets the 401
    // below and signs us out before the click (that race made this test flaky).
    await expect(page.getByText('Homepage FAQ')).toBeVisible()
    await page.unroute('**/v1/admin/**')
    await page.route('**/v1/admin/**', (route) => route.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"nope"}' }))
    await page.getByRole('link', { name: 'Leads' }).click()
    await expect(page.getByLabel('Admin key')).toBeVisible()
  })
})

test('light mode', async ({ page }) => {
  await signIn(page)
  await page.getByRole('button', { name: /Switch to light mode/ }).click()
  await expect(page.locator('html')).toHaveAttribute('data-mode', 'light')
  await page.getByRole('link', { name: /Acme Dental/ }).click()
  await expect(page.getByRole('heading', { name: 'Acme Dental', level: 1 })).toBeVisible()
  await page.screenshot({ path: 'e2e/screenshots/admin-light.png' })
})
