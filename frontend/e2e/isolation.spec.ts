import { expect, test, type Page } from '@playwright/test'

/**
 * Real Chrome, real CSS. The page at "/" is a fake client website with a deliberately hostile
 * stylesheet (see index.html). These tests check what the browser ACTUALLY computes for the
 * widget, which a fake DOM (jsdom) cannot tell us.
 *
 * The API is faked here (page.route) so these tests need no backend running.
 */

const API = 'http://localhost:8000'
const SITE = 'http://localhost:5199'
const CORS = {
  'access-control-allow-origin': SITE,
  'access-control-allow-headers': 'content-type',
  'access-control-allow-methods': 'GET, POST, OPTIONS',
  vary: 'Origin',
}

async function mockApi(page: Page) {
  await page.route(`${API}/**`, async (route) => {
    const request = route.request()
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS })
    const { pathname } = new URL(request.url())
    if (pathname.startsWith('/v1/widget/config/')) {
      return route.fulfill({
        status: 200,
        headers: CORS,
        contentType: 'application/json',
        body: JSON.stringify({ business_name: 'Acme Dental', welcome_message: 'Welcome to Acme!', theme_color: '#0f766e' }),
      })
    }
    if (pathname === '/v1/chat') {
      return route.fulfill({
        status: 200,
        headers: CORS,
        contentType: 'application/json',
        body: JSON.stringify({ reply: 'We are open Monday to Friday, 9am to 5pm.', lead_captured: false }),
      })
    }
    return route.fulfill({ status: 404, headers: CORS, body: '{}' })
  })
}

/** A computed CSS property of an element INSIDE the widget's shadow root. */
const widgetStyle = (page: Page, selector: string, property: string) =>
  page.evaluate(
    ([sel, prop]) => {
      const el = document.querySelector('webwiz-chat-widget')?.shadowRoot?.querySelector(sel as string)
      return el ? getComputedStyle(el).getPropertyValue(prop as string) : null
    },
    [selector, property],
  )

const launcher = (page: Page) => page.locator('[data-ww="launcher"]')

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

test.describe('on a page with hostile CSS', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/')
    await expect(launcher(page)).toBeVisible()
  })

  test('the widget is still there, centered at the bottom', async ({ page }) => {
    // The page tries: webwiz-chat-widget {display:none !important}, body {transform: ...}, * {display...}
    const box = (await launcher(page).boundingBox())!
    expect(box.width).toBeGreaterThan(40)
    const viewport = page.viewportSize()!
    expect(box.x + box.width / 2).toBeGreaterThan(viewport.width / 2 - 60)
    expect(box.x + box.width / 2).toBeLessThan(viewport.width / 2 + 60)
    expect(viewport.height - (box.y + box.height)).toBeLessThan(40)
  })

  test("the page's text styles do not reach inside the widget", async ({ page }) => {
    // Hostile page: html {font-size: 40px}, * {color: lime; font-family: Comic Sans; font-size: 40px},
    // body {letter-spacing: 4px; text-transform: uppercase; line-height: 3}
    expect(await widgetStyle(page, '#ww-root', 'font-size')).toBe('14px')
    expect(await widgetStyle(page, '#ww-root', 'font-family')).not.toMatch(/comic/i)
    expect(await widgetStyle(page, '#ww-root', 'letter-spacing')).toBe('normal')
    expect(await widgetStyle(page, '#ww-root', 'text-transform')).toBe('none')
    expect(await widgetStyle(page, '#ww-root', 'color')).not.toBe('rgb(0, 255, 0)')
    expect(await widgetStyle(page, '#ww-root', 'line-height')).not.toBe('120px')
  })

  test("the page's button and input rules do not reach inside the widget", async ({ page }) => {
    // Hostile page: button, input {border: 10px dotted purple; padding: 40px; width: 3px; background: red}
    expect(await widgetStyle(page, '[data-ww="launcher"]', 'border-top-style')).not.toBe('dotted')
    expect(await widgetStyle(page, '[data-ww="launcher"]', 'background-color')).not.toBe('rgb(255, 0, 0)')

    await launcher(page).click()
    await expect(page.locator('[data-ww="input"]')).toBeVisible()
    const input = (await page.locator('[data-ww="input"]').boundingBox())!
    expect(input.width).toBeGreaterThan(100) // the page tried to make it 3px wide
    expect(await widgetStyle(page, '[data-ww="input"]', 'border-top-style')).not.toBe('dotted')
  })

  test('sizes stay put even though the page changed what 1rem means', async ({ page }) => {
    // Tailwind is written in rem, and this page sets html {font-size: 40px}.
    // postcss.config.js converts rem to px so the widget is the same size on every site.
    // Check the CSS the widget actually shipped: no rem unit may survive, whatever classes the UI uses.
    const css = await page.evaluate(
      () => document.querySelector('webwiz-chat-widget')?.shadowRoot?.querySelector('style')?.textContent ?? '',
    )
    expect(css.length).toBeGreaterThan(1000) // we really are looking at the widget's stylesheet
    expect(css).not.toMatch(/\d(\.\d+)?rem\b/)

    await launcher(page).click()
    const message = page.locator('[data-ww="messages"] p').first()
    await expect(message).toBeVisible()
    expect(await message.evaluate((el) => getComputedStyle(el).fontSize)).toBe('46px') // the large greeting
    await page.waitForTimeout(500) // the panel widens as it opens
    const panel = (await page.locator('[data-ww="panel"]').boundingBox())!
    expect(panel.width).toBeLessThanOrEqual(780 + 1)
  })

  test('a conversation works', async ({ page }) => {
    await launcher(page).click()
    await expect(page.locator('[data-ww="messages"]')).toContainText('Welcome to Acme!')
    await page.locator('[data-ww="input"]').fill('When are you open?')
    await page.locator('[data-ww="send"]').click()
    await expect(page.locator('[data-ww="messages"]')).toContainText('When are you open?')
    await expect(page.locator('[data-ww="messages"]')).toContainText('We are open Monday to Friday, 9am to 5pm.')
    await page.screenshot({ path: 'e2e/screenshots/hostile-open.png' })
  })
})

test.describe('the widget does not damage the host page either', () => {
  test('host styles are untouched and nothing is added to <head>', async ({ page }) => {
    await page.goto('/?hostile=0')
    await expect(launcher(page)).toBeVisible()

    // Tailwind's preflight resets h1 to "inherit", buttons to transparent, and so on.
    // None of that may apply to the host page's own elements.
    const h1 = page.locator('h1')
    expect(await h1.evaluate((el) => getComputedStyle(el).fontSize)).toBe('32px')
    expect(await h1.evaluate((el) => getComputedStyle(el).color)).toBe('rgb(122, 62, 0)')
    const hostButton = page.locator('.host-btn')
    expect(await hostButton.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe('rgb(122, 62, 0)')
    expect(await page.evaluate(() => getComputedStyle(document.body).fontFamily)).toMatch(/georgia/i)

    const widgetCssInHead = await page.evaluate(() =>
      [...document.head.querySelectorAll('style')].some((s) => (s.textContent ?? '').includes('--tw-')),
    )
    expect(widgetCssInHead).toBe(false)
    await page.locator('[data-ww="launcher"]').click()
    await page.screenshot({ path: 'e2e/screenshots/normal-open.png' })
  })

  test('the widget appears only once', async ({ page }) => {
    await page.goto('/?hostile=0')
    await expect(launcher(page)).toBeVisible()
    expect(await page.locator('webwiz-chat-widget').count()).toBe(1)
  })
})

test('page-wide keyboard shortcuts cannot steal what the visitor types', async ({ page }) => {
  // Many sites have document-level key handlers ("/" to search...) that call preventDefault.
  await page.addInitScript(() => {
    document.addEventListener('keydown', (e) => {
      if (e.key === 'a' || e.key === '/') e.preventDefault()
    })
  })
  await page.goto('/?hostile=0')
  await launcher(page).click()
  const input = page.locator('[data-ww="input"]')
  await input.focus()
  await page.keyboard.type('a/b abc')
  await expect(input).toHaveValue('a/b abc')
})

test('a client that is not allowed shows nothing at all', async ({ page }) => {
  await page.unroute(`${API}/**`)
  await page.route(`${API}/**`, (route) =>
    route.request().method() === 'OPTIONS'
      ? route.fulfill({ status: 204, headers: CORS })
      : route.fulfill({ status: 403, headers: CORS, contentType: 'application/json', body: '{"detail":"nope"}' }),
  )
  await page.goto('/?hostile=0')
  await page.waitForTimeout(500)
  await expect(launcher(page)).toHaveCount(0) // no broken bubble, no error text on someone else's site
})
